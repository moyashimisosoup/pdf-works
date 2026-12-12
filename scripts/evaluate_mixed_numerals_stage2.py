"""Stage 2: diagnostic comparison; no production inference or release.

Real public MNIST digit crops + procedurally drawn kanji (not human handwriting).
No student data or image files exported. All proposals require manual review.
"""
from __future__ import annotations

import argparse
from collections import Counter
from pathlib import Path
import json
import struct
import time

from evaluate_mixed_numerals import (
    MODEL_SHA256, decode, tensor, render, kanji, cases, candidate, parse_answer_number,
    cv2, np, ort, ImageFont, hashlib,
)
from benchmark_smart_align_mnist import MODEL_SHA, IMAGE_SHA, LABEL_SHA, checked
from pdf_works.core.smart_align.digits import MnistOnnx, propose_number
from pdf_works.core.smart_align.numerals import NumeralOnnx, propose_numeral, _propose_multiview

STROKES = {
    "一": [[(9,24),(43,23)]],
    "二": [[(13,15),(38,15)],[(7,34),(45,33)]],
    "三": [[(12,10),(39,10)],[(15,24),(37,24)],[(6,39),(45,39)]],
    "四": [[(8,8),(9,42)],[(8,8),(43,8),(43,42),(9,42)],[(21,10),(20,23),(13,30)],[(29,10),(29,26),(36,27)]],
    "五": [[(10,9),(42,9)],[(21,9),(17,32)],[(12,22),(36,22),(34,40)],[(7,40),(45,40)]],
    "六": [[(23,5),(28,11)],[(8,17),(43,17)],[(20,26),(9,40)],[(31,27),(43,40)]],
    "七": [[(7,21),(43,15)],[(24,6),(23,37),(29,42),(43,39)]],
    "八": [[(20,13),(17,26),(7,41)],[(31,12),(34,27),(45,40)]],
    "九": [[(23,6),(22,25),(10,42)],[(8,17),(34,16),(32,37),(38,43),(45,37)]],
    "十": [[(6,23),(46,23)],[(26,5),(25,45)]],
    "〇": [[(25,6),(11,11),(6,25),(11,39),(25,45),(39,39),(45,25),(39,11),(25,6)]],
}


def stroke_glyph(ch, rng):
    image = np.full((52,52),255,np.uint8)
    shift = rng.integers(-2,3,size=2)
    for line in STROKES[ch]:
        points = np.asarray(line) + shift + rng.integers(-2,3,size=(len(line),2))
        cv2.polylines(image,[points.astype(np.int32)],False,int(rng.integers(10,90)),int(rng.integers(2,5)),cv2.LINE_AA)
    return image


def compose(text, images, pools, rng):
    parts=[]
    for ch in text:
        if ch in "0123456789":
            patch=255-images[rng.choice(pools[int(ch)])]
            patch=cv2.resize(patch,(44,44),interpolation=cv2.INTER_LINEAR)
            patch=cv2.copyMakeBorder(patch,4,4,4,4,cv2.BORDER_CONSTANT,value=255)
        else:
            patch=stroke_glyph(ch,rng)
        parts.append(patch)
    return np.pad(np.concatenate(parts,axis=1),((8,8),(8,8)),constant_values=255)


def separated(image, recognize):
    # An independent experimental decoder. No forced class masks or symbol replacement.
    if image.std()<3:
        return "",0.0
    _, ink=cv2.threshold(image,0,255,cv2.THRESH_BINARY_INV+cv2.THRESH_OTSU)
    edges=np.diff(np.pad(np.any(ink>0,axis=0).astype(np.int8),(1,1)))
    spans=list(zip(np.flatnonzero(edges==1),np.flatnonzero(edges==-1)))
    if not 1<=len(spans)<=4:
        return "",0.0
    out=[]
    for a,b in spans:
        if b-a<3 or np.count_nonzero(ink[:,a:b])<10:
            return "",0.0
        crop=np.pad(image[:,a:b],((0,0),(8,8)),constant_values=255)
        text,score=recognize(crop)
        if len(text)!=1 or text not in "0123456789０１２３４５６７８９〇零一二三四五六七八九十百千":
            return "",0.0
        out.append((text,score))
    return "".join(x[0] for x in out),min(x[1] for x in out)


def agree(a,b):
    return a if a is not None and a==b else None


