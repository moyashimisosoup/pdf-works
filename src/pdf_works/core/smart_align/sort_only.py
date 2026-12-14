"""Reference-free, source-page preserving first Smart Align wizard route."""
from contextlib import ExitStack
from dataclasses import asdict
from pathlib import Path
import tempfile

import cv2
import fitz
import numpy as np

from ..alignment import _visual_only_issues
from ..file_commit import publish_new_file
from .digits import MnistOnnx, propose_number
from .export import fingerprint
from .model_assets import MODEL_SHA256
from .ordering import AnswerGroup, plan_order
from .pdf_probe import _open, _rect
from .review import _image


def find_boxes(gray):
    """Suggest closed printed rectangular cells; never select a cell automatically."""
    h, w = gray.shape
    ink = cv2.threshold(gray, 0, 255, cv2.THRESH_BINARY_INV + cv2.THRESH_OTSU)[1]
    horizontal = cv2.morphologyEx(ink, cv2.MORPH_OPEN, np.ones((1, max(12, w // 45)), np.uint8))
    vertical = cv2.morphologyEx(ink, cv2.MORPH_OPEN, np.ones((max(12, h // 60), 1), np.uint8))
    grid = cv2.bitwise_or(horizontal, vertical)
    contours, _ = cv2.findContours(grid, cv2.RETR_LIST, cv2.CHAIN_APPROX_SIMPLE)
    boxes = []
    for contour in contours:
        x, y, bw, bh = cv2.boundingRect(contour)
        if bw < 18 or bh < 16 or bw * bh > .24 * w * h:
            continue
        poly = cv2.approxPolyDP(contour, .025 * cv2.arcLength(contour, True), True)
        if len(poly) != 4 or abs(cv2.contourArea(contour)) < .75 * bw * bh:
            continue
        pad = 3
        rect = ((x + pad) / w, (y + pad) / h, (x + bw - pad) / w, (y + bh - pad) / h)
        if not any(max(abs(a-b) for a,b in zip(rect, prior)) < .008 for prior in boxes):
            boxes.append(rect)
    return sorted(boxes, key=lambda r: (r[1], r[0]))[:128]


def _paths(values):
    paths = tuple(Path(p).resolve(strict=True) for p in values)
    if not 1 <= len(paths) <= 32 or len(set(paths)) != len(paths):
        raise ValueError("1〜32個の重複しないPDFを選択してください。")
    return paths


def _geometry(page):
    return [page.rotation, list(page.mediabox), list(page.cropbox),
            list(page.bleedbox), list(page.trimbox), list(page.artbox)]


def _check(doc):
    if _visual_only_issues(doc) or doc.get_toc():
        raise ValueError("注釈・リンク・署名・添付・しおり等のあるPDFは対象外です。")


def _unchanged(paths, report):
    if report.get("schema") != "sort-only-v1":
        raise ValueError("再取り込みが必要です。")
    hashes = report["source_sha256"]
    if len(hashes) != len(paths) or any(fingerprint(p) != h for p, h in zip(paths, hashes)):
        raise ValueError("答案PDFが変更されました。再取り込みしてください。")


def inventory(scan_paths):
    paths = _paths(scan_paths)
    hashes = [fingerprint(p) for p in paths]
    pages = []
    for source, path in enumerate(paths, 1):
        with _open(path) as doc:
            _check(doc)
            if len(pages) + len(doc) > 500:
                raise ValueError("合計500ページまでです。")
            for index, page in enumerate(doc, 1):
                pages.append({"source": source, "page": index, "geometry": _geometry(page)})
    report = {"schema": "sort-only-v1", "source_sha256": hashes, "pages": pages}
    _unchanged(paths, report)
    return report


def _gray(image):
    return np.frombuffer(image["samples"], np.uint8).reshape(image["height"], image["width"])


def page_preview(scan_paths, report, index, roi=None):
    paths = _paths(scan_paths)
    _unchanged(paths, report)
    if type(index) is not int or not 0 <= index < len(report["pages"]):
        raise ValueError("ページがありません。")
    item = report["pages"][index]
    with _open(paths[item["source"] - 1]) as doc:
        image = _image(doc[item["page"] - 1], 144)
    gray = _gray(image)
    crop = None
    if roi is not None:
        x,y,xx,yy = _rect(roi, gray.shape)
        patch = np.ascontiguousarray(gray[y:yy,x:xx])
        crop = {"width": patch.shape[1], "height": patch.shape[0], "samples": patch.tobytes()}
    _unchanged(paths, report)
    return {"image": image, "boxes": find_boxes(gray), "crop": crop}


def analyze(scan_paths, report, roi, model=None, progress=lambda *_: None):
    """Only provisional candidates for matching geometry/nearby detected cells.
    Uncertain geometry or a missing box stays manual; no registration is applied.
    """
    paths = _paths(scan_paths)
    _unchanged(paths, report)
    _rect(roi, (1000, 1000))
    predictor = MnistOnnx(model, MODEL_SHA256) if model else None
    results = []
    first = report["pages"][0]["geometry"]
    with ExitStack() as stack:
        docs = [stack.enter_context(_open(p)) for p in paths]
        for i, item in enumerate(report["pages"]):
            result = {"text": None, "reason": "manual_review_required", "roi": roi}
            if predictor and item["geometry"] == first:
                gray = _gray(_image(docs[item["source"]-1][item["page"]-1], 144))
                matches = [r for r in find_boxes(gray)
                           if max(abs(a-b) for a,b in zip(r,roi)) <= .012]
                if len(matches) == 1:
                    x,y,xx,yy = _rect(matches[0], gray.shape)
                    patch = gray[y:yy,x:xx]
                    if patch.size <= 500_000:
                        result = asdict(propose_number(patch, predictor))
                        result["roi"] = matches[0]
            results.append(result)
            progress(i+1, len(report["pages"]))
    _unchanged(paths, report)
    return results


def export_sorted(scan_paths, report, reviews, destination, maximum=40):
    """Every page must be explicitly confirmed. Copy PDF pages without transforms."""
    paths = _paths(scan_paths)
    _unchanged(paths, report)
    actual = inventory(paths)
    if actual != report:
        raise ValueError("ページ構成が変わりました。")
    if len(reviews) != len(report["pages"]):
        raise ValueError("全ページを確認してください。")
    groups = [AnswerGroup((str(i),), r.get("number"), r.get("confirmed") is True)
              for i,r in enumerate(reviews)]
    order, issues = plan_order(groups, maximum=maximum)
    if issues:
        raise ValueError("未確認・重複・範囲外の番号があります。")
    dest = Path(destination)
    if (dest.suffix.lower() != ".pdf" or not dest.parent.is_dir()
            or dest.exists() or dest.is_symlink() or dest.resolve() in paths):
        raise ValueError("原本と異なる、新しいPDF名を指定してください。")
    temp = None
    try:
        with ExitStack() as stack:
            docs = [stack.enter_context(_open(p)) for p in paths]
            out = stack.enter_context(fitz.open())
            expected = []
            for key in order:
                item = report["pages"][int(key)]
                doc = docs[item["source"]-1]
                page = item["page"]-1
                out.insert_pdf(doc, from_page=page, to_page=page, links=False, annots=False)
                expected.append(item["geometry"])
            with tempfile.NamedTemporaryFile(prefix=".smart-sort-", suffix=".pdf",
                                             dir=dest.parent, delete=False) as stream:
                temp = Path(stream.name)
            out.save(temp, garbage=1, deflate=False)
        with fitz.open(temp) as check:
            if len(check) != len(order) or [_geometry(page) for page in check] != expected:
                raise ValueError("出力のページ寸法・向きが元と一致しません。")
        _unchanged(paths, report)
        publish_new_file(temp, dest)
        return {"pages": len(order), "bytes": dest.stat().st_size}
    finally:
        if temp is not None:
            temp.unlink(missing_ok=True)
