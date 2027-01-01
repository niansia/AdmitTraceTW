"""年度分則只讀已產出的 JSON，校系頁用 previous 對照，不猜當年六碼。"""

import json
import sys
from copy import deepcopy
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "tools"))
import criteria_data
from aggregate import build_model
from common import DATA
from criteria_data import build_criteria, load_year_changes
from placement_data import build_placement
from standards import report_key


def test_criteria_preserves_year_data_and_links():
    saved = json.loads((DATA / "placement/changes_116.json").read_text(encoding="utf-8"))
    brochure = json.loads((DATA / "placement/brochure_116.json").read_text(encoding="utf-8"))["departments"]
    assert load_year_changes(116) == saved
    model = build_model()
    placement = build_placement(model)
    result = build_criteria(model, placement)
    assert (result["year"], result["previous_year"]) == (116, 115)
    rows = {r["code"]: r for r in result["rows"]}
    assert len(rows) == len(result["rows"]) == 2240
    for code, original in saved["departments"].items():
        row = rows[code]
        assert {k: v for k, v in row.items() if k not in ("code", "id", "group", "history", "mult")} == original  # 更名都已接上，不會有 unlinked
        if original["now"]["stages"] is None:
            assert row["mult"] == brochure[code]["mult"]
        else:
            assert "mult" not in row
        history = row["history"]
        assert len(history) == len(row["previous"])
        for uid, old in zip(row["previous"], history, strict=True):
            dept = model["depts"][old["page"]]
            panel = dept["years"][115]
            assert uid == report_key(panel)
            assert old["name"] == dept["name"] and old["code"] == panel["code"]
        prediction = placement["departments"].get(code)
        if prediction:
            assert row["id"] == prediction.get("page", "116-" + code)
            if prediction.get("page"):
                assert prediction["page"] in {old["page"] for old in history}
        else:
            assert row["id"] is None
    assert len({r["id"] for r in rows.values() if r["id"]}) == 2008
    assert len(result["gone"]) == len(saved["gone"])
    for row in result["gone"]:
        panel = model["depts"][row["page"]]["years"][115]
        assert row["code"] == panel["code"]
        assert {k: row[k] for k in ("name", "school", "kind", "quota")} == saved["gone"][report_key(panel)]
    # 男、女及音樂主修必須分列，不能挑一個舊組或沿用 115 預測。
    assert {r["name"] for r in rows["001082"]["history"]} == {"戲劇學系（女）", "戲劇學系（男）"}
    assert rows["001082"]["id"] is None and "was" not in rows["001082"]
    assert len({r["page"] for r in rows["033222"]["history"]}) == 7
    assert rows["099202"]["was"]["incomplete"] is True
    assert rows["001592"]["mult"] == "數A:10; APCS實作:5"
    assert rows["002532"]["mult"] == "術科主修:依主修"
    assert rows["002042"]["now"]["stages"] == []
    # 政大資工系更名，去年同碼是另一個組。預測仍用今年六碼，APCS 組不補預測。
    assert rows["006422"]["status"] == "renamed" and rows["006422"]["id"] == "116-006422"
    assert rows["006422"]["history"][0]["code"] == "006412"
    assert rows["006442"]["history"][0]["code"] == "006432" and rows["006442"]["id"] is None
    # 預測沒有接上舊系名時要提醒，不能默默當成有歷史
    cut = {k: {f: v for f, v in d.items() if f != "former"} for k, d in placement["departments"].items()}
    again = build_criteria(model, {**placement, "departments": cut})["rows"]
    assert {r["code"] for r in again if r.get("unlinked")} == {k for k, d in placement["departments"].items() if "former" in d}


@pytest.fixture
def example(tmp_path, monkeypatch):
    monkeypatch.setattr(criteria_data, "DATA", tmp_path)
    (tmp_path / "placement").mkdir()
    name = dict(school="測試大學", name="資訊工程學系（甲組）")
    now = dict(quota=12, check="英:均標", stages=[[5, "國+英"], [3, "數A"]], order=None)
    was = dict(quota=13, check="", stages=[], order=["國+英", "國"], incomplete=True)
    row = dict(**name, kind="一般", status="same", previous=["007022"], now=now, was=was,
               missing=["order"], flags=["名額減少", "檢定標準變更"])
    gone = {"007012": {**name, "name": "哲學系", "kind": "一般", "quota": 3}}
    data = dict(year=116, previous_year=115, departments={"007012": row}, gone=gone)

    def dept(code, title):
        panel = dict(code=code, name=title, gender="無", check="", mult="")
        return dict(school=name["school"], school_code="007", name=title, years={115: panel})

    model = {"depts": {"007022-115": dept("007022", name["name"]), "007012": dept("007012", "哲學系")}}
    placement = {"year": 116, "departments": {"007012": {**name, "page": "007022-115"}}}
    return data, model, placement


def _save(data):
    path = criteria_data.DATA / "placement/changes_116.json"
    path.write_text(json.dumps(data, ensure_ascii=False), encoding="utf-8")
    return path


def _row(example):
    data, model, placement = example
    _save(data)
    row, = build_criteria(model, placement)["rows"]
    return row


def _brochure(year=116, code="007012", **updates):
    path = criteria_data.DATA / "placement/brochure_116.json"
    entry = dict(school="測試大學", name="資訊工程學系(甲組)", mult="數A:10; APCS實作:5", second={"shares": {}})
    path.write_text(json.dumps({"year": year, "departments": {code: entry | updates}}), encoding="utf-8")


