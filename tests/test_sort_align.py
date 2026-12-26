"""Number order together with position and size correction, on made-up forms."""
import math

import pytest

np = pytest.importorskip("numpy")
fitz = pytest.importorskip("pymupdf")
pytest.importorskip("cv2")
from pdf_works.core.smart_align import sort_align, sort_only
from pdf_works.core.smart_align.manual import centered_matrix, parameters, place

SIZE, ROI = (520., 720.), (.77, .04, .95, .11)
WORDS = "国語 漢字 作文 読解 理由 説明 主語 述語 段落 要約 比喩 接続 指示 筆者 主張 具体".split()


def draw(page, seed=0, number=None, words=WORDS):
    """Printing that differs from place to place, and "handwriting" by seed."""
    for i in range(16):
        x, y = 30 + i % 4 * 122, 95 + i // 4 * 150
        page.insert_text((x, y), f"{i + 1} {words[i]}{words[(i * 5 + 3) % 16]}", fontname="japan", fontsize=13)
        page.draw_rect(fitz.Rect(x, y + 8, x + 60 + i * 7 % 40, y + 60 + i * 11 % 50), width=1)
    page.draw_rect(fitz.Rect(400, 29, 494, 79), width=1)
    if number is not None:
        page.insert_text((430, 62), str(number), fontsize=26)
    random = np.random.default_rng(seed)
    for _ in range(25 if seed else 0):
        points = np.cumsum(np.vstack([random.uniform((40, 110), (470, 680)), random.normal(0, 7, (8, 2))]), 0)
        page.draw_polyline([fitz.Point(*p) for p in points], width=1.5, color=(.2, .2, .2))


def form(path, **kwargs):
    with fitz.open() as doc:
        draw(doc.new_page(width=SIZE[0], height=SIZE[1]), **kwargs)
        doc.save(path)
    return str(path)


def scans(path, moves, numbers):
    """Answers as scanned with (angle, percent, right mm, down mm)."""
    with fitz.open() as out:
        for i, (move, number) in enumerate(zip(moves, numbers)):
            with fitz.open() as one:
                draw(one.new_page(width=SIZE[0], height=SIZE[1]), seed=i + 1, number=number)
                sort_align.place_page(out, one, 0, centered_matrix(SIZE, SIZE, *move), SIZE, allow_clipping=True)
        out.save(path)
    return str(path)


MOVES = ((0, 100, 0, 0), (1.5, 97, 3, -2), (-1, 103, -4, 2), (180, 98, 2, 1), (.5, 100, 0, 5))


def after(move, matrix, point):
    """Where a point of the form ends up once the scan is corrected."""
    scanned = np.asarray(centered_matrix(SIZE, SIZE, *move)) @ [*point, 1]
    return np.asarray(matrix) @ [*scanned, 1]


@pytest.mark.parametrize("sample", (False, True))
def test_pages_are_matched_and_saved_in_order(tmp_path, sample):
    scan = scans(tmp_path / "scan.pdf", MOVES, (5, 4, 3, 2, 1))
    reference = form(tmp_path / "sample.pdf") if sample else None
    before = open(scan, "rb").read()
    report = sort_only.open_sources([scan], reference)["report"]
    alignment = sort_only.align([scan], report, ROI, reference)["alignment"]
    for page, move in zip(alignment["pages"], MOVES):
        assert page["matched_matrix"] is not None
        for corner in ((0, 0), (520, 0), (0, 720), (520, 720)):
            assert math.dist(after(move, page["matched_matrix"], corner), corner) < 1.5
        place(alignment, page, "both")
    reviews = [{"number": n, "confirmed": True, "allow_clipping": True} for n in (5, 4, 3, 2, 1)]
    dest = tmp_path / "out.pdf"
    sort_only.export_sorted([scan], report, reviews, str(dest), alignment=alignment)
    with fitz.open(dest) as out:
        for n, page in enumerate(out, 1):
            box = next(w for w in page.get_text("words") if w[4] == str(n) and w[0] > 400)
            assert abs(box[0] - 430) < 2.5 and page.rect.width == 520
    assert open(scan, "rb").read() == before


@pytest.mark.parametrize("correction, percent", (("position", 100), ("size", 100 / .97)))
def test_only_the_chosen_part_changes(tmp_path, correction, percent):
    scan = scans(tmp_path / "scan.pdf", MOVES[:3], (1, 2, 3))
    report = sort_only.inventory([scan])
    alignment = sort_only.align([scan], report, ROI)["alignment"]
    page = alignment["pages"][1]
    place(alignment, page, correction)
    angle, scale, right, down = parameters(page["display_points_matrix"], SIZE, SIZE)
    assert scale == pytest.approx(percent, abs=.4)
    if correction == "position":
        assert angle == pytest.approx(-1.5, abs=.2)
    else:
        assert (angle, right, down) == pytest.approx((0, 0, 0), abs=1e-6)


