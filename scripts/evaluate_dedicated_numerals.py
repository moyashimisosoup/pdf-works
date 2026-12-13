"""Stage 11a: isolated CNN training/comparison. Only public MNIST and synthetic font images."""
import argparse
from collections import Counter
import gzip
import hashlib
import json
from pathlib import Path
import struct
import sys
import tempfile
import time

sys.path.insert(0,str(Path(__file__).resolve().parents[1]/"src"))
import cv2
import numpy as np
import torch
from torch import nn
import onnxruntime as ort
import fitz
from PIL import ImageFont
from benchmark_smart_align_mnist import checked, IMAGE_SHA, LABEL_SHA, MODEL_SHA
from benchmark_smart_align_batch import W,H,DPI,ANCHORS,ROI,sheet,page
from evaluate_mixed_numerals import kanji,render
from evaluate_mixed_numerals_stage2 import compose, stroke_glyph
from vertical_numeral_evidence import vertical_evidence
from numeral_sequence import train_sequence,merge_sequences
from sequence_local_bundle import export_bundle, sequence_views
from lt8_numeral_evaluation import LT8, recognize_vertical, combine, vertical_diagnostics, fixed_routes, layout_views, glyph_benchmark
from pdf_works.core.smart_align.digits import MnistOnnx
from pdf_works.core.smart_align.numerals import NumeralOnnx,propose_numeral
from pdf_works.core.smart_align.number_text import parse_answer_number
from pdf_works.core.smart_align.pdf_probe import analyze

GLYPHS=list("0123456789一二三四五六七八九十")+["REJECT"]
LINES=[str(n) for n in range(1,41)]+[kanji(n) for n in range(1,41)]+["REJECT"]
VERTICAL=[kanji(n) for n in range(1,41)]+["REJECT"]
NEG=("A","B","S","O","田","目","口","日","+","-","/","×","1.2","3+4","2/3","A3","3A","0","41","99","二十十","四一","")
GLYPH_NEG=("A","B","S","O","田","目","口","日","+","-","/","×","")
TRAIN={"train-images-idx3-ubyte.gz":"f68b3c2dcbeaaa9fbdd348bbdeb94873","train-labels-idx1-ubyte.gz":"d53e105ee54ea40749a09fcbcd1e9432"}

def train_data(root):
    raws=[]
    hashes={}
    for name,digest in TRAIN.items():
        data=(root/name).read_bytes()
        if len(data)>12_000_000 or hashlib.md5(data,usedforsecurity=False).hexdigest()!=digest:
            raise ValueError("MNIST training archive mismatch")
        hashes[name]=hashlib.sha256(data).hexdigest()
        raws.append(gzip.decompress(data))
    x,y=raws
    if struct.unpack(">4I",x[:16])!=(2051,60000,28,28) or struct.unpack(">2I",y[:8])!=(2049,60000):
        raise ValueError("unexpected training IDX")
    if len(x)!=16+60000*784 or len(y)!=8+60000:
        raise ValueError("invalid training length")
    return np.frombuffer(x[16:],np.uint8).reshape(-1,28,28),np.frombuffer(y[8:],np.uint8),hashes

def canvas(img,width,height=32):
    if img.ndim!=2 or not img.size:
        raise ValueError("invalid crop")
    ink=255-img
    ys,xs=np.nonzero(ink>35)
    out=np.zeros((height,width),np.float32)
    if not len(xs):
        return out
    crop=ink[ys.min():ys.max()+1,xs.min():xs.max()+1]
    h,w=crop.shape
    scale=min((height-6)/h,(width-6)/w)
    rw,rh=max(1,round(w*scale)),max(1,round(h*scale))
    res=cv2.resize(crop,(rw,rh),interpolation=cv2.INTER_AREA if scale<1 else cv2.INTER_LINEAR)/255.
    y,x=(height-rh)//2,(width-rw)//2
    out[y:y+rh,x:x+rw]=res
    return out

def augment(img,rng):
    h,w=img.shape
    m=cv2.getRotationMatrix2D((w/2,h/2),float(rng.uniform(-9,9)),float(rng.uniform(.85,1.1)))
    m[0,1]+=float(rng.uniform(-.13,.13))
    return cv2.warpAffine(img,m,(w,h),borderValue=255)

