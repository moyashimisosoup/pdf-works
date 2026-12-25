"""Isolated English PP-OCRv5 comparison, not a production fallback."""
import argparse
from collections import Counter
import hashlib
import json
import math
from pathlib import Path
import sys
import time
from tempfile import TemporaryDirectory
sys.path.insert(0,str(Path(__file__).resolve().parents[1]/"src"))
import cv2
import fitz
import numpy as np
import onnxruntime as ort
from PIL import ImageFont
from benchmark_smart_align_mnist import checked,IMAGE_SHA,LABEL_SHA,MODEL_SHA
from benchmark_smart_align_batch import W,H,DPI,ANCHORS,ROI,sheet,page
from evaluate_mixed_numerals import kanji,render,decode,tensor
from evaluate_mixed_numerals_stage2 import compose
from pdf_works.core.smart_align.digits import MnistOnnx,propose_with_reference,normalize_digit
from pdf_works.core.smart_align.numerals import NumeralOnnx,LineReading,propose_numeral,_tight_crop,KANJI,ARABIC,FULLWIDTH_TO_ASCII
from pdf_works.core.smart_align.number_text import parse_answer_number
from pdf_works.core.smart_align.pdf_probe import analyze

EN_SHA="c3461add59bb4323ecba96a492ab75e06dda42467c9e3d0c18db5d1d21924be8"

# PaddlePaddle/en_PP-OCRv5_mobile_rec inference.yml:
# RecResizeImg [3, 48, 320], BGR, CTCLabelDecode.
# RapidOCR multilingual ONNX exports can declare a dynamic height.
def english_input_shape(shape):
    def dynamic(dim):
        return dim is None or isinstance(dim,str)
    if len(shape)!=4 or shape[1]!=3 or not (shape[0]==1 or dynamic(shape[0])):
        raise ValueError(f"unexpected English OCR NCHW signature: {shape}")
    if not (shape[2]==48 or dynamic(shape[2])):
        raise ValueError(f"unexpected English OCR height: {shape}")
    if not (dynamic(shape[3]) or isinstance(shape[3],int) and 32<=shape[3]<=2048):
        raise ValueError(f"unexpected English OCR width: {shape}")
    return [1,3,48,shape[3]]


def signature_self_test():
    assert english_input_shape(["batch",3,"?","width"])==[1,3,48,"width"]
    assert english_input_shape([None,3,None,None])==[1,3,48,None]
    assert english_input_shape([1,3,48,320])==[1,3,48,320]
    for bad in ([1,48,320,3],[1,3,32,320],[2,3,48,320],[1,3,48,4096],[1,3,48]):
        try:
            english_input_shape(bad)
        except ValueError:
            continue
        raise AssertionError(f"invalid signature accepted: {bad}")


