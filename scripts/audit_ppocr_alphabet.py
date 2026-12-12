"""Build/evaluation-only check of pinned embedded PP-OCRv5 alphabet origin."""
import argparse
import hashlib
import json
from pathlib import Path

from pdf_works.core.smart_align.numerals import NumeralOnnx, MODEL_SHA256

DICT_BLOB = "567898b49de2707853454682f05e0c504c0085b9"


def main():
    p=argparse.ArgumentParser()
    p.add_argument("model",type=Path)
    p.add_argument("dictionary",type=Path)
    p.add_argument("report",type=Path)
    args=p.parse_args()
    data=args.dictionary.read_bytes()
    blob=hashlib.sha1(b"blob "+str(len(data)).encode()+b"\0"+data).hexdigest()
    if blob!=DICT_BLOB:
        raise ValueError("unexpected dictionary Git blob")
    model=NumeralOnnx(args.model)
    expected=[""]+data.decode("utf-8").splitlines()+[" "]
    report=dict(model_sha256=MODEL_SHA256,dictionary_blob=blob,
                embedded_count=len(model.alphabet),upstream_count=len(expected),
                exact_match=model.alphabet==expected)
    args.report.write_text(json.dumps(report,indent=2),encoding="utf-8")
    print(json.dumps(report))
    if not report["exact_match"]:
        raise ValueError("embedded alphabet differs from pinned upstream; no redistribution")


if __name__=="__main__":
    main()