# Training-only vector templates independently authored for this experiment;
# the fixed evaluation stroke_glyph() templates are never used in fitting.
TRAIN_STROKES={
    "一":[[(6,27),(45,26)]],
    "二":[[(14,15),(37,14)],[(5,36),(47,37)]],
    "三":[[(10,9),(42,11)],[(15,24),(35,23)],[(4,40),(47,42)]],
    "四":[[(9,9),(7,42)],[(9,9),(44,10),(45,43)],[(22,12),(20,25),(14,30)],[(30,12),(30,26),(38,29)],[(8,42),(44,42)]],
    "五":[[(10,8),(42,10)],[(24,9),(20,31)],[(13,22),(35,22),(34,39)],[(5,41),(47,40)]],
    "六":[[(24,5),(29,12)],[(7,17),(45,18)],[(20,25),(16,33),(7,42)],[(31,25),(39,34),(44,42)]],
    "七":[[(6,22),(46,14)],[(22,6),(20,32),(24,41),(44,41)]],
    "八":[[(19,13),(16,30),(5,43)],[(31,13),(35,29),(47,43)]],
    "九":[[(25,5),(23,23),(17,35),(7,44)],[(9,16),(37,15),(33,34),(35,42),(45,41)]],
    "十":[[(5,24),(47,23)],[(26,5),(25,46)]],
}

def training_glyph(ch,font,rng):
    if ch in TRAIN_STROKES and rng.random()<.70:
        tile=np.full((52,52),255,np.uint8)
        sx,sy=rng.uniform(.75,1.04,2)
        dx,dy=rng.uniform(-3,3,2)
        for stroke in TRAIN_STROKES[ch]:
            pts=np.array(stroke,dtype=float)
            pts=(pts-26)*[sx,sy]+26+[dx,dy]+rng.normal(0,1.3,pts.shape)
            pts=np.rint(pts).astype(np.int32)
            cv2.polylines(tile,[pts],False,int(rng.integers(0,105)),int(rng.integers(1,5)),cv2.LINE_AA)
        return tile
    patch=render(ch,font,float(rng.uniform(-7,7)))
    if rng.random()<.35:
        kernel=np.ones((2,2),np.uint8)
        patch=cv2.erode(patch,kernel) if rng.random()<.5 else cv2.dilate(patch,kernel)
    return patch

def sample(text,images,pools,font,rng):
    parts=[]
    for ch in text:
        if ch in "0123456789":
            img=255-images[rng.choice(pools[int(ch)])]
            img=np.pad(cv2.resize(img,(44,44)),4,constant_values=255)
        else:
            img=training_glyph(ch,font,rng)
            img=cv2.resize(img,(52,52))
        parts.append(img)
        parts.append(np.full((52,int(rng.integers(1,6))),255,np.uint8))
    if not parts:
        return np.full((68,68),255,np.uint8)
    return augment(np.pad(np.concatenate(parts,axis=1),8,constant_values=255),rng)

def vertical_sample(text,images,pools,font,rng,procedural=False):
    # Real tategaki layout: glyphs remain upright, top to bottom.
    parts=[]
    for ch in text:
        if ch in "0123456789":
            patch=255-images[rng.choice(pools[int(ch)])]
        elif procedural and ch in "一二三四五六七八九十〇":
            patch=stroke_glyph(ch,rng)
        else:
            patch=render(ch,font,float(rng.uniform(-4,4))) if procedural else training_glyph(ch,font,rng)
        # Preserve glyph proportions, notably the single horizontal stroke 一.
        h,w=patch.shape
        scale=min(48/h,48/w)
        rh,rw=max(1,round(h*scale)),max(1,round(w*scale))
        patch=cv2.resize(patch,(rw,rh))
        tile=np.full((52,52),255,np.uint8)
        x=(52-rw)//2+int(rng.integers(-2,3))
        y=(52-rh)//2+int(rng.integers(-2,3))
        tile[y:y+rh,x:x+rw]=patch
        parts.append(tile)
        parts.append(np.full((int(rng.integers(0,7)),52),255,np.uint8))
    if not parts:
        return np.full((68,68),255,np.uint8)
    return np.pad(np.concatenate(parts,axis=0),8,constant_values=255)


def hard_negative(rng,valid):
    """Grammar-based negatives sampled only from training/calibration RNG."""
    base=valid[int(rng.integers(len(valid)))]
    alphabet="一二三四五六七八九十百千〇零0123456789A田口＋／"
    for _ in range(40):
        kind=int(rng.integers(4))
        ch=alphabet[int(rng.integers(len(alphabet)))]
        pos=int(rng.integers(len(base)+1))
        if kind==0:
            bad=base[:pos]+ch+base[pos:]
        elif kind==1:
            bad=base+base[int(rng.integers(len(base)))]
        elif kind==2:
            bad=base[::-1]+ch
        else:
            bad="".join(alphabet[int(rng.integers(len(alphabet)))] for _ in range(int(rng.integers(2,6))))
        if bad not in valid and bad not in LINES[:-1]:
            return bad
    return "百千"

