"""Report whether PDF Works can read from and save to a drive.

Usage: python scripts/probe_drive.py E:\\ [write-protected drive]
Uses the pdf_works package on PYTHONPATH. Creates one new folder with artificial
PDFs on the first drive and removes it again; existing files are not opened.
Each check runs in its own process, so one that hangs is reported as such.
"""
import subprocess
import sys
import tempfile
import uuid
from pathlib import Path
import shutil

CHECKS = ("read", "add", "save-as", "edit-save", "region-images")


def check(name, source, folder):
    from pdf_works.core.crop import NormalizedROI, export_region_pngs
    from pdf_works.core.export import save_edited_pdf
    import pymupdf as fitz
    from pdf_works.core.source_registry import SourceRegistry
    if name in ("read", "add"):
        with fitz.open(source) as document:
            registry = SourceRegistry()
            registry.register_initial(source, document)
            document[0].get_pixmap()
            if name == "add":
                registry.add([source], 100)
    elif name == "region-images":
        export_region_pngs(source, folder, NormalizedROI(0, 0, .5, .5), [(0, 0)])
    else:
        save_edited_pdf(source, Path(folder) / f"{name} 保存.pdf", [(0, 90 if name == "edit-save" else 0)])


def run(name, source, folder):
    try:
        done = subprocess.run([sys.executable, "-W", "ignore", __file__, "--check", name, str(source), str(folder)],
                              capture_output=True, text=True, encoding="utf-8", errors="replace", timeout=20)
        lines = (done.stdout + done.stderr).strip().splitlines()
        return "OK" if done.returncode == 0 else "FAILED  " + (lines[-1] if lines else "")
    except subprocess.TimeoutExpired:
        return "HANGS (stopped after 20 s)"


def main(drive, protected=None):
    import pymupdf as fitz
    import pdf_works
    sys.stdout.reconfigure(encoding="utf-8")
    print("Python", sys.version.split()[0], "|", Path(pdf_works.__file__).parent)
    folder = Path(drive) / f"pdfworks-probe-{uuid.uuid4().hex[:8]}"
    folder.mkdir()
    try:
        source = folder / "答案 ３年１組.pdf"
        with fitz.open() as document:
            document.new_page().insert_text((50, 50), "probe")
            source.write_bytes(document.tobytes())
        for name in CHECKS:
            print(f"{drive} {name}: {run(name, source, folder)}")
        if protected:
            with tempfile.TemporaryDirectory() as local:
                copy = shutil.copy(source, local)
                for name in CHECKS[2:]:
                    print(f"{protected} (write-protected) {name}: {run(name, copy, protected)}")
    finally:
        shutil.rmtree(folder)


if __name__ == "__main__":
    if sys.argv[1] == "--check":
        check(*sys.argv[2:])
    else:
        main(*sys.argv[1:])
