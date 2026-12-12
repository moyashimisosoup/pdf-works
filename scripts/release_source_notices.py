"""Prepare version-specific corresponding-source directions and upstream notices.

Run only for a clean Windows release build. The archive URLs are fixed to the
runtime versions; fetch their source ZIPs/tarballs to extract notices. Source
archives stay outside the binary update ZIP. A maintainer must review the
resulting source map before publishing an EXE.
"""
from importlib import metadata
import hashlib
import json
from pathlib import Path, PurePosixPath
import re
import sys
import tarfile
import tempfile
import urllib.request
from zipfile import ZipFile
import subprocess

ROOT = Path(__file__).resolve().parents[1]
DIST = ROOT / "output/exe-dist/PDFWorks"
LEGAL = DIST / "_internal/legal"
PACKAGE = ROOT / "output/exe-package"
QT = "6.12.1"
PDF = "2.2"
MUPDF = "1.28.6"
QT_BASE = "https://download.qt.io/official_releases/qt/6.12/6.12.1/submodules/"
PYSIDE_SOURCE = ("https://download.qt.io/official_releases/QtForPython/pyside6/"
                 "PySide6-6.12.1-src/pyside-setup-everywhere-src-6.12.1.tar.xz")


def fetch(url, dest):
    req = urllib.request.Request(url, headers={"User-Agent": "PDF-Works-Release/1"})
    digest = hashlib.sha256()
    count = 0
    with urllib.request.urlopen(req, timeout=90) as response, dest.open("xb") as out:
        while chunk := response.read(1024 * 1024):
            count += len(chunk)
            if count > 900_000_000:
                raise ValueError("Source archive too large")
            digest.update(chunk)
            out.write(chunk)
    return digest.hexdigest()


def pypi_source(name, ver):
    url = f"https://pypi.org/pypi/{name}/{ver}/json"
    with urllib.request.urlopen(url, timeout=30) as response:
        data = json.load(response)
    candidates = [v for v in data["urls"] if v["packagetype"] == "sdist"]
    if len(candidates) != 1:
        raise ValueError(f"Exact source not found for {name} {ver}")
    return candidates[0]["url"], candidates[0]["digests"]["sha256"]


def is_notice(name):
    p = PurePosixPath(name)
    return (
        any(part.lower() in ("licenses", "license") for part in p.parts[:-1])
        or re.match(r"^(licen[cs]e|copying|copyright|notice|ofl|qt_attribution|thirdpartynotices|thirdpartylicenses)([._-]|$)", p.name, re.I)
    )


def save_notice(root, name, data):
    parts = PurePosixPath(name).parts
    if not parts or any(p in ("..", ".", "/") for p in parts):
        raise ValueError("Unexpected source notice path")
    # Stable unique filename, not an extracted untrusted path.
    base = re.sub(r"[^A-Za-z0-9_.-]", "_", parts[-1])[:80]
    dst = root / (hashlib.sha256(name.encode()).hexdigest()[:16] + "-" + base)
    dst.write_bytes(data)
    return dst.name


def collect_archive(label, archive):
    root = LEGAL / "upstream" / label
    root.mkdir(parents=True, exist_ok=True)
    index = {}
    if archive.name.endswith(".zip"):
        with ZipFile(archive) as z:
            for m in z.infolist():
                if not m.is_dir() and m.file_size <= 2_000_000 and is_notice(m.filename):
                    index[save_notice(root, m.filename, z.read(m))] = m.filename
    else:
        with tarfile.open(archive, "r:*") as t:
            for m in t:
                if m.isfile() and m.size <= 2_000_000 and is_notice(m.name):
                    index[save_notice(root, m.name, t.extractfile(m).read())] = m.name
    if not index:
        raise ValueError(f"No upstream notices found: {label}")
    (root / "index.json").write_text(json.dumps(index, indent=2), encoding="utf-8")
    return len(index)


