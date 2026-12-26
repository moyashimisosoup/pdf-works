"""Drives that offer only the basics: some USB sticks and virtual drives."""
import os
from pathlib import Path
import sys

import pymupdf as fitz
import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))
from pdf_works.core import file_access, file_commit
from pdf_works.core.crop import NormalizedROI, export_region_pngs
from pdf_works.core.document_save import save_document
from pdf_works.core.file_access import fingerprint, real_path, why_unreadable
from pdf_works.workers.renderer import open_document


def make(path, pages=1):
    with fitz.open() as doc:
        for number in range(pages):
            doc.new_page().insert_text((50, 50), f"{path.stem} {number}")
        doc.save(path)
    return path


@pytest.fixture
def no_final_path(monkeypatch):
    original = Path.resolve

    def resolve(self, strict=False):
        if strict and self.exists():
            raise OSError(1, "Incorrect function", str(self))
        return original(self, strict=strict)
    monkeypatch.setattr(Path, "resolve", resolve)


def test_opens_and_adds_without_final_path(tmp_path, no_final_path):
    first, second = make(tmp_path / "a.pdf"), make(tmp_path / "b.pdf", 2)
    document, registry = open_document(str(first))
    try:
        registry.add([str(second)], 100)
        assert len(registry.slots) == 3
        assert registry.sources[0].path == str(first.absolute())
        with pytest.raises(ValueError, match="上書き"):
            registry.protect_target(first)
        for name, pages in (("copy", [(0, 0)]), ("joined", [(0, 90), (2, 0)])):
            target = tmp_path / f"{name}.pdf"
            assert save_document(registry, pages, None, None, target)["status"] == "ok"
            with fitz.open(target) as saved:
                assert len(saved) == len(pages)
    finally:
        document.close()


def test_missing_file_is_still_missing(tmp_path, no_final_path):
    with pytest.raises(FileNotFoundError):
        real_path(tmp_path / "none.pdf")


def test_changing_file_ids_do_not_look_like_an_edit(tmp_path, monkeypatch):
    path = make(tmp_path / "a.pdf")
    original, count = file_access._state, iter(range(10 ** 6))
    monkeypatch.setattr(file_access, "_state", lambda p: (*original(p)[:3], next(count)))
    document, registry = open_document(str(path))
    document.close()
    registry.sources[0].verify()
    os.utime(path, (10**9, 10**9))  # FAT has no dates before 1980.
    with pytest.raises(ValueError, match="変更されました"):
        registry.sources[0].verify()


def test_steady_file_ids_still_reveal_a_replacement(tmp_path):
    path, other = make(tmp_path / "a.pdf"), tmp_path / "b.pdf"
    other.write_bytes(path.read_bytes())
    stat = path.stat()
    os.utime(other, ns=(stat.st_atime_ns, stat.st_mtime_ns))
    before = fingerprint(path)
    os.replace(other, path)
    assert fingerprint(path)[:2] == before[:2] and fingerprint(path) != before


def test_unplugged_drive_is_named(tmp_path):
    path = make(tmp_path / "a.pdf")
    document, registry = open_document(str(path))
    document.close()
    path.unlink()
    with pytest.raises(ValueError, match="USBメモリーなどが外れていないか.*a.pdf"):
        registry.sources[0].verify()


@pytest.mark.parametrize("content, words", [
    (None, "見つかりません"), (b"", "空"), (b"\0\x05\x16\x07" + bytes(4092), "Mac"),
    (b"hello", "PDFではないか"), (b"%PDF-1.7\nbroken", "壊れている"),
])
def test_reason_for_a_file_that_cannot_be_opened(tmp_path, content, words):
    path = tmp_path / "x.pdf"
    if content is not None:
        path.write_bytes(content)
    assert words in why_unreadable(path)
    if content is not None and content != b"%PDF-1.7\nbroken":
        with pytest.raises(ValueError, match=words):
            open_document(str(path))


@pytest.mark.skipif(os.name != "nt", reason="Windows sharing rules")
def test_file_in_use_is_named(tmp_path):
    import ctypes
    path = make(tmp_path / "a.pdf")
    kernel = ctypes.WinDLL("kernel32")
    kernel.CreateFileW.restype = ctypes.c_void_p
    handle = kernel.CreateFileW(str(path), 0x80000000, 0, None, 3, 0, None)
    try:
        with pytest.raises(ValueError, match="ほかのソフトが使用中"):
            open_document(str(path))
    finally:
        kernel.CloseHandle(ctypes.c_void_p(handle))


@pytest.mark.skipif(os.name != "nt", reason="Windows publishes without links")
def test_crops_are_saved_without_hard_links(tmp_path, monkeypatch):
    path = make(tmp_path / "a.pdf")
    monkeypatch.setattr(file_commit.os, "link", lambda *a: pytest.fail("hard link used"))
    created = export_region_pngs(path, tmp_path, NormalizedROI(0, 0, .5, .5), [(0, 0)])
    assert [p.is_file() for p in created] == [True]
    assert not list(tmp_path.glob(".pdfworks-roi-*"))
