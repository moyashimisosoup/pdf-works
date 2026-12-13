"""Experimental literal CTC sequence OCR with independently trained validity head.

No constrained decoder, no dropping nonnumeric tokens, no runtime download.
Both axes retain upright glyphs. Synthetic training/calibration only.
"""
from collections import Counter
import hashlib
import math
import numpy as np
import cv2
import torch
from torch import nn
import onnxruntime as ort

KANJI="一二三四五六七八九十百千〇零"
DIGITS="0123456789"
OTHER="ABSO田目口日＋／×+-/.四"
# Deduplicate; zero is CTC blank, NOT a printed character.
ALPHABET=tuple(dict.fromkeys(KANJI+DIGITS+OTHER))
TOKENS={ch:i+1 for i,ch in enumerate(ALPHABET)}
INVALID=("", "A","B","S","O","田","目","口","日","+","-","/","×","1.2","3+4","2/3","A3","3A","0","41","99","二十十","四一")
def greedy(prob):
    """Decode literal tokens, preserve repeats separated by blank, never mask alphabet."""
    if prob.ndim!=2 or prob.shape[1]!=len(ALPHABET)+1 or not np.isfinite(prob).all():
        return "",0.
    ids=prob.argmax(1)
    text=[];scores=[];previous=-1
    for t,i in enumerate(ids):
        i=int(i)
        if i!=previous:
            if i:
                text.append(ALPHABET[i-1]);scores.append(float(prob[t,i]))
        elif i:
            scores[-1]=max(scores[-1],float(prob[t,i]))
        previous=i
    return "".join(text),min(scores,default=0.)

class SequenceNet(nn.Module):
    def __init__(self,vertical):
        super().__init__()
        self.vertical=vertical
        self.features=nn.Sequential(nn.Conv2d(1,12,3,padding=1),nn.ReLU(),nn.MaxPool2d(2),
            nn.Conv2d(12,24,3,padding=1),nn.ReLU(),nn.MaxPool2d(2),
            nn.Conv2d(24,32,3,padding=1),nn.ReLU())
        self.temporal=nn.Sequential(nn.Conv1d(32*12,64,1),nn.ReLU(),
            nn.Conv1d(64,64,5,padding=2),nn.ReLU(),
            nn.Conv1d(64,64,5,padding=4,dilation=2),nn.ReLU(),
            nn.Conv1d(64,64,5,padding=8,dilation=4),nn.ReLU())
        self.ctc=nn.Conv1d(64,len(ALPHABET)+1,1)
        self.validity=nn.Linear(128,1)
    def forward(self,x):
        f=self.features(x)
        # Only the feature traversal axis changes, not pixel orientation.
        if self.vertical:f=f.transpose(2,3)
        b,c,short,t=f.shape
        f=self.temporal(f.reshape(b,c*short,t))
        v=self.validity(torch.cat((f.mean(2),f.amax(2)),dim=1)).squeeze(1)
        return self.ctc(f).transpose(1,2),v

def negative_text(valid,other,rng):
    base=valid[int(rng.integers(len(valid)))]
    for _ in range(30):
        kind=int(rng.integers(5))
        char=ALPHABET[int(rng.integers(len(ALPHABET)))]
        pos=int(rng.integers(len(base)+1))
        if kind==0:bad=base[:pos]+char+base[pos:]
        elif kind==1:bad=base+base[int(rng.integers(len(base)))]
        elif kind==2:bad=base[::-1]+char
        elif kind==3:bad=other[int(rng.integers(len(other)))]
        else:bad="".join(ALPHABET[int(rng.integers(len(ALPHABET)))] for _ in range(int(rng.integers(1,6))))
        if bad not in valid:return bad
    return "百千"