def test_brochure_only_supplements_null_stages(example):
    source = example[0]["departments"]["007012"]
    source["now"].update(stages=None, order=[])
    source["missing"] = ["stages"]
    assert "mult" not in _row(example)
    _brochure(code="007022")
    assert "mult" not in _row(example)
    _brochure(mult=None)
    assert "mult" not in _row(example)
    _brochure()
    row = _row(example)
    assert row["mult"] == "數A:10; APCS實作:5" and "second" not in row
    assert row["now"] == source["now"] and row["missing"] == ["stages"]
    source["now"]["stages"] = []
    source["missing"] = []
    assert "mult" not in _row(example)


@pytest.mark.parametrize("bad", [
    {"year": 115}, {"school": "測試科技大學"}, {"name": "資訊工程學系(乙組)"}, {"mult": 5},
])
def test_mismatched_brochure_rejected(example, bad):
    source = example[0]["departments"]["007012"]
    source["now"]["stages"] = None
    source["missing"].append("stages")
    _brochure(**bad)
    with pytest.raises(ValueError, match="完整分則"):
        _row(example)


def test_id_and_history_are_independent_and_gone_can_reuse_code(example):
    data, model, placement = example
    expected = [{"code": "007022", "name": "資訊工程學系（甲組）", "page": "007022-115"}]
    row = _row(example)
    assert row["id"] == "007022-115" and row["history"] == expected
    assert build_criteria(model, placement)["gone"][0]["page"] == "007012"
    prediction = placement["departments"]["007012"]
    del prediction["page"]
    assert _row(example)["id"] == "116-007012" and _row(example)["history"] == expected
    placement["departments"] = {"115:007012": {**prediction, "setting_year": 115}}
    assert _row(example)["id"] is None and _row(example)["history"] == expected
    assert load_year_changes(116) == data


@pytest.mark.parametrize("bad", [{"name": "資訊工程學系(乙組)"}, {"school": "另一所大學"}, {"setting_year": 115}])
def test_stale_or_mismatched_forecast_has_no_id(example, bad):
    example[2]["departments"]["007012"].update(bad)
    assert _row(example)["id"] is None


def test_uncertain_links_are_omitted_not_guessed(example):
    data, model, placement = example
    model["depts"]["duplicate"] = deepcopy(model["depts"]["007022-115"])
    assert _row(example)["history"] == []
    del model["depts"]["duplicate"]
    model["depts"]["007022-115"]["school"] = "另一所大學"
    assert _row(example)["history"] == []
    model["depts"]["007012"]["years"].clear()
    assert build_criteria(model, placement)["gone"] == [dict(data["gone"]["007012"], code="007012", page=None)]


def test_nulls_missing_fields_and_explicit_no_order_are_preserved(example):
    row = example[0]["departments"]["007012"]
    row.update(was=None, flags=[], missing=["quota", "check", "stages", "order"])
    row["now"] = dict.fromkeys(row["missing"])
    result = _row(example)
    assert result["now"] == row["now"] and result["was"] is None
    row["now"]["order"] = []
    row["missing"].remove("order")
    del row["was"], row["flags"]
    result = _row(example)
    assert result["now"]["order"] == [] and "was" not in result and "flags" not in result
    row["now"]["order"] = ["國+英", "國"]
    assert _row(example)["now"]["order"] == ["國+英", "國"]


def test_confirmed_rename_uses_previous_name(example):
    row = example[0]["departments"]["007012"]
    row.update(status="renamed", was_name=row["name"], name="資訊科學系", source="https://school.example/notice")
    assert _row(example)["history"][0]["page"] == "007022-115"
    row["was_name"] = "其他學系"
    assert _row(example)["history"] == []


@pytest.mark.parametrize("change", [
    {"missing": []}, {"missing": ["order", "order"]}, {"name": ""}, {"school": " "}, {"status": "new"},
    {"previous": ["008012"]}, {"previous": ["007022", "007022"]}, {"previous": ["007012"]},
    {"status": "regrouped"}, {"flags": "名額增加"}, {"was": None}, {"notes": "不公開"},
])
def test_bad_row_rejected(example, change):
    data = example[0]
    data["departments"]["007012"].update(change)
    _save(data)
    with pytest.raises(ValueError):
        load_year_changes(116)


@pytest.mark.parametrize("change", [
    {"quota": True}, {"quota": 0}, {"check": 42}, {"stages": [[3, "數A"], [6, "國"]]},
    {"stages": [[3, "國+國"]]}, {"stages": [[False, "英"]]}, {"order": ["國+英", "其他"]},
])
def test_bad_settings_rejected(example, change):
    data = example[0]
    row = data["departments"]["007012"]
    row["now"].update(change)
    row["missing"] = [k for k, v in row["now"].items() if v is None]
    _save(data)
    with pytest.raises(ValueError):
        load_year_changes(116)


@pytest.mark.parametrize("change", [{"year": 115}, {"previous_year": 114}, {"departments": {}}, {"gone": []}])
def test_wrong_year_or_empty_list_rejected(example, change):
    _save(example[0] | change)
    with pytest.raises(ValueError):
        load_year_changes(116)


def test_duplicate_keys_and_invalid_code_rejected(example):
    data = example[0]
    path = _save(data)
    path.write_text(path.read_text(encoding="utf-8").replace('"007012":', '"007012": {}, "007012":', 1),
                    encoding="utf-8")
    with pytest.raises(ValueError, match="重複"):
        load_year_changes(116)
    data["departments"]["7012"] = data["departments"].pop("007012")
    _save(data)
    with pytest.raises(ValueError):
        load_year_changes(116)