def dataset(labels,width,images,pools,font,seed,count,vertical=False,diverse=False):
    rng=np.random.default_rng(seed)
    xx=[]; yy=[]
    for i,label in enumerate(labels):
        for j in range(count if label!="REJECT" else count*10):
            text=label
            if label=="REJECT":
                neg=GLYPH_NEG if width==32 and not vertical else NEG+("2十3","二3","三十4","5十","十2","A12")
                if vertical:
                    # Other script and mixed spellings are competing examples.
                    neg=neg+tuple(str(n) for n in range(1,41))
                text=hard_negative(rng,VERTICAL[:-1]) if diverse and vertical and j%3!=0 else neg[j%len(neg)]
            img=augment(vertical_sample(text,images,pools,font,rng),rng) if vertical else sample(text,images,pools,font,rng)
            if diverse and vertical:
                # Do not erase strokes. Blur, slight contrast shifts and
                # independent shape/scale variation approximate scanning.
                if rng.random()<.35:img=cv2.GaussianBlur(img,(3,3),float(rng.uniform(.35,.85)))
                img=np.clip(img.astype(np.float32)*rng.uniform(.85,1.0)+rng.uniform(0,10),0,255).astype(np.uint8)
            xx.append(canvas(img,width,96 if vertical else 32))
            yy.append(i)
    return torch.from_numpy(np.stack(xx)[:,None]),torch.tensor(yy,dtype=torch.long)

