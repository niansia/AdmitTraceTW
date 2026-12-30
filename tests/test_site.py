"""建一份完整網站，檢查頁面之間的連結，再用瀏覽器走一遍考生的操作流程。

    python -m pytest -p no:cacheprovider -q tests/test_site.py

建到測試的暫存資料夾，不碰 dist/。沒有安裝 Playwright 時只跑靜態檢查。
"""
import functools
import http.server
import json
import re
import sys
import threading
from html import unescape
from pathlib import Path
from urllib.parse import unquote, urlsplit

import pytest

ROOT = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(ROOT / "tools"), str(ROOT / "tools/placement")]
import build  # noqa: E402

DOMAIN = "https://site.example.test"
# 建站時寫出的每一頁。防毒軟體會掃描剛寫好的檔案，三千多頁重新讀一次要兩分多鐘，所以留一份在記憶體。
PAGES = {}
SCORES = {"國": 13, "英": 13, "數A": 12, "自": 13, "社": 11}


@pytest.fixture(scope="module")
def site(tmp_path_factory):
    out = tmp_path_factory.mktemp("site") / "dist"
    write = build.write

    def remember(path, text):
        write(path, text)
        if path.suffix == ".html":
            PAGES[path] = text

    with pytest.MonkeyPatch.context() as patch:
        patch.setattr(build, "DIST", out)
        patch.setattr(build, "write", remember)
        patch.setenv("SITE_URL", DOMAIN + "/")
        build.main()
    return out


@pytest.fixture(scope="module")
def forecast(site):
    """預測數值用原始檔，page 用建站時核對過、實際寫進網站的對應。"""
    raw = json.loads((ROOT / "data/placement/116.json").read_text(encoding="utf-8"))["departments"]
    built = json.loads((site / "static/data/placement.json").read_text(encoding="utf-8"))["departments"]
    assert raw.keys() == built.keys()
    return {uid: {k: v for k, v in row.items() if k != "page"} | {k: v for k, v in built[uid].items() if k == "page"}
            for uid, row in raw.items()}


def html(site, path):
    return PAGES[site / path.strip("/") / "index.html"]


# ── 靜態檢查 ─────────────────────────────────────────────

def test_department_pages_link_only_to_verified_predictions(site, forecast):
    """入口必須等於建置時核對過的 page 對應，沒有預測的校系要說明原因。"""
    pages = {row["page"] for row in forecast.values() if "page" in row}
    linked = set()
    for path, text in PAGES.items():
        if path.parent.parent != site / "d":
            continue
        path = path.parent
        found = re.findall(r'href="/placement/\?dept=([^"]+)"', text)
        assert found == ([path.name] if path.name in pages else []), path.name
        assert ("查看本系落點分析" in text) == bool(found)
        assert ('class="placement-none"' in text) == (not found)
        linked.update(found)
    assert linked == pages and len(pages) == 1908


def test_reused_codes_point_to_their_own_page(site, forecast):
    # 116 年的 002202 是英語學系公費生，歷年的 /d/002202/ 是歷史學系（116 年改用 002212）
    assert "page" not in forecast["002202"]
    assert forecast["002212"]["page"] == "002202"
    assert '<h1 class="f-value">歷史學系</h1>' in html(site, "/d/002202/")


def test_list_pages_carry_their_own_filter(site):
    assert 'href="/placement/?school=001"' in html(site, "/s/001/")
    assert 'href="/placement/?group=it"' in html(site, "/g/it/")
    majors = [p for p in (site / "m").iterdir() if f'href="/placement/?major={p.name}"' in html(site, f"/m/{p.name}/")]
    assert len(majors) > 50


def test_home_keeps_history_and_forecast_apart(site):
    text = html(site, "/")
    past, nxt = text.index('class="path path-past"'), text.index('class="path path-next"')
    assert past < nxt
    assert "對照歷年" in text[past:nxt] and "估算今年" in text[nxt:nxt + 600]
    for href in ("/check/", "/placement/", "/over/", "/intro/", "/advice/"):
        assert f'href="{href}' in text
    # 完整落點資料只有落點頁會抓
    for page in ("/", "/d/001012/", "/s/001/"):
        assert "placement.json" not in html(site, page)


