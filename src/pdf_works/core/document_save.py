"""Save the whole edited document without silently dropping document data.

`save_edited_pdf` rebuilds a file page by page, which is right for extracts and
temporary stages but loses bookmarks, attachments and similar document data.
Here the opened original is edited in memory and saved under a new name.  When
that is impossible the page-by-page method is used, and anything that would be
lost is reported so that the user decides before the file is published.
"""
from __future__ import annotations

from pathlib import Path
import tempfile

from .export import (check_destination, drop_unused_images, save_edited_pdf,
                     temporary_prefix)
from .file_access import partial_file
from .file_commit import explain_full_drive, publish_new_file

# Losing accessibility tags is reported afterwards; everything else is asked first.
NOTICE_ONLY = frozenset({"tags"})
INHERITED = ("Resources", "MediaBox", "CropBox", "Rotate")


class NeedsRebuild(Exception):
    """The in-memory method cannot be used safely for this document."""


def _catalog_has(doc, key):
    return doc.xref_get_key(doc.pdf_catalog(), key)[0] not in ("null", "undefined")


def _document_data(doc):
    meta = doc.metadata or {}
    return {
        "attachments": doc.embfile_count(),
        "title": sum(bool(meta.get(k)) for k in ("title", "author", "subject", "keywords")),
        "layers": len(doc.get_ocgs()),
        "labels": len(doc.get_page_labels()),
        "tags": int(_catalog_has(doc, "StructTreeRoot")),
    }


def _page_data(page, removed=frozenset()):
    # A link to a page the user deleted disappears on purpose.
    links = sum(1 for link in page.get_links() if link.get("page", -1) not in removed)
    return {"links": links, "annotations": sum(1 for _ in page.annots() or ()),
            "form": sum(1 for _ in page.widgets() or ())}


def _add(total, part):
    for key, value in part.items():
        total[key] = total.get(key, 0) + value


def _expected(doc, primary):
    """What the saved file should contain. `primary` holds one page index per slot."""
    kept = set(primary)
    removed = frozenset(range(len(doc))) - kept
    total = _document_data(doc)
    cache = {}
    for index in primary:
        if index not in cache:
            cache[index] = _page_data(doc[index], removed)
        _add(total, cache[index])
    total["bookmarks"] = sum(1 for row in doc.get_toc() if row[2] - 1 not in removed)
    total["protection"] = int(bool((doc.metadata or {}).get("encryption")))
    total["signature"] = int(doc.get_sigflags() > 0)
    return total


def _lost(source, expected, output_path):
    import pymupdf as fitz
    with fitz.open(output_path) as out:
        actual = _document_data(out)
        for page in out:
            _add(actual, _page_data(page))
        actual["bookmarks"] = len(out.get_toc())
        same = ((out.metadata or {}).get("encryption") == (source.metadata or {}).get("encryption")
                and out.permissions == source.permissions)
        actual["protection"] = int(same)
        actual["signature"] = 0  # Any edit invalidates a signature.
    return {key: count - actual.get(key, 0) for key, count in expected.items()
            if count > actual.get(key, 0)}


def _materialize_inherited(doc):
    """Moving a page to another tree node must not change its size or fonts."""
    for page in doc:
        for key in INHERITED:
            if doc.xref_get_key(page.xref, key)[0] not in ("null", "undefined"):
                continue
            node, visited = page.xref, set()
            while node not in visited:
                visited.add(node)
                kind, parent = doc.xref_get_key(node, "Parent")
                if kind != "xref":
                    break
                node = int(parent.split()[0])
                kind, value = doc.xref_get_key(node, key)
                if kind not in ("null", "undefined"):
                    doc.xref_set_key(page.xref, key, value)
                    break


def _prune_bookmarks(rows, removed_rows):
    """Drop entries for deleted pages and keep the remaining levels valid."""
    kept, previous = [], 0
    for number, row in enumerate(rows):
        if number in removed_rows:
            continue
        previous = min(row[0], previous + 1)
        kept.append([previous, *row[1:]])
    return kept


