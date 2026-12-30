"""公開文章只按當年的校系、名額、比序和門檻補件。"""

import sys
from copy import deepcopy
from pathlib import Path
from urllib.parse import urlsplit

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "tools"))
import web_reports as web
from catalog import year_panel
from common import DATA, read_csv
from standards import get_orders


def department(year, code):
    office, = [r for r in read_csv(DATA / f"official/{year}.csv") if r["code"] == code]
    return year_panel(office, get_orders(year), {})


def merge(year, p, rows):
    dept = {"school": "測試大學", "name": p["name"], "years": {year: p}}
    return web.merge({"depts": {"a": dept}}, rows)


def test_web_guide_identity_and_order():
    for (year, code), (r, order) in web.article_orders().items():
        p = department(year, code)
        assert (p["name"], p["quota"], p["over"]) == (r["name"], int(r["quota"]), True)
        if r["guide"]:
            assert urlsplit(r["source"]).hostname == ("www.scribd.com" if year == 113 else "drive.google.com")
            head, *rest = r["guide"].split(".")
            first = {"Ra": ["英", "數A", "自"], "Va": ["國", "英", "數A", "自"]}[head]
            assert order == [first] + [[x] for x in rest]
        if p["order_known"]:
            assert p["over_order"] == order


@pytest.mark.parametrize("year,code,expected", [
    (111, "011352", (["國", "英", "數A", "自"], 55)),
    (112, "032162", (["國", "英", "社"], 37)),
    (112, "006302", (["國", "英", "數B", "社"], 51)),
])
def test_documented_threshold_is_separate_from_ratios(year, code, expected):
    p = department(year, code)
    ratios = deepcopy(p["stages"])
    rows = [r for r in web.load() if (r["year"], r["code"]) == (year, code)]
    merge(year, p, rows)
    assert [s for s in p["stages"] if s["stage"] == "ratio"] == ratios
    assert expected in [(s["subj"], s["value"]) for s in p["stages"] if s["label"] == "web"]


def test_only_usable_claims_may_add_a_missing_order():
    p = department(112, "013012")
    # 固定模擬未收錄分則的狀態，日後官表補件也應能重跑。
    p.update(order_known=False, over_order=[])
    rows = [r for r in web.load() if (r["year"], r["code"]) == (112, "013012")]
    before = deepcopy(p)
    assert merge(112, p, [dict(rows[0], value=16)])[0][5].startswith("超出可行範圍")
    assert p == before
    assert [item[5] for item in merge(112, p, rows)] == ["new", "new"]
    assert [(s["step"], s["subj"], s["value"]) for s in p["stages"] if s["label"] == "web"] == [
        (2, ["數A"], 15), (3, ["自"], 15)
    ]
    assert p["order_url"].endswith("#page=47")
    assert p["n_reports"] == before["n_reports"]


def test_wrong_program_and_prior_document_are_never_replaced():
    evidence = web.article_orders()[113, "003442"]
    p = department(113, "003442")
    p.update(order_known=False, over_order=[])
    for changes in ({"quota": 1}, {"name": "獸醫學系公費組"}, {"order_known": True, "over_order": []}):
        sample = p | changes
        assert web.with_order(sample, evidence) is sample


def test_conflicting_comments_do_not_supply_english():
    p = department(112, "026012")
    rows = [r for r in web.load() if (r["year"], r["code"]) == (112, "026012")]
    decisions = {item[3]: item[5] for item in merge(112, p, rows)}
    assert decisions["英"] == "不同文章說法不一"
    assert not any(s["label"] == "web" and s["subj"] == ["英"] for s in p["stages"])


def test_changing_kind_cannot_count_the_same_link_twice(tmp_path):
    line = "112,006302,國+英+數B+社,51,本人,https://www.dcard.tw/f/freshman/p/254800994/b/61\n"
    path = tmp_path / "test.csv"
    path.write_text(",".join(web.FIELDS) + "\n" + line + line.replace("本人", "留言"), encoding="utf-8")
    with pytest.raises(ValueError, match="重複"):
        web.load(path)
