"""以本機腳本和合成回應檢查頁尾造訪計數。所有請求在瀏覽器內攔截，不連正式站。"""
from pathlib import Path

import pytest

from test_site import browser  # noqa: F401


BASE = "https://admittracetw.com"
SCRIPT = Path(__file__).resolve().parents[1] / "site/static/js/visits.js"
HTML = """<!doctype html><meta charset="utf-8"><main style="height:300vh"></main>
<footer>頁尾 <span data-visits hidden><b data-visits-total></b><b data-visits-today></b></span></footer>
<script type="module" src="/visits.js"></script>"""


@pytest.fixture
def visits(browser):
    context = browser.new_context(service_workers="block")
    page = context.new_page()
    page.set_default_timeout(3000)
    calls, errors = [], []
    page.on("pageerror", lambda error: errors.append(str(error)))
    reply = {"day": "2027-03-29", "today": 12, "total": 1234}

    def respond(route):
        req = route.request
        if req.resource_type == "document":
            route.fulfill(content_type="text/html", body=HTML)
        elif req.url.endswith("/visits.js"):
            route.fulfill(content_type="application/javascript", path=SCRIPT)
        elif req.url == BASE + "/api/visits":
            calls.append((req.method, req.post_data, req.all_headers()))
            route.fulfill(json=reply)
        else:
            errors.append(req.url)
            route.abort()

    context.route("**/*", respond)
    context.add_cookies([{"name": "example", "value": "test", "url": BASE}])
    page.add_init_script("""
      // 模擬臺灣晚上 11 點，以網址片段控制經過的分鐘數。
      Date.now = () => Date.parse("2027-03-29T15:00:00Z") + 60000 * Number(location.hash.slice(1));
      const send = window.fetch;
      window.fetch = (url, options) => {
        window.lastOptions = options;
        return send(url, options);
      };
      Object.defineProperty(document, "visibilityState", {
        configurable: true, value: location.pathname === "/hidden/" ? "hidden" : "visible"
      });
      if (location.pathname === "/disabled/") {
        Storage.prototype.setItem = () => { throw new Error("storage disabled"); };
      }
    """)
    yield page, calls, reply
    context.close()
    assert not errors


def test_visit_session_and_midnight(visits):
    page, calls, reply = visits
    page.goto(BASE + "/placement/?school=001#0")
    page.get_by_text("1,234").wait_for()
    assert page.locator("[data-visits-today]").inner_text() == "12"
    method, body, headers = calls[0]
    assert (method, body) == ("POST", None)
    assert headers["x-visit"] == "1" and "cookie" not in headers
    assert headers["referer"] == BASE + "/" and headers["origin"] == BASE
    assert page.evaluate("[lastOptions.mode, lastOptions.cache, lastOptions.credentials]") == [
        "same-origin", "no-store", "omit"]
    stored = page.evaluate("JSON.parse(sessionStorage.getItem('at.visits'))")
    assert set(stored) == {"active", "updated", "today", "total"}
    assert all(type(v) is int for v in stored.values())

    # 先用快取，超過三分鐘且捲到頁尾才更新。
    page.goto(BASE + "/d/001012/#4")
    assert page.locator("[data-visits-total]").text_content() == "1,234"
    assert len(calls) == 1
    reply.update(total=1235, today=13)
    page.locator("footer").scroll_into_view_if_needed()
    page.get_by_text("1,235").wait_for()
    method, body, headers = calls[1]
    assert (method, body) == ("GET", None)
    assert not {"cookie", "referer", "x-visit"}.intersection(headers)

    # 第 32 分換頁會延長本次造訪，距離第 4 分的更新已超過半小時也不新增。
    page.goto(BASE + "/check/#32")
    page.goto(BASE + "/placement/#59")
    assert len(calls) == 2
    reply.update(day="2027-03-30", today=1, total=1236)
    page.goto(BASE + "/d/001012/#60")
    page.get_by_text("1,236").wait_for()
    reply.update(today=2, total=1237)
    page.goto(BASE + "/check/#90")
    page.get_by_text("1,237").wait_for()
    assert [method for method, _, _ in calls] == ["POST", "GET", "POST", "POST"]


def test_visits_only_on_visible_production_pages(visits):
    page, calls, _ = visits
    for origin in ["http://localhost:8080", "https://preview.example.test"]:
        page.goto(origin + "/")
        page.locator("footer").scroll_into_view_if_needed()
        assert page.locator("[data-visits]").is_hidden()
    page.goto(BASE + "/hidden/")
    page.locator("footer").scroll_into_view_if_needed()
    assert page.locator("[data-visits]").is_hidden() and not calls
    page.evaluate("""() => {
      Object.defineProperty(document, "visibilityState", {value: "visible"});
      document.dispatchEvent(new Event("visibilitychange"));
    }""")
    page.get_by_text("1,234").wait_for()
    assert [method for method, _, _ in calls] == ["POST"]


def test_visits_without_storage_only_read_at_footer(visits):
    page, calls, _ = visits
    page.goto(BASE + "/disabled/")
    assert page.locator("[data-visits]").is_hidden() and not calls
    page.locator("footer").scroll_into_view_if_needed()
    page.get_by_text("1,234").wait_for()
    page.evaluate("document.dispatchEvent(new Event('visibilitychange'))")
    page.evaluate("new Promise(resolve => requestAnimationFrame(() => resolve()))")
    assert page.locator("[data-visits]").is_visible()
    assert page.evaluate("sessionStorage.length") == 0
    assert [method for method, _, _ in calls] == ["GET"]


@pytest.mark.parametrize("invalid", [{"today": -1}, {"total": "1234"}, {"day": "2027-03-28"}])
def test_invalid_visit_response_stays_hidden(visits, invalid):
    page, calls, reply = visits
    reply.update(invalid)
    with page.expect_event("requestfinished", predicate=lambda r: r.url == BASE + "/api/visits"):
        page.goto(BASE + "/")
    page.locator("footer").scroll_into_view_if_needed()
    page.evaluate("document.dispatchEvent(new Event('visibilitychange'))")
    assert page.locator("[data-visits]").is_hidden()
    assert page.evaluate("sessionStorage.length") == 0
    assert len(calls) == 1
