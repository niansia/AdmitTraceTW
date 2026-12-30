"""舊表重查的合成案例。私人覆核檔僅在本機存在時才執行全量對照。"""

import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "tools"))
import revisit_early as revisit
from common import read_csv


@pytest.mark.parametrize(
    "text, subjects, valid",
    [
        ("國英24", "國英社", True),
        ("24", "國英", True),
        ("24", "英社", False),
        ("24會過", "國英", False),
        ("24/25", "國英", False),
        ("我24", "國英", False),
        ("超篩24", "國英", False),
        ("三科24", "國英", False),
        ("數11", "數B", False),
        ("數11", "數A", True),
    ],
)
def test_bare_values_only_match_exact_subjects(text, subjects, valid):
    r = {"score": text, "subjects": subjects, "comment": ""}
    o = {"steps": "數A=11; 國+英=24"}
    assert bool(revisit._bare(r, o, None)) == valid
    assert revisit._bare(r | {"comment": "我沒有過"}, o, None) is None


def test_claim_needs_original_number_and_same_year_subject():
    r = {"score": "超篩社12", "subjects": "社", "comment": "", "year": 111, "row": 2}
    change = {"own": "", "claims": "社=12", "minimum": "", "outcome": ""}
    order = [frozenset(["英"]), frozenset(["社"])]
    e = revisit._evidence(r, change, order)
    assert e.claims == [(order[1], 12, 2)] and not e.own
    with pytest.raises(ValueError):
        revisit._evidence(r, change, order[:1])
    with pytest.raises(ValueError):
        revisit._evidence(r, change | {"claims": "社=2"}, order)
    with pytest.raises(ValueError):
        revisit._evidence(r, change | {"outcome": "過"}, order)


@pytest.mark.skipif(not (revisit.FOLDER / "early.csv").is_file(), reason="需要本機覆核快照")
def test_all_local_rows_once():
    pending = {
        (year, int(r["row"])): r
        for year in revisit.YEARS
        for r in read_csv(revisit.FOLDER / f"baseline/{year}.csv")
        if r["status"] == "review"
    }
    rows = revisit.run()
    assert len(rows) == len(pending)
    for item in rows:
        original = pending.pop((item["year"], item["row"]))
        assert item["reason"].strip()
        revision = item["revision"]
        if revision is None:
            assert item["action"] == "hold"
            continue
        assert item["action"] == "revise"
        assert revision["code"] == original["code"]
        assert bool(revision["outcome"]) == bool(revision["own"])
        assert revision["claims"] or revision["own"] or revision["minimum"]
        if revision["claims"]:
            assert original["order"] and original["over"] == "1"
            assert all(k > 0 for _, _, k in revision["claims"])
    assert not pending
