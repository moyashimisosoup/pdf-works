"""Check the exact release ZIP, extraction, manifest and frozen EXE.

This is a Windows CI smoke test of the packaged payload, not a real network
update or end-user acceptance test.
"""
from pathlib import Path
from tempfile import TemporaryDirectory
import hashlib
import json
import os
import subprocess

from pdf_works import updater as u

root = Path(__file__).resolve().parents[1]
package = root / "output" / "exe-package"
archive = package / u.ASSET
if not 0 < archive.stat().st_size <= u.MAX_ZIP:
    raise SystemExit("ZIP exceeds updater size limit")
with archive.open("rb") as f:
    sha = hashlib.file_digest(f, "sha256").hexdigest()
if (package / "SHA256SUMS.txt").read_text(encoding="ascii").strip() != f"{sha}  {u.ASSET}":
    raise SystemExit("Checksum mismatch")
with TemporaryDirectory(prefix="pdfworks-release-") as tmp:
    target = Path(tmp) / (u.CURRENT + "-" + "a" * 32)
    u.extract(archive, target)
    if os.environ.get("PDFWORKS_VERIFY_SYSTEM_RUNTIME") == "1":
        import re
        marker = target / "_internal/legal/system-runtime-required.txt"
        if marker.read_text(encoding="ascii").strip() != "vc14-x64:14.52.37029.0":
            raise SystemExit("Missing exact system runtime requirement")
        pattern = re.compile(r"^(msvcp140|vcruntime140|concrt140|vcomp140|ucrtbase|api-ms-win-crt-).*\.dll$", re.I)
        if any(p.is_file() and pattern.match(p.name) for p in target.rglob("*")):
            raise SystemExit("Unexpected bundled CRT in exact ZIP")
    icon = target / "_internal" / "pdf_works" / "resources" / "icons" / "pdfworks.ico"
    source_icon = root / "src" / "pdf_works" / "resources" / "icons" / "pdfworks.ico"
    if not icon.is_file() or icon.read_bytes() != source_icon.read_bytes():
        raise SystemExit("Packaged launch icon mismatch")
    for name in ("menu-check.png", "menu-check@2x.png"):
        if (icon.parent / name).read_bytes() != (source_icon.parent / name).read_bytes():
            raise SystemExit("Packaged menu check asset mismatch")
    # Validate the actual executable's icon resource, not only the bundled ICO.
    if os.name == "nt":
        import ctypes
        from ctypes import wintypes
        extract_icon = ctypes.WinDLL("shell32").ExtractIconExW
        extract_icon.argtypes = [wintypes.LPCWSTR, ctypes.c_int, ctypes.c_void_p,
                                 ctypes.c_void_p, wintypes.UINT]
        extract_icon.restype = wintypes.UINT
        if not extract_icon(str(target / u.EXE), -1, None, None, 0):
            raise SystemExit("EXE has no shell icon resource")
    record = {"tag": u.CURRENT, "files": u._files(target)}
    (target / u.MANIFEST).write_text(json.dumps(record), encoding="utf-8")
    if not u.verified(target, u.CURRENT):
        raise SystemExit("Managed package validation failed")
    proc = subprocess.run(
        [str(target / u.EXE), "--update-smoke", u.CURRENT],
        cwd=target,
        env=dict(os.environ, PYINSTALLER_RESET_ENVIRONMENT="1", QT_QPA_PLATFORM="offscreen"),
        timeout=45,
    )
    if proc.returncode:
        raise SystemExit("Extracted EXE smoke failed")
subprocess.run(["pwsh", "-NoProfile", "-File", str(root / "scripts/verify_integrated_smart_align.ps1")], cwd=root, check=True, timeout=240)
print(f"Release package verified: {archive.stat().st_size:,} bytes; SHA-256 {sha}")
