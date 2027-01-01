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
    # test_security 共用這個 fixture，每個測試模組的索引只收本次建置。
    PAGES.clear()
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


def test_owner_letter_has_its_own_page_and_is_linked_from_home(site):
    import pages
    hello, *parts, sign = pages.letter()
    text, home = html(site, "/letter/"), html(site, "/")
    assert hello.startswith("各位") and sign == "站長 Niansia" and len(parts) >= 3
    for part in (hello, *parts, sign):
        assert pages.esc(part) in text
    # 首頁只放問候，全文留在自己的頁面
    assert 'class="home-letter" href="/letter/"' in home and pages.esc(hello) in home
    assert not any(pages.esc(part) in home for part in parts)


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


def test_visit_counter_scope_and_privacy(site):
    routes = json.loads((site / "_routes.json").read_text(encoding="utf-8"))
    assert routes == {"version": 1, "include": ["/api/visits"], "exclude": []}
    for path in ("/", "/check/", "/placement/", "/submit/", "/d/001572/"):
        doc = html(site, path)
        assert "data-visits-total" in doc and "data-visits-today" in doc and "/privacy/#visits" in doc
    assert 'id="visits"' in html(site, "/privacy/")


def test_static_imports_share_the_page_version(site):
    version = re.search(r"/static/js/app\.js\?v=([0-9a-f]+)", html(site, "/"))[1]
    scripts = site / "static/js"
    links = set()
    for script in scripts.glob("*.js"):
        for name, query in re.findall(r"""["']\./([\w-]+\.js)([^"']*)["']""", script.read_text(encoding="utf-8")):
            assert query == f"?v={version}", (script.name, name)
            assert (scripts / name).is_file()
            links.add((script.name, name))
    assert {("app.js", "placement-page.js"), ("placement-page.js", "pocket.js"),
            ("app.js", "visits.js"), ("check.js", "department-search.js")} <= links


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
    # 本機伺服器不會加入 Pages 的預設標頭，略過移除預設值的指令。
    rules = [line.strip().split(": ", 1) for line in (site / "_headers").read_text(encoding="utf-8")
             .split("/static/js/*")[0].splitlines()[1:] if line.strip() and not line.lstrip().startswith("! ")]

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

    def start(path="/", scores=None, width=1280, height=900, first=False):
        context = browser.new_context(viewport={"width": width, "height": height}, has_touch=width < 700, is_mobile=width < 700)
        contexts.append(context)
        page = context.new_page()
        page.set_default_timeout(8000)
        page.on("pageerror", lambda e: problems.append(str(e)))
        page.on("console", lambda m: problems.append(m.text) if m.type == "error" else None)
        page.on("request", lambda r: requests.append((r.method, r.url, r.post_data)))
        page.goto(server + "/privacy/")
        if not first:   # 落點說明只在第一次跳出，其他測試當作已經看過
            page.evaluate("localStorage.setItem('at.placement-note', '1')")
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
        if urlsplit(url).path.startswith("/interviews/"):
            assert query.keys() <= allowed | {"set", "kind", "order"}, url
        else:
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


@pytest.mark.parametrize("path, module, field, ready", [
    ("/g/it/", "table", "[data-table-filter]", "[data-table-count]"),
    ("/check/", "check", "[data-f-q]", "[data-tab-hint]"),
    ("/over/", "over", "[data-over-search]", "[data-over-count]"),
    ("/interviews/", "interviews", "[data-find]", "[data-total]"),
    ("/advice/", "advice", "[data-advice-search]", "[data-advice-reset]:not([hidden])"),
])
def test_words_typed_before_the_page_is_ready_are_kept(visit, server, path, module, field, ready):
    """網路慢的時候，搜尋框會比程式早出現。先打的字不能清掉，也要照著篩選。"""
    page, held = visit("/privacy/", SCORES), []
    page.route(f"**/static/js/{module}.js*", lambda route: held.append(route))
    page.goto(server + path, wait_until="commit")
    page.locator(field).fill("資管")
    while not held:
        page.wait_for_timeout(20)
    shown = page.locator(ready).first
    assert not shown.count() or not shown.inner_text()
    held[0].continue_()
    until(page, f"document.querySelector('{ready}')?.textContent")
    assert page.locator(field).input_value() == "資管" and "資管" in page.evaluate("JSON.stringify(history.state)")
    before = shown.inner_text()
    page.reload(wait_until="commit")
    while len(held) < 2:
        page.wait_for_timeout(20)
    held[1].continue_()
    until(page, f"document.querySelector('{ready}')?.textContent")
    assert page.locator(field).input_value() == "資管" and shown.inner_text() == before


