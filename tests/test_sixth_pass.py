"""以虛構數字檢查第六輪，測試不依賴私人問卷。"""

import hashlib
import json
from pathlib import Path
import sys

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "tools"))
import audit
import sixth_pass
import web_reports
from common import write_csv
from form_evidence import Evidence
from revisit_late import same_steps

N = frozenset(["數A"])
E = frozenset(["英"])
ORDER = [N | E]


def office(**kw):
    return dict(year="115", school_code="001", school="測試", code="001012", gender="無",
                name="測試學系", steps="英=10; 數A=12", mult="英:5; 數A:3",
                check="", over="1", status="ok") | kw


def test_disputed_value_blocks_other_claims_even_when_only_own_result_kept():
    o = office()
    own = audit.audit_one({}, o, ORDER, revision=Evidence(own=[(N, 12)], outcome="過"))
    own["disputed"] = [(E | N, 25, 1)]
    assert own["status"] == "accepted"
    claims = [audit.audit_one({}, o, ORDER, revision=Evidence(claims=[(E | N, 24, 1)]))
              for _ in range(3)]
    result = audit.reconcile([own, *claims], ORDER, o)
    assert result["stages"] == [] and result["n_self"] == result["n_reports"] == 1
    assert all(r["status"] == "review" for r in claims)


def test_special_partial_results_never_become_thresholds():
    off = office(steps="英=10; APCS實作=4", mult="英:5; APCS實作:3")
    a = audit.audit_one({}, off, ORDER, revision=Evidence(own=[(E, 11)], outcome="過"))
    a.update(score="英11 有過")
    d = dict(own="英=11", outcome="過", claims="", minimum="")
    for change in (dict(own="英=9"), dict(claims="英+數A=24"), dict(outcome="沒過")):
        with pytest.raises(ValueError):
            sixth_pass.limited(dict(a, score="英11 有過 9"), d | change, off)
    sixth_pass.limited(a, d, off)
    result = audit.reconcile([a], ORDER, off)
    assert result == dict(n_reports=1, n_self=1, stages=[], bounds=None, dist=None)


def test_art_score_is_not_a_gsat_grade():
    off = office(steps="術科素描=69", mult="術科素描:5")
    a = audit.audit_one({}, off, [], revision=Evidence(outcome="過"))
    a.update(score="素描81通過")
    d = dict(own="術科素描=81", outcome="過", claims="", minimum="")
    with pytest.raises(ValueError):
        sixth_pass.limited(dict(a, score="素描60通過"), d | {"own": "術科素描=60"}, off)
    sixth_pass.limited(a, d, off)
    assert a["status"] == "accepted" and not a["claims"] and a["dist"] is None


def test_web_source_cannot_override_a_disputed_item_or_hide_unrelated_items():
    def check(year=115, code="013462", subjects="數A"):
        panel = dict(code=code, check="", incomplete=False, over=True, order_known=True,
                     stages=[dict(stage="ratio", subj=["國"], value=12)],
                     over_order=[["數A"], ["英"]])
        return web_reports.judge(year, panel, [dict(subjects=subjects, value=15)])[0][2]

    assert check() == "問卷同項仍有相反證據"
    assert check(year=114) == check(code="013452") == check(subjects="英") == "new"


def test_only_specific_old_ocr_omission_is_allowed():
    old = {"official": "術科體育百分等級=75.22; 國+自+社=31"}
    off = office(code="002582", row="4889", steps="術科體育百分等級=75.22; 國+英+自+社=31")
    assert same_steps(old, off)
    for change in (dict(year="114"), dict(code="002572"), dict(steps=off["steps"][:-1]+"2")):
        assert not same_steps(old, off | change)


def test_archived_reports_require_reviewed_snapshot_and_matching_original(tmp_path):
    root = tmp_path / "review/recheck1467"
    old = dict.fromkeys(sixth_pass.SOURCE_FIELDS, "")
    old.update(row="9", status="review", code="", gender="", order="", order_url="", score="40/41")
    d = dict(year="115", row="9", codes="", mode="range", reason="僅列區間",
             own="", outcome="", claims="", minimum="", proof="")
    paths = [root / "baseline/115.csv", root / "decisions.csv"]
    for path, item in zip(paths, [old, d]):
        write_csv(path, [item], item.keys())
    manifest = {p.name: hashlib.sha256(p.read_bytes().replace(b"\r\n", b"\n")).hexdigest() for p in paths}
    (root / "manifest.json").write_text(json.dumps({"115": "pinned", **manifest}), encoding="utf-8")
    with pytest.raises(ValueError):
        sixth_pass.Review(tmp_path, 115, "changed")
    run = sixth_pass.Review(tmp_path, 115, "pinned")
    raw = dict(year=115, row=9)
    with pytest.raises(ValueError):
        run.apply(raw, old | {"score": "41/42"}, "", {})
    with pytest.raises(ValueError):
        run.finish([])
    a = old | dict(row=9, reasons=["未明示最低"])
    run.apply(raw, a, "", {})
    assert a["status"] == "review"
    run.finish([a])
    assert a["status"] == "excluded" and a["reasons"] == ["僅列區間", "未明示最低"]
    write_csv(paths[1], [d, d], d.keys())
    with pytest.raises(ValueError):
        sixth_pass.Review(tmp_path, 115, "pinned")
