"""Position and size can be corrected separately (audit finding S-1)."""
import math

import pytest

np = pytest.importorskip("numpy")
fitz = pytest.importorskip("pymupdf")
pytest.importorskip("cv2")
from pdf_works.core.smart_align.export import export_reviewed, fingerprint
from pdf_works.core.smart_align.manual import (centered_matrix, corrected_matrix, moved_box,
                                               parameters)

SIZE, FOCUS = (500., 700.), (260., 330.)


def apply(matrix, point):
    return np.asarray(matrix) @ [*point, 1]


def source_of(matrix, point):
    return np.linalg.inv(np.vstack([matrix, [0, 0, 1]])) @ [*point, 1]


@pytest.mark.parametrize("percent", (97, 100, 108))
@pytest.mark.parametrize("angle", (0, 2.5, -4, 90, 181.5))
def test_each_part_is_applied_alone(percent, angle):
    source = (700., 500.) if angle == 90 else SIZE
    full = centered_matrix(source, SIZE, angle, percent, 4, -3)
    assert corrected_matrix(full, "both", source, SIZE, FOCUS) == full

    position = corrected_matrix(full, "position", source, SIZE, FOCUS)
    turned, scale, _, _ = parameters(position, source, SIZE)
    assert scale == pytest.approx(100, abs=1e-9)
    assert math.cos(math.radians(turned - angle)) == pytest.approx(1)
    assert np.allclose(apply(position, source_of(full, FOCUS)[:2]), FOCUS)

    size = corrected_matrix(full, "size", source, SIZE, FOCUS)
    turned, scale, x, y = parameters(size, source, SIZE)
    assert scale == pytest.approx(percent) and (x, y) == pytest.approx((0, 0), abs=1e-9)
    assert abs(turned) % 90 == pytest.approx(0, abs=1e-9)
    assert math.cos(math.radians(turned - angle)) > .99


def test_number_box_follows_the_page():
    full = centered_matrix(SIZE, SIZE, 0, 108, 0, 0)
    box = (.7, .1, .8, .2)
    assert moved_box(box, full, full, SIZE) == pytest.approx(box)
    kept = corrected_matrix(full, "position", SIZE, SIZE, (250, 350))
    expected = [.5 + (v - .5) / 1.08 for v in box]
    assert moved_box(box, full, kept, SIZE) == pytest.approx(expected)


@pytest.mark.parametrize("correction, width, left", (
    ("both", 200, 160), ("position", 200 / 1.08, None), ("size", 200, None)))
def test_saved_pdf_has_the_chosen_size(tmp_path, correction, width, left):
    """The scan is 1/1.08 of the reference; measure the printed box in the PDF."""
    full = centered_matrix(SIZE, SIZE, 0, 108, 10, 0)
    a, b = source_of(full, (160, 300))[:2], source_of(full, (360, 400))[:2]
    scan, dest = tmp_path / "scan.pdf", tmp_path / "out.pdf"
    with fitz.open() as doc:
        page = doc.new_page(width=SIZE[0], height=SIZE[1])
        page.draw_rect(fitz.Rect(*a, *b), color=None, fill=(0, 0, 0))
        doc.save(scan)
    before = fingerprint(scan)
    report = {"schema": 2, "source_sha256": [before], "reference_size_points": SIZE, "pages": [
        {"source": 1, "page": 1, "registration": {"reason": "proposal"},
         "display_points_matrix": corrected_matrix(full, correction, SIZE, SIZE, FOCUS)}]}
    export_reviewed([scan], report, [{"source": 1, "page": 1, "confirmed": True,
                                      "allow_paper_clipping": True}], dest)
    with fitz.open(dest) as out:
        rect = out[0].get_drawings()[0]["rect"]
    assert rect.width == pytest.approx(width, abs=.05)
    if left is not None:
        assert rect.x0 == pytest.approx(left, abs=.05)
    if correction == "size":  # Not moved back by the 10 mm offset.
        assert rect.x0 == pytest.approx(160 - 10 * 72 / 25.4, abs=.05)
    assert fingerprint(scan) == before
