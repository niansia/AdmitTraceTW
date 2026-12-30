"""使用合成例，檢查個別判讀不混淆倍率、本人及超篩。"""

import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "tools"))
from revisit_late import _conflict, _revision

OFF = {
    "year": "115",
    "code": "900002",
    "school_code": "900",
    "school": "示例大學",
    "name": "範例學系",
    "gender": "無",
    "mult": "英:6; 社:3",
    "steps": "英=9; 社=10",
    "check": "英:均標",
    "status": "verified",
    "over": "1",
}
ORDER = [frozenset({"英", "社"}), frozenset({"英"})]


def revise(score, *, off=OFF, comment="", **values):
    change = {
        "code": off["code"],
        "own": "",
        "outcome": "",
        "minimum": "",
        "claims": "",
        "reason": "合成測試",
    }
    change.update(values)
    raw = {"year": 115, "row": 2, "kind": "", "score": score, "subjects": "英社"}
    return _revision(change, raw, comment, off, ORDER)


def test_own_and_minimum_are_independent():
    r = revise("英11社10", comment="英11社10沒過", own="英=11;社=10", outcome="沒過")
    assert r["own"] == [(frozenset({"英"}), 11), (frozenset({"社"}), 10)]
    assert r["outcome"] == "沒過" and not (
        r["minimum"] or r["claims"] or r["mentions_over"]
    )
    r = revise("⒈英9⒉社10 我英8", minimum="英=9;社=10")
    assert len(r["minimum"]) == 2
    assert not (r["own"] or r["outcome"] or r["claims"] or r["mentions_over"])


def test_only_confirmed_order_and_compatible_scores():
    r = revise("超篩英社22", claims="英+社=22")
    assert r["claims"] == [(ORDER[0], 22, 1)] and r["mentions_over"]
    with pytest.raises(ValueError):
        revise("超篩國英22", claims="國+英=22")
    with pytest.raises(ValueError):
        revise("超篩英社18", claims="英+社=18")
    with pytest.raises(ValueError):
        revise("超篩英社22", claims="英+社=22", off={**OFF, "over": "0"})


def test_disallow_missing_value_incompatible_own_and_incomplete_requirement():
    with pytest.raises(ValueError):
        revise("英社19", minimum="英=9")
    with pytest.raises(ValueError):
        revise("英10社10", own="英=10;社=10", outcome="沒過")
    with pytest.raises(ValueError):
        revise("英10社10", own="英=10;社=10", outcome="過", comment="沒過")
    with pytest.raises(ValueError):
        revise("英9", minimum="英=9", off={**OFF, "year": "114"})
    with pytest.raises(ValueError):
        revise("英9", minimum="英=9", off={**OFF, "mult": "國:9; 英:6; 社:3"})
    with pytest.raises(ValueError):
        revise("英9社10沒過", own="社=10", outcome="沒過", minimum="英=9")


def test_conflict_requires_a_counterexample_at_last_cutoff():
    claim = {"row": "2", "claims": "英+社=22", "status": "review"}
    peer = {
        "row": "3",
        "claims": "",
        "status": "accepted",
        "route": "above",
        "own": "英=10；社=11",
        "outcome": "過",
    }
    with pytest.raises(ValueError):
        _conflict(claim, [claim, peer])
    tied = {**peer, "route": "at", "own": "英=11；社=10"}
    assert "第 3 列" in _conflict(claim, [claim, tied])
    other = {"row": "4", "claims": "英+社=21", "status": "review"}
    assert "第 4 列" in _conflict(claim, [claim, other])
