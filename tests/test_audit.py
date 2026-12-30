"""純合成回報，另驗證可以公開的五年彙整。"""

from __future__ import annotations

import csv
import hashlib
import io
import json
import random
import sys
from itertools import product
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "tools"))
import audit
import catalog
from aggregate import build_model
from build import thresholds_csv
from catalog import year_panel
from common import MIN_N, read_csv, write_csv
from form_evidence import Evidence, reviewed
from second_pass import Batch, check_text
from standards import benchmark, feasible, limits, possible, report_key, rules

F = frozenset
C, E, A, B = (F([v]) for v in ["國", "英", "數A", "數B"])
ORDER = [C | E | A, E]


def test_legacy_similarity_does_not_discard_a_report_or_clear_other_flags():
    prior = {"own": "國12 英12", "outcome": "過", "claim": "", "route": "?", "over": "", "flags": "重複填寫"}
    e = reviewed(prior, [])
    assert e.outcome == "過" and len(e.own) == 2 and not e.rejected and not e.issues
    assert reviewed(prior | {"flags": "重複填寫;外加名額"}, []).rejected == ["外加名額"]


def test_nsysu_114_over_order_uses_first_stage_in_the_114_brochure():
    from standards import get_orders, supplements

    assert get_orders(114)["027252"] == [C | E | A, A, E, C]
    source = next(r["source"] for r in supplements(114) if r["code"] == "027252")
    assert source.endswith("17586850808527Ji66UQv.pdf#page=42")


def office(**kwargs):
    return {
        "year": "115",
        "school": "測試大學",
        "code": "001012",
        "school_code": "001",
        "name": "測試學系",
        "steps": "英=13; 數A=12",
        "mult": "英:6; 數A:3",
        "check": "國:均標",
        "gender": "無",
        "steps_raw": "",
        "quota": "10",
        "over": "1",
        "status": "ok",
    } | kwargs


def form(score, kind="超篩級分", **kw):
    return {
        "year": 115,
        "subjects": "國英數A",
        "kind": kind,
        "score": score,
        "school": "測試大學",
        "dept": "測試學系",
    } | kw


def claim(v, **kw):
    return audit.audit_one(form(f"超篩國英數A{v}"), office(**kw), ORDER)


def person(t):
    return audit.audit_one(form(t, "自己通過的分數"), office(), ORDER)


def test_official_bounds():
    assert benchmark(115, "英:前標; 數A:均標; 英聽:B") == {"英": 11, "數A": 8}
    assert benchmark(111, "數A:均標") == {"數A": 6}
    assert limits(tuple(rules(office(), True)), C | E | A) == (35, 42)
    assert limits(tuple(rules(office(), True)), A) == (12, 12)
    assert limits(tuple(rules(office(), False)), A) == (12, 15)
    assert limits(tuple(rules(office(steps="國+英=26; 英+數A=28"), True)), C | E | A) == (39, 43)


def test_grade_choice():
    opts = rules(office(check="數A:前標; 數B:頂標", steps="英=13"))
    assert possible(opts, [(A, 2), (B, 11)])
    assert possible(opts, [(A, 10), (B, 0)])
    assert not possible(opts, [(A, 9), (B, 10)])


def test_solver_matches_exhaustive_enumeration():
    gen = random.Random(111115)
    groups = [C, E, A, C | E, C | A, E | A, C | E | A]
    vals = [{k: v for k, v in zip(["國", "英", "數A"], x)} for x in product(range(16), repeat=3)]
    totals = {g: [sum(x[k] for k in g) for x in vals] for g in groups}
    for _ in range(60):
        constraints = []
        possible_scores = set(range(len(vals)))
        for g in gen.sample(groups, gen.randrange(2, 6)):
            low, high = sorted(gen.choices(range(len(g) * 15 + 1), k=2))
            constraints.append((g, low, high))
            possible_scores = {i for i in possible_scores if low <= totals[g][i] <= high}
        assert feasible(constraints) == bool(possible_scores)
        if possible_scores:
            key = gen.choice(groups)
            expected = [totals[key][i] for i in possible_scores]
            assert limits((tuple(constraints),), key) == (min(expected), max(expected))
    assert not feasible([(C | E, 1, 1), (C | A, 1, 1), (E | A, 1, 1)])


