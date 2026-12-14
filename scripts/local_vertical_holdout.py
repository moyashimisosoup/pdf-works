"""Local-only writer-disjoint tategaki holdout plan and aggregate gate.

No network, no student work, no personal names, no training. Generated pages
and manifests must remain outside the repository. The gate checks structure,
not actual consent or writer identity.
"""
from __future__ import annotations

import argparse
from collections import Counter, defaultdict
import csv
import hashlib
import html
import json
from pathlib import Path
import random
import re
import sys

FIELDS=["writer_id","image","expected","group","direction"]
GROUPS={"arabic_horizontal":"horizontal","kanji_vertical":"vertical","negative_vertical":"vertical","negative_horizontal":"horizontal"}
NEGATIVE=("＋","／","×","Ａ","田","四一","四十一","空欄","3A","2/3")
WRITER=re.compile(r"W[0-9]{3}")
CHECKOUT=Path(__file__).resolve().parents[1]

def outside(path,checkout=CHECKOUT):
    path=Path(path).resolve()
    if path==checkout.resolve() or path.is_relative_to(checkout.resolve()):
        raise ValueError("local holdout must stay outside checkout")
    return path

def plan_rows(writers=5,seed=5011):
    if type(writers) is not int or not 5<=writers<=30:
        raise ValueError("5–30 independent writers required")
    rng=random.Random(seed)
    rows=[]
    for i in range(1,writers+1):
        writer=f"W{i:03}"
        for group in ("arabic_horizontal","kanji_vertical"):
            numbers=list(range(1,41));rng.shuffle(numbers)
            for j,n in enumerate(numbers,1):
                rows.append(dict(writer_id=writer,image=f"{writer}/{group}-{j:02}.png",
                                 expected=str(n),group=group,direction=GROUPS[group],prompt=str(n)))
        for j,prompt in enumerate(NEGATIVE,1):
            group="negative_vertical" if j<=5 else "negative_horizontal"
            rows.append(dict(writer_id=writer,image=f"{writer}/negative-{j:02}.png",
                             expected="",group=group,direction=GROUPS[group],prompt=prompt))
    return rows

def sheet_html(rows,writer):
    result=['<!doctype html><html lang="ja"><meta charset="utf-8"><title>番号認識検証用紙</title>',
            '<style>@page{size:A4;margin:12mm}body{font:12pt sans-serif;margin:0;color:#000}.page{break-after:page}.page:last-child{break-after:auto}h1{font-size:16pt;margin:0 0 4mm}p{margin:0 0 4mm;font-size:10pt}.grid{display:grid;grid-template-columns:repeat(5,1fr);gap:2mm}.cell{break-inside:avoid;min-width:0}.prompt{font-size:9pt;white-space:nowrap}.box{border:1px solid #777;height:19mm}.vertical .box{height:47mm;width:21mm;margin:auto}.negative .box{height:25mm}</style><body>']
    own=[r for r in rows if r["writer_id"]==writer]
    a=[r for r in own if r["group"]=="arabic_horizontal"]
    k=[r for r in own if r["group"]=="kanji_vertical"]
    n=[r for r in own if r["group"].startswith("negative_")]
    groups=[(a,"通常数字・横書き","horizontal"),(k[:20],"漢数字・縦書き 1/2","vertical"),(k[20:],"漢数字・縦書き 2/2","vertical"),(n,"数字以外・空欄の検証","negative")]
    for entries,title,kind in groups:
        result.append(f'<section class="page {kind}"><h1>{title} / {writer}</h1><p>同意した成人のみ。氏名は記入せず、普段どおりの筆跡で枠内に記入してください。漢数字は上から下へ。空欄の指定は何も書かないでください。</p><div class="grid">')
        for r in entries:
            name=Path(r["image"]).stem
            text=html.escape(r["prompt"])
            result.append(f'<div class="cell"><div class="prompt">{html.escape(name)} : {text}</div><div class="box"></div></div>')
        result.append('</div></section>')
    return "".join(result)+"</body></html>"

