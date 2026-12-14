"""Evaluation only: LT8 single glyph inference with literal, unrestricted labels.

Never normalize a kana/symbol to a numeral; do not use truth to route.
No ETL raw records, network access, training or product packaging here.
"""
import hashlib
import json
from pathlib import Path
import math
import numpy as np
import cv2
from PIL import Image
from vertical_numeral_evidence import partitions,VALID,CHARS,ink_bbox

REVISION="7e4fa1096b1fd4dc1afb9f8ffc5b9d936adb2839"
MODEL_SHA="5db35edaf98b482e3e1c6e62edc6d78daf0e7d72720509ddff4aee08b707ce1d"
LABEL_SHA="aa1aad5748608ab129181118aaedefacfed8b5d09174f3f15cf6a92ad4281233"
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
        if len(raw)>20_000_000 or digest(raw)!=MODEL_SHA or len(labels)>500_000 or digest(labels)!=LABEL_SHA:raise ValueError("LT8 model/labels receipt mismatch")
        self.chars=read_labels(labels)
        opt=ort.SessionOptions();opt.intra_op_num_threads=1;opt.inter_op_num_threads=1
        self.session=ort.InferenceSession(raw,sess_options=opt,providers=["CPUExecutionProvider"])
        ins=self.session.get_inputs();outs=self.session.get_outputs()
        if len(ins)!=1 or ins[0].name!="input" or ins[0].shape[1:]!=[1,128,128] or ins[0].type!="tensor(float)" or len(outs)!=1 or outs[0].name!="logits" or outs[0].shape[-1]!=3082:
            raise ValueError("LT8 graph signature mismatch")
        self.receipt=dict(repo="LT8/japanese-handwriting-onnx",revision=REVISION,model_sha256=digest(raw),labels_sha256=digest(labels),scope="synthetic evaluation only; no weight redistribution")
    def top(self,img):
        logits=self.session.run(["logits"],{"input":prepare(img)})[0]
        if logits.shape!=(1,3082) or not np.isfinite(logits).all():return []
        p=logits[0].astype(np.float64);p=np.exp(p-p.max());p/=p.sum()
        return [(self.chars[int(i)],float(p[i])) for i in np.argsort(-p,kind="stable")[:5]]
    def __call__(self,img):
        top=self.top(img)
        return top[0] if top else ("",0.)

def vertical_diagnostics(img,predict,levels=(.5,.7,.85),margin=.2):
    """One unrestricted inference per distinct tile; compare predeclared thresholds.
    All ink retained by partitioning; never choose a reading by ground truth.
    A rejected or ambiguous hypothesis is not silently converted into a numeral.
    """
    if ink_bbox(img) is None:return {"candidates":{},"reason":"blank_or_no_ink"}
    hypotheses=partitions(img)
    if not hypotheses:return {"candidates":{},"reason":"no_partition"}
    levels=tuple(sorted(set(levels)|{.7}))
    candidates={level:set() for level in levels};cache={}
    invalid_top=0;low=0
    paper=int(np.percentile(img,90))
    for parts in hypotheses:
        chars=[];scores=[]
        for part in parts:
            pad=max(4,round(max(part.shape)*margin))
            patch=np.pad(part,pad,constant_values=paper)
            key=(patch.shape,patch.tobytes())
            if key not in cache:cache[key]=predict(patch)
            c,p=cache[key]
            if c not in CHARS or not math.isfinite(p) or not 0<=p<=1:
                invalid_top+=1;break
            chars.append(c);scores.append(p)
        if len(chars)!=len(parts):continue
        text="".join(chars)
        if text not in VALID:continue
        if min(scores)<.7:low+=1
        for level in levels:
            if min(scores)>=level:candidates[level].add(text)
    main=candidates[.7]
    reason=("unique" if len(main)==1 else "ambiguous" if len(main)>1 else
            "low_confidence" if low else "non_numeral_or_grammar" if invalid_top else "invalid_grammar")
    return {"candidates":{str(k):sorted(v) for k,v in candidates.items()},"reason":reason}

def unique(d,level):
    items=d.get("candidates",{}).get(str(level),[])
    return items[0] if len(items)==1 else None

def recognize_vertical(img,predict,minimum=.7):
    if not math.isfinite(minimum) or not 0<=minimum<=1:return None
    return unique(vertical_diagnostics(img,predict,levels=(minimum,.7)),minimum)

