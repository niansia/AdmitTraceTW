"""結構式超篩回報的核對、待審與隔離。"""

import json
import sys
from datetime import timedelta
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "tools"))
from aggregate import build_model
from common import DATA, read_csv
from pages import submit_page
from review_submissions import connect, decide, enqueue, inspect_candidate
from submission import FORMAT, OPENS, YEAR, active_index, submission_index, validate


@pytest.fixture(scope="module")
def site():
    model = build_model()
    return model, {y: submission_index(model, y) for y in model["years"]}


def payload(**fields):
    record = {
        "format": FORMAT,
        "year": YEAR,
        "receipt": "a" * 32,
        "key": "001012",
        "step": 1,
        "subjects": "國+英+社",
        "value": 38,
        "source": "own_over_note",
        "consent": True,
    }
    return json.dumps(record | fields).encode()


def test_years_and_key_mapping(site):
    model, indices = site
    assert set(indices) == set(model["years"])
    for year, index in indices.items():
        for key, row in index["rows"].items():
            page = model["depts"][row["page"]]
            panel = page["years"][year]
            assert row["code"] == panel["code"] == key[:6]
            assert row["school"] == page["school"] and row["name"] == page["name"]
            if not row["items"]:
                assert row["reason"]
                continue
            assert (
                not panel["incomplete"]
                and panel["over"]
                and panel["order_known"]
                and panel["order_url"]
            )
            for n, subjects, values in row["items"]:
                assert panel["over_order"][n - 1] == subjects.split("+")
                assert 1 < len(values) == len(set(values))
                for v in [min(values), max(values)]:
                    assert 0 <= v <= len(subjects.split("+")) * 15
    rows = indices[115]["rows"]
    assert rows["001082-女"]["page"] != rows["001082-男"]["page"]
    assert "001082" not in rows
    assert rows["001012"]["items"][0] == [1, "國+英+社", list(range(35, 46))]
    assert rows["001052"]["items"][0][0] == 2  # 比序 1 與末關相同，保留真正項次
    assert indices[111]["rows"]["099112"]["page"] != rows["099112"]["page"]
    assert "會計學系" in rows["099112"]["name"]


@pytest.mark.parametrize(
    "fields",
    [
        {"year": 115},
        {"receipt": ""},
        {"receipt": False},
        {"receipt": "a" * 31},
        {"year": "115"},
        {"year": 115.0},
        {"key": "001082"},
        {"key": "001082-女"},
        {"step": 0, "key": "001082-女"},
        {"step": True},
        {"step": 2},
        {"step": 5},
        {"subjects": "國+英+英"},
        {"subjects": "數學"},
        {"source": "personal_score"},
        {"consent": False},
        {"consent": 1},
        {"value": 34},
        {"value": 46},
        {"value": True},
        {"value": 37.5},
        {"value": "38"},
        {"email": "invalid"},
        {"status": "checked"},
        {"format": "v0"},
    ],
)
def test_untrusted_content(site, fields):
    with pytest.raises(ValueError):
        validate(payload(**fields), {YEAR: site[1][115] | {"year": YEAR}}, now=OPENS)


@pytest.mark.parametrize(
    "raw", [b"[]", b"{}" * 1100, b"\xff", b'{"value":13,' + payload()[1:]]
)
def test_bad_file(site, raw):
    with pytest.raises(ValueError):
        validate(raw, site[1])


def test_provisional_index_uses_all_current_departments():
    """簡章比序只供參照，不帶入去年分列、門檻或可填項次。"""
    source = json.loads((DATA / f"placement/changes_{YEAR}.json").read_text(encoding="utf-8"))
    index = active_index({"audit": {115: {}}})
    rows = index["rows"]
    assert index["provisional"] and index["year"] == source["year"] == YEAR
    assert len(rows) == 2240
    orders = {}
    for item in read_csv(DATA / f"official/over_order/{YEAR}.csv"):
        code = item["code"]
        assert item["year"] == str(YEAR)
        assert (item["school"], item["name"]) == (rows[code]["school"], rows[code]["name"])
        if item["k"] == "0":
            assert not item["subjects"] and code not in orders
            orders[code] = []
        else:
            order = orders.setdefault(code, [])
            assert int(item["k"]) == len(order) + 1
            order.append(item["subjects"])
    assert rows.keys() == source["departments"].keys() == orders.keys()
    for code, row in rows.items():
        dept = source["departments"][code]
        assert row == {"code": code, "school": dept["school"], "name": dept["name"], "order": orders[code]}
        assert row["order"] == dept["now"]["order"]
    assert rows["001082"]["name"] == "戲劇學系"  # 115 分列男女，116 的搜尋名單只有一組
    assert rows["006422"]["name"] == "資訊工程學系"  # 同碼不同系
    with pytest.raises(ValueError, match="項次必須留待覆核"):
        validate(payload(key="001082", step=1), {YEAR: index}, now=OPENS)


def test_opening_and_closed_years(site):
    active = active_index(site[0])
    assert active["year"] == YEAR and active["provisional"]
    assert active["rows"]["099112"]["name"] == "會計學系"
    assert all("last" not in r and "page" not in r for r in active["rows"].values())
    for year in range(111, 116):
        with pytest.raises(ValueError, match="期間"):
            validate(payload(year=year), site[1], now=OPENS)
    indices = {YEAR: active}
    with pytest.raises(ValueError, match="期間"):
        validate(payload(step=0), indices, now=OPENS - timedelta(microseconds=1))
    assert validate(payload(step=0), indices, now=OPENS)["year"] == YEAR
    for fields in (
        {"key": "abc"},
        {"subjects": "國+國"},
        {"value": 46},
        {"step": -1},
        {"step": 1},
    ):
        with pytest.raises(ValueError):
            validate(payload(**({"step": 0} | fields)), indices, now=OPENS)