@pytest.mark.parametrize("v,result", [(34, "excluded"), (35, "accepted"), (42, "accepted"), (43, "excluded")])
def test_tie_bounds(v, result):
    assert claim(v)["status"] == result


def test_no_star_unknown_or_incomplete():
    assert "官表無超篩" in claim(36, over="0")["reasons"]
    assert claim(36, status="review")["status"] == "review"
    assert claim(36, mult="英:6; 數A:3; 自:7")["status"] == "review"
    assert claim(36, check="術科主修:前標")["status"] == "review"
    assert claim(36, steps="英=13; APCS實作=3")["status"] == "review"
    assert report_key(office(gender="男")) != report_key(office(gender="女"))


def test_own_result_separate_from_threshold():
    assert person("國12英12數A12")["status"] == "excluded"
    fail = person("國12英12數A12沒過")
    assert fail["status"] == "accepted" and fail["route"] == "below" and not fail["bounds"]
    assert person("國12英13數A13")["route"] == "above"
    assert person("國12英13數A12")["bounds"] == [(ORDER[0], 37)]
    assert person("國12英13數B12")["status"] == "review"
    assert person("國14英13數A12國英數A40")["status"] == "review"
    raw = audit.audit_one(form("超篩國英數A37有過"), office(), ORDER)
    assert raw["claims"] == []
    assert audit.audit_one(form("超篩數A=12"), office(), [A])["claims"] == []


@pytest.mark.parametrize("y,t", [(111, "35/36"), (112, "36會過/35不會過"), (113, "國英數A36過/35沒過")])
def test_old_forms_no_double_count(y, t):
    row = audit.audit_one(form(t, "", year=y), office(year=str(y)), ORDER)
    assert row["compared"] and row["status"] == "review"
    assert not row["claims"] and not row["bounds"] and not row["dist"]
    assert "通過 36" in row["limits"][0]


@pytest.mark.parametrize("n,label,agree", [(1, "single", None), (2, "double", 1.0)])
def test_small_samples_require_verified_order(n, label, agree):
    rows = [claim(37) for _ in range(n)]
    report = audit.reconcile(rows, ORDER, office())
    (stage,) = report["stages"]
    assert (stage["n"], stage["label"], stage["agree"]) == (n, label, agree)
    assert stage["step"] == 1 and stage["value"] == 37
    assert not report["bounds"] and not report["dist"]
    panel = year_panel(office(), {"001012": ORDER}, report)
    assert panel["stages"][-1] == stage and panel["headline"]["stage"] == "ratio"
    for order in (None, [], [E, C | E | A]):
        assert not audit.reconcile(rows, order, office())["stages"]
    # 沒有分則，即使組合和分數本身可行也不能將小樣本公開。
    unindexed = [audit.audit_one(form("超篩國英數A37"), office()) for _ in range(n)]
    assert all(r["status"] == "accepted" and r["claims"] for r in unindexed)
    assert not audit.reconcile(unindexed, None, office())["stages"]
    for orders in ({}, {"001012": []}, {"001012": [E]}, {"002012": ORDER}):
        with pytest.raises(ValueError):
            year_panel(office(), orders, report)
    for invalid in (
        {"label": "confirmed"},
        {"label": "double" if n == 1 else "single"},
        {"agree": 1.0 if n == 1 else None},
        {"step": None, "stage": "over", "label": "reported"},
        {"step": 2, "stage": "over2"},
        {"value": 34},
    ):
        with pytest.raises(ValueError):
            year_panel(office(), {"001012": ORDER}, report | {"stages": [stage | invalid]})


def test_small_samples_do_not_relax_conflict_and_privacy_limits():
    rows = [claim(37), claim(38)]
    assert not audit.reconcile(rows, ORDER, office())["stages"]
    assert all(row["status"] == "review" for row in rows)
    rows = [claim(38), person("國12英13數A12")]
    assert not audit.reconcile(rows, ORDER, office())["stages"]
    for n in (1, 2):
        rows = [person(f"國{v}英13數A12") for v in range(12, 12 + n)]
        result = audit.reconcile(rows, ORDER, office())
        assert not result["bounds"] and not result["dist"] and not result["stages"]


