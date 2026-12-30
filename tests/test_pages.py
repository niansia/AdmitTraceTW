"""頁面片段的顯示規則。案例均為合成。"""
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "tools"))

import pages


def stage(subj, value, stage="ratio", label="official", n=0):
    return {"stage": stage, "subj": subj, "value": value, "label": label, "n": n, "agree": 1, "mult": 3, "step": 1}


def test_check_chips_separate_convertible_and_self_check_items():
    html = pages.check_chips({"check": "英:均標; 數A:均標; 數B:後標; 英聽:A", "marks": {"英": 8, "數A": 8, "數B": 4}})
    assert html.count("data-check=") == 3
    assert 'data-check="數A" data-cut="8"' in html
    assert '<li class="ck ck-self"><span>英聽 A</span></li>' in html
    assert "擇一達標" in html and "請自行確認" in html
    assert pages.check_chips({"check": "", "marks": {}}) == ""


def test_headline_mentions_earlier_stages_and_tie_break():
    ratio = [stage(["數A"], 11), stage(["自"], 13)]
    over = stage(["國", "英"], 26, "over1", "confirmed", 5)
    dept = {"years": {115: {"headline": ratio[1], "stages": [*ratio, over], "over": True}}}
    html = pages.headline_field(dept, 115, 115)
    assert "前面還要過 數A 11" in html
    assert "同分再比 國英 26（回報）" in html
    # 比序未核對的回報不能寫進表頭
    dept["years"][115]["stages"][-1] = {**over, "label": "reported"}
    html = pages.headline_field(dept, 115, 115)
    assert "26" not in html and "同分時另有超額篩選" in html


def test_headline_without_comparable_value_points_to_listed_stages():
    dept = {"years": {115: {"headline": None, "stages": [stage(["APCS實作"], 4)]}, 114: {"headline": None, "stages": []}}}
    assert "請看下方各關門檻" in pages.headline_field(dept, 115, 115)
    assert "沒有可比較的門檻" in pages.headline_field(dept, 114, 115)