def test_domain_is_applied_everywhere_and_nothing_is_hard_coded(site):
    sitemap = (site / "sitemap.xml").read_text(encoding="utf-8")
    listed = set(re.findall(r"<loc>([^<]+)</loc>", sitemap))
    assert {f"{DOMAIN}/", f"{DOMAIN}/placement/", f"{DOMAIN}/over/", f"{DOMAIN}/d/001012/"} <= listed
    assert not any("?" in url or "/report/" in url for url in listed)
    assert f"Sitemap: {DOMAIN}/sitemap.xml" in (site / "robots.txt").read_text(encoding="utf-8")
    canonical = set()
    assert len(PAGES) == sum(1 for _ in site.rglob("*.html"))
    for path, text in PAGES.items():
        assert "localhost" not in text and "127.0.0.1" not in text, path
        found = re.findall(r'<link rel="canonical" href="([^"]+)">', text)
        assert len(found) + text.count('content="noindex"') == 1, path
        canonical.update(found)
        assert f'content="{DOMAIN}/static/img/og.png"' in text
        assert re.search(r'<meta name="description" content="[^"]+">', text)
    assert canonical == listed
    for path in [*site.rglob("*.js"), *site.rglob("*.css")]:
        assert "localhost" not in path.read_text(encoding="utf-8"), path


def test_every_internal_link_and_anchor_exists(site):
    ids, links = {}, {}
    for path, text in PAGES.items():
        if path.name != "index.html":
            continue
        page = "/" + path.parent.relative_to(site).as_posix().strip(".") + "/"
        found = re.findall(r'\sid="([^"]+)"', text)
        assert len(found) == len(set(found)), page
        ids[page.replace("//", "/")] = set(found)
        for href in re.findall(r'(?:href|src)="(/[^"]*|#[^"]+)"', text):
            links.setdefault(unescape(href), page.replace("//", "/"))
    missing = []
    for href, page in links.items():
        url = urlsplit(href)
        path = unquote(url.path) or page
        if path.endswith("/"):
            if path not in ids or (url.fragment and unquote(url.fragment) not in ids[path]):
                missing.append((page, href))
        elif not (site / path.lstrip("/")).is_file():
            missing.append((page, href))
    assert not missing


# ── 瀏覽器操作 ───────────────────────────────────────────

@pytest.fixture(scope="module")
def server(site):
    """和正式主機一樣送出 _headers 的安全性標頭，才測得到內容安全政策有沒有擋到自己的功能。"""
    rules = [line.strip().split(": ", 1) for line in (site / "_headers").read_text(encoding="utf-8")
             .split("/static/js/*")[0].splitlines()[1:] if line.strip()]

    class Handler(http.server.SimpleHTTPRequestHandler):
        def end_headers(self):
            for key, value in rules:
                self.send_header(key, value)
            super().end_headers()

        def log_message(self, *args):
            pass

    httpd = http.server.ThreadingHTTPServer(("127.0.0.1", 0), functools.partial(Handler, directory=str(site)))
    threading.Thread(target=httpd.serve_forever, daemon=True).start()
    yield f"http://127.0.0.1:{httpd.server_address[1]}"
    httpd.shutdown()


@pytest.fixture(scope="module")
def browser():
    api = pytest.importorskip("playwright.sync_api")
    with api.sync_playwright() as p:
        try:
            chromium = p.chromium.launch()
        except api.Error as error:
            pytest.skip(f"沒有可用的 Chromium：{error}")
        yield chromium
        chromium.close()