def create_plan(root,writers):
    root=outside(root)
    root.mkdir(parents=True,exist_ok=False)
    rows=plan_rows(writers)
    for writer in sorted({r["writer_id"] for r in rows}):
        (root/writer).mkdir()
        (root/f"{writer}.html").write_text(sheet_html(rows,writer),encoding="utf-8")
    with (root/"manifest.csv").open("x",encoding="utf-8-sig",newline="") as f:
        w=csv.DictWriter(f,fieldnames=FIELDS,extrasaction="ignore");w.writeheader();w.writerows(rows)
    return dict(writers=writers,planned_crops=len(rows),scope="blank local collection plan; no handwriting collected")

def load_manifest(manifest,require_images=True):
    manifest=outside(manifest)
    root=manifest.parent
    rows=[];paths=set();digests=set();coverage=defaultdict(set)
    with manifest.open(encoding="utf-8-sig",newline="") as f:
        reader=csv.DictReader(f)
        if reader.fieldnames!=FIELDS:
            raise ValueError("invalid manifest schema")
        for i,row in enumerate(reader,1):
            if i>10000 or None in row or any(v is None for v in row.values()):
                raise ValueError("invalid manifest row")
            writer,group,direction=row["writer_id"],row["group"],row["direction"]
            if not WRITER.fullmatch(writer) or group not in GROUPS or direction!=GROUPS[group]:
                raise ValueError("invalid anonymous writer/group/direction")
            rel=Path(row["image"])
            if rel.is_absolute() or ".." in rel.parts or len(rel.parts)!=2 or rel.parts[0]!=writer or rel.suffix.lower() not in (".png",".jpg",".jpeg"):
                raise ValueError("invalid relative crop path")
            path=(root/rel).resolve()
            if not path.is_relative_to(root/writer) or path in paths:
                raise ValueError("duplicate or escaped crop path")
            paths.add(path)
            negative=group.startswith("negative_")
            if negative:
                if row["expected"]:
                    raise ValueError("negative truth must be empty")
                truth=None
            else:
                if not row["expected"].isascii() or not row["expected"].isdigit():
                    raise ValueError("expected number must be canonical")
                truth=int(row["expected"])
                if str(truth)!=row["expected"] or not 1<=truth<=40 or truth in coverage[writer,group]:
                    raise ValueError("invalid or duplicate writer/group truth")
                coverage[writer,group].add(truth)
            if require_images:
                if not 1<=path.stat().st_size<=2_000_000:
                    raise ValueError("invalid crop size")
                data=path.read_bytes()
                digest=hashlib.sha256(data).digest()
                if digest in digests:
                    raise ValueError("duplicate image bytes across samples")
                digests.add(digest)
            rows.append((writer,group,truth,path))
    if not rows:
        raise ValueError("empty holdout")
    writers={r[0] for r in rows}
    if len(writers)<5:
        raise ValueError("at least five independent writers required")
    for writer in writers:
        for group in ("arabic_horizontal","kanji_vertical"):
            if coverage[writer,group]!=set(range(1,41)):
                raise ValueError("each writer must cover 1–40 per primary group")
    return rows

