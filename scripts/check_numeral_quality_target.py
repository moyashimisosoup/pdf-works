"""90% correct/all target. Synthetic progress is not a release qualification.

Local report validation checks counts, not consent, independence or authenticity.
Those are explicit human review prerequisites. No input images are read.
"""
import argparse
import json
from pathlib import Path

TARGET_PERCENT=90


def check_counts(counts,*,min_per_script=1,min_negative=0,require_negative=False):
    result={}
    for script in ("arabic","kanji","negative"):
        if script not in counts:
            if script!="negative" or require_negative:
                result[script]={"pass":False,"reason":"missing group"}
            continue
        c=counts[script]
        if any(type(c.get(key)) is not int or c[key]<0 for key in ("total","correct","held","wrong")):
            raise ValueError("invalid counts")
        if c["total"]!=c["correct"]+c["held"]+c["wrong"]:
            raise ValueError("count mismatch")
        minimum=min_negative if script=="negative" else min_per_script
        good=(c["total"]>=minimum and c["wrong"]==0 and
              (c["held"]==c["total"] if script=="negative"
               else c["total"]>0 and 100*c["correct"]>=TARGET_PERCENT*c["total"]))
        result[script]={"correct":c["correct"],"total":c["total"],"held":c["held"],
                        "wrong":c["wrong"],"correct_percent":round(100*c["correct"]/max(1,c["total"]),2),
                        "minimum":minimum,"pass":good}
    # Every reported category must have zero wrong, including within-ID mixed.
    for key,c in counts.items():
        if any(type(c.get(field)) is not int or c[field]<0 for field in ("total","correct","held","wrong")):
            raise ValueError("invalid counts")
        if c["total"]!=c["correct"]+c["held"]+c["wrong"]:
            raise ValueError("count mismatch")
        if c["wrong"]:
            result.setdefault(key,{})["pass"]=False
    return {"groups":result,"pass":bool(result) and all(x["pass"] for x in result.values())}


def read(path):
    return json.loads(path.read_text(encoding="utf-8"))


def synthetic_progress(pdf,crop):
    return {"kind":"synthetic progress only; 90% is not a release certification",
            "registered_pdf":check_counts(pdf["stats"]["mixed_pages"]["counts"],min_per_script=20),
            "fresh_crops":check_counts(crop["counts"]["stage9"],min_per_script=80,min_negative=69,require_negative=True)}


def main():
    p=argparse.ArgumentParser()
    p.add_argument("--synthetic-pdf",type=Path)
    p.add_argument("--synthetic-crops",type=Path)
    p.add_argument("--local-holdout",type=Path)
    args=p.parse_args()
    if args.local_holdout:
        if args.synthetic_pdf or args.synthetic_crops:
            p.error("choose either synthetic reporting or local holdout")
        result=check_counts(read(args.local_holdout)["counts"],min_per_script=200,
                            min_negative=50,require_negative=True)
        print(json.dumps({"kind":"local counts gate only; independent writer/scan review and release checks still required",**result},indent=2))
        return 0 if result["pass"] else 1
    if not args.synthetic_pdf or not args.synthetic_crops:
        p.error("both synthetic reports required")
    pdf=read(args.synthetic_pdf)
    crop=read(args.synthetic_crops)
    result=synthetic_progress(pdf,crop)
    print(json.dumps(result,indent=2))
    # Existing zero-wrong/regression gates enforce safety. 90% progress is
    # informational so development PRs can record shortfalls; local gate fails.
    return 0


if __name__=="__main__":
    raise SystemExit(main())
