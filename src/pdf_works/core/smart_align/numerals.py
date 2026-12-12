"""Experimental local numeral proposals; no auto approval, downloads or UI.

PP-OCRv5 model is external and hash-pinned for evaluation only.
Default existing MNIST path is unchanged. Every proposal requires review.
"""
from dataclasses import dataclass
from hashlib import sha256
import math
from pathlib import Path

import cv2
import numpy as np

from .digits import DigitSuggestion, propose_with_reference, normalize_digit
from .number_text import parse_answer_number

MODEL_SHA256 = "5825fc7ebf84ae7a412be049820b4d86d77620f204a041697b0494669b1742c5"
MODEL_SIZE = 16631306
KANJI = frozenset("〇零一二三四五六七八九十百千")
ARABIC = frozenset("0123456789０１２３４５６７８９")


@dataclass(frozen=True)
class LineReading:
    text: str
    score: float


class NumeralOnnx:
    def __init__(self, path):
        import onnxruntime as ort
        path = Path(path)
        if path.stat().st_size != MODEL_SIZE:
            raise ValueError("unexpected numeral model size")
        data = path.read_bytes()
        if sha256(data).hexdigest() != MODEL_SHA256:
            raise ValueError("numeral model digest mismatch")
        options = ort.SessionOptions()
        options.intra_op_num_threads = 2
        options.inter_op_num_threads = 1
        self.session = ort.InferenceSession(data, sess_options=options,
                                            providers=["CPUExecutionProvider"])
        inputs, outputs = self.session.get_inputs(), self.session.get_outputs()
        if len(inputs) != 1 or len(outputs) != 1 or inputs[0].shape[1:3] != [3,48]:
            raise ValueError("unexpected numeral model signature")
        self.name = inputs[0].name
        self.alphabet = [""] + self.session.get_modelmeta().custom_metadata_map["character"].splitlines() + [" "]
        if len(self.alphabet) != 18385 or not set("0123456789一二三四五六七八九十").issubset(self.alphabet):
            raise ValueError("unexpected numeral alphabet")

    def __call__(self, image):
        _validate(image)
        h,w = image.shape
        width = max(320, math.ceil(48*w/h))
        if width > 2048:
            return LineReading("",0.0)
        resized = cv2.resize(image,(max(1,math.ceil(48*w/h)),48))
        data = np.zeros((1,3,48,width),np.float32)
        data[0,:,:,:resized.shape[1]] = resized.astype(np.float32)[None,:,:]/127.5-1
        p = np.asarray(self.session.run(None,{self.name:data})[0])
        if (p.ndim != 3 or p.shape[0] != 1 or p.shape[2] != len(self.alphabet)
                or not np.isfinite(p).all() or p.min() < -1e-5 or p.max() > 1.00001
                or not np.allclose(p.sum(axis=2),1,atol=.005)):
            raise ValueError("invalid numeral model output")
        previous=-1
        tokens,scores=[],[]
        for row in p[0]:
            i=int(np.argmax(row))
            if i and i != previous:
                tokens.append(self.alphabet[i])
                scores.append(float(row[i]))
            previous=i
        return LineReading("".join(tokens),min(scores,default=0.0))


def _validate(image):
    if (not isinstance(image,np.ndarray) or image.ndim!=2
            or image.dtype!=np.uint8 or not 1<=image.size<=500_000):
        raise ValueError("invalid numeral ROI")


def _tight_crop(image, margin=.20):
    if image.std()<3:
        return None
    _, ink=cv2.threshold(image,0,255,cv2.THRESH_BINARY_INV+cv2.THRESH_OTSU)
    points=cv2.findNonZero(ink)
    if points is None or len(points)<10 or ink.mean()/255>.55:
        return None
    x,y,w,h=cv2.boundingRect(points)
    if max(w,h)<5:
        return None
    # Normalize margin relative to glyph height; no symbol masking.
    pad=max(4,round(h*margin))
    crop=image[y:y+h,x:x+w]
    return np.pad(crop,((pad,pad),(pad,pad)),constant_values=int(np.percentile(image,90)))


def _value(reading, threshold, maximum):
    text=reading.text.strip()
    if not text or not math.isfinite(reading.score) or not threshold<=reading.score<=1:
        return None
    try:
        n=parse_answer_number(text,maximum=maximum)
    except ValueError:
        return None
    script="arabic" if all(c in ARABIC for c in text) else "kanji" if all(c in KANJI for c in text) else "within_id_mixed"
    return n,script


