"""從校系頁收藏時，一律使用對應到落點結果的頁面識別碼。"""
import pytest

from test_site import PAGES, SCORES, browser, forecast, server, site, until, visit  # noqa: F401


@pytest.mark.parametrize("uid", ["002212", "115:001082-女", "115:033252-音樂學系(A組)(鋼琴)"])
def test_pocket_from_department_opens_the_right_forecast(visit, forecast, uid):
    code = forecast[uid]["page"]
    page = visit(f"/d/{code}/", SCORES, 390, 844)
    bookmark = page.locator(".dept-pocket [data-pocket]")
    bookmark.wait_for()
    title = page.locator("h1.f-value").inner_text()
    assert bookmark.get_attribute("data-pocket") == code
    assert bookmark.get_attribute("aria-pressed") == "false"
    assert title in bookmark.get_attribute("aria-label")
    if uid == "002212":
        # 歷史學系的校系頁代碼今年由另一個系組使用，瀏覽舊學年仍應收藏歷史學系。
        assert code == "002202"
        page.locator('[data-year-tab="113"]').click()
    bookmark.click()
    assert bookmark.get_attribute("aria-pressed") == "true"
    assert bookmark.inner_text() == "已收藏"
    assert page.evaluate("JSON.parse(localStorage.getItem('at.pocket'))") == [code]
    assert not page.evaluate("performance.getEntriesByType('resource').some(r => r.name.includes('placement.json'))")
    page.get_by_role("link", name="查看口袋名單").click()
    page.wait_for_selector(".pl-result")
    assert page.locator(".pl-result").count() == 1
    assert page.locator(".pl-result").get_attribute("data-uid") == uid
    assert page.locator(".pl-result h3").inner_text() == title


def test_department_pocket_syncs_across_tabs_without_scores(visit, server):
    page = visit("/d/001012/")
    button = page.locator(".dept-pocket [data-pocket]")
    button.click()
    other = page.context.new_page()
    other.goto(server + "/placement/?dept=001012")
    other_button = other.locator('.pl-result.is-single [data-pocket="001012"]')
    other_button.wait_for()
    assert other_button.get_attribute("aria-pressed") == "true"
    other_button.click()
    until(page, "document.querySelector('.dept-pocket [data-pocket]').getAttribute('aria-pressed') === 'false'")
    assert button.inner_text() == "放進口袋"
    other.close()


def test_department_without_verified_prediction_has_no_bookmark(visit, site):
    code = next(path.parent.name for path, text in PAGES.items()
                if path.parent.parent == site / "d" and 'class="placement-none"' in text)
    page = visit(f"/d/{code}/")
    page.wait_for_selector(".crumbs button")
    assert page.locator(".placement-none").is_visible()
    assert page.locator(".dept-pocket, [data-pocket]").count() == 0