def test_choices_made_before_the_table_is_ready_are_kept(visit, server):
    page, held = visit("/privacy/"), []
    page.route("**/static/js/table.js*", lambda route: held.append(route))
    page.goto(server + "/g/it/", wait_until="commit")
    page.locator("[data-table-sort]").select_option("name")
    page.locator("[data-table-reports]").check()
    while not held:
        page.wait_for_timeout(20)
    held[0].continue_()
    until(page, "location.search.includes('sort=name') && location.search.includes('reports=1')")
    assert page.locator("[data-table-reports]").is_checked() and page.locator("[data-table-sort]").input_value() == "name"


def test_flow_from_group_list_through_department_and_back(visit):
    page = visit("/g/it/", SCORES)
    page.locator("[data-table-filter]").fill("資訊管理")
    page.locator("[data-table-sort]").select_option("name")
    until(page, "location.search.includes('sort=name')")
    rows = page.locator("[data-sortable] tbody tr:visible a").all_inner_texts()
    assert rows and "sort=name" in page.url and "%" not in urlsplit(page.url).query
    page.locator("[data-sortable] tbody tr:visible a").first.click()
    page.wait_for_selector("h1.f-value")
    page.locator(".placement-link").first.click()
    page.wait_for_selector(".pl-result.is-single")
    page.go_back()
    page.wait_for_selector("h1.f-value")
    page.locator(".crumb-back").click()
    until(page, "document.querySelector('[data-table-count]')?.textContent")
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
    assert page.locator(".pl-odds strong").inner_text() == "96.1%"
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


@pytest.mark.parametrize("width", [390, 1440])
def test_pocket_updates_and_recovers_without_reload(visit, width):
    page = visit("/placement/?sort=code", SCORES, width=width)
    rows = page.locator(".pl-result")
    for i in (0, 1):
        rows.nth(i).locator(".pocket").click()
    page.locator("[data-pl-pocket]").click()
    assert rows.count() == 2
    page.locator("[data-pl-search]").fill("不在名單內")
    page.locator(".empty-state button", has_text="查看整份口袋名單").click()
    assert "list=pocket" in page.url and rows.count() == 2
    second = rows.nth(1).get_attribute("data-uid")
    rows.first.locator(".pocket").click()
    assert rows.count() == 1 and rows.first.get_attribute("data-uid") == second
    assert page.locator("[data-pl-band=''] b").inner_text() == "1"
    button = page.locator("[data-pl-pocket-clear]")
    button.click()
    assert rows.count() == 0 and button.inner_text() == "復原清空"
    button.click()
    assert rows.count() == 1 and rows.first.get_attribute("data-uid") == second
    assert button.inner_text() == "清空名單"
    rows.first.locator(".pocket").click()
    assert rows.count() == 0 and page.locator(".empty-state").is_visible()


@pytest.mark.parametrize("width", [390, 1440])
def test_major_filter_and_reload(visit, width):
    page = visit("/placement/?school=001", SCORES, width=width)
    page.wait_for_selector(".pl-result")
    if width < 640:
        page.locator("[data-pl-toggle]").click()
    major = page.locator("[data-pl-major]")
    major.select_option(label="電機工程學類")
    assert "major=" in page.url and page.locator(".pl-result [data-pocket='001572']").count() == 1
    assert page.evaluate("document.documentElement.scrollWidth <= innerWidth")
    page.reload()
    page.wait_for_selector(".pl-result")
    assert major.locator("option:checked").text_content() == "電機工程學類"
    assert page.locator(".pl-result [data-pocket='001572']").count() == 1
    page.locator("[data-pl-reset]").click()
    assert "major=" not in page.url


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
                 "interviews/", "interviews/practice-it/", "data/", "privacy/", "submit/", "report/"):
        page.goto(base + path)
        page.wait_for_timeout(150)
        assert page.evaluate("document.documentElement.scrollWidth - innerWidth") <= 0, path


