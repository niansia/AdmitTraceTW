"""二階日程匯入及 116 學年度校系資料，不需連網或建置網站。"""

import json
import sys
from datetime import date
from pathlib import Path
from urllib.parse import urlsplit

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "tools"))
from common import DATA
from plan_import import prepare


@pytest.fixture
def inputs(monkeypatch):
    """合成兩張完整清冊，另為第一個校系提供 University TW 和校方資料。"""
    example = {
        "school": "臺灣測試大學", "name": "資訊學系（甲組）",
        "dates": ["2027-05-15"], "fee": 900, "deadline": "2027-05-05",
    }
    nk = {
        f"{i:06d}": {**example, "announce": "2027-05-27", "url": "https://school.example/"}
        for i in range(1001, 3241)
    }
    files = {
        "nk": nk,
        "royal": {code: {**example, "url": "https://royal.example/"} for code in nk},
        "uni": {"001001": {**example, "school": "台灣測試大學", "name": "資訊學系 (甲組)"}},
        "official": {"001001": {**example, "result": "2027-05-27", "url": "https://uni.example/"}},
        "bulletin": {}, "limits": {}, "exclusive": [], "special": {},
    }
    folder = Path("synthetic-plan")
    original = Path.read_text

    def read(path, *args, **kwargs):
        if path.parent == folder:
            return json.dumps(files[path.stem], ensure_ascii=False)
        return original(path, *args, **kwargs)

    monkeypatch.setattr(Path, "read_text", read)
    return folder, files


@pytest.mark.parametrize("source, field, bad", [
    ("royal", "school", "另一所大學"),
    ("royal", "name", "資訊學系（乙組）"),
    ("royal", "dates", ["2027-05-15", "2027-05-16"]),
    ("royal", "fee", 0),
    ("royal", "deadline", "2027-05-04"),
    ("uni", "dates", []),
    ("uni", "name", "資訊學系（乙組）"),
    ("official", "school", "另一所大學"),
    ("official", "dates", []),
    ("official", "fee", 0),
    ("official", "deadline", "2027-05-04"),
    ("official", "result", "2027-05-28"),
])
def test_prepare_rejects_conflicting_values(inputs, source, field, bad):
    folder, files = inputs
    files[source]["001001"][field] = bad
    with pytest.raises(ValueError, match="001001"):
        prepare(folder)


@pytest.mark.parametrize("source", ["official", "bulletin"])
def test_prepare_checks_both_school_sources_even_when_codes_overlap(inputs, source):
    folder, files = inputs
    files["bulletin"]["001001"] = {**files["official"]["001001"], "url": "https://bulletin.example/"}
    files[source]["001001"]["fee"] = 1000
    with pytest.raises(ValueError, match="001001"):
        prepare(folder)


def test_missing_value_in_another_source_cannot_hide_fee_conflict(inputs):
    folder, files = inputs
    files["bulletin"]["001001"] = {**files["official"]["001001"], "fee": None}
    files["official"]["001001"]["fee"] = 1000
    with pytest.raises(ValueError, match="001001"):
        prepare(folder)


def test_prepare_rejects_replaced_code_even_when_count_matches(inputs):
    folder, files = inputs
    table = files["royal"]
    table["999999"] = table.pop("001001")
    with pytest.raises(ValueError, match="2240"):
        prepare(folder)


def test_prepare_distinguishes_missing_evidence_from_confirmed_values(inputs):
    folder, files = inputs
    files["official"]["001001"]["deadline"] = None
    data = json.loads(prepare(folder))
    verified = data["departments"]["001001"]
    assert verified["uni"] and verified["result"] == "2027-05-27"
    assert verified["deadline"] == "2027-05-05"
    assert set(verified["verified"]) == {"dates", "fee", "result"}
    assert "result" not in data["departments"]["001002"]


@pytest.fixture(scope="module")
def plan():
    return json.loads((DATA / "placement/second_stage_116.json").read_text(encoding="utf-8"))


def test_plan_has_all_schools_and_valid_evidence(plan):
    rows = plan["departments"]
    assert plan["year"] == 116 and len(rows) == 2240
    assert len(plan["limits"]) == 64
    assert set(plan["limits"]) == {code[:3] for code in rows}
    for code, row in rows.items():
        assert len(code) == 6 and code.isdecimal()
        assert row["school"] and row["name"]
        assert type(row["fee"]) is int and row["fee"] >= 0
        assert row["dates"] == sorted(set(row["dates"]))
        assert row["deadline"] in {"2027-05-03", "2027-05-04", "2027-05-05"}
        for day in row["dates"]:
            assert date.fromisoformat(day).year == 2027 and day > row["deadline"]
        assert len(set(row["refs"])) >= 2
        assert all(0 <= i < len(plan["sources"]) for i in row["refs"])
        assert ("result" in row) == ("result" in row.get("verified", []))


def test_school_limits_and_special_restrictions(plan):
    rows = plan["departments"]
    assert all(1 <= limit <= 6 for limit in plan["limits"].values())
    assert plan["limits"]["046"] == 2
    assert len(plan["exclusive"]) == 120
    assert ["046012", "046022"] in plan["exclusive"]
    for group in plan["exclusive"]:
        assert len(group) == len(set(group)) >= 2
        assert set(group) <= rows.keys()
        assert len({code[:3] for code in group}) == 1
    assert set(plan["special"]) == {"020592", "026292", "099292"}
    for code, restriction in plan["special"].items():
        assert code in rows and "衛福部" in restriction and "審定" in restriction


def test_zero_fee_and_no_exam_are_separate(plan):
    rows = plan["departments"]
    assert sum(row["fee"] == 0 for row in rows.values()) == 19
    assert sum(not row["dates"] for row in rows.values()) == 336
    assert rows["007252"]["fee"] == 0
    assert rows["008312"]["dates"] == [] and rows["008312"]["fee"] == 750


def test_ming_chuan_matches_published_schedule(plan):
    row = plan["departments"]["046012"]
    assert row["school"] == "銘傳大學"
    assert row["name"] == "企業管理學系品牌行銷組（臺北校區）"
    assert row["dates"] == ["2027-05-15", "2027-05-16", "2027-05-17"]
    assert row["fee"] == 900 and row["deadline"] == "2027-05-05"
    assert row["uni"] and {"dates", "fee", "deadline"} <= set(row["verified"])
    assert "admission.wp.mcu.edu.tw" in {urlsplit(plan["sources"][i]).hostname for i in row["refs"]}
