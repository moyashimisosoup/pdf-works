"""Reading and saving, checked separately, on real file systems.

By default the temporary folder is used. The workflow drive-formats.yml creates
NTFS, FAT32 and exFAT volumes and names them in these variables:
PDFWORKS_TEST_DRIVE, and PDFWORKS_READONLY_DRIVE for a write-protected one.
"""
import hashlib
import os
from pathlib import Path
import shutil
import stat
import subprocess
import sys
import time
import unicodedata
import uuid

import pymupdf as fitz
import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))
from pdf_works.core import file_commit
from pdf_works.core.alignment import export_aligned
from pdf_works.core.crop import NormalizedROI, export_region_pngs
from pdf_works.core.document_save import save_document
from pdf_works.core.file_access import partial_file
from pdf_works.core.image_io import export_images, images_to_pdf
from pdf_works.core.optimize import optimize_pdf_lossless
from pdf_works.core.page_extract import split_selected_pdf
from pdf_works.core.page_partition import export_partitioned_pdf
from pdf_works.workers.renderer import open_document, render_thumbnail

DRIVE = os.environ.get("PDFWORKS_TEST_DRIVE")
READONLY = os.environ.get("PDFWORKS_READONLY_DRIVE")
windows = pytest.mark.skipif(os.name != "nt", reason="Windows permissions")


def needs_permissions(path):
    """FAT32 and exFAT keep no permissions, so there is nothing to refuse."""
    import ctypes
    flags = ctypes.c_ulong()
    root = os.path.splitdrive(path)[0] + "\\"
    assert ctypes.windll.kernel32.GetVolumeInformationW(root, None, 0, None, None, ctypes.byref(flags), None, 0)
    if not flags.value & 8:  # FILE_PERSISTENT_ACLS
        pytest.skip("This file system has no permissions")


NAMES = ("answers.pdf", "３年１組 国語 答案（２学期）.pdf", "表示①～ソ能♥😀 #%&'.pdf",
         unicodedata.normalize("NFD", "ガギグ プリント.pdf"), "長" * 80 + ".pdf", "UPPER.PDF")


@pytest.fixture
def folder(tmp_path):
    if not DRIVE:
        yield tmp_path
        return
    path = Path(DRIVE) / f"答案 {uuid.uuid4().hex[:8]}"
    path.mkdir()
    yield path
    shutil.rmtree(path)


def make(path, pages=3):
    with fitz.open() as doc:
        for number in range(pages):
            page = doc.new_page(width=300, height=400)
            page.insert_text((40, 60), f"page {number}")
            page.draw_rect(fitz.Rect(40, 80, 200, 300), fill=(.5, .5, .5))
        path.write_bytes(doc.tobytes())
    return path


def digest(path):
    return hashlib.sha256(Path(path).read_bytes()).hexdigest()


def leftovers(folder):
    return [p.name for p in Path(folder).iterdir() if p.name.startswith(".")]


@pytest.mark.parametrize("name", NAMES)
@pytest.mark.parametrize("readonly", (False, True))
def test_read(folder, name, readonly):
    path, second = make(folder / name), make(folder / "second.pdf", 2)
    before = digest(path)
    if readonly:
        path.chmod(stat.S_IREAD)
    try:
        document, registry = open_document(str(path))
        try:
            assert len(document) == 3 and render_thumbnail(document, 2)["width"] > 0
            registry.add([str(second)], 100)
            time.sleep(.05)
            for source in registry.sources:
                source.verify()  # Times and ids stay the same while it is open.
        finally:
            document.close()
        assert digest(path) == before
    finally:
        path.chmod(stat.S_IREAD | stat.S_IWRITE)


def saves(folder, source):
    """Every way to write a file, into the folder that is under test."""
    document, registry = open_document(str(source))
    document.close()
    second = make(source.with_name("extra.pdf"), 1)
    registry.add([str(second)], 100)
    keep = dict(fine=None, configs=None)
    yield "unchanged", lambda: save_document(registry, [(0, 0), (1, 0), (2, 0)], destination=folder / "保存 そのまま.pdf", **keep)
    yield "edited", lambda: save_document(registry, [(2, 90), (0, 0)], destination=folder / "保存 編集.pdf", **keep)
    yield "joined", lambda: save_document(registry, [(3, 0), (0, 0)], destination=folder / "保存 結合.pdf", **keep)
    yield "tilted", lambda: save_document(registry, [(0, 0)], [15], None, folder / "保存 傾き.pdf")
    yield "optimized", lambda: optimize_pdf_lossless(source, folder / "最適化.pdf")
    yield "aligned", lambda: export_aligned(source, source, folder / "位置合わせ.pdf", percent=101)
    yield "extracted", lambda: split_selected_pdf(source, folder, [(0, 0), (2, 0)], "抽出")
    yield "parts", lambda: export_partitioned_pdf(source, folder, [(0, 0), (1, 0), (2, 0)], "分割", "fixed", size=2)
    yield "region", lambda: export_region_pngs(source, folder, NormalizedROI(.1, .1, .6, .6), [(0, 0), (1, 0)])
    yield "images", lambda: export_images(registry, [(0, 0)], [0], [None], [1], folder, "画像", "png", 150)


