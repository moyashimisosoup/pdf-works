"""Offline, consented numeral-only crop evaluation. Never uploads or writes images.

Manifest CSV columns: image,expected,script. Paths relative to manifest folder;
expected blank for negative controls. Scripts arabic, kanji, mixed_id, negative.
Output contains aggregate counts only; no paths, image bytes, or individual text.
"""
import argparse
from collections import Counter
import csv
import json
from pathlib import Path
import sys
sys.path.insert(0,str(Path(__file__).resolve().parents[1]/"src"))

import cv2
import numpy as np

from pdf_works.core.smart_align.digits import MnistOnnx
from pdf_works.core.smart_align.model_assets import MODEL_SHA256
from pdf_works.core.smart_align.numerals import NumeralOnnx, propose_numeral
from pdf_works.core.smart_align.number_text import parse_answer_number


def evaluate(manifest, model, digit_model, maximum):
    root=manifest.resolve().parent
    groups={"arabic","kanji","mixed_id","negative"}
    counts={}
    seen=set()
    with manifest.open(encoding="utf-8-sig",newline="") as stream:
        reader=csv.DictReader(stream)
        if reader.fieldnames!=["image","expected","script"]:
            raise ValueError("unexpected manifest columns")
        for index,row in enumerate(reader,1):
            if index>10000:
                raise ValueError("too many crops")
            rel=Path(row["image"])
            if rel.is_absolute() or ".." in rel.parts or rel.suffix.lower() not in (".png",".jpg",".jpeg"):
                raise ValueError("invalid local crop path")
            path=(root/rel).resolve()
            if not path.is_relative_to(root) or path in seen or path.stat().st_size>2_000_000:
                raise ValueError("invalid or duplicate crop")
            seen.add(path)
            group=row["script"]
            if group not in groups:
                raise ValueError("invalid script group")
            expected=None if group=="negative" else parse_answer_number(row["expected"],maximum=maximum)
            if group=="negative" and row["expected"].strip():
                raise ValueError("negative truth must be blank")
            image=cv2.imdecode(np.frombuffer(path.read_bytes(),np.uint8),cv2.IMREAD_GRAYSCALE)
            if image is None or not 1<=image.size<=500_000:
                raise ValueError("invalid crop")
            ref=np.full_like(image,255)
            c=counts.setdefault(group,Counter(total=0,correct=0,held=0,wrong=0))
            c["total"]+=1
            result=propose_numeral(image,ref,model,digit_model,maximum=maximum)
            if result.text is None:
                c["held"]+=1
            elif expected is not None and parse_answer_number(result.text,maximum=maximum)==expected:
                c["correct"]+=1
            else:
                c["wrong"]+=1
    if not seen:
        raise ValueError("empty manifest")
    return dict(scope="local numeral-only crops, provenance declared by evaluator",counts=counts)


def main():
    p=argparse.ArgumentParser()
    p.add_argument("manifest",type=Path)
    p.add_argument("model",type=Path)
    p.add_argument("mnist",type=Path)
    p.add_argument("--maximum",type=int,default=40)
    p.add_argument("--aggregate-report",type=Path,help="Optional NEW local aggregate-only JSON; never overwrites")
    p.add_argument("--consented-numerals-only",action="store_true",required=True)
    args=p.parse_args()
    if not 1<=args.maximum<=9999:
        raise ValueError("invalid maximum")
    report=evaluate(args.manifest,NumeralOnnx(args.model),
                    MnistOnnx(args.mnist,MODEL_SHA256),args.maximum)
    print(json.dumps(report,indent=2))
    if args.aggregate_report:
        with args.aggregate_report.open("x",encoding="utf-8") as output:
            json.dump(report,output,indent=2)


if __name__=="__main__":
    main()
