"""Confirm a fully written PDF without overwriting an existing destination.

On Windows, os.rename is a same-directory atomic move and refuses to replace
an existing destination. Unlike os.link, it works on FAT/exFAT and volumes
without hard-link support. POSIX uses exclusive hard-link creation.
"""
from __future__ import annotations

import os
from pathlib import Path
import shutil

from .file_access import why_unwritable


def publish_new_file(temporary: str | Path, destination: str | Path) -> None:
    source = Path(temporary)
    target = Path(destination)
    if source.parent.resolve() != target.parent.resolve():
        raise ValueError("Temporary and destination PDF must share a directory")
    if target.exists() or target.is_symlink():
        raise FileExistsError(f"Destination already exists: {target.name}")

    if os.name == "nt":
        # Windows os.rename raises FileExistsError if the destination exists,
        # including when another process creates it after the preflight.
        # No hard links required (e.g. E: exFAT, network or cloud drives).
        try:
            os.rename(source, target)
        except FileExistsError:
            raise
        except OSError as exc:
            code = getattr(exc, "winerror", None)
            if code not in (1, 50):
                raise OSError(why_unwritable(code or exc.errno)) from exc
            _copy_new(source, target)  # The drive does not support renaming.
    else:
        # POSIX rename replaces existing files; exclusive link preserves the
        # existing no-overwrite guarantee instead.
        os.link(source, target)


def _copy_new(source, target):
    """Create the target exclusively and fill it; leave nothing half written."""
    with open(target, "xb") as output:
        try:
            with open(source, "rb") as stream:
                shutil.copyfileobj(stream, output, 1024 * 1024)
            output.flush()
            os.fsync(output.fileno())
        except BaseException:
            output.close()
            target.unlink(missing_ok=True)
            raise
    source.unlink()


def explain_full_drive(folder, exc):
    """Raise a plain message when a failed save has filled the destination."""
    if shutil.disk_usage(folder).free < 2_000_000:
        raise OSError(why_unwritable(112)) from exc


def require_free_space(folder, needed):
    """Stop before a page is written when the destination cannot hold it."""
    if shutil.disk_usage(folder).free < needed + 50_000_000:
        raise OSError("保存先の空き容量が足りません。空きを増やすか、解像度または対象ページ数を減らしてください")


# Inserted images stay uncompressed in memory until they are written.
FLUSH_BYTES = 100_000_000
# A PDF cross reference table cannot address more than ten decimal digits.
MAX_OUTPUT_BYTES = 8_000_000_000


def write_batch(doc, path):
    """Write what was added so far and reopen, releasing the image data."""
    import pymupdf as fitz
    from pathlib import Path
    path = Path(path)
    if doc.name:
        doc.save(str(path), incremental=True, deflate=True, encryption=fitz.PDF_ENCRYPT_KEEP)
    else:
        # No garbage option: it would merge the equal resource lists of empty pages.
        doc.save(str(path), deflate=True)
    doc.close()
    if path.stat().st_size > MAX_OUTPUT_BYTES:
        raise ValueError("出力ファイルが大きすぎます。解像度または対象ページ数を減らしてください")
    return fitz.open(path)
