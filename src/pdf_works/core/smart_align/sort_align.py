"""Optional position and size correction for the number order wizard.

The base is the first answer sheet or a blank sample. Without a sample, only
printing that several answers share guides the match, so handwriting on the first
sheet does not. A page that cannot be matched stays as it is until a person
adjusts it; nothing is saved without a review of every page.
"""
import math
from pathlib import Path

import cv2
import pymupdf as fitz
import numpy as np

from ..file_access import real_path
from ..file_commit import require_free_space
from .digits import MnistOnnx, propose_number, propose_with_reference
from .export import export_reviewed, fingerprint, place_page
from .model_assets import MODEL_SHA256
from .ordering import AnswerGroup, plan_order
from .pdf_probe import _open, _rect, _render
from .registration import _match, _rotate
from .review import _image

DPI, COARSE = 144, .5
COMPARED_PAGES, MOST_MARKS, FEWEST_MARKS = 7, 28, 8
NO_COMMON_PRINT = ("答案に共通する印刷部分が足りず、位置を合わせられません。"
                   "「取り込み」へ戻り、記入のない見本PDFを基準に選んでください。")
NO_PRINT = "見本PDFの印刷部分が足りず、位置を合わせられません。別の見本PDFを選んでください。"


def _small(gray):
    return cv2.resize(gray, None, fx=COARSE, fy=COARSE, interpolation=cv2.INTER_AREA)


def _center(rect):
    return (rect[0] + rect[2] - 1) / 2, (rect[1] + rect[3] - 1) / 2


def _cut(image, rect):
    return image[rect[1]:rect[3], rect[0]:rect[2]]


