"""Saving must keep document data and must not leave deleted pages behind."""
from pathlib import Path
import sys

import pymupdf as fitz
import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))
from pdf_works.core.document_save import save_document
from pdf_works.core.export import save_edited_pdf
from pdf_works.core.source_registry import SourceRegistry

SECRETS = ("SECRET2", "SECRETTITLE", "SECRETVALUE", "SECRETNOTE", "SECRETTAG")
KINDS = ("plain", "bookmark", "link", "form", "annotation", "named", "tags",
         "sharedimage", "script")
ACTIONS = {
    "rotate": [(0, 90), (1, 0), (2, 0), (3, 0), (4, 0)],
    "delete": [(0, 0), (1, 0), (3, 0), (4, 0)],
    "reorder": [(4, 0), (3, 0), (2, 0), (1, 0), (0, 0)],
    "duplicate": [(0, 0), (0, 0), (1, 0), (2, 0), (3, 0), (4, 0)],
    "blank": [(0, 0), (5, 0), (1, 0), (2, 0), (3, 0), (4, 0)],
}


def build(path, kind="plain", **save):
    """Five artificial pages; everything secret belongs to the third page."""
    with fitz.open() as doc:
        for i in range(5):
            doc.new_page(width=300, height=400).insert_text((30, 50), f"SECRET{i}")
        catalog = doc.pdf_catalog()
        if kind == "bookmark":
            doc.set_toc([[1, "first", 1], [1, "SECRETTITLE", 3], [2, "child", 4]])
        elif kind == "link":
            doc[0].insert_link({"kind": fitz.LINK_GOTO, "from": fitz.Rect(1, 1, 50, 50),
                                "page": 2, "to": fitz.Point(0, 0)})
            doc[0].insert_link({"kind": fitz.LINK_URI, "from": fitz.Rect(60, 1, 90, 50),
                                "uri": "https://example.invalid/"})
        elif kind == "form":
            for number, value in ((1, "keep"), (2, "SECRETVALUE")):
                field = fitz.Widget()
                field.field_name = f"name{number}"
                field.field_type = fitz.PDF_WIDGET_TYPE_TEXT
                field.rect = fitz.Rect(72, 300, 200, 330)
                field.field_value = value
                doc[number].add_widget(field)
        elif kind == "annotation":
            doc[1].add_text_annot((90, 90), "keep")
            doc[2].add_text_annot((90, 90), "SECRETNOTE")
        elif kind == "named":
            names = doc.get_new_xref()
            doc.update_object(names, f"<</Names[(dst)[{doc[2].xref} 0 R /Fit]]>>")
            doc.xref_set_key(catalog, "Names", f"<</Dests {names} 0 R>>")
        elif kind == "tags":
            item, root = doc.get_new_xref(), doc.get_new_xref()
            doc.update_object(item, f"<</Type/StructElem/S/P/Pg {doc[2].xref} 0 R"
                                    "/ActualText(SECRETTAG)>>")
            doc.update_object(root, f"<</Type/StructTreeRoot/K {item} 0 R>>")
            doc.xref_set_key(catalog, "StructTreeRoot", f"{root} 0 R")
        elif kind == "sharedimage":
            for i in (1, 2):
                pix = fitz.Pixmap(fitz.csRGB, fitz.IRect(0, 0, 40 + i, 40), False)
                pix.set_rect(pix.irect, (i, 90, 200))
                doc[i].insert_image(fitz.Rect(50, 100, 200, 250), pixmap=pix)
            first, second = (doc[i].get_images()[0] for i in (1, 2))
            for xref in doc[2].get_contents():
                stream = doc.xref_stream(xref).replace(b"/" + second[7].encode(), b"/Other")
                doc.update_stream(xref, stream)
            # Both pages list both images, but each page draws only its own.
            both = f"<</{first[7]} {first[0]} 0 R/Other {second[0]} 0 R>>"
            for i in (1, 2):
                kind_, value = doc.xref_get_key(doc[i].xref, "Resources")
                holder = int(value.split()[0]) if kind_ == "xref" else doc[i].xref
                doc.xref_set_key(holder, "XObject" if kind_ == "xref" else "Resources/XObject", both)
        elif kind == "script":
            code = doc.get_new_xref()
            doc.update_object(code, "<</S/JavaScript/JS(app.alert\\(1\\))>>")
            doc.xref_set_key(catalog, "OpenAction", f"[{doc[2].xref} 0 R /Fit]")
            doc.xref_set_key(catalog, "Names", f"<</JavaScript<</Names[(a) {code} 0 R]>>>>")
        doc.save(path, **save)
    return path