# The weaker line score is evidence only, never a standalone proposal.
ARABIC_SUPPORT_FLOOR = .50
FULLWIDTH_TO_ASCII = str.maketrans("０１２３４５６７８９", "0123456789")


def _segmented_arabic(image, recognizer, expected, threshold):
    """Corroborate an existing MNIST string using unrestricted OCR per ink span.

    Do not split touching characters, mask the alphabet or reinterpret symbols.
    """
    _, ink = cv2.threshold(image, 0, 255, cv2.THRESH_BINARY_INV+cv2.THRESH_OTSU)
    edges = np.diff(np.pad(np.any(ink>0, axis=0).astype(np.int8), (1,1)))
    spans = list(zip(np.flatnonzero(edges==1), np.flatnonzero(edges==-1)))
    if not 1<=len(spans)<=4 or len(spans)!=len(expected):
        return False
    for (a,b), digit in zip(spans, expected):
        crop = _tight_crop(image[:,a:b])
        if crop is None:
            return False
        reading = recognizer(crop)
        text = reading.text.strip()
        if (len(text)!=1 or text not in ARABIC or text.translate(FULLWIDTH_TO_ASCII)!=digit
                or not math.isfinite(reading.score) or not threshold<=reading.score<=1):
            return False
    return True


def _propose_once(roi, reference, recognizer, digit_predictor=None, *,
                  mode="mixed_pages", threshold=.85, maximum=9999,
                  margin=.20, radius=1, permit_line_only=False, retry_weak_symbol=False):
    """Explicit kanji or mixed-page experiment. Never change '+' into '十'.

    In mixed-page mode, conflicting valid numeric proposals are held.
    Kanji-only mode does not ask a digit classifier to interpret kanji.
    A valid OCR proposal is still only a suggestion for mandatory review.
    """
    _validate(roi)
    _validate(reference)
    if roi.shape!=reference.shape or mode not in ("kanji","mixed_pages"):
        raise ValueError("invalid numeral mode or reference")
    if not 0<=threshold<=1 or type(maximum) is not int or not 1<=maximum<=9999:
        raise ValueError("invalid numeral limits")
    held=lambda reason: DigitSuggestion(None,(),reason)
    paper=float(np.percentile(reference,90))
    mask=cv2.dilate((reference.astype(np.float32)<paper-35).astype(np.uint8),
                   np.ones((2*radius+1,2*radius+1),np.uint8)).astype(bool)
    if mask.mean()>.4:
        return held("printed_region_too_dense")
    cleaned=roi.copy()
    cleaned[mask]=np.uint8(np.percentile(roi,90))
    crop=_tight_crop(cleaned,margin)
    if crop is None:
        return held("blank_or_low_contrast")
    reading=recognizer(crop)
    value=_value(reading,threshold,maximum)
    raw_reading = None
    if mask.any():
        raw_crop=_tight_crop(roi,margin)
        raw_reading=recognizer(raw_crop) if raw_crop is not None else None
        raw=_value(raw_reading,threshold,maximum) if raw_reading is not None else None
        if raw is not None and value is not None and raw[0]!=value[0]:
            return held("reference_disagreement")
    if mode=="kanji":
        if value is None or value[1]!="kanji":
            return held("kanji_uncertain")
        return DigitSuggestion(reading.text.strip(),(reading.score,),"kanji_manual_review_required")
    if value is not None and value[1]=="within_id_mixed":
        return held("mixed_within_identifier_review")
    mn=None
    if digit_predictor is not None:
        if radius==1:
            mn=propose_with_reference(roi,reference,digit_predictor,max_digits=4)
        else:
            # Alternate mask is permitted only as a second, independently checked view.
            from .digits import propose_number
            mn=propose_number(cleaned,digit_predictor,max_digits=4)
            raw_mn=propose_number(roi,digit_predictor,max_digits=4)
            if raw_mn.text is not None and mn.text is not None and raw_mn.text!=mn.text:
                return held("reference_disagreement")
    mnvalue=None
    if mn is not None and mn.text is not None:
        try:
            mnvalue=parse_answer_number(mn.text,maximum=maximum)
        except ValueError:
            pass
    if value is None:
        # A closed-set MNIST classifier alone cannot distinguish kanji or junk.
        # Permit rescue only with numeric evidence from unrestricted OCR.
        if (mnvalue is None or mn is None or not mn.text or
                not all(c in "0123456789" for c in mn.text) or
                len(mn.scores)!=len(mn.text) or
                not all(math.isfinite(x) and .85<=x<=1 for x in mn.scores)):
            return held("mixed_page_uncertain")
        weak_text=reading.text.strip()
        if not math.isfinite(reading.score) or not 0<=reading.score<=1:
            return held("mixed_page_uncertain")
        if weak_text:
            # A non-Arabic output, even a weak one, may signal kanji or an
            # invalid expression. Never erase it to force a digit result.
            if not all(c in ARABIC for c in weak_text):
                # Do not convert symbols or discard characters. A weak non-kanji
                # reading may request two independent views with MNIST support.
                if (retry_weak_symbol and reading.score<ARABIC_SUPPORT_FLOOR
                        and not any(c in KANJI for c in weak_text)):
                    return held("mixed_weak_symbol_retry")
                return held("mixed_script_or_symbol_uncertain")
            try:
                weak_number=parse_answer_number(weak_text,maximum=maximum)
            except ValueError:
                return held("mixed_page_uncertain")
            if weak_number!=mnvalue:
                return held("numeral_model_disagreement")
        if raw_reading is not None:
            raw_support=_value(raw_reading,ARABIC_SUPPORT_FLOOR,maximum)
            if raw_support is not None and (raw_support[0]!=mnvalue or raw_support[1]!="arabic"):
                return held("reference_disagreement")
        if weak_text and reading.score>=ARABIC_SUPPORT_FLOOR:
            return DigitSuggestion(mn.text,mn.scores,"mixed_mnist_line_supported_review_required")
        if _segmented_arabic(cleaned,recognizer,mn.text,threshold):
            return DigitSuggestion(mn.text,mn.scores,"mixed_mnist_glyph_supported_review_required")
        return held("mixed_page_uncertain")
    if mnvalue is not None and mnvalue!=value[0]:
        return held("numeral_model_disagreement")
    if value[1]=="arabic" and mnvalue!=value[0]:
        if mn is not None and mn.reason=="reference_disagreement":
            return held("reference_disagreement")
        if permit_line_only and mn is not None and mn.text is None:
            # This provisional reading may only escape through the two-view wrapper.
            return DigitSuggestion(reading.text.strip(),(reading.score,),"mixed_line_provisional")
        return held("arabic_unconfirmed_by_digit_model")
    return DigitSuggestion(reading.text.strip(),(reading.score,),"mixed_page_manual_review_required")


