import pytest
from pdf_works.core.smart_align import model_assets


def test_model_missing_or_corrupt_is_not_accepted(tmp_path, monkeypatch):
    fake_file = tmp_path / "pdf_works/core/smart_align/model_assets.py"
    monkeypatch.setattr(model_assets, "__file__", str(fake_file))
    monkeypatch.setattr(model_assets.sys, "frozen", True, raising=False)
    with pytest.raises(ValueError, match="ありません"):
        model_assets.bundled_model()
    model = tmp_path / "pdf_works/resources/models/mnist-12.onnx"
    model.parent.mkdir(parents=True)
    model.write_bytes(b"untrusted")
    with pytest.raises(ValueError, match="検証"):
        model_assets.bundled_model()
