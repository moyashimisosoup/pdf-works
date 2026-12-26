"""Bounded, local review imagery using the exact export placement.

No GUI, network, file writes, persistent image cache or auto-approval.
"""
import pymupdf as fitz
import numpy as np

from .export import fingerprint, place_page
from .pdf_probe import _open
from ..alignment import _visual_only_issues


def _image(page, dpi):
    s=dpi/72
    w,h=page.rect.width*s,page.rect.height*s
    if max(w,h)>2200 or w*h>3_500_000:
        s*=min(2200/max(w,h),(3_500_000/(w*h))**.5)
    p=page.get_pixmap(matrix=fitz.Matrix(s,s),colorspace=fitz.csGRAY,
                      alpha=False,annots=False)
    return {"width":p.width,"height":p.height,"samples":bytes(p.samples)}


def preview_page(reference_path, scan_paths, report, source, page, *, dpi=120):
    """Return one page before/after/reference and clipping warning.

    source and page are one-based. For unresolved pages, corrected is None.
    Display only: preview does not approve any edit.
    """
    if type(dpi) is not int or not 72<=dpi<=144:
        raise ValueError("preview dpi must be 72–144")
    if report.get("schema")!=2 or not 1<=source<=len(scan_paths):
        raise ValueError("invalid report or source")
    if fingerprint(reference_path)!=report["reference_sha256"]:
        raise ValueError("reference changed; reanalysis required")
    path=scan_paths[source-1]
    expected=report["source_sha256"][source-1]
    if fingerprint(path)!=expected:
        raise ValueError("source changed; reanalysis required")
    proposals=[p for p in report["pages"] if (p["source"],p["page"])==(source,page)]
    if len(proposals)!=1:
        raise ValueError("missing or duplicate proposal")
    proposal=proposals[0]
    with _open(reference_path) as ref, _open(path) as scan, fitz.open() as out:
        rp=ref[report["reference_page"]-1]
        if not np.allclose([rp.rect.width,rp.rect.height],report["reference_size_points"]):
            raise ValueError("reference size changed")
        if not 1<=page<=len(scan):
            raise ValueError("page missing")
        before=_image(scan[page-1],dpi)
        reference=_image(rp,dpi)
        corrected=None
        overflow=False
        blocked=bool(_visual_only_issues(scan) or scan.get_toc())
        if proposal["registration"]["reason"] in ("proposal","manual_proposal") and not blocked:
            output,overflow=place_page(out,scan,page-1,proposal["display_points_matrix"],
                                        report["reference_size_points"],allow_clipping=True)
            corrected=_image(output,dpi)
    if fingerprint(path)!=expected or fingerprint(reference_path)!=report["reference_sha256"]:
        raise ValueError("input changed during preview")
    return {"before":before,"reference":reference,"corrected":corrected,
            "paper_clipping":overflow,"unsupported_features":blocked}