@pytest.fixture
def visit(browser, server):
    """開新的瀏覽環境。結束時檢查沒有程式錯誤、沒有外部請求，級分也沒有跑進網址。"""
    contexts, problems, requests = [], [], []

    def start(path="/", scores=None, width=1280, height=900):
        context = browser.new_context(viewport={"width": width, "height": height}, has_touch=width < 700, is_mobile=width < 700)
        contexts.append(context)
        page = context.new_page()
        page.set_default_timeout(8000)
        page.on("pageerror", lambda e: problems.append(str(e)))
        page.on("console", lambda m: problems.append(m.text) if m.type == "error" else None)
        page.on("request", lambda r: requests.append((r.method, r.url, r.post_data)))
        page.goto(server + "/privacy/")
        if scores:
            page.evaluate("s => localStorage.setItem('at.scores', JSON.stringify(s))", scores)
        page.goto(server + path)
        return page

    yield start
    for context in contexts:
        context.close()
    assert not problems
    allowed = {"dept", "school", "group", "major", "band", "sort", "page", "list", "year", "tag", "reports", "trust", "confirmed", "v"}
    for method, url, body in requests:
        assert method == "GET" and body is None and url.startswith((server, "data:", "blob:")), url
        query = dict(part.split("=", 1) for part in urlsplit(url).query.split("&") if part)
        assert query.keys() <= allowed, url


def until(page, condition):
    """等到條件成立。wait_for_function 會被內容安全政策擋下，所以自己輪詢。"""
    for _ in range(100):
        if page.evaluate(condition):
            return
        page.wait_for_timeout(50)
    raise AssertionError(f"等不到：{condition}")


def stored(page):
    return page.evaluate("JSON.parse(localStorage.getItem('at.scores') || '{}')")


def mark(page, subject, value):
    page.locator(f'.se-row[data-subj="{subject}"] .bubble').nth(value).click()


def test_flow_home_to_placement_to_department_and_back(visit):
    page = visit("/")
    for subject, value in SCORES.items():
        mark(page, subject, value)
    page.locator('.path-next, .path-next a').first.click()
    page.wait_for_selector(".pl-result")
    assert stored(page) == SCORES
    page.locator("[data-pl-group]").select_option("it")
    page.locator('[data-pl-band="3"]').click()
    names = page.locator(".pl-result h3").all_inner_texts()
    assert names and "group=it" in page.url and "band=3" in page.url
    page.locator(".pl-open").first.click()
    page.locator('.pl-result a[href^="/d/"]', has_text="歷年門檻").first.click()
    page.wait_for_selector("#criteria")
    assert stored(page) == SCORES
    page.locator(".crumb-back").click()
    page.wait_for_selector(".pl-result")
    assert page.locator(".pl-result h3").all_inner_texts() == names
    assert page.locator('[data-pl-band="3"]').get_attribute("aria-pressed") == "true"
    assert page.locator(".pl-open").first.get_attribute("aria-expanded") == "true"


def test_flow_department_to_its_own_prediction(visit):
    page = visit("/d/002202/")   # 歷史學系；116 年同號的是英語學系公費生
    page.get_by_role("link", name=re.compile("查看本系落點分析")).click()
    page.wait_for_selector(".pl-result.is-single")
    assert page.locator(".pl-result h3").inner_text() == "歷史學系"
    assert "002212" in page.locator(".pl-id small").inner_text()
    # 還沒劃卡時保留目標校系，劃完直接看到結果
    assert page.locator(".pl-result").get_attribute("data-status") == "blank"
    for subject, value in {**SCORES, "社": 13}.items():
        mark(page, subject, value)
    page.wait_for_selector('.pl-result[data-status="ok"]')
    assert page.locator(".pl-result h3").inner_text() == "歷史學系"
    page.reload()
    page.wait_for_selector('.pl-result[data-status="ok"]')
    assert page.locator(".pl-result").count() == 1
    page.locator("[data-pl-all]").click()
    until(page, "document.querySelectorAll('.pl-result').length === 20")
    assert "dept=" not in page.url and page.locator(".pl-result").count() == 20
    page.go_back()
    page.wait_for_selector(".pl-result.is-single")
    assert page.locator(".pl-result h3").inner_text() == "歷史學系"


@pytest.mark.parametrize("uid", ["115:001082-男", "115:001082-女", "115:033252-音樂學系(A組)(鋼琴)", "115:033252-音樂學系(A組)(小號)",
                                 "002212", "001012"])
