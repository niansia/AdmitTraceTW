"""落點資料與校系頁的整合測試，不依賴 dist、模型套件或網路。"""

import json
import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "tools"))
import placement_data
from aggregate import build_model
from build import placement_payload
from catalog import identity, topic
from common import DATA, read_csv
from pages import dept_page, placement_page
from placement_data import _reports, build_placement
from standards import benchmark, report_key, usable


@pytest.fixture(scope="module")
def model():
    return build_model()


@pytest.fixture(scope="module")
def packed(model):
    return build_placement(model)


def test_placement_numbers(packed):
    assert (packed["year"], packed["setting_year"], packed["table_year"]) == (116, 116, 115)
    assert packed["history"] == [111, 112, 113, 114, 115]
    assert packed["rho"] == 0.27
    assert packed["backtest_years"] == [113, 114, 115]
    assert packed["students"] == 151600
    assert packed["bands"] == [
        {"name": "很有機會", "passed": 0.983},
        {"name": "偏有機會", "passed": 0.837},
        {"name": "五五波", "passed": 0.511},
        {"name": "有點拚", "passed": 0.1923},
        {"name": "機會很低", "passed": 0.0323},
    ]
    ee = packed["departments"]["001572"]
    assert ee["marks"] == {"英": 13, "數A": 12, "自": 13}
    (stage,) = ee["stages"]
    assert (stage["subjects"], stage["mid"], stage["pass"][44 - stage["from"]]) == ("英+數A+自", 44, 0.838)


def test_all_links_and_predictions(model, packed):
    """由每個預測的原 page 找官表列，再逐項核對網站實際連到的校系。"""
    raw = json.loads((DATA / "placement/116.json").read_text(encoding="utf-8"))["departments"]
    official = {report_key(o): o for o in read_csv(DATA / "official/115.csv") if usable(o)}
    rows = packed["departments"]
    assert rows.keys() == raw.keys()
    seen, former = set(), set()
    for uid, src in raw.items():
        row = rows[uid]
        assert row.keys() == src.keys() | {"marks", "group", "reports"}
        assert row["marks"] == benchmark(packed["table_year"], src["check"])
        for field in src.keys() - {"school", "name", "page", "former"}:
            assert row[field] == src[field], (uid, field)
        if "page" not in src:
            assert src["new"]
            if "former" in src:
                # 核定更名才能接回舊系名的歷年頁，今年的校名系名不變
                ref, dept = official[src["former"]["page"]], model["depts"][row["former"]["page"]]
                assert row["former"]["page"] not in seen
                seen.add(row["former"]["page"])
                former.add(uid)
                assert uid[:3] == ref["school_code"] == dept["school_code"]
                assert src["former"]["name"] == ref["name"] == dept["years"][115]["name"]
                assert row["former"]["name"] == dept["name"] != row["name"]
                assert row["reports"] == _reports(dept, packed["history"])
            else:
                assert not row["reports"]
            assert (row["school"], row["name"], row["group"]) == (
                src["school"],
                src["name"],
                topic(src["name"]),
            )
            continue
        assert row["page"] not in seen
        seen.add(row["page"])
        ref = official[src["page"]]
        dept = model["depts"][row["page"]]
        panel = dept["years"][115]
        assert (panel["code"], panel["name"], panel["gender"]) == (ref["code"], ref["name"], ref["gender"])
        assert dept["school_code"] == uid.split(":", 1)[-1][:3] == ref["school_code"]
        assert identity(src["school"]) == identity(row["school"]) == identity(ref["school"])
        expected = identity(src["name"])
        if uid == "011472":
            expected = expected.replace("–", "-")
        elif uid in {"046182", "046192", "046202", "046212", "046222"}:
            expected = expected.replace(".", "-")
        assert expected == identity(ref["name"])
        assert (row["school"], row["name"], row["group"]) == (dept["school"], dept["name"], dept["group"])
    assert (len(rows), len(seen), len(former)) == (2114, 1908 + 24, 24)
    assert rows["006422"]["former"] == {"page": "006412", "name": "資訊科學系"}


@pytest.mark.parametrize("change", [
    {"page": "006422", "name": "資訊科學系"},        # 同碼的另一個組
    {"page": "006412", "name": "資訊工程學系"},      # 名稱對不上
    {"page": "001572", "name": "電機工程學系"},      # 別的學校
    {"page": "999999", "name": "資訊科學系"},
])
def test_wrong_former_department_fails_build(model, monkeypatch, tmp_path, change):
    """舊系名只要對不上就停止建站，不會接到別系的門檻。"""
    (tmp_path / "placement").mkdir()
    forecast = json.loads((DATA / "placement/116.json").read_text(encoding="utf-8"))
    forecast["departments"] = {"006422": forecast["departments"]["006422"] | {"former": change}}
    (tmp_path / "placement/116.json").write_text(json.dumps(forecast), encoding="utf-8")
    (tmp_path / "placement/backtest.json").write_bytes((DATA / "placement/backtest.json").read_bytes())
    monkeypatch.setattr(placement_data, "DATA", tmp_path)
    with pytest.raises(ValueError, match="006422 與更名前"):
        build_placement(model)