def test_save(folder, tmp_path):
    source = make(folder / "元の答案.pdf")
    before = digest(source)
    count = 0
    for name, save in saves(folder, source):
        existing = {p.name: digest(p) for p in folder.iterdir()}
        save()
        assert len(list(folder.iterdir())) > len(existing) or name == "unchanged", name
        with pytest.raises((OSError, ValueError)):
            save()  # The same names again: nothing may be replaced.
        assert all(digest(folder / n) == d for n, d in existing.items()), name
        assert not leftovers(folder), name
        count += 1
    assert count == 10 and digest(source) == before
    for path in folder.glob("*.pdf"):
        with fitz.open(path) as doc:
            assert len(doc) and all(page.get_pixmap(dpi=20) for page in doc)
    images = sorted(folder.glob("*.png"))
    images_to_pdf([str(p) for p in images], folder / "画像から.pdf")
    with fitz.open(folder / "画像から.pdf") as doc:
        assert len(doc) == len(images)


def refused_quickly(folder, source, words):
    for name, save in saves(folder, source):
        started = time.monotonic()
        with pytest.raises((OSError, ValueError)) as caught:
            save()
        assert words in str(caught.value), (name, str(caught.value))
        assert time.monotonic() - started < 10, name


@windows
def test_folder_without_write_permission(tmp_path):
    needs_permissions(tmp_path)
    source, target = make(tmp_path / "a.pdf"), tmp_path / "禁止"
    target.mkdir()
    user = os.environ["USERNAME"]
    subprocess.run(["icacls", str(target), "/deny", f"{user}:(WD)"], check=True, capture_output=True)
    try:
        refused_quickly(target, source, "書き込む権限がありません")
        assert not list(target.iterdir())
    finally:
        subprocess.run(["icacls", str(target), "/remove:d", user], check=True, capture_output=True)


@windows
def test_file_without_read_permission(tmp_path):
    needs_permissions(tmp_path)
    path, user = make(tmp_path / "a.pdf"), os.environ["USERNAME"]
    subprocess.run(["icacls", str(path), "/deny", f"{user}:(RD)"], check=True, capture_output=True)
    try:
        with pytest.raises(ValueError, match="読み取りが許可されていません（エラー 5）"):
            open_document(str(path))
    finally:
        subprocess.run(["icacls", str(path), "/remove:d", user], check=True, capture_output=True)


@windows
def test_drive_that_cannot_rename(tmp_path, monkeypatch):
    def refuse(*args):
        raise OSError(22, "Incorrect function", str(args[0]), 1)
    monkeypatch.setattr(file_commit.os, "rename", refuse)
    with partial_file(dir=tmp_path, prefix=".part-", suffix=".pdf") as stream:
        stream.write(b"complete")
    target = tmp_path / "out.pdf"
    file_commit.publish_new_file(stream.name, target)
    assert target.read_bytes() == b"complete" and not leftovers(tmp_path)


@pytest.mark.skipif(not DRIVE, reason="needs a small separate drive")
def test_full_drive(folder, tmp_path):
    source = tmp_path / "big.pdf"
    with fitz.open() as doc:
        pix = fitz.Pixmap(fitz.csRGB, 1200, 1600, os.urandom(1200 * 1600 * 3), False)
        doc.new_page().insert_image(fitz.Rect(0, 0, 500, 700), pixmap=pix)
        doc.new_page()
        doc.save(source)
    filler = folder / "filler.bin"
    with open(filler, "wb") as stream:
        stream.truncate(shutil.disk_usage(folder).free - 1_000_000)
    document, registry = open_document(str(source))
    document.close()
    with pytest.raises(OSError, match="空き容量が足りません"):
        save_document(registry, [(1, 0), (0, 90)], None, None, folder / "out.pdf")
    assert [p.name for p in folder.iterdir()] == ["filler.bin"]


@pytest.mark.skipif(not READONLY, reason="needs a write-protected drive")
def test_write_protected_drive(tmp_path):
    source = next(Path(READONLY).glob("*.pdf"))
    document, registry = open_document(str(source))
    assert render_thumbnail(document, 0)["width"] > 0
    document.close()
    saved = save_document(registry, [(0, 90)], None, None, tmp_path / "ok.pdf")
    assert saved["status"] == "ok"  # Reading from it and saving elsewhere works.
    refused_quickly(Path(READONLY), make(tmp_path / "a.pdf"), "書き込み禁止")