def evaluate(rows,predict):
    # Only aggregate group results and worst-writer coverage are returned.
    counts={g:Counter(total=0,correct=0,held=0,wrong=0) for g in GROUPS}
    per=defaultdict(lambda:Counter(total=0,correct=0,held=0,wrong=0))
    for writer,group,truth,path in rows:
        result=predict(path,group)
        if result is not None and (type(result) is not int or not 1<=result<=40):
            raise ValueError("invalid candidate contract")
        state="held" if result is None else "correct" if truth is not None and truth==result else "wrong"
        for c in (counts[group],per[writer,group]):
            c["total"]+=1;c[state]+=1
    writers={r[0] for r in rows}
    primary=("arabic_horizontal","kanji_vertical")
    worst={g:min(per[w,g]["correct"]/max(1,per[w,g]["total"]) for w in writers) for g in primary}
    complete=all(per[w,g]["total"]==40 for w in writers for g in primary)
    negative=sum(counts[g]["total"] for g in GROUPS if g.startswith("negative_"))
    # Gate is per script, not pooled. Negative controls must include both directions.
    passed=(len(writers)>=5 and complete and negative>=50 and
            all(counts[g]["total"]>=200 and counts[g]["correct"]*100>=90*counts[g]["total"] for g in primary)
            and all(counts[g]["total"]>=25 and counts[g]["held"]==counts[g]["total"] for g in GROUPS if g.startswith("negative_"))
            and all(c["wrong"]==0 for c in counts.values()))
    target_100=passed and all(counts[g]["correct"]==counts[g]["total"] for g in primary)
    return dict(target_percent=100,target_100_met=target_100,
                remaining_correct={g:counts[g]["total"]-counts[g]["correct"] for g in primary},
                scope="local counts only; consent, independence, actual scan and release gates require human review",
                writers=len(writers),counts=counts,worst_writer_correct_fraction=worst,pass_counts=passed)

def baseline_predictor(ch_path,mnist_path):
    import cv2
    import numpy as np
    sys.path.insert(0,str(CHECKOUT/"src"))
    from pdf_works.core.smart_align.digits import MnistOnnx
    from pdf_works.core.smart_align.model_assets import MODEL_SHA256
    from pdf_works.core.smart_align.numerals import NumeralOnnx,propose_numeral
    from pdf_works.core.smart_align.number_text import parse_answer_number
    ch=NumeralOnnx(ch_path);mn=MnistOnnx(mnist_path,MODEL_SHA256)
    def predict(path,group):
        image=cv2.imdecode(np.frombuffer(path.read_bytes(),np.uint8),cv2.IMREAD_GRAYSCALE)
        if image is None or not 1<=image.size<=500_000:
            raise ValueError("invalid local crop")
        result=propose_numeral(image,np.full_like(image,255),ch,mn,maximum=40)
        return parse_answer_number(result.text,maximum=40) if result.text else None
    return predict

def main():
    p=argparse.ArgumentParser(description=__doc__)
    sub=p.add_subparsers(dest="action",required=True)
    g=sub.add_parser("plan");g.add_argument("directory",type=Path);g.add_argument("--writers",type=int,default=5)
    e=sub.add_parser("baseline");e.add_argument("manifest",type=Path);e.add_argument("ch",type=Path);e.add_argument("mnist",type=Path)
    e.add_argument("--aggregate-report",type=Path);e.add_argument("--consented-adults-only",action="store_true",required=True)
    e.add_argument("--require-100",action="store_true",help="Fail unless every valid number is correct and all negative controls held")
    c=sub.add_parser("sequence");c.add_argument("manifest",type=Path);c.add_argument("bundle",type=Path)
    c.add_argument("--aggregate-report",type=Path);c.add_argument("--consented-adults-only",action="store_true",required=True)
    c.add_argument("--require-100",action="store_true")
    a=p.parse_args()
    if a.action=="plan":
        print(json.dumps(create_plan(a.directory,a.writers),ensure_ascii=False));return 0
    rows=load_manifest(a.manifest)
    if a.action=="sequence":
        from sequence_local_bundle import local_predictor
        predictor,receipt=local_predictor(a.bundle)
        report=evaluate(rows,predictor)
        report["model"]="experimental CTC mixed classwise (both axes, no truth routing)"
        report["model_receipt"]=receipt
    else:
        report=evaluate(rows,baseline_predictor(a.ch,a.mnist))
        report["model"]="stage9 baseline; NOT dedicated vertical model"
    if a.aggregate_report:
        with outside(a.aggregate_report).open("x",encoding="utf-8") as f:json.dump(report,f,indent=2)
    print(json.dumps(report,ensure_ascii=False,indent=2))
    return 0 if report["target_100_met" if a.require_100 else "pass_counts"] else 1

if __name__=="__main__":
    raise SystemExit(main())