class Net(nn.Module):
    def __init__(self,width,classes,height=32):
        super().__init__()
        self.net=nn.Sequential(nn.Conv2d(1,16,3,padding=1),nn.ReLU(),nn.MaxPool2d(2),
            nn.Conv2d(16,32,3,padding=1),nn.ReLU(),nn.MaxPool2d(2),
            nn.Conv2d(32,48,3,padding=1),nn.ReLU(),nn.MaxPool2d(2),
            nn.Flatten(),nn.Linear(48*(height//8)*(width//8),96),nn.ReLU(),nn.Linear(96,classes))
    def forward(self,x):
        return self.net(x)

def scores(prob):
    order=np.argsort(prob,axis=1)
    top,second=order[:,-1],order[:,-2]
    rows=np.arange(len(prob))
    return top,prob[rows,top],prob[rows,top]-prob[rows,second]

def gate(prob,threshold,margin,reject):
    top,confidence,gap=scores(prob)
    return np.where((confidence>=threshold)&(gap>=margin)&(top!=reject),top,-1)

def calibration(prob,y,reject):
    best=(0,1.1,1.1)
    for t in (.70,.80,.85,.90,.95,.97,.99,.995):
        for m in (.15,.25,.40,.60,.80):
            pred=gate(prob,t,m,reject)
            wrong=int(((pred>=0)&(pred!=y)).sum())
            correct=int(((pred>=0)&(pred==y)).sum())
            if wrong==0 and correct>best[0]:
                best=(correct,t,m)
    return best

def classwise_calibration(prob,y,reject):
    """Select zero-error thresholds per predicted class on calibration only."""
    top,confidence,gap=scores(prob)
    rules={}
    thresholds=(.70,.80,.85,.90,.95,.97,.99,.995,.999,.9999)
    margins=(.15,.25,.40,.60,.80)
    for k in range(reject):
        best=(0,1.1,1.1)
        for t in thresholds:
            for m in margins:
                accepted=(top==k)&(confidence>=t)&(gap>=m)
                wrong=int((accepted&(y!=k)).sum())
                good=int((accepted&(y==k)).sum())
                if wrong==0 and good>=5 and (good,t,m)>best:
                    best=(good,t,m)
        if best[0]:
            rules[k]=best
    return rules

def classwise_gate(prob,rules):
    top,confidence,gap=scores(prob)
    out=np.full(len(prob),-1,dtype=int)
    for k,(_,t,m) in rules.items():
        mask=(top==k)&(confidence>=t)&(gap>=m)
        out[mask]=k
    return out

def gate_self_test():
    prob=np.array([[.99,.005,.005]]*6+[[.01,.98,.01]]*6+[[.01,.98,.01]])
    y=np.array([0]*6+[1]*6+[2])
    rules=classwise_calibration(prob,y,2)
    assert set(rules)=={0}
    got=classwise_gate(prob,rules)
    assert list(got)==[0]*6+[-1]*7

def train(labels,width,images,pools,calpools,font,root,seed,vertical=False,diverse=False):
    torch.manual_seed(seed)
    x,y=dataset(labels,width,images,pools,font,seed,320 if width==32 and not vertical else (300 if diverse else 180),vertical,diverse)
    cx,cy=dataset(labels,width,images,calpools,font,seed+1,70 if diverse else 35,vertical,diverse)
    model=Net(width,len(labels),96 if vertical else 32)
    optimizer=torch.optim.AdamW(model.parameters(),lr=.001)
    loader=torch.utils.data.DataLoader(torch.utils.data.TensorDataset(x,y),batch_size=128,shuffle=True,
                                       generator=torch.Generator().manual_seed(seed))
    model.train()
    for epoch in range(12 if diverse else 8):
        for bx,by in loader:
            optimizer.zero_grad()
            loss=nn.functional.cross_entropy(model(bx),by)
            loss.backward(); optimizer.step()
        print("train",width,epoch+1,float(loss.detach()),flush=True)
    model.eval()
    with torch.no_grad():
        cp=torch.softmax(model(cx),dim=1).numpy()
    good,t,m=calibration(cp,cy.numpy(),len(labels)-1)
    rules=classwise_calibration(cp,cy.numpy(),len(labels)-1)
    fitted=classwise_gate(cp,rules)
    assert not np.any((fitted>=0)&(fitted!=cy.numpy()))
    path=root/f"model-{width}-{seed}.onnx"
    torch.onnx.export(model,cx[:1],str(path),input_names=["ink"],output_names=["logits"],
                      opset_version=17,dynamo=False)
    opts=ort.SessionOptions()
    opts.intra_op_num_threads=2; opts.inter_op_num_threads=1
    session=ort.InferenceSession(str(path),sess_options=opts,providers=["CPUExecutionProvider"])
    with torch.no_grad():
        expected=model(cx[:1]).numpy()
    actual=session.run(None,{"ink":cx[:1].numpy()})[0]
    np.testing.assert_allclose(actual,expected,rtol=1e-4,atol=1e-4)
    metadata=dict(classes=labels,width=width,height=96 if vertical else 32,train_count=len(y),calibration_count=len(cy),
                  calibration_correct=good,threshold=t,margin=m,
                  classwise_calibration_correct=int((fitted>=0).sum()),
                  classwise_rules={labels[k]:dict(correct=v[0],threshold=v[1],margin=v[2]) for k,v in rules.items()},
                  raw_calibration_correct=int((cp.argmax(1)==cy.numpy()).sum()),bytes=path.stat().st_size,
                  sha256=hashlib.sha256(path.read_bytes()).hexdigest(),onnx_parity=True)
    def predict(img,mode='classwise'):
        data=canvas(img,width,96 if vertical else 32)[None,None]
        logit=session.run(None,{"ink":data})[0]
        if logit.shape!=(1,len(labels)) or not np.isfinite(logit).all():
            return None
        p=np.exp(logit-logit.max(axis=1,keepdims=True));p/=p.sum(axis=1,keepdims=True)
        if mode=="raw":
            i=int(p.argmax(1)[0])
        elif mode=="global":
            i=int(gate(p,t,m,len(labels)-1)[0])
        elif mode=="classwise":
            i=int(classwise_gate(p,rules)[0])
        else:
            raise ValueError("unknown calibration mode")
        return labels[i] if 0<=i<len(labels)-1 else None
    return predict,metadata

def glyph_line(img,predict):
    _,ink=cv2.threshold(img,0,255,cv2.THRESH_BINARY_INV+cv2.THRESH_OTSU)
    edges=np.diff(np.pad(np.any(ink>0,axis=0).astype(np.int8),(1,1)))
    spans=list(zip(np.flatnonzero(edges==1),np.flatnonzero(edges==-1)))
    if not 1<=len(spans)<=3:
        return None
    chars=[]
    for a,b in spans:
        if b-a<2 or np.count_nonzero(ink[:,a:b])<8:
            return None
        ch=predict(img[:,a:b])
        if ch is None:
            return None
        chars.append(ch)
    text="".join(chars)
    return text if text in LINES[:-1] else None

def value(text):
    try:
        return parse_answer_number(text,maximum=40) if text else None
    except ValueError:
        return None

def main():
    p=argparse.ArgumentParser()
    for arg in ("data","ch","font","report"):
        p.add_argument(arg,type=Path)
    p.add_argument('--sequence-only',action='store_true',help='Compare sequence models without retraining older classifiers')
    p.add_argument('--local-sequence-bundle',type=Path,help='Explicit local-only experimental ONNX export outside checkout')
    p.add_argument('--lt8-directory',type=Path,help='Pinned public LT8 model, evaluation only; requires --sequence-only')
    p.add_argument('--lt8-only',action='store_true',help='Fixed public model and baseline only; no training')
    a=p.parse_args()
    if a.lt8_only and (not a.lt8_directory or a.sequence_only or a.local_sequence_bundle):p.error('--lt8-only requires --lt8-directory and excludes training/export')
    if a.lt8_directory and not (a.sequence_only or a.lt8_only):p.error('--lt8-directory requires --sequence-only or --lt8-only')
    lt8=LT8(a.lt8_directory) if a.lt8_directory else None
    if a.local_sequence_bundle is not None:
        from sequence_local_bundle import check_local_destination
        if not a.sequence_only: p.error('--local-sequence-bundle requires --sequence-only')
        check_local_destination(a.local_sequence_bundle)
    gate_self_test()
    cv2.setNumThreads(1)
    cv2.ocl.setUseOpenCL(False)
    torch.set_num_threads(1)
    torch.set_num_interop_threads(1)
    torch.backends.mkldnn.enabled=False
    torch.use_deterministic_algorithms(True)
    x=y=None;hashes={};pools=[];calpools=[]
    if not a.lt8_only:
        x,y,hashes=train_data(a.data)
        rng=np.random.default_rng(11005)
        for digit in range(10):
            ids=rng.permutation(np.flatnonzero(y==digit))
            pools.append(ids[500:]);calpools.append(ids[:500])
            assert not set(pools[-1])&set(calpools[-1])
    font=ImageFont.truetype(str(a.font),52)
    with tempfile.TemporaryDirectory(prefix="app005-dedicated-") as tmp:
        root=Path(tmp)
        if a.lt8_only:
            gm=lm=vm=vbm=svm=shm=None
        elif a.sequence_only:
            def make(text,orientation,pool,rng):
                img=vertical_sample(text,x,pool,font,rng) if orientation=="vertical" else sample(text,x,pool,font,rng)
                img=augment(img,rng) if orientation=="vertical" else img
                if rng.random()<.3:
                    img=cv2.GaussianBlur(img,(3,3),float(rng.uniform(.3,.75)))
                return img
            seq_v,svm=train_sequence("vertical",VERTICAL[:-1],make,pools,calpools,root,1401,canvas)
            seq_h,shm=train_sequence("horizontal",[str(n) for n in range(1,41)],make,pools,calpools,root,1403,canvas)
            gm=lm=vm=vbm=None
        else:
            glyph,gm=train(GLYPHS,32,x,pools,calpools,font,root,1101)
            line,lm=train(LINES,96,x,pools,calpools,font,root,1102)
            vertical,vm=train(VERTICAL,32,x,pools,calpools,font,root,1103,vertical=True)
            vertical_b,vbm=train(VERTICAL,32,x,pools,calpools,font,root,1305,vertical=True,diverse=True)
            svm=shm=None
        del x,y
        test=np.frombuffer(checked(a.data/"images.gz",IMAGE_SHA,2_000_000)[16:],np.uint8).reshape(10000,28,28)
        labels=np.frombuffer(checked(a.data/"labels.gz",LABEL_SHA,10_000)[8:],np.uint8)
        tp=[np.flatnonzero(labels==i) for i in range(10)]
        ch=NumeralOnnx(a.ch);mn=MnistOnnx(a.data/"model.onnx",MODEL_SHA)
        stats={}; timings=Counter(); vertical_errors=Counter();lt8_reasons=Counter();lt8_errors=Counter();corpus_digest=hashlib.sha256()
        def record(suite,group,expected,img,ref):
            base=propose_numeral(img,ref,ch,mn,maximum=40)
            paper=float(np.percentile(ref,90))
            mask=cv2.dilate((ref.astype(np.float32)<paper-35).astype(np.uint8),np.ones((3,3),np.uint8)).astype(bool)
            clean=img.copy();clean[mask]=np.uint8(np.percentile(img,90))
            corpus_digest.update(str((suite,group,expected,img.shape,ref.shape)).encode("utf-8"))
            corpus_digest.update(img.tobytes());corpus_digest.update(ref.tobytes())
            t0=time.perf_counter()
            if a.lt8_only:
                diagnostic=vertical_diagnostics(clean,lt8) if mask.mean()<=.4 else {"candidates":{},"reason":"reference_mask"}
                timings["lt8_seconds"]+=time.perf_counter()-t0
                views=layout_views(clean,lt8,diagnostic) if mask.mean()<=.4 else layout_views(None,lt8,diagnostic)
                vals={"stage9":base.text,**fixed_routes(diagnostic,base.text),**views}
                lt8_reasons[f"{suite}/{group}/{diagnostic['reason']}"]+=1
                for name,txt in vals.items():
                    n=value(txt)
                    c=stats.setdefault(suite,{}).setdefault(name,{}).setdefault(group,Counter(total=0,correct=0,held=0,wrong=0))
                    state="held" if n is None else "correct" if expected is not None and n==expected else "wrong"
                    c["total"]+=1;c[state]+=1
                    if name!="stage9" and state!="correct":
                        lt8_errors[f"{suite}/{group}/{name}/{expected}/{txt or 'HOLD'}"]+=1
                return base
            if a.sequence_only:
                vread=seq_v(clean) if mask.mean()<=.4 else {}
                hread=seq_h(clean) if mask.mean()<=.4 else {}
                timings["sequence_seconds"]+=time.perf_counter()-t0
                merged=merge_sequences(vread,hread)
                multi=sequence_views(clean,seq_v,seq_h,first=(vread,hread)) if mask.mean()<=.4 else sequence_views(None,seq_v,seq_h)
                merged.update(multi)
                if lt8 is not None:
                    literal=recognize_vertical(clean,lt8) if mask.mean()<=.4 else None
                    merged.update(combine(literal,vread,hread,base.text))
                vals={"stage9":base.text,"sequence_vertical_raw":vread.get("raw"),
                      "sequence_horizontal_raw":hread.get("raw"),
                      "sequence_vertical":vread.get("classwise"),"sequence_horizontal":hread.get("classwise"),
                      "sequence_vertical_global":vread.get("global"),"sequence_horizontal_global":hread.get("global"),
                      **merged}
                for name,txt in vals.items():
                    n=value(txt)
                    c=stats.setdefault(suite,{}).setdefault(name,{}).setdefault(group,Counter(total=0,correct=0,held=0,wrong=0))
                    c["total"]+=1;c["held" if n is None else "correct" if expected is not None and n==expected else "wrong"]+=1
                for name,txt in (("v",vread.get("literal")),("h",hread.get("literal"))):
                    if suite.startswith("vertical") and value(txt)!=expected:
                        vertical_errors[f"{suite}/{group}/{name}/{expected}/{txt or 'HOLD'}"]+=1
                return base
            g=glyph_line(clean,glyph) if mask.mean()<=.4 else None
            z=line(clean) if mask.mean()<=.4 else None
            v=vertical(clean) if mask.mean()<=.4 else None
            raw_v=vertical(clean,"raw") if mask.mean()<=.4 else None
            raw_z=line(clean,"raw") if mask.mean()<=.4 else None
            global_v=vertical(clean,"global") if mask.mean()<=.4 else None
            global_z=line(clean,"global") if mask.mean()<=.4 else None
            timings["cnn_seconds"]+=time.perf_counter()-t0
            agree=g if g is not None and g==z else None
            # Independent training seed and a harder reject distribution.
            # Compare strict two-model agreement and asymmetric corroboration.
            # A raw prediction never stands alone; report these as diagnostics.
            vb=vertical_b(clean) if mask.mean()<=.4 else None
            rb=vertical_b(clean,"raw") if mask.mean()<=.4 else None
            vb_global=vertical_b(clean,"global") if mask.mean()<=.4 else None
            dual=v if v and v==vb else None
            dual_support=(v if v and v==rb else vb if vb and vb==raw_v else None)
            if v and vb and v!=vb:
                dual_support=None
            if dual_support and raw_v!=rb:
                dual_support=None
            # Do not route by ground truth. Evaluate identical logic on every case.
            ev=vertical_evidence(clean,ch,glyph) if mask.mean()<=.4 else {}
            # All variants are diagnostic, not returned to the product.
            vv=v if v and ev.get("text")==v else None
            vr=raw_v if raw_v and ev.get("text")==raw_v else None
            aa=g if g and g.isascii() and g.isdigit() and (g==z or g==base.text) else None
            if aa and (v or ev.get("text")):
                aa=None
            if vv and (g and g.isascii() and g.isdigit() or z and z!=vv):
                vv=None
            if vr and (g and g.isascii() and g.isdigit() or z and z!=vr):
                vr=None
            # Two valid script spellings are a conflict even if their values match.
            arabic=g if g and g.isascii() and g.isdigit() and (g==z or g==base.text) else None
            if arabic and (v or vb):
                arabic=None
            if dual and g and g.isascii() and g.isdigit():
                dual=None
            if dual_support and g and g.isascii() and g.isdigit():
                dual_support=None
            mixed_dual=dual or arabic
            mixed_support=dual_support or arabic
            # Diagnostic only; preserve explicit Stage9 vetoes.
            rescue=base.text
            if rescue is None and agree and base.reason in ("mixed_script_or_symbol_uncertain","mixed_view_unconfirmed"):
                rescue=agree
            # Vertical is evaluated independently, never infer direction from ground truth.
            # Any future automatic routing must abstain on conflicting valid values.
            conflict=v is not None and z is not None and v!=z
            vals={"stage9":base.text,"glyph":g,"line":z,"agreement":agree,"diagnostic_rescue":rescue,
                  "vertical":v,"orientation_conflict_hold":None if conflict else (z or v),
                  "vertical_raw":raw_v,"line_raw":raw_z,"vertical_global":global_v,"line_global":global_z,
                  "vertical_ocr_evidence":ev.get("text"),"vertical_verified":vv,
                  "vertical_raw_verified":vr,"mixed_verified":vv or aa,
                  "mixed_raw_verified":vr or aa,
                  "vertical_b":vb,"vertical_b_raw":rb,"vertical_b_global":vb_global,
                  "dual_vertical":dual,"dual_support":dual_support,
                  "mixed_dual":mixed_dual,"mixed_support":mixed_support}
            for name,txt in vals.items():
                n=value(txt)
                c=stats.setdefault(suite,{}).setdefault(name,{}).setdefault(group,Counter(total=0,correct=0,held=0,wrong=0))
                c["total"]+=1;c["held" if n is None else "correct" if expected is not None and n==expected else "wrong"]+=1
            if suite.startswith("vertical") and value(v)!=expected:
                vertical_errors[f"{suite}/{group}/{expected}/{v or 'HOLD'}"]+=1
            return base
        rng=np.random.default_rng(8052026)
        for n in range(1,41):
            for group,text in (("arabic",str(n)),("kanji",kanji(n))):
                for _ in range(2):
                    im=compose(text,test,tp,rng)
                    m=cv2.getRotationMatrix2D((im.shape[1]/2,im.shape[0]/2),float(rng.uniform(-4,4)),1)
                    im=cv2.warpAffine(im,m,(im.shape[1],im.shape[0]),borderValue=255)
                    record("fresh",group,n,im,np.full_like(im,255))
        for text in ("+","-","/","×","A","B","S","O","田","目","口","日","1.2","3+4","2/3","A3","3A","0","41","99","二十十","四一",""):
            for angle in (0,3,-3):
                im=render(text,font,angle);record("fresh","negative",None,im,np.full_like(im,255))
        rng=np.random.default_rng(20261213)
        for n in range(10,41):
            q,r=divmod(n,10)
            for text in (str(q)+"十"+(str(r) if r else ""),kanji(q)+"十"+(str(r) if r else "")):
                im=compose(text,test,tp,rng);record("mixed_controls","mixed_id",n,im,np.full_like(im,255))
        rng=np.random.default_rng(50344)
        numbers=rng.permutation(np.arange(1,41)).tolist()
        original=sheet()
        ref,scan=root/"ref.pdf",root/"scan.pdf"
        with fitz.open() as doc:
            page(doc,original,0);doc.save(ref)
        with fitz.open() as doc:
            for i,n in enumerate(numbers):
                im=original.copy()
                patch=compose(str(n) if n%2 else kanji(n),test,tp,rng)
                x0,y0=ROI[0]+15,ROI[1]+15
                im[y0:y0+patch.shape[0],x0:x0+patch.shape[1]]=np.minimum(im[y0:y0+patch.shape[0],x0:x0+patch.shape[1]],patch)
                m=cv2.getRotationMatrix2D(((W-1)/2,(H-1)/2),(0,1.2,-1.8,2.4)[i%4],(1,.99,1.015,1.025)[i%4])
                m[:,2]+=[int(rng.integers(-12,13)),int(rng.integers(-12,13))]
                im=cv2.warpAffine(im,m,(W,H),borderValue=255)
                page(doc,im,180 if i%3==0 else 0)
            doc.save(scan,deflate=True)
        index=0
        def reader(img,reference):
            nonlocal index
            n=numbers[index];index+=1
            return record("registered_pdf","arabic" if n%2 else "kanji",n,img,reference)
        norm=lambda r:(r[0]/W,r[1]/H,r[2]/W,r[3]/H)
        h0=[hashlib.sha256(p.read_bytes()).hexdigest() for p in (ref,scan)]
        report=analyze(ref,[scan],tuple(map(norm,ANCHORS)),number_roi=norm(ROI),dpi=DPI,number_reader=reader)
        assert index==40 and len(report["pages"])==40
        assert all(x["display_points_matrix"] is not None and x["review_required"] for x in report["pages"])
        assert h0==[hashlib.sha256(p.read_bytes()).hexdigest() for p in (ref,scan)]
        # New vertical-first suite; procedural glyphs differ from font training.
        vrng=np.random.default_rng(110503)
        for n in range(1,41):
            for _ in range(2):
                im=augment(vertical_sample(kanji(n),test,tp,font,vrng,True),vrng)
                record("vertical_crops","kanji_vertical",n,im,np.full_like(im,255))
        for text in NEG:
            for _ in range(3):
                im=augment(vertical_sample(text,test,tp,font,vrng,True),vrng)
                record("vertical_crops","negative",None,im,np.full_like(im,255))
        # Include all 40 kanji numbers in registered vertical PDF, plus 20
        # horizontal Arabic pages using the SAME enlarged number ROI.
        vroi=(460,240,730,455)
        vx,vy,vxx,vyy=vroi
        orig=sheet()
        orig[vy:vyy,vx:vxx]=255
        cv2.rectangle(orig,(vx+4,vy+4),(vxx-5,vyy-5),0,2)
        vref,vscan=root/"vref.pdf",root/"vscan.pdf"
        order=[("kanji_vertical",n) for n in range(1,41)]+[("arabic_horizontal",n) for n in range(1,41,2)]
        vrng.shuffle(order)
        with fitz.open() as doc:
            page(doc,orig,0);doc.save(vref)
        with fitz.open() as doc:
            for i,(group,n) in enumerate(order):
                im=orig.copy()
                patch=(vertical_sample(kanji(n),test,tp,font,vrng,True) if group=="kanji_vertical"
                       else compose(str(n),test,tp,vrng))
                x0,y0=vx+(vxx-vx-patch.shape[1])//2,vy+(vyy-vy-patch.shape[0])//2
                assert vx+5<=x0 and vy+5<=y0 and x0+patch.shape[1]<=vxx-5 and y0+patch.shape[0]<=vyy-5
                im[y0:y0+patch.shape[0],x0:x0+patch.shape[1]]=np.minimum(im[y0:y0+patch.shape[0],x0:x0+patch.shape[1]],patch)
                m=cv2.getRotationMatrix2D(((W-1)/2,(H-1)/2),(0,1.2,-1.8,2.4)[i%4],(1,.99,1.015,1.025)[i%4])
                m[:,2]+=[int(vrng.integers(-12,13)),int(vrng.integers(-12,13))]
                page(doc,cv2.warpAffine(im,m,(W,H),borderValue=255),180 if i%3==0 else 0)
            doc.save(vscan,deflate=True)
        vi=0
        def vreader(img,reference):
            nonlocal vi
            group,n=order[vi];vi+=1
            return record("vertical_registered_pdf",group,n,img,reference)
        vh=[hashlib.sha256(p.read_bytes()).hexdigest() for p in (vref,vscan)]
        vr=analyze(vref,[vscan],tuple(map(norm,ANCHORS)),number_roi=norm(vroi),dpi=DPI,number_reader=vreader)
        assert vi==60 and len(vr["pages"])==60
        assert all(p["display_points_matrix"] is not None and p["review_required"] for p in vr["pages"])
        assert vh==[hashlib.sha256(p.read_bytes()).hexdigest() for p in (vref,vscan)]
        # New independent seed; never use these samples for calibration.
        newrng=np.random.default_rng(121305)
        for n in range(1,41):
            for _ in range(3):
                im=vertical_sample(kanji(n),test,tp,font,newrng,True)
                im=augment(im,newrng)
                record("vertical_fresh","kanji_vertical",n,im,np.full_like(im,255))
        for text in NEG+("二十六A","三十六+","二十六4","A二十六","3十6","一一","二二","十十","十六十","二十六六"):
            for _ in range(2):
                im=augment(vertical_sample(text,test,tp,font,newrng,True),newrng)
                record("vertical_fresh","negative",None,im,np.full_like(im,255))
        for suite,count in (("vertical_fresh",120+2*(len(NEG)+10)),("fresh",229),("mixed_controls",62),("registered_pdf",40),("vertical_crops",80+3*len(NEG)),("vertical_registered_pdf",60)):
            for groups in stats[suite].values():
                assert sum(c["total"] for c in groups.values())==count
        single_glyph=None
        if a.lt8_only:
            # Known-boundary glyph test is separate from the 726 ROI regressions.
            # Fixed independent synthetic generator; no calibration or fitting.
            grng=np.random.default_rng(19005)
            examples=[]
            for c in "一二三四五六七八九十":
                for i in range(4):
                    examples.append((c,"procedural",augment(stroke_glyph(c,grng),grng)))
                    examples.append((c,"font",render(c,font,(-5,-2,2,5)[i])))
            for c in ("ニ","ナ","工","エ","口","田","目","日","＋","－","／","×","A","8",""):
                for angle in (-3,0,3):
                    examples.append((c,"negative",render(c,font,angle)))
            single_glyph=glyph_benchmark(examples,lt8)
            assert sum(c["total"] for c in single_glyph["counts"].values())==125
        result=dict(scope="726 synthetic evaluation cases; includes new vertical seed and hard negatives; diagnostic only",
                    train_hashes=hashes,glyph=gm,line=lm,vertical=vm,vertical_b=vbm,sequence_vertical=svm,sequence_horizontal=shm,stats=stats,timings=timings,vertical_errors=vertical_errors,
                    geometry=40,vertical_geometry=60,source_preserved=True,
                    lt8=lt8.receipt if lt8 is not None else None,
                    mode="fixed_lt8_no_training" if a.lt8_only else "trained_comparison",corpus_sha256=corpus_digest.hexdigest(),
                    lt8_reasons=lt8_reasons,lt8_errors=lt8_errors,single_glyph=single_glyph,
                    runtime=dict(torch=torch.__version__,opencv=cv2.__version__,numpy=np.__version__,threads=torch.get_num_threads(),mkldnn=torch.backends.mkldnn.enabled))
        a.report.write_text(json.dumps(result,ensure_ascii=False,indent=2),encoding="utf-8")
        if a.local_sequence_bundle is not None:
            export_bundle(a.local_sequence_bundle,root,svm,shm)
        print("Dedicated comparison:",json.dumps(result,ensure_ascii=True),flush=True)

if __name__=="__main__":
    main()
