"""Conservative image-to-template similarity registration.

Coordinates are pixel centers in the supplied grayscale arrays, x right, y down.
The returned 2x3 matrix maps the ORIGINAL scan to the reference, not the inverse.
Analysis only: never modifies a PDF or applies a candidate automatically.
"""
from dataclasses import dataclass
import math

import cv2
import numpy as np

Rect = tuple[int, int, int, int]


@dataclass(frozen=True)
class Registration:
    rotation_cw: int | None
    matrix: tuple[tuple[float, ...], ...] | None
    score: float
    margin: float
    residual_px: float | None
    reason: str


def _gray(image):
    if (not isinstance(image, np.ndarray) or image.ndim != 2
            or image.dtype != np.uint8 or min(image.shape) < 64
            or max(image.shape) > 3500 or image.size > 8_000_000):
        raise ValueError("expected bounded uint8 grayscale image")
    return image


def _rotate(image, angle):
    h, w = image.shape
    if angle == 0:
        return image, np.eye(3)
    if angle == 90:
        return cv2.rotate(image, cv2.ROTATE_90_CLOCKWISE), np.array(
            [[0, -1, h-1], [1, 0, 0], [0, 0, 1]], dtype=float)
    if angle == 180:
        return cv2.rotate(image, cv2.ROTATE_180), np.array(
            [[-1, 0, w-1], [0, -1, h-1], [0, 0, 1]], dtype=float)
    return cv2.rotate(image, cv2.ROTATE_90_COUNTERCLOCKWISE), np.array(
        [[0, 1, 0], [-1, 0, w-1], [0, 0, 1]], dtype=float)


def _match(image, patch, rect, radius, *, refine=False):
    x0, y0, x1, y1 = rect
    h, w = image.shape
    sx, sy = max(0, x0-radius), max(0, y0-radius)
    search = image[sy:min(h, y1+radius), sx:min(w, x1+radius)]
    best = None
    for scale in ((1.0,) if refine else (1.0, 0.97, 1.03, 0.94, 1.06)):
        base = cv2.resize(patch, None, fx=scale, fy=scale)
        ph,pw = base.shape
        if ph > search.shape[0] or pw > search.shape[1]:
            continue
        for angle in ((0,) if refine else (0, -3, 3, -6, 6)):
            p = base if not angle else cv2.warpAffine(
                base, cv2.getRotationMatrix2D(((pw-1)/2,(ph-1)/2),angle,1),
                (pw,ph),borderValue=255)
            response = cv2.matchTemplate(search,p,cv2.TM_CCOEFF_NORMED)
            _,score,_,(x,y) = cv2.minMaxLoc(response)
            if not math.isfinite(score) or (best is not None and score <= best[0]):
                continue
            # Quadratic peak interpolation; bounded to the adjacent pixels.
            def offset(left,center,right):
                d=left-2*center+right
                return float(np.clip(.5*(left-right)/d,-.5,.5)) if d < -1e-6 else 0.
            dx=offset(response[y,x-1],response[y,x],response[y,x+1]) if 0<x<response.shape[1]-1 else 0.
            dy=offset(response[y-1,x],response[y,x],response[y+1,x]) if 0<y<response.shape[0]-1 else 0.
            best = (score,(sx+x+dx+(pw-1)/2,sy+y+dy+(ph-1)/2))
            if score > .995:
                return best
    return best


def _center(rect):
    x0, y0, x1, y1 = rect
    return ((x0+x1-1)/2, (y0+y1-1)/2)


