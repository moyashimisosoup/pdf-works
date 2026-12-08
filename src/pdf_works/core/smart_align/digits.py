"""Experimental digit proposals; no model download, training or auto approval."""
from dataclasses import dataclass
from hashlib import sha256
from pathlib import Path

import cv2
import numpy as np


@dataclass(frozen=True)
class DigitSuggestion:
    text: str | None
    scores: tuple[float, ...]
    reason: str


def normalize_digit(ink):
    """Input is white ink on black; return MNIST float32 NCHW or None."""
    if (not isinstance(ink, np.ndarray) or ink.ndim != 2
            or ink.dtype != np.uint8 or not 1 <= ink.size <= 500_000):
        raise ValueError("invalid digit image")
    _, binary = cv2.threshold(ink, 0, 255, cv2.THRESH_BINARY + cv2.THRESH_OTSU)
    points = cv2.findNonZero(binary)
    if points is None or len(points) < 10:
        return None
    x,y,w,h = cv2.boundingRect(points)
    if max(w,h) < 5:
        return None
    scale = 20/max(w,h)
    shape = (max(1,round(w*scale)), max(1,round(h*scale)))
    # Preserve grayscale stroke intensity instead of hard thresholding the model input.
    crop = cv2.resize(ink[y:y+h,x:x+w], shape,
                      interpolation=cv2.INTER_AREA if scale<1 else cv2.INTER_LINEAR)
    canvas = np.zeros((28,28), np.uint8)
    dx,dy = (28-shape[0])//2, (28-shape[1])//2
    canvas[dy:dy+shape[1],dx:dx+shape[0]] = crop
    moments=cv2.moments(canvas)
    if moments["m00"]>0:
        tx=13.5-moments["m10"]/moments["m00"]
        ty=13.5-moments["m01"]/moments["m00"]
        canvas=cv2.warpAffine(canvas,np.float32([[1,0,tx],[0,1,ty]]),(28,28),
                              borderValue=0)
    return canvas.astype(np.float32)[None,None]/255.


class MnistOnnx:
    """Use a locally supplied, SHA-256-pinned, single-file MNIST-12 model."""
    def __init__(self, model_path, expected_sha256):
        import onnxruntime as ort
        path = Path(model_path)
        if path.stat().st_size > 10_000_000:
            raise ValueError("model exceeds size limit")
        data = path.read_bytes()
        if len(expected_sha256) != 64 or sha256(data).hexdigest() != expected_sha256.lower():
            raise ValueError("model digest mismatch")
        options = ort.SessionOptions()
        options.intra_op_num_threads = 1
        options.inter_op_num_threads = 1
        self.session = ort.InferenceSession(data, sess_options=options,
                                            providers=["CPUExecutionProvider"])
        inputs, outputs = self.session.get_inputs(), self.session.get_outputs()
        if len(inputs) != 1 or len(outputs) != 1 or inputs[0].shape != [1,1,28,28]:
            raise ValueError("unsupported model input/output")
        self.input_name = inputs[0].name

    def __call__(self, tensor):
        raw = np.asarray(self.session.run(None, {self.input_name:tensor})[0])
        if raw.shape != (1,10) or not np.isfinite(raw).all():
            raise ValueError("invalid model output")
        logits = raw[0].astype(np.float64)
        p = np.exp(logits-logits.max())
        return p/p.sum()