def test_reconcile_needs_consensus_and_enough_per_side():
    rows = [claim(37) for _ in range(3)]
    (stage,) = audit.reconcile(rows, ORDER, office())["stages"]
    assert (stage["n"], stage["label"], stage["agree"]) == (3, "confirmed", 1.0)
    rows.append(claim(38))
    assert not audit.reconcile(rows, ORDER, office())["stages"]
    assert all(r["status"] == "review" for r in rows)
    rows = [claim(38) for _ in range(3)] + [person("國12英13數A12")]
    assert not audit.reconcile(rows, ORDER, office())["stages"]
    rows = [person(f"國{v}英13數A12") for v in (12, 13, 14)]
    rows.append(person("國11英13數A12沒過"))
    result = audit.reconcile(rows, ORDER, office())
    assert result["bounds"]["pass_min"] == 37 and result["bounds"]["fail_max"] is None
    assert result["dist"]["n"] == 3 and "fail" not in result["dist"]


def test_second_stage_conflict_and_joint_infeasibility():
    def english(v):
        return audit.audit_one(form(f"超篩英{v}"), office(), ORDER)

    rows = [claim(37) for _ in range(3)] + [english(14) for _ in range(3)]
    rows.append(person("國12英13數A12"))
    result = audit.reconcile(rows, ORDER, office())
    assert [r["step"] for r in result["stages"]] == [1]
    rows = [claim(35) for _ in range(3)] + [english(15) for _ in range(3)]
    assert not audit.reconcile(rows, ORDER, office())["stages"]


def test_guard_against_invalid_import():
    d = audit.reconcile([claim(37) for _ in range(3)], ORDER, office())
    d["stages"][0]["value"] = 34
    with pytest.raises(ValueError):
        year_panel(office(), {"001012": ORDER}, d)
    d["stages"][0].update(value=37, n=2)
    with pytest.raises(ValueError):
        year_panel(office(), {"001012": ORDER}, d)


def test_review_cannot_vote_but_can_block():
    rows = [claim(37) for _ in range(3)] + [claim(38)]
    rows[-1].update(status="review", reasons=["成績有歧義"])
    assert not audit.reconcile(rows, ORDER, office())["stages"]
    assert all("待查回報另有門檻說法" in r["reasons"] for r in rows[:3])


def test_no_unstated_value_from_older_judgment():
    prior = {"route": "?", "own": "", "over": "", "flags": "", "outcome": "?", "claim": "1=37"}
    row = audit.audit_one(form("差一分"), office(), ORDER, prior)
    assert row["status"] == "review"
    assert audit.audit_one(form("超篩37"), office(), ORDER, prior)["status"] == "accepted"


def test_positional_and_equal_scores():
    for text in ("國英數A都13", "皆13", "13/13/13"):
        r = person(text)
        assert r["route"] == "above" and r["dist"] == (E | A, 26)
    assert person("131313")["status"] != "accepted"
    assert person("國12英12數A12沒過")["route"] == "below"


def test_original_headers_and_no_private_columns(monkeypatch, tmp_path):
    monkeypatch.setattr(audit, "DATA", tmp_path)
    folder = tmp_path / "raw"
    folder.mkdir()
    (folder / "113.csv").write_text(
        "大學名稱,申請的科系名稱,當年採計科目,超篩數據,電子郵件,備註\n"
        "以下為醫學大學,,,,,\n"
        "測試大學,測試學系,國英數A,超篩37,private@example.test,私人註記\n",
        encoding="utf-8-sig",
    )
    assert list(audit.csv_rows(113)) == [form("超篩37", "", year=113, row=3)]