def registry_for(path, blanks=1):
    registry = SourceRegistry()
    with fitz.open(path) as doc:
        registry.register_initial(path, doc)
    for _ in range(blanks):
        registry.add_blank(300, 400, 100)
    return registry


def leftovers(path):
    found = set()
    with fitz.open(path) as doc:
        titles = [row[1] for row in doc.get_toc()]
        for xref in range(1, doc.xref_length()):
            text = doc.xref_object(xref, compressed=True)
            if doc.xref_is_stream(xref):
                text += (doc.xref_stream(xref) or b"").decode("latin1")
            if doc.xref_is_image(xref) and doc.xref_get_key(xref, "Width")[1] == "42":
                found.add("image")
            found.update(s for s in SECRETS if s in text)
            if b"SECRET2".hex() in text.lower():
                found.add("SECRET2")
        found.update(s for s in SECRETS if s in titles)
    return found


@pytest.mark.parametrize("action", ACTIONS)
@pytest.mark.parametrize("kind", KINDS)
def test_every_document_can_be_saved(tmp_path, kind, action):
    source = build(tmp_path / "in.pdf", kind)
    before = source.read_bytes()
    assert leftovers(source)
    pages = ACTIONS[action]
    out = tmp_path / "out.pdf"
    registry = registry_for(source)
    result = save_document(registry, pages, None, None, out)
    if result["status"] == "confirm":
        assert not out.exists() and list(tmp_path.iterdir()) == [source]
        # Only values stored on the deleted page force the fallback method.
        assert (kind, action) == ("form", "delete"), result
        result = save_document(registry, pages, None, None, out, approved=result["lost"])
    assert result["status"] == "ok" and result["count"] == len(pages)
    with fitz.open(out) as doc:
        assert [p.get_text().split("\n")[0].strip() for p in doc] == [
            "" if i == 5 else f"SECRET{i}" for i, _ in pages]
        assert [p.rotation for p in doc] == [delta for _, delta in pages]
        if kind == "bookmark":
            titles = [(level, title) for level, title, _ in doc.get_toc()]
            assert titles == ([(1, "first"), (2, "child")] if action == "delete" else
                              [(1, "first"), (1, "SECRETTITLE"), (2, "child")])
        if kind == "link":
            assert len(doc[-1 if action == "reorder" else 0].get_links()) == (
                1 if action == "delete" else 2)
    if action == "delete":
        assert leftovers(out) == set()
    assert source.read_bytes() == before
    assert sorted(p.name for p in tmp_path.iterdir()) == ["in.pdf", "out.pdf"]


def test_document_data_is_kept(tmp_path):
    source = tmp_path / "in.pdf"
    build(tmp_path / "base.pdf", "bookmark")
    with fitz.open(tmp_path / "base.pdf") as doc:
        doc.embfile_add("memo.txt", b"artificial")
        doc.set_metadata({"title": "artificial title"})
        doc[0].insert_text((30, 90), "layer", oc=doc.add_ocg("layer"))
        doc.set_page_labels([{"startpage": 0, "prefix": "i-", "style": "r", "firstpagenum": 1}])
        doc.save(source)
    out = tmp_path / "out.pdf"
    result = save_document(registry_for(source), ACTIONS["delete"], None, None, out)
    assert result == {"status": "ok", "count": 4, "notice": {}}
    with fitz.open(out) as doc:
        assert doc.embfile_get("memo.txt") == b"artificial"
        assert doc.metadata["title"] == "artificial title"
        assert len(doc.get_ocgs()) == 1 and doc[0].get_label() == "i-i"


def test_protection_is_kept(tmp_path):
    source = build(tmp_path / "in.pdf", encryption=fitz.PDF_ENCRYPT_AES_256, owner_pw="o",
                   user_pw="", permissions=int(fitz.PDF_PERM_PRINT))
    out = tmp_path / "out.pdf"
    assert save_document(registry_for(source), ACTIONS["blank"], None, None, out)["status"] == "ok"
    with fitz.open(source) as old, fitz.open(out) as new:
        assert "AES" in new.metadata["encryption"]
        assert new.metadata["encryption"] == old.metadata["encryption"]
        assert new.permissions == old.permissions


