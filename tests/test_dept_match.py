"""校系跨年度、同名與分組歧義，不得靠分數或表列順序選一筆。"""

import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "tools"))
import dept_match
from dept_match import DeptMatcher


def row(code, name, steps="", school="國立臺灣大學", year=115):
    return {"year": year, "school": school, "code": code, "name": name, "steps": steps}


@pytest.fixture
def matcher():
    return DeptMatcher(
        115,
        [
            row("001582", "資訊工程學系", "英+自=24; 數A=13"),
            row("001592", "資訊工程學系(APCS組)", "APCS實作=4; 數A=11"),
            row("001602", "法律學系法學組", "國+英=30"),
            row("001612", "法律學系司法組", "國+英=30"),
            row("001192", "經濟學系A組", "數A=12; 自=13"),
            row("001202", "經濟學系B組", "英=13; 數A=14"),
            row("001222", "資訊工程學系", year=114),
            row("001242", "醫學系"),
            row("001252", "醫學系(公費生)"),
            row("002012", "資訊工程學系", school="國立臺灣師範大學"),
            row("013002", "電機工程學系乙組(電機工程組)", school="國立陽明交通大學"),
            row("013012", "電機工程學系丙組(醫學電資組)", school="國立陽明交通大學"),
        ],
    )


@pytest.mark.parametrize(
    "school,dept,expected",
    [
        ("（001）國立台灣大學", "資訊工程學系", "001582"),
        ("臺大", "資工系", "001582"),
        ("台灣大學", "資工（apcs組）", "001592"),
        ("台師大", "資訊工程", "002012"),
        ("陽明交大", "電機乙", "013002"),
        ("交大", "電機工程系（丙組）", "013012"),
        ("台大", "經濟 ｂ組", "001202"),
        ("台大", "法律系司法組", "001612"),
        ("台大", "公費醫", "001252"),
        ("台大", "醫學系", "001242"),
        ("臺大", "001582", "001582"),
        ("台大", "002012", ""),
        ("台大", "001222", ""),
        ("(002)國立台灣大學", "資訊工程學系", ""),
        ("清大", "資工", ""),
        ("臺大", "資訊", ""),
        ("臺大", "法律甲", ""),
        ("臺大", "經濟A/B", ""),
        ("", "資工", ""),
        ("臺大", "", ""),
    ],
)
def test_school_and_group_identity(matcher, school, dept, expected):
    assert matcher.match(school, dept, "")[0] == expected


def test_unique_subject_set_only_for_multiplier_columns(matcher):
    assert matcher.match("台大", "法律", "國英")[0] == ""
    assert matcher.match("台大", "經濟", "英文+數學Ａ")[0] == "001202"
    assert matcher.match("台大", "經濟", "英數")[0] == ""
    assert matcher.match("台大", "經濟", "英數Ａ自")[0] == ""
    m = DeptMatcher(
        112,
        [row("001192", "經濟學系A組", "數A=14", year=112), row("001202", "經濟學系B組", "數B=12", year=112)],
    )
    assert m.match("臺大", "經濟", "數B")[0] == ""


def test_duplicate_code_variants_and_duplicate_name():
    a = row("001012", "音樂學系(聲樂)")
    b = row("001012", "音樂學系(鋼琴)")
    c = row("001022", "音樂學系(聲樂)")
    assert DeptMatcher(115, [a, b]).match("台大", "音樂學系(鋼琴)")[0] == "001012"
    for rows in ([a, c], [c, a]):
        assert DeptMatcher(115, rows).match("台大", "音樂學系(聲樂)")[0] == ""


def test_same_school_campus_and_missing_group():
    a = row("001012", "資訊工程學系(臺北校區)")
    b = row("001022", "資訊工程學系(桃園校區)")
    assert DeptMatcher(115, [a, b]).match("台大", "資工")[0] == ""
    assert DeptMatcher(115, [a, b]).match("台大", "資訊工程學系（台北校區）")[0] == "001012"
    assert DeptMatcher(115, [row("001012", "資訊工程學系(APCS組)")]).match("台大", "資工")[0] == ""


def test_incomplete_or_non_gsat_group_cannot_be_eliminated():
    for unknown in ("", "無", "數=13", "APCS實作=4"):
        m = DeptMatcher(115, [row("001192", "經濟學系A組", "數A=14"), row("001202", "經濟學系B組", unknown)])
        assert m.match("臺大", "經濟", "數A")[0] == ""


def test_campus_suffix_may_include_eligibility():
    m = DeptMatcher(
        115,
        [
            row("001012", "資訊工程學系(桃園校區)"),
            row("001022", "資訊工程學系(青年儲蓄帳戶組-桃園校區)"),
        ],
    )
    assert m.match("臺大", "資工")[0] == "001012"
    assert m.match("臺大", "資訊工程（桃園校區）")[0] == "001012"
    assert m.match("臺大", "資訊工程學系（青年儲蓄帳戶組-桃園校區）")[0] == "001022"


@pytest.mark.parametrize("special", ["公費生", "APCS組", "資安組", "普渡雙聯組", "飛鳶組"])
def test_special_track_must_be_named(special):
    m = DeptMatcher(
        115,
        [row("001012", "資訊工程學系乙組", "數B=12"), row("001022", f"資訊工程學系({special})", "數A=14")],
    )
    assert m.match("台大", "資工", "數A")[0] == ""
    assert m.match("台大", f"資工{special}", "數A")[0] == "001022"


