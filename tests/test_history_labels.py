"""歷年對照的分類提示與摘要，應符合該系實際比到的關卡和學年。"""
import pytest

from test_site import SCORES, browser, server, site, until, visit  # noqa: F401


FULL = {k: 15 for k in ("國", "英", "數A", "數B", "自", "社")}


@pytest.mark.parametrize("code, tab, hint, diff, note, history", [
    # 師大物理國際組，自然剛好 13，數 A 以 12 高於門檻 10。
    ("002262", "above", "各關都達標，最後比到的一關高於門檻", "高 2",
     "你 12／門檻 10", "可比對 2 個學年，都高於門檻"),
    # 清大中文乙組，國英合計 26 同分，當年沒有進行超篩。
    ("011022", "tie", "最後比到的一關同分，請看各系的超篩註記", "同分",
     "該年未超篩", "可比對 5 個學年，都未高於門檻"),
    # 師大物理公費，只有 112、113、115 學年能比，並非最近三年。
    ("002272", "above", "各關都達標，最後比到的一關高於門檻", "高 4",
     "你 12／門檻 8", "可比對 3 個學年，有 1 年高於門檻"),
])
def test_history_labels(visit, code, tab, hint, diff, note, history):
    page = visit(f"/check/?year=115#{tab}", {**SCORES, "數B": 10}, width=390)
    selected = page.locator(f'[data-verdict-tabs] .vt-{tab}[aria-pressed="true"]')
    selected.wait_for()
    page.locator("[data-f-q]").fill(code)
    row = page.locator(f'[data-results] .result[href="/d/{code}/?year=115"]')
    row.wait_for()
    assert selected.get_attribute("title") == hint
    assert hint in page.locator("[data-tab-hint]").text_content()
    assert row.locator(".r-right").inner_text().strip() == diff
    detail = row.locator(".r-detail").inner_text()
    assert note in detail and history in detail


@pytest.mark.parametrize("query, code", [
    ("國立臺灣大學電機工程學系", "001572"),
    ("台大 電機", "001572"),
    ("臺大電機系", "001572"),
    ("中央大資工", "016242"),
    ("中山醫護理", "026182"),
])
def test_history_search_keeps_the_requested_school(visit, query, code):
    page = visit("/check/?year=115#above", FULL)
    page.wait_for_selector("[data-results] .result")
    page.locator("[data-f-q]").fill(query)
    until(page, "document.querySelectorAll('[data-results] .result').length === 1")
    assert page.locator("[data-results] .result").get_attribute("href") == f"/d/{code}/?year=115"


def test_history_search_matches_before_selecting_a_verdict(visit):
    page = visit("/check/?year=115#above", FULL, width=390)
    page.wait_for_selector("[data-results] .result")
    page.locator("[data-f-q]").fill("台大 法律")
    # 臺大三個組別均同分。高於頁應顯示空狀態，不可放寬比對而列出臺北大學。
    page.wait_for_selector("[data-results] .empty-state")
    assert page.locator(".vt-above .vt-count").inner_text() == "0"
    assert page.locator(".vt-tie .vt-count").inner_text() == "3"
    page.locator(".vt-tie").click()
    assert page.locator("[data-results] .r-school").all_inner_texts() == ["國立臺灣大學"] * 3


def test_history_search_uses_the_selected_year_code(visit):
    # 113 年的 002262 是師大物理公費，校系頁沿用 115 年的 002272。
    page = visit("/check/?year=113#above", FULL)
    page.wait_for_selector("[data-results] .result")
    page.locator("[data-f-q]").fill("002262")
    until(page, "document.querySelectorAll('[data-results] .result').length === 1")
    assert page.locator("[data-results] .result").get_attribute("href") == "/d/002272/?year=113"
