"""Synthetic metadata only. No real handwriting."""
from pathlib import Path
import sys
import json
import pytest
sys.path.insert(0,str(Path(__file__).resolve().parents[1]/"scripts"))
from local_vertical_holdout import create_plan,load_manifest,evaluate,plan_rows,outside

def fake_rows():
    return [(r["writer_id"],r["group"],int(r["expected"]) if r["expected"] else None,Path(r["image"]))
            for r in plan_rows()]

def test_plan(tmp_path):
    root=tmp_path/"new"
    assert create_plan(root,5)["planned_crops"]==450
    rows=load_manifest(root/"manifest.csv",require_images=False)
    assert len(rows)==450
    assert len(list(root.glob("*.html")))==5
    assert "縦書き" in (root/"W001.html").read_text(encoding="utf-8")
    with pytest.raises(FileExistsError):create_plan(root,5)
    with pytest.raises(FileNotFoundError):load_manifest(root/"manifest.csv")

def test_gate_and_aggregate_privacy():
    rows=fake_rows();truth={r[3]:r[2] for r in rows}
    report=evaluate(rows,lambda p,g:truth[p])
    assert report["pass_counts"] and report["counts"]["kanji_vertical"]["correct"]==200
    assert "W001" not in json.dumps(report)
    assert ".png" not in json.dumps(report)

def test_vertical_not_pooled_and_holds_count():
    rows=fake_rows();truth={r[3]:r[2] for r in rows}
    report=evaluate(rows,lambda p,g:None if g=="kanji_vertical" and truth[p]<=5 else truth[p])
    assert not report["pass_counts"]
    assert report["counts"]["arabic_horizontal"]["correct"]==200
    assert report["counts"]["kanji_vertical"]["held"]==25

def test_wrong_negative_and_missing_writer_fail():
    rows=fake_rows();truth={r[3]:r[2] for r in rows}
    assert not evaluate(rows,lambda p,g:1 if g.startswith("negative") else truth[p])["pass_counts"]
    assert not evaluate([r for r in rows if r[0]!="W005"],lambda p,g:truth[p])["pass_counts"]

def test_outside_checkout(tmp_path):
    with pytest.raises(ValueError):outside(tmp_path/"x",checkout=tmp_path)

def test_perfect_target_is_stricter_than_minimum():
    rows=fake_rows();truth={r[3]:r[2] for r in rows}
    perfect=evaluate(rows,lambda p,g:truth[p])
    assert perfect["target_100_met"] and perfect["target_percent"]==100
    assert perfect["remaining_correct"]=={"arabic_horizontal":0,"kanji_vertical":0}
    hold=evaluate(rows,lambda p,g:None if g=="kanji_vertical" and truth[p]==1 else truth[p])
    assert hold["pass_counts"] and not hold["target_100_met"]
    assert hold["remaining_correct"]["kanji_vertical"]==5
    wrong=evaluate(rows,lambda p,g:1 if g.startswith("negative") else truth[p])
    assert not wrong["target_100_met"]
