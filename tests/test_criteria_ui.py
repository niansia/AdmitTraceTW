"""116 篩選標準的查詢、比序與跨年度校系連結。"""
import json
import re
from urllib.parse import unquote, urlsplit

import pytest

from test_site import SCORES, browser, html, server, site, stored, until, visit  # noqa: F401


@pytest.fixture(scope="module")
def criteria(site):
    return json.loads((site / "static/data/criteria.json").read_text(encoding="utf-8"))


def data_files(page):
    urls = page.evaluate("performance.getEntriesByType('resource').map(r => r.name)")
    return [urlsplit(url).path for url in urls if urlsplit(url).path.startswith("/static/data/")]


def visible_codes(page):
    return page.locator("[data-cr-code]:visible").evaluate_all("els => els.map(e => e.dataset.crCode)")


def search_for_code(page, code):
    page.locator("[data-cr-search]").fill(code)
    button = page.locator(f'[data-cr-code="{code}"]')
    button.wait_for()
    page.locator("[data-cr-code]:visible").nth(1).wait_for(state="hidden")
    assert visible_codes(page) == [code]
    return button


def test_criteria_entry_points(site):
    for path in ("/", "/placement/"):
        assert 'href="/criteria/"' in html(site, path)
    assert 'href="/criteria/?dept=002212"' in html(site, "/d/002202/")
    former = html(site, "/d/006412/")
    assert 'href="/criteria/?dept=006422"' in former and 'href="/submit/?dept=006422"' in former
    assert "資訊工程學系" in former and "找不到能確認對應" not in former
    assert 'href="/submit/?dept=006412"' not in former


def test_actual_year_and_old_year_never_share_a_lookup_key(site, criteria):
    submit = json.loads((site / "static/data/submit/116.json").read_text(encoding="utf-8"))["rows"]
    placement = json.loads((site / "static/data/placement.json").read_text(encoding="utf-8"))
    rows = {r["code"]: r for r in criteria["rows"]}
    assert submit.keys() == rows.keys()
    for code, row in rows.items():
        assert row["now"]["order"] == submit[code]["order"]
        if row["status"] in ("same", "renamed") and len(row["previous"]) == 1:
            assert submit[code]["page"] == row["history"][0]["page"]
        else:
            assert "page" not in submit[code]
    for uid, ref in placement["criteria"].items():
        d = rows[ref["code"]]
        assert (ref["order"], ref["status"], ref["flags"]) == (d["now"]["order"], d["status"], d.get("flags", []))
        if uid.startswith("115:"):
            assert uid[4:] in d["previous"] and d["status"] in ("same", "renamed")
            assert placement["departments"][uid]["page"] in {item["page"] for item in d["history"]}
        else:
            assert uid == d["code"] and d["id"]
    assert placement["criteria"]["115:002342"]["code"] == "002332"
    assert "115:033252-音樂學系(A組)(鋼琴)" not in placement["criteria"]


def test_old_name_search_and_renamed_prediction_history(visit):
    page = visit("/criteria/")
    page.locator("[data-cr-search]").fill("政大資訊科學系")
    page.locator('[data-cr-code="006422"]').click()
    detail = page.locator("[data-cr-detail]")
    assert "尚未採用舊系名" not in detail.inner_text()
    assert detail.locator('a[href="/submit/?dept=006422"]').is_visible()
    detail.locator('a[href="/placement/?dept=116-006422"]').click()
    result = page.locator(".pl-result.is-single")
    assert "由「資訊科學系」更名，預測採用舊系名的歷年資料" in result.inner_text() and "新設" not in result.inner_text()
    assert "尚未採用" not in result.inner_text()
    assert result.locator('a[href="/d/006412/#criteria"]').count() == 1
    assert result.locator(".pl-rule").get_attribute("href") == "/criteria/?dept=006422"