def _edit_in_memory(doc, slots, rotations):
    """slots: primary page index or a (width, height) blank page."""
    count = len(doc)
    xrefs = [doc.page_xref(i) for i in range(count)]
    if len(set(xrefs)) != count:
        raise NeedsRebuild("shared page objects")
    kept = {slot for slot in slots if type(slot) is int}
    removed = [i for i in range(count) if i not in kept]
    if removed and doc.is_form_pdf:
        kind, form = doc.xref_get_key(doc.pdf_catalog(), "AcroForm")
        has_xfa = (doc.xref_get_key(int(form.split()[0]), "XFA")[0] != "null"
                   if kind == "xref" else "/XFA" in form)
        if has_xfa or any(any(True for _ in doc[i].widgets() or ()) for i in removed):
            raise NeedsRebuild("form values on deleted pages")
    toc = doc.get_toc(simple=False)
    removed_rows = {n for n, row in enumerate(toc) if row[2] - 1 in set(removed)}
    _materialize_inherited(doc)

    seen, physical = set(), []
    for slot in slots:
        if type(slot) is not int:
            doc.new_page(pno=-1, width=slot[0], height=slot[1])
            physical.append(len(doc) - 1)
        elif slot in seen:
            doc.fullcopy_page(slot, -1)
            physical.append(len(doc) - 1)
        else:
            seen.add(slot)
            physical.append(slot)
    order = list(range(len(doc)))
    for target, page in enumerate(physical):
        current = order.index(page, target)
        if current != target:
            doc.move_page(current, target)
            order.insert(target, order.pop(current))
    if len(doc) > len(slots):
        doc.delete_pages(from_page=len(slots), to_page=len(doc) - 1)
    if removed:
        # Names, tags or articles may still refer to a deleted page and would
        # keep its text in the file.  Empty the page object itself.
        for index in removed:
            doc.update_object(xrefs[index], "<<>>")
        for key in ("StructTreeRoot", "MarkInfo"):
            if _catalog_has(doc, key):
                doc.xref_set_key(doc.pdf_catalog(), key, "null")
        if removed_rows:
            doc.set_toc(_prune_bookmarks(doc.get_toc(simple=False), removed_rows))
        drop_unused_images(doc)
    for number, rotation in enumerate(rotations):
        if doc[number].rotation != rotation:
            doc[number].set_rotation(rotation)


def _check_saved(path, sizes, rotations):
    import pymupdf as fitz
    with fitz.open(path) as check:
        if len(check) != len(sizes):
            raise RuntimeError("保存したPDFのページ数が一致しません")
        pages = set()
        for page, size, rotation in zip(check, sizes, rotations):
            pages.add(page.xref)
            if (page.rotation != rotation or abs(page.rect.width - size[0]) > .1
                    or abs(page.rect.height - size[1]) > .1):
                raise RuntimeError("保存したPDFの用紙寸法または回転が一致しません")
        # Every page object must be a visible page: a leftover is a deleted page.
        if any(xref not in pages and check.xref_get_key(xref, "Type")[1] == "/Page"
               for xref in range(1, check.xref_length())):
            raise NeedsRebuild("deleted page left in file")


def _save_direct(registry, pages, path):
    import pymupdf as fitz
    primary = registry.sources[0]
    slots, sizes, rotations = [], [], []
    for index, delta in pages:
        source, local = registry.locate(index)
        width, height = source.sizes[local]
        slots.append(local if source is primary else (width, height))
        rotations.append((source.rotations[local] + delta) % 360)
        sizes.append((height, width) if delta in (90, 270) else (width, height))
    with fitz.open(primary.path) as doc:
        _edit_in_memory(doc, slots, rotations)
        doc.save(str(path), garbage=1, deflate=False, encryption=fitz.PDF_ENCRYPT_KEEP)
    _check_saved(path, sizes, rotations)


