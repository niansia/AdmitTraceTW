"""以合成資料驗證後續覆核不會灌票或補出不存在的分數。"""

import sys
from collections import defaultdict
from pathlib import Path
from urllib.parse import urlsplit

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "tools"))
import audit
import fourth_pass as fp
from common import DATA, read_csv
from standards import get_orders


def decision(**changes):
    return dict(codes="001012", own="", minimum="", outcome="", claims="", mode="normal",
                reason="核對原表", schools="") | changes


def office(code):
    return dict(year="114", code=code, school_code=code[:3], school="測試大學", name="測試學系",
                gender="無", status="ok", over="1", steps="國+英=23", check="", mult="國:3; 英:3")


def test_archive_order_matches_each_year_and_source():
    records = read_csv(DATA / "official/over_order/verified_archives.csv")
    keys = {(int(r["year"]), r["code"]) for r in records}
    assert len(keys) == len(records) > 0
    for year in {y for y, _ in keys}:
        known = {r["code"] for r in read_csv(DATA / f"official/{year}.csv")}
        orders = get_orders(year)
        for r in records:
            if int(r["year"]) != year:
                continue
            assert r["code"] in known
            assert orders[r["code"]] == [frozenset(t.split("+")) for t in r["subjects"].split(";")]
            url = urlsplit(r["source"])
            assert url.scheme == "https" and url.hostname and not url.hostname.endswith("cac.edu.tw")
    assert get_orders(114)["008282"] == [frozenset("國英"), frozenset("英")]
    assert get_orders(113)["008252"][0] == frozenset(["國", "英", "數B", "社"])


def test_claim_requires_exact_source_and_order_and_no_multiple_vote():
    d = decision(claims="英=11")
    order = [frozenset("國英"), frozenset("英")]
    assert fp.evidence(d, "第二項英文11", order, 0, 1).claims == [(frozenset("英"), 11, 2)]
    for source, subjects, n in [("英文12", order, 1), ("英文11", order[:1], 1), ("英文11", order, 2)]:
        with pytest.raises(ValueError):
            fp.evidence(d, source, subjects, 0, n)
    scoped = d | {"claims": "英=11|"}
    assert fp.evidence(scoped, "英文11", order, 0, 2).claims == [(frozenset("英"), 11, 2)]
    assert not fp.evidence(scoped, "英文11", None, 1, 2).claims
    with pytest.raises(ValueError):
        fp.evidence(d | {"claims": "英=11|英=11"}, "英文11", order, 0, 2)


@pytest.mark.parametrize("own,outcome,ok", [
    ("國=12", "過", True), ("國=7", "過", False), ("國=7", "沒過", True),
    ("國=16", "沒過", False), ("自=14", "過", False),
])
def test_partial_never_infers_a_score_or_a_cutoff(own, outcome, ok):
    off = office("001012")
    e = fp.evidence(decision(own=own, outcome=outcome), own, None, 0, 1)
    trial = audit.audit_one({}, off, revision=e)
    if not ok:
        with pytest.raises(ValueError):
            fp.partial(trial, off)
        return
    fp.partial(trial, off)
    assert trial["status"] == "accepted" and trial["own"] == e.own
    assert not trial["claims"] and not trial["bounds"] and trial["dist"] is None


def test_multiple_results_each_checked_against_the_correct_school_and_row():
    a = dict(code="", status="review", school="甲大、乙大", dept="兩系", kind="", subjects="國英",
             score="國12英12", comment="")
    r = dict(a, year=114, row=12)
    d = decision(codes="001012|002022", schools="甲大|乙大", own="國=12;英=12", outcome="過|沒過")
    official = {"001012": [office("001012")], "002022": [office("002022") | {"steps": "國+英=25"}]}
    groups = defaultdict(list)
    params = (None, official, {}, {}, groups, {}, audit.audit_one, {"甲大": "001", "乙大": "002"}.get)
    for change in ({"schools": "乙大|甲大"}, {"codes": "001012|001012"}, {"outcome": "過"}):
        with pytest.raises(ValueError):
            fp.apply((d | change, a.copy()), r, a, *params)
        assert not groups
    with pytest.raises(ValueError):
        fp.apply((d, a | {"score": "不同原文"}), r, a, *params)
    fp.apply((d, a.copy()), r, a, *params)
    assert a["code"] == "001012|002022" and a["status"] == "accepted"
    assert [(g[0]["row"], g[0]["outcome"]) for g in groups.values()] == [(12, "過"), (12, "沒過")]
    assert all(len(g) == 1 and not g[0]["claims"] for g in groups.values())