def test_overlooked_filter_and_missing_classification(visit, criteria):
    page = visit("/criteria/")
    page.locator('[data-cr-change="overlooked"]').click()
    assert "109" in page.locator("[data-cr-count]").inner_text()
    assert page.locator("[data-cr-explain]").is_visible()
    search_for_code(page, "001462").click()
    assert "檢定與倍率相同" in page.locator("[data-cr-detail]").inner_text()
    page.locator("[data-cr-clear]").click()
    page.locator("[data-cr-group]").select_option("未分類")
    assert set(visible_codes(page)) <= {d["code"] for d in criteria["rows"] if not d["group"] or d["group"] == "未分類"}
    assert visible_codes(page)


def test_gone_is_a_separate_search_without_a_current_link(visit, criteria):
    page = visit("/criteria/", width=390)
    page.wait_for_selector("[data-cr-code]")
    past = page.locator("[data-cr-past]")
    past.locator("summary").click()
    old = criteria["gone"][0]
    past.locator("input").fill(old["code"])
    assert past.locator(f'a[href="/d/{old["page"]}/#criteria"]').is_visible()
    assert "不代表停招" in past.inner_text()
    assert not past.locator('a[href^="/placement/"], a[href^="/submit/"]').count()


def test_nulls_are_not_empty_rules(visit, server, criteria):
    page = visit("/privacy/")
    fake = {**criteria["rows"][0], "now": dict.fromkeys(("quota", "check", "stages", "order")),
            "missing": ["quota", "check", "stages", "order"], "flags": []}
    page.route("**/static/data/criteria.json*", lambda route: route.fulfill(json={**criteria, "rows": [fake]}))
    page.goto(server + "/criteria/?dept=" + fake["code"])
    page.wait_for_selector("[data-cr-now]")
    assert page.locator("[data-cr-now]").all_inner_texts() == ["尚未收錄，請查簡章"] * 4


@pytest.mark.parametrize("width", [390, 1280])
@pytest.mark.parametrize("color", ["light", "dark"])
def test_search_opens_one_detail_without_sending_scores_or_keywords(visit, width, color):
    page = visit("/criteria/", SCORES, width=width, height=844)
    page.emulate_media(color_scheme=color)
    page.wait_for_selector("[data-cr-code]")
    requests = []
    page.on("request", lambda r: requests.append(r.url) if r.resource_type in ("fetch", "xhr") else None)
    search = page.locator("[data-cr-search]")
    search.fill("臺大電機")
    result = page.locator('[data-cr-code="001572"]')
    result.wait_for()
    assert "001012" not in visible_codes(page)
    assert urlsplit(page.url).query == "" and "臺大電機" not in unquote(page.url)
    assert page.evaluate("document.body.scrollWidth <= innerWidth")
    result.press("Enter")
    detail = page.locator("[data-cr-detail]")
    detail.wait_for()
    text = detail.inner_text()
    for label in ("國立臺灣大學", "電機工程學系", "001572", "檢定", "倍率", "超篩", "頂標", "2.5"):
        assert label in text
    assert "名額增加" in text and "超篩分界不能直接套用" not in text
    assert "英+數A+自" in detail.locator('[data-cr-now="stages"]').inner_text()
    assert detail.locator('[data-cr-now="order"] li').all_inner_texts() == ["英+數A+自", "數A", "自", "英"]
    assert "96" in detail.locator('[data-cr-now="quota"]').inner_text()
    assert "94" in detail.locator('[data-cr-was="quota"]').inner_text()
    assert detail.locator('a[href="/d/001572/#criteria"]').is_visible()
    assert detail.locator('a[href="/placement/?dept=001572"]').is_visible()
    assert page.evaluate("document.body.scrollWidth <= innerWidth")
    assert urlsplit(page.url).query in ("", "dept=001572") and "臺大電機" not in unquote(page.url)
    assert stored(page) == SCORES
    assert not requests
    assert data_files(page) == ["/static/data/criteria.json"]
    if width == 390:
        page.locator("[data-cr-back]").click()
        result.wait_for()
        assert search.input_value() == "臺大電機"