def test_gender_must_be_explicit_and_offered():
    m = DeptMatcher(115, [dict(row("001082", "戲劇學系"), gender=g) for g in "男女"])
    assert m.match("台大", "戲劇學系（女）")[0] == "001082"
    assert m.match_gender("戲劇學系（女") == "女"
    assert m.match_gender("戲劇學系 男") == "男"
    for unknown in ("戲劇學系", "戲劇學系男女", "戲劇學系（女）男"):
        assert m.match_gender(unknown) == ""
    m = DeptMatcher(115, [dict(row("001082", "戲劇學系"), gender="男")])
    assert m.match("台大", "戲劇學系（女）")[0] == ""


def test_whitelisted_variants_and_consistent_school_prefix(matcher):
    assert matcher.match("台大", "台大法律系司法組")[0] == "001612"
    assert matcher.match("台大", "臺師大資工")[0] == ""
    assert matcher.match("台大", "法律系司法組/法學組")[0] == ""
    assert "001612" in matcher.alternatives("台大", "法律系司法組/法學組")
    assert matcher.alternatives("跨校", "法律系三組") == []
    assert matcher.match("台大", "醫學系(自費)")[0] == "001242"
    assert matcher.match("台大", "醫學系(自費)(公費生)")[0] == ""
    m = DeptMatcher(
        115,
        [
            row("001012", "清華學院學士班甲組(不分系招生-創新設計)"),
            row("001022", "勞工關係學系"),
            row("001032", "中國文學系甲組(一般組)"),
            row("001042", "中國文學系乙組(華語文教學組)"),
        ],
    )
    assert m.match("台大", "清華學院學士班甲組(不分系招生–創新設計)")[0] == "001012"
    assert m.match("台大", "勞工關係")[0] == "001022"
    assert m.match("台大", "中文系一般組")[0] == "001032"
    assert m.match("台大", "中文系")[0] == ""


@pytest.mark.parametrize("year", range(111, 116))
def test_archived_official_names_resolve_to_their_own_year(year, monkeypatch, tmp_path):
    official = dept_match.read_csv(dept_match.DATA / f"official/{year}.csv")
    assert official
    monkeypatch.setattr(dept_match, "DATA", tmp_path)
    matcher = DeptMatcher(year, official)
    for r in official:
        assert matcher.match(r["school"], r["name"])[0] == r["code"], (year, r["name"])


@pytest.mark.parametrize("year", range(111, 116))
def test_manual_aliases_have_current_official_names(year):
    official = dept_match.read_csv(dept_match.DATA / f"official/{year}.csv")
    matcher = DeptMatcher(year, official)
    aliases = dept_match.read_csv(dept_match.DATA / "mappings/dept_aliases.csv")
    for alias in aliases:
        if alias["year"] == str(year):
            assert matcher.match(alias["school_raw"], alias["dept_raw"])[0] == alias["code"]
            assert matcher.match(alias["school_raw"], alias["official_name"])[0] == alias["code"]


def test_only_explicit_single_group_from_secondary_fields(matcher):
    assert matcher.match("台大", "法律學系", "司法組 國英數B社")[0] == "001612"
    assert matcher.match("台大", "法律學系", "司法組跟法學組 國英數B社")[0] == ""
    assert matcher.match("台大", "法律學系", "國英數B社", "司法組可能有過")[0] == ""
    assert matcher.match("台大", "法律學系法學組", "司法組 國英數B社")[0] == ""
    assert matcher.match("台大", "醫學系", "國英數A自（我是公費）")[0] == "001252"
    assert matcher.match("台大", "資工", "《APCS組》自")[0] == "001592"
    assert matcher.match("台大", "資工", "國英數A", "APCS 成績")[0] == ""
    assert matcher.match("某高中", "台大資工")[0] == "001582"
    assert matcher.match("台師大", "台大資工")[0] == ""
    assert matcher.match("台大", "經濟學系", "數A自社（經濟A組）")[0] == "001192"
    assert matcher.match("台大", "經濟學系", "國英", "超篩29（A組）")[0] == "001192"


def test_manual_code_must_be_valid_for_same_school_and_year(monkeypatch, tmp_path):
    monkeypatch.setattr(dept_match, "DATA", tmp_path)
    mappings = tmp_path / "mappings"
    mappings.mkdir()
    (mappings / "dept_aliases.csv").write_text(
        "year,school_raw,dept_raw,code\n"
        "115,臺大,資料研究,001012\n"
        "114,臺大,舊稱,001012\n"
        "*,臺大,過期,001022\n"
        "*,臺大,外校,002012\n"
        "*,臺大,數學系,001012\n"
        "*,臺大,重複,001012\n"
        "115,臺大,重複,001032\n",
        encoding="utf-8",
    )
    m = DeptMatcher(
        115,
        [
            row("001012", "統計學系"),
            row("001032", "數學系"),
            row("002012", "資訊工程學系", school="國立臺灣師範大學"),
        ],
    )
    assert m.match("台灣大學", "資料研究")[0] == "001012"
    for name in ("舊稱", "過期", "外校", "數學系", "重複"):
        assert m.match("台灣大學", name)[0] == ""
