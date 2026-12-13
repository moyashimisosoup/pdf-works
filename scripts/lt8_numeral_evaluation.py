"""Evaluation only: LT8 single glyph inference with literal, unrestricted labels.

Never normalize a kana/symbol to a numeral; do not use truth to route.
No ETL raw records, network access, training or product packaging here.
"""
import hashlib
import json
from pathlib import Path
import math
import numpy as np
from PIL import Image
from vertical_numeral_evidence import partitions,VALID,CHARS,ink_bbox

REVISION="7e4fa1096b1fd4dc1afb9f8ffc5b9d936adb2839"
MODEL_SHA="5db35edaf98b482e3e1c6e62edc6d78daf0e7d72720509ddff4aee08b707ce1d"
def digest(b):return hashlib.sha256(b).hexdigest()

def prepare(img):
    if not isinstance(img,np.ndarray) or img.ndim!=2 or img.dtype!=np.uint8 or not 1<=img.size<=500000:
        raise ValueError("invalid grayscale crop")
    h,w=img.shape
    side=max(h,w)
    # Preserve aspect and actual paper tone; no rotation or numeric class filter.
    im=Image.new("L",(side,side),int(np.median(img)))
    im.paste(Image.fromarray(img),((side-w)//2,(side-h)//2))
    return np.asarray(im.resize((128,128),Image.Resampling.BILINEAR),np.float32)[None,None]

def read_labels(raw):
    rows=json.loads(raw)
    if not isinstance(rows,list) or len(rows)!=3082:raise ValueError("label count mismatch")
    chars=[row["char"] for row in rows]
    if any(not isinstance(c,str) or len(c)!=1 for c in chars) or len(set(chars))!=3082 or not CHARS<=set(chars):
        raise ValueError("label contract mismatch")
    return chars

class LT8:
    def __init__(self,root):
        import onnxruntime as ort
        root=Path(root)
        raw=(root/"model.fp16.onnx").read_bytes()
        labels=(root/"labels.json").read_bytes()
        if len(raw)>20_000_000 or digest(raw)!=MODEL_SHA or len(labels)>500_000:raise ValueError("LT8 model/labels receipt mismatch")
        self.chars=read_labels(labels)
        opt=ort.SessionOptions();opt.intra_op_num_threads=1;opt.inter_op_num_threads=1
        self.session=ort.InferenceSession(raw,sess_options=opt,providers=["CPUExecutionProvider"])
        ins=self.session.get_inputs();outs=self.session.get_outputs()
        if len(ins)!=1 or ins[0].name!="input" or ins[0].shape[1:]!=[1,128,128] or ins[0].type!="tensor(float)" or len(outs)!=1 or outs[0].name!="logits" or outs[0].shape[-1]!=3082:
            raise ValueError("LT8 graph signature mismatch")
        self.receipt=dict(repo="LT8/japanese-handwriting-onnx",revision=REVISION,model_sha256=digest(raw),labels_sha256=digest(labels),scope="synthetic evaluation only; no weight redistribution")
    def __call__(self,img):
        logits=self.session.run(["logits"],{"input":prepare(img)})[0]
        if logits.shape!=(1,3082) or not np.isfinite(logits).all():return "",0.
        p=logits[0].astype(np.float64);p=np.exp(p-p.max());p/=p.sum()
        i=int(p.argmax());return self.chars[i],float(p[i])

def recognize_vertical(img,predict,minimum=.7):
    # Existing ink-conserving partition enumerator; no whole-line LT8 call.
    # Keep paper margin for a single stroke: tight crops can be all ink.
    if ink_bbox(img) is None:return None
    candidates=set();cache={}
    for parts in partitions(img):
        chars=[]
        for part in parts:
            # pad with estimated original paper, not the median of a tight ink crop
            paper=int(np.percentile(img,90))
            pad=max(4,round(max(part.shape)*.2))
            patch=np.pad(part,pad,constant_values=paper)
            key=(patch.shape,patch.tobytes())
            if key not in cache:cache[key]=predict(patch)
            c,p=cache[key]
            if c not in CHARS or not math.isfinite(p) or not minimum<=p<=1:break
            chars.append(c)
        if len(chars)==len(parts):
            text="".join(chars)
            if text in VALID:candidates.add(text)
    return next(iter(candidates)) if len(candidates)==1 else None

def combine(literal,v,h,baseline):
    # Each route is diagnostic, not a shipping choice. Do not force-match scripts.
    vc=v.get("classwise");hc=h.get("classwise");vr=v.get("raw")
    agree=literal if literal and literal==vc and not hc else None
    supported=literal if literal and literal==vr and not hc else None
    # Only a calibrated horizontal candidate may enter this mixed route.
    arabic=hc if hc and not literal and not vc else None
    # Conflict with baseline is counted as a separate, stricter variant.
    mixed=agree or arabic
    return {"lt8_vertical":literal,"lt8_ctc_agree":agree,"lt8_ctc_raw_support":supported,
            "lt8_mixed_agree":mixed,"lt8_mixed_support":supported or arabic,
            "lt8_mixed_baseline_guard":mixed if not baseline or baseline==mixed else None}
