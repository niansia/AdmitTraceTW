"""六志願和既有落點、口袋的實際瀏覽流程。"""
import json

import pytest

from test_site import SCORES, browser, server, site, until, visit  # noqa: F401


def order(page):
    return page.evaluate("JSON.parse(localStorage.getItem('at.plan.116') || '[]')")


def test_matches_are_year_specific(site):
    table = json.loads((site / "static/data/second-stage.json").read_text(encoding="utf-8"))
    matches = table["matches"]
    assert len(table["departments"]) == 2240
    assert sum(len(k) == 6 for k in matches) == 2008
    assert matches["002212"] == "002212"
    assert matches["115:002342"] == "002332"
    assert matches["115:001082-女"] == matches["115:001082-男"] == "001082"
    assert matches["115:033252-音樂學系(A組)(鋼琴)"] == "033222"
    assert "115:033252-音樂學系(A組)(擊樂)" not in matches
    assert "115:020312" not in matches  # 今年同碼為資安組，不可借用
    assert matches["115:035172"] == "035152"
    assert matches["115:006432"] == "006442"


@pytest.mark.parametrize("width,color", [(390, "light"), (1280, "dark")])
def test_plan_flow(visit, width, color):
    page = visit("/placement/?dept=002202", SCORES, width=width)
    page.emulate_media(color_scheme=color)
    page.wait_for_selector(".pn-entry .pn-facts")
    assert "800 元" in page.locator(".pn-entry").inner_text()
    page.locator(".pn-entry [data-plan-add]").click()
    assert order(page) == ["002202"]
    page.locator(".pn-entry a[href='#plan']").click()
    page.wait_for_selector("#plan .pn-choice")
    page.locator(".pn-head select").select_option("all")
    q = page.locator(".pn-picker input")
    for code in ["046012", "046022", "001012", "001572", "007252"]:
        q.fill(code)
        page.locator(".pn-picker [data-plan-add]").first.click()
    assert page.locator(".pn-choice").count() == 6
    assert "可能撞期" in page.locator(".pn-issues").inner_text()
    assert "限擇一組" in page.locator(".pn-issues").inner_text()
    q.fill("001022")
    assert page.locator(".pn-picker button[data-plan-add]").first.is_disabled()
    page.locator(".pn-choice [data-step='1']").first.click()
    assert order(page)[1] == "002202"
    page.reload()
    page.wait_for_selector("#plan .pn-facts")
    assert page.locator(".pn-choice").count() == 6
    page.locator("[data-mode='compare']").click()
    assert page.locator(".pn-scroll thead th").count() == 7
    assert "歷史學系" in page.locator(".pn-scroll").inner_text()
    assert page.evaluate("document.body.scrollWidth <= innerWidth")
    page.locator("[data-mode='dates']").click()
    days = page.locator(".pn-agenda time").evaluate_all("els=>els.map(el=>el.dateTime)")
    assert len(days) > 2 and days == sorted(set(days))
    assert "甄試候選日" in page.locator(".pn-agenda").inner_text()
    with page.expect_download() as csv:
        page.locator(".pn-downloads button").first.click()
    content = csv.value.path().read_text(encoding="utf-8-sig")
    assert "116-002212" in content and "dept=002202" in content and "116-002202" not in content
    assert "限擇一組" in content and "可能撞期" in content
    with page.expect_download() as ics:
        page.locator(".pn-downloads button").last.click()
    events = ics.value.path().read_bytes()
    assert b"DTSTART;VALUE=DATE:20270515" in events and b"DTEND;VALUE=DATE:20270516" in events
    assert all(len(line) <= 75 for line in events.split(b"\r\n"))
    page.locator("[data-mode='order']").click()
    page.locator(".pn-choice [data-step='0']").nth(1).click()
    assert "002202" not in order(page)
    assert page.evaluate("JSON.parse(localStorage.getItem('at.pocket')).includes('002202')")


def test_no_forecast_and_same_code(visit):
    page = visit("/placement/#plan", width=350)
    until(page, "document.querySelector('.pn-head select')?.value === 'all'")
    q = page.locator(".pn-picker input")
    q.fill("002042")
    page.locator(".pn-picker [data-plan-add]").first.click()
    assert order(page) == ["116-stage-002042"]
    assert "無一階預測" in page.locator(".pn-choice").inner_text()
    q.fill("001082")
    page.locator(".pn-picker [data-plan-add]").first.click()
    assert "同碼已選" in page.locator(".pn-results").inner_text()
    assert len(order(page)) == 2
    page.reload()
    until(page, "document.querySelectorAll('.pn-choice').length === 2")
    assert page.evaluate("document.body.scrollWidth <= innerWidth")
    page.goto(page.url.split("/placement/")[0] + "/placement/?list=pocket")
    page.locator("[data-pl-pocket-clear]").click()
    assert order(page) == ["116-stage-002042"]
    page.locator("[data-pl-pocket-clear]").click()
    assert len(order(page)) == 2


def test_pocket_from_dept_and_score_updates(visit, server):
    page = visit("/d/001572/", width=390)
    page.locator(".dept-pocket [data-pocket]").click()
    page.get_by_role("link", name="排六志願").click()
    page.locator(".pn-picker [data-plan-add]:enabled").first.click()
    assert "劃卡後計算" in page.locator(".pn-choice").inner_text()
    other = page.context.new_page()
    other.goto(server + "/d/001572/")
    other.evaluate("localStorage.setItem('at.scores',JSON.stringify({英:14,數A:15,自:15,國:15}))")
    until(page, "document.querySelector('.pn-choice').innerText.includes('81.6%')")
    other.locator(".dept-pocket [data-pocket]").click()
    until(page, "document.querySelectorAll('.pn-choice').length === 0")
    assert not order(page)
    other.locator(".dept-pocket [data-pocket]").click()
    assert not order(page)
    other.close()


def test_plan_data_is_lazy_and_failure_preserves_scores_and_order(browser, server):
    context = browser.new_context(viewport={"width": 390, "height": 844}, is_mobile=True)
    page = context.new_page()
    page.set_default_timeout(8000)
    page.goto(server + "/privacy/")
    page.evaluate("""s => {
        localStorage.setItem('at.placement-note', '1');
        localStorage.setItem('at.scores', JSON.stringify(s));
        localStorage.setItem('at.plan.116', JSON.stringify(['116-stage-002042', '001012']));
        localStorage.setItem('at.pocket', JSON.stringify(['001012']));
    }""", SCORES)
    requests = []
    def respond(route):
        requests.append(route.request.url)
        if len(requests) == 1:
            route.fulfill(status=503, body="")
        else:
            route.continue_()
    page.route("**/second-stage.json", respond)
    try:
        page.goto(server + "/placement/")
        page.wait_for_selector(".pl-result")
        assert not requests
        page.locator(".folio a[href='#plan']").click()
        page.wait_for_selector(".pn-issues button")
        assert page.locator(".pn-choice [data-step='0']").is_disabled()
        assert order(page) == ["116-stage-002042", "001012"]
        page.locator(".pn-issues button").click()
        until(page, "document.querySelectorAll('.pn-choice').length === 2")
        assert len(requests) == 2 and page.evaluate("JSON.parse(localStorage.getItem('at.scores'))") == SCORES
    finally:
        context.close()