def _candidate(ref, scan, anchors, angle):
    h, w = ref.shape
    oriented, rotate = _rotate(scan, angle)
    oh, ow = oriented.shape
    if abs((ow/oh)/(w/h)-1) > 0.08:
        return None
    # Uniform resolution conversion, not an anisotropic stretch.
    s = w / ow
    normalize = np.array([[s, 0, (s-1)/2],
                          [0, s, (h-s*oh)/2+(s-1)/2], [0, 0, 1]])
    canvas = cv2.warpAffine(oriented, normalize[:2], (w, h), borderValue=255)
    radius = round(0.12 * min(w, h))
    src, dst = [], []
    for rect in anchors[:-1]:  # final anchor is reserved for validation
        x0, y0, x1, y1 = rect
        match = _match(canvas, ref[y0:y1, x0:x1], rect, radius)
        if match is not None and match[0] >= 0.55:
            src.append(match[1])
            dst.append(_center(rect))
    if len(src) < 3:
        return None
    src, dst = np.asarray(src, np.float32), np.asarray(dst, np.float32)
    tolerance = max(2., min(w, h)*0.004)
    mat, inliers = cv2.estimateAffinePartial2D(
        src, dst, method=cv2.RANSAC, ransacReprojThreshold=tolerance)
    if mat is None or inliers is None or not np.isfinite(mat).all():
        return None
    good = inliers.ravel().astype(bool)
    if good.sum() < 3 or good.sum() / len(anchors[:-1]) < 0.75:
        return None
    # Reject nearly collinear anchors, implausible scale or remaining rotation.
    if cv2.contourArea(cv2.convexHull(dst[good])) < w*h*0.025:
        return None
    scale = math.hypot(mat[0, 0], mat[1, 0])
    skew = math.degrees(math.atan2(mat[1, 0], mat[0, 0]))
    if not 0.85 <= scale <= 1.15 or abs(skew) > 7:
        return None
    if abs(mat[0, 2]) > 0.25*w or abs(mat[1, 2]) > 0.25*h:
        return None
    full = np.vstack([mat, [0, 0, 1]]) @ normalize @ rotate
    aligned = cv2.warpAffine(scan, full[:2], (w, h), borderValue=255)
    scores = []
    for x0, y0, x1, y1 in anchors:
        a, b = ref[y0:y1, x0:x1], aligned[y0:y1, x0:x1]
        scores.append(float(cv2.matchTemplate(b, a, cv2.TM_CCOEFF_NORMED)[0, 0]))
    if not np.isfinite(scores).all() or min(scores) < 0.60:
        return None
    # Independent anchor must be well aligned, not just present nearby.
    rect = anchors[-1]
    x0, y0, x1, y1 = rect
    check = _match(aligned, ref[y0:y1, x0:x1], rect, max(5, round(tolerance*3)), refine=True)
    if check is None:
        return None
    residual = float(np.linalg.norm(np.asarray(check[1]) - _center(rect)))
    if residual > tolerance:
        return None
    full = np.vstack([mat, [0, 0, 1]]) @ normalize @ rotate
    return float(np.mean(scores)), residual, full[:2]


def register(reference, scan, anchors: tuple[Rect, ...]) -> Registration:
    """Return a proposal or abstain. Four distinct non-overlapping fixed ROIs.

    Last ROI is held out of the fit. All coordinates refer to the reference.
    Thresholds are experimental, not calibrated probabilities or mm guarantees.
    """
    ref, scan = _gray(reference), _gray(scan)
    h, w = ref.shape
    if not 4 <= len(anchors) <= 12:
        raise ValueError("provide 4–12 fixed printed anchors")
    seen = []
    for rect in anchors:
        x0, y0, x1, y1 = rect
        if not (0 <= x0 < x1 <= w and 0 <= y0 < y1 <= h
                and x1-x0 >= 16 and y1-y0 >= 16
                and (x1-x0)*(y1-y0) <= 0.12*w*h):
            raise ValueError("invalid anchor bounds")
        if any(max(x0,a) < min(x1,c) and max(y0,b) < min(y1,d)
               for a,b,c,d in seen):
            raise ValueError("anchors must not overlap")
        if float(ref[y0:y1,x0:x1].std()) < 12:
            raise ValueError("anchor has insufficient printed detail")
        seen.append(rect)
    candidates = []
    for angle in (0, 90, 180, 270):
        result = _candidate(ref, scan, anchors, angle)
        if result is not None:
            score, residual, matrix = result
            candidates.append((score, angle, residual, matrix))
    if not candidates:
        return Registration(None, None, 0., 0., None, "no_reliable_match")
    candidates.sort(key=lambda c: c[0], reverse=True)
    score, angle, residual, matrix = candidates[0]
    margin = score - (candidates[1][0] if len(candidates) > 1 else 0.)
    if score < 0.75 or margin < 0.08:
        return Registration(None, None, score, margin, residual, "ambiguous")
    return Registration(angle, tuple(tuple(map(float, row)) for row in matrix),
                        score, margin, residual, "proposal")


def aligned_preview(scan, reference_shape, proposal: Registration):
    """Analysis raster only; not the final PDF output."""
    scan = _gray(scan)
    if proposal.matrix is None or proposal.reason != "proposal":
        raise ValueError("registration has no usable proposal")
    h, w = reference_shape
    if min(h,w) < 64 or max(h,w) > 3500 or h*w > 8_000_000:
        raise ValueError("invalid preview dimensions")
    return cv2.warpAffine(scan, np.asarray(proposal.matrix), (w,h), borderValue=255)
