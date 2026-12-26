"""The font installer is verifiable without downloading a font in CI."""
from __future__ import annotations
import io
from pathlib import Path
import sys
import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))
from install_fonts import FONT_SHA, LICENSE_SHA, git_blob_sha, install_one, validate_content


class FakeResponse:
    def __init__(self, content):
        self._stream = io.BytesIO(content)

    def __enter__(self): return self
    def __exit__(self, *_): self._stream.close()
    def read(self, n): return self._stream.read(n)


def test_git_blob_verification():
    data = b"hello font"
    sha = git_blob_sha(data)
    assert len(sha) == 40
    assert validate_content(data, sha)
    assert not validate_content(data + b"x", sha)


def test_installer_valid_data(tmp_path):
    text = b"license placeholder for unit test"
    result = install_one("OFL.txt", git_blob_sha(text), tmp_path,
                         opener=lambda request, timeout: FakeResponse(text))
    assert result == "installed"
    assert (tmp_path / "OFL.txt").read_bytes() == text
    assert install_one("OFL.txt", git_blob_sha(text), tmp_path,
                       opener=lambda request, timeout: pytest.fail("Downloaded twice")) == "verified existing"


def test_installer_rejects_invalid_data(tmp_path):
    with pytest.raises(ValueError, match="checksum"):
        install_one("OFL.txt", LICENSE_SHA, tmp_path,
                    opener=lambda request, timeout: FakeResponse(b"bad bytes"))
    assert not (tmp_path / "OFL.txt").exists()


def test_manifest_contains_all_pinned_weights():
    assert set(FONT_SHA) == {
        "ZenMaruGothic-Regular.ttf",
        "ZenMaruGothic-Medium.ttf",
        "ZenMaruGothic-Bold.ttf",
    }
    assert all(len(v) == 40 for v in FONT_SHA.values())


def test_network_errors_are_retried_but_wrong_content_is_not():
    from install_fonts import RETRY_DELAYS, install_patiently
    waits, calls = [], []
    def busy_once(name, sha):
        calls.append(name)
        if len(calls) == 1:
            raise OSError("HTTP Error 503")
        return "installed"
    assert install_patiently("OFL.txt", "x", busy_once, waits.append) == "installed"
    assert len(calls) == 2 and waits == [RETRY_DELAYS[0]]
    def always(error):
        def install(name, sha):
            calls.append(name)
            raise error
        return install
    calls.clear()
    with pytest.raises(OSError):
        install_patiently("OFL.txt", "x", always(OSError("503")), waits.append)
    assert len(calls) == len(RETRY_DELAYS) + 1
    calls.clear()
    with pytest.raises(ValueError):
        install_patiently("OFL.txt", "x", always(ValueError("checksum")), waits.append)
    assert len(calls) == 1
