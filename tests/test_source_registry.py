import pymupdf as fitz
import pytest
from pdf_works.core.source_registry import SourceRegistry
from pdf_works.core.page_edit import EditSession
from pdf_works.core.export import save_edited_pdf


def make(path, text):
    with fitz.open() as doc:
        doc.new_page().insert_text((30, 50), text)
        doc.save(path)
    return path


def test_mixed_duplicate_undo_redo_save(tmp_path):
    a = make(tmp_path / "a.pdf", "A")
    b = make(tmp_path / "b.pdf", "B")
    before = [x.read_bytes() for x in (a,b)]
    reg = SourceRegistry()
    with fitz.open(a) as doc:
        reg.register_initial(a, doc)
    sizes, labels = reg.add([b], 100)
    assert len(sizes) == 1 and labels[0][2] == "b.pdf"
    model = EditSession(1)
    model.insert_sources(1, [1])
    ids = model.duplicate_many([0])
    model.rotate(1, 90)
    assert model.pages[1].instance_id == ids[0]
    assert model.undo() and model.redo()
    assert model.snapshot() == [(0,0),(0,90),(1,0)]
    out = tmp_path / "out.pdf"
    with reg.export_source(model.snapshot()) as (src, pages):
        save_edited_pdf(src, out, pages)
    with fitz.open(out) as doc:
        assert [p.get_text().strip() for p in doc] == ["A","A","B"]
        assert [p.rotation for p in doc] == [0,90,0]
    assert [x.read_bytes() for x in (a,b)] == before
    with pytest.raises(ValueError):
        reg.protect_target(b)
    b.write_bytes(b"changed")
    with pytest.raises(ValueError):
        with reg.export_source(model.snapshot()):
            pass


def test_add_failure_is_atomic(tmp_path):
    a = make(tmp_path / "a.pdf", "A")
    b = make(tmp_path / "b.pdf", "B")
    reg = SourceRegistry()
    with fitz.open(a) as doc:
        reg.register_initial(a, doc)
    with pytest.raises(Exception):
        reg.add([b, tmp_path / "missing.pdf"], 100)
    assert len(reg.slots) == 1
    model = EditSession(1)
    model.duplicate_many([0])
    model.undo()
    model.rotate(0,90)
    assert not model.can_redo


def test_replace_blank_reverse(tmp_path):
    a = make(tmp_path / "a.pdf", "A")
    b = make(tmp_path / "b.pdf", "B")
    reg = SourceRegistry()
    with fitz.open(a) as doc:
        reg.register_initial(a, doc)
    reg.add([b], 10)
    reg.add_blank(240, 360, 10)
    model = EditSession(1)
    model.replace_source(0, [1])
    model.insert_sources(1, [2])
    model.reverse()
    assert model.snapshot() == [(2,0),(1,0)]
    with reg.export_source(model.snapshot()) as (src, pages):
        save_edited_pdf(src, tmp_path / "out.pdf", pages)
    with fitz.open(tmp_path / "out.pdf") as doc:
        assert len(doc) == 2
        assert doc[0].get_text().strip() == ""
        assert (doc[0].rect.width, doc[0].rect.height) == (240,360)
        assert doc[1].get_text().strip() == "B"
    assert model.undo() and model.undo() and model.undo()
    assert model.snapshot() == [(0,0)]
    assert model.redo()
    assert model.snapshot() == [(1,0)]


def test_blank_pages_do_not_use_up_the_file_limit(tmp_path):
    import pymupdf as fitz
    import pytest
    from pdf_works.core.source_registry import SourceRegistry
    paths = []
    for number in range(33):
        paths.append(tmp_path / f"{number}.pdf")
        with fitz.open() as doc:
            doc.new_page()
            doc.save(paths[-1])
    registry = SourceRegistry()
    with fitz.open(paths[0]) as doc:
        registry.register_initial(paths[0], doc)
    for _ in range(40):
        registry.add_blank(595, 842, 100)
    registry.add(paths[1:32], 100)
    with pytest.raises(ValueError, match="32件"):
        registry.add(paths[32:], 100)
    with pytest.raises(ValueError, match="寸法"):
        registry.add_blank(0, 842, 100)
    with pytest.raises(ValueError, match="ページ数"):
        registry.add_blank(595, 842, 0)
    with registry.export_source([(i, 0) for i in range(41)]) as (path, _):
        with fitz.open(path) as doc:
            assert len(doc) == 41
