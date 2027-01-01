"""今年與去年校系分則的比對。新設和改名要有核定依據，缺的欄位不能補推測值。"""
import json
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "tools"))

import year_changes as yc  # noqa: E402


def load(name):
    return json.loads((ROOT / f"data/placement/{name}_116.json").read_text(encoding="utf-8"))


@pytest.fixture(scope="module")
def built():
    return yc.build(116)


@pytest.fixture(scope="module")
def result(built):
    return built[0]


@pytest.fixture(scope="module")
def programs(built):
    return built[1]


def test_saved_files_match_the_sources(built):
    for name, content in zip(("changes", "programs"), built):
        assert load(name) == json.loads(json.dumps(content)), name


def test_every_116_code_is_listed_once_and_gaps_are_marked(result):
    assert result["departments"].keys() == load("second_stage")["departments"].keys()
    full = load("brochure")["departments"]
    for code, row in result["departments"].items():
        for field in ("quota", "check", "stages", "order"):
            assert (row["now"][field] is None) == (field in row["missing"]), code
        # 有 APCS 或術科倍率的，不能只列學測那幾關讓人以為已經列全
        assert row["missing"] == (["stages"] if "APCS" in full[code]["mult"] or "術科" in full[code]["mult"] else []), code


def test_multiplier_changes_agree_with_the_prediction_file(result):
    """預測檔另外算過倍率與科目的變動，兩邊只能差在去年官表關卡不完整的校系。"""
    forecast = json.loads((ROOT / "data/placement/116.json").read_text(encoding="utf-8"))["departments"]
    theirs = {c for c, r in forecast.items() if r.get("changed") and ":" not in c}
    ours = {c for c, r in result["departments"].items() if c in forecast and r["status"] in ("same", "renamed")
            and any(f.startswith(("倍率", "篩選")) for f in r.get("flags", []))}
    assert ours <= theirs
    assert all(result["departments"][c]["was"].get("incomplete") for c in theirs - ours)


def test_codes_are_never_used_to_match_across_years(result):
    rows = result["departments"]
    # 006422 去年是資科系跨領域組，今年是資工系，改名要接到 006412，不是同一個代碼
    assert (rows["006422"]["status"], rows["006422"]["previous"]) == ("renamed", ["006412"])
    assert rows["006432"]["previous"] == ["006422"] and rows["006432"]["was_name"] == "資訊科學系(跨領域組)"
    assert all(uid[:3] == code[:3] for code, r in rows.items() for uid in r["previous"])


def test_previous_rows_are_used_consistently(result):
    rows = result["departments"].values()
    assert {r["status"] for r in rows} == {"same", "renamed", "regrouped", "added", "unseen"}
    for r in rows:
        assert ("flags" in r) == ("was" in r)
        assert bool(r["previous"]) == (r["status"] in ("same", "renamed", "regrouped"))
        assert ("was_name" in r) == ("source" in r) == (r["status"] == "renamed")
        if r["status"] not in ("same", "renamed"):
            assert "was" not in r
    used = {uid for r in rows for uid in r["previous"]}
    assert not used & result["gone"].keys()
    single = [uid for r in rows if r["status"] in ("same", "renamed") for uid in r["previous"]]
    assert len(single) == len(set(single))


def test_new_programs_need_an_official_record(result, programs):
    rows = result["departments"]
    for code, item in programs["departments"].items():
        assert not (item["kind"] == "新設" and rows[code]["previous"])
        assert item["kind"] in ("新設", "更名", "整併更名", "整併")
    assert programs["departments"]["152072"]["kind"] == "新設"
    # 成大醫學系公費是新的招生組，核定表沒有，不能寫成新設
    assert rows["004692"]["status"] == "unseen" and "004692" not in programs["departments"]
    assert programs["gone"].keys() <= result["gone"].keys()
    assert programs["source"].startswith("https://ws.moe.edu.tw/")


@pytest.mark.parametrize("name, expected", [
    ("音樂學系(單簧管(豎笛))", "音樂學系"),
    ("資訊工程學系智慧系統與機器人組", "資訊工程學系"),
    ("半導體應用學士學位學程IC製程組", "半導體應用學士學位學程"),
    ("藝術與創意設計學系（公費生）", "藝術與創意設計學系"),
    ("材質創作與設計系", "材質創作與設計系"),
])
def test_base_name(name, expected):
    assert yc.base(name) == expected


def row(**kw):
    return {"quota": 10, "check": "英:前標", "stages": [(3.0, "英")], "incomplete": False, "order": None, **kw}


def test_differences_skip_what_is_unknown():
    assert yc.differences(row(), row()) == []
    assert yc.differences(row(), row(quota=None, check=None, stages=None)) == []
    assert yc.differences(row(), row(stages=None)) == []
    assert yc.differences(row(), row(quota=12, check="英:頂標", stages=[(5.0, "英")])) == [
        "名額增加", "檢定標準變更", "篩選倍率調整"]
    # 其中一年沒收集到超篩順序時，不能寫成新增或取消
    assert yc.differences(row(order=[frozenset("英")]), row()) == []
    assert yc.differences(row(order=[frozenset("英")]), row(order=[frozenset("國")])) == ["超篩科目變更"]
