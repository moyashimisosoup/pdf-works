"""Experimental local-only CTC bundle and development regression views.

No network. Never distribute trained weights automatically. The independent
holdout adapter reads both axes without using manifest truth or direction.
"""
import hashlib
import json
import math
import os
from pathlib import Path
import shutil
import numpy as np

CHECKOUT=Path(__file__).resolve().parents[1]

def check_local_destination(path):
    if any(os.environ.get(k,"").lower() in ("true","1") for k in ("CI","GITHUB_ACTIONS")):
        raise ValueError("local sequence weights must not be exported in CI")
    p=Path(path).resolve()
    if p==CHECKOUT or p.is_relative_to(CHECKOUT):
        raise ValueError("bundle must be outside checkout")
    if p.exists():raise FileExistsError("bundle destination already exists")
    return p

def _digest(data):
    return hashlib.sha256(data).hexdigest()

def export_bundle(destination,root,vertical,horizontal):
    p=check_local_destination(destination)
    models={"vertical":vertical,"horizontal":horizontal}
    payload={}
    for d,meta in models.items():
        raw=(root/f"sequence-{d}.onnx").read_bytes()
        if len(raw)!=meta["bytes"] or _digest(raw)!=meta["sha256"] or len(raw)>5_000_000:
            raise ValueError("temporary model digest mismatch")
        payload[d]=raw
    p.mkdir(parents=True,exist_ok=False)
    try:
        for d,raw in payload.items():
            with (p/f"sequence-{d}.onnx").open("xb") as f:f.write(raw)
        with (p/"receipt.json").open("x",encoding="utf-8") as f:
            json.dump({"schema":1,"scope":"local experimental synthetic trained CTC; no distribution approval","models":models},f,indent=2,ensure_ascii=False)
    except Exception:
        shutil.rmtree(p)
        raise

def sequence_views(image,vpredict,hpredict,first=None):
    """Compare full-ink monotonic gamma views; do not crop or remove symbols.
    This is regression-only; no calibration or claim of independent evidence.
    """
    names=("sequence_stable","sequence_vote","sequence_supported")
    if image is None:return dict.fromkeys(names)
    views=[first if first is not None else (vpredict(image),hpredict(image))]
    for gamma in (.85,1.15):
        lut=np.rint(255*(np.arange(256,dtype=np.float64)/255)**gamma).astype(np.uint8)
        im=lut[image]
        views.append((vpredict(im),hpredict(im)))
    def choose(key,needed,require_base=False,raw_guard=False):
        all_gated={r.get("classwise") for pair in views for r in pair if r.get("classwise")}
        if len(all_gated)!=1:return None
        candidate=next(iter(all_gated))
        axis=0 if candidate[0] not in "0123456789" else 1
        same=[pair[axis] for pair in views]
        if require_base and same[0].get("classwise")!=candidate:return None
        if sum(r.get(key)==candidate for r in same)<needed:return None
        if raw_guard and any(r.get("raw")!=candidate for r in same):return None
        return candidate
    return {"sequence_stable":choose("classwise",3,True,True),
            "sequence_vote":choose("classwise",2,False,True),
            "sequence_supported":choose("raw",3,False,True)}

from pdf_works.core.smart_align.sequence_runtime import load_bundle
def local_predictor(bundle):
    import cv2
    from numeral_sequence import merge_sequences
    v,h,receipt=load_bundle(bundle)
    from pdf_works.core.smart_align.number_text import parse_answer_number
    def predict(path,group):
        # Ignore group: run both orientations on identical pixels.
        if Path(path).stat().st_size>10_000_000:raise ValueError("oversize local image")
        img=cv2.imdecode(np.frombuffer(Path(path).read_bytes(),np.uint8),cv2.IMREAD_GRAYSCALE)
        if img is None or not 1<=img.size<=500_000:raise ValueError("invalid local crop")
        text=merge_sequences(v(img),h(img))["sequence_mixed"]
        return parse_answer_number(text,maximum=40) if text else None
    return predict,receipt
