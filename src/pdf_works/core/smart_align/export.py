"""Experimental, explicitly reviewed vector-preserving answer-sheet export.

The matrix maps displayed source page points to displayed reference points.
Only positive, uniform-scale similarities are accepted. No automatic approval,
no redaction, no rasterization, and no overwrite of any input or output.
"""
from contextlib import ExitStack
from hashlib import sha256
import math
from pathlib import Path
import tempfile

import fitz
import numpy as np

from ..alignment import _visual_only_issues
from ..file_access import real_path
from ..file_commit import publish_new_file
from .pdf_probe import _open


def fingerprint(path):
    with open(path,"rb") as stream:
        digest=sha256()
        while chunk:=stream.read(1024*1024):
            digest.update(chunk)
    return digest.hexdigest()


def placement(matrix, source_size, reference_size):
    """Return bounding rectangle, PDF rotation and potential paper clipping."""
    m=np.asarray(matrix,dtype=float)
    if m.shape!=(2,3) or not np.isfinite(m).all():
        raise ValueError("invalid transformation")
    a,b=m[0,:2]
    c,d=m[1,:2]
    scale=math.hypot(a,c)
    if not .25<=scale<=4 or not np.allclose([a,b],[d,-c],atol=1e-6):
        raise ValueError("only uniform non-reflecting similarities are supported")
    w,h=source_size
    rw,rh=reference_size
    if not all(math.isfinite(x) and 1<=x<=14400 for x in (w,h,rw,rh)):
        raise ValueError("invalid page size")
    corners=m@np.array([[0,w,w,0],[0,0,h,h],[1,1,1,1]],dtype=float)
    x0,y0=corners.min(axis=1)
    x1,y1=corners.max(axis=1)
    if x1<=0 or y1<=0 or x0>=rw or y0>=rh:
        raise ValueError("page would lie entirely outside the reference")
    overflow=bool(x0<-.25 or y0<-.25 or x1>rw+.25 or y1>rh+.25)
    return fitz.Rect(x0,y0,x1,y1),-math.degrees(math.atan2(c,a)),overflow


def place_page(out, source, index, matrix, size, *, allow_clipping=False):
    """The exact vector placement shared by preview and export."""
    page=source[index]
    before=(page.rect.width,page.rect.height)
    target,angle,overflow=placement(matrix,before,size)
    if overflow and not allow_clipping:
        raise ValueError("paper clipping requires explicit review")
    page.remove_rotation()
    if not np.allclose(before,(page.rect.width,page.rect.height),atol=.01):
        raise ValueError("unexpected display size after rotation normalization")
    output=out.new_page(width=size[0],height=size[1])
    if page.get_contents():
        output.show_pdf_page(target,source,index,rotate=angle,keep_proportion=True)
    return output,overflow


def export_reviewed(scan_paths, report, reviews, destination):
    """Create a new reference-sized PDF from ALL source pages.

    reviews: ordered mappings with source/page, confirmed=True, and optional
    allow_paper_clipping=True. The caller must show the geometry and clipping
    warning before recording consent. No numbers are guessed here.
    The report is an in-process proposal; not a trusted external file format.
    """
    paths=tuple(real_path(p) for p in scan_paths)
    if not 1<=len(paths)<=32 or len(set(paths))!=len(paths):
        raise ValueError("expected distinct source PDFs")
    dest=Path(destination)
    if dest.suffix.lower()!=".pdf" or not dest.parent.is_dir():
        raise ValueError("choose a new PDF in an existing directory")
    if dest.exists() or dest.is_symlink() or dest.resolve() in paths:
        raise FileExistsError("destination already exists or is an input")
    if report.get("schema")!=2:
        raise ValueError("reanalyze with current report schema")
    hashes=tuple(report["source_sha256"])
    if len(hashes)!=len(paths) or any(fingerprint(p)!=h for p,h in zip(paths,hashes)):
        raise ValueError("source changed; reanalysis required")
    size=tuple(report["reference_size_points"])
    reviews=list(reviews)
    proposed={}
    for p in report["pages"]:
        key=(p["source"],p["page"])
        if key in proposed:
            raise ValueError("duplicate proposal")
        proposed[key]=p
    ordered=[(r["source"],r["page"]) for r in reviews]
    if not ordered or len(ordered)>500 or len(ordered)!=len(set(ordered)) or set(ordered)!=set(proposed):
        raise ValueError("every original page must occur exactly once")
    temp=None
    try:
        with ExitStack() as stack:
            docs=[stack.enter_context(_open(p)) for p in paths]
            actual={(s,i) for s,d in enumerate(docs,1) for i in range(1,len(d)+1)}
            if actual!=set(ordered):
                raise ValueError("page identities changed")
            for doc in docs:
                if _visual_only_issues(doc) or doc.get_toc():
                    raise ValueError("interactive PDF features or outlines cannot be preserved")
            out=stack.enter_context(fitz.open())
            for r,key in zip(reviews,ordered):
                p=proposed[key]
                if r.get("confirmed") is not True or p["registration"]["reason"] not in ("proposal","manual_proposal"):
                    raise ValueError("unreviewed or unresolved page")
                source=docs[key[0]-1]
                page=source[key[1]-1]
                place_page(out,source,key[1]-1,p["display_points_matrix"],size,
                           allow_clipping=r.get("allow_paper_clipping") is True)
            with tempfile.NamedTemporaryFile(prefix=".smart-align-",suffix=".pdf",
                                             dir=dest.parent,delete=False) as stream:
                temp=Path(stream.name)
            out.save(temp,garbage=1,deflate=False)
        with fitz.open(temp) as check:
            if len(check)!=len(ordered) or any(
                abs(p.rect.width-size[0])>.01 or abs(p.rect.height-size[1])>.01
                or p.rotation!=0 for p in check):
                raise RuntimeError("output geometry or page count mismatch")
        if any(fingerprint(p)!=h for p,h in zip(paths,hashes)):
            raise ValueError("source changed during export")
        publish_new_file(temp,dest)
        return {"pages":len(ordered),"bytes":dest.stat().st_size}
    finally:
        if temp is not None:
            temp.unlink(missing_ok=True)