@pytest.mark.parametrize("code,dept_id,title", [
    ("002212", "002202", "歷史學系"),
    ("002202", "116-002202", "英語學系(公費生)"),
])
def test_reused_code_round_trip(visit, code, dept_id, title):
    # 116 年英語系公費生用了歷史系原來的代碼。落點用頁面識別碼，查標準一律用當年碼。
    page = visit(f"/criteria/?dept={code}", width=390)
    detail = page.locator("[data-cr-detail]")
    detail.wait_for()
    assert title in detail.inner_text() and code in detail.inner_text()
    if code == "002212":
        assert detail.locator('a[href="/d/002202/#criteria"]').is_visible()
    else:
        assert "去年沒有這個組別" in detail.inner_text()
        assert detail.locator('a[href^="/d/"]').count() == 0
    detail.locator(f'a[href="/placement/?dept={dept_id}"]').click()
    result = page.locator(".pl-result.is-single")
    assert result.locator("h3").inner_text() == title
    assert result.get_attribute("data-uid") == code
    assert "/static/data/criteria.json" not in data_files(page)
    page.locator(f'a.pl-rule[href="/criteria/?dept={code}"]').click()
    detail.wait_for()
    assert title in detail.inner_text()


def test_filter_includes_added_and_unseen_without_claiming_a_new_program(visit, criteria):
    new_codes = {r["code"] for r in criteria["rows"] if r["status"] in ("added", "unseen")}
    page = visit("/criteria/")
    page.wait_for_selector("[data-cr-code]")
    page.locator('[data-cr-change="new"]').click()
    filtered = set(visible_codes(page))
    assert filtered and filtered <= new_codes
    search_for_code(page, "002202")
    # 有無核定紀錄都只說明去年找不到同名校系。
    for code in ("004692", "152072"):
        result = search_for_code(page, code)
        assert "新設" not in result.inner_text()
        result.click()
        detail = page.locator("[data-cr-detail]")
        text = detail.inner_text()
        assert "去年沒有同名" in text and "新設" not in text
        assert detail.locator('a[href^="/d/"], [data-cr-was]').count() == 0
    page.locator("[data-cr-search]").fill("")
    until(page, "document.querySelectorAll('[data-cr-code]').length > 1")
    page.locator('[data-cr-change=""]').click()
    assert set(visible_codes(page)) - new_codes


def test_shared_pocket_uses_the_history_page_id(visit, server):
    page = visit("/criteria/")
    page.wait_for_selector("[data-cr-code]")
    search_for_code(page, "002212").click()
    bookmark = page.locator('[data-pocket="002202"]:visible').first
    bookmark.click()
    assert bookmark.get_attribute("aria-pressed") == "true"
    assert page.evaluate("JSON.parse(localStorage.getItem('at.pocket'))") == ["002202"]
    page.locator("[data-cr-search]").fill("")
    until(page, "document.querySelectorAll('[data-cr-code]').length > 1")
    page.locator("[data-cr-pocket]").click()
    assert visible_codes(page) == ["002212"]
    page.goto(server + "/placement/?list=pocket")
    assert page.locator(".pl-result h3").inner_text() == "歷史學系"


def history_links(detail):
    return {a.get_attribute("href") for a in detail.locator('a[href^="/d/"]').all()}


def test_regrouped_shows_history_without_comparing_individual_fields(visit, criteria):
    row = next(r for r in criteria["rows"] if r["status"] == "regrouped" and len(r["history"]) == 1
               and r["history"][0]["code"] != r["code"] and r["now"]["quota"] is not None)
    page = visit("/criteria/?dept=" + row["code"])
    detail = page.locator("[data-cr-detail]")
    detail.wait_for()
    text = detail.inner_text()
    assert "分組調整" in text and "僅供參考" in text
    assert detail.locator("[data-cr-was]").count() == 0
    assert history_links(detail) == {f'/d/{row["history"][0]["page"]}/#criteria'}


