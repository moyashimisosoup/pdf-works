"""Isolated Japanese handwriting recognizer comparison; no production imports of OpenVINO.

Only public MNIST test glyphs, procedural kanji, and printed synthetic controls.
No alphabet restrictions, no production fallback, no model redistribution.
"""
import argparse
from collections import Counter
import hashlib
import json
from pathlib import Path
import sys
import time
sys.path.insert(0,str(Path(__file__).resolve().parents[1]/"src"))

import cv2
import numpy as np
from PIL import ImageFont
from openvino import Core
from benchmark_smart_align_mnist import checked,IMAGE_SHA,LABEL_SHA,MODEL_SHA
from evaluate_mixed_numerals import kanji,render
from evaluate_mixed_numerals_stage2 import compose
from pdf_works.core.smart_align.digits import MnistOnnx
from pdf_works.core.smart_align.numerals import NumeralOnnx,propose_numeral
from pdf_works.core.smart_align.number_text import parse_answer_number

OMZ_XML_SHA384="b8cac8a7a57ec8e741d336517e7406333aef866cf5976e28ef44f8f5afb43b116fc657050592229d28a932c9f1ed77c2"
OMZ_BIN_SHA384="2120d799e261f6abbf46215de79592c3c334d955a8220c6e7c74791ce7d6662292080d90df593865c145d40516df6c7b"
CLASS_BLOB="63af82249efb85a1ba8b23bb80f5ce9e7cc9aec7"

def check(path,size,digest):
    if path.stat().st_size!=size or hashlib.sha384(path.read_bytes()).hexdigest()!=digest:
        raise ValueError("unexpected OMZ artifact")

def parse(text):
    try:
        return parse_answer_number(text,maximum=40)
    except ValueError:
        return None

class JapaneseIR:
    def __init__(self,folder):
        xml=folder/"handwritten-japanese-recognition-0001.xml"
        binary=xml.with_suffix(".bin")
        check(xml,97226,OMZ_XML_SHA384)
        check(binary,17035726,OMZ_BIN_SHA384)
        data=(folder/"characters.txt").read_bytes()
        if hashlib.sha1(b"blob "+str(len(data)).encode()+b"\0"+data).hexdigest()!=CLASS_BLOB:
            raise ValueError("unexpected class list")
        self.alphabet=[""]+list("".join(data.decode("utf-8").splitlines()))
        if len(self.alphabet)!=4442 or not set("0123456789一二三四五六七八九十").issubset(self.alphabet):
            raise ValueError("unexpected class list length")
        core=Core()
        model=core.read_model(str(xml),str(binary))
        if len(model.inputs)!=1 or len(model.outputs)!=1 or list(model.input(0).shape)!=[1,1,96,2000] or list(model.output(0).shape)!=[186,1,4442]:
            raise ValueError("unexpected OMZ signature")
        self.compiled=core.compile_model(model,"CPU",{"INFERENCE_NUM_THREADS":2,"PERFORMANCE_HINT":"LATENCY"})
    def __call__(self,image):
        if image.ndim!=2 or image.dtype!=np.uint8 or not 1<=image.size<=500000:
            raise ValueError("invalid image")
        # Match the upstream grayscale, 0..255, fixed-height, right edge pad.
        width=max(1,int(96*image.shape[1]/image.shape[0]))
        if width>2000:
            return ""
        resized=cv2.resize(image,(width,96),interpolation=cv2.INTER_AREA).astype(np.float32)
        tensor=np.pad(resized,((0,0),(0,2000-width)),mode="edge")[None,None]
        out=np.asarray(self.compiled([tensor])[self.compiled.output(0)])
        if out.shape!=(186,1,4442) or not np.isfinite(out).all():
            raise ValueError("unexpected OMZ output")
        tokens=[]
        previous=-1
        for index in np.argmax(out[:,0,:],axis=1):
            i=int(index)
            if i and i!=previous:
                tokens.append(self.alphabet[i])
            previous=i
        return "".join(tokens)

def main():
    p=argparse.ArgumentParser()
    p.add_argument("omz",type=Path)
    p.add_argument("ppocr",type=Path)
    p.add_argument("font",type=Path)
    p.add_argument("mnist",type=Path)
    p.add_argument("report",type=Path)
    args=p.parse_args()
    images=np.frombuffer(checked(args.mnist/"images.gz",IMAGE_SHA,2_000_000)[16:],np.uint8).reshape(10000,28,28)
    labels=np.frombuffer(checked(args.mnist/"labels.gz",LABEL_SHA,10_000)[8:],np.uint8)
    pools=[np.flatnonzero(labels==i) for i in range(10)]
    rng=np.random.default_rng(8052027)
    ppocr=NumeralOnnx(args.ppocr)
    digit=MnistOnnx(args.mnist/"model.onnx",MODEL_SHA)
    omz=JapaneseIR(args.omz)
    font=ImageFont.truetype(str(args.font),52)
    samples=[]
    for n in range(1,41):
        for group,text in (("arabic",str(n)),("kanji",kanji(n))):
            samples.append((group,text,n,compose(text,images,pools,rng)))
    for text in ("","田","A3","3A","四一","99","0","1.2","2+3","2/3","+","-","×","S","二十十"):
        samples.append(("negative",text,None,render(text,font,0)))
    stats={}
    elapsed=Counter()
    rows=[]
    for group,truth,expected,img in samples:
        ref=np.full_like(img,255)
        start=time.perf_counter()
        a=propose_numeral(img,ref,ppocr,digit,maximum=40)
        elapsed["stage8"]+=time.perf_counter()-start
        start=time.perf_counter()
        b=omz(img)
        elapsed["omz"]+=time.perf_counter()-start
        av,bv=parse(a.text or ""),parse(b)
        values={"stage8":av,"omz_raw":bv,"agreement":av if av==bv else None,
                "diagnostic_omz_on_stage8_hold":bv if av is None else av}
        for name,value in values.items():
            c=stats.setdefault(name,{}).setdefault(group,Counter(total=0,correct=0,held=0,wrong=0))
            c["total"]+=1
            c["held" if value is None else "correct" if expected is not None and value==expected else "wrong"]+=1
        rows.append(dict(group=group,truth=truth,expected=expected,stage8=a.text,stage8_reason=a.reason,omz=b))
    report=dict(scope="95 synthetic crops only; not production or genuine human kanji evaluation",
                stats=stats,seconds=dict(elapsed),rows=rows)
    args.report.write_text(json.dumps(report,ensure_ascii=False,indent=2),encoding="utf-8")
    print("OpenVINO comparison:",json.dumps({"stats":stats,"seconds":dict(elapsed)},ensure_ascii=True))
    for row in rows:
        value=parse(row["omz"])
        if value is not None and (row["expected"] is None or value!=row["expected"]):
            print("OMZ WRONG",json.dumps(row,ensure_ascii=True))

if __name__=="__main__":
    main()
