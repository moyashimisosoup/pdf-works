"""Experimental local sequence inference shared by evaluator and review UI.

No torch, training, network, model bundling or automatic confirmation.
Only explicitly selected, locally trained trusted bundles.
"""
import hashlib
import json
import math
from pathlib import Path
import cv2
import numpy as np
from .digits import DigitSuggestion
from .number_text import parse_answer_number

def _digest(data):
    return hashlib.sha256(data).hexdigest()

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

def _valid_texts(direction):
    if direction=="horizontal":return [str(i) for i in range(1,41)]
    digits="〇一二三四五六七八九"
    out=[]
    for n in range(1,41):
        q,r=divmod(n,10)
        out.append(digits[r] if not q else (digits[q] if q>1 else "")+"十"+(digits[r] if r else ""))
    return out

def _rule(raw):
    if not isinstance(raw,(list,tuple)) or len(raw)!=3 or type(raw[0]) is not int or raw[0]<0:
        raise ValueError("invalid rule")
    if any(type(x) not in (float,int) or not math.isfinite(x) or not 0<=x<=1.1 for x in raw[1:]):
        raise ValueError("invalid thresholds")
    return tuple(raw)

def load_bundle(bundle):
    import onnxruntime as ort
    root=Path(bundle).resolve()
    # In source checkout, require local model data outside the repository.
    checkout=Path(__file__).resolve().parents[4]
    if (checkout/"pyproject.toml").is_file() and (root==checkout or root.is_relative_to(checkout)):
        raise ValueError("local model bundle must stay outside checkout")
    receipt_path=root/"receipt.json"
    if receipt_path.is_symlink() or receipt_path.stat().st_size>100_000:raise ValueError("invalid receipt")
    receipt=json.loads(receipt_path.read_text(encoding="utf-8"))
    if receipt.get("schema")!=1 or set(receipt.get("models",{}))!={"vertical","horizontal"}:
        raise ValueError("invalid bundle schema")
    def load(d):
        m=receipt["models"][d]
        p=root/f"sequence-{d}.onnx"
        if p.is_symlink() or not 1<=p.stat().st_size<=5_000_000:raise ValueError("invalid model file")
        raw=p.read_bytes()
        if m.get("direction")!=d or m.get("alphabet")!=list(ALPHABET) or m.get("bytes")!=len(raw) or m.get("sha256")!=_digest(raw) or m.get("onnx_parity") is not True:
            raise ValueError("model receipt mismatch")
        valid=_valid_texts(d)
        overall=_rule(m["global_rule"])
        rules={k:_rule(v) for k,v in m["classwise_rules"].items()}
        if not set(rules)<=set(valid):raise ValueError("invalid rule classes")
        w,h=(48,160) if d=="vertical" else (160,48)
        opt=ort.SessionOptions();opt.intra_op_num_threads=1;opt.inter_op_num_threads=1
        session=ort.InferenceSession(raw,sess_options=opt,providers=["CPUExecutionProvider"])
        inputs=session.get_inputs();outputs=session.get_outputs()
        if len(inputs)!=1 or inputs[0].name!="ink" or inputs[0].shape!=[1,1,h,w] or inputs[0].type!="tensor(float)" or [o.name for o in outputs]!=["logits","validity"]:
            raise ValueError("invalid model signature")
        def predict(img):
            logits,v=session.run(None,{"ink":canvas(img,w,h)[None,None]})
            if logits.shape!=(1,40,len(ALPHABET)+1) or v.shape!=(1,) or not np.isfinite(logits).all() or not np.isfinite(v).all():return {}
            prob=np.exp(logits[0]-logits[0].max(axis=1,keepdims=True));prob/=prob.sum(axis=1,keepdims=True)
            text,conf=greedy(prob)
            validity=float(1/(1+np.exp(-np.clip(v[0],-50,50))))
            return apply((text,conf,validity),valid,overall,rules)
        return predict
    return load("vertical"),load("horizontal"),{d:receipt["models"][d]["sha256"] for d in ("vertical","horizontal")}

def propose_local_sequence(roi,reference,vertical,horizontal,maximum=40):
    """Use both axes, same classwise merge as local holdout, never truth routing."""
    if (not isinstance(roi,np.ndarray) or roi.ndim!=2 or roi.dtype!=np.uint8
            or roi.shape!=reference.shape or reference.dtype!=np.uint8 or not 1<=roi.size<=500_000):
        raise ValueError("invalid sequence ROI")
    if type(maximum) is not int or not 1<=maximum<=40:
        raise ValueError("local sequence supports numbers 1–40")
    paper=float(np.percentile(reference,90))
    mask=cv2.dilate((reference.astype(np.float32)<paper-35).astype(np.uint8),np.ones((3,3),np.uint8)).astype(bool)
    if mask.mean()>.4:return DigitSuggestion(None,(),"sequence_reference_mask")
    clean=roi.copy();clean[mask]=np.uint8(np.percentile(roi,90))
    if clean.std()<3:return DigitSuggestion(None,(),"sequence_blank")
    v,h=vertical(clean),horizontal(clean)
    text=merge_sequences(v,h)["sequence_mixed"]
    if text is None:return DigitSuggestion(None,(),"sequence_uncertain_or_conflict")
    try:
        parse_answer_number(text,maximum=maximum)
    except ValueError:
        return DigitSuggestion(None,(),"sequence_out_of_range")
    return DigitSuggestion(text,(),"sequence_local_review_required")