def test_interview_directory_and_practice(visit):
    page = visit("/interviews/", width=390, height=844)
    page.wait_for_selector(".iv-list a")
    page.locator("[data-next]").click()
    assert "page=2" in page.url
    page.go_back()
    until(page, "document.querySelector('[data-prev]').disabled")
    page.fill("[data-find]", "台大國企")
    assert page.locator(".iv-list a").count() == 1
    assert "國際企業學系" in page.locator(".iv-list").inner_text()
    assert "?" not in page.url
    page.locator(".iv-list a").click()
    page.wait_for_selector(".iv-card")
    first = page.locator("[data-question]").inner_text()
    page.locator("[data-next]").click()
    assert first != page.locator("[data-question]").inner_text()
    page.locator("[data-prev]").click()
    assert first == page.locator("[data-question]").inner_text()
    page.locator("[data-shuffle]").click()
    assert first != page.locator("[data-question]").inner_text()
    page.locator(".iv-outline summary").first.click()
    page.locator(".iv-outline li button").first.click()
    assert first == page.locator("[data-question]").inner_text()
    assert page.locator('a[href="/d/001542/"]').count() == 1
    page.go_back()
    page.wait_for_selector(".iv-list a")
    assert page.input_value("[data-find]") == "台大國企"
    page.fill("[data-find]", "查無此系不存在")
    page.locator("[data-clear]").click()
    page.select_option("[data-school]", "國立成功大學")
    page.select_option("[data-kind]", "筆試")
    page.locator(".iv-list a").filter(has_text="化學工程學系").click()
    page.wait_for_selector(".iv-card")
    assert "筆試" in page.locator("[data-label]").inner_text()
    page.select_option("[data-kind]", "面試")
    assert "面試" in page.locator("[data-label]").inner_text()


def test_interview_scope_and_separation(site):
    exact = {}
    for path, text in PAGES.items():
        if path.parent.parent != site / "d":
            continue
        links = re.findall(r'class="interview-link" href="([^"]+)"', text)
        assert len(links) == 1
        body = html(site, links[0])
        assert 'class="omr iv-card"' in body
        assert 'id="iv-index"' not in text + body
        if any(label in text for label in ("本系面試題庫", "本系筆試題目", "本系術科題目", "本系參考題")):
            name = re.search(r'<h1 class="f-value">(.+?)</h1>', text)[1]
            assert f"<h1>{name}</h1>" in body
            assert f'href="/d/{path.parent.name}/"' in body
        elif "本系共用題庫" in text:
            assert "紀錄未標明組別" in body
        elif "本系歷屆題目" in text:
            assert "歷屆題本" in body
            assert f'href="/d/{path.parent.name}/"' in body
        else:
            assert "自編練習" in body
        exact[path.parent.name] = links[0]
    assert exact["011012"] == exact["011022"]
    assert "中國文學系" in html(site, exact["011012"])
    assert "國際企業學系" in html(site, exact["001542"])
    assert "本系筆試題目" in html(site, "/d/003012/")
    assert "筆試" in html(site, exact["003012"])


