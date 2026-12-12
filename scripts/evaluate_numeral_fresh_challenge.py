"""Fresh-seed synthetic challenge. Not independent human kanji evaluation.

Use held-out procedural seeds, MNIST test digits and printed negative controls.
No student data, no external service, no fixture images written or uploaded.
"""
import argparse
from collections import Counter
import json
from pathlib import Path
import sys

# Same standalone source-checkout convention as evaluate_mixed_numerals.py.
sys.path.insert(0,str(Path(__file__).resolve().parents[1]/"src"))

import cv2
import numpy as np
from PIL import ImageFont
from benchmark_smart_align_mnist import checked,IMAGE_SHA,LABEL_SHA,MODEL_SHA
from evaluate_mixed_numerals import kanji,render
from evaluate_mixed_numerals_stage2 import compose
from pdf_works.core.smart_align.digits import MnistOnnx
from pdf_works.core.smart_align.numerals import NumeralOnnx,propose_numeral,_propose_stage8
from pdf_works.core.smart_align.number_text import parse_answer_number


def main():
    p=argparse.ArgumentParser()
    p.add_argument("model",type=Path)
    p.add_argument("font",type=Path)
    p.add_argument("mnist",type=Path)
    p.add_argument("report",type=Path)
    args=p.parse_args()
    rng=np.random.default_rng(8052026)
    images=np.frombuffer(checked(args.mnist/"images.gz",IMAGE_SHA,2_000_000)[16:],np.uint8).reshape(10000,28,28)
    labels=np.frombuffer(checked(args.mnist/"labels.gz",LABEL_SHA,10_000)[8:],np.uint8)
    pools=[np.flatnonzero(labels==i) for i in range(10)]
    model=NumeralOnnx(args.model)
    mnist=MnistOnnx(args.mnist/"model.onnx",MODEL_SHA)
    font=ImageFont.truetype(str(args.font),52)
    samples=[]
    for num in range(1,41):
        for group,text in (("arabic",str(num)),("kanji",kanji(num))):
            for _ in range(2):
                img=compose(text,images,pools,rng)
                angle=float(rng.uniform(-4,4))
                matrix=cv2.getRotationMatrix2D((img.shape[1]/2,img.shape[0]/2),angle,1)
                img=cv2.warpAffine(img,matrix,(img.shape[1],img.shape[0]),borderValue=255)
                samples.append((group,text,num,img))
    for text in ("+","-","/","×","A","B","S","O","田","目","口","日","1.2","3+4","2/3","A3","3A","0","41","99","二十十","四一",""):
        for angle in (0,3,-3):
            samples.append(("negative",text,None,render(text,font,angle)))
    counts={}
    rows=[]
    for group,text,expected,img in samples:
        ref=np.full_like(img,255)
        row={"group":group,"truth":text,"expected":expected}
        for name,fn in (("stage8",_propose_stage8),("stage9",propose_numeral)):
            x=fn(img,ref,model,mnist,maximum=40)
            got=parse_answer_number(x.text,maximum=40) if x.text else None
            c=counts.setdefault(name,{}).setdefault(group,Counter(total=0,correct=0,held=0,wrong=0))
            c["total"]+=1
            c["held" if got is None else "correct" if expected is not None and got==expected else "wrong"]+=1
            row[name]={"text":x.text,"reason":x.reason}
        rows.append(row)
    result={"scope":"Fresh procedural seed, public MNIST test digits and printed negatives; not genuine handwritten kanji","counts":counts,"rows":rows}
    args.report.write_text(json.dumps(result,ensure_ascii=False,indent=2),encoding="utf-8")
    print("Fresh challenge:",json.dumps(counts,ensure_ascii=True))
    for group in ("arabic","kanji"):
        assert counts["stage9"][group]["correct"]>=counts["stage8"][group]["correct"], "fresh coverage regressed"
    for row in rows:
        got=row["stage9"]["text"]
        if got and (row["expected"] is None or parse_answer_number(got,maximum=40)!=row["expected"]):
            print("Fresh WRONG",json.dumps(row,ensure_ascii=True))


if __name__=="__main__":
    main()
