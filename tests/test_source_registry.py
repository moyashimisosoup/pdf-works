import fitz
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
