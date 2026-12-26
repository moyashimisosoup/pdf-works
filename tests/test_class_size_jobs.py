"""One class of B4 answer sheets: file size, page totals and small displays."""
import os
from types import SimpleNamespace

import pymupdf as fitz
import pytest

from pdf_works.core import file_commit, image_io, printing, processing
from pdf_works.core.export import save_edited_pdf
from pdf_works.core.page_geometry import session_source
from pdf_works.core.source_registry import SourceRegistry

GEOMETRY = {"crop": [0, 0, 0, 0], "paper": "A4", "custom": [210, 297], "landscape": False,
            "margin": 0, "mode": "fit", "percent": 100, "offset": [0, 0], "allow_clip": True}
B4 = (257 * 72 / 25.4, 364 * 72 / 25.4)


def shared_image_pdf(path, pages=12):
    """Every page draws the same incompressible picture."""
    picture = fitz.Pixmap(fitz.csRGB, 200, 200, os.urandom(120_000), False).tobytes("png")
    with fitz.open() as doc:
        xref = 0
        for number in range(pages):
            page = doc.new_page()
            page.insert_text((50, 60), f"page{number}")
            image = {"xref": xref} if xref else {"stream": picture}
            xref = page.insert_image(fitz.Rect(50, 100, 150, 200), **image)
        doc.save(path, deflate=True)
    return path


def registry_for(*paths):
    registry = SourceRegistry()
    with fitz.open(paths[0]) as doc:
        registry.register_initial(paths[0], doc)
    if paths[1:]:
        registry.add(paths[1:], 10000)
    return registry


def edited(registry, pages, out, configs=None):
    with session_source(registry, pages, [0] * len(pages), configs) as (source, specs, ticks):
        save_edited_pdf(source, out, specs, fine_angles=ticks)
    with fitz.open(out) as doc:
        return [page.get_text().strip() for page in doc]


@pytest.mark.parametrize("case", ["duplicate", "reverse", "geometry"])
def test_shared_parts_are_stored_once(tmp_path, case):
    source = shared_image_pdf(tmp_path / "in.pdf")
    order = {"duplicate": [0, 0, *range(1, 12)], "reverse": [*reversed(range(12))],
             "geometry": [*range(12)]}[case]
    configs = [GEOMETRY] + [None] * 11 if case == "geometry" else None
    out = tmp_path / "out.pdf"
    texts = edited(registry_for(source), [(i, 0) for i in order], out, configs)
    assert texts == [f"page{i}" for i in order]
    assert out.stat().st_size < source.stat().st_size * 1.5


def test_alternating_sources_store_shared_parts_once(tmp_path):
    first = shared_image_pdf(tmp_path / "a.pdf")
    second = shared_image_pdf(tmp_path / "b.pdf")
    order = [n for i in range(12) for n in (i, 12 + i)]
    out = tmp_path / "out.pdf"
    texts = edited(registry_for(first, second), [(i, 0) for i in order], out)
    assert texts == [f"page{i % 12}" for i in order]
    assert out.stat().st_size < (first.stat().st_size + second.stat().st_size) * 1.5


def test_print_check_accepts_a_class_of_b4(tmp_path):
    source = tmp_path / "b4.pdf"
    with fitz.open() as doc:
        for _ in range(40):
            doc.new_page(width=B4[0], height=B4[1])
        doc.save(source)
    pages, none = [(i, 0) for i in range(40)], [None] * 40
    plans = printing.inspect_print(registry_for(source), pages, [0] * 40, none, B4, "fit")
    assert len(plans) == 40
    assert sum(printing.pixel_budget(p, 300) for p in plans) > 500_000_000


def test_one_oversized_page_is_still_refused(tmp_path):
    source = tmp_path / "large.pdf"
    with fitz.open() as doc:
        doc.new_page(width=3000, height=3000)
        doc.save(source)
    registry = registry_for(source)
    with pytest.raises(ValueError, match="画素数"):
        printing.inspect_print(registry, [(0, 0)], [0], [None], (3000, 3000), "fit")
    with pytest.raises(ValueError, match="画素数"):
        image_io.export_images(registry, [(0, 0)], [0], [None], [1], tmp_path, "p", "png", 300)


