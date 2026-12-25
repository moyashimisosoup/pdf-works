"""Offline evaluation only: unrestricted CTC first, strict numeral parser second.

No production UI changes, no network in inference, no model redistribution.
Uses the embedded alphabet of RapidOCR's exact pinned PP-OCRv5 mobile ONNX.
"""
from __future__ import annotations

import argparse
import hashlib
import json
import math
from pathlib import Path
import sys
import time
from collections import Counter

import cv2
import numpy as np
import onnxruntime as ort
from PIL import Image, ImageDraw, ImageFont

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))
from pdf_works.core.smart_align.number_text import parse_answer_number

MODEL_SHA256 = "5825fc7ebf84ae7a412be049820b4d86d77620f204a041697b0494669b1742c5"


def decode(probs, alphabet):
    p = np.asarray(probs)
    if p.ndim != 3 or p.shape[0] != 1 or p.shape[2] != len(alphabet):
        raise ValueError(f"Unexpected output shape: {p.shape}")
    if not np.isfinite(p).all() or p.min() < -1e-5 or p.max() > 1.00001:
        raise ValueError("Expected probability output")
    if not np.allclose(p.sum(axis=2), 1, atol=0.005):
        raise ValueError("Output is not normalized")
    previous = -1
    tokens, confidence = [], []
    for row in p[0]:
        i = int(np.argmax(row))
        if i and i != previous:
            tokens.append(alphabet[i])
            confidence.append(float(row[i]))
        previous = i
    return "".join(tokens), min(confidence, default=0.0)


def candidate(text, confidence, threshold):
    if not math.isfinite(confidence) or confidence < threshold:
        return None
    try:
        return parse_answer_number(text, maximum=40)
    except ValueError:
        return None


def tensor(image, shape):
    if image.ndim != 2 or image.size == 0:
        raise ValueError("Expected nonempty grayscale crop")
    _, channels, height, width = shape
    if channels != 3 or not isinstance(height, int) or height <= 0:
        raise ValueError(f"Unexpected input shape: {shape}")
    h, w = image.shape
    target = width if isinstance(width, int) else max(320, math.ceil(height * w / h))
    if target < 1 or target > 2048:
        raise ValueError("Unexpected recognition width")
    rw = min(target, max(1, math.ceil(height * w / h)))
    img = cv2.resize(image, (rw, height))
    norm = img.astype(np.float32) / 127.5 - 1
    data = np.zeros((1, 3, height, target), dtype=np.float32)
    data[0, :, :, :rw] = norm[None, :, :]
    return data


def kanji(n):
    d = "〇一二三四五六七八九"
    if n < 10:
        return d[n]
    q, r = divmod(n, 10)
    return (d[q] if q > 1 else "") + "十" + (d[r] if r else "")


def render(text, font, angle=0):
    if not text:
        return np.full((76, 76), 255, np.uint8)
    left, top, right, bottom = font.getbbox(text)
    im = Image.new("L", (max(1, right-left)+24, max(1, bottom-top)+24), 255)
    ImageDraw.Draw(im).text((12-left, 12-top), text, fill=0, font=font)
    if angle:
        im = im.rotate(angle, resample=Image.Resampling.BICUBIC, expand=True, fillcolor=255)
    return np.asarray(im)


def cases():
    for n in range(1, 41):
        yield "arabic", str(n), n, 0
        yield "fullwidth", str(n).translate(str.maketrans("0123456789", "０１２３４５６７８９")), n, 0
        yield "kanji_print", kanji(n), n, 0
        yield "kanji_tilted", kanji(n), n, (n % 7) - 3
        if n >= 10:
            q, r = divmod(n, 10)
            yield "mixed_print", str(q) + "十" + (str(r) if r else ""), n, 0
    for t in ("", "田", "A3", "第", "四一", "99", "1.2", "二十十", "0"):
        yield "negative", t, None, 0


def self_test():
    alphabet = ["", "一", "二", "A"]
    p = np.eye(4)[[1, 1, 0, 1, 2, 3]][None, :, :]
    assert decode(p, alphabet) == ("一一二A", 1.0)
    assert candidate("二十3", 0.99, 0.9) == 23
    assert candidate("A3", 0.99, 0.9) is None
    assert candidate("三", 0.1, 0.9) is None
    assert candidate("四一", 0.99, 0.9) is None
    assert candidate("", 0.99, 0.9) is None


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("model", type=Path)
    parser.add_argument("font", type=Path)
    parser.add_argument("report", type=Path)
    args = parser.parse_args()
    self_test()
    if hashlib.sha256(args.model.read_bytes()).hexdigest() != MODEL_SHA256:
        raise ValueError("Unexpected model hash")
    opts = ort.SessionOptions()
    opts.intra_op_num_threads = 2
    opts.inter_op_num_threads = 1
    sess = ort.InferenceSession(str(args.model), sess_options=opts, providers=["CPUExecutionProvider"])
    if len(sess.get_inputs()) != 1 or len(sess.get_outputs()) != 1:
        raise ValueError("Unexpected ONNX signature")
    inp = sess.get_inputs()[0]
    meta = sess.get_modelmeta().custom_metadata_map
    alphabet = [""] + meta["character"].splitlines() + [" "]
    if not set("0123456789一二三四五六七八九十").issubset(alphabet):
        raise ValueError("Required numeral alphabet missing")
    font = ImageFont.truetype(str(args.font), 52)
    rows = []
    elapsed = 0.0
    for group, text, expected, angle in cases():
        image = render(text, font, angle)
        start = time.perf_counter()
        raw, score = decode(sess.run(None, {inp.name: tensor(image, inp.shape)})[0], alphabet)
        ms = (time.perf_counter() - start) * 1000
        elapsed += ms
        rows.append(dict(group=group, text=text, expected=expected, raw=raw, min_confidence=score, ms=ms))
    stats = {}
    for threshold in (0.0, 0.7, 0.85, 0.95):
        by_group = {}
        for row in rows:
            value = candidate(row["raw"], row["min_confidence"], threshold)
            counts = by_group.setdefault(row["group"], Counter(total=0, correct=0, held=0, wrong=0))
            counts["total"] += 1
            counts["held" if value is None else "correct" if value == row["expected"] else "wrong"] += 1
        stats[str(threshold)] = by_group
    report = dict(model_sha256=MODEL_SHA256, model_bytes=args.model.stat().st_size,
                  input_shape=inp.shape, alphabet_size=len(alphabet), provider="CPUExecutionProvider",
                  limitations="Synthetic printed/tilted glyphs only, not handwriting; confidence not calibrated; no PDF integration or production acceptance.",
                  estimated_40_crop_ms=elapsed / len(rows) * 40, metrics=stats, rows=rows)
    args.report.write_text(json.dumps(report, ensure_ascii=False, indent=2), encoding="utf-8")
    print(json.dumps({k:v for k,v in report.items() if k != "rows"}, ensure_ascii=True, indent=2))


if __name__ == "__main__":
    main()