def test_similar_text_does_not_prove_duplicate_and_private_review_page(monkeypatch, tmp_path):
    base = tmp_path / "data"
    template = tmp_path / "tools/reports/audit.html"
    template.parent.mkdir(parents=True)
    template.write_text("__AUDIT_JSON__", encoding="utf-8")
    monkeypatch.setattr(audit, "DATA", base)
    monkeypatch.setattr(audit, "PRIVATE", base / "review")
    monkeypatch.setattr(audit, "PUBLIC", base / "published")
    monkeypatch.setattr(audit, "get_orders", lambda _: {"001012": ORDER})
    monkeypatch.setattr(
        audit, "supplements", lambda _: [{"code": "001012", "source": "https://example.edu.tw/115"}]
    )
    monkeypatch.setattr(audit, "prior_reviews", lambda _: {})
    off = office()
    write_csv(base / "official/115.csv", [off], off.keys())
    rows = [
        form("超篩國英數A37"),
        form("超篩國英數A37", subjects="國英數學A"),
        form("超篩37"),
        form("</script><b>測試</b>", dept="無法配對"),
        form("=1+1", dept="無法配對"),
    ]
    write_csv(base / "raw/forms/115.csv", rows, rows[0].keys())
    a = audit.audit_year(115)
    assert a["matched"] == 3 and a["excluded"] == 0 and a["accepted"] == 3 and a["review"] == 2
    pub = (audit.PUBLIC / "115.json").read_text(encoding="utf-8")
    assert "測試" not in pub and "超篩37" not in pub
    (stage,) = json.loads(pub)["departments"]["001012"]["stages"]
    assert (stage["n"], stage["label"], stage["agree"]) == (3, "confirmed", 1.0)
    assert read_csv(audit.PRIVATE / "115-evidence.csv")[0]["原表列號"] == "2、3、4"
    rows.pop(2)
    write_csv(base / "raw/forms/115.csv", rows, rows[0].keys())
    audit.audit_year(115)
    audit.review_page()
    private = (audit.PRIVATE / "index.html").read_text(encoding="utf-8")
    records = json.loads(private)
    assert "</script>" not in private and records[-1]["score"] == "'=1+1"
    assert sum("兩筆一致" in r["low_sample"] for r in records) == 2
    assert not any(r["low_sample"] for r in records if r["status"] != "accepted")
    # 即使項次相符，缺該年度的分則出處也不能由本機檔帶入公開頁。
    monkeypatch.setattr(catalog, "DATA", base)
    monkeypatch.setattr(catalog, "PUBLIC", audit.PUBLIC)
    monkeypatch.setattr(catalog, "get_orders", audit.get_orders)
    monkeypatch.setattr(catalog, "supplements", lambda year: [])
    with pytest.raises(ValueError, match="缺分則來源"):
        catalog.build_catalog(lambda _: [])


def test_private_review_keeps_followup_separate_from_initial_review(monkeypatch, tmp_path):
    base = tmp_path / "data"
    private = base / "review/audit"
    template = tmp_path / "tools/reports/audit.html"
    template.parent.mkdir(parents=True)
    template.write_text("__AUDIT_JSON__", encoding="utf-8")
    monkeypatch.setattr(audit, "DATA", base)
    monkeypatch.setattr(audit, "PRIVATE", private)
    rows = [
        {
            "row": 2,
            "old_status": "review",
            "previous_status": "accepted",
            "status": "accepted",
            "followup": "",
        },
        {
            "row": 3,
            "old_status": "accepted",
            "previous_status": "review",
            "status": "accepted",
            "followup": "更正組別",
        },
        {
            "row": 4,
            "old_status": "review",
            "previous_status": "review",
            "status": "review",
            "followup": "仍缺科目",
        },
    ]
    write_csv(private / "115.csv", rows, rows[0].keys())
    audit.review_page()
    assert [r["row"] for r in read_csv(private / "recheck-3803.csv")] == ["2", "4"]
    assert [r["row"] for r in read_csv(private / "recheck-2053.csv")] == ["3", "4"]
    records = json.loads((private / "index.html").read_text(encoding="utf-8"))
    assert [r["followup"] for r in records] == ["", "更正組別", "仍缺科目"]


def test_archived_year_safe_from_old_watcher():
    pytest.importorskip("numpy")
    pytest.importorskip("PIL")
    sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "tools/official"))
    import official

    assert official.archived_years() == {111, 112, 113, 114}
    with pytest.raises(ValueError, match="caac_archive"):
        official.rebuild_csv(111, {})


def test_restated_minimum_and_reviewed_claims_are_gated():
    e = Evidence(minimum=[(E, 13), (A, 12)])
    checked = audit.audit_one(form("英13數A12", "最低級分"), office(), ORDER, revision=e)
    assert checked["status"] == "minimum" and checked["compared"]
    assert not checked["claims"] and not checked["dist"]
    assert not audit.reconcile([checked] * 4, ORDER, office())["n_reports"]
    for v, expected in [(34, "excluded"), (38, "accepted"), (43, "excluded")]:
        evidence = Evidence(claims=[(C | E | A, v, 1)])
        assert audit.audit_one(form(str(v)), office(), ORDER, revision=evidence)["status"] == expected
    e = Evidence(claims=[(C | E | A, 38, 0)])
    assert audit.audit_one(form("38"), office(), [E], revision=e)["status"] == "review"


