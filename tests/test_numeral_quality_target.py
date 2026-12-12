from pathlib import Path
import runpy
import pytest

check=runpy.run_path(str(Path(__file__).resolve().parents[1]/"scripts/check_numeral_quality_target.py"))["check_counts"]


def counts(total,correct,wrong=0):
    return dict(total=total,correct=correct,wrong=wrong,held=total-correct-wrong)


def test_90_percent_is_per_script_and_includes_holds():
    a={"arabic":counts(200,180),"kanji":counts(200,180),"negative":counts(50,0)}
    assert check(a,min_per_script=200,min_negative=50,require_negative=True)["pass"]
    a["arabic"]=counts(200,179)
    a["kanji"]=counts(200,200)
    assert not check(a,min_per_script=200,min_negative=50,require_negative=True)["pass"]


def test_zero_wrong_and_minimum_and_required_negative():
    a={"arabic":counts(200,199,1),"kanji":counts(200,200),"negative":counts(50,0)}
    assert not check(a,min_per_script=200,min_negative=50,require_negative=True)["pass"]
    a["arabic"]=counts(199,199)
    assert not check(a,min_per_script=200,min_negative=50,require_negative=True)["pass"]
    a["arabic"]=counts(200,200)
    del a["negative"]
    assert not check(a,min_per_script=200,min_negative=50,require_negative=True)["pass"]
    a["negative"]=counts(50,0)
    a["mixed_id"]=counts(20,19,1)
    assert not check(a,min_per_script=200,min_negative=50,require_negative=True)["pass"]


def test_bad_counts_rejected():
    a={"arabic":{"total":10,"correct":9,"held":0,"wrong":0}}
    with pytest.raises(ValueError):
        check(a)