def test_only_public_over_reports_in_order(model, packed):
    assert set(model["sources"]) == set(packed["history"])
    labels = set()
    for row in packed["departments"].values():
        if "page" not in row:
            continue
        expected = []
        for year, panel in model["depts"][row["page"]]["years"].items():
            for s in panel["stages"]:
                if s["stage"] != "ratio":
                    expected.append([year, s["step"], "+".join(s["subj"]), s["value"], s["n"], s["label"]])
                    labels.add(s["label"])
        assert row["reports"] == sorted(expected, key=lambda r: (-r[0], r[1] or 99)), row["page"]
    assert {"single", "double", "confirmed"} <= labels <= {"single", "double", "confirmed", "reported"}


def test_unverified_order_follows_confirmed_steps_even_when_live_data_has_none():
    # 補齊比序後，真實資料可能沒有 reported，仍要測到這條分支。
    stages = [
        dict(stage="over", step=None, subj=["英"], value=13, n=3, label="reported"),
        dict(stage="ratio"),
        dict(stage="over1", step=1, subj=["國", "英"], value=26, n=4, label="confirmed"),
    ]
    assert _reports({"years": {113: {"stages": stages}}}, [112, 113]) == [
        [113, 1, "國+英", 26, 4, "confirmed"],
        [113, None, "英", 13, 3, "reported"],
    ]


def test_reused_codes_do_not_share_history(packed):
    rows = packed["departments"]
    # 師大歷史從 002202 改為 002212，舊碼給了原本沒有對應頁的英語公費生。
    assert "page" not in rows["002202"] and rows["002202"]["reports"] == []
    assert rows["002212"]["page"] == "002202"
    assert rows["002212"]["reports"]
    assert rows["115:002352"]["page"] != rows["002352"]["page"]
    assert rows["115:002352"]["other"] == ["APCS實作+APCS識讀"]
    for gender in ("男", "女"):
        assert rows[f"115:001082-{gender}"]["name"] == f"戲劇學系（{gender}）"
    assert rows["115:001082-男"]["page"] != rows["115:001082-女"]["page"]
    music = [row for uid, row in rows.items() if uid.startswith("115:033252-")]
    assert len({row["name"] for row in music}) == len({row["page"] for row in music}) == 7


def test_missing_or_duplicate_page_fails_build(model):
    depts = model["depts"].copy()
    old = depts.pop("001572")
    with pytest.raises(ValueError, match="001572 查不到"):
        build_placement({"depts": depts})
    depts.update({"001572": old, "duplicate": old})
    with pytest.raises(ValueError, match="001572 對應多個"):
        build_placement({"depts": depts})


def test_wrong_name_or_gender_fails_build(model):
    depts = model["depts"].copy()
    depts["001572"] = depts["001572"] | {"name": "資訊工程學系"}
    with pytest.raises(ValueError, match="001572 與 115 校系頁 001572 不符"):
        build_placement({"depts": depts})
    depts = model["depts"].copy()
    depts["001082"] = depts["001082"] | {"name": "戲劇學系（男）"}
    with pytest.raises(ValueError, match="001082-女 不符"):
        build_placement({"depts": depts})


def test_site_payload_roundtrip(packed):
    payload = json.loads(json.dumps(placement_payload(packed)))
    for uid, dept in packed["departments"].items():
        row = payload["departments"][uid]
        row["stages"] = [dict(zip(payload["stage_fields"], stage)) for stage in row["stages"]]
        row.setdefault("reports", [])
        assert row == dept, uid


def test_placement_page_follows_scale_and_backtest(packed):
    ctx = {"site_url": "", "demo": False, "asset_version": "test", "has_placement": True}
    html = placement_page(ctx, packed)
    assert 'data-page="placement"' in html
    assert html.count('href="/placement/" aria-current=page') == 2  # 桌機主選單與手機頁籤
    assert "以 115 年級分表示" in html and "116 年 2 月 25 日" in html
    assert "116 年級分不能直接套用" in html
    assert "106 個系組沿用" in html
    assert "https://university-tw.ldkrsi.men/caac/" in html
    assert "大考中心" in html and "正式招生簡章" in html
    for band in packed["bands"]:
        assert band["name"] in html and f"{band['passed']:.2%}" in html
    updated = packed | {"table_year": 116, "bands": [{"name": "新級別", "passed": 0.6789}]}
    html = placement_page(ctx, updated)
    assert "以 116 年級分表示" in html and "2 月 25 日" not in html
    assert "新級別" in html and "67.89%" in html and "98.30%" not in html


def test_generated_pages_match_placement_links(model, packed):
    """覆蓋真正輸出頁面的目錄與標題，含異動代碼與原本分列的男女、音樂主修。"""
    from html import escape

    ctx = {"site_url": "", "demo": False, "asset_version": "test", "has_placement": True}
    for row in packed["departments"].values():
        if not row.get("page"):
            continue
        dept = model["depts"][row["page"]]
        assert dept["code"] == row["page"]
        html = dept_page(ctx, dept, model)
        assert f'<h1 class="f-value">{escape(row["name"])}</h1>' in html
        assert f'href="/s/{dept["school_code"]}/">{escape(row["school"])}</a>' in html
        assert 'id="criteria"' in html
        for year, *_ in row["reports"]:
            assert f'id="over-{year}"' in html and f'id="yp-{year}"' in html