def quality(**changes):
    return dict(kind="quality", mode="color", dpi=150, brightness=0, contrast=100,
                white=255, threshold=160, edge=0, **changes)


def color_pages(path):
    colors = [(1, 0, 0), (0, 1, 0), (0, 0, 1), (1, 1, 0), (0, 1, 1)]
    with fitz.open() as doc:
        for number, color in enumerate(colors):
            page = doc.new_page(width=200, height=300)
            page.draw_rect(page.rect, color=color, fill=color)
            page.insert_text((20, 40), f"page{number}")
        doc.save(path)
    return [tuple(round(255 * c) for c in color) for color in colors]


def test_corrected_pages_written_in_batches_keep_their_order(tmp_path, monkeypatch):
    colors = color_pages(tmp_path / "in.pdf")
    batches = []
    real = processing.write_batch
    monkeypatch.setattr(processing, "FLUSH_BYTES", 400_000)
    monkeypatch.setattr(processing, "write_batch", lambda *a: batches.append(1) or real(*a))
    out = tmp_path / "out.pdf"
    processing.export_processed(registry_for(tmp_path / "in.pdf"), [(i, 0) for i in range(5)],
                                [0] * 5, [None] * 5, quality(), out, apply_indices=[0, 1, 3, 4])
    assert len(batches) >= 3
    with fitz.open(out) as doc:
        assert [page.get_pixmap().pixel(100, 200) for page in doc] == colors
        assert [len(page.get_images()) for page in doc] == [1, 1, 0, 1, 1]
        assert [page.get_text().strip() for page in doc] == ["", "", "page2", "", ""]
    assert [p.name for p in tmp_path.iterdir()].count("out.pdf") == 1
    assert not list(tmp_path.glob(".pdfworks-*"))


def test_images_to_pdf_written_in_batches(tmp_path, monkeypatch):
    colors = [(250, 0, 0), (0, 250, 0), (0, 0, 250)]
    paths = []
    for number, color in enumerate(colors):
        pix = fitz.Pixmap(fitz.csRGB, fitz.IRect(0, 0, 200, 300), False)
        pix.set_rect(pix.irect, color)
        paths.append(tmp_path / f"{number}.png")
        pix.save(paths[-1])
    monkeypatch.setattr(image_io, "FLUSH_BYTES", 1)
    out = tmp_path / "out.pdf"
    assert image_io.images_to_pdf(paths, out, paper="image", margin=0) == 3
    with fitz.open(out) as doc:
        assert [page.get_pixmap().pixel(10, 10) for page in doc] == colors


def test_full_disk_stops_without_leaving_files(tmp_path, monkeypatch):
    color_pages(tmp_path / "in.pdf")
    registry = registry_for(tmp_path / "in.pdf")
    pages, zero, none = [(i, 0) for i in range(5)], [0] * 5, [None] * 5
    import shutil
    monkeypatch.setattr(shutil, "disk_usage", lambda _: SimpleNamespace(free=1000))
    with pytest.raises(OSError, match="空き容量"):
        processing.export_processed(registry, pages, zero, none, quality(), tmp_path / "out.pdf")
    with pytest.raises(OSError, match="空き容量"):
        image_io.export_images(registry, pages, zero, none, [1, 2, 3, 4, 5], tmp_path, "p", "png", 96)
    assert [p.name for p in tmp_path.iterdir()] == ["in.pdf"]


def test_output_too_large_for_a_pdf_is_refused(tmp_path, monkeypatch):
    color_pages(tmp_path / "in.pdf")
    monkeypatch.setattr(file_commit, "MAX_OUTPUT_BYTES", 10)
    with pytest.raises(ValueError, match="大きすぎます"):
        processing.export_processed(registry_for(tmp_path / "in.pdf"), [(0, 0)], [0], [None],
                                    quality(), tmp_path / "out.pdf")
    assert [p.name for p in tmp_path.iterdir()] == ["in.pdf"]