def test_reviewed_interview_links_are_bidirectional(site):
    import hashlib

    data = json.loads((ROOT / "data/interviews/history.json").read_text(encoding="utf-8"))
    catalog = json.loads((site / "static/data/search.json").read_text(encoding="utf-8"))
    codes = {(catalog["schools"][s], name): code for code, s, name, *_ in catalog["depts"]}
    wanted = {}
    for school, name, target, names in data:
        slug = hashlib.sha256(f"{school}\n{name}".encode()).hexdigest()[:12]
        url = f"/interviews/{slug}/"
        book = html(site, url)
        assert "歷屆題本" in book and "尚未對應" not in book
        destinations = {codes[target, n] for n in names}
        assert set(re.findall(r'href="/d/([^/]+)/"', book)) == destinations
        for code in destinations:
            wanted.setdefault(code, set()).add(url)
    for code in codes.values():
        page = html(site, f"/d/{code}/")
        assert all(page.count(f'href="{u}"') == 1 for u in wanted.get(code, ()))
        if "本系歷屆題目" in page:
            assert re.search(r'class="interview-link" href="([^"]+)"', page)[1] in wanted[code]


def test_search_old_interview_by_successor_and_return(visit):
    page = visit("/interviews/", width=390, height=844)
    page.wait_for_selector(".iv-list a")
    page.select_option("select[data-school]", "國立陽明交通大學")
    page.fill("[data-find]", "人文社會學系")
    page.locator(".iv-list a").filter(has_text="國立交通大學").first.click()
    page.locator(".iv-related a").first.click()
    assert page.locator("h1").inner_text() == "人文社會學系"
    assert "國立交通大學" in page.locator(".interview-link").inner_text()
    page.goto(page.url.split("/d/")[0] + "/d/047072/")
    page.locator(".interview-more summary").click()
    page.locator(".interview-more a").filter(has_text="口語傳播學系").click()
    assert "歷屆題目" in page.locator("[data-label]").inner_text()
    assert page.locator(".iv-related a").inner_text() == "口語傳播暨社群媒體學系"


def test_interviews_separate_mock_and_historical_questions(visit):
    page = visit("/interviews/", width=320, height=800)
    page.wait_for_selector(".iv-list a")
    page.locator('[data-set="practice"]').click()
    page.select_option("select[data-kind]", "模擬題")
    page.select_option("select[data-group]", "資訊")
    assert page.locator(".iv-list a").count() == 1
    page.locator(".iv-list a").click()
    page.wait_for_selector(".iv-card")
    assert "自編" in page.locator(".iv-title").inner_text()
    assert "模擬題" in page.locator("[data-label]").inner_text()
    page.go_back()
    page.wait_for_selector(".iv-list a")
    assert page.input_value("select[data-group]") == "資訊"
    assert page.input_value("select[data-kind]") == "模擬題"
    page.locator('[data-set="school"]').click()
    page.select_option("select[data-group]", "")
    page.select_option("select[data-kind]", "術科")
    page.locator(".iv-list a").filter(has_text="高雄醫學大學").click()
    page.wait_for_selector(".iv-card")
    assert "術科" in page.locator("[data-label]").inner_text()
    assert page.locator(".iv-turn").is_hidden()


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


@pytest.mark.parametrize("width, height", [(1280, 800), (360, 640)])
def test_first_visit_explains_the_forecast(visit, width, height):
    page = visit("/placement/", SCORES, width, height, first=True)
    note, opener = page.locator("#pl-note"), page.locator("[data-pl-note-open]")
    note.wait_for()
    stages = json.loads((ROOT / "data/placement/backtest.json").read_text(encoding="utf-8"))["stages"]["全部"]
    text = note.inner_text()
    for words in ("預估落點，僅供參考", "116 年實際的簡章、成績和甄選會公告為準", "累計人數", "常見做法", "也有工具同樣使用累計人數",
                  f"{stages['D']['n']:,} 個關卡", f"{stages['D']['mae']:.2f} 級分", f"{stages['A']['mae']:.2f} 級分"):
        assert words in text, words
    # 小螢幕也看得到按鈕，內容在視窗裡捲動，不會超出畫面
    box, button = note.bounding_box(), page.get_by_role("button", name="我知道了")
    assert box["y"] >= 0 and box["y"] + box["height"] <= height and box["x"] >= 0 and box["x"] + box["width"] <= width
    assert button.bounding_box()["y"] + button.bounding_box()["height"] <= height
    assert note.locator(".how-card").evaluate("e => e.scrollWidth <= e.clientWidth")
    button.click()
    assert not note.is_visible() and "僅供參考" in page.locator(".pl-warn").inner_text()
    # 看過就不再自動跳出，想看時還能打開，Esc 和點外面都能關
    page.reload()
    page.wait_for_selector(".pl-result")
    assert not note.is_visible()
    opener.click()
    assert note.is_visible()
    page.keyboard.press("Escape")
    assert not note.is_visible() and page.evaluate("document.activeElement.hasAttribute('data-pl-note-open')")
    opener.click()
    page.mouse.click(3, 3)
    assert not note.is_visible()
    opener.click()
    note.get_by_role("link", name="結果公開").click()
    assert not note.is_visible() and page.url.endswith("#method")