def _carry_over(registry, pages, stage, path):
    """Restore the bookmarks and title of the opened document after a rebuild."""
    import pymupdf as fitz
    primary = registry.sources[0]
    first = {}
    for slot, (index, _) in enumerate(pages):
        source, local = registry.locate(index)
        if source is primary:
            first.setdefault(local, slot)
    with fitz.open(primary.path) as original, fitz.open(stage) as out:
        rows = original.get_toc()
        gone = {n for n, row in enumerate(rows) if row[2] - 1 not in first}
        toc = [[level, title, first[page - 1] + 1]
               for level, title, page in _prune_bookmarks(rows, gone)]
        if toc:
            out.set_toc(toc)
        meta = {k: v for k, v in (original.metadata or {}).items()
                if k in ("title", "author", "subject", "keywords", "creator") and v}
        if meta:
            out.set_metadata(meta)
        out.save(str(path), garbage=1, deflate=False)


def _save_rebuilt(registry, pages, fine, configs, path):
    from .page_geometry import session_source
    with tempfile.TemporaryDirectory(prefix="pdfworks-document-") as folder:
        stage = Path(folder) / "stage.pdf"
        with session_source(registry, pages, fine, configs) as (source, specs, ticks):
            save_edited_pdf(source, stage, specs, fine_angles=ticks)
        _carry_over(registry, pages, stage, path)


def _unchanged(registry, pages, fine, configs):
    return (not any(fine) and not any(c is not None for c in configs)
            and [tuple(p) for p in pages] == [(i, 0) for i in range(len(registry.sources[0].sizes))])


def save_document(registry, pages, fine, configs, destination, approved=None, token=""):
    """Publish the edited document, or return what would be lost without saving.

    Returns {"status": "ok", "count", "notice"} or {"status": "confirm", "lost"}.
    """
    import pymupdf as fitz
    fine = [0] * len(pages) if fine is None else list(fine)
    configs = [None] * len(pages) if configs is None else list(configs)
    if not pages or len(fine) != len(pages) or len(configs) != len(pages):
        raise ValueError("保存するページの指定が不正です")
    for index, delta in pages:
        registry.locate(index)
        if type(delta) is not int or delta not in (0, 90, 180, 270):
            raise ValueError("Invalid page rotation")
    primary = registry.sources[0]
    registry.protect_target(destination)
    target = check_destination(primary.path, destination)
    used = {registry.locate(index)[0] for index, _ in pages} | {primary}
    for source in used:
        source.verify()
    if _unchanged(registry, pages, fine, configs):
        count = save_edited_pdf(primary.path, target, pages, temporary_token=token)
        return {"status": "ok", "count": count, "notice": {}}

    direct = (not any(fine) and not any(c is not None for c in configs)
              and all(source is primary or source.path is None for source in used))
    temporary = None
    try:
        with partial_file(prefix=temporary_prefix(token), suffix=".pdf",
                                         dir=target.parent) as file:
            temporary = Path(file.name)
        if direct:
            try:
                _save_direct(registry, pages, temporary)
            except NeedsRebuild:
                direct = False
        if not direct:
            _save_rebuilt(registry, pages, fine, configs, temporary)
        kept = [local for source, local in (registry.locate(i) for i, _ in pages)
                if source is primary]
        with fitz.open(primary.path) as original:
            lost = _lost(original, _expected(original, kept), temporary)
        for source in used:
            source.verify()
        notice = {key: lost.pop(key) for key in NOTICE_ONLY & lost.keys()}
        approved = approved or {}
        if any(count > approved.get(key, 0) for key, count in lost.items()):
            return {"status": "confirm", "lost": lost}
        publish_new_file(temporary, target)
        return {"status": "ok", "count": len(pages), "notice": notice}
    except Exception as exc:
        explain_full_drive(target.parent, exc)
        raise
    finally:
        if temporary is not None:
            temporary.unlink(missing_ok=True)
