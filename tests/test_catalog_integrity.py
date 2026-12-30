"""只用合成回報測試公開資料再次載入時的品質檢查。"""

import json
import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "tools"))
import standards
from catalog import _published, year_panel

OFFICIAL = {
    "year": "115",
    "code": "001012",
    "name": "測試學系",
    "gender": "無",
    "quota": "10",
    "check": "國:均標",
    "steps": "英=13; 數A=12",
    "steps_raw": "",
    "mult": "英:6; 數A:3",
    "status": "verified",
    "over": "1",
}
TOTAL = ["國", "英", "數A"]
ORDERS = {"001012": [frozenset(TOTAL), frozenset(["英"])]}
BOUND = {"subj": TOTAL, "ordered": True, "pass_min": 38, "fail_max": 37, "n": 6}
DIST = {"subj": ["英", "數A"], "pass": {"25": 3}, "fail": {"24": 3}, "n": 6}
CLAIM = {
    "stage": "over1",
    "step": 1,
    "subj": TOTAL,
    "value": 37,
    "n": 3,
    "agree": 1.0,
    "label": "confirmed",
    "mult": None,
}


def panel(orders=ORDERS, **fields):
    return year_panel(
        OFFICIAL, orders, {"n_reports": 9, "n_self": 6, "stages": [CLAIM]} | fields
    )


def test_failed_scores_can_be_below_the_official_minimum():
    row = panel(bounds=BOUND, dist=DIST)
    assert row["dist"]["fail"] == {"24": 3}
    assert row["bounds"] == BOUND
    assert row["stages"][-1] == CLAIM


def test_annual_publication_structure(tmp_path):
    path = tmp_path / "115.json"
    stats = dict.fromkeys(
        [
            "total",
            "matched",
            "compared",
            "with_order",
            "prior",
            "advice",
            "review",
            "accepted",
            "excluded",
            "minimum",
        ],
        0,
    )
    stats.update(total=1, matched=1, compared=1, accepted=1)
    data = {
        "year": 115,
        "source": "fixture",
        "audit": stats,
        "departments": {},
        "advice": [],
    }
    for change in (
        {"prior": True},
        {"total": -1},
        {"excluded": -2},
        {"prior": 2},
        {"extra": 1},
    ):
        path.write_text(json.dumps(data | {"audit": stats | change}), encoding="utf-8")
        with pytest.raises(ValueError, match="核對數量"):
            _published(path, 115)
    path.write_text(
        json.dumps(data | {"departments": {"001012": {"unexpected": 0}}}),
        encoding="utf-8",
    )
    with pytest.raises(ValueError, match="校系回報"):
        _published(path, 115)
    path.write_text('{"year":115,"year":115}', encoding="utf-8")
    with pytest.raises(ValueError, match="重複欄位"):
        _published(path, 115)


def test_ratio_subjects_must_match_even_when_step_counts_match():
    with pytest.raises(ValueError, match="倍率與最低級分科目不一致"):
        year_panel(OFFICIAL | {"steps": "數A=12; 英=13"}, {}, {})
    for mult in ("英:6; 國:6; 數A:3", "組合:6; 數A:3"):
        row = year_panel(OFFICIAL | {"mult": mult, "steps": "國+英=24; 數A=12"}, {}, {})
        assert row["screening"][0] == {"subj": ["國", "英"], "mult": 6.0}


def test_first_variable_item_skips_a_fixed_score():
    order = {"001012": [frozenset(["數A"]), *ORDERS["001012"]]}
    report = CLAIM | {"step": 2, "stage": "over2"}
    assert panel(order, bounds=BOUND, stages=[report])["bounds"] == BOUND
    with pytest.raises(ValueError):
        panel(order, stages=[CLAIM | {"subj": ["數A"], "value": 12}])


@pytest.mark.parametrize(
    "change",
    [
        {"n": 5},  # 兩側都公布，至少要有六筆
        {"n": 7},  # 超過有效本人回報
        {"fail_max": 39},
        {"fail_max": 38},  # 未過者高於已知的第一項超篩 37
        {"pass_min": 36},
        {"pass_min": 43},  # 末關固定數 A 12，另兩科滿級也只有 42
        {"pass_min": None, "fail_max": None},
        {"subj": ["英"], "pass_min": 14, "fail_max": 13},  # 並非第一個可區分的比序
        {"ordered": False},
    ],
)
def test_tie_bounds_must_be_coherent(change):
    with pytest.raises(ValueError):
        panel(bounds=BOUND | change)


@pytest.mark.parametrize(
    "change",
    [
        {"n": 5},
        {"pass": {"25": 2}, "fail": {"24": 4}},
        {"pass": {"25": 4, "26": -1}},
        {"pass": {"24": 3}},  # 低於英 13 + 數 A 12
        {"fail": {"31": 3}},
        {"subj": ["英", "國"]},
        {"pass_summary": {"min": 12}},  # 原彙整並未提供這個欄位
    ],
)
def test_distribution_uses_real_counts_and_screened_subjects(change):
    with pytest.raises(ValueError):
        panel(dist=DIST | change)


@pytest.mark.parametrize(
    "fields",
    [
        {"n_self": 10},
        {"stages": [CLAIM, CLAIM]},
        {"stages": [CLAIM | {"subj": TOTAL + ["國"]}]},
        {"stages": [CLAIM | {"step": None, "stage": "over", "label": "reported"}]},
        {"stages": [CLAIM | {"raw": "未公開的欄位"}]},
    ],
)
def test_reject_inconsistent_report(fields):
    with pytest.raises(ValueError):
        panel(**fields)


def test_unknown_order_is_different_from_explicitly_none():
    report = CLAIM | {"step": None, "stage": "over", "label": "reported"}
    assert panel({}, stages=[report])["stages"][-1] == report
    with pytest.raises(ValueError):
        panel({"001012": []}, stages=[report])
    for key, score in [("英", 13), ("自", 14)]:
        with pytest.raises(ValueError):
            panel({}, stages=[report | {"subj": [key], "value": score}])


@pytest.mark.parametrize(
    "records",
    [
        "114,001012,1,英",
        "115,001012,0,\n115,001012,1,英",
        "115,001012,1,英\n115,001012,0,",
        "115,001012,1,數",
        "115,001012,1,英+英",
    ],
)
def test_reject_invalid_annual_orders(tmp_path, monkeypatch, records):
    monkeypatch.setattr(standards, "DATA", tmp_path)
    file = tmp_path / "official/over_order/115.csv"
    file.parent.mkdir(parents=True)
    file.write_text(f"year,code,k,subjects\n{records}\n", encoding="utf-8")
    with pytest.raises(ValueError):
        standards.get_orders(115)