def _unaccounted_trailing_ink(roi,reference,recognizer,expected):
    """Guard against omitted final glyphs, e.g. 二十4 -> 二十.

    A separated extra span is not by itself proof: 八 may have two spans.
    Independently inspect the rightmost substantial span and the preceding
    ink. Veto, never invent the missing glyph or alter the recognized value.
    """
    paper=float(np.percentile(reference,90))
    printed=(reference.astype(np.float32)<paper-35).astype(np.uint8)
    mask=cv2.dilate(printed,np.ones((3,3),np.uint8)).astype(bool)
    if mask.mean()>.4:
        return False
    clean=roi.copy()
    clean[mask]=np.uint8(np.percentile(roi,90))
    _,ink=cv2.threshold(clean,0,255,cv2.THRESH_BINARY_INV+cv2.THRESH_OTSU)
    edges=np.diff(np.pad(np.any(ink>0,axis=0).astype(np.int8),(1,1)))
    spans=list(zip(np.flatnonzero(edges==1),np.flatnonzero(edges==-1)))
    if len(spans)<=len(expected) or len(spans)>8:
        return False
    left,right=spans[-1]
    pts=cv2.findNonZero(ink[:,left:right])
    all_pts=cv2.findNonZero(ink)
    if pts is None or all_pts is None or len(pts)<10:
        return False
    _,_,width,height=cv2.boundingRect(pts)
    _,_,_,line_height=cv2.boundingRect(all_pts)
    if width<2 or height<max(5,.40*line_height):
        return False
    tail=np.pad(clean[:,left:right],((0,0),(8,8)),constant_values=int(np.percentile(clean,90)))
    tail_reading=recognizer(tail)
    tail_text=tail_reading.text.strip()
    if (len(tail_text)==1 and tail_text in ARABIC and
            math.isfinite(tail_reading.score) and .30<=tail_reading.score<=1):
        return True
    prefix=_tight_crop(clean[:,:left])
    if prefix is not None:
        prefix_reading=recognizer(prefix)
        if (prefix_reading.text.strip()==expected and math.isfinite(prefix_reading.score)
                and ARABIC_SUPPORT_FLOOR<=prefix_reading.score<=1):
            return True
    return False