def aligned_sample(text,direction,make,pools,rng):
    """Compose upright glyphs with known centers, only for synthetic training.
    Normalize the full row/column once; derive center labels in the same frame.
    No evaluation labels or forced segmentation during inference.
    """
    width,height=(48,160) if direction=="vertical" else (160,48)
    vertical=direction=="vertical"
    parts=[]
    for ch in text:
        im=make(ch,direction,pools,rng)
        yy,xx=np.nonzero(im<220)
        if not len(xx):
            # An unrenderable glyph is not a legitimate labelled image.
            return None
        crop=im[yy.min():yy.max()+1,xx.min():xx.max()+1]
        h,w=crop.shape
        scale=float(rng.uniform(32,42))/max(h,w)
        patch=cv2.resize(crop,(max(1,round(w*scale)),max(1,round(h*scale))))
        parts.append(patch)
    if not parts:
        return np.zeros((height,width),np.float32),np.zeros(40,np.int64)
    # Keep glyphs upright, variable gaps and off-axis drift.
    # Coordinates are known before a single uniform resize into the network frame.
    positions=[];cursor=0
    for patch in parts:
        h,w=patch.shape
        off=int(rng.integers(-4,5))
        positions.append((cursor,off))
        cursor+=(h if vertical else w)+int(rng.integers(5,16))
    long=cursor+8
    raw=np.full((long,56) if vertical else (56,long),255,np.uint8)
    centers=[]
    for patch,(pos,off),ch in zip(parts,positions,text):
        h,w=patch.shape
        y,x=(pos+4,(56-w)//2+off) if vertical else ((56-h)//2+off,pos+4)
        raw[y:y+h,x:x+w]=np.minimum(raw[y:y+h,x:x+w],patch)
        centers.append((y+(h-1)/2 if vertical else x+(w-1)/2,TOKENS[ch]))
    yy,xx=np.nonzero(raw<220)
    y0,y1,x0,x1=yy.min(),yy.max()+1,xx.min(),xx.max()+1
    crop=raw[y0:y1,x0:x1];h,w=crop.shape
    scale=min((height-6)/h,(width-6)/w)
    rw,rh=max(1,round(w*scale)),max(1,round(h*scale))
    dest=cv2.resize(crop,(rw,rh),interpolation=cv2.INTER_AREA if scale<1 else cv2.INTER_LINEAR)
    x,y=(width-rw)//2,(height-rh)//2
    out=np.zeros((height,width),np.float32)
    out[y:y+rh,x:x+rw]=(255-dest)/255.
    targets=np.full(40,-100,np.int64)
    # Labels only at token centers; don't mistake internal stroke gaps for blanks.
    for pos,token in centers:
        axis=(y+(pos-y0+.5)*rh/h-.5) if vertical else (x+(pos-x0+.5)*rw/w-.5)
        t=int(np.clip(round((axis-1.5)/4),0,39))
        if targets[t]!=-100:return None
        targets[t]=token
    # Blank supervision at the padded ends only, if safely separated.
    if targets[0]==-100:targets[0]=0
    if targets[-1]==-100:targets[-1]=0
    return out,targets

def make_data(direction,valid,make,pools,seed,count,neg_count,normalize):
    rng=np.random.default_rng(seed)
    other=[str(n) for n in range(1,41)] if direction=="vertical" else [
        (KANJI[n-1] if n<10 else (KANJI[n//10-1] if n//10>1 else "")+"十"+(KANJI[n%10-1] if n%10 else "")) for n in range(1,41)]
    width,height=(48,160) if direction=="vertical" else (160,48)
    xx=[];texts=[];yy=[];axes=[];alignment=[]
    def add(text,ori,good,aligned):
        # CTC cannot describe a different traversal axis. Such images only
        # train the independent validity head, never a contradictory transcript.
        same=ori==direction
        a=aligned_sample(text,direction,make,pools,rng) if same and aligned else None
        if a is None:
            im=make(text,ori,pools,rng)
            data=normalize(im,width,height)
            target=np.full(40,-100,np.int64)
        else:
            data,target=a
        xx.append(data);texts.append(text);yy.append(float(good))
        axes.append(same);alignment.append(target)
    for text in valid:
        for i in range(count):add(text,direction,True,i%3!=0)
    for j in range(neg_count):
        text=INVALID[j%len(INVALID)] if j%3==0 else negative_text(valid,other,rng)
        if text in valid:text=negative_text(valid,other,rng)
        ori=direction if j%4 else ("horizontal" if direction=="vertical" else "vertical")
        add(text,ori,False,j%3!=0)
    return (torch.from_numpy(np.stack(xx)[:,None]),texts,torch.tensor(yy,dtype=torch.float32),
            torch.tensor(axes,dtype=torch.bool),torch.from_numpy(np.stack(alignment)))

def input_digest(x,texts,y,axes,alignment):
    import json
    h=hashlib.sha256()
    for t in (x,y,axes,alignment):h.update(t.contiguous().numpy().tobytes())
    h.update(json.dumps(texts,ensure_ascii=False,separators=(",",":")).encode("utf-8"))
    return h.hexdigest()

def collect(model,x):
    probs=[];valids=[]
    with torch.no_grad():
        for bx in x.split(128):
            logits,v=model(bx)
            probs.extend(torch.softmax(logits,dim=-1).numpy())
            valids.extend(torch.sigmoid(v).numpy())
    return [(text,conf,float(v)) for p,v in zip(probs,valids) for text,conf in [greedy(p)]]

def calibrate(readings,texts,y,valid):
    # Only calibration inputs, exact literal text and validity; no test tuning.
    pred=np.array([r[0] for r in readings])
    conf=np.array([r[1] for r in readings]);vp=np.array([r[2] for r in readings])
    truth=np.array(texts);positive=y.numpy().astype(bool)
    valid_mask=np.isin(pred,valid)
    good=positive & (pred==truth)
    levels=(.50,.70,.80,.85,.90,.95,.97,.99,.995,.999)
    def select(mask):
        best=(0,1.1,1.1)
        for a in levels:
            for b in levels:
                accepted=mask & (conf>=a) & (vp>=b)
                g=int((accepted&good).sum())
                if not np.any(accepted&~good) and g>=5 and (g,a,b)>best:best=(g,a,b)
        return best
    overall=select(valid_mask)
    rules={k:r for k in valid if (r:=select(pred==k))[0]}
    return overall,rules

def apply(reading,valid,overall,rules):
    text,conf,v=reading
    if text not in valid or not math.isfinite(conf) or not math.isfinite(v):
        return {"literal":text,"raw":None,"global":None,"classwise":None}
    def gate(rule):
        return text if rule and conf>=rule[1] and v>=rule[2] else None
    return {"literal":text,"raw":text,"global":gate(overall),"classwise":gate(rules.get(text))}

def merge_sequences(v,h):
    def merge(key,guard=False):
        a,b=v.get(key),h.get(key)
        if a and b:return None # different script is ambiguous even for equal value
        if guard and ((a and h.get("raw")) or (b and v.get("raw"))):return None
        return a or b
    return {"sequence_mixed":merge("classwise"),"sequence_mixed_guarded":merge("classwise",True),
            "sequence_mixed_global":merge("global",True),"sequence_mixed_raw":merge("raw")}

def train_sequence(direction,valid,make,train_pools,cal_pools,root,seed,normalize):
    torch.manual_seed(seed)
    x,texts,y,axes,alignment=make_data(direction,valid,make,train_pools,seed,160,3200,normalize)
    cx,ct,cy,caxes,calign=make_data(direction,valid,make,cal_pools,seed+1,45,1200,normalize)
    train_digest=input_digest(x,texts,y,axes,alignment)
    calibration_digest=input_digest(cx,ct,cy,caxes,calign)
    model=SequenceNet(direction=="vertical")
    init_digest=hashlib.sha256(b"".join(t.detach().contiguous().numpy().tobytes() for t in model.state_dict().values())).hexdigest()
    opt=torch.optim.AdamW(model.parameters(),lr=.001)
    gen=torch.Generator().manual_seed(seed)
    model.train()
    for epoch in range(12):
        # Curriculum: first learn aligned valid strings, then all negative
        # examples and unaligned views. The holdout is never used here.
        pool=torch.nonzero(y>0,as_tuple=False).flatten() if epoch<3 else torch.arange(len(x))
        for ids in pool[torch.randperm(len(pool),generator=gen)].split(96):
            bx=x[ids];by=y[ids];active=axes[ids]
            opt.zero_grad()
            logits,v=model(bx)
            loss=.7*nn.functional.binary_cross_entropy_with_logits(v,by)
            if active.any():
                active_ids=ids[active]
                bt=[texts[int(i)] for i in active_ids]
                targets=torch.tensor([TOKENS[ch] for text in bt for ch in text],dtype=torch.long)
                lengths=torch.tensor([len(t) for t in bt],dtype=torch.long)
                steps=torch.full((len(bt),),logits.shape[1],dtype=torch.long)
                loss=loss+nn.functional.ctc_loss(logits[active].log_softmax(-1).transpose(0,1),targets,steps,lengths,
                                        blank=0,reduction="mean",zero_infinity=False)
            aux=alignment[ids]
            if (aux!=-100).any():
                loss=loss+.45*nn.functional.cross_entropy(logits.reshape(-1,logits.shape[-1]),aux.reshape(-1),ignore_index=-100)
            if not torch.isfinite(loss):raise ValueError("nonfinite CTC loss")
            loss.backward();nn.utils.clip_grad_norm_(model.parameters(),5.);opt.step()
        print("sequence train",direction,epoch+1,float(loss.detach()),flush=True)
    model.eval()
    readings=collect(model,cx)
    overall,rules=calibrate(readings,ct,cy,valid)
    good=0;wrong=0
    for r,text,positive in zip(readings,ct,cy):
        v=apply(r,valid,overall,rules)["classwise"]
        if v is not None:
            if bool(positive) and v==text:good+=1
            else:wrong+=1
    assert wrong==0
    path=root/f"sequence-{direction}.onnx"
    torch.onnx.export(model,cx[:1],str(path),input_names=["ink"],output_names=["logits","validity"],
                      opset_version=17,dynamo=False)
    opts=ort.SessionOptions();opts.intra_op_num_threads=1;opts.inter_op_num_threads=1
    session=ort.InferenceSession(str(path),sess_options=opts,providers=["CPUExecutionProvider"])
    with torch.no_grad():expected=model(cx[:1])
    actual=session.run(None,{"ink":cx[:1].numpy()})
    for a,b in zip(actual,expected):np.testing.assert_allclose(a,b.numpy(),rtol=1e-3,atol=1e-4)
    width,height=(48,160) if direction=="vertical" else (160,48)
    def predict(img):
        logits,v=session.run(None,{"ink":normalize(img,width,height)[None,None]})
        if logits.shape!=(1,40,len(ALPHABET)+1) or not np.isfinite(logits).all() or not np.isfinite(v).all():
            return {}
        p=np.exp(logits[0]-logits[0].max(axis=1,keepdims=True));p/=p.sum(axis=1,keepdims=True)
        text,conf=greedy(p)
        valid_prob=float(1/(1+np.exp(-np.clip(v[0],-50,50))))
        return apply((text,conf,valid_prob),valid,overall,rules)
    meta=dict(direction=direction,alphabet=ALPHABET,train_count=len(y),calibration_count=len(cy),
              raw_literal_correct=sum(r[0]==t for r,t in zip(readings,ct)),
              raw_positive_correct=sum(r[0]==t and bool(y) for r,t,y in zip(readings,ct,cy)),
              positive_calibration_count=int(cy.sum()),
              train_tensor_sha256=train_digest,calibration_tensor_sha256=calibration_digest,initial_weights_sha256=init_digest,
              alignment_frames=int((alignment!=-100).sum()),ctc_active_examples=int(axes.sum()),
              classwise_calibration_correct=good,global_rule=overall,classwise_rules=rules,
              bytes=path.stat().st_size,sha256=hashlib.sha256(path.read_bytes()).hexdigest(),onnx_parity=True)
    return predict,meta
