"""Prepare exact reviewed candidate model and preserved notices at build time only."""
from hashlib import sha256
from pathlib import Path
import json
import shutil
import urllib.request

from pdf_works.core.smart_align.model_assets import MODEL_NAME, MODEL_SHA256, MODEL_URL

ROOT = Path(__file__).resolve().parents[1]
OUT = ROOT / "output" / "builtin-digit-model"
NOTICES = ROOT / "third_party" / "smart_align" / "mnist-12"


def main():
    OUT.mkdir(parents=True, exist_ok=True)
    target = OUT / MODEL_NAME
    if target.exists():
        data = target.read_bytes() if target.stat().st_size <= 100_000 else b""
    else:
        req = urllib.request.Request(MODEL_URL, headers={"User-Agent": "PDF-Works-build/1"})
        with urllib.request.urlopen(req, timeout=45) as response:
            data = response.read(100_001)
    if len(data) > 100_000 or sha256(data).hexdigest() != MODEL_SHA256:
        raise ValueError("MNIST-12 exact digest mismatch")
    if not target.exists():
        target.write_bytes(data)
    for name in ("LICENSE-Apache-2.0.txt", "MIT-terms.txt", "UPSTREAM-README.md", "PROVENANCE.md"):
        shutil.copyfile(NOTICES / name, OUT / name)
    (OUT / "model-receipt.json").write_text(json.dumps({
        "name": MODEL_NAME, "sha256": MODEL_SHA256, "source": MODEL_URL,
        "size": len(data), "upstream_license_metadata": "Apache-2.0",
        "upstream_readme_license": "MIT", "modified": False,
        "distribution_review": "pending"
    }, indent=2), encoding="utf-8")
    print(f"Verified built-in digit model: {len(data)} bytes; SHA256 {MODEL_SHA256}")


if __name__ == "__main__":
    main()