def test_gender_music_and_moved_codes_open_the_right_group(visit, forecast, uid):
    row = forecast[uid]
    page = visit(f"/placement/?dept={row['page']}", SCORES)
    page.wait_for_selector(".pl-result.is-single")
    assert page.locator(".pl-result").get_attribute("data-uid") == uid
    title = page.locator(".pl-result h3").inner_text()
    page.get_by_role("link", name="← 回校系頁").click()
    page.wait_for_selector("h1.f-value")
    assert page.locator("h1.f-value").inner_text() == title


def test_new_group_without_page_keeps_major_link(visit):
    page = visit("/placement/?dept=116-002202", SCORES)
    page.wait_for_selector(".pl-result.is-single")
    assert page.locator(".pl-result h3").inner_text() == "英語學系(公費生)"
    assert page.locator('.pl-result a[href^="/d/"]').count() == 0
    page.locator('.pl-intro a[href^="/m/"]').click()
    page.wait_for_selector("h1")
    page.locator(".crumb-back").click()
    page.wait_for_selector(".pl-result.is-single")
    assert page.locator(".pl-result h3").inner_text() == "英語學系(公費生)"


def test_joint_group_links_to_the_departments_it_covers(visit):
    page = visit("/placement/?dept=116-007292", SCORES)
    page.wait_for_selector(".pl-covers")
    names = page.locator(".pl-covers a").all_inner_texts()
    assert len(names) == 6 and "護理學系" in names
    page.locator(".pl-covers a", has_text="護理學系").click()
    page.wait_for_selector("#intro")
    assert page.locator("h1.f-value").inner_text() == "護理學系"


@pytest.mark.parametrize("target", ["000000", "002202-9", "116-002212x", "%3Cimg%20src=x%3E"])
def test_unknown_department_explains_and_recovers(visit, target):
    page = visit(f"/placement/?dept={target}", SCORES)
    page.wait_for_selector(".empty-state")
    assert "找不到這個系組" in page.locator("[data-pl-status]").inner_text()
    assert page.locator(".pl-result").count() == 0
    page.locator(".empty-state button").click()
    page.wait_for_selector(".pl-result")
    assert "dept=" not in page.url


def test_list_state_survives_back_forward_and_reload(visit):
    page = visit("/placement/?school=001", SCORES, 390, 844)
    page.wait_for_selector(".pl-result")
    page.locator("[data-pl-sort]").select_option("middle")
    page.locator("[data-pl-next]").click()
    until(page, "location.search.includes('page=2')")
    first = page.locator(".pl-result").first.get_attribute("data-uid")
    page.locator(".pl-open").nth(6).click()
    page.locator(".pl-result").nth(6).locator('a[href*="#intro"]').click()
    page.wait_for_selector("h1.f-value")
    page.go_back()
    page.wait_for_selector(".pl-result")
    page.wait_for_timeout(400)
    assert page.locator(".pl-result").first.get_attribute("data-uid") == first
    assert page.locator("[data-pl-sort]").input_value() == "middle"
    assert page.locator(".pl-open").nth(6).get_attribute("aria-expanded") == "true"
    top = page.locator(".pl-result").nth(6).evaluate("el => el.getBoundingClientRect().bottom")
    assert 0 < top < 1500      # 捲動位置回到剛才那一筆附近
    page.reload()
    page.wait_for_selector(".pl-result")
    assert page.locator(".pl-result").first.get_attribute("data-uid") == first
    page.go_back()
    until(page, "!location.search.includes('page=2')")
    assert page.locator(".pl-result").first.get_attribute("data-uid") != first


def test_search_text_stays_out_of_the_address(visit):
    page = visit("/placement/", SCORES)
    page.wait_for_selector(".pl-result")
    page.locator("[data-pl-search]").fill("臺大電機")
    until(page, "document.querySelectorAll('.pl-result').length < 20")
    assert urlsplit(page.url).query == ""
    # 點頁內錨點不能把條件弄丟
    page.get_by_role("link", name="機率怎麼看").click()
    page.wait_for_timeout(200)
    assert page.locator("[data-pl-search]").input_value() == "臺大電機"
    page.go_back()
    page.wait_for_timeout(200)
    assert page.locator("[data-pl-search]").input_value() == "臺大電機"
    page.locator(".pl-result .pl-open").first.click()
    page.locator('.pl-result a[href*="#criteria"]').first.click()
    page.wait_for_selector("h1.f-value")
    page.go_back()
    page.wait_for_selector(".pl-result")
    assert page.locator("[data-pl-search]").input_value() == "臺大電機"


