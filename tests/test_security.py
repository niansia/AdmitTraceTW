"""資安檢查：混進資料的程式碼進不了網站，惡意網址和壞掉的本機資料不會讓頁面壞掉。

    python -m pytest -p no:cacheprovider -q tests/test_security.py
"""
import csv
import io
import json
import re
import sys
from datetime import datetime, timezone
from pathlib import Path
from urllib.parse import quote, unquote

import pytest

ROOT = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(ROOT / "tools"), str(ROOT / "tools/placement")]
import safety  # noqa: E402
from submission import OPENS, YEAR  # noqa: E402
from test_site import DOMAIN, PAGES, SCORES, browser, server, site, until, visit  # noqa: E402, F401

THEME = "let ok = 1"
MARKUP = '"><img src=x onerror=window.pwned=1><script>window.pwned=1</script>'
OPEN_DAY = "2027-04-01T10:00:00+08:00"


# ── 建站前的檢查 ─────────────────────────────────────────

@pytest.mark.parametrize("bad", [
    "<script>alert(1)</script>",
    '<script src="https://evil.test/a.js"></script>',
    '<script type="module" src="/static/js/other.js?v=1"></script>',
    '<script type="application/ld+json">{"a":"<b"}</script>',
    "<script>let ok = 1",
    "<img src=x onerror=alert(1)>",
    '<img alt="" src="//evil.test/a.png">',
    '<img alt="" src="https://evil.test/a.png">',
    '<p style="position:fixed">字</p>',
    '<a href="javascript:alert(1)">字</a>',
    '<a href="&#106;avascript:alert(1)">字</a>',
    '<a href=" javascript:alert(1)">字</a>',
    '<a href="data:text/html,x">字</a>',
    '<a href="//evil.test/">字</a>',
    '<a href="https://ok.test/" target="_blank">字</a>',
    '<iframe src="/"></iframe>', '<form action="/"></form>', '<base href="/">', "<style>p{}</style>",
    '<meta http-equiv="refresh" content="0;url=https://evil.test/">',
    '<link rel="stylesheet" href="https://evil.test/a.css">',
    '<p title="沒關好>字</p>', "<!-- 註解 -->",
    '<script type="application/json" id="dept-data">{}</script x><script>alert(1)</script>',
])
def test_build_stops_on_unsafe_markup(bad):
    with pytest.raises((safety.Unsafe, json.JSONDecodeError)):
        safety.check("index.html", f"<!doctype html><body>{bad}</body>", THEME)


def test_build_accepts_normal_markup():
    safety.check("index.html", f'<!doctype html><script>{THEME}</script><link rel="canonical" href="https://site.test/">'
                 '<link rel="stylesheet" href="/static/css/style.css?v=1"><a href="https://ok.test/" target="_blank" rel="noopener noreferrer">字</a>'
                 '<a href="mailto:a@b.test">信</a><a href="#top">上</a><input disabled value="&lt;script&gt;">'
                 '<script type="module" src="/static/js/app.js?v=0a1b2c"></script>', THEME)


def test_build_stops_on_unsafe_data():
    with pytest.raises(safety.Unsafe):
        safety.check("a.json", '{"url":"javascript:alert(1)"}', THEME)
    for cell in ("=1+1", "+1", "-1", "@SUM(A1)", "\t=1"):
        with pytest.raises(safety.Unsafe):
            safety.SheetWriter(io.StringIO()).writerow(["國立臺灣大學", cell])


def test_download_has_no_spreadsheet_formula(site):
    rows = list(csv.reader(io.StringIO((site / "static/download/thresholds.csv").read_text(encoding="utf-8-sig"))))
    assert len(rows) > 5000 and not [c for row in rows for c in row if c[:1] in tuple("=+-@\t\r") and c]


def test_headers_only_allow_our_own_files(site):
    text = (site / "_headers").read_text(encoding="utf-8")
    # Pages 預設替靜態資源加入萬用來源。全站移除，其他路徑也不應加回。
    first_rule = text.split("/static/js/*", 1)[0].splitlines()
    assert first_rule[0] == "/*" and "  ! Access-Control-Allow-Origin" in first_rule
    assert "access-control-allow-origin:" not in text.lower()
    policy = dict(part.strip().partition(" ")[::2] for part in re.search(r"Content-Security-Policy: (.+)", text)[1].split(";"))
    assert "unsafe" not in text and "*" not in " ".join(policy.values())
    assert policy["default-src"] == "'none'" and policy["style-src"] == policy["connect-src"] == "'self'"
    assert re.fullmatch(r"'self' 'sha256-[\w+/=]+'", policy["script-src"])
    for name in ("base-uri", "form-action", "frame-ancestors", "trusted-types"):
        assert policy[name] == "'none'"
    assert policy["require-trusted-types-for"] == "'script'"
    for header in ("Strict-Transport-Security", "X-Content-Type-Options", "Referrer-Policy", "Cross-Origin-Opener-Policy"):
        assert header + ": " in text


