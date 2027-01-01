"""落點分析：累計表、關卡還原、不偷看答案、機率合併、輸出檔。都不需要重新訓練模型。"""
import json
import sys
from dataclasses import replace
from pathlib import Path

import pytest

np = pytest.importorskip("numpy")
ROOT = Path(__file__).resolve().parent.parent
sys.path[:0] = [str(ROOT / "tools/placement"), str(ROOT / "tools")]

import brochure  # noqa: E402
import ceec  # noqa: E402
import model  # noqa: E402
import panel  # noqa: E402
import predict  # noqa: E402
from standards import CEEC  # noqa: E402


@pytest.fixture(scope="module")
def depts():
    return panel.load()


@pytest.fixture(scope="module")
def forecast():
    return json.loads((ROOT / "data/placement/116.json").read_text(encoding="utf-8"))


def test_cumulative_tables_are_complete_and_consistent():
    for year in range(111, 116):
        tables = [k for k in ceec._load() if k[0] == year]
        assert len(tables) == 56
        for k in tables:
            t = ceec._load()[k]
            assert t.top == 15 * (k[1].count("+") + 1)
            assert all(t.above[g] - t.above[g + 1] == t.count[g] for g in range(t.top + 1))


def test_official_benchmarks_can_be_recomputed_from_counts():
    for year in range(111, 116):
        for i, s in enumerate(("國", "英", "數A", "數B", "社", "自")):
            assert ceec.benchmark(year, s) == CEEC[year][1][i]


def test_numbers_match_published_examples():
    # 大考中心 114 年統計說明會表 8
    assert ceec.table(114, "國").count[15] == 2738
    assert ceec.table(114, "自").count[10] == 7764
    # 大學問兩篇換算教學引用的累計人數與結論
    social = "國+英+數B+社"
    assert ceec.table(115, social).above[30] == 59271
    assert ceec.table(112, social).above[44] == 18661
    assert ceec.convert(social, 30, 115, 114) == 29
    assert ceec.convert(social, 44, 112, 111) == 46


@pytest.mark.parametrize("mult, steps, expected", [
    # 單科倍率相同就加總；「組合」的科目由結果欄對回
    ("國:3; 英:3; 社:4; 組合:5", "國+英+數B+社=54; 社=14; 國+英=28",
     [("國+英+數B+社", 5, 54), ("社", 4, 14), ("國+英", 3, 28)]),
    # 官表「--」：這關沒有篩到人
    ("國:4; 英:3; 社:5", "國=9; 英=7", [("社", 5, None), ("國", 4, 9), ("英", 3, 7)]),
    # 組合與單科加總剛好同科目，倍率大的在前
    ("國:5; 英:5; 數A:5; 社:5; 組合:8", "國+英+數A+社=46; 國+英+數A+社=47",
     [("國+英+數A+社", 8, 46), ("國+英+數A+社", 5, 47)]),
])
def test_stage_recovery(mult, steps, expected):
    found, ok = panel.stages(mult, steps)
    assert ok
    assert [(panel._key(s), m, v) for m, s, v in found] == expected


def test_unknown_combination_is_reported():
    assert panel.stages("英:3; 組合:5", "英=9")[1] is False


def test_history_cannot_see_the_answer(depts):
    """把目標年度與之後的門檻全部改掉，特徵必須一模一樣。"""
    year = 114
    poisoned = [replace(d, stages=[replace(s, grade=1.0) for s in d.stages]) if d.year >= year else d
                for d in depts]
    clean = model.dataset(depts, year, targets=False)[:400]
    dirty = model.dataset(poisoned, year, targets=False)[:400]
    assert len(clean) == 400
    for a, b in zip(clean, dirty):
        assert a[0].code == b[0].code
        np.testing.assert_array_equal(a[2], b[2])
        assert a[3] == b[3]


def test_combining_stages():
    assert model.combine([0.8]) == pytest.approx(0.8, abs=1e-3)
    both = model.combine([0.8, 0.7])
    assert 0.8 * 0.7 < both < 0.7            # 誤差同向，比各自獨立高，但不會超過最難的一關
    assert model.combine([0.8, 0.7], rho=0) == pytest.approx(0.56, abs=1e-6)


def test_forecast_file(forecast):
    assert (forecast["year"], forecast["table_year"], forecast["setting_year"]) == (116, 115, 116)
    assert len(forecast["departments"]) > 2000
    for d in forecast["departments"].values():
        assert d["stages"]
        for s in d["stages"]:
            p = s["pass"]
            assert all(0 <= a <= b <= 1 for a, b in zip(p, p[1:] + [1]))
            assert s["low"] <= s["mid"] <= s["high"]
            assert predict.through(s, 0) <= predict.through(s, s["mid"]) and predict.through(s, s["mid"]) >= 0.49


ROW = ('<table class=deps-table><thead><tr><th rowspan=2>測試大學</th><th>招收<br>人數</th></tr><tr><th>國</th><th>英'
       '</th><th>數A</th><th>數B</th><th>社</th><th>自</th><th>英聽</th><th>相加項</th></tr></thead><tbody>'
       '<tr data-code-s=1 data-code-w=1><td><a href=https://x/116_{code}.htm class=id-link>{code}</a>、'
       '<a href=/x class=name-link>甲&amp;乙學系</a></td><td>12</td>{cells}<td>B</td><td>{combo}</td></tr></tbody></table>')


