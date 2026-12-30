"""從學校頁回首頁時，搜尋文字與清單必須一致。"""
import pytest

from test_site import browser, server, site, until, visit  # noqa: F401


@pytest.mark.parametrize("width", [390, 1440])
def test_home_restores_school_filter(visit, width):
    page = visit("/", width=width, height=844)
    page.get_by_role("tab", name="學校").click()
    field = page.locator("[data-school-filter]")
    rows = page.locator("#schools .idx:visible")
    total = rows.count()
    field.fill("成大")
    assert rows.count() == 1 and "國立成功大學" in rows.inner_text()
    rows.click()
    page.wait_for_selector("[data-sortable]")
    page.go_back()
    until(page, "document.querySelector('#tab-schools[aria-selected=true]')")
    assert page.url.endswith("/#schools")
    assert field.input_value() == "成大"
    assert rows.count() == 1 and "國立成功大學" in rows.inner_text()

    # 清除後再重新整理，先前的條件不能重新出現。
    field.fill("")
    page.reload()
    until(page, "document.querySelector('#tab-schools[aria-selected=true]')")
    assert field.input_value() == "" and rows.count() == total > 1