def test_another_form_stays_unmatched_and_as_scanned(tmp_path):
    scan, other = scans(tmp_path / "scan.pdf", MOVES[:4], (1, 2, 3, 4)), tmp_path / "other.pdf"
    with fitz.open() as doc:
        page = doc.new_page(width=SIZE[0], height=SIZE[1])
        for i in range(30):
            page.insert_text((60, 60 + i * 21), f"unrelated line {i * 37 % 101} " * 2, fontsize=11)
        doc.save(other)
    paths = [scan, str(other)]
    alignment = sort_only.align(paths, sort_only.inventory(paths), ROI)["alignment"]
    page = alignment["pages"][4]
    assert page["matched_matrix"] is None and all(p["matched_matrix"] for p in alignment["pages"][:4])
    place(alignment, page, "both")
    assert parameters(page["display_points_matrix"], SIZE, SIZE) == pytest.approx((0, 100, 0, 0))


def test_answers_without_common_printing_are_refused(tmp_path):
    path = tmp_path / "blank.pdf"
    with fitz.open() as doc:
        for _ in range(3):
            doc.new_page(width=SIZE[0], height=SIZE[1]).draw_rect(fitz.Rect(400, 29, 494, 79))
        doc.save(path)
    with pytest.raises(ValueError, match="見本PDFを基準に"):
        sort_only.align([str(path)], sort_only.inventory([str(path)]), ROI)


def test_changed_sample_is_refused(tmp_path):
    scan, sample = scans(tmp_path / "scan.pdf", MOVES[:2], (1, 2)), tmp_path / "sample.pdf"
    report = sort_only.open_sources([scan], form(sample))["report"]
    sample.unlink()
    form(sample, number=9)
    with pytest.raises(ValueError, match="見本PDFが変更"):
        sort_only.align([scan], report, ROI, str(sample))


def test_cut_off_writing_needs_consent(tmp_path):
    scan = scans(tmp_path / "scan.pdf", MOVES[:2], (1, 2))
    report = sort_only.inventory([scan])
    alignment = sort_only.align([scan], report, ROI)["alignment"]
    for page in alignment["pages"]:
        place(alignment, page, "both")
    moved = alignment["pages"][1]["display_points_matrix"] = centered_matrix(SIZE, SIZE, 0, 100, 40, 0)
    images = sort_only.page_images([scan], report, [0, 1], {0: alignment["pages"][0]["display_points_matrix"], 1: moved}, SIZE)
    assert [images[i]["lost"] for i in (0, 1)] == [False, True]
    reviews = [{"number": n, "confirmed": True} for n in (1, 2)]
    dest = tmp_path / "out.pdf"
    with pytest.raises(ValueError, match="外へ切れる"):
        sort_only.export_sorted([scan], report, reviews, str(dest), alignment=alignment)
    assert not dest.exists()
    reviews[1]["allow_clipping"] = True
    assert sort_only.export_sorted([scan], report, reviews, str(dest), alignment=alignment)["pages"] == 2


def test_wizard_corrects_and_saves_through_the_worker(tmp_path, monkeypatch):
    pytest.importorskip("PySide6")
    import time
    from PySide6.QtTest import QTest
    from PySide6.QtWidgets import QApplication, QFileDialog, QMessageBox
    from pdf_works.ui.smart_align_wizard import Wizard
    app = QApplication.instance() or QApplication([])
    dest = tmp_path / "sorted.pdf"
    monkeypatch.setattr(QFileDialog, "getSaveFileName", lambda *_: (str(dest), "PDF"))
    monkeypatch.setattr(QMessageBox, "question", lambda *_: QMessageBox.StandardButton.Yes)
    win = Wizard(initial_paths=[scans(tmp_path / "scan.pdf", MOVES[:2], (2, 1))])
    win.model = None

    def wait(done):
        until = time.monotonic() + 90
        while not done():
            assert time.monotonic() < until and not (win.job is None and getattr(win, "error", None)), win.info.text()
            app.processEvents()
            QTest.qWait(20)

    try:
        win.position.setChecked(True)
        win.size.setChecked(True)
        win.go_next()
        wait(lambda: win.job is None and win.stack.currentIndex() == 1)
        win.set_roi(ROI)
        win.go_next()
        for number in (2, 1):
            wait(lambda: win.job is None and win.review_ready)
            win.number.setText(str(number))
            win.confirm()
        win.go_next()
        assert win.stack.currentIndex() == 3 and "大きさをそろえます" in win.summary.text()
        win.go_next()
        wait(lambda: win.job is None and win.output_path)
        with fitz.open(dest) as out:
            for number, page in enumerate(out, 1):
                box = next(w for w in page.get_text("words") if w[4] == str(number) and w[0] > 400)
                assert abs(box[0] - 430) < 2
    finally:
        win.close()
