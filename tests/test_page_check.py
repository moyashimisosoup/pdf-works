"""Suggestions must be careful: a page with any writing is never called blank."""
import cv2
import numpy as np
import pymupdf
import pytest

from pdf_works.core.page_check import find_pages
from pdf_works.core.page_edit import EditSession
from pdf_works.core.source_registry import SourceRegistry

W, H = 1448, 2048  # B5 at about 200 dpi


def paper(seed, noise=3):
    rng = np.random.default_rng(seed)
    return np.clip(rng.normal(244, noise, (H, W)), 0, 255).astype(np.uint8)


def form(seed, name="", shift=0):
    """A printed answer sheet, scanned with a little noise and offset."""
    page = paper(seed)
    cv2.putText(page, "MATH TEST", (150 + shift, 200), 0, 3, 30, 8)
    cv2.rectangle(page, (900 + shift, 260), (1350 + shift, 400), 40, 5)
    for i in range(6):
        cv2.rectangle(page, (150 + shift, 500 + i * 200), (1300 + shift, 640 + i * 200), 60, 4)
        cv2.putText(page, str(i + 1), (90 + shift, 590 + i * 200), 0, 2, 40, 5)
    cv2.putText(page, name, (930 + shift, 360), 0, 2, 70, 4)
    return page


def build(path, pictures, rotations=None):
    with pymupdf.open() as doc:
        for i, picture in enumerate(pictures):
            page = doc.new_page(width=516, height=729)
            if picture is not None:
                data = cv2.imencode(".jpg", picture, [cv2.IMWRITE_JPEG_QUALITY, 85])[1].tobytes()
                page.insert_image(page.rect, stream=data)
            if rotations:
                page.set_rotation(rotations[i])
        doc.save(path)
    registry = SourceRegistry()
    with pymupdf.open(path) as doc:
        registry.register_initial(path, doc)
    return registry


def check(registry, pages=None, turnable=None):
    pages = pages or [(i, 0) for i in range(len(registry.sources[0].sizes))]
    found = find_pages(registry, pages, turnable or [True] * len(pages))
    return {entry["row"]: entry for entry in found}


def test_blank_scans_are_found_and_faint_writing_is_not(tmp_path):
    dust, edge, pencil, dot = paper(2), paper(3), paper(4), paper(5)
    for x, y in ((300, 300), (900, 1500), (1200, 700)):
        cv2.circle(dust, (x, y), 2, 90, -1)
    edge[:, :25] = 40  # dark scanner edge
    cv2.putText(pencil, "7", (700, 1000), 0, 1.4, 205, 3)  # one faint digit
    cv2.putText(dot, "x", (W // 2, H - 150), 0, 1.2, 120, 3)
    found = check(build(tmp_path / "a.pdf", [paper(1), dust, edge, pencil, dot, None]))
    assert {row for row, entry in found.items() if entry["kind"] == "blank"} == {0, 1, 2, 5}
    assert 3 not in found and 4 not in found
    for entry in found.values():
        shown = entry["preview"]
        assert len(shown["samples"]) == shown["width"] * shown["height"]


def test_preview_of_a_blank_page_shows_what_was_too_faint_to_count(tmp_path):
    page = paper(1)
    cv2.putText(page, "7", (700, 1000), 0, 1.4, 233, 3)
    entry = check(build(tmp_path / "a.pdf", [page]))[0]
    shown = np.frombuffer(entry["preview"]["samples"], np.uint8).reshape(
        entry["preview"]["height"], entry["preview"]["width"])
    y, x = 985 * shown.shape[0] // H, 712 * shown.shape[1] // W
    assert shown[y - 8:y + 8, x - 8:x + 8].min() < 200  # clearly darker
    assert (shown > 240).mean() > .97


def test_upside_down_scans_are_found_by_comparing_the_same_form(tmp_path):
    pictures = [form(i, f"NAME{i}", shift=i * 3) for i in range(6)]
    pictures[2] = pictures[2][::-1, ::-1]
    registry = build(tmp_path / "a.pdf", pictures)
    found = check(registry)
    assert set(found) == {2} and found[2]["kind"] == "turned" and found[2]["turn"] == 180
    # Already corrected in this session, or prepared by the page settings.
    assert not check(registry, [(i, 180 if i == 2 else 0) for i in range(6)])
    assert not check(registry, turnable=[i != 2 for i in range(6)])


def test_nothing_is_guessed_without_a_majority_or_a_common_form(tmp_path):
    half = [form(i, f"N{i}") for i in range(4)]
    half[1], half[3] = half[1][::-1, ::-1], half[3][::-1, ::-1]
    assert not check(build(tmp_path / "half.pdf", half))
    two = [form(1, "A"), form(2, "B")[::-1, ::-1]]
    assert not check(build(tmp_path / "two.pdf", two))
    rng = np.random.default_rng(9)
    mixed = []
    for i in range(6):
        page = paper(i)
        for x, y in rng.integers(150, 1200, (12, 2)):
            cv2.rectangle(page, (int(x), int(y)), (int(x) + 180, int(y) + 90), 50, -1)
        mixed.append(page)
    assert not check(build(tmp_path / "mixed.pdf", mixed))


def test_repeated_pages_need_the_same_picture(tmp_path):
    first, other = form(1, "SATO"), form(2, "SAT0")
    tiny = first.copy()
    cv2.putText(tiny, "3", (700, 780), 0, 1.4, 120, 3)  # one more digit
    registry = build(tmp_path / "a.pdf", [first, other, first, tiny])
    found = check(registry)
    assert set(found) == {2} and found[2]["kind"] == "repeated" and found[2]["same_as"] == 0
    # A page duplicated in this session is the same picture too.
    assert check(registry, [(0, 0), (1, 0), (1, 0)])[2]["same_as"] == 1


@pytest.mark.parametrize("rotation", [0, 90, 180, 270])
def test_text_pages_are_turned_until_they_read_level(tmp_path, rotation):
    path = tmp_path / "text.pdf"
    with pymupdf.open() as doc:
        page = doc.new_page(width=516, height=729)
        for i in range(8):
            page.insert_text((60, 100 + 40 * i), f"Question {i} explain the answer")
        page.set_rotation(rotation)
        doc.save(path)
    registry = SourceRegistry()
    with pymupdf.open(path) as doc:
        registry.register_initial(path, doc)
    found = check(registry)
    if rotation == 0:
        assert not found
    else:
        assert (rotation + found[0]["turn"]) % 360 == 0
        assert not check(registry, [(0, found[0]["turn"])])


def test_limits_and_changed_file(tmp_path):
    path = tmp_path / "a.pdf"
    registry = build(path, [form(1)])
    with pytest.raises(ValueError, match="500"):
        find_pages(registry, [(0, 0)] * 501, [True] * 501)
    build(path, [form(2), form(3)])
    with pytest.raises(ValueError, match="変更されました"):
        check(registry)


def test_tidy_is_one_undo_step_and_keeps_a_page():
    session = EditSession(5)
    before = session.snapshot()
    session.tidy({0: 180, 3: 90}, [1, 4])
    assert session.snapshot() == [(0, 180), (2, 0), (3, 90)]
    session.undo()
    assert session.snapshot() == before
    session.tidy({}, [])
    with pytest.raises(ValueError):
        session.tidy({}, range(5))
    with pytest.raises(ValueError):
        session.tidy({1: 180}, [1])
    assert session.snapshot() == before
