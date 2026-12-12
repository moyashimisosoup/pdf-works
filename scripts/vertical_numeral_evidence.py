"""Evaluation-only upright vertical numeral evidence.

Enumerate bounded partitions at ink-free row gaps; never rotate or drop ink,
never coerce symbols to digits. A whole-line reading must match each
unrestricted glyph reading and the exact canonical spelling. An ambiguous
partition returns hold. No production dependency or acceptance claim.
"""
from itertools import combinations
import math
import cv2
import numpy as np

CHARS=frozenset("一二三四五六七八九十")
def kanji(n):
    d="〇一二三四五六七八九"
    if n<10:return d[n]
    q,r=divmod(n,10)
    return (d[q] if q>1 else "")+"十"+(d[r] if r else "")
VALID=frozenset(kanji(n) for n in range(1,41))

def ink_bbox(img):
    if img.size==0 or img.std()<3:return None
    _,ink=cv2.threshold(img,0,255,cv2.THRESH_BINARY_INV+cv2.THRESH_OTSU)
    pts=cv2.findNonZero(ink)
    if pts is None or len(pts)<8:return None
    x,y,w,h=cv2.boundingRect(pts)
    return ink,y,y+h,x,x+w

def partitions(img):
    box=ink_bbox(img)
    if box is None:return []
    ink,y0,y1,x0,x1=box
    if y1-y0>8*(x1-x0) or x1-x0>2.8*(y1-y0):
        # Single horizontal strokes are evaluated separately by the
        # whole-crop recognizer; other candidates need plausible geometry.
        return [(img[y0:y1,x0:x1],)] if y1-y0<=x1-x0 else []
    occupied=np.any(ink[y0:y1,x0:x1]>0,axis=1)
    changes=np.diff(np.pad(occupied.astype(np.int8),(1,1)))
    starts=np.flatnonzero(changes==1);ends=np.flatnonzero(changes==-1)
    gaps=[(int(a+b)//2+y0,int(b-a)) for a,b in zip(ends[:-1],starts[1:])]
    # Too many disjoint stroke rows is an out-of-domain hold, not a partial read.
    if len(gaps)>10:return []
    cuts=sorted(c for c,g in gaps if g>=max(2,round((x1-x0)*.065)))
    out=[]
    for count in range(3):
        for split in combinations(cuts,count):
            bounds=(y0,)+split+(y1,)
            parts=[]
            for a,b in zip(bounds,bounds[1:]):
                block=img[a:b,x0:x1]
                bb=ink_bbox(block)
                if bb is None:break
                _,yy,yyy,xx,xxx=bb
                if yyy-yy>1.9*max(xxx-xx,x1-x0):break
                parts.append(block[yy:yyy,xx:xxx])
            if len(parts)==count+1:out.append(tuple(parts))
    return out

def upright_tile(img):
    h,w=img.shape
    scale=42/max(h,w)
    rh,rw=max(1,round(h*scale)),max(1,round(w*scale))
    tile=np.full((56,56),255,np.uint8)
    y,x=(56-rh)//2,(56-rw)//2
    tile[y:y+rh,x:x+rw]=cv2.resize(img,(rw,rh))
    return tile

def good(reading,text,minimum):
    return reading.text.strip()==text and math.isfinite(reading.score) and minimum<=reading.score<=1

def vertical_evidence(img,recognize,glyph=None):
    if not isinstance(img,np.ndarray) or img.ndim!=2 or img.dtype!=np.uint8 or not 1<=img.size<=500000:
        raise ValueError("invalid vertical ROI")
    hypotheses=partitions(img)
    valid=set(); cache={}
    for parts in hypotheses:
        chars=[];tiles=[]
        for part in parts:
            tile=upright_tile(part)
            key=tile.tobytes()
            if key not in cache:
                reading=recognize(tile)
                text=reading.text.strip()
                # CNN may veto a conflict but cannot convert a symbol.
                other=glyph(tile) if glyph is not None else None
                cache[key]=(text,reading.score,other)
            text,score,other=cache[key]
            if text not in CHARS or len(text)!=1 or not math.isfinite(score) or not .85<=score<=1 or other is not None and other!=text:
                break
            chars.append(text);tiles.append(tile)
        if len(chars)!=len(parts):continue
        text="".join(chars)
        if text not in VALID:continue
        line=np.concatenate(tiles,axis=1)
        reading=recognize(line)
        if good(reading,text,.85):
            valid.add(text)
    return {"text":next(iter(valid)) if len(valid)==1 else None,
            "hypotheses":len(hypotheses),"conflicts":len(valid)>1}
