"""Experimental literal CTC sequence OCR with independently trained validity head.

No constrained decoder, no dropping nonnumeric tokens, no runtime download.
Both axes retain upright glyphs. Synthetic training/calibration only.
"""
from collections import Counter
import hashlib
import math
import numpy as np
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

def make_data(direction,valid,make,pools,seed,count,neg_count,normalize):
    rng=np.random.default_rng(seed)
    other=[str(n) for n in range(1,41)] if direction=="vertical" else [
        (KANJI[n-1] if n<10 else (KANJI[n//10-1] if n//10>1 else "")+"十"+(KANJI[n%10-1] if n%10 else "")) for n in range(1,41)]
    width,height=(48,160) if direction=="vertical" else (160,48)
    xx=[];texts=[];yy=[]
    def add(text,ori,good):
        im=make(text,ori,pools,rng)
        xx.append(normalize(im,width,height))
        texts.append(text);yy.append(float(good))
    for text in valid:
        for _ in range(count):add(text,direction,True)
    for j in range(neg_count):
        text=INVALID[j%len(INVALID)] if j%3==0 else negative_text(valid,other,rng)
        if text in valid:text=negative_text(valid,other,rng)
        # Competing orientation/script and actual invalid literal sequences.
        ori=direction if j%3 else ("horizontal" if direction=="vertical" else "vertical")
        add(text,ori,False)
    return torch.from_numpy(np.stack(xx)[:,None]),texts,torch.tensor(yy,dtype=torch.float32)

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
    x,texts,y=make_data(direction,valid,make,train_pools,seed,160,3200,normalize)
    cx,ct,cy=make_data(direction,valid,make,cal_pools,seed+1,45,1200,normalize)
    model=SequenceNet(direction=="vertical")
    opt=torch.optim.AdamW(model.parameters(),lr=.001)
    gen=torch.Generator().manual_seed(seed)
    model.train()
    for epoch in range(10):
        for ids in torch.randperm(len(x),generator=gen).split(96):
            bx=x[ids];by=y[ids];bt=[texts[int(i)] for i in ids]
            targets=torch.tensor([TOKENS[ch] for text in bt for ch in text],dtype=torch.long)
            lengths=torch.tensor([len(t) for t in bt],dtype=torch.long)
            opt.zero_grad()
            logits,v=model(bx)
            steps=torch.full((len(ids),),logits.shape[1],dtype=torch.long)
            loss=nn.functional.ctc_loss(logits.log_softmax(-1).transpose(0,1),targets,steps,lengths,
                                        blank=0,reduction="mean",zero_infinity=False)
            loss=loss+.7*nn.functional.binary_cross_entropy_with_logits(v,by)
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
              classwise_calibration_correct=good,global_rule=overall,classwise_rules=rules,
              bytes=path.stat().st_size,sha256=hashlib.sha256(path.read_bytes()).hexdigest(),onnx_parity=True)
    return predict,meta
