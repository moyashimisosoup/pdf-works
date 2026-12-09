"""Build a separate version-pinned offline setup from the published ZIP."""
import argparse
import hashlib
from pathlib import Path
import shutil
import subprocess
import sys

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))
from pdf_works import updater

TAG = "v5.0.10-preview"
ASSETS = {
    updater.ASSET: (68036061, "a30e83f6f2c0794bd05e1c6ee9cc4ef597e9845e29398e64d8f9de72eb3f32c1"),
    "SHA256SUMS.txt": (101, "67156a5022a0f01e65c191e703012db9194f9c6ac6d19a00f5f41aa57aa799ae"),
    "corresponding-source.json": (3511, "7215db6576f1bcbf69f12aaa79f8547bf498416475a6b225b94931410d4091e4"),
    "SOURCE-AND-LICENSES.txt": (2083, "04dae4f460f4a4579521779b268e9abadd1dc89c1310d54b084c63228356d0b1"),
}

def digest(path):
    with path.open("rb") as f:
        return hashlib.file_digest(f, "sha256").hexdigest()

def nsis_path(s):
    if any(c in s for c in ('"', '$', '\r', '\n')):
        raise ValueError("Unsafe NSIS path")
    return s.replace("/", "\\")

def include(path, lines):
    path.write_text("\n".join(lines) + "\n", encoding="utf-8-sig")

def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--compiler", type=Path, required=True)
    parser.add_argument("--output", type=Path, required=True)
    args = parser.parse_args()
    out = args.output.resolve()
    out.mkdir(parents=True, exist_ok=False)
    version = subprocess.check_output([str(args.compiler), "/VERSION"], text=True).strip()
    if version not in ("v3.11", "3.11"):
        raise RuntimeError("Unexpected NSIS compiler: " + version)
    for filename, (size, sha) in ASSETS.items():
        updater._download(updater.DOWNLOAD + TAG + "/" + filename, out / filename, size, sha)
    if (out / "SHA256SUMS.txt").read_text().split()[0] != ASSETS[updater.ASSET][1]:
        raise RuntimeError("Published checksum mismatch")
    payload = out / "payload"
    updater.extract(out / updater.ASSET, payload)
    for filename in ("corresponding-source.json", "SOURCE-AND-LICENSES.txt"):
        shutil.copyfile(out / filename, payload / filename)
    # NSIS console output may be UTF-16; the installed distribution also
    # carries its complete license. Do not substitute a summary.
    raw = subprocess.check_output([str(args.compiler), "/LICENSE"])
    candidates = [("compiler", raw)]
    for name in ("COPYING", "COPYING.txt", "License.txt", "license.txt"):
        path = args.compiler.parent / name
        if path.is_file():
            candidates.append((name, path.read_bytes()))
    license_text = None
    for name, data in candidates:
        for encoding in ("utf-8-sig", "utf-16", "utf-16-le", "cp1252"):
            try:
                value = data.decode(encoding)
            except UnicodeError:
                continue
            lower = value.lower()
            if ("copyright" in lower and "permission" in lower and
                    "redistribution" in lower and len(value) > 1000 and "\x00" not in value):
                license_text = value
                print("NSIS license source:", name, encoding)
                break
        if license_text:
            break
    if not license_text:
        print("NSIS license candidate sizes:", [(name, len(data)) for name, data in candidates])
        raise RuntimeError("Full NSIS license not found")
    (payload / "NSIS-LICENSE.txt").write_text(license_text, encoding="utf-8")
    files = sorted(p.relative_to(payload).as_posix() for p in payload.rglob("*") if p.is_file())
    directories = sorted({p.relative_to(payload).as_posix() for p in payload.rglob("*") if p.is_dir()},
                         key=lambda s: (-s.count("/"), s))
    if any(p.casefold() == "uninstall.exe" for p in files):
        raise ValueError("Reserved file")
    installs, checks, deletes = [], [], []
    for rel in files:
        path = nsis_path(rel)
        parent = nsis_path(str(Path(rel).parent))
        target = "$INSTDIR" + ("\\" + parent if parent != "." else "")
        installs += ['ClearErrors', 'SetOutPath "' + target + '"',
                     'IfErrors 0 +2', 'Call Fail',
                     'File "payload\\' + path + '"',
                     'IfErrors 0 +2', 'Call Fail']
        checks += ['StrCpy $0 "$INSTDIR\\' + path + '"', 'Call un.CheckPath']
        deletes += ['Delete "$INSTDIR\\' + path + '"']
    for rel in directories:
        deletes.append('RMDir "$INSTDIR\\' + nsis_path(rel) + '"')
    include(out / "install-files.nsh", installs)
    include(out / "uninstall-check.nsh", checks)
    include(out / "uninstall-files.nsh", deletes)
    (out / "PDFWorks.nsi").write_text((ROOT / "installer" / "PDFWorks.nsi").read_text(encoding="utf-8"), encoding="utf-8-sig")
    subprocess.run([str(args.compiler), "/V2", "PDFWorks.nsi"], cwd=out, check=True)
    exe = out / "PDFWorks-Setup.exe"
    if not exe.is_file():
        raise RuntimeError("Setup was not generated")
    (out / "SETUP-SHA256.txt").write_text(digest(exe) + "  " + exe.name + "\n", encoding="ascii")
    (out / "SETUP-SOURCES.txt").write_text(
        "PDF Works v5.0.10-preview offline Setup; unsigned.\n"
        "Application release: https://github.com/moyashimisosoup/pdf-works/releases/tag/" + TAG + "\n"
        "Application source and exact corresponding-source directions are bundled.\n"
        "NSIS 3.11 (unmodified zlib compression): https://sourceforge.net/projects/nsis/files/NSIS%203/3.11/\n"
        "NSIS license: https://nsis.sourceforge.io/License\n"
        "Setup source: installer/PDFWorks.nsi and scripts/build_setup_preview.py in the Setup release tag.\n",
        encoding="utf-8")

if __name__ == "__main__":
    main()
