"""Pinned built-in number model; no network access at runtime."""
from hashlib import sha256
from pathlib import Path
import sys

MODEL_SHA256 = "5c688690f8bacf667d4c2074af5ad0646ca328d7ab03eccf944a65b320171bdd"
MODEL_NAME = "mnist-12.onnx"
MODEL_URL = "https://huggingface.co/onnxmodelzoo/mnist-12/resolve/1cd752f4a3d818fa215aa621c78b8a10a4a1a3a5/mnist-12.onnx"
MODEL_RELATIVE = "pdf_works/resources/models/" + MODEL_NAME


def bundled_model():
    path = Path(__file__).resolve().parents[2] / "resources" / "models" / MODEL_NAME
    if not path.is_file():
        if getattr(sys, "frozen", False):
            raise ValueError("内蔵番号認識モデルがありません。PDF Worksを修復してください。")
        return None
    if path.stat().st_size > 100_000 or sha256(path.read_bytes()).hexdigest() != MODEL_SHA256:
        raise ValueError("内蔵番号認識モデルの検証に失敗しました。PDF Worksを修復してください。")
    return str(path)