def test_security_contact_is_current(site):
    text = (site / ".well-known/security.txt").read_text(encoding="utf-8")
    fields = dict(line.split(": ", 1) for line in text.splitlines())
    left = datetime.fromisoformat(fields["Expires"].replace("Z", "+00:00")) - datetime.now(timezone.utc)
    assert 300 < left.days < 366 and fields["Contact"].startswith("mailto:")
    assert fields["Canonical"] == f"{DOMAIN}/.well-known/security.txt"


# ── 惡意網址與壞掉的本機資料 ─────────────────────────────

PAGES_TO_BREAK = {
    "/": ["q"], "/check/": ["year", "group", "sort", "confirmed"], "/over/": ["year", "trust"], "/submit/": ["dept"],
    "/placement/": ["dept", "school", "group", "major", "band", "sort", "page", "list"], "/d/001012/": ["year"],
    "/s/001/": ["sort", "tag", "reports"], "/g/it/": ["sort", "tag"], "/advice/": ["year", "school", "page"],
    "/interviews/": ["set", "group", "school", "kind", "order", "page"], "/interviews/practice-it/": ["kind"], "/intro/": ["q"],
}
VALUES = [MARKUP, "__proto__", "constructor", "%E0%A4%A", "-1", "9" * 40, "../../" + "A" * 3000]
ANCHORS = ["#%E0%A4%A", "#" + quote(MARKUP), "#constructor", ""]
STORES = [
    {"at.scores": '{"國":"15","英":1e999,"數A":-3,"自":{"a":1}}', "at.pocket": '{"x":1}', "at.recent": '[1,null,{"a":2},"constructor"]', "at.theme": MARKUP},
    {"at.scores": "[[[[", "at.pocket": json.dumps(["constructor", "__proto__", "9" * 900, 5, MARKUP]), "at.recent": '"abc"'},
    {"at.scores": '{"國":15,"英":15,"數A":15,"數B":15,"自":15,"社":15,"__proto__":{"國":3}}', "at.recent": "null",
     "at.pocket": json.dumps([f"1{i:05d}" for i in range(20000)])},
]


@pytest.mark.parametrize("path", PAGES_TO_BREAK)
def test_hostile_address_and_storage_do_not_break_the_page(browser, server, path):
    for i in range(3):
        context = browser.new_context(viewport={"width": 390, "height": 844})
        page, problems = context.new_page(), []
        page.on("pageerror", lambda e: problems.append(str(e)))
        page.on("console", lambda m: problems.append(m.text) if m.type == "error" else None)
        page.on("request", lambda r: problems.append(r.url) if not r.url.startswith((server, "data:", "blob:")) else None)
        page.goto(server + "/privacy/")
        page.evaluate("o => Object.entries(o).forEach(([k, v]) => localStorage.setItem(k, v))", STORES[i])
        # 每個參數輪流拿不同的值
        query = "&".join(f"{k}={v if v.startswith('%') else quote(v)}" for j, k in enumerate(PAGES_TO_BREAK[path])
                         for v in [VALUES[(i * 3 + j) % len(VALUES)]])
        page.goto(f"{server}{path}?{query}{ANCHORS[(i + len(path)) % 4]}", wait_until="networkidle")
        assert not page.evaluate("window.pwned"), query
        assert page.locator("main").inner_text().strip() and page.locator(".page-alert").count() == 0
        assert not problems, (query[:200], problems[:3])
        context.close()


def test_browser_refuses_injected_code(browser, server):
    """假設程式有漏洞，內容安全政策仍要擋下來。"""
    page = browser.new_page()
    page.goto(server + "/")
    for code in ("document.body.innerHTML = '<img src=x onerror=window.pwned=1>'",
                 "document.body.setAttribute('onclick', 'window.pwned=1')",
                 "const s = document.createElement('script'); s.textContent = 'window.pwned=1'; document.body.append(s)",
                 "await fetch('https://evil.test/')"):
        assert page.evaluate("async () => { try { " + code + "; return false } catch { return true } }"), code
    assert not page.evaluate("window.pwned")
    page.close()


def test_long_input_is_cut(visit):
    page = visit("/")
    box = page.locator("input[type=search]").first
    box.click()
    page.keyboard.insert_text("臺大" * 5000)
    assert len(box.input_value()) <= 80