class EnglishOnnx:
    def __init__(self,path):
        if not 1<=path.stat().st_size<=30_000_000:
            raise ValueError("unexpected English model size")
        data=path.read_bytes()
        if hashlib.sha256(data).hexdigest()!=EN_SHA:
            raise ValueError("English OCR digest mismatch")
        opts=ort.SessionOptions()
        opts.intra_op_num_threads=2
        opts.inter_op_num_threads=1
        self.session=ort.InferenceSession(data,sess_options=opts,providers=["CPUExecutionProvider"])
        inputs,outputs=self.session.get_inputs(),self.session.get_outputs()
        self.signature=dict(inputs=[dict(name=x.name,shape=x.shape,type=x.type) for x in inputs],
                            outputs=[dict(name=x.name,shape=x.shape,type=x.type) for x in outputs])
        print("English ONNX signature:",json.dumps(self.signature),flush=True)
        if len(inputs)!=1 or len(outputs)!=1 or inputs[0].type!="tensor(float)" or outputs[0].type!="tensor(float)":
            raise ValueError("unexpected English OCR input/output count or dtype")
        self.input=inputs[0]
        self.shape=english_input_shape(self.input.shape)
        output_shape=outputs[0].shape
        if len(output_shape)!=3 or isinstance(output_shape[0],int) and output_shape[0]!=1:
            raise ValueError(f"unexpected English CTC output signature: {output_shape}")
        chars=self.session.get_modelmeta().custom_metadata_map.get("character","").splitlines()
        if not chars or any(not c for c in chars):
            raise ValueError("missing or invalid English dictionary")
        # RapidOCR CTC convention: blank at zero, space appended to dictionary.
        self.alphabet=[""]+chars+[" "]
        if not 60<=len(self.alphabet)<=2000 or not set("0123456789ABCabc+-/").issubset(self.alphabet):
            raise ValueError("unexpected English alphabet")
        if isinstance(output_shape[-1],int) and output_shape[-1]!=len(self.alphabet):
            raise ValueError(f"English dictionary/output mismatch: {len(self.alphabet)} vs {output_shape}")
        # Exercise the actual pinned graph before running comparison cases.
        probe=self._predict(np.full((48,80),255,np.uint8))
        self.signature.update(preprocess_shape=self.shape,probe_output=list(probe.shape),
                              alphabet_size=len(self.alphabet),blank_index=0)
        print("English CTC contract:",json.dumps(self.signature),flush=True)

    def _predict(self,img):
        data=tensor(img,self.shape)
        pred=self.session.run(None,{self.input.name:data})[0]
        if pred.ndim!=3 or pred.shape[0]!=1 or pred.shape[1]<1 or pred.shape[2]!=len(self.alphabet):
            raise ValueError(f"English CTC output/dictionary mismatch: {pred.shape}, {len(self.alphabet)}")
        if not np.isfinite(pred).all() or pred.min() < -1e-5 or pred.max()>1.00001 or not np.allclose(pred.sum(axis=2),1,atol=1e-3):
            raise ValueError("English CTC output is not a probability distribution")
        return pred

    def __call__(self,img):
        text,score=decode(self._predict(img),self.alphabet)
        return LineReading(text,score)

def numeric(text):
    try:
        return parse_answer_number(text,maximum=40)
    except ValueError:
        return None

def digit_text(reading):
    text=reading.text.strip().translate(FULLWIDTH_TO_ASCII)
    return text if text and all(c in "0123456789" for c in text) else None

def matches(reading,text,minimum=.85):
    return digit_text(reading)==text and math.isfinite(reading.score) and minimum<=reading.score<=1

