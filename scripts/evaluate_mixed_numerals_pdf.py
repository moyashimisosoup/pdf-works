"""Synthetic 40-page mixed-script batch using actual registration and reviewed export."""
from pathlib import Path
from tempfile import TemporaryDirectory
from functools import partial
import argparse
import json
import time

import cv2
import fitz
import numpy as np

from benchmark_smart_align_batch import W,H,DPI,ANCHORS,ROI,sheet,page
from benchmark_smart_align_mnist import checked,IMAGE_SHA,LABEL_SHA,MODEL_SHA
from evaluate_mixed_numerals import kanji
from evaluate_mixed_numerals_stage2 import compose
from pdf_works.core.smart_align.digits import MnistOnnx
from pdf_works.core.smart_align.numerals import NumeralOnnx,propose_numeral
from pdf_works.core.smart_align.task import execute
from pdf_works.core.smart_align.number_text import parse_answer_number
from pdf_works.core.smart_align.export import fingerprint,export_reviewed


def main():
    p=argparse.ArgumentParser()
    p.add_argument("model",type=Path)
    p.add_argument("mnist",type=Path)
    p.add_argument("report",type=Path)
    args=p.parse_args()
    images=np.frombuffer(checked(args.mnist/"images.gz",IMAGE_SHA,2_000_000)[16:],np.uint8).reshape(10000,28,28)
    labels=np.frombuffer(checked(args.mnist/"labels.gz",LABEL_SHA,10_000)[8:],np.uint8)
    pools=[np.flatnonzero(labels==i) for i in range(10)]
    rng=np.random.default_rng(50344)
    numbers=rng.permutation(np.arange(1,41)).tolist()
    base=sheet()
    normalize=lambda r:(r[0]/W,r[1]/H,r[2]/W,r[3]/H)
    stats={}
    with TemporaryDirectory(prefix="app005-numeral-") as d:
        ref,scan,out=(Path(d)/n for n in ("ref.pdf","scan.pdf","sorted.pdf"))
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
        before=(fingerprint(ref),fingerprint(scan))
        for mode in ("arabic","kanji","mixed_pages"):
            start=time.perf_counter()
            report=execute("analyze",dict(reference_path=ref,scan_paths=[scan],
                reference_sha256=before[0],anchors=tuple(map(normalize,ANCHORS)),number_roi=normalize(ROI),
                dpi=DPI,model=str(args.mnist/"model.onnx"),number_mode=mode,
                numeral_model=str(args.model),number_maximum=40))
            count={"arabic":{"total":0,"correct":0,"held":0,"wrong":0},"kanji":{"total":0,"correct":0,"held":0,"wrong":0}}
            geometry=0
            rows=[]
            for n,item in zip(numbers,report["pages"]):
                assert item["review_required"] is True
                geometry+=int(item["display_points_matrix"] is not None)
                suggestion=item["number"] or {}
                text=suggestion.get("text")
                try:
                    got=parse_answer_number(text,maximum=40) if text else None
                except ValueError:
                    got=-1
                count["arabic" if n%2 else "kanji"]["total"]+=1
                count["arabic" if n%2 else "kanji"]["held" if got is None else "correct" if got==n else "wrong"]+=1
                rows.append(dict(expected=n,text=text,reason=suggestion.get("reason")))
            from collections import Counter
            stats[mode]=dict(counts=count,geometry=geometry,seconds=time.perf_counter()-start,rows=rows,
                             reasons=dict(Counter(str(x["reason"]) for x in rows)))
            if geometry!=40:
                raise ValueError("geometry fixture did not fully register")
        # Simulated explicit review uses known fixture truth, never OCR auto-confirmation.
        order=sorted(range(40),key=numbers.__getitem__)
        export_reviewed([scan],report,[dict(source=1,page=i+1,confirmed=True,allow_paper_clipping=True) for i in order],out)
        with fitz.open(out) as d:
            assert len(d)==40
        assert before==(fingerprint(ref),fingerprint(scan))
    result=dict(scope="Synthetic A4 geometry, public isolated MNIST digits and procedural kanji; not human kanji or real scanner data",stats=stats,reviewed_export_pages=40,original_preserved=True)
    args.report.write_text(json.dumps(result,ensure_ascii=False,indent=2),encoding="utf-8")
    print(json.dumps({k:v for k,v in result.items() if k!="stats"},ensure_ascii=True))
    for mode,v in stats.items():
        print(mode,json.dumps({k:x for k,x in v.items() if k!="rows"},ensure_ascii=True))
        if mode=="mixed_pages":
            print("Synthetic PDF per-page diagnostic:",json.dumps(v["rows"],ensure_ascii=True))
    # Stage 4 baseline on this exact seeded PDF: 17 kanji + 2 Arabic correct.
    # A failing gate is a reason to continue evaluation, not to lower thresholds.
    counts=stats["mixed_pages"]["counts"]
    assert counts["kanji"]["wrong"]+counts["arabic"]["wrong"]==0, "wrong mixed proposal"
    assert counts["kanji"]["correct"]>=17, "kanji coverage regressed"
    assert counts["arabic"]["correct"]>=11, "Arabic coverage regressed from stage 8"


if __name__=="__main__":
    main()