def test_flow_from_group_list_through_department_and_back(visit):
    page = visit("/g/it/", SCORES)
    page.locator("[data-table-filter]").fill("資訊管理")
    page.locator("[data-table-sort]").select_option("name")
    page.wait_for_timeout(200)
    rows = page.locator("[data-sortable] tbody tr:visible a").all_inner_texts()
    assert rows and "sort=name" in page.url and "%" not in urlsplit(page.url).query
    page.locator("[data-sortable] tbody tr:visible a").first.click()
    page.wait_for_selector("h1.f-value")
    page.locator(".placement-link").first.click()
    page.wait_for_selector(".pl-result.is-single")
    page.go_back()
    page.wait_for_selector("h1.f-value")
    page.locator(".crumb-back").click()
    page.wait_for_selector("[data-sortable]")
    page.wait_for_timeout(300)
    assert page.locator("[data-table-filter]").input_value() == "資訊管理"
    assert page.locator("[data-sortable] tbody tr:visible a").all_inner_texts() == rows


def test_flow_from_history_check_to_this_year(visit):
    page = visit("/check/", SCORES)
    page.wait_for_selector(".result")
    page.locator("[data-f-group]").select_option("資訊")
    page.locator(".vt-below").click()
    kept = page.locator(".result .r-name").first.inner_text()
    page.locator(".result").first.click()
    page.wait_for_selector("h1.f-value")
    page.locator(".crumb-back").click()
    page.wait_for_selector(".result")
    assert page.locator(".result .r-name").first.inner_text() == kept
    assert page.locator(".vt-below").get_attribute("aria-pressed") == "true"
    page.locator('.mode-switch a[href="/placement/"]').click()
    page.wait_for_selector(".pl-result")
    assert stored(page) == SCORES


def test_scores_stay_in_sync_after_back_and_across_tabs(visit):
    page = visit("/check/", SCORES)
    page.wait_for_selector(".result")
    page.goto(page.url.split("/check/")[0] + "/placement/?dept=001012")
    page.wait_for_selector(".pl-result.is-single")
    mark(page, "國", 15)
    assert stored(page)["國"] == 15
    page.go_back()
    page.wait_for_selector(".result")
    assert page.locator('.se-row[data-subj="國"] .se-val').inner_text() == "15"
    other = page.context.new_page()
    other.goto(page.url)
    other.wait_for_selector(".result")
    mark(other, "英", 9)
    until(page, "document.querySelector('.se-row[data-subj=\"英\"] .se-val').textContent === '9'")


def test_missing_and_failed_checks(visit):
    # 國 15、英 12、社 13 的純倍率接近 96%，但檢定還要數 A 或數 B，不能直接給機率
    page = visit("/placement/?dept=001012", {"國": 15, "英": 12, "社": 13})
    page.wait_for_selector('.pl-result[data-status="missing"]')
    assert "數學 A 或數學 B" in page.locator(".pl-hint").inner_text()
    assert page.locator(".pl-odds strong").count() == 0
    mark(page, "數B", 5)
    page.wait_for_selector('.pl-result[data-status="ok"]')
    assert page.locator(".pl-odds strong").inner_text() == "95.9%"
    mark(page, "國", 11)
    page.wait_for_selector('.pl-result[data-status="failed"]')
    assert "檢定須達 12 級分" in page.locator(".pl-hint").inner_text()
    assert page.locator(".pl-odds strong").count() == 0


def test_over_reports_and_intro_links_open(visit, forecast):
    page = visit("/placement/?dept=001572", SCORES)
    page.wait_for_selector(".pl-reports li")
    assert "回報" in page.locator(".pl-tie").inner_text()
    page.locator(".pl-reports a").first.click()
    page.wait_for_selector('[id^="over-"]:visible')
    assert "year=" in page.url
    page.go_back()
    page.wait_for_selector(".pl-intro")
    page.locator('.pl-intro a[href="/d/001572/#intro"]').click()
    page.wait_for_selector("#intro")
    assert page.locator("#intro").evaluate("el => el.getBoundingClientRect().top") < 900