def _page(combo, code="999012"):
    cells = "".join(f"<td class=data-cell> <div><div>{t}</div><div>{m}</div></div></td>"
                    for t, m in (("前", "3"), ("--", "3"), ("均", "--"), ("--", "--"), ("--", "4.5"), ("--", "--")))
    return ROW.format(code=code, cells=cells, combo=combo)


def test_brochure_page_is_parsed():
    r, = brochure.parse(_page("5 (國英數A自)"), 116, "999")
    assert (r["school"], r["code"], r["name"], r["quota"]) == ("測試大學", "999012", "甲&乙學系", 12)
    assert r["check"] == "國:前標; 數A:均標; 英聽:B"
    assert r["mult"] == "國:3; 英:3; 社:4.5; 國+英+數A+自:5"
    assert brochure.stages(r["mult"]) == [(5, "國+英+數A+自"), (4.5, "社"), (3, "國+英")]


@pytest.mark.parametrize("page", [_page("5 (國英體)"), _page("--", code="998012")])
def test_unexpected_brochure_content_stops(page):
    with pytest.raises(ValueError):
        list(brochure.parse(page, 116, "999"))


def test_forecast_uses_this_years_brochure(forecast, depts):
    now = {d.code: d for d in brochure.load(116)}
    last = {d.uid: d for d in depts if d.year == 115}
    assert len(now) > 2000
    fresh = {k: v for k, v in forecast["departments"].items() if ":" not in k}
    assert fresh.keys() == now.keys()
    for k, v in fresh.items():
        assert [(s["subjects"], s["mult"]) for s in v["stages"]] == [(s.subjects, s.mult) for s in now[k].stages]
        assert v["quota"] == now[k].quota and "setting_year" not in v
        assert ("page" in v) != ("new" in v)
        if "page" in v:                        # 代碼每年重編，連到的必須是同校同名的系
            assert last[v["page"]].key == now[k].key
    for k, v in forecast["departments"].items():
        if ":" in k:
            assert v["setting_year"] == 115 and k == "115:" + v["page"]


def test_officially_renamed_departments_keep_their_history(forecast, depts):
    """24 個核定更名的校系接上舊系名的歷年門檻，其他校系的特徵一個都不能變。"""
    rows = json.loads((ROOT / "data/placement/changes_116.json").read_text(encoding="utf-8"))["departments"]
    linked = {k: v["former"] for k, v in forecast["departments"].items() if "former" in v}
    assert len(linked) == 24
    for k, former in linked.items():
        assert rows[k]["status"] == "renamed" and rows[k]["previous"] == [former["page"]]
        assert panel.identity(rows[k]["was_name"]) == panel.identity(former["name"])
        assert forecast["departments"][k]["new"]      # 115 年沒有同名校系，page 仍然不給
    # 沒接上的更名校系只剩來源未列的兩個 APCS 組，它們沿用 115 年的舊系名
    assert {k for k, r in rows.items() if r["status"] == "renamed"} - linked.keys() == {"006442", "035152"}
    cs = forecast["departments"]["006422"]
    assert [s["years"] for s in cs["stages"]] == [5, 5]
    now, extra, _ = predict.settings(116, depts)
    plain = {d.uid: d for d in brochure.load(116)}
    past = {d.key for d in depts if d.year == 115}
    for d in now:
        if "former" in extra[d.uid]:
            assert d.key in past and d.name == plain[d.uid].name and d.key != plain[d.uid].key
            assert replace(d, key=plain[d.uid].key) == plain[d.uid]
        elif d.uid in plain:
            assert d == plain[d.uid]


@pytest.mark.parametrize("change", [
    {"previous": ["006422"]},                          # 同碼的另一個組
    {"previous": ["006412", "006422"]},                # 不是一對一
    {"previous": ["999999"]}, {"was_name": "資訊工程學系"}, {"name": "資訊管理學系"},
])
def test_unverified_rename_stops(depts, monkeypatch, tmp_path, change):
    rows = json.loads((ROOT / "data/placement/changes_116.json").read_text(encoding="utf-8"))["departments"]
    now, last = brochure.load(116), [d for d in depts if d.year == 115]
    monkeypatch.setattr(predict, "OUT", tmp_path)
    assert predict.renamed(116, now, last) == {}       # 沒有對照檔就不接，也不猜
    (tmp_path / "changes_116.json").write_text(json.dumps(
        {"departments": {"006422": rows["006422"] | change}}), encoding="utf-8")
    with pytest.raises(ValueError, match="006422"):
        predict.renamed(116, now, last)


def test_chance_rises_with_scores_and_needs_every_subject(forecast):
    ee = forecast["departments"]["001572"]   # 臺大電機：英＋數A＋自
    top = predict.chance(ee, {"英": 15, "數A": 15, "自": 15})
    edge = predict.chance(ee, {"英": 15, "數A": 14, "自": 15})
    low = predict.chance(ee, {"英": 13, "數A": 13, "自": 13})
    assert top > 0.9 and top > edge > low and low < 0.1
    assert predict.chance(ee, {"英": 15, "數A": 15}) is None


def test_model_beats_last_year_in_every_test_year():
    report = json.loads((ROOT / "data/placement/backtest.json").read_text(encoding="utf-8"))
    for year in ("113", "114", "115"):
        e = report["stages"][year]
        assert e["D"]["mae"] < e["A"]["mae"] and e["D"]["off4"] < e["A"]["off4"]
        s = report["students"][year]
        assert s["brier"]["D"] < min(s["brier"]["A"], s["brier"]["B"])
        assert s["false_same_n"]["D"] < s["false_same_n"]["A"]
