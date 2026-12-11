"""Explicit local template reuse; no pupil identifiers, paths, or images."""
import json
import math
import re
from pathlib import Path
import tempfile

from ..file_commit import publish_new_file


def validated(data, reference_sha):
    if not isinstance(data,dict) or set(data)!={"schema","reference_sha256","roi","anchors"}:
        raise ValueError("invalid template format")
    if (data["schema"]!=1 or not isinstance(reference_sha,str)
            or not re.fullmatch("[0-9a-f]{64}",reference_sha)
            or data["reference_sha256"]!=reference_sha):
        raise ValueError("template must match the exact unfilled reference PDF")
    def rect(r):
        if not isinstance(r,(list,tuple)) or len(r)!=4 or any(
            type(v) not in (int,float) or not math.isfinite(v) or not 0<=v<=1 for v in r
        ) or not (r[0]<r[2] and r[1]<r[3]):
            raise ValueError("invalid template rectangle")
        return tuple(r)
    roi=rect(data["roi"]) if data["roi"] is not None else None
    if not isinstance(data["anchors"],(tuple,list)) or len(data["anchors"]) not in (0,*range(4,13)):
        raise ValueError("invalid template anchor count")
    anchors=tuple(rect(r) for r in data["anchors"])
    def overlap(a,b):
        return max(a[0],b[0])<min(a[2],b[2]) and max(a[1],b[1])<min(a[3],b[3])
    for i,r in enumerate(anchors):
        if (roi is not None and overlap(r,roi)) or any(overlap(r,s) for s in anchors[:i]):
            raise ValueError("template rectangles overlap")
    return {"schema":1,"reference_sha256":reference_sha,"roi":roi,"anchors":anchors}


def load_template(path,reference_sha):
    with open(path,"rb") as f:
        data=f.read(16_385)
    if len(data)>16_384:
        raise ValueError("template too large")
    return validated(json.loads(data),reference_sha)


def save_template(path,reference_sha,roi,anchors):
    data=validated({"schema":1,"reference_sha256":reference_sha,"roi":roi,"anchors":anchors},reference_sha)
    target=Path(path)
    if target.suffix.lower()!=".json" or target.exists() or target.is_symlink():
        raise ValueError("choose a new JSON file")
    temp=None
    try:
        with tempfile.NamedTemporaryFile(mode="w",encoding="utf-8",prefix=".smart-align-template-",
                                         suffix=".tmp",dir=target.parent,delete=False) as stream:
            temp=Path(stream.name)
            json.dump(data,stream,ensure_ascii=False,indent=2,allow_nan=False)
        publish_new_file(temp,target)
    finally:
        if temp is not None:
            temp.unlink(missing_ok=True)