def test_loss_is_reported_before_saving(tmp_path):
    source = tmp_path / "in.pdf"
    build(tmp_path / "base.pdf", "bookmark")
    with fitz.open(tmp_path / "base.pdf") as doc:
        doc.embfile_add("memo.txt", b"artificial")
        doc.save(source)
    extra = build(tmp_path / "extra.pdf")
    registry = registry_for(source, blanks=0)
    registry.add([extra], 100)
    pages, out = [(i, 0) for i in range(6)], tmp_path / "out.pdf"
    result = save_document(registry, pages, None, None, out)
    assert result == {"status": "confirm", "lost": {"attachments": 1}}
    assert not out.exists()
    # Consent to something else does not count.
    assert save_document(registry, pages, None, None, out,
                         approved={"links": 9})["status"] == "confirm"
    assert save_document(registry, pages, None, None, out,
                         approved={"attachments": 1})["status"] == "ok"
    with fitz.open(out) as doc:
        assert len(doc) == 6 and len(doc.get_toc()) == 3


def test_inherited_page_settings_survive_reordering(tmp_path):
    base = build(tmp_path / "base.pdf")
    source = tmp_path / "in.pdf"
    with fitz.open(base) as doc:
        root = int(doc.xref_get_key(doc.pdf_catalog(), "Pages")[1].split()[0])
        xrefs, nodes = [p.xref for p in doc], []
        for members, width in ((xrefs[:2], 300), (xrefs[2:], 500)):
            node = doc.get_new_xref()
            resources = doc.xref_get_key(members[0], "Resources")[1]
            kids = " ".join(f"{x} 0 R" for x in members)
            doc.update_object(node, f"<</Type/Pages/Parent {root} 0 R/Count {len(members)}"
                                    f"/Kids[{kids}]/MediaBox[0 0 {width} 400]/Resources {resources}>>")
            nodes.append(node)
            for xref in members:
                doc.xref_set_key(xref, "Parent", f"{node} 0 R")
                doc.xref_set_key(xref, "MediaBox", "null")
                doc.xref_set_key(xref, "Resources", "null")
        doc.update_object(root, f"<</Type/Pages/Count 5/Kids[{nodes[0]} 0 R {nodes[1]} 0 R]>>")
        doc.save(source)
    out = tmp_path / "out.pdf"
    save_document(registry_for(source), ACTIONS["reorder"], None, None, out)
    with fitz.open(out) as doc:
        assert [p.rect.width for p in doc] == [500, 500, 500, 300, 300]
        assert [p.get_text().strip() for p in doc] == [f"SECRET{i}" for i in (4, 3, 2, 1, 0)]


@pytest.mark.parametrize("kind", KINDS)
def test_extract_contains_only_the_selected_page(tmp_path, kind):
    source = build(tmp_path / "in.pdf", kind)
    out = tmp_path / "one.pdf"
    with registry_for(source).export_source([(1, 0)]) as (path, pages):
        save_edited_pdf(path, out, pages)
    assert leftovers(out) == set()
    with fitz.open(out) as doc:
        assert not doc.get_toc() and not doc.embfile_count()
        if kind == "sharedimage":
            assert doc[0].get_pixmap().pixel(100, 150) == (1, 90, 200)


@pytest.mark.parametrize("tilt", [0, 15])
def test_stage_with_blank_and_copy_accepts_bookmarks(tmp_path, tilt):
    source = build(tmp_path / "in.pdf", "bookmark")
    out = tmp_path / "out.pdf"
    result = save_document(registry_for(source), [(0, 0), (0, 0), (5, 0), (3, 0)],
                           [tilt, 0, 0, 0], None, out)
    assert result["status"] == "ok"
    with fitz.open(out) as doc:
        assert [(r[1], r[2]) for r in doc.get_toc()] == [("first", 1), ("child", 4)]


def test_form_page_cannot_be_repeated(tmp_path):
    source = build(tmp_path / "in.pdf", "form")
    with pytest.raises(ValueError, match="入力欄"):
        with registry_for(source).export_source([(1, 0), (1, 0)]):
            pass
