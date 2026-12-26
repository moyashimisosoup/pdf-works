"""Worker-only, stable source slots and conservative assembled PDF export."""
from contextlib import contextmanager
from dataclasses import dataclass
from pathlib import Path
from tempfile import TemporaryDirectory

from .file_access import UNPLUGGED, fingerprint, real_path, why_unreadable


def validate_plain(doc):
    if (not doc.is_pdf or doc.needs_pass or doc.is_encrypted or doc.is_form_pdf
            or doc.get_sigflags() > 0 or doc.embfile_count() or doc.get_toc()):
        raise ValueError("暗号化・署名・フォーム・添付・しおり付きPDFは結合・複製出力に未対応です")
    if any(p.get_links() or list(p.annots() or ()) or list(p.widgets() or ()) for p in doc):
        raise ValueError("リンク・注釈・フォーム付きPDFは結合・複製出力に未対応です")


def validate_assembly(doc, locals_used):
    """Assembling copies pages; only repeated form fields cannot be represented."""
    if not doc.is_pdf or doc.needs_pass:
        raise ValueError("有効なPDFを指定してください")
    if doc.is_form_pdf:
        for local in {i for i in locals_used if locals_used.count(i) > 1}:
            if any(True for _ in doc[local].widgets() or ()):
                raise ValueError("入力欄のあるページは複製できません")


@dataclass(frozen=True)
class Source:
    number: int
    path: str | None
    sizes: tuple
    rotations: tuple
    stamp: tuple

    def verify(self):
        if self.path is None:
            return
        try:
            stamp = fingerprint(self.path)
        except OSError as exc:
            raise ValueError(f"元PDFを読み取れません。{UNPLUGGED}: {Path(self.path).name}") from exc
        if stamp != self.stamp:
            raise ValueError("元PDFが変更されました。開き直してください: " + Path(self.path).name)


class SourceRegistry:
    def __init__(self):
        self.sources = []
        self.slots = []

    def _read(self, path, doc, number, stamp):
        if not doc.is_pdf or doc.needs_pass or len(doc) == 0:
            raise ValueError("有効なPDFを指定してください")
        sizes = tuple((float(p.rect.width), float(p.rect.height)) for p in doc)
        rotations = tuple(p.rotation for p in doc)
        if stamp != fingerprint(path):
            raise ValueError("読込中に元PDFが変更されました")
        return Source(number, str(path), sizes, rotations, stamp)

    def _append(self, source):
        self.sources.append(source)
        self.slots.extend((source, i) for i in range(len(source.sizes)))

    def register_initial(self, path, doc):
        path = real_path(path)
        self._append(self._read(path, doc, 0, fingerprint(path)))

    def locate(self, index):
        if type(index) is not int or not 0 <= index < len(self.slots):
            raise ValueError("Invalid source page")
        return self.slots[index]

    def add(self, paths, remaining):
        import pymupdf as fitz
        # Blank pages are sources too, but only files count towards the limit.
        files = sum(source.path is not None for source in self.sources)
        if not paths or files + len(paths) > 32:
            raise ValueError("PDF原本は32件までです")
        pending = []
        count = 0
        for name in paths:
            path = real_path(name)
            if not path.is_file() or path.suffix.lower() != ".pdf":
                raise ValueError("PDFを指定してください")
            stamp = fingerprint(path)
            try:
                opened = fitz.open(path)
            except Exception as exc:
                raise ValueError(f"{why_unreadable(path)}: {path.name}") from exc
            with opened as doc:
                validate_plain(doc)
                src = self._read(path, doc, len(self.sources) + len(pending), stamp)
            count += len(src.sizes)
            if count > remaining or count + len(self.slots) > 10000:
                raise ValueError("ページ数の上限（10000）を超えます")
            pending.append(src)
        for source in self.sources:
            source.verify()
        for source in pending:
            source.verify()
        sizes, labels = [], []
        for source in pending:
            self._append(source)
            sizes.extend(source.sizes)
            labels.extend((source.number, i, Path(source.path).name) for i in range(len(source.sizes)))
        return sizes, labels

    def add_blank(self, width, height, remaining):
        import math
        if len(self.slots) >= 10000 or remaining < 1:
            raise ValueError("ページ数の上限（10000）を超えます")
        if not all(type(x) in (int, float) and math.isfinite(x) and 1 <= x <= 14400 for x in (width, height)):
            raise ValueError("白紙の寸法が範囲外です")
        src = Source(len(self.sources), None, ((float(width), float(height)),), (0,), ())
        self._append(src)
        return list(src.sizes), [(src.number, 0, "白紙")]

    def protect_target(self, destination):
        target = Path(destination).resolve()
        if any(src.path is not None and target == Path(src.path) for src in self.sources):
            raise ValueError("元PDFには上書きできません")

    @contextmanager
    def export_source(self, pages):
        """Use legacy export unchanged for unique primary pages, stage other sets."""
        import pymupdf as fitz
        from .export import drop_unused_images
        if not pages:
            raise ValueError("少なくとも1ページ必要です")
        entries = [(self.locate(i), delta) for i, delta in pages]
        used = {src for (src, _), _ in entries}
        for src in used:
            src.verify()
        if all(src.number == 0 for (src, _), _ in entries) and len(set(i for i, _ in pages)) == len(pages):
            yield self.sources[0].path, pages
            return
        with TemporaryDirectory(prefix="pdfworks-assemble-") as folder:
            path = Path(folder) / "assembled.pdf"
            with fitz.open() as output:
                opened = {}
                try:
                    slot = 0
                    while slot < len(entries):
                        source, local = entries[slot][0]
                        slot += 1
                        if source.path is None:
                            width, height = source.sizes[local]
                            output.new_page(width=width, height=height)
                            continue
                        if source not in opened:
                            source.verify()
                            opened[source] = fitz.open(source.path)
                            validate_assembly(opened[source], [i for (src, i), _ in entries if src is source])
                        last = local
                        while slot < len(entries) and entries[slot][0] == (source, last + 1):
                            last += 1
                            slot += 1
                        # final=0 keeps the record of copied fonts and images, so
                        # pages inserted later refer to them instead of copying again.
                        output.insert_pdf(opened[source], from_page=local, to_page=last,
                                          links=True, annots=True, final=0)
                    drop_unused_images(output)
                    output.save(str(path), garbage=1)
                finally:
                    for doc in opened.values():
                        doc.close()
            for src in used:
                src.verify()
            yield str(path), [(i, delta) for i, (_, delta) in enumerate(entries)]