def _propose_multiview(roi, reference, recognizer, digit_predictor=None, *,
                    mode="mixed_pages", threshold=.85, maximum=9999):
    """Stage 6 experiment: bounded image views; never auto-confirm.

    The old routing remains the first view. A kanji suggestion requires a
    second matching view; a rescued Arabic suggestion also needs two views.
    Alternate views cannot override explicit model/reference disagreement.
    No changes to the standard Arabic or kanji-only mode.
    """
    kwargs=dict(mode=mode,threshold=threshold,maximum=maximum)
    first=_propose_once(roi,reference,recognizer,digit_predictor,
                        retry_weak_symbol=(mode=="mixed_pages"),**kwargs)
    if mode!="mixed_pages" or digit_predictor is None:
        return first
    conflict={"reference_disagreement","numeral_model_disagreement",
              "mixed_within_identifier_review","mixed_script_or_symbol_uncertain",
              "printed_region_too_dense","blank_or_low_contrast"}
    if first.reason in conflict:
        return first
    if first.text and all(c in ARABIC for c in first.text):
        return first
    # Wider mask removes residual fixed-print edges after registration. Both
    # rescue views are bounded and every raw numeric disagreement still holds.
    views=[first]
    weak_retry=first.reason=="mixed_weak_symbol_retry"
    for margin,radius in ((.08,1),(.35,2),(.20,3)):
        view=_propose_once(roi,reference,recognizer,digit_predictor,
                           margin=margin,radius=radius,permit_line_only=not weak_retry,
                           retry_weak_symbol=True,**kwargs)
        if view.reason in conflict:
            return DigitSuggestion(None,(),"mixed_view_disagreement")
        views.append(view)
    accepted=[v for v in views if v.text is not None]
    if len(accepted)<2:
        return DigitSuggestion(None,(),"mixed_view_unconfirmed")
    def key(v):
        text=v.text.strip()
        script="arabic" if all(c in ARABIC for c in text) else "kanji" if all(c in KANJI for c in text) else "mixed"
        # Exact normalized spelling, not merely the numerical value: avoid
        # silently equating a truncated or mixed-script line.
        return script,text.translate(FULLWIDTH_TO_ASCII)
    if len({key(v) for v in accepted})!=1 or key(accepted[0])[0]=="mixed":
        return DigitSuggestion(None,(),"mixed_view_disagreement")
    strongest=max(accepted,key=lambda v:min(v.scores,default=0.0))
    if key(strongest)[0]=="kanji" and _unaccounted_trailing_ink(roi,reference,recognizer,strongest.text):
        return DigitSuggestion(None,(),"mixed_unaccounted_trailing_ink")
    if weak_retry and key(strongest)[0]!="arabic":
        return DigitSuggestion(None,(),"mixed_view_disagreement")
    return DigitSuggestion(strongest.text,strongest.scores,"mixed_multi_view_review_required")


def _glyph_evidence(image, recognizer, expected):
    """Unrestricted OCR on two bounded representations of one ink span.

    MNIST supplies the target for comparison only. OCR's alphabet is never
    restricted and non-numeric outputs are not translated into digits.
    """
    crop=_tight_crop(image,.08)
    if crop is None:
        return False
    paper=float(np.percentile(image,90))
    ink=np.clip(paper-image.astype(np.float32),0,255).astype(np.uint8)
    tensor=normalize_digit(ink)
    if tensor is None:
        return False
    centered=np.rint((1-tensor[0,0])*255).astype(np.uint8)
    centered=cv2.resize(centered,(56,56),interpolation=cv2.INTER_LINEAR)
    readings=[recognizer(crop),recognizer(centered)]
    support=[]
    for reading in readings:
        text=reading.text.strip()
        if not math.isfinite(reading.score) or not 0<=reading.score<=1:
            return False
        if text in ARABIC and text.translate(FULLWIDTH_TO_ASCII)==expected:
            support.append(reading.score)
        elif text and (reading.score>=.50 or any(c in KANJI for c in text)):
            return False
    return bool(support) and (max(support)>=.85 or
                             (len(support)==2 and min(support)>=.50))


