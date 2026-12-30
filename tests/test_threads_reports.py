"""公開討論只留下不含帳號的單篇網址，網路資料與問卷、試算分開。"""

import csv
import io
import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "tools"))
import pages
import web_reports as web
from build import thresholds_csv
from catalog import year_panel
from common import DATA, read_csv
from standards import get_orders

THREAD = "https://www.threads.com/t/DWt_9q5iTKn"
DCARD = "https://www.dcard.tw/f/freshman/p/261204234/b/23"


@pytest.mark.parametrize("url", [
    "https://www.threads.com/@someone/post/DWt_9q5iTKn",
    "https://www.threads.com/search?q=115",
    "https://www.threads.com.evil.example/t/DWt_9q5iTKn",
    THREAD + "?user=name", THREAD + "/media", THREAD[:-1], THREAD + "W",
    THREAD.replace("https:", "http:"),
])
def test_only_handle_free_post_urls(tmp_path, url):
    path = tmp_path / "over.csv"
    path.write_text(",".join(web.FIELDS) + f"\n115,001552,國+英+數A+自,55,留言,{url}\n", encoding="utf-8")
    with pytest.raises(ValueError):
        web.load(path)


def make_model(code):
    office, = [r for r in read_csv(DATA / "official/115.csv") if r["code"] == code]
    panel = year_panel(office, get_orders(115), {})
    dept = {"school": office["school"], "name": office["name"], "code": code, "group": "", "years": {115: panel}}
    return {"depts": {code: dept}, "years": [115]}, panel


def test_threads_and_dcard_keep_distinct_sources():
    model, panel = make_model("001552")
    before = pages.calculation_chain(panel)
    rows = [{"year": 115, "code": "001552", "subjects": "國+英+數A+自", "value": 55,
             "kind": "留言", "source": url} for url in (THREAD, DCARD)]
    result, = web.merge(model, rows)
    assert result[5:] == ("new", 2)
    stage = panel["stages"][-1]
    links = pages.web_links(stage)
    assert THREAD in links and DCARD in links
    assert "Threads 原文" in links and "Dcard 原文" in links
    assert pages.calculation_chain(panel) == before and panel["n_reports"] == 0
    record = list(csv.DictReader(io.StringIO(thresholds_csv(model).lstrip("\ufeff"))))[-1]
    assert record["source"] == "Dcard、Threads 公開文章"
    assert record["report_url"].split() == [THREAD, DCARD]
    rows[0]["value"] = 54
    assert web.merge(make_model("001552")[0], rows)[0][5] == "不同文章說法不一"


def test_115_images_and_same_score_evidence():
    rows = web.load()
    for code, step, key, score in [
        ("001552", 1, "國+英+數A+自", 55), ("022072", 1, "英+數A+自", 32),
        ("013022", 1, "英+數A+自", 43), ("027152", 3, "數A", 12),
    ]:
        model, panel = make_model(code)
        group = [r for r in rows if r["year"] == 115 and r["code"] == code]
        web.merge(model, group)
        stage, = [s for s in panel["stages"] if s["stage"] == f"over{step}"]
        assert stage["subj"] == key.split("+") and stage["value"] == score
        assert "Threads 原文" in pages.web_links(stage)
    model, panel = make_model("011342")
    panel["bounds"] = {"subj": ["英", "數A", "自"], "pass_min": 42, "fail_max": None, "ordered": True}
    contradicted = dict(next(r for r in rows if r["source"].endswith("DWikDu5mAEX")), code="011342")
    assert web.merge(model, [contradicted])[0][5] == "和問卷的同分結果矛盾"
    assert not any(r["code"] == "011342" and r["source"] == contradicted["source"] for r in rows)