def propose_number(roi, predictor, *, max_digits=4):
    """Unboxed dark-on-white ROI. Split by empty vertical gaps, never guess
    where touching digits separate. All nonempty results require review.
    """
    if (not isinstance(roi,np.ndarray) or roi.ndim != 2 or roi.dtype != np.uint8
            or not 1 <= roi.size <= 500_000 or not 1 <= max_digits <= 8):
        raise ValueError("invalid number ROI")
    if float(roi.std()) < 3:
        return DigitSuggestion(None, (), "blank_or_low_contrast")
    _, ink = cv2.threshold(roi,0,255,cv2.THRESH_BINARY_INV+cv2.THRESH_OTSU)
    if np.count_nonzero(ink) / ink.size > 0.55:
        return DigitSuggestion(None, (), "excess_ink")
    # Estimate paper brightness and retain antialiasing / pencil intensity.
    paper=float(np.percentile(roi,90))
    gray_ink=np.clip(paper-roi.astype(np.float32),0,255)
    peak=float(np.percentile(gray_ink[ink>0],95)) if np.any(ink) else 0.
    if peak<10:
        return DigitSuggestion(None, (), "blank_or_low_contrast")
    gray_ink=np.clip(gray_ink*(255/peak),0,255).astype(np.uint8)
    cols = np.any(ink > 0, axis=0)
    edges = np.diff(np.pad(cols.astype(np.int8),(1,1)))
    spans = list(zip(np.flatnonzero(edges==1),np.flatnonzero(edges==-1)))
    if max_digits==1 and spans:
        spans=[(spans[0][0],spans[-1][1])]
    if not spans or len(spans)>max_digits:
        return DigitSuggestion(None, (), "segmentation_uncertain")
    digits, scores = [], []
    for x0,x1 in spans:
        patch = ink[:,x0:x1]
        points = cv2.findNonZero(patch)
        if points is None:
            return DigitSuggestion(None, (), "segmentation_uncertain")
        _,_,w,h = cv2.boundingRect(points)
        if w > 1.1*h or np.count_nonzero(patch)<10:
            return DigitSuggestion(None, (), "segmentation_uncertain")
        tensor = normalize_digit(gray_ink[:,x0:x1])
        if tensor is None:
            return DigitSuggestion(None, (), "segmentation_uncertain")
        p = np.asarray(predictor(tensor),dtype=float)
        if p.shape != (10,) or not np.isfinite(p).all() or (p<0).any() or not np.isclose(p.sum(),1):
            raise ValueError("predictor must return ten probabilities")
        order = np.argsort(p)
        digits.append(str(order[-1]))
        scores.append(float(p[order[-1]]))
        if p[order[-1]]<0.85 or p[order[-1]]-p[order[-2]]<0.20:
            return DigitSuggestion(None,tuple(scores),"low_model_score")
    return DigitSuggestion("".join(digits),tuple(scores),"manual_review_required")


def propose_with_reference(roi, reference, predictor, *, max_digits=4):
    """Conservative fixed-print removal against an aligned blank-form ROI.

    Mask a small neighborhood around reference printing; preserve the raw
    source and never auto-confirm a suggestion. If a printed line overlaps
    handwriting, masking can remove strokes, so disagreement is held.
    """
    if (not isinstance(roi,np.ndarray) or not isinstance(reference,np.ndarray)
            or roi.shape!=reference.shape or roi.ndim!=2
            or roi.dtype!=np.uint8 or reference.dtype!=np.uint8
            or not 1<=roi.size<=500_000):
        raise ValueError("invalid matched ROI")
    paper=float(np.percentile(reference,90))
    printed=(reference.astype(np.float32)<paper-35).astype(np.uint8)
    count=int(printed.sum())
    if count<max(8,round(roi.size*.002)):
        return propose_number(roi,predictor,max_digits=max_digits)
    # Allow a residual one-pixel registration error. Do not invent hidden strokes.
    mask=cv2.dilate(printed,np.ones((3,3),np.uint8)).astype(bool)
    if mask.mean()>.40:
        return DigitSuggestion(None,(),"printed_region_too_dense")
    cleaned=roi.copy()
    cleaned[mask]=np.uint8(np.percentile(roi,90))
    filtered=propose_number(cleaned,predictor,max_digits=max_digits)
    if filtered.text is None:
        return filtered
    raw=propose_number(roi,predictor,max_digits=max_digits)
    if raw.text is not None and raw.text!=filtered.text:
        return DigitSuggestion(None,(),"reference_disagreement")
    return DigitSuggestion(filtered.text,filtered.scores,"reference_filtered_review_required")
