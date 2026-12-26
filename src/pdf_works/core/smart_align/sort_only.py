"""Reference-free, source-page preserving first Smart Align wizard route."""
from contextlib import ExitStack
from dataclasses import asdict
from pathlib import Path

import cv2
import pymupdf as fitz
import numpy as np

from ..alignment import _visual_only_issues
from ..file_access import partial_file, real_path, why_unreadable
from ..file_commit import publish_new_file, require_free_space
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
    for value in values:
        if not Path(value).is_file():
            raise ValueError(f"ファイルが見つかりません：{Path(value).name}")
    paths = tuple(real_path(p) for p in values)
    if not 1 <= len(paths) <= 32 or len(set(paths)) != len(paths):
        raise ValueError("1〜32個の重複しないPDFを選択してください。")
    return paths


def _open_named(path):
    """Say which file cannot be used, and why, in the user's language."""
    try:
        doc = fitz.open(path)
    except Exception as exc:
        raise ValueError(f"開けません。{why_unreadable(path)}：{path.name}") from exc
    reason = ("PDFではありません" if not doc.is_pdf else
              "パスワード付きのPDFは使えません" if doc.needs_pass or doc.is_encrypted else
              "ページがありません" if len(doc) < 1 else
              "1つのPDFは500ページまでです" if len(doc) > 500 else None)
    if reason:
        doc.close()
        raise ValueError(f"{reason}：{path.name}")
    return doc


def _geometry(page):
    return [page.rotation, list(page.mediabox), list(page.cropbox),
            list(page.bleedbox), list(page.trimbox), list(page.artbox)]


ISSUES = {"signature": "電子署名", "attachments": "添付ファイル", "links": "リンク",
          "annotations": "注釈", "widgets": "入力欄"}


def _check(doc, name):
    found = [ISSUES[issue] for issue in _visual_only_issues(doc)]
    if doc.get_toc():
        found.append("しおり")
    if found:
        raise ValueError(f"{'・'.join(found)}のあるPDFは並べ替えできません：{name}")


def _stat(path):
    info = path.stat()
    return [info.st_size, info.st_mtime_ns]


def _unchanged(paths, report):
    if report.get("schema") != "sort-only-v1":
        raise ValueError("再取り込みが必要です。")
    hashes = report["source_sha256"]
    if len(hashes) != len(paths) or any(fingerprint(p) != h for p, h in zip(paths, hashes)):
        raise ValueError("答案PDFが変更されました。再取り込みしてください。")


def _not_touched(paths, report):
    """Cheap check for display. Analysis and export compare the full hashes."""
    if report.get("schema") != "sort-only-v1":
        raise ValueError("再取り込みが必要です。")
    if [_stat(p) for p in paths] != report["source_stat"]:
        _unchanged(paths, report)


def _content(report):
    return {key: value for key, value in report.items() if key not in ("source_stat", "reference_sha256")}


def inventory(scan_paths):
    paths = _paths(scan_paths)
    stats = [_stat(p) for p in paths]
    hashes = [fingerprint(p) for p in paths]
    pages = []
    for source, path in enumerate(paths, 1):
        with _open_named(path) as doc:
            _check(doc, path.name)
            if len(pages) + len(doc) > 500:
                raise ValueError("合計500ページまでです。")
            for index, page in enumerate(doc, 1):
                pages.append({"source": source, "page": index, "geometry": _geometry(page)})
    report = {"schema": "sort-only-v1", "source_sha256": hashes, "source_stat": stats, "pages": pages}
    _unchanged(paths, report)
    return report


def open_sources(scan_paths, reference_path=None):
    """Inventory and the page for choosing the number field, in one task."""
    report = inventory(scan_paths)
    if reference_path is None:
        return {"report": report, "preview": page_preview(scan_paths, report, 0)}
    path = Path(reference_path)
    if not path.is_file():
        raise ValueError(f"見本PDFが見つかりません：{path.name}")
    report["reference_sha256"] = fingerprint(path)
    with _open_named(real_path(path)) as doc:
        image = _image(doc[0], 144)
    return {"report": report, "preview": {"image": image, "boxes": find_boxes(_gray(image)), "crop": None}}


def page_images(scan_paths, report, indices, placements=None, size=None):
    """Images of several pages, for showing the next answers without waiting.

    With placements (matrices by index), they show the corrected pages.
    """
    paths = _paths(scan_paths)
    _not_touched(paths, report)
    if not 1 <= len(indices) <= 16 or any(not 0 <= i < len(report["pages"]) for i in indices):
        raise ValueError("ページがありません。")
    images = {}
    with ExitStack() as stack:
        docs = {}
        for index in indices:
            item = report["pages"][index]
            source = item["source"] - 1
            if source not in docs:
                docs[source] = stack.enter_context(_open(paths[source]))
            if placements is None:
                images[index] = _image(docs[source][item["page"] - 1], 144)
            else:
                from .sort_align import corrected_image
                images[index] = corrected_image(docs[source], item["page"] - 1, placements[index], size)
    _not_touched(paths, report)
    return images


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


def align(scan_paths, report, roi, reference_path=None, model=None, progress=lambda *_: None):
    """Like analyze, and match each page to the sample or to the first answer."""
    from .sort_align import analyze_aligned, check_reference
    paths = _paths(scan_paths)
    _unchanged(paths, report)
    if reference_path is not None:
        reference_path = check_reference(reference_path, report["reference_sha256"])
    result = analyze_aligned(paths, report, roi, reference_path, model, progress)
    _unchanged(paths, report)
    return result


def analyze(scan_paths, report, roi, model=None, progress=lambda *_: None):
    """Only provisional candidates for matching geometry/nearby detected cells.
    Uncertain geometry or a missing box stays manual; no registration is applied.
    """
    paths = _paths(scan_paths)
    _unchanged(paths, report)
    _rect(roi, (1000, 1000))
    try:
        predictor = MnistOnnx(model, MODEL_SHA256) if model else None
    except Exception as exc:
        raise ValueError("数字認識モデルを使えません。検証済みのファイルを選び直してください。") from exc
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


def export_sorted(scan_paths, report, reviews, destination, maximum=40, alignment=None):
    """Every page must be explicitly confirmed.

    Without an alignment the PDF pages are copied without transforms.
    """
    paths = _paths(scan_paths)
    _unchanged(paths, report)
    actual = inventory(paths)
    if _content(actual) != _content(report):
        raise ValueError("ページ構成が変わりました。")
    if len(reviews) != len(report["pages"]):
        raise ValueError("全ページを確認してください。")
    if alignment is not None:
        from .sort_align import export_aligned_sort
        return export_aligned_sort(paths, alignment, reviews, destination, maximum)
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
                # final=0 keeps the copy map, so shared fonts and images are written once.
                out.insert_pdf(doc, from_page=page, to_page=page, links=False, annots=False, final=0)
                expected.append(item["geometry"])
            require_free_space(dest.parent, sum(p.stat().st_size for p in paths))
            with partial_file(prefix=".smart-sort-", suffix=".pdf",
                                             dir=dest.parent) as stream:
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