def test_renamed_department_links_to_former_name_and_marks_download(visit):
    # 政大資工原為資科系。去年的 006422 是資科跨領域組，不能拿來比較。
    page = visit("/criteria/")
    page.locator('[data-cr-change="renamed"]').click()
    search_for_code(page, "006422").click()
    detail = page.locator("[data-cr-detail]")
    text = detail.inner_text()
    assert "資訊工程學系" in text and "資訊科學系" in text
    assert history_links(detail) == {"/d/006412/#criteria"}
    assert detail.locator('a[href="/placement/?dept=116-006422"]').is_visible()
    assert "自前標" in compact(detail, '[data-cr-now="check"]')
    assert "自均標" in compact(detail, '[data-cr-was="check"]')
    source = detail.locator('a[href$=".ods"]')
    assert urlsplit(source.get_attribute("href")).hostname == "ws.moe.edu.tw"
    assert "下載" in source.inner_text() and "ods" in source.inner_text().lower()


def compact(detail, selector):
    return re.sub(r"[\s:：]", "", detail.locator(selector).inner_text())


def without_prediction(visit, code):
    page = visit("/criteria/", width=390)
    page.wait_for_selector("[data-cr-code]")
    search_for_code(page, code).click()
    detail = page.locator("[data-cr-detail]")
    detail.wait_for()
    assert "尚未收錄" not in detail.inner_text()
    assert detail.locator('a[href^="/placement/?dept="], [data-pocket]').count() == 0
    assert page.evaluate("document.body.scrollWidth <= innerWidth")
    return detail


def test_apcs_uses_brochure_multipliers_and_keeps_incomplete_history_separate(visit):
    detail = without_prediction(visit, "002332")
    assert "資訊工程學系(APCS組)" in detail.inner_text()
    assert "倍率不變" not in detail.inner_text()
    check = compact(detail, '[data-cr-now="check"]')
    stages = compact(detail, '[data-cr-now="stages"]')
    assert "APCS識讀4" in check and "APCS實作3" in check
    for item in ("英10", "數A9", "APCS識讀5", "APCS實作5"):
        assert item in stages
    last = detail.locator('[data-cr-was="stages"]').inner_text()
    assert "不完整" in last or "未比較" in last
    assert history_links(detail) == {"/d/002342/#criteria"}


def test_split_history_does_not_guess_one_row(visit):
    detail = without_prediction(visit, "001082")
    assert "戲劇學系" in detail.inner_text()
    assert "17" in detail.locator('[data-cr-now="quota"]').inner_text()
    assert detail.locator("[data-cr-was]").count() == 0
    assert len(history_links(detail)) == 2
    detail.locator("details summary").click()
    assert detail.locator('a[href^="/d/"]:visible').count() == 2


@pytest.mark.parametrize("code", ["002042", "033222"])
def test_no_multiplier_differs_from_major_specific_multiplier(visit, code):
    detail = without_prediction(visit, code)
    stages = detail.locator('[data-cr-now="stages"]').inner_text()
    if code == "002042":  # 青年儲蓄帳戶組
        assert "檢定" in stages and "倍率" in stages and "主修" not in stages
    else:  # 音樂學系依主修另列
        assert "主修" in stages and "簡章" in stages and "只看檢定" not in stages
    order = detail.locator('[data-cr-now="order"]')
    assert "未列" in order.inner_text() and "超篩" in order.inner_text()
    assert order.locator("li").count() == 0


@pytest.mark.parametrize("code", ["001022", "001462"])
def test_order_warning_also_applies_when_only_the_tiebreak_changed(visit, criteria, code):
    # 臺大外文同時改了檢定、倍率與超篩，生傳只有超篩變動。
    row = next(r for r in criteria["rows"] if r["code"] == code)
    page = visit("/criteria/")
    page.locator('[data-cr-change="order"]').click()
    search_for_code(page, code).click()
    detail = page.locator("[data-cr-detail]")
    assert "超篩分界不能直接套用" in detail.inner_text()
    for year in ("now", "was"):
        assert detail.locator(f'[data-cr-{year}="order"] li').all_inner_texts() == row[year]["order"]
    if code == "001022":
        assert "數A" not in detail.locator('[data-cr-now="check"]').inner_text()
        assert "數A" in detail.locator('[data-cr-was="check"]').inner_text()
        assert "3倍" in compact(detail, '[data-cr-now="stages"]')
        assert "2.5倍" in compact(detail, '[data-cr-was="stages"]')