def main():
    p=argparse.ArgumentParser()
    p.add_argument("model",type=Path)
    p.add_argument("font",type=Path)
    p.add_argument("mnist",type=Path)
    p.add_argument("report",type=Path)
    args=p.parse_args()
    if hashlib.sha256(args.model.read_bytes()).hexdigest()!=MODEL_SHA256:
        raise ValueError("model hash mismatch")
    opts=ort.SessionOptions()
    opts.intra_op_num_threads=2
    opts.inter_op_num_threads=1
    sess=ort.InferenceSession(str(args.model),sess_options=opts,providers=["CPUExecutionProvider"])
    inp=sess.get_inputs()[0]
    alphabet=[""]+sess.get_modelmeta().custom_metadata_map["character"].splitlines()+[" "]
    def recognize(image):
        return decode(sess.run(None,{inp.name:tensor(image,inp.shape)})[0],alphabet)
    digit=MnistOnnx(args.mnist/"model.onnx",MODEL_SHA)
    routed_model=NumeralOnnx(args.model)
    raw=checked(args.mnist/"images.gz",IMAGE_SHA,2_000_000)
    labels=checked(args.mnist/"labels.gz",LABEL_SHA,10_000)
    if struct.unpack(">4I",raw[:16])!=(2051,10000,28,28) or struct.unpack(">2I",labels[:8])!=(2049,10000):
        raise ValueError("unexpected MNIST headers")
    images=np.frombuffer(raw[16:],np.uint8).reshape(10000,28,28)
    y=np.frombuffer(labels[8:],np.uint8)
    pools=[np.flatnonzero(y==i) for i in range(10)]
    rng=np.random.default_rng(44)
    font=ImageFont.truetype(str(args.font),52)
    samples=[(group,text,expect,render(text,font,angle),None) for group,text,expect,angle in cases()]
    for n in range(1,41):
        forms=[("mnist",str(n)),("procedural_kanji",kanji(n))]
        if n>=10:
            q,r=divmod(n,10)
            forms.extend([("procedural_mixed",str(q)+"十"+(str(r) if r else "")),
                          ("procedural_mixed_reverse",kanji(q)+"十"+(str(r) if r else ""))])
        for group,text in forms:
            for _ in range(2):
                img=compose(text,images,pools,rng)
                samples.append((group,text,n,img,None))
                if group in ("procedural_kanji","procedural_mixed"):
                    ref=np.full_like(img,255)
                    cv2.line(ref,(1,5),(img.shape[1]-2,5),40,2)
                    cv2.line(ref,(1,img.shape[0]-5),(img.shape[1]-2,img.shape[0]-5),40,2)
                    samples.append((group+"_border",text,n,np.minimum(img,ref),ref))
    rows=[]
    stats={}
    routed_stats={}
    baseline_stats={}
    reasons=Counter()
    start=time.perf_counter()
    for group,text,expected,img,reference in samples:
        working=img.copy()
        if reference is not None:
            mask=cv2.dilate((reference<220).astype(np.uint8),np.ones((3,3),np.uint8)).astype(bool)
            working[mask]=255
        t=time.perf_counter()
        line=recognize(working)
        seg=separated(working,recognize)
        raw_line=recognize(img) if reference is not None else line
        mn=propose_number(working,digit,max_digits=4)
        mnv=candidate(mn.text or "",min(mn.scores,default=0.0),0.85)
        row=dict(group=group,text=text,expected=expected,line=line,separated=seg,raw_line=raw_line,mnist=mn.text,ms=(time.perf_counter()-t)*1000)
        routed=propose_numeral(img, reference if reference is not None else np.full_like(img,255),
                              routed_model,digit,maximum=40)
        routed_value=parse_answer_number(routed.text,maximum=40) if routed.text else None
        rc=routed_stats.setdefault(group,Counter(total=0,correct=0,held=0,wrong=0))
        rc["total"]+=1
        rc["held" if routed_value is None else "correct" if routed_value==expected else "wrong"]+=1
        old=_propose_multiview(img, reference if reference is not None else np.full_like(img,255),
                          routed_model,digit,maximum=40)
        old_value=parse_answer_number(old.text,maximum=40) if old.text else None
        bc=baseline_stats.setdefault(group,Counter(total=0,correct=0,held=0,wrong=0))
        bc["total"]+=1
        bc["held" if old_value is None else "correct" if old_value==expected else "wrong"]+=1
        reasons[group+" / "+routed.reason]+=1
        row.update(routed=routed.text,routed_reason=routed.reason,baseline=old.text,baseline_reason=old.reason)
        if routed_value is not None and routed_value!=expected:
            print("WRONG",json.dumps(row,ensure_ascii=True))
        rows.append(row)
        for threshold in (0.7,0.85,0.95):
            a=candidate(*line,threshold)
            b=candidate(*seg,threshold)
            rawv=candidate(*raw_line,threshold)
            consensus=agree(a,b)
            # A conflicting usable raw or MNIST result prevents a consensus proposal.
            safe=consensus
            if (rawv is not None and rawv!=safe) or (mnv is not None and mnv!=safe):
                safe=None
            for name,value in (("line",a),("separated",b),("line_segment_agree",consensus),("conflict_hold",safe),("mnist",mnv)):
                count=stats.setdefault(str(threshold),{}).setdefault(group,{}).setdefault(name,Counter(total=0,correct=0,held=0,wrong=0))
                count["total"]+=1
                count["held" if value is None else "correct" if value==expected else "wrong"]+=1
    report=dict(samples=len(rows),elapsed_seconds=time.perf_counter()-start,stats=stats,routed_stats=routed_stats,baseline_stats=baseline_stats,reasons=reasons,rows=rows,
                scope="Public isolated handwritten MNIST digits, synthetic stroke kanji, printed forms and nonoverlapping artificial borders; not human handwritten kanji or PDF E2E.")
    args.report.write_text(json.dumps(report,ensure_ascii=False,indent=2),encoding="utf-8")
    print(json.dumps({k:v for k,v in report.items() if k not in ("rows","stats","routed_stats","baseline_stats","reasons")},ensure_ascii=True))
    for group,methods in stats["0.85"].items():
        print(group,json.dumps(methods,ensure_ascii=True))
    print("Stage 7 baseline:",json.dumps(baseline_stats,ensure_ascii=True))
    print("Stage 8 routed results:",json.dumps(routed_stats,ensure_ascii=True))
    print("Stage 8 hold reasons:",json.dumps(reasons,ensure_ascii=True))
    for group in ("arabic","fullwidth","mnist","procedural_kanji","procedural_kanji_border"):
        assert routed_stats[group]["correct"]>=baseline_stats[group]["correct"], "coverage regression"
    print("Mixed baseline raw predictions (escaped):")
    for row in rows:
        if row["group"]=="mixed_print":
            print(json.dumps({k:row[k] for k in ("text","expected","line","separated")},ensure_ascii=True))


if __name__=="__main__":
    main()
