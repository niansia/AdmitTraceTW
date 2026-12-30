"""題本分類、校名與組別在寫入網站前必須通過的檢查。"""
import json
import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "tools"))
import interviews


def example():
    return {"school": "甲大學", "department": "化學系", "scope": "exact", "group": "數理化",
            "sets": [{"year": 0, "kind": "面試", "questions": ["請說明如何分離不同的溶質。"]}]}


@pytest.mark.parametrize("change", [
    {"year": "112"}, {"year": 2023}, {"kind": "模擬題"}, {"kind": "跨校練習"},
    {"questions": []}, {"questions": ["問一題", "問一題"]}, {"questions": ["請看 https://example.org"]},
    {"questions": ["提供者的名字"]}, {"questions": ["example@example.org"]}, {"author": "test"},
])
def test_reject_invalid_question_data(change):
    book = example()
    interviews.validate(book)
    book["sets"][0].update(change)
    with pytest.raises(ValueError):
        interviews.validate(book)


def test_department_match_requires_school_and_full_name(tmp_path):
    path = tmp_path / "books.jsonl"
    path.write_text(json.dumps(example()), encoding="utf-8")
    depts = {"1": {"school": "乙大學", "name": "化學系"}, "2": {"school": "甲大學", "name": "化學系甲組"}}
    with pytest.raises(ValueError, match="無法確認對應校系"):
        interviews.prepare(depts, path)


def test_only_grouped_names_have_a_shared_department():
    assert interviews.ungrouped("政治學系公共行政組") == "政治學系"
    assert interviews.ungrouped("資訊工程學系(APCS組)") == "資訊工程學系"
    assert interviews.ungrouped("化學工程學系") == ""
    assert interviews.ungrouped("全校不分系(社會組)") == ""


def test_history_is_explicit_and_does_not_spread_to_new_groups(tmp_path):
    target = tmp_path / "history.json"
    a = {"code": "1", "name": "化學系甲組", "school": "甲大學"}
    b = dict(a, code="2", name="化學系乙組")
    exact = {(d["school"], d["name"]): [d] for d in (a, b)}
    row = ["原校", "化學系", "甲大學", ["化學系甲組"]]
    target.write_text(json.dumps([row]), encoding="utf-8")
    assert interviews.history_links(target, exact) == {("原校", "化學系"): [a]}
    for bad in [[row, row], [[*row[:3], []]], [[*row[:3], ["化學系甲組"] * 2]],
                [[*row[:2], "乙大學", row[3]]], [[*row[:3], ["化學系"]]]]:
        target.write_text(json.dumps(bad), encoding="utf-8")
        with pytest.raises(ValueError, match="歷屆題本對應有誤"):
            interviews.history_links(target, exact)


def test_history_preserves_original_names_and_role():
    rows = json.loads((interviews.DATA / "interviews/history.json").read_text(encoding="utf-8"))
    links = {(school, dept): (s, names) for school, dept, s, names in rows}
    assert len(rows) == len(links)
    assert links["中原大學", "景觀學系"] == ("中原大學", ["地景建築學系"])
    assert links["國立交通大學", "人文社會學系"] == ("國立陽明交通大學", ["人文社會學系"])
    assert links["國立政治大學", "歐語系"][1] == ["歐洲語文學系西班牙文組"]
    assert ("國立清華大學", "資訊科技") not in links
    assert ("國立交通大學", "土木工程系") not in links
    assert ("大葉大學", "歐洲語文學系(法文組)") not in links


def test_years_and_unattributed_rows():
    source = interviews.DATA / "interviews/bank.jsonl"
    books = [json.loads(line) for line in source.read_text(encoding="utf-8").splitlines()]
    def lookup(question):
        return {(b["school"], b["department"], s["year"]) for b in books for s in b["sets"]
                if question in s["questions"]}

    assert ("", "土木系", 0) in lookup("肥皂泡內部和外部的壓力哪一個比較大？")
    assert ("國立交通大學", "土木工程系", 0) not in lookup("肥皂泡內部和外部的壓力哪一個比較大？")
    assert ("國立嘉義大學", "農場管理", 113) in lookup("未來要怎麼規劃自家的農場？")
    assert ("中原大學", "土木工程學系", 108) in lookup("怎麼對土木有興趣？")
    assert ("義守大學", "電機工程學系", 0) in lookup("若 log(x) = 5.2，log(1/x) 等於多少？")