@pytest.mark.parametrize(
    "s", ["國14 英15", "成績 55 級", "abc@example.com", "https://example.com", "<script>", "0912-345-678"]
)
def test_advice_guard(s):
    with pytest.raises(ValueError):
        check_text(s)


def test_advice_source_change_and_excerpt(tmp_path):
    forms = tmp_path / "raw/forms"
    base = tmp_path / "review/baseline-3803"
    (forms / "advice").mkdir(parents=True)
    (forms / "115.csv").write_text("example", encoding="utf-8")
    (forms / "advice/115.json").write_text(json.dumps({"2": "加油！國14 英15"}), encoding="utf-8")
    hashes = {
        name: hashlib.sha256((forms / name).read_bytes()).hexdigest()
        for name in ("115.csv", "advice/115.json")
    }
    write_csv(
        base / "115.csv", [{"row": "2", "status": "review", "code": "001012"}], ["row", "status", "code"]
    )
    for file in ("notes_comment", "corrections", "unmatched_notes"):
        write_csv(base / f"{file}.csv", [], ["year", "row"])
    (base / "manifest.json").write_text(json.dumps({"115": hashes}), encoding="utf-8")

    def approve(text):
        write_csv(base / "advice115.csv", [{"year": 115, "row": 2, "text": text}], ["year", "row", "text"])
        return Batch(tmp_path, 115)

    assert approve("加油！").approved[2]["text"] == "加油！"
    with pytest.raises(ValueError, match="非原文"):
        approve("其他的話")
    (forms / "115.csv").write_text("different", encoding="utf-8")
    with pytest.raises(ValueError, match="來源已變更"):
        approve("加油！")


def test_all_published_go_through_annual_gates():
    model = build_model()
    assert model["years"] == list(range(111, 116))
    assert not model["demo"]
    assert len(model["advice"]) == sum(s["advice"] for s in model["audit"].values()) > 0
    for item in model["advice"]:
        assert item.keys() == {"year", "school", "code", "name", "text"}
        assert check_text(item["text"])
        if item["code"]:
            dept = model["depts"][item["code"]]
            assert item["text"] in dept["years"][item["year"]]["advice"]
        else:
            assert not item["school"] and not item["name"]
    for stats in model["audit"].values():
        assert stats["accepted"] <= stats["compared"] <= stats["matched"] <= stats["total"]
        assert stats["accepted"] + stats["review"] + stats["excluded"] + stats["minimum"] == stats["total"]
    ntu = model["depts"]["001582"]
    assert ntu["name"] == "資訊工程學系" and ntu["years"][112]["code"] == "001592"
    assert any(
        d["name"] == "電機工程學系" and d["years"].get(112, {}).get("code") == "001582"
        for d in model["depts"].values()
    )
    for d in model["depts"].values():
        for y in d["years"].values():
            for item in y["stages"]:
                if item["stage"] == "ratio":
                    continue
                assert y["over"] and not y["incomplete"]
                assert 1 <= item["n"] <= y["n_reports"]
                assert item["agree"] == (None if item["n"] == 1 else 1.0)
                if item["n"] < MIN_N:
                    assert y["order_url"] and item["step"]
                    assert item["label"] == ("single" if item["n"] == 1 else "double")
                else:
                    assert item["label"] == ("confirmed" if item["step"] else "reported")
                if item["step"]:
                    assert y["over_order"][item["step"] - 1] == item["subj"]
                else:
                    assert item["label"] == "reported"
            if y["dist"]:
                for field in ("pass", "fail"):
                    counts = y["dist"][field]
                    assert not counts or sum(counts.values()) >= MIN_N
    download = list(csv.DictReader(io.StringIO(thresholds_csv(model).lstrip("\ufeff"))))
    assert download and all(row["standard_url"].startswith("https://www.cac.edu.tw/") for row in download)
    assert all(row["source"] == "學生回報" for row in download if row["stage"].startswith("over"))
    for row in download:
        if row["label"] in ("single", "double"):
            assert row["order_url"] and row["step"]
            if row["label"] == "single":
                assert row["n"] == "1" and not row["agreement"]
            else:
                assert row["n"] == "2" and float(row["agreement"]) == 1
    assert not {"score", "own", "raw_text", "email", "comment", "id"} & download[0].keys()
