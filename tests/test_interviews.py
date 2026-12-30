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