def _normalized_digit_rescue(roi,reference,recognizer,predictor,maximum):
    """Additional evidence for a held Arabic proposal; never MNIST alone."""
    held=lambda reason:DigitSuggestion(None,(),reason)
    mn=propose_with_reference(roi,reference,predictor,max_digits=4)
    if (mn.text is None or not all(c in "0123456789" for c in mn.text) or
            len(mn.scores)!=len(mn.text) or not all(math.isfinite(x) and .85<=x<=1 for x in mn.scores)):
        return held("normalized_digit_unconfirmed")
    try:
        value=parse_answer_number(mn.text,maximum=maximum)
    except ValueError:
        return held("normalized_digit_unconfirmed")
    paper=float(np.percentile(reference,90))
    mask=cv2.dilate((reference.astype(np.float32)<paper-35).astype(np.uint8),
                   np.ones((3,3),np.uint8)).astype(bool)
    if mask.mean()>.4:
        return held("normalized_digit_unconfirmed")
    clean=roi.copy()
    clean[mask]=np.uint8(np.percentile(roi,90))
    crop=_tight_crop(clean)
    if crop is None:
        return held("normalized_digit_unconfirmed")
    # A confident conflicting whole-line reading, or even a weak explicit
    # kanji reading, is not overridden by digit-shaped fragments.
    raw=_tight_crop(roi) if mask.any() else None
    for view in (crop,raw):
        if view is None:
            continue
        reading=recognizer(view)
        text=reading.text.strip()
        if not math.isfinite(reading.score) or not 0<=reading.score<=1:
            return held("normalized_digit_conflict")
        if any(c in KANJI for c in text):
            return held("normalized_digit_conflict")
        if text and all(c in ARABIC for c in text):
            try:
                number=parse_answer_number(text,maximum=maximum)
            except ValueError:
                return held("normalized_digit_conflict")
            if number!=value or text.translate(FULLWIDTH_TO_ASCII)!=mn.text:
                return held("normalized_digit_conflict")
        elif text and reading.score>=.85:
            return held("normalized_digit_conflict")
    _,ink=cv2.threshold(clean,0,255,cv2.THRESH_BINARY_INV+cv2.THRESH_OTSU)
    edges=np.diff(np.pad(np.any(ink>0,axis=0).astype(np.int8),(1,1)))
    spans=list(zip(np.flatnonzero(edges==1),np.flatnonzero(edges==-1)))
    if len(spans)!=len(mn.text):
        return held("normalized_digit_unconfirmed")
    for (a,b),digit in zip(spans,mn.text):
        if not _glyph_evidence(clean[:,a:b],recognizer,digit):
            return held("normalized_digit_unconfirmed")
    return DigitSuggestion(mn.text,mn.scores,"mixed_normalized_glyph_review_required")


def _propose_stage8(roi, reference, recognizer, digit_predictor=None, *,
                    mode="mixed_pages", threshold=.85, maximum=9999):
    """Stage 8: retain Stage 7 and add bounded digit-normalized evidence.

    Every nonempty result requires human review. No external service calls.
    """
    original=_propose_multiview(roi,reference,recognizer,digit_predictor,
                                mode=mode,threshold=threshold,maximum=maximum)
    if (mode!="mixed_pages" or digit_predictor is None or threshold!=.85 or
            original.text is not None or original.reason not in
            ("mixed_script_or_symbol_uncertain","mixed_view_unconfirmed")):
        return original
    extra=_normalized_digit_rescue(roi,reference,recognizer,digit_predictor,maximum)
    return extra if extra.text is not None else original