def test_first_day_download_can_arrive_after_official_index(site, tmp_path):
    model, old = site
    indices = {YEAR: old[115] | {"year": YEAR}}
    db = connect(tmp_path / "delayed.sqlite3")
    try:
        for i, fields in enumerate(({"key": "001082"}, {"value": 22}), 1):
            raw = payload(step=0, receipt=str(i) * 32, **fields)
            assert enqueue(db, indices, raw, now=OPENS) == "待審"
            with pytest.raises(ValueError, match="官表或分則"):
                decide(db, i, "checked", model, indices)
        assert enqueue(db, indices, payload(step=0), now=OPENS) == "待審"
        assert (
            db.execute(
                "SELECT count(*) FROM candidates WHERE state='pending'"
            ).fetchone()[0]
            == 3
        )
    finally:
        db.close()


def test_queue_is_per_submission_not_per_score_or_department(site, tmp_path):
    model, old = site
    db = connect(tmp_path / "queue.sqlite3")
    # 以合成 116 年 panel 驗證更新官表前後的流程，不挪用舊年校系資料到網站。
    indices = {YEAR: active_index(model)}

    def add(receipt, value=38):
        return enqueue(
            db, indices, payload(step=0, value=value, receipt=receipt * 32), now=OPENS
        )

    try:
        assert add("a") == "待審"
        assert "不增加" in add("a")
        with pytest.raises(ValueError, match="已使用"):
            add("a", 39)
        assert add("b") == "待審"
        assert add("c", 39) == "待審"
        assert db.execute("SELECT count(*) FROM candidates").fetchone()[0] == 3
        with pytest.raises(ValueError, match="尚待核對"):
            decide(db, 1, "checked", model, indices)
        mock = {
            "depts": {
                "001012": {
                    "years": {
                        YEAR: {
                            "stages": [{"stage": "ratio", "subj": ["國"], "value": 15}],
                            "check": "",
                        }
                    }
                }
            }
        }
        indices = {YEAR: old[115] | {"year": YEAR}}
        row = db.execute("SELECT * FROM candidates WHERE id=1").fetchone()
        status, why = inspect_candidate(db, row, mock, indices)
        assert status == "可複核" and "相同內容" in why and "異值" in why
        decide(db, 1, "checked", mock, indices)
        decide(db, 2, "checked", mock, indices)
        with pytest.raises(ValueError, match="不相容"):
            decide(db, 3, "checked", mock, indices)
        decide(db, 3, "rejected", mock, indices)
        decide(db, 3, "reopen", mock, indices)
        with pytest.raises(ValueError, match="已審核"):
            decide(db, 3, "reopen", mock, indices)
        assert inspect_candidate(db, row, mock, {})[0] == "需重新核對"
        with pytest.raises(ValueError):
            enqueue(db, indices, payload(value=22), now=OPENS)
    finally:
        db.close()


def test_review_checks_published_cutoff_and_bounds(site, tmp_path):
    model, indices = site
    db = connect(tmp_path / "queue.sqlite3")
    try:
        row = {
            "year": 115,
            "dept": "099112",
            "step": 1,
            "subjects": "國+英+數A+社",
            "value": 50,
            "id": 42,
        }
        assert "不加票" in inspect_candidate(db, row, model, indices)[1]
        assert (
            "公開項目" in inspect_candidate(db, row | {"value": 51}, model, indices)[1]
        )
        panel = model["depts"]["001012"]["years"][115]
        synthetic = {
            "stages": [s for s in panel["stages"] if s["stage"] == "ratio"],
            "check": panel["check"],
        }
        mock = {"depts": {"001012": {"years": {115: synthetic}}}}
        row.update(dept="001012", subjects="國+英+社", value=38)
        for lo, hi in [(39, None), (None, 37)]:
            synthetic["bounds"] = {
                "subj": ["國", "英", "社"],
                "fail_max": lo,
                "pass_min": hi,
            }
            assert "同分" in inspect_candidate(db, row, mock, indices)[1]
        synthetic["bounds"].update(pass_min=38)
        assert inspect_candidate(db, row, mock, indices)[0] == "可複核"
        assert (
            "同分"
            in inspect_candidate(
                db, row | {"step": 2, "subjects": "英", "value": 15}, mock, indices
            )[1]
        )
    finally:
        db.close()


def test_submit_is_private_and_explains_source():
    page = submit_page(
        {
            "site_url": "",
            "demo": False,
            "asset_version": "dev",
            "submit_years": [116],
        }
    )
    assert 'data-page="submit"' in page and 'disabled value="115"' in page
    assert 'value="116" selected' in page and OPENS.isoformat() in page
    assert 'id="sub-origin" disabled' in page
    assert (
        "個人篩選結果" in page and "over-result.png" in page and "未通過同級分" in page
    )
    assert (
        "國＋英＋數 A＋社" in page and "50 級分" in page and "截圖未顯示學年度" in page
    )
    assert "www.cac.edu.tw/apply115/result.php" in page and "尚未開放線上收件" in page
    assert "<form" not in page and 'type="file"' not in page


def test_official_site_never_uses_legacy_or_partial_data(monkeypatch, tmp_path):
    import build

    monkeypatch.setenv("SITE_URL", "https://example.org")
    monkeypatch.setattr(build, "DIST", tmp_path / "dist")
    for model in [{"demo": True}, {"demo": False}, {"demo": False, "audit": {115: {}}}]:
        monkeypatch.setattr(build, "build_model", lambda model=model: model)
        with pytest.raises(ValueError, match="完整的歷年核對檔"):
            build.main()