def main():
    import pymupdf as fitz
    from PySide6.QtCore import qVersion
    from pdf_works.updater import CURRENT

    if (metadata.version("pymupdf-lite") != PDF or qVersion() != QT
            or metadata.version("PySide6-Essentials") != QT
            or metadata.version("shiboken6") != QT or str(fitz.VersionFitz) != MUPDF):
        raise ValueError("Unexpected PDF/Qt runtime; update the source map first")
    if metadata.version("PySide6-Essentials") != QT:
        raise ValueError("Unexpected Qt bindings")
    qt = DIST / "_internal/PySide6"
    libs = sorted(p.name for p in qt.glob("Qt6*.dll"))
    modules = {"qtbase", "qtsvg", "qtimageformats"}
    base_libs = {"Core", "Gui", "Network", "OpenGL", "Widgets", "PrintSupport",
                 "Concurrent", "DBus", "Sql", "Test", "Xml", "OpenGLWidgets"}
    for lib in libs:
        part = lib[3:-4]
        if part in base_libs:
            continue
        if part in ("Svg", "SvgWidgets"):
            modules.add("qtsvg")
        elif part.startswith(("Qml", "Quick")):
            modules.add("qtdeclarative")
        else:
            raise ValueError("Unmapped Qt module in distribution: " + lib)
    if not libs:
        raise ValueError("Qt DLL inventory missing")
    rows = []
    commit = subprocess.check_output(["git", "rev-parse", "HEAD"], cwd=ROOT, text=True).strip()
    source_tag = f"https://github.com/moyashimisosoup/pdf-works/archive/{commit}.zip"
    rows.append({"component": "PDF Works", "version": CURRENT,
                 "source": source_tag, "license": "AGPL-3.0-only"})
    upstream = [("pyside", QT, PYSIDE_SOURCE, None),
                ("mupdf", MUPDF, f"https://mupdf.com/downloads/archive/mupdf-{MUPDF}-source.tar.gz", None)]
    for module in sorted(modules):
        upstream.append((module, QT, QT_BASE + f"{module}-everywhere-src-{QT}.tar.xz", None))
    for name in ("pymupdf-lite", "pyinstaller", "pyinstaller-hooks-contrib"):
        v = metadata.version(name)
        url, checksum = pypi_source(name, v)
        upstream.append((name, v, url, checksum))
    # Additional pinned upstream sources for the integrated Smart Align runtime.
    # These source archives and notices are evidence for review, not a
    # certificate of exact correspondence of all native wheel subdependencies.
    smart_versions={"numpy":"2.5.5","opencv-python-headless":"4.14.0.94",
                    "onnxruntime":"1.32.0","protobuf":"7.36.2","flatbuffers":"25.12.19"}
    for name, expected in smart_versions.items():
        if metadata.version(name)!=expected:
            raise ValueError("Unreviewed Smart Align runtime version: "+name)
    for name in ("numpy","opencv-python-headless","protobuf"):
        version=smart_versions[name]
        url, checksum=pypi_source(name,version)
        upstream.append((name,version,url,checksum))
    for name,version,repo,sha in (
        ("opencv-core","4.14.0","opencv/opencv","0654a42e19215ef25b1d367d822f3c630447e7c7"),
        ("onnxruntime","1.32.0","microsoft/onnxruntime","fab30a46491a40f5e4c968b80e8a59acbbb91b53"),
        ("flatbuffers","25.12.19","google/flatbuffers","7e163021e59cca4f8e1e35a7c828b5c6b7915953"),
    ):
        upstream.append((name,version,f"https://github.com/{repo}/archive/{sha}.tar.gz",None))
    native=sorted(p.relative_to(DIST).as_posix() for p in DIST.rglob("*")
                  if p.is_file() and p.suffix.lower() in (".dll",".pyd")
                  and any(part in ("cv2","numpy","numpy.libs","onnxruntime","google","flatbuffers")
                          for part in p.relative_to(DIST).parts))
    if not native or any("ffmpeg" in name.lower() for name in native):
        raise ValueError("Unexpected native runtime inventory")
    from pdf_works.core.smart_align.model_assets import MODEL_NAME, MODEL_RELATIVE, MODEL_SHA256, MODEL_URL
    models = [p for p in DIST.rglob("*") if p.is_file() and p.suffix.lower() == ".onnx"]
    model_path = DIST / "_internal" / MODEL_RELATIVE
    if models != [model_path] or model_path.stat().st_size > 100_000 or hashlib.sha256(model_path.read_bytes()).hexdigest() != MODEL_SHA256:
        raise ValueError("Unexpected built-in model or digest mismatch")
    model_legal = LEGAL / "mnist-12"
    for name in ("LICENSE-Apache-2.0.txt", "MIT-terms.txt", "UPSTREAM-README.md", "PROVENANCE.md"):
        if (model_legal / name).read_bytes() != (ROOT / "third_party/smart_align/mnist-12" / name).read_bytes():
            raise ValueError("Bundled model notice mismatch: " + name)
    model_receipt = json.loads((model_legal / "model-receipt.json").read_text(encoding="utf-8"))
    if model_receipt["sha256"] != MODEL_SHA256 or model_receipt["source"] != MODEL_URL:
        raise ValueError("Model receipt mismatch")
    inventory=json.loads((LEGAL/"dependency-inventory.json").read_text(encoding="utf-8"))
    for name in smart_versions:
        found=[r for r in inventory["installed"] if r["name"].lower()==name]
        if len(found)!=1 or not found[0]["notices"]:
            raise ValueError("Missing reviewed dependency notice: "+name)
    import numpy
    numpy_config=numpy.show_config(mode="dicts")
    pv = sys.version.split()[0]
    upstream.append(("python", pv, f"https://www.python.org/ftp/python/{pv}/Python-{pv}.tgz", None))
    with tempfile.TemporaryDirectory() as tmp:
        for name, ver, url, expected in upstream:
            archive = Path(tmp) / url.rsplit("/", 1)[-1]
            digest = fetch(url, archive)
            if expected and digest != expected:
                raise ValueError("PyPI source digest mismatch: " + name)
            notice_count = collect_archive(name, archive)
            rows.append({"component": name, "version": ver, "source": url,
                         "sha256": digest, "notices": notice_count})
            print(name, ver, "upstream notices:", notice_count, flush=True)
            archive.unlink()
    PACKAGE.mkdir(parents=True, exist_ok=True)
    runtime_marker = LEGAL / "system-runtime-required.txt"
    runtime_required = runtime_marker.read_text(encoding="ascii").strip() if runtime_marker.is_file() else None
    if runtime_required is not None:
        if runtime_required != "vc14-x64:14.52.37029.0":
            raise ValueError("Unexpected system runtime requirement")
        import re
        crt = re.compile(r"^(msvcp140|vcruntime140|concrt140|vcomp140|ucrtbase|api-ms-win-crt-).*\.dll$", re.I)
        if any(p.is_file() and crt.match(p.name) for p in DIST.rglob("*")):
            raise ValueError("Unexpected local CRT files in system-runtime package")
    record = {"system_runtime_required": runtime_required, "version": CURRENT, "application_commit": commit, "qt_libraries": libs,
              "sources": rows,
              "smart_align_runtime": smart_versions,
              "smart_align_native_files": native,
              "numpy_build_config": numpy_config,
              "recognition_model_bundled": True,
              "recognition_model": model_receipt,
              "notes": "Exact upstream source archives downloaded for notice collection. "
                       "For complete corresponding source, use the sources and build scripts. "
                       "Installed dependency inventory is separate."}
    for path in (LEGAL / "corresponding-source.json", PACKAGE / "corresponding-source.json"):
        path.write_text(json.dumps(record, ensure_ascii=False, indent=2), encoding="utf-8")
    links = ["PDF Works - AGPL-3.0-only", "Release: " + CURRENT,
             "Application build: scripts/build_windows_preview.ps1", "",
             "Exact upstream source download addresses:"]
    links.extend(f"{r['component']} {r['version']}: {r['source']}" for r in rows)
    links.extend(["", "Offline Japanese fallback: Zen Maru Gothic Regular (SIL OFL 1.1).",
                  "Pinned upstream: https://github.com/googlefonts/zen-marugothic/tree/553c872b216d1290e2902a466edcdc9682f0df6a",
                  "Font bytes and OFL notice verified by scripts/install_fonts.py; included in the EXE package.",
                  "See corresponding-source.json for source SHA-256 and upstream notices.",
                  "Smart Align built-in model: " + MODEL_URL,
                  "See legal/mnist-12 for exact model receipt, attribution and both upstream license statements; bounded redistribution review and remaining limitations documented in PROVENANCE.md.",
                  "Smart Align source links include the pinned Python distributions and core upstream archives.",
                  "Native wheel subdependencies and build provenance are subject to separate review.",
                  "Qt/PySide6 and other third-party components retain their own terms.",
                  "Qt/PySide6 source and build instructions are in the upstream archives.",
                  "No restrictions on replacing or modifying the program's libraries are imposed.",
                  "The update verifier covers downloaded packages, not the user's right to modify them."])
    if runtime_required:
        links.extend(["", "External system prerequisite: " + runtime_required,
                      "Install the official Microsoft x64 redistributable separately:",
                      "https://learn.microsoft.com/ja-jp/cpp/windows/latest-supported-vc-redist",
                      "No app-local VC/UCRT runtime copies in this candidate."])
    (LEGAL / "SOURCE-AND-LICENSES.txt").write_text("\n".join(links) + "\n", encoding="utf-8")
    (PACKAGE / "SOURCE-AND-LICENSES.txt").write_text("\n".join(links) + "\n", encoding="utf-8")


if __name__ == "__main__":
    main()