def _normalized_line_rescue(roi,reference,recognizer,predictor,maximum):
    """Stage 9 experiment: assemble every independently segmented glyph.

    Keep the unrestricted alphabet. A high-confidence MNIST result is necessary
    but insufficient; two reconstructed whole-line OCR views must agree, and
    each glyph needs its own positive evidence. Never remove ink spans or infer
    missing numbers from other pages.
    """
    held=lambda reason:DigitSuggestion(None,(),reason)
    mn=propose_with_reference(roi,reference,predictor,max_digits=4)
    if (not mn.text or not all(c in "0123456789" for c in mn.text)
            or len(mn.scores)!=len(mn.text)
            or not all(math.isfinite(x) and .85<=x<=1 for x in mn.scores)):
        return held("reconstructed_line_unconfirmed")
    try:
        parse_answer_number(mn.text,maximum=maximum)
    except ValueError:
        return held("reconstructed_line_unconfirmed")
    paper=float(np.percentile(reference,90))
    mask=cv2.dilate((reference.astype(np.float32)<paper-35).astype(np.uint8),
                    np.ones((3,3),np.uint8)).astype(bool)
    if mask.mean()>.4:
        return held("reconstructed_line_unconfirmed")
    clean=roi.copy()
    clean[mask]=np.uint8(np.percentile(roi,90))
    crop=_tight_crop(clean)
    if crop is None:
        return held("reconstructed_line_unconfirmed")
    def compatible(reading):
        text=reading.text.strip()
        if not math.isfinite(reading.score) or not 0<=reading.score<=1:
            return False
        if any(c in KANJI for c in text):
            return False
        if text and all(c in ARABIC for c in text):
            return text.translate(FULLWIDTH_TO_ASCII)==mn.text
        return not text or reading.score<.85
    raw=_tight_crop(roi) if mask.any() else None
    for image in (crop,raw):
        if image is not None and not compatible(recognizer(image)):
            return held("reconstructed_line_conflict")
    _,ink=cv2.threshold(clean,0,255,cv2.THRESH_BINARY_INV+cv2.THRESH_OTSU)
    edges=np.diff(np.pad(np.any(ink>0,axis=0).astype(np.int8),(1,1)))
    spans=list(zip(np.flatnonzero(edges==1),np.flatnonzero(edges==-1)))
    if len(spans)!=len(mn.text):
        return held("reconstructed_line_unconfirmed")
    tiles=[]
    for (a,b),digit in zip(spans,mn.text):
        glyph=clean[:,a:b]
        background=float(np.percentile(glyph,90))
        points=cv2.findNonZero(ink[:,a:b])
        if points is None or len(points)<10:
            return held("reconstructed_line_unconfirmed")
        _,_,width,height=cv2.boundingRect(points)
        if width>1.1*height or height<5:
            return held("reconstructed_line_unconfirmed")
        tensor=normalize_digit(np.clip(background-glyph.astype(np.float32),0,255).astype(np.uint8))
        if tensor is None:
            return held("reconstructed_line_unconfirmed")
        tile=np.rint((1-tensor[0,0])*255).astype(np.uint8)
        tiles.append(tile)
        # Two aspect-preserving/normalized views; no class restriction.
        views=(_tight_crop(glyph,.08),cv2.resize(tile,(56,56),interpolation=cv2.INTER_LINEAR))
        evidence=False
        for image in views:
            if image is None:
                return held("reconstructed_line_unconfirmed")
            reading=recognizer(image)
            text=reading.text.strip()
            if not math.isfinite(reading.score) or not 0<=reading.score<=1:
                return held("reconstructed_line_conflict")
            if text and text.translate(FULLWIDTH_TO_ASCII)==digit:
                evidence |= reading.score>=.30
            elif text and (reading.score>=.50 or any(c in KANJI for c in text)):
                return held("reconstructed_line_conflict")
        if not evidence:
            return held("reconstructed_line_unconfirmed")
    # Do not stretch the glyph geometry. Only spacing and scale vary.
    for gap in (1,5):
        parts=[]
        for tile in tiles:
            if parts:
                parts.append(np.full((28,gap),255,np.uint8))
            parts.append(tile)
        line=np.pad(np.concatenate(parts,axis=1),((3,3),(3,3)),constant_values=255)
        line=cv2.resize(line,None,fx=2,fy=2,interpolation=cv2.INTER_LINEAR)
        reading=recognizer(line)
        if (reading.text.strip().translate(FULLWIDTH_TO_ASCII)!=mn.text
                or not math.isfinite(reading.score) or not .85<=reading.score<=1):
            return held("reconstructed_line_unconfirmed")
    return DigitSuggestion(mn.text,mn.scores,"mixed_reconstructed_line_review_required")


def propose_numeral(roi,reference,recognizer,digit_predictor=None, *,
                    mode="mixed_pages",threshold=.85,maximum=9999):
    """Experimental Stage 9, preserving all Stage 8 proposals and explicit vetoes."""
    result=_propose_stage8(roi,reference,recognizer,digit_predictor,
                          mode=mode,threshold=threshold,maximum=maximum)
    if (mode!="mixed_pages" or digit_predictor is None or threshold!=.85
            or result.text is not None or result.reason not in
            ("mixed_script_or_symbol_uncertain","mixed_view_unconfirmed")):
        return result
    extra=_normalized_line_rescue(roi,reference,recognizer,digit_predictor,maximum)
    return extra if extra.text is not None else result
