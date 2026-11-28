"""Build the exact ZIP/checksum pair expected by the EXE updater, locally."""
from pathlib import Path
import hashlib
from zipfile import ZipFile, ZIP_DEFLATED
from pdf_works.updater import ASSET, EXE, _allowed

root = Path(__file__).resolve().parents[1]
source = root / "output" / "exe-dist" / "PDFWorks"
output = root / "output" / "exe-package"
output.mkdir(parents=True, exist_ok=True)
if not (source / EXE).is_file() or not (source / "_internal").is_dir():
    raise SystemExit("Build the EXE first")
files = [p for p in source.rglob("*") if p.is_file()]
with ZipFile(output / ASSET, "w", compression=ZIP_DEFLATED, compresslevel=3) as archive:
    for path in sorted(files):
        name = path.relative_to(source).as_posix()
        if not _allowed(name):
            raise ValueError("Unexpected package file: " + name)
        archive.write(path, name)
with (output / ASSET).open("rb") as handle:
    digest = hashlib.file_digest(handle, "sha256").hexdigest()
(output / "SHA256SUMS.txt").write_text(digest + "  " + ASSET + "\n", encoding="ascii")
print(output)