def fixed_routes(d,baseline):
    lo,mid,hi=(unique(d,t) for t in (.5,.7,.85))
    # Stage9 remains separate; an explicit different spelling is not agreement.
    arabic=baseline if baseline and baseline.isascii() and baseline.isdigit() and 1<=int(baseline)<=40 else None
    # If any .5 hypothesis exists, don't treat the input as unambiguously Arabic.
    any_vertical=bool(d.get("candidates",{}).get("0.5"))
    mixed=mid if mid and not arabic else arabic if arabic and not any_vertical else None
    return {"lt8_fixed_50":lo,"lt8_fixed_70":mid,"lt8_fixed_85":hi,
            "lt8_fixed_baseline_agree":mid if mid and mid==baseline else None,
            "lt8_fixed_mixed":mixed,
            "lt8_fixed_mixed_guard":mixed if not baseline or baseline==mixed else None}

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

def deskew_view(img):
    """Select small rotation by row whitespace, not by a numeral prediction.
    Expanded canvas; no clipping, no erasing, upright glyphs remain upright.
    A single glyph/short horizontal mark is not forcibly deskewed.
    """
    box=ink_bbox(img)
    if box is None:return img,0
    _,y0,y1,x0,x1=box
    if (y1-y0)<1.25*(x1-x0):return img,0
    h,w=img.shape
    # Bounded resource use and original median paper tone.
    side=int(math.ceil(math.hypot(h,w)))+4
    if side*side>500000:return img,0
    paper=int(np.percentile(img,90))
    canvas=np.full((side,side),paper,np.uint8)
    y,x=(side-h)//2,(side-w)//2
    canvas[y:y+h,x:x+w]=img
    def score(view):
        b=ink_bbox(view)
        if b is None:return -1.
        ink,a,z,c,d=b
        rows=(ink[a:z,c:d]>0).sum(axis=1).astype(float)
        # A projection concentration score, independent of recognition/labels.
        return float(np.dot(rows,rows)/max(1.,rows.sum()**2))
    best=img;angle=0;base=score(img);best_score=base
    for degrees in (-8,-4,4,8):
        matrix=cv2.getRotationMatrix2D(((side-1)/2,(side-1)/2),degrees,1)
        view=cv2.warpAffine(canvas,matrix,(side,side),flags=cv2.INTER_LINEAR,borderValue=paper)
        v=score(view)
        if v>best_score*1.015:best,angle,best_score=view,degrees,v
    return best,angle

def layout_views(img,predict,base):
    """Full-ink views as separate diagnostics; never tune to evaluation labels."""
    names=("lt8_margin_small","lt8_margin_large","lt8_deskew","lt8_layout_consensus","lt8_layout_support")
    if img is None:return dict.fromkeys(names)
    if ink_bbox(img) is None:return dict.fromkeys(names)
    small=vertical_diagnostics(img,predict,margin=.1)
    large=vertical_diagnostics(img,predict,margin=.4)
    rotated,angle=deskew_view(img)
    desk=vertical_diagnostics(rotated,predict) if angle else base
    all_views=(base,small,large,desk)
    # Do not manufacture consensus by counting the same original view twice.
    votes=(base,small,large,desk) if angle else (base,small,large)
    mid=[unique(v,.7) for v in votes]
    low_union={c for v in all_views for c in v.get("candidates",{}).get("0.5",[])}
    # An alternative plausible spelling blocks the combined route.
    candidate=next(iter(low_union)) if len(low_union)==1 else None
    strict=candidate if candidate and all(c==candidate for c in mid) else None
    support=candidate if candidate and sum(c==candidate for c in mid)>=2 else None
    return {"lt8_margin_small":unique(small,.7),"lt8_margin_large":unique(large,.7),
            "lt8_deskew":unique(desk,.7),"lt8_layout_consensus":strict,"lt8_layout_support":support}

def glyph_benchmark(examples,model):
    """Known-boundary synthetic glyphs; report top-5 diagnostically, not rescue."""
    from collections import Counter
    counts={};confusion=Counter()
    for literal,group,img in examples:
        c=counts.setdefault(group,Counter(total=0,top1=0,top5=0,accepted_correct=0,held=0,wrong=0))
        top=model.top(img);pred,prob=top[0] if top else ("",0.)
        c["total"]+=1
        if group!="negative":
            c["top1"]+=int(pred==literal)
            c["top5"]+=int(literal in [p[0] for p in top])
        accepted=pred in CHARS and prob>=.7 and ink_bbox(img) is not None
        if not accepted:c["held"]+=1
        elif group!="negative" and pred==literal:c["accepted_correct"]+=1
        else:c["wrong"]+=1
        if pred!=literal or group=="negative" and accepted:
            confusion[f"{group}/{literal or 'BLANK'}/{pred or 'NONE'}"]+=1
    return {"scope":"known-boundary synthetic single glyphs, not ETL or writer holdout",
            "counts":counts,"confusion":confusion}