def compare(roi,ref,ch,en,mn):
    base=propose_numeral(roi,ref,ch,mn,maximum=40)
    out={"stage9":base.text,"en_raw":None,"mnist_raw":None,
         "en_mnist_on_hold":base.text,"en_mnist_conservative":base.text}
    details={"stage9_reason":base.reason}
    paper=float(np.percentile(ref,90))
    mask=cv2.dilate((ref.astype(np.float32)<paper-35).astype(np.uint8),np.ones((3,3),np.uint8)).astype(bool)
    if mask.mean()>.4:
        return out,details,base
    clean=roi.copy()
    clean[mask]=np.uint8(np.percentile(roi,90))
    crop=_tight_crop(clean)
    if crop is None:
        return out,details,base
    cr=ch(crop)
    er=en(crop)
    digit=propose_with_reference(roi,ref,mn,max_digits=4)
    details.update(ch=cr.text,ch_score=cr.score,en=er.text,en_score=er.score,mnist=digit.text,mnist_reason=digit.reason)
    out["en_raw"]=digit_text(er) if er.score>=.85 else None
    out["mnist_raw"]=digit.text
    if base.text is not None or not digit.text or numeric(digit.text) is None or not all(c in "0123456789" for c in digit.text):
        return out,details,base
    if len(digit.scores)!=len(digit.text) or not all(math.isfinite(x) and .85<=x<=1 for x in digit.scores):
        return out,details,base
    _,ink=cv2.threshold(clean,0,255,cv2.THRESH_BINARY_INV+cv2.THRESH_OTSU)
    edges=np.diff(np.pad(np.any(ink>0,axis=0).astype(np.int8),(1,1)))
    spans=list(zip(np.flatnonzero(edges==1),np.flatnonzero(edges==-1)))
    if len(spans)!=len(digit.text):
        return out,details,base
    tiles=[]
    glyphs=[]
    for (a,b),expected in zip(spans,digit.text):
        g=clean[:,a:b]
        tight=_tight_crop(g,.08)
        norm=normalize_digit(np.clip(float(np.percentile(g,90))-g.astype(np.float32),0,255).astype(np.uint8))
        if tight is None or norm is None:
            return out,details,base
        tile=np.rint((1-norm[0,0])*255).astype(np.uint8)
        tiles.append(tile)
        v1=en(tight)
        v2=en(cv2.resize(tile,(56,56),interpolation=cv2.INTER_LINEAR))
        glyphs.append(dict(expected=expected,tight=v1.text,tight_score=v1.score,centered=v2.text,centered_score=v2.score))
        details["glyphs"]=glyphs
        if not (matches(v1,expected) or matches(v2,expected)):
            return out,details,base
        if any(x.text.strip() and x.score>=.70 and not matches(x,expected,.70) for x in (v1,v2)):
            return out,details,base
    parts=[]
    for tile in tiles:
        if parts:
            parts.append(np.full((28,3),255,np.uint8))
        parts.append(tile)
    line=np.pad(np.concatenate(parts,axis=1),((3,3),(3,3)),constant_values=255)
    reconstructed=en(cv2.resize(line,None,fx=2,fy=2,interpolation=cv2.INTER_LINEAR))
    details.update(reconstructed=reconstructed.text,reconstructed_score=reconstructed.score)
    if not matches(reconstructed,digit.text):
        return out,details,base
    if not matches(er,digit.text) and er.text.strip() and er.score>=.70:
        return out,details,base
    out["en_mnist_on_hold"]=digit.text  # diagnostic only
    if base.reason not in ("mixed_script_or_symbol_uncertain","mixed_view_unconfirmed"):
        return out,details,base
    def compatible(reading):
        txt=reading.text.strip()
        if any(c in KANJI for c in txt):
            return False
        if txt and all(c in ARABIC for c in txt):
            return digit_text(reading)==digit.text
        return not txt or reading.score<.85
    if not compatible(cr):
        return out,details,base
    raw=_tight_crop(roi) if mask.any() else None
    if raw is not None and not compatible(ch(raw)):
        return out,details,base
    out["en_mnist_conservative"]=digit.text
    return out,details,base