def test_missing_script_is_explained(browser, server):
    page = browser.new_page()
    page.route("**/static/js/dept.js*", lambda route: route.abort())
    page.goto(server + "/d/001012/")
    page.locator(".page-alert").wait_for()
    assert page.locator(".page-alert button").inner_text() == "重新整理"
    assert "倍率篩選最低級分" in page.locator("main").inner_text()
    page.close()


# ── 回報入口 ─────────────────────────────────────────────

def test_report_entry_is_in_every_header(site):
    for path, text in PAGES.items():
        header = text[text.index("<header"):text.index("</header>")]
        assert header.count('class="report-btn" href="/submit/"') == 1, path


def test_report_links_carry_only_this_years_code(site):
    """歷年代碼很多換了系，名稱對得上今年的才能帶過去。"""
    rows = json.loads((site / f"static/data/submit/{YEAR}.json").read_text(encoding="utf-8"))["rows"]
    seen = 0
    for path, text in PAGES.items():
        for code in re.findall(r'href="/submit/\?dept=([^"]*)"', text):
            assert re.fullmatch(r"\d{6}", code) and rows[code]["name"] in re.sub("<[^>]+>", "", text), (path, code)
            seen += 1
    assert seen > 1500


def test_reminder_opens_in_calendars(site):
    raw = (site / f"static/download/{YEAR}-over.ics").read_bytes()
    lines = raw.decode().split("\r\n")
    assert b"\n" not in raw.replace(b"\r\n", b"") and max(len(x.encode()) for x in lines) <= 75
    assert lines[0] == "BEGIN:VCALENDAR" and lines[-2:] == ["END:VCALENDAR", ""]
    assert f"DTSTART:{OPENS.astimezone(timezone.utc):%Y%m%dT%H%M%SZ}" in lines
    assert f'href="/static/download/{YEAR}-over.ics" download' in PAGES[site / "index.html"]


def test_entry_changes_when_results_come_out(browser, server):
    looks = {}
    for when in ("2027-03-30T08:59:00+08:00", "2027-03-30T09:00:00+08:00"):
        page = browser.new_page()
        page.clock.set_fixed_time(when)
        page.goto(server + "/")
        slip = page.locator(".slip")
        looks[when] = (page.locator(".report-btn").evaluate("e => getComputedStyle(e).backgroundColor"), slip.inner_text())
        page.close()
    (before, wait), (after, now) = looks.values()
    assert before != after
    assert "3/30" in wait and "加到行事曆" in wait and "填寫回報" not in wait
    assert "填寫回報" in now and "加到行事曆" not in now


def test_countdown_runs_until_results_come_out(browser, server):
    context = browser.new_context(viewport={"width": 360, "height": 740})
    page, problems = context.new_page(), []
    page.set_default_timeout(8000)
    page.on("pageerror", lambda e: problems.append(str(e)))
    page.clock.install(time="2027-03-28T07:58:57+08:00")
    page.goto(server + "/submit/")
    dialog, line = page.locator("#sub-count"), page.locator("[data-count-line]")
    cells = lambda: [page.locator(f'[data-count="{name}"]').text_content() for name in ("day", "hour", "minute", "second")]  # noqa: E731
    until(page, "document.getElementById('sub-count').open")
    day, hour, minute, second = map(int, cells())
    assert (day, hour, minute) == (2, 1, 1) and second <= 3
    page.clock.run_for(5000)
    assert cells() == ["02", "01", "00", f"{(second - 5) % 60:02d}"]
    assert "3 月 30 日（二）上午 9 點" in dialog.inner_text() and "可以填寫了" not in dialog.inner_text()
    assert page.evaluate("document.documentElement.scrollWidth <= innerWidth")
    # 關掉後頁首還看得到倒數，表單仍然鎖著
    page.keyboard.press("Escape")
    assert not dialog.is_visible() and line.is_visible() and line.text_content().startswith("2 天 01 時 00 分")
    assert page.evaluate("document.getElementById('sub-origin').disabled")
    # 每次打開這一頁都會提醒，點視窗外面也能關
    page.reload()
    until(page, "document.getElementById('sub-count').open")
    page.mouse.click(4, 4)
    assert not dialog.is_visible()
    # 開著等到放榜，不必重新整理就能填
    page.reload()
    until(page, "document.getElementById('sub-count').open")
    page.clock.fast_forward("49:00:00")
    page.clock.run_for(65000)
    until(page, "'open' in document.documentElement.dataset")
    assert "可以填寫了" in dialog.inner_text() and "加到行事曆" not in dialog.inner_text()
    page.get_by_role("button", name="開始填寫").click()
    assert not dialog.is_visible() and not line.is_visible() and not page.evaluate("document.getElementById('sub-origin').disabled")
    page.reload()
    until(page, "!document.getElementById('sub-origin').disabled")
    assert not dialog.is_visible()
    assert problems == []
    context.close()