def test_pocket_list(visit):
    page = visit("/placement/", SCORES)
    page.wait_for_selector(".pl-result")
    assert page.locator("[data-pl-pocket]").is_hidden()
    for i in (0, 2):
        page.locator(".pocket").nth(i).click()
    page.locator("[data-pl-pocket]").click()
    until(page, "document.querySelectorAll('.pl-result').length === 2")
    assert "list=pocket" in page.url
    page.reload()
    until(page, "document.querySelectorAll('.pl-result').length === 2")
    page.locator("[data-pl-pocket-clear]").click()
    assert page.evaluate("localStorage.getItem('at.pocket')") is None
    page.reload()
    page.locator(".empty-state button", has_text="看完整清單").click()
    until(page, "document.querySelectorAll('.pl-result').length === 20")


def test_displayed_probabilities_match_the_model(visit, forecast):
    """畫面上的數字逐筆和原始預測程式比對，介面改版不能動到機率。"""
    pytest.importorskip("numpy")
    import predict
    full = {**SCORES, "數B": 10}
    page = visit("/placement/?sort=middle", full)
    page.wait_for_selector(".pl-result")
    seen = 0
    for _ in range(12):
        shown = page.locator(".pl-result").evaluate_all(
            "els => els.map(e => [e.dataset.uid, e.dataset.status, e.querySelector('.pl-odds strong')?.textContent])")
        for uid, status, text in shown:
            if status != "ok":
                continue
            expected = predict.chance(forecast[uid], full)
            if text.startswith(("<0.1", ">99.9")):
                assert expected < 0.0010001 if text[0] == "<" else expected > 0.9989999
            else:
                assert abs(float(text.strip("<>%")) - 100 * expected) <= 0.0500001, uid
                seen += 1
        page.locator("[data-pl-next]").click()
    assert seen > 200


@pytest.mark.parametrize("width", [320, 390, 768, 1440])
def test_no_sideways_scroll(visit, width):
    page = visit("/", SCORES, width, 900)
    base = page.url
    for path in ("", "placement/", "placement/?dept=001012", "check/", "over/", "d/001572/", "g/it/", "intro/", "advice/",
                 "data/", "privacy/", "submit/", "report/"):
        page.goto(base + path)
        page.wait_for_timeout(150)
        assert page.evaluate("document.documentElement.scrollWidth - innerWidth") <= 0, path


@pytest.mark.parametrize("path", ["/placement/?dept=001012", "/check/"])
@pytest.mark.parametrize("scores", [SCORES, None])
def test_page_does_not_jump_when_data_arrives(visit, path, scores):
    page = visit("/privacy/", scores, 390, 844)
    page.add_init_script("""window.jumps = 0; new PerformanceObserver(list => {
        for (const e of list.getEntries()) if (!e.hadRecentInput) jumps += e.value;
    }).observe({ type: 'layout-shift', buffered: true });""")
    page.route("**/static/data/*.json", lambda route: (page.wait_for_timeout(250), route.continue_()))
    page.goto(page.url.split("/privacy/")[0] + path)
    until(page, "!document.querySelector('.is-loading')")
    page.wait_for_timeout(300)
    assert page.evaluate("jumps") < 0.1


def test_keyboard_can_open_a_result(visit):
    page = visit("/placement/?school=001", SCORES)
    page.wait_for_selector(".pl-result")
    page.locator(".pl-open").first.focus()
    page.keyboard.press("Enter")
    assert page.locator(".pl-open").first.get_attribute("aria-expanded") == "true"
    page.keyboard.press("Tab")
    assert page.evaluate("document.activeElement.matches('.pocket, .pl-panel a')")


def test_failed_download_offers_retry(visit, browser, server):
    context = browser.new_context()
    page = context.new_page()
    page.route("**/placement.json*", lambda route: route.abort())
    page.goto(server + "/placement/")
    retry = page.get_by_role("button", name="重新載入")
    retry.wait_for()
    page.unroute("**/placement.json*")
    retry.click()
    page.wait_for_selector(".pl-result")
    context.close()