def test_failed_download_offers_retry(visit, browser, server):
    context = browser.new_context()
    page = context.new_page()
    page.add_init_script("localStorage.setItem('at.placement-note', '1')")
    page.route("**/placement.json*", lambda route: route.abort())
    page.goto(server + "/placement/")
    retry = page.get_by_role("button", name="重新載入")
    retry.wait_for()
    page.unroute("**/placement.json*")
    retry.click()
    page.wait_for_selector(".pl-result")
    context.close()


# ── 一次只看一份 ─────────────────────────────────────────

def shown(page):
    """目前翻到的索引標籤內容。"""
    return page.locator(".folio-page").evaluate_all("els => els.filter(e => e.checkVisibility({ contentVisibilityAuto: true }) && !e.hidden).map(e => e.id)")


def test_home_shows_one_way_to_browse_at_a_time(visit):
    page = visit("/")
    until(page, "document.querySelector('[role=tab][aria-selected=true]')")
    assert shown(page) == ["groups"]
    page.get_by_role("tab", name="學校").click()
    assert shown(page) == ["schools"] and page.url.endswith("/#schools")
    page.locator("[data-school-filter]").fill("成大")
    page.locator("#schools .idx:visible").first.click()
    page.wait_for_selector("[data-sortable]")
    page.go_back()
    until(page, "!document.querySelector('#schools').hidden")
    assert shown(page) == ["schools"]
    # 鍵盤：左右鍵換標籤，焦點跟著走
    page.get_by_role("tab", name="學校").focus()
    page.keyboard.press("ArrowRight")
    assert shown(page) == ["over"]
    assert page.evaluate("document.activeElement.hash") == "#over"
    page.keyboard.press("Home")
    assert shown(page) == ["groups"] and "#" not in page.url


@pytest.mark.parametrize("target, tab", [("", "gates"), ("#intro", "intro"), ("#criteria", "criteria"), ("?year=114#yp-114", "gates"),
                                         ("?year=113#over-113", "gates"), ("?year=112#advice-112", "words")])
def test_department_link_opens_the_right_tab(visit, target, tab):
    """舊連結的 # 照樣有效：先翻到那一份，再捲到指定的位置。"""
    page = visit("/d/002202/" + target, SCORES, 390, 844)
    until(page, "document.querySelector('[role=tab][aria-selected=true][href]')")
    assert shown(page) == [tab]
    if "#" in target:
        top = page.evaluate("document.querySelector(location.hash).getBoundingClientRect().top")
        assert 60 <= top < 500, top


def test_department_history_leads_back_to_that_year(visit):
    page = visit("/d/002202/#criteria", SCORES)
    until(page, "!document.querySelector('#criteria').hidden")
    row = page.locator('[data-criteria-year="113"]')
    assert not row.locator(".criteria-grid").is_visible()
    row.locator("summary").click()
    assert row.locator(".criteria-grid").is_visible()
    row.locator("[data-select-year]").click()
    until(page, "!document.querySelector('#gates').hidden")
    assert page.locator("#yp-113").is_visible() and "year=113" in page.url
    page.go_back()
    until(page, "!document.querySelector('#criteria').hidden")


