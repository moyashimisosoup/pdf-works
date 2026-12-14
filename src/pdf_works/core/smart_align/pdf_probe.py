"""Standalone local PDF analysis probe, not an editor or a PDF exporter."""
from dataclasses import asdict
import argparse
import json
import math
from hashlib import sha256

import fitz
import numpy as np

from .anchors import suggest_anchors
from .digits import MnistOnnx, propose_with_reference
from .registration import aligned_preview, register


def _open(path):
    doc = fitz.open(path)
    if not doc.is_pdf or doc.needs_pass or doc.is_encrypted or not 1 <= len(doc) <= 500:
        doc.close()
        raise ValueError("expected unencrypted PDF with 1–500 pages")
    return doc


def _render(page, dpi):
    s = dpi / 72
    r = page.rect
    w,h = math.ceil(r.width*s)+2, math.ceil(r.height*s)+2
    if min(w,h)<64 or max(w,h)>3500 or w*h>8_000_000:
        raise ValueError("page exceeds analysis image limits")
    pix = page.get_pixmap(matrix=fitz.Matrix(s,s), colorspace=fitz.csGRAY,
                          alpha=False, annots=False)
    gray = np.frombuffer(pix.samples,dtype=np.uint8).reshape(pix.height,pix.width)
    # Pixel centers: displayed page point -> analysis array pixel.
    mapping = np.array([[s,0,-pix.x-.5],[0,s,-pix.y-.5],[0,0,1.]])
    return gray,mapping


def _rect(values, shape):
    if len(values)!=4 or any(type(v) not in (int,float) or not math.isfinite(v)
                              or not 0<=v<=1 for v in values):
        raise ValueError("expected four normalized ROI coordinates")
    x,y,xx,yy=values
    if x>=xx or y>=yy:
        raise ValueError("empty normalized ROI")
    h,w=shape
    return (math.floor(x*w),math.floor(y*h),math.ceil(xx*w),math.ceil(yy*h))


def analyze(reference_path, scan_paths, anchors=None, *, number_roi=None,
            reference_page=1, dpi=144, predictor=None, progress=None, number_reader=None):
    """Analyze paths locally; return proposals only. No filenames or images in report.

    Source and page numbers are one-based in the supplied order. Matrices are
    display-point coordinates, not raw PDF content coordinates; not export-ready.
    """
    if predictor is not None and number_reader is not None:
        raise ValueError("choose either the existing digit predictor or a local number reader")
    paths=tuple(scan_paths)
    if not 1<=len(paths)<=32 or type(dpi) is not int or not 72<=dpi<=200:
        raise ValueError("expected 1–32 PDFs and 72–200 dpi")
    def fingerprint(path):
        with open(path,"rb") as stream:
            digest=sha256()
            while chunk:=stream.read(1024*1024):
                digest.update(chunk)
        return digest.hexdigest()
    hashes=[fingerprint(p) for p in paths]
    ref_hash=fingerprint(reference_path)
    total=0
    for path in paths:
        with _open(path) as doc:
            total+=len(doc)
    if total>500:
        raise ValueError("combined page limit exceeded")
    with _open(reference_path) as doc:
        if type(reference_page) is not int or not 1<=reference_page<=len(doc):
            raise ValueError("reference page not found")
        page=doc[reference_page-1]
        size=(page.rect.width,page.rect.height)
        ref,ref_map=_render(page,dpi)
    roi=_rect(number_roi,ref.shape) if number_roi is not None else None
    automatic=anchors is None
    anchors=suggest_anchors(ref,(roi,) if roi else ()) if automatic else tuple(_rect(a,ref.shape) for a in anchors)
    if roi and any(max(roi[0],x)<min(roi[2],xx) and max(roi[1],y)<min(roi[3],yy)
                   for x,y,xx,yy in anchors):
        raise ValueError("number ROI must not overlap fixed anchors")
    results=[]
    for source_index,path in enumerate(paths,1):
        with _open(path) as doc:
            for page_index,page in enumerate(doc,1):
                gray,scan_map=_render(page,dpi)
                proposal=register(ref,gray,anchors)
                item={"source":source_index,"page":page_index,
                      "registration":asdict(proposal),"display_points_matrix":None,
                      "source_size_points":(page.rect.width,page.rect.height),
                      "number":None,"review_required":True}
                if proposal.matrix is not None:
                    m=np.vstack([proposal.matrix,[0,0,1]])
                    physical=np.linalg.inv(ref_map)@m@scan_map
                    item["display_points_matrix"]=physical[:2].tolist()
                    if roi and (predictor is not None or number_reader is not None):
                        aligned=aligned_preview(gray,ref.shape,proposal)
                        x,y,xx,yy=roi
                        crop, reference_crop = aligned[y:yy,x:xx], ref[y:yy,x:xx]
                        suggestion = (number_reader(crop, reference_crop) if number_reader is not None
                                      else propose_with_reference(crop, reference_crop, predictor))
                        item["number"]=asdict(suggestion)
                results.append(item)
                if progress:
                    progress(len(results),total)
    if (len(results)!=total or fingerprint(reference_path)!=ref_hash
            or any(fingerprint(p)!=h for p,h in zip(paths,hashes))):
        raise ValueError("source page count changed during analysis")
    return {"schema":2,"source_sha256":hashes,"reference_size_points":size,"reference_sha256":ref_hash,"analysis_dpi":dpi,"reference_page":reference_page,
            "pages":results,"export_supported":True,
            "anchors_pixels":anchors,"reference_shape":ref.shape,"automatic_anchors":automatic}


def main(argv=None):
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--reference",required=True)
    parser.add_argument("--template",required=True,help="local JSON normalized anchor configuration")
    parser.add_argument("--model",help="optional local MNIST-12 ONNX file")
    parser.add_argument("--model-sha256")
    parser.add_argument("scans",nargs="+")
    args=parser.parse_args(argv)
    if bool(args.model)!=bool(args.model_sha256):
        parser.error("model and model digest must be supplied together")
    with open(args.template,encoding="utf-8") as stream:
        cfg=json.load(stream)
    predictor=MnistOnnx(args.model,args.model_sha256) if args.model else None
    report=analyze(args.reference,args.scans,cfg.get("anchors"),
                   number_roi=cfg.get("number_roi"),reference_page=cfg.get("reference_page",1),
                   dpi=cfg.get("dpi",144),predictor=predictor)
    print(json.dumps(report,ensure_ascii=False,allow_nan=False,indent=2))


if __name__=="__main__":
    main()
