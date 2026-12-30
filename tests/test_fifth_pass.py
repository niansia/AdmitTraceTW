"""補件後不能把跨年、錯組或不同科目的分數算進去。"""

import sys
from pathlib import Path
from urllib.parse import urlsplit

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "tools"))
import fourth_pass as fp
from common import DATA, read_csv
from standards import get_orders


def test_study_guide_keys_and_subjects():
    # 學群表「同級分超額篩選組合與代號」，小寫 a、b 僅修飾數學。
    codebook = dict(zip("ABCDEFGHIJKLMNOPQRSTUVWXY", (
        "國英", "國數", "國社", "國自", "英數", "英社", "英自", "數社", "數自", "社自",
        "國英數", "國英社", "國英自", "國數社", "國數自", "國社自", "英數社", "英數自", "英社自",
        "數社自", "國英數社", "國英數自", "國英社自", "國數社自", "英數社自",
    ), strict=True))
    records = read_csv(DATA / "official/over_order/study_guides.csv")
    keys = {(int(r["year"]), r["code"]) for r in records}
    assert len(keys) == len(records) > 0
    for year in {y for y, _ in keys}:
        offices = read_csv(DATA / f"official/{year}.csv")
        orders = get_orders(year)
        for r in records:
            if int(r["year"]) != year:
                continue
            office, = [o for o in offices if o["code"] == r["code"]]
            assert office["over"] == "1"
            first, *rest = r["guide"].split(".")
            if first[0] in codebook:
                group = codebook[first[0]]
                suffix = first[1:]
                assert (suffix in ("a", "b")) if "數" in group else not suffix
                first_set = frozenset(s + suffix.upper() if s == "數" else s for s in group)
            else:
                first_set = frozenset([first])
            assert orders[r["code"]] == [first_set, *(frozenset([s]) for s in rest)]
            link = urlsplit(r["source"])
            assert link.scheme == "https"
            if year == 113:
                assert link.hostname == "www.scribd.com" and link.path == "/document/745313413/113"
            else:
                assert link.hostname == "drive.google.com" and int(link.fragment.removeprefix("page=")) > 0


def test_historical_orders_are_year_specific():
    assert get_orders(111)["026032"][2] == frozenset(["英"])
    assert get_orders(111)["033132"][0] == frozenset(["國", "英", "數A"])
    assert get_orders(113)["006382"] == [
        frozenset(["國", "英", "數B", "社"]), frozenset("英"), frozenset("社"), frozenset("國")
    ]
    assert get_orders(114)["007132"] == [frozenset(["英", "數A", "自"])]


def isolate(mode, mult="英:6", previous="國+社=26", edited=False):
    code, other = "001012", "001022"
    row = dict(school="測試", dept="甲", code=code, kind="", subjects="國社", score="26", comment="")
    old = dict(row, claims=previous)
    record = dict(row, year=114, row=1)
    a = dict(row, claims=[(frozenset("國英"), 26, 1)], status="accepted")
    if edited:
        a["score"] = "27"
    decision = dict(codes=code, mode=mode, other_code=other, stated_mult=mult, reason="原表不符",
                    own="", outcome="", minimum="", claims="")
    offices = {c: [dict(code=c, year=114, school_code="001", mult=m)]
               for c, m in [(code, "英:3"), (other, "英:6")]}
    grouped = {code: [a]}
    fp.apply((decision, old), record, a, "001", offices, {code: [frozenset("國英")]},
             {}, grouped, {}, None)
    assert list(grouped) == [code] and not a["claims"] and a["status"] == "review"


def test_conflict_requires_unchanged_row_and_supporting_evidence():
    isolate("group_conflict")
    isolate("subject_conflict")
    with pytest.raises(ValueError):
        isolate("group_conflict", mult="英:3")
    with pytest.raises(ValueError):
        isolate("subject_conflict", previous="國+英=26")
    with pytest.raises(ValueError):
        isolate("subject_conflict", edited=True)