def main():
    p=argparse.ArgumentParser()
    for name in ("en","ch","font","mnist","report"):
        p.add_argument(name,type=Path)
    args=p.parse_args()
    signature_self_test()
    en,ch=EnglishOnnx(args.en),NumeralOnnx(args.ch)
    mn=MnistOnnx(args.mnist/"model.onnx",MODEL_SHA)
    images=np.frombuffer(checked(args.mnist/"images.gz",IMAGE_SHA,2_000_000)[16:],np.uint8).reshape(10000,28,28)
    labels=np.frombuffer(checked(args.mnist/"labels.gz",LABEL_SHA,10_000)[8:],np.uint8)
    pools=[np.flatnonzero(labels==i) for i in range(10)]
    font=ImageFont.truetype(str(args.font),52)
    rng=np.random.default_rng(8052026)
    stats={}
    rows=[]
    def record(suite,group,truth,expected,img,ref):
        values,details,base=compare(img,ref,ch,en,mn)
        rows.append(dict(suite=suite,group=group,truth=truth,expected=expected,values=values,details=details))
        for name,text in values.items():
            value=numeric(text or "")
            c=stats.setdefault(suite,{}).setdefault(name,{}).setdefault(group,Counter(total=0,correct=0,held=0,wrong=0))
            c["total"]+=1
            c["held" if value is None else "correct" if expected is not None and value==expected else "wrong"]+=1
        return base
    for num in range(1,41):
        for group,text in (("arabic",str(num)),("kanji",kanji(num))):
            for _ in range(2):
                img=compose(text,images,pools,rng)
                matrix=cv2.getRotationMatrix2D((img.shape[1]/2,img.shape[0]/2),float(rng.uniform(-4,4)),1)
                img=cv2.warpAffine(img,matrix,(img.shape[1],img.shape[0]),borderValue=255)
                record("fresh",group,text,num,img,np.full_like(img,255))
    for text in ("+","-","/","×","A","B","S","O","田","目","口","日","1.2","3+4","2/3","A3","3A","0","41","99","二十十","四一",""):
        for angle in (0,3,-3):
            img=render(text,font,angle)
            record("fresh","negative",text,None,img,np.full_like(img,255))
    rng=np.random.default_rng(20261213)
    for num in range(10,41):
        q,r=divmod(num,10)
        for text in (str(q)+"十"+(str(r) if r else ""),kanji(q)+"十"+(str(r) if r else "")):
            img=compose(text,images,pools,rng)
            record("mixed_controls","mixed_id",text,num,img,np.full_like(img,255))
    rng=np.random.default_rng(50344)
    numbers=rng.permutation(np.arange(1,41)).tolist()
    base=sheet()
    normalize=lambda r:(r[0]/W,r[1]/H,r[2]/W,r[3]/H)
    start=time.perf_counter()
    with TemporaryDirectory(prefix="app005-en-") as d:
        ref,scan=Path(d)/"ref.pdf",Path(d)/"scan.pdf"
        with fitz.open() as doc:
            page(doc,base,0)
            doc.save(ref)
        with fitz.open() as doc:
            for i,n in enumerate(numbers):
                img=base.copy()
                text=str(n) if n%2 else kanji(n)
                patch=compose(text,images,pools,rng)
                x,y=ROI[0]+15,ROI[1]+15
                img[y:y+patch.shape[0],x:x+patch.shape[1]]=np.minimum(img[y:y+patch.shape[0],x:x+patch.shape[1]],patch)
                matrix=cv2.getRotationMatrix2D(((W-1)/2,(H-1)/2),(0,1.2,-1.8,2.4)[i%4],(1,.99,1.015,1.025)[i%4])
                matrix[:,2]+=[int(rng.integers(-12,13)),int(rng.integers(-12,13))]
                img=cv2.warpAffine(img,matrix,(W,H),borderValue=255)
                page(doc,img,180 if i%3==0 else 0)
            doc.save(scan,deflate=True)
        index=0
        def reader(img,reference):
            nonlocal index
            n=numbers[index]
            index+=1
            return record("registered_pdf","arabic" if n%2 else "kanji",str(n) if n%2 else kanji(n),n,img,reference)
        report=analyze(ref,[scan],tuple(map(normalize,ANCHORS)),number_roi=normalize(ROI),dpi=DPI,number_reader=reader)
        if index!=40 or any(x["display_points_matrix"] is None or not x["review_required"] for x in report["pages"]):
            raise ValueError("synthetic registration incomplete")
    result=dict(scope="331 synthetic crops including 40 registered PDF; no genuine handwritten kanji",
                english_alphabet_size=len(en.alphabet),english_signature=en.signature,english_model_sha256=EN_SHA,stats=stats,registered_pdf_seconds=time.perf_counter()-start,rows=rows)
    args.report.write_text(json.dumps(result,ensure_ascii=False,indent=2),encoding="utf-8")
    print("English comparison:",json.dumps({k:v for k,v in result.items() if k!="rows"},ensure_ascii=True))
    for row in rows:
        if row["suite"]=="registered_pdf" or any(numeric(x or "") is not None and numeric(x or "")!=row["expected"] for x in row["values"].values()):
            print("Diagnostic",json.dumps(row,ensure_ascii=True))

if __name__=="__main__":
    main()