def find_marks(base, excluded):
    """Small patches with corners, spread over the page and unlike their surroundings."""
    h, w = base.shape
    tw, th = round(w * .12), round(h * .07)
    x0, y0, x1, y1 = excluded
    marks = []
    for y in range(0, h - th + 1, th // 2):
        for x in range(0, w - tw + 1, tw // 2):
            rect = (x, y, x + tw, y + th)
            patch = _cut(base, rect)
            if max(x, x0) < min(x + tw, x1) and max(y, y0) < min(y + th, y1) or patch.std() < 12:
                continue
            corners = cv2.goodFeaturesToTrack(patch, 40, .05, 4)
            if corners is None or len(corners) < 5:
                continue
            reach = round(.08 * min(w, h))
            sx, sy = max(0, x - reach), max(0, y - reach)
            response = cv2.matchTemplate(base[sy:y + th + reach, sx:x + tw + reach], patch, cv2.TM_CCOEFF_NORMED)
            response[max(0, y - sy - 5):y - sy + 6, max(0, x - sx - 5):x - sx + 6] = -1
            if response.max() < .85:
                marks.append((len(corners) * (1 - float(response.max())), rect))
    return sorted(marks, reverse=True)


def spread(marks, shape, count=MOST_MARKS):
    """The best marks without overlap, taking turns between the parts of the page."""
    h, w = shape
    chosen, parts = [], {}
    for limit in (1, 2, 3, 9):
        for _, r in marks:
            part = (r[0] + r[2]) * 2 // w, (r[1] + r[3]) * 5 // (2 * h)
            if (len(chosen) < count and parts.get(part, 0) < limit and
                    all(min(r[2], c[2]) <= max(r[0], c[0]) or min(r[3], c[3]) <= max(r[1], c[1]) for c in chosen)):
                chosen.append(r)
                parts[part] = parts.get(part, 0) + 1
    return chosen


def _picture(page):
    try:
        return _render(page, DPI)
    except ValueError as exc:
        raise ValueError("用紙が大きすぎるか小さすぎるため、位置を合わせられないページがあります。") from exc


def _fit(source, target, tolerance):
    """A similarity most marks agree on, or None."""
    source, target = np.asarray(source, np.float32), np.asarray(target, np.float32)
    if len(source) < FEWEST_MARKS:
        return None
    matrix, inliers = cv2.estimateAffinePartial2D(source, target, method=cv2.RANSAC, ransacReprojThreshold=tolerance,
                                                  maxIters=5000, confidence=.999)
    if matrix is None or not np.isfinite(matrix).all():
        return None
    return matrix, inliers.ravel().astype(bool)


def _turns(gray, shape):
    h, w = shape
    for angle in (0, 180, 90, 270):
        turned, rotate = _rotate(gray, angle)
        if abs(turned.shape[1] / turned.shape[0] / (w / h) - 1) <= .08:
            s = w / turned.shape[1]
            # Uniform scaling; a slightly different height is split evenly.
            normal = np.array([[s, 0, (s - 1) / 2], [0, s, (h - s * turned.shape[0]) / 2 + (s - 1) / 2], [0, 0, 1]])
            yield angle, normal @ rotate


def register_marks(base, gray, marks):
    """Matrix from page pixels to base pixels, or None. Covered marks are outvoted."""
    h, w = base.shape
    small = _small(base)
    sh, sw = small.shape
    rects = [tuple(round(v * COARSE) for v in r) for r in marks]
    reach = round(.09 * min(sw, sh))
    half = np.array([[COARSE, 0, (COARSE - 1) / 2], [0, COARSE, (COARSE - 1) / 2], [0, 0, 1]])
    best = None
    for angle, turn in _turns(gray, base.shape):
        image = cv2.warpAffine(gray, (half @ turn)[:2], (sw, sh), flags=cv2.INTER_AREA, borderValue=255)
        found = [(_match(image, _cut(small, r), r, reach), r) for r in rects]
        found = [(m[1], _center(r)) for m, r in found if m and m[0] >= .45]
        fit = _fit(*zip(*found), 3.) if found else None
        if fit and (best is None or fit[1].sum() > best[1]):
            best = np.linalg.inv(half) @ np.vstack([fit[0], [0, 0, 1]]) @ half @ turn, fit[1].sum()
        if best and best[1] >= .6 * len(marks):
            break
    if best is None:
        return None
    # Again in full resolution, with the coarse result already applied.
    image = cv2.warpAffine(gray, best[0][:2], (w, h), borderValue=255)
    found = [(_match(image, _cut(base, r), r, 8, refine=True), r) for r in marks]
    found = [(m[1], _center(r)) for m, r in found if m and m[0] >= .5]
    fit = _fit(*zip(*found), 2.) if found else None
    if fit is None or fit[1].sum() < max(FEWEST_MARKS, .35 * len(marks)):
        return None
    used = np.asarray([t for _, t in found], np.float32)[fit[1]]
    if cv2.contourArea(cv2.convexHull(used)) < .15 * w * h:
        return None
    matrix = np.vstack([fit[0], [0, 0, 1]]) @ best[0]
    scale = math.hypot(matrix[0, 0], matrix[1, 0]) * gray.shape[1] / w
    skew = math.degrees(math.atan2(matrix[1, 0], matrix[0, 0])) % 90
    if min(skew, 90 - skew) > 8 or max(abs(matrix[:2] @ [gray.shape[1] / 2, gray.shape[0] / 2, 1]
                                           - [w / 2, h / 2]) / [w, h]) > .2:
        return None
    return matrix


def common_marks(base, pages, marks):
    """Marks that most of the other answers also show: printing, not handwriting."""
    small, votes = _small(base), {r: [] for _, r in marks}
    sh, sw = small.shape
    rects = {r: tuple(round(v * COARSE) for v in r) for _, r in marks}
    half = np.array([[COARSE, 0, 0], [0, COARSE, 0], [0, 0, 1]])
    for gray in pages:
        best = None
        for angle, turn in _turns(gray, base.shape):
            image = cv2.warpAffine(gray, (half @ turn)[:2], (sw, sh), flags=cv2.INTER_AREA, borderValue=255)
            scores = {r: (_match(image, _cut(small, s), s, round(.09 * min(sw, sh))) or (0,))[0] for r, s in rects.items()}
            if best is None or sum(scores.values()) > sum(best.values()):
                best = scores
            if best and np.median(list(best.values())) > .6:
                break
        for r, score in (best or {}).items():
            votes[r].append(score)
    kept = [(float(np.median(v)), r) for r, v in votes.items() if v and np.median(v) >= .55]
    return sorted(kept, reverse=True)


def _choose_marks(paths, report, base, reference_path, roi):
    marks = find_marks(base, roi)
    others = range(1, len(report["pages"]))
    if reference_path is None and others:
        step = max(1, len(others) / COMPARED_PAGES)
        images = []
        for index in sorted({others[int(i * step)] for i in range(min(COMPARED_PAGES, len(others)))}):
            item = report["pages"][index]
            with _open(paths[item["source"] - 1]) as doc:
                images.append(_picture(doc[item["page"] - 1])[0])
        marks = common_marks(base, images, [(0, r) for r in spread(marks, base.shape, 60)])
    chosen = spread(marks, base.shape) if marks else []
    if len(chosen) < FEWEST_MARKS + 2:
        raise ValueError(NO_PRINT if reference_path else NO_COMMON_PRINT)
    return chosen


def analyze_aligned(paths, report, roi, reference_path=None, model=None, progress=lambda *_: None):
    """Match every page to the base and suggest numbers. Both need a review."""
    cv2.setNumThreads(2)  # Hardly slower than all cores, and the computer stays usable.
    try:
        predictor = MnistOnnx(model, MODEL_SHA256) if model else None
    except Exception as exc:
        raise ValueError("数字認識モデルを使えません。検証済みのファイルを選び直してください。") from exc
    source = reference_path or paths[0]
    with _open(source) as doc:
        size = (doc[0].rect.width, doc[0].rect.height)
        base, base_map = _picture(doc[0])
    x, y, xx, yy = _rect(roi, base.shape)
    # The answers differ in the number field; keep a little distance from it.
    marks = _choose_marks(paths, report, base, reference_path, (x - 6, y - 6, xx + 6, yy + 6))
    pages, results = [], []
    for index, path in enumerate(paths, 1):
        with _open(path) as doc:
            for number, page in enumerate(doc, 1):
                gray, gray_map = _picture(page)
                matrix = register_marks(base, gray, marks)
                item = {"source": index, "page": number, "source_size_points": (page.rect.width, page.rect.height),
                        "matched_matrix": None, "display_points_matrix": None}
                result = {"text": None, "reason": "manual_review_required"}
                if matrix is not None:
                    item["matched_matrix"] = (np.linalg.inv(base_map) @ matrix @ gray_map)[:2].tolist()
                    if predictor:
                        patch = np.ascontiguousarray(cv2.warpAffine(gray, matrix[:2], base.shape[::-1],
                                                                    borderValue=255)[y:yy, x:xx])
                        # A number written on the first answer must not be subtracted.
                        found = propose_with_reference(patch, base[y:yy, x:xx], predictor) if reference_path \
                            else propose_number(patch, predictor)
                        result = {"text": found.text, "reason": found.reason}
                pages.append(item)
                results.append(result)
                progress(len(pages), len(report["pages"]))
    return {"alignment": {"schema": 2, "source_sha256": report["source_sha256"], "reference_sha256": fingerprint(source),
                          "reference_size_points": size, "reference_page": 1, "reference_shape": base.shape,
                          "anchors_pixels": marks, "pages": pages}, "results": results}


def ink_lost(page, matrix, size):
    """Whether writing or printing would fall outside the new paper."""
    gray, mapping = _render(page, 72)
    y, x = np.nonzero(gray < 190)
    points = np.asarray(matrix) @ np.linalg.inv(mapping) @ np.stack([x, y, np.ones_like(x)]).astype(float)
    outside = (points[0] < -.5) | (points[1] < -.5) | (points[0] > size[0] + .5) | (points[1] > size[1] + .5)
    return int(outside.sum()) > 6


def corrected_image(doc, index, matrix, size, dpi=144):
    """What will be saved, and whether something written would be cut off."""
    lost = ink_lost(doc[index], matrix, size)
    with fitz.open() as out:
        page, _ = place_page(out, doc, index, matrix, size, allow_clipping=True)
        return {**_image(page, dpi), "lost": lost}


def export_aligned_sort(paths, alignment, reviews, destination, maximum):
    order, issues = plan_order([AnswerGroup((str(i),), r.get("number"), r.get("confirmed") is True)
                                for i, r in enumerate(reviews)], maximum=maximum)
    if issues or len(reviews) != len(alignment["pages"]):
        raise ValueError("未確認・重複・範囲外の番号があります。")
    dest = Path(destination)
    if (dest.suffix.lower() != ".pdf" or not dest.parent.is_dir()
            or dest.exists() or dest.is_symlink() or dest.resolve() in paths):
        raise ValueError("原本と異なる、新しいPDF名を指定してください。")
    require_free_space(dest.parent, sum(p.stat().st_size for p in paths))
    pages, ordered = [], []
    for page, review in zip(alignment["pages"], reviews):
        with _open(paths[page["source"] - 1]) as doc:
            if (review.get("allow_clipping") is not True and
                    ink_lost(doc[page["page"] - 1], page["display_points_matrix"], alignment["reference_size_points"])):
                raise ValueError("筆跡が用紙の外へ切れるページがあります。確認してください。")
        # The person who confirmed it saw this placement, matched or not.
        pages.append({**page, "registration": {"reason": "manual_proposal"}})
    for key in order:
        page = pages[int(key)]
        ordered.append({"source": page["source"], "page": page["page"], "confirmed": True, "allow_paper_clipping": True})
    return export_reviewed(paths, {**alignment, "pages": pages}, ordered, dest)


def check_reference(path, expected=None):
    path = real_path(path)
    if expected is not None and fingerprint(path) != expected:
        raise ValueError("見本PDFが変更されました。再取り込みしてください。")
    return path