def test_phone_marks_one_subject_at_a_time(visit):
    page = visit("/check/", None, 390, 844)
    page.wait_for_selector(".se-row.is-active")
    rows = page.locator(".se-row:visible")
    subject = lambda: rows.evaluate_all("els => els.map(e => e.dataset.subj).join()")
    assert subject() == "國"
    page.locator('.se-row[data-subj="國"] .bubble').nth(13).click()
    until(page, "document.querySelector('.se-row.is-active').dataset.subj === '英'")   # 劃完自動換下一科
    page.get_by_role("button", name="沒考，下一科").click()
    assert subject() == "數A"
    page.get_by_role("button", name=re.compile("^國文 13 級分$")).click()             # 跳回去改，改完留在原地
    page.locator('.se-row[data-subj="國"] .bubble').nth(12).click()
    page.wait_for_timeout(450)
    assert subject() == "國" and stored(page) == {"國": 12}
    page.locator(".se-pick .ss-cell").nth(5).click()
    page.locator('.se-row[data-subj="社"] .bubble').nth(11).click()
    page.locator(".se-skip", has_text="劃好了").click()
    assert not page.locator(".score-editor").is_visible()
    assert page.locator("[data-score-toggle]").inner_text() == "修改級分"
    assert stored(page) == {"國": 12, "社": 11} and "12" not in page.url.split("/check/")[1]


def test_wide_screens_show_the_whole_answer_card(visit):
    page = visit("/check/", None, 768, 1024)
    page.wait_for_selector(".se-row")
    assert page.locator(".se-row:visible").count() == 6
    assert not page.locator(".se-pick").is_visible() and not page.locator(".se-skip").is_visible()


def test_tabs_work_without_javascript(browser, server):
    context = browser.new_context(java_script_enabled=False)
    page = context.new_page()
    page.goto(server + "/")
    page.locator('.folio a[href="#schools"]').click()
    assert page.locator('#schools a[href="/s/001/"]').is_visible()
    context.close()


# ── 科目組合的全國名次 ───────────────────────────────────

def test_ranks_match_the_official_tables(visit):
    """瀏覽器算出的名次與跨年換算，和大考中心表格、模型用的換算逐格相同。"""
    import ceec
    page = visit("/placement/")
    got = page.evaluate("""async () => {
        const { standing, convert } = await import(location.origin + '/static/js/cumulative.js');
        const data = await (await fetch('/static/data/ceec.json')).json(), out = {};
        for (const key of Object.keys(data.counts)) for (const year of data.years)
            out[key + year] = data.counts[key][0].map((_, g) => {
                const r = standing(data, year, key, g);
                return [r.first, r.last, r.total, ...data.years.map(y => convert(data, key, g, year, y))];
            });
        return out;
    }""")
    assert len(got) == 56 * len(ceec.years())
    for (year, key), t in ceec._load().items():
        want = [[t.above[g + 1] + 1, t.above[g], t.total, *(ceec.convert(key, g, year, y) for y in ceec.years())]
                for g in range(t.top + 1)]
        assert got[f"{key}{year}"] == want, (key, year)


def test_result_shows_where_the_combination_stands(visit):
    import ceec
    page = visit("/placement/?dept=001572", SCORES)
    page.wait_for_selector(".pl-nums")
    raw = json.loads((ROOT / "data/placement/116.json").read_text(encoding="utf-8"))["departments"]["001572"]["stages"][-1]
    t, you = ceec.table(115, raw["subjects"]), sum(SCORES[k] for k in raw["subjects"].split("+"))
    numbers = page.locator(".pl-nums").last.inner_text()
    assert f"第 {t.above[you + 1] + 1:,}–{t.above[you]:,} 名" in numbers       # 你
    assert f"第 {t.above[raw['mid']]:,} 名" in numbers                          # 預測中位
    assert "全國前" in page.locator(".pl-hint").inner_text()
    assert "不是這個系申請者的排名" in page.locator(".pl-stages").inner_text()
    # 展開後可以直接看同一種組合的分布，上一頁回到原來的系組
    page.locator("[data-pl-combo]").click()
    until(page, "!document.querySelector('#standing').hidden")
    assert shown(page) == ["standing"] and page.url.endswith("?dept=001572#standing")
    assert page.locator(".rk-name").inner_text().replace("\n", "").startswith(raw["subjects"].replace("+", ""))
    assert f"{t.above[you + 1] + 1:,}–{t.above[you]:,}" in page.locator(".rk-rank").inner_text()
    page.go_back()
    until(page, "!document.querySelector('#odds').hidden")
    assert shown(page) == ["odds"] and page.locator(".pl-result.is-single").is_visible()


