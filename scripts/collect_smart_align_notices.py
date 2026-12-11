"""Supplement main collector for independent trial only; not a license certificate."""
from importlib import metadata
import json
from pathlib import Path
import re
import shutil

import collect_release_notices as base


def main(*, integrated=False):
    if not integrated:
        base.DIST=(base.ROOT/"output/smart-align-dist/PDFWorks").resolve()
        base.OUT=base.DIST/"_internal"/"legal"
    base.main()
    inventory=base.OUT/"dependency-inventory.json"
    data=json.loads(inventory.read_text(encoding="utf-8"))
    for row in data["installed"]:
        dist=metadata.distribution(row["name"])
        for entry in dist.files or ():
            relative=Path(str(entry))
            if relative.is_absolute() or ".." in relative.parts:
                continue
            name=re.sub(r"[^a-z]","",relative.stem.lower())
            if not any(token in name for token in ("thirdpartynotice","thirdpartylicense","thirdpartycopyright","license","copyright","notice")):
                continue
            source=Path(dist.locate_file(entry))
            if (not source.is_file() or source.stat().st_size>20_000_000
                    or relative.suffix.lower() not in ("",".txt",".md",".rst",".license",".apache")):
                continue
            folder=base.OUT/base.safe_name(row["name"])
            folder.mkdir(exist_ok=True)
            target=folder/base.safe_name("__".join(relative.parts))
            shutil.copyfile(source,target)
            rel=target.relative_to(base.OUT).as_posix()
            if rel not in row["notices"]:
                row["notices"].append(rel)
        if row["name"].lower()=="flatbuffers" and not row["notices"]:
            if row["version"]!="25.12.19":
                raise RuntimeError("review upstream license for changed FlatBuffers version")
            source=base.ROOT/"third_party/smart_align/flatbuffers-25.12.19"
            folder=base.OUT/base.safe_name(row["name"])
            folder.mkdir(exist_ok=True)
            for name in ("LICENSE","PROVENANCE.md"):
                target=folder/("upstream-"+name)
                shutil.copyfile(source/name,target)
                row["notices"].append(target.relative_to(base.OUT).as_posix())
        row["notices"].sort()
    inventory.write_text(json.dumps(data,ensure_ascii=False,indent=2),encoding="utf-8")
    missing=[r["name"] for r in data["installed"] if not r["notices"]]
    (base.OUT/"NOTICE-REVIEW.txt").write_text(
        "No public distribution approval. Installed distributions with no collected notice: "
        +", ".join(missing)+"\nVerify exact bundled files, upstream notices, corresponding source and model terms.\n",
        encoding="utf-8")
    if integrated:
        model_notices = base.OUT / "mnist-12"
        model_notices.mkdir(exist_ok=True)
        for name in ("LICENSE-Apache-2.0.txt", "MIT-terms.txt", "UPSTREAM-README.md", "PROVENANCE.md", "model-receipt.json"):
            shutil.copyfile(base.ROOT / "output/builtin-digit-model" / name, model_notices / name)
    (base.OUT/"bundle-files.txt").write_text("\n".join(sorted(
        p.relative_to(base.DIST).as_posix() for p in base.DIST.rglob("*") if p.is_file()))+"\n",
        encoding="utf-8")
    print("Unresolved notice inventory:",missing)
    if integrated and missing:
        raise RuntimeError("Resolve dependency notices before integrated package build")


if __name__=="__main__":
    import argparse
    parser=argparse.ArgumentParser()
    parser.add_argument("--main",action="store_true")
    main(integrated=parser.parse_args().main)