def test_theme_follows_the_browser_until_chosen(browser, server):
    context = browser.new_context(viewport={"width": 360, "height": 740}, color_scheme="light")
    page = context.new_page()
    page.set_default_timeout(8000)
    page.goto(server + "/")
    state = lambda: page.evaluate("""() => { const dark = getComputedStyle(document.documentElement).colorScheme,
        metas = [...document.querySelectorAll('meta[name="theme-color"]')].map(m => m.content);
        return [dark, localStorage.getItem('at.theme'), metas[0] === metas[1]]; }""")  # noqa: E731
    button, menu = page.locator("[data-theme-open]"), page.locator("#theme-menu")
    choose = lambda value: (button.click(), menu.locator(f'label:has([value="{value}"])').click(), menu.wait_for(state="hidden"))  # noqa: E731
    assert state() == ["light", None, False] and button.get_attribute("aria-label") == "畫面配色：自動"
    page.emulate_media(color_scheme="dark")
    assert state() == ["dark", None, False]
    # 選了淺色就不跟瀏覽器，換頁也記得
    choose("light")
    assert state() == ["light", "light", True]
    page.goto(server + "/privacy/")
    assert state() == ["light", "light", True] and button.get_attribute("aria-label") == "畫面配色：淺色"
    # 改回自動就不留紀錄，瀏覽器切換時立刻跟上
    choose("")
    assert state() == ["dark", None, False]
    page.emulate_media(color_scheme="light")
    assert state() == ["light", None, False]
    # 只用鍵盤也能選，Esc 收起後焦點回到按鈕
    button.focus()
    page.keyboard.press("Enter")
    page.keyboard.press("ArrowDown")
    page.keyboard.press("ArrowDown")
    assert menu.is_visible() and state() == ["dark", "dark", True]
    page.keyboard.press("Escape")
    assert not menu.is_visible() and page.evaluate("document.activeElement.hasAttribute('data-theme-open')")
    # 另一個分頁改了，這邊跟著變。內容被改壞時當作自動
    other = context.new_page()
    other.goto(server + "/")
    other.evaluate("localStorage.setItem('at.theme', 'light')")
    until(page, "document.documentElement.dataset.theme === 'light'")
    other.evaluate("localStorage.setItem('at.theme', 'constructor')")
    until(page, "!document.documentElement.dataset.theme")
    page.reload()
    assert state()[0] == "light" and button.get_attribute("aria-label") == "畫面配色：自動"
    context.close()


def test_department_carries_into_the_form(browser, server):
    context = browser.new_context(viewport={"width": 390, "height": 844})
    page = context.new_page()
    page.clock.set_fixed_time(OPEN_DAY)
    page.goto(server + "/d/001012/")
    page.locator(".report-line").click()
    page.wait_for_url("**/submit/?dept=001012")
    steps = "[...document.querySelectorAll('.sub-steps li')].findIndex(li => li.hasAttribute('aria-current'))"
    assert page.evaluate(steps) == 0
    page.locator("#sub-origin input").first.check()
    until(page, "document.getElementById('sub-dept').selectedIndex === 1")
    assert "中國文學系" in page.locator("#sub-dept option:checked").inner_text()
    assert page.evaluate(steps) == 2
    # 改找別的系之後，不會又跳回原來的系
    page.locator("#sub-query").fill("成大化工")
    until(page, "document.getElementById('sub-dept').value !== '001012'")
    assert page.evaluate(steps) == 1
    context.close()


def test_share_link_never_carries_scores(browser, server):
    context = browser.new_context()
    context.add_init_script("Object.defineProperty(navigator, 'clipboard', { value: { writeText: async t => { window.copied = t } } })")
    page = context.new_page()
    page.goto(server + "/privacy/")
    page.evaluate("s => localStorage.setItem('at.scores', JSON.stringify(s))", SCORES)
    page.goto(server + "/d/001012/?year=114&%E5%9C%8B=13#history")
    page.locator(".share-btn").click()
    until(page, "!!window.copied")
    assert unquote(page.evaluate("window.copied")) == server + "/d/001012/?year=114"
    assert "已複製" in page.locator(".share-btn").inner_text()
    context.close()
