"""Collect installed dependency notices and reproducibility data for release review.

This does not certify corresponding-source availability or license compliance.
No user files, environment variables, or absolute machine paths are recorded.
"""
from importlib import metadata
from pathlib import Path
import json
import re
import shutil
import sys

ROOT = Path(__file__).resolve().parents[1]
DIST = ROOT / "output" / "exe-dist" / "PDFWorks"
OUT = DIST / "_internal" / "legal"


def safe_name(name):
    return re.sub(r"[^A-Za-z0-9_.-]", "_", name)


def main():
    if not (DIST / "PDFWorks.exe").is_file():
        raise SystemExit("Build the executable first")
    OUT.mkdir(parents=True, exist_ok=True)
    shutil.copyfile(ROOT / "LICENSE", OUT / "PDF-Works-LICENSE.txt")
    python_license = Path(sys.base_prefix) / "LICENSE.txt"
    if not python_license.is_file():
        raise SystemExit("Python license missing")
    shutil.copyfile(python_license, OUT / "Python-LICENSE.txt")
    rows = []
    for dist in sorted(metadata.distributions(), key=lambda d: d.metadata["Name"].lower()):
        name = dist.metadata["Name"]
        folder = OUT / safe_name(name)
        notices = []
        for entry in dist.files or ():
            # Only license/notice files belonging to installed distributions.
            relative = Path(str(entry))
            if relative.is_absolute() or ".." in relative.parts:
                continue
            if not (re.match(r"^(licen[cs]e|copying|copyright|notice|ofl)([._-]|$)", relative.name, re.I)
                    or any(part.lower() in ("licenses", "license") for part in relative.parts[:-1])):
                continue
            source = Path(dist.locate_file(entry))
            if not source.is_file() or source.stat().st_size > 20_000_000:
                continue
            folder.mkdir(exist_ok=True)
            target = folder / safe_name("__".join(relative.parts))
            shutil.copyfile(source, target)
            notices.append(target.relative_to(OUT).as_posix())
        rows.append({
            "name": name, "version": dist.version,
            "license_expression": dist.metadata.get("License-Expression"),
            "license": (dist.metadata.get("License") or "")[:4000],
            "project_urls": dist.metadata.get_all("Project-URL") or [],
            "notices": notices,
        })
    (OUT / "dependency-inventory.json").write_text(
        json.dumps({"python": sys.version.split()[0], "installed": rows},
                   ensure_ascii=False, indent=2), encoding="utf-8"
    )
    (OUT / "build-versions.txt").write_text(
        "\n".join(row["name"] + "==" + row["version"] for row in rows) + "\n",
        encoding="utf-8"
    )
    (OUT / "SOURCE-AND-LICENSES.txt").write_text(
        "PDF Works is licensed under AGPL-3.0-only.\n"
        "Application source and build scripts: https://github.com/moyashimisosoup/pdf-works\n"
        "Third-party components retain their own terms. See the inventory and collected notices.\n"
        "This inventory covers installed packages, not just bundled modules.\n"
        "Before public binary distribution, confirm the exact corresponding source and all bundled notices.\n",
        encoding="utf-8"
    )
    (OUT / "bundle-files.txt").write_text(
        "\n".join(sorted(p.relative_to(DIST).as_posix() for p in DIST.rglob("*") if p.is_file())) + "\n",
        encoding="utf-8"
    )
    print("Release inventory collected:", len(rows), "installed distributions")
    for row in rows:
        print(row["name"], row["version"], "notice files:", len(row["notices"]))


if __name__ == "__main__":
    main()