def test_combination_view_picks_one_to_four_subjects(visit):
    page = visit("/placement/#standing", {"國": 13, "英": 12, "數A": 0, "自": 11, "社": 10}, 390, 844)
    page.wait_for_selector(".rk-now svg")
    pick = lambda name: page.locator(".rk-pick .ss-cell").filter(has=page.locator(f"i:text-is('{name}')"))
    pressed = lambda: page.locator('.rk-pick [aria-pressed="true"] i').all_inner_texts()
    assert pressed() == ["國", "英", "數A", "自"]                        # 先選科目最多、最常採計的組合
    assert pick("數B").is_disabled() and pick("數A").is_enabled()       # 沒劃不能選；0 級分是有考
    pick("社").click()
    assert "先取消一科" in page.locator(".rk-hint").inner_text() and len(pressed()) == 4
    for name in ("數A", "自", "英"):
        pick(name).click()
    pick("國").click()                                                   # 至少留一科
    assert pressed() == ["國"] and "13 級分" in page.locator(".rk-name").inner_text()
    pick("社").click()
    assert "23 級分" in page.locator(".rk-name").inner_text()
    # 常見組合：點了換成那一種，焦點留在原處
    row = page.locator(".rk-list button").last
    row.focus()
    page.keyboard.press("Enter")
    assert row.get_attribute("aria-pressed") == "true" and page.evaluate("document.activeElement.matches('.rk-list button')")
    assert "".join(pressed()) == row.locator("b").inner_text()
    page.locator(".rk-now .fold summary").click()
    mine = page.locator(".rk-scroll .is-you")
    mine.wait_for()                                                      # 打開就捲到自己那一列
    top, box = mine.bounding_box(), page.locator(".rk-scroll").bounding_box()
    assert box["y"] <= top["y"] and top["y"] + top["height"] <= box["y"] + box["height"]
    # 重新整理後還是同一種組合；級分改了，名次跟著改
    kept = pressed()
    page.reload()
    page.wait_for_selector(".rk-now svg")
    assert pressed() == kept
    before = page.locator(".rk-rank").inner_text()
    page.evaluate("""s => { localStorage.setItem('at.scores', JSON.stringify(s));
        dispatchEvent(new CustomEvent('at:scores', { detail: s })); }""", {"國": 5, "英": 5, "數A": 5, "自": 5, "社": 5})
    assert page.locator(".rk-rank").inner_text() != before
    assert page.evaluate("document.documentElement.scrollWidth - innerWidth") <= 0


def test_combination_view_without_scores_or_with_one_subject(visit):
    page = visit("/placement/#standing")
    page.wait_for_selector("#standing .empty-state")
    assert "先劃級分" in page.locator("#standing").inner_text()
    page = visit("/placement/#standing", {"數B": 15})
    page.wait_for_selector(".rk-now svg")
    assert page.locator(".rk-rank b").inner_text().startswith("1–") and not page.locator(".rk-more").is_visible()


def test_odds_still_work_when_ranks_fail_to_load(browser, server):
    context = browser.new_context()
    page = context.new_page()
    page.route("**/ceec.json*", lambda route: route.abort())
    page.goto(server + "/privacy/")
    page.evaluate("s => { localStorage.setItem('at.scores', JSON.stringify(s)); localStorage.setItem('at.placement-note', '1'); }", SCORES)
    page.goto(server + "/placement/?dept=001572")
    page.wait_for_selector(".pl-odds strong")
    assert "名" not in page.locator(".pl-nums").first.inner_text() and not page.locator("[data-pl-combo]").count()
    page.get_by_role("tab", name="科目組合位置").click()
    assert "暫時無法載入" in page.locator("#standing").inner_text()
    context.close()
