"""年度比較與公開資料在各頁的使用範圍。"""

import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "tools"))
from aggregate import make_trend
from changes import annotate_years, compare, order_change
from pages import (
    calculation_chain,
    change_description,
    headline_field,
    sequence,
    sparkline,
)


def panel():
    stages = [
        {
            "stage": "ratio",
            "label": "official",
            "n": 0,
            "agree": None,
            "value": 26,
            "step": 1,
            "subj": ["國", "英"],
            "mult": 3,
        }
    ]
    return {
        "check": "國:前標; 英:前標",
        "screening": stages,
        "stages": stages,
        "headline": stages[-1],
        "order_known": True,
        "over_order": [["國", "英", "數B"], ["英"], ["國"]],
        "incomplete": False,
        "over": True,
    }


def test_subjects_grouping_and_order_are_distinct():
    assert not order_change([["國", "英"]], [["英", "國"]], "倍率")
    assert order_change([["英"], ["國"]], [["國"], ["英"]], "倍率") == "倍率順序調整"
    assert order_change([["國", "英"]], [["國"], ["英"]], "倍率") == "倍率組合調整"
    assert order_change([["數A"]], [["數B"]], "超篩") == "超篩科目變更"
    a, b = panel(), panel()
    b["check"] = "英:前標;國:前標"
    b["over_order"][1:] = [["國"], ["英"]]
    b["headline"]["value"] = 25
    assert compare(a, b)["flags"] == ["超篩順序調整"]
    assert compare(a, b)["comparable"]
    b["over"] = False
    b["over_order"] = []
    assert compare(a, b)["flags"] == ["超篩取消比序"]
    b["order_known"] = False
    assert not compare(a, b)["over_known"]
    assert not compare(a, b)["flags"]
    assert "尚缺" in sequence(b, True)


def test_cannot_compare_missing_or_incomplete_years():
    a, b = panel(), panel()
    b["incomplete"] = True
    assert not compare(a, b)["comparable"]
    assert not compare(a, b)["ratio_known"]
    annotate_years({112: a, 114: b})
    assert not b["comparison"]
    assert "缺前一年" in change_description(114, b, 111)
    assert "新設" not in change_description(112, a, 111)


def test_no_trend_or_numeric_claim_across_rule_change():
    a, b = panel(), panel()
    b["headline"]["value"] = 25
    b["headline"]["mult"] = 4
    years = {114: a, 115: b}
    annotate_years(years)
    d = {"years": years, "trend": make_trend(years)}
    assert "篩選倍率調整" in b["comparison"]["flags"]
    assert "比 114" not in headline_field(d, 115, 115)
    assert "<polyline" not in sparkline(d, [114, 115])
    b["headline"]["mult"] = 3
    annotate_years(years)
    d["trend"] = make_trend(years)
    assert "比 114 年低 1" in headline_field(d, 115, 115)
    assert "<polyline" in sparkline(d, [114, 115])


def test_low_sample_only_shown_in_sequence():
    p = panel()
    p["stages"].append(
        {"stage": "over1", "step": 1, "label": "single", "subj": ["國", "英", "數B"], "value": 35, "n": 1}
    )
    assert "單筆參考" in sequence(p, True)
    assert [r[0] for r in calculation_chain(p)] == ["ratio"]
