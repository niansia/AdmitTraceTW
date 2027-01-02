"""留言板：考生的頁面、站長後台，以及兩邊接起來的樣子。

    python -m pytest -p no:cacheprovider -q tests/test_board.py

收件規則由 tests/check_board.mjs 檢查。全部使用合成資料，不連網路。
"""

import json
import re
import sqlite3
import threading
from datetime import datetime, timedelta, timezone

import pytest
from test_live import ROOT, ask, dist, visit  # noqa: F401
from test_worker import SITEKEY, browser, context, start  # noqa: F401

import board_desk
import flag_review
import online_submissions as online
import pages
from submission import BOARD_DAYS, HIDDEN_DAYS

MARKUP = "<img src=x onerror=window.pwned=1> <script>window.pwned=1</script> javascript:alert(1) {{7*7}}"
NOW = datetime.now(timezone(timedelta(hours=8)))
TODAY = NOW.date().isoformat()


@pytest.fixture
def cloud(tmp_path):
    """本機模擬的資料庫，放三串留言。"""
    path = tmp_path / "cloud.sqlite3"
    conn = sqlite3.connect(path)
    for file in sorted((ROOT / "migrations").glob("*.sql")):
        conn.executescript(file.read_text(encoding="utf-8"))
    rows = [(0, "idea", "可以比較兩個系嗎", 0, 0), (0, "bug", MARKUP, 0, 0), (0, "talk", "大家加油", 0, 0), (1, "", "我也想要", 0, 0), (1, "", "已經在做了", 1, 0)]
    for i, (parent, kind, body, staff, weight) in enumerate(rows):
        conn.execute("INSERT INTO posts(parent, kind, body, owner, staff, weight, day, active) VALUES (?, ?, ?, ?, ?, ?, '2026-12-30', '2026-12-30')",
                     (parent, kind, body, "" if staff else f"{i:064d}", staff, weight))
    conn.execute("UPDATE posts SET weight = 4 WHERE id = 3")
    conn.executemany("INSERT INTO board_flags(post, reason, day) VALUES (3, ?, '2026-12-30')", [("private",), ("private",)])
    conn.commit()
    conn.close()
    return online.local(path)


def thread(run, number):
    return next(t for t in board_desk.threads(run) if t["id"] == number)


# ── 站長的工具 ───────────────────────────────────────────


def test_answer_marks_and_is_public(cloud):
    before = cloud("SELECT n FROM changes WHERE id = 2")[0]["n"]
    cloud("UPDATE snapshot SET made = 5, body = 'x' WHERE id = 2")
    done = board_desk.act(cloud, {"act": "answer", "id": 1, "text": " 下週上線。\r\n請見 https://a.example ", "state": "done", "upto": 5})
    assert done == {"ok": True, "id": 6, "day": datetime.now().date().isoformat(), "text": "下週上線。\n請見 https://a.example"}
    t = thread(cloud, 1)
    assert t["state"] == "done" and t["handled"] == 5 and t["replies"][-1] | {"day": ""} == {
        "id": 6, "text": done["text"], "day": "", "staff": True, "author": False, "gone": False, "hidden": False, "held": False, "cleared": False, "flags": [], "by": ""}
    assert cloud("SELECT n FROM changes WHERE id = 2")[0]["n"] > before and cloud("SELECT made FROM snapshot WHERE id = 2")[0]["made"] == 0
    assert cloud("SELECT n FROM changes WHERE id = 1") == [{"n": 1}]   # 不會連即時回報一起重算
    # 只改結果、不寫字
    board_desk.act(cloud, {"act": "answer", "id": 1, "text": "", "state": "declined", "upto": 6})
    assert thread(cloud, 1)["state"] == "declined" and len(thread(cloud, 1)["replies"]) == 3


def test_waiting_list_follows_what_the_owner_has_seen(cloud, capsys):
    waiting = lambda: [t["id"] for t in board_desk.threads(cloud) if board_desk.waiting(t)]  # noqa: E731
    assert waiting() == [3, 2, 1]
    board_desk.act(cloud, {"act": "seen", "id": 2, "upto": 2})
    board_desk.act(cloud, {"act": "answer", "id": 1, "text": "好", "state": "", "upto": 5})
    assert waiting() == [3]
    cloud("INSERT INTO posts(parent, kind, body, owner, day, active) VALUES (1, '', '那什麼時候', printf('%064d', 9), 'd', 'd')")
    assert waiting() == [3, 1]
    # 看過了，但檢舉還沒決定
    board_desk.act(cloud, {"act": "seen", "id": 3, "upto": 3})
    assert waiting() == [3, 1] and thread(cloud, 3)["held"] and thread(cloud, 3)["flags"] == [["露出個人資料", 2]]
    board_desk.show(cloud)
    assert "2 則等你看" in capsys.readouterr().out
    board_desk.act(cloud, {"act": "show", "id": 3})
    assert waiting() == [1] and thread(cloud, 3)["cleared"]


def test_hide_can_be_undone_and_own_reply_withdrawn(cloud):
    board_desk.act(cloud, {"act": "hide", "id": 4})
    assert thread(cloud, 1)["replies"][0]["hidden"] and cloud("SELECT shown FROM posts WHERE id = 4") == [{"shown": 0}]
    board_desk.act(cloud, {"act": "show", "id": 4})
    assert cloud("SELECT shown, hidden_on FROM posts WHERE id = 4") == [{"shown": 1, "hidden_on": ""}]
    board_desk.act(cloud, {"act": "withdraw", "id": 5})
    assert [p["id"] for p in thread(cloud, 1)["replies"]] == [4]
    board_desk.act(cloud, {"act": "withdraw", "id": 4})   # 收回只對站長自己的回覆有效
    assert [p["id"] for p in thread(cloud, 1)["replies"]] == [4]


@pytest.mark.parametrize("order", [
    None, [], {}, {"act": "answer"}, {"act": "drop", "id": 1}, {"act": ["hide"], "id": 1}, {"act": "hide", "id": "1"}, {"act": "hide", "id": True}, {"act": "hide", "id": 0},
    {"act": "hide", "id": "1 OR 1=1"}, {"act": "hide", "id": 1, "extra": 1}, {"act": "answer", "id": 1, "text": "x", "state": "done'--", "upto": 1},
    {"act": "answer", "id": 1, "text": "x", "state": ["done"], "upto": 1}, {"act": "answer", "id": 1, "text": 5, "state": "", "upto": 1},
    {"act": "answer", "id": 1, "text": "x" * 1001, "state": "", "upto": 1}, {"act": "seen", "id": 1, "upto": "9; DROP TABLE posts"},
])
def test_odd_orders_never_reach_sql(order):
    with pytest.raises((ValueError, TypeError)):
        board_desk.act(lambda *steps: pytest.fail("不應執行"), order)


def test_any_text_is_stored_as_plain_text(cloud):
    text = "'); DROP TABLE posts;-- \" \\ %s ? :x /* 引號 '' */ 😀\n第二行"
    assert board_desk.act(cloud, {"act": "answer", "id": 1, "text": text + "\x00\x07\ud800", "state": "", "upto": 1})["text"] == text
    assert thread(cloud, 1)["replies"][-1]["text"] == text and len(board_desk.threads(cloud)) == 3
    # 傳給 wrangler 的指令裡沒有原文，也不會多出分號
    seen = []
    board_desk.act(lambda *steps: seen.extend(steps) or [{"id": 1}], {"act": "answer", "id": 1, "text": text, "state": "", "upto": 1})
    assert "DROP" not in "".join(seen) and not any(";" in step for step in seen) and re.search(r"CAST\(X'[0-9a-f]+' AS TEXT\)", "".join(seen))


def test_missing_threads_are_reported(cloud):
    for order in ({"act": "answer", "id": 99, "text": "x", "state": "", "upto": 1}, {"act": "answer", "id": 99, "text": "", "state": "done", "upto": 1}, {"act": "answer", "id": 4, "text": "x", "state": "", "upto": 1},
                  {"act": "hide", "id": 99}, {"act": "hide", "id": 5}, {"act": "seen", "id": 99, "upto": 1}):
        with pytest.raises(ValueError, match="不在了"):
            board_desk.act(cloud, order)
    assert cloud("SELECT count(*) AS n FROM posts")[0]["n"] == 5


def test_several_statements_go_through_wrangler_at_once(monkeypatch, tmp_path):
    cli = tmp_path / "node_modules/wrangler/bin/wrangler.js"
    cli.parent.mkdir(parents=True)
    cli.touch()
    monkeypatch.setattr(online, "WORKER", tmp_path)
    seen = {}

    def fake(command, **options):
        seen["command"] = command
        return online.subprocess.CompletedProcess(command, 0, json.dumps(seen["reply"]), "少了一句")

    monkeypatch.setattr(online.subprocess, "run", fake)
    ok = lambda rows: {"success": True, "results": rows}  # noqa: E731
    seen["reply"] = [ok([]), ok([{"id": 7}])]
    assert online.remote("UPDATE a", "SELECT b") == [{"id": 7}] and seen["command"][-1] == "UPDATE a;\nSELECT b"
    for reply in ([ok([])], [ok([]), {"success": False, "results": []}]):
        seen["reply"] = reply
        with pytest.raises(SystemExit, match="少了一句"):
            online.remote("UPDATE a", "SELECT b")


@pytest.fixture
def desk(cloud):
    httpd = flag_review.server(cloud, 0)
    threading.Thread(target=httpd.serve_forever, daemon=True).start()
    cloud.url = f"http://127.0.0.1:{httpd.server_address[1]}"
    yield cloud
    httpd.shutdown()
    httpd.server_close()


def test_only_this_computer_and_this_page_can_answer(desk):
    order, own = {"act": "hide", "id": 1}, {"Content-Type": "application/json", "Origin": desk.url}
    assert ask(desk.url + "/board/threads", Host="evil.test")[0] == 403 and ask(desk.url + "/board", Host="evil.test")[0] == 404
    for headers in (own | {"Origin": "https://evil.test"}, own | {"Origin": "null"}, {"Content-Type": "application/json"}, own | {"Content-Type": "text/plain"}, own | {"Host": "evil.test"}):
        assert ask(desk.url + "/board/act", order, **headers)[0] == 403, headers
    assert ask(desk.url + "/board/act", {"act": "answer", "id": 1, "text": "x" * 11000, "state": "", "upto": 1}, **own)[0] == 413
    assert ask(desk.url + "/board/act", order | {"id": "1"}, **own)[0] == 500
    assert desk("SELECT count(*) AS n FROM posts WHERE hidden_on <> ''")[0]["n"] == 0
    assert ask(desk.url + "/board/act", order, **own)[0] == 200


@pytest.mark.parametrize("width", [390, 1280])
def test_desk_answers_and_moves_on(desk, browser, width):  # noqa: F811
    ctx = browser.new_context(viewport={"width": width, "height": 850})
    page, problems = ctx.new_page(), []
    page.set_default_timeout(8000)
    page.on("pageerror", lambda e: problems.append(str(e)))
    page.on("console", lambda m: problems.append(m.text) if m.type == "error" and "Failed to load resource" not in m.text else None)
    page.on("request", lambda r: problems.append(r.url) if not r.url.startswith(desk.url) else None)
    page.goto(desk.url + "/board")
    detail, tabs = page.locator("#detail"), page.locator("#tabs")
    saved = lambda: page.wait_for_selector("#tabs [role=status]:empty", state="attached")  # noqa: E731
    page.get_by_text("已自動隱藏，等你決定").wait_for()
    assert "待處理 3" in tabs.inner_text() and "被檢舉 1" in tabs.inner_text()
    page.get_by_role("button", name="沒問題，留下").click()
    page.get_by_role("button", name="看過了，不用回").click()
    # 看完自動跳到下一則。別人寫的程式碼只是文字。
    page.get_by_text("{{7*7}}").first.wait_for()
    assert MARKUP in detail.inner_text() and detail.locator("img, script").count() == 0 and not page.evaluate("window.pwned")
    assert page.locator("#send").is_disabled()
    page.locator("#reply").fill("收到，正在修。")
    page.get_by_role("button", name="處理中").click()
    page.keyboard.press("Control+Enter")
    page.get_by_text("可以比較兩個系嗎").first.wait_for()
    saved()
    assert thread(desk, 2)["state"] == "doing" and thread(desk, 2)["replies"][0]["text"] == "收到，正在修。" and thread(desk, 3)["cleared"]
    # 存檔失敗時還原，字還在
    page.route("**/board/act", lambda route: route.fulfill(status=500, json={"error": "登入過期"}))
    page.locator("#reply").fill("這句不能不見")
    page.locator("#send").click()
    page.get_by_text("沒有存成功：登入過期").wait_for()
    saved()
    assert page.locator("#reply").input_value() == "這句不能不見" and "待處理 1" in tabs.inner_text()
    page.unroute("**/board/act")
    page.locator("#send").click()
    page.get_by_text("都處理完了").wait_for()
    saved()
    assert thread(desk, 1)["replies"][-1]["text"] == "這句不能不見"
    page.get_by_role("button", name="全部 3").click()
    page.locator("#list button").first.click()
    page.locator("article.first").get_by_role("button", name="隱藏").click()
    page.get_by_role("button", name="恢復").wait_for()
    saved()
    assert thread(desk, 3)["hidden"] and page.evaluate("document.documentElement.scrollWidth <= innerWidth")
    assert not problems
    ctx.close()


# ── 考生的頁面 ───────────────────────────────────────────


def test_board_is_off_until_the_receiver_is_configured():
    off = pages.report_page(context()) + pages.privacy_page(context())
    assert "/board/" not in off and "留言板" not in off
    page = pages.board_page(context(SITEKEY))
    assert "noindex" in page and "board.css" in page
    assert set(dict(pages.BOARD_REASONS)) == set(board_desk.REASONS)
    source = (ROOT / "worker/src/board.js").read_text(encoding="utf-8")
    assert re.findall(r"(\w+): \d", re.search(r"FLAG_WEIGHTS = (.+);", source)[1]) == list(board_desk.REASONS)
    assert json.loads(re.search(r"const KINDS = (.+);", source)[1]) == [k for k, _ in pages.BOARD_KINDS]


def test_mobile_shortcuts_keep_board_visible(browser):
    # 用完整選單，避免少了落點與題庫的測試頁剛好不必滑動。
    ctx = context(SITEKEY) | {"has_placement": True, "interviews": True}
    docs = {"/privacy/": pages.privacy_page(ctx), "/board/": pages.board_page(ctx),
            "/data/": pages.data_page(ctx, {"years": [], "depts": {}})}
    origin = "https://preview.example.test"

    def serve(route):
        path = route.request.url.removeprefix(origin).split("?")[0]
        if path in docs:
            route.fulfill(content_type="text/html; charset=utf-8", body=docs[path])
        elif path == "/api/board":
            route.fulfill(json={"posts": [], "more": False})
        elif path.startswith("/static/"):
            route.fulfill(path=ROOT / "site" / path.lstrip("/"))
        else:
            route.abort()

    session = browser.new_context(viewport={"width": 390, "height": 844}, has_touch=True, reduced_motion="reduce")
    try:
        session.route("**/*", serve)
        page = session.new_page()
        page.set_default_timeout(4000)
        page.goto(origin + "/privacy/")
        bar = page.get_by_role("navigation", name="快速選單")
        board_link = bar.get_by_role("link", name="留言板")
        position = board_link.bounding_box()
        assert position and position["x"] + position["width"] <= 390 and position["height"] >= 40
        page.get_by_role("button", name="顯示右側選項").tap()
        page.wait_for_function("document.querySelector('.tabbar-links').scrollLeft > 0")
        assert board_link.bounding_box() == position
        assert page.evaluate("!scrollX && !scrollY && document.documentElement.scrollWidth <= innerWidth")
        bar.get_by_role("link", name="資料說明").tap()
        page.wait_for_url(origin + "/data/")
        active = bar.locator('[aria-current="page"]')
        assert active.inner_text() == "資料說明"
        assert active.evaluate("""link => {
          const box = link.getBoundingClientRect(), view = link.parentElement.getBoundingClientRect();
          return box.left >= view.left - 1 && box.right <= view.right + 1;
        }""")
        page.get_by_role("button", name="顯示左側選項").tap()
        page.wait_for_function("document.querySelector('.tabbar-links').scrollLeft === 0")
        bar.get_by_role("link", name="查校系").focus()
        page.keyboard.press("ArrowRight")
        assert bar.get_by_role("link", name="劃卡試算").evaluate("a => a === document.activeElement")
        board_link.tap()
        page.wait_for_url(origin + "/board/")
        assert board_link.get_attribute("aria-current") == "page"
        page.set_viewport_size({"width": 768, "height": 390})
        bar.locator("button:visible").first.wait_for(state="hidden")
        assert board_link.is_visible()
        page.set_viewport_size({"width": 900, "height": 500})
        assert bar.is_hidden() and page.locator('.top-nav a[href="/board/"]').is_visible()
    finally:
        session.close()


def test_privacy_page_matches_the_board():
    text = pages.privacy_page(context(SITEKEY))
    source, table = (ROOT / "worker/src/board.js").read_text(encoding="utf-8"), (ROOT / "migrations/0003_board.sql").read_text(encoding="utf-8")
    for words in ("馬上公開", f"整串 {BOARD_DAYS} 天", f"{HIDDEN_DAYS} 天後刪除", "刪除金鑰的雜湊", "IP 位址", "清除紀錄", f"一天最多 {re.search(r'PER_NETWORK = (.+);', source)[1]} 則", "兩個不同網路檢舉露出個資，或三個不同網路"):
        assert words in text, words
    tables = {name: re.findall(r"^  (\w+) (?:TEXT|INTEGER)", body, re.M) for name, body in re.findall(r"CREATE TABLE (\w+) \((.*?)\n\) STRICT", table, re.S)}
    assert tables == {
        "posts": ["id", "parent", "kind", "body", "owner", "staff", "author", "state", "likes", "weight", "cleared", "hidden_on", "gone", "handled", "day", "active", "shown"],
        "board_flags": ["id", "post", "reason", "day"], "board_usage": ["tag", "day", "n"]}
    assert "weight < 3" in table and "private: 2" in source


@pytest.fixture
def board(visit):  # noqa: F811
    """留言板全年開放，所以時鐘用現在。"""
    def run(path="/board/", width=390):
        return visit(path, width=width, day=NOW)

    run.problems, run.requests, run.database, run.origin = visit.problems, visit.requests, visit.database, visit.origin
    return run


def write(page, text, kind="建議"):
    page.get_by_role("link", name="寫留言").click()
    page.get_by_label(kind, exact=True).check()
    page.locator("#board-text").fill(text)
    page.locator("#board-send").click()
    page.get_by_text("留言已公開").wait_for()


def test_write_answer_and_delete_from_both_sides(board):
    page = board()
    page.get_by_text("還沒有人留言").wait_for()
    assert not any("cloudflare" in r.url for r in board.requests)   # 送出前不載入真人驗證
    write(page, "希望可以比較兩個系\n" + MARKUP.replace("javascript:", ""))
    assert re.search(r"/board/\?t=1$", page.url) and page.locator("#board-posts img, #board-posts script").count() == 0
    body = page.locator(".board-body").inner_text()
    assert body.startswith("希望可以比較兩個系\n<img src=x") and "今天" in page.locator(".is-first").inner_text() and "你寫的" in page.locator(".is-first").inner_text()
    # 內容只在請求本文裡，不進網址，也不帶 cookie
    (sent,) = [r for r in board.requests if r.method == "POST"]
    assert sent.url.endswith("/api/board") and "cookie" not in sent.headers and json.loads(sent.post_data)["act"] == "post"
    # 別人回覆，並且按同感
    other = board("/board/?t=1")
    other.locator(".is-first").wait_for()
    assert other.get_by_role("button", name="刪除").count() == 0
    other.get_by_role("button", name=re.compile("同感")).click()
    other.locator('.is-first .board-like[aria-pressed="true"]').get_by_text("1").wait_for()
    other.locator("#board-text").fill("我也想要")
    other.locator("#board-send").click()
    other.get_by_text("回覆已公開").wait_for()
    # 站長回覆並蓋章，網址只有在站長的回覆裡才是連結
    run = online.local(board.database)
    board_desk.act(run, {"act": "answer", "id": 1, "text": "做好了：https://site.example.test/placement/，謝謝。", "state": "done", "upto": 2})
    page.reload()
    page.locator(".is-staff").wait_for()
    staff = page.locator(".is-staff")
    assert "站長" in staff.inner_text() and staff.locator("a").get_attribute("href") == "https://site.example.test/placement/"
    assert page.locator(".board-stamp").inner_text() == "已完成" and page.locator(".board-count").inner_text() == "2 則回覆"
    assert staff.get_by_role("button").count() == 0
    page.locator("#board-text").fill("太棒了")
    page.locator("#board-send").click()
    page.get_by_text("原留言者").wait_for()
    # 回清單，篩選已完成
    page.get_by_role("link", name="← 全部留言").click()
    page.locator(".board-row").wait_for()
    page.get_by_role("button", name="已完成").click()
    assert page.locator(".board-row").count() == 1 and "站方已回覆" in page.locator(".board-row").inner_text()
    page.get_by_role("button", name="處理中").click()
    page.get_by_text("目前沒有這一類").wait_for()
    # 按兩次才刪除。別人的回覆留著。
    page.get_by_role("button", name="全部", exact=True).click()
    page.locator(".board-open").click()
    page.locator(".is-first").get_by_role("button", name="刪除").click()
    page.get_by_role("button", name="確定刪除").click()
    page.get_by_text("已刪除。").wait_for()
    assert page.locator(".board-row").count() == 0
    other.reload()
    other.get_by_text("留言者刪除了這則留言").wait_for()
    assert "我也想要" in other.locator("#board-posts").inner_text() and other.locator("#board-write").is_hidden()
    assert run("SELECT body, owner FROM posts WHERE id = 1") == [{"body": "", "owner": ""}]


def test_flagging_hides_after_enough_people(board):
    page = board()
    write(page, "某某某的電話是……", "聊聊")
    other = board("/board/?t=1")
    other.get_by_role("button", name="檢舉").click()
    assert other.locator("#board-flag-send").is_disabled() and "某某某" in other.locator("#board-flag-quote").inner_text()
    other.get_by_label("露出個人資料").check()
    other.locator("#board-flag-send").click()
    other.get_by_text("已送出檢舉，管理員會看").wait_for()
    run = online.local(board.database)
    assert run("SELECT weight, shown FROM posts") == [{"weight": 2, "shown": 1}]
    run("UPDATE posts SET weight = 4")
    other.reload()
    other.get_by_text("這則留言不在了").wait_for()
    assert other.locator("#board-write").is_hidden()


def test_failures_keep_what_was_written(board):
    page = board("/board/?new=1")
    text = page.locator("#board-text")
    page.get_by_label("聊聊", exact=True).check()
    assert page.locator("#board-send").is_disabled()
    text.fill("字" * 501)
    assert page.locator("#board-send").is_disabled() and page.locator("#board-count").inner_text() == "501／500"
    text.fill("加我好友 https://spam.example")
    page.locator("#board-send").click()
    page.locator("#board-error").get_by_text("請拿掉再送").wait_for()
    assert text.input_value().startswith("加我好友")
    # 收件端收到了、但回覆在路上斷掉。再按一次不會變成兩則。
    text.fill("只能有一則")
    page.route("**/api/board", lambda route: (route.fetch(), route.abort())[1] if route.request.method == "POST" else route.continue_())
    page.locator("#board-send").click()
    page.locator("#board-error").get_by_text("同一則不會重複").wait_for()
    page.unroute("**/api/board")
    page.locator("#board-send").click()
    page.get_by_text("留言已公開").wait_for()
    assert online.local(board.database)("SELECT body FROM posts") == [{"body": "只能有一則"}]
    # 換畫面再回來，沒送出的還在
    page.goto(board.origin + "/board/")
    page.get_by_role("link", name="寫留言").click()
    text.fill("還沒寫完")
    page.get_by_role("link", name="留言板", exact=True).first.click()
    page.get_by_role("link", name="寫留言").click()
    assert text.input_value() == "還沒寫完"


@pytest.mark.parametrize("fail, words", [("window.fail = 1", "真人驗證沒有完成"), ("", "請等一分鐘"), ("", "暫停收新的留言")])
def test_errors_say_what_to_do(board, fail, words):
    page = board("/board/?new=1")
    if fail:
        page.evaluate(fail)
    else:
        code = "rate" if "分鐘" in words else "paused"
        page.route("**/api/board", lambda route: route.fulfill(status=429, json={"error": code}) if route.request.method == "POST" else route.continue_())
    page.get_by_label("建議", exact=True).check()
    page.locator("#board-text").fill("測試")
    page.locator("#board-send").click()
    page.locator("#board-error").get_by_text(words).wait_for()
    assert page.locator("#board-send").is_enabled() and page.locator("#board-text").input_value() == "測試"


def test_like_is_undone_when_it_was_not_saved(board):
    page = board()
    write(page, "一則")
    page.route("**/api/board", lambda route: route.abort() if route.request.method == "POST" else route.continue_())
    page.get_by_role("button", name=re.compile("同感")).click()
    page.get_by_text("沒有記到你的同感").wait_for()
    assert page.locator('.is-first .board-like').get_attribute("aria-pressed") == "false"
    assert page.evaluate("JSON.parse(localStorage.getItem('at.board')).liked") == []


def test_records_can_be_cleared(board):
    page = board()
    page.get_by_text("還沒有人留言").wait_for()
    assert page.evaluate("localStorage.getItem('at.board')") is None and page.locator("#board-mine").is_hidden()
    write(page, "一則")
    page.goto(board.origin + "/board/")
    page.locator(".board-row").wait_for()
    page.get_by_role("button", name="清除紀錄").click()
    assert page.evaluate("localStorage.getItem('at.board')") is None and page.locator("#board-mine").is_hidden()
    page.locator(".board-open").click()
    page.get_by_role("button", name="檢舉").wait_for()
    assert page.get_by_role("button", name="刪除").count() == 0


def test_older_messages_and_sorting(board):
    page = board()
    page.get_by_text("還沒有人留言").wait_for()
    run = online.local(board.database)
    run("WITH RECURSIVE n(i) AS (SELECT 1 UNION ALL SELECT i + 1 FROM n WHERE i < 130) INSERT INTO posts(parent, kind, body, owner, likes, day, active) "
        "SELECT 0, 'talk', '第' || i || '則', printf('%064d', i), i % 50, '2026-01-02', '2026-01-02' FROM n", *board_desk.RENEW)
    page.reload()
    page.locator(".board-row").first.wait_for()
    assert page.locator(".board-row").count() == 100
    page.locator("#board-more").click()
    page.get_by_text("第1則", exact=True).wait_for()
    assert page.locator(".board-row").count() == 130 and page.locator("#board-more").is_hidden()
    page.locator("#board-sort").select_option("likes")
    assert page.locator(".board-open").first.inner_text() == "第99則"


# ── 壞掉或惡意的內容 ─────────────────────────────────────

STRANGE = [{"json": {"posts": None}}, {"json": []}, {"body": "<html>登入 Wi-Fi</html>", "content_type": "text/html"}, {"status": 503, "json": {"error": "storage"}}, {"body": ""}]


@pytest.mark.parametrize("path", ["/board/", "/board/?t=1"])
def test_unreadable_replies_offer_a_retry(board, path):
    page = board("/privacy/")
    page.route(re.compile("/api/board"), lambda route: route.fulfill(**page.reply))
    for page.reply in STRANGE:
        page.goto(board.origin + path)
        page.get_by_text("暫時讀不到留言").wait_for()
        assert page.get_by_role("button", name="再試一次").is_visible() and page.locator(".page-alert").count() == 0


def test_hostile_replies_are_dropped_or_shown_as_text(board):
    good = {"id": 5, "parent": 0, "kind": "idea", "text": MARKUP, "day": TODAY, "state": "done", "likes": 1, "replies": 1, "answered": 0, "staff": 0, "author": 0, "gone": 0}
    bad = [None, "x", {"id": "5"}, good | {"id": -1}, good | {"id": 6, "text": 5}, good | {"id": 7, "day": MARKUP}, good | {"id": 8, "text": "x" * 3000}]
    odd = good | {"id": 9, "kind": "__proto__", "state": "constructor", "likes": MARKUP, "replies": -5, "staff": "1", "text": "https://evil.example/x"}
    page = board("/privacy/")
    page.route("**/api/board", lambda route: route.fulfill(json={"posts": [good, *bad, odd], "more": "yes"}))
    page.route("**/api/board/5", lambda route: route.fulfill(json={"posts": [good, odd | {"parent": 5}]}))
    page.goto(board.origin + "/board/")
    page.locator(".board-row").first.wait_for()
    assert page.locator(".board-row").count() == 2 and page.locator(".board-stamp").count() == 1 and page.locator("#board-more").is_hidden()
    page.locator(".board-open").first.click()
    page.locator(".board-post").nth(1).wait_for()
    # 沒有蓋站長章的，網址不會變成連結
    assert page.locator(".board-post a, .board-post img, .is-staff").count() == 0 and not page.evaluate("window.pwned")


@pytest.mark.parametrize("path", ["/board/?t=__proto__", "/board/?t=0", "/board/?t=" + "9" * 400, "/board/?t=1%27%20OR%201=1", "/board/?t=99", "/board/?new=%3Cscript%3E", "/board/#%E0%A4%A"])
def test_hostile_addresses_do_not_break_the_page(board, path):
    page = board(path)
    page.get_by_text(re.compile("還沒有人留言|這則留言不在了|這則是")).first.wait_for()
    assert page.locator(".page-alert").count() == 0


@pytest.mark.parametrize("stored", ["[[[[", "null", "5", '{"keys":[],"liked":{}}', '{"keys":{"__proto__":"x","1":"zz","2":5},"liked":["1",-1,null,1e999]}', "很多筆"])
def test_broken_local_records_do_not_break_the_page(board, stored):
    if stored == "很多筆":
        stored = json.dumps({"keys": {str(i): "a" * 32 for i in range(1, 9000)}, "liked": list(range(1, 9000))})
    page = board("/privacy/")
    page.evaluate("value => localStorage.setItem('at.board', value)", stored)
    page.goto(board.origin + "/board/")
    page.get_by_text("還沒有人留言").wait_for()
    write(page, "照樣可以留言")
    kept = page.evaluate("JSON.parse(localStorage.getItem('at.board'))")
    assert re.fullmatch(r"[0-9a-f]{32}", kept["keys"]["1"]) and len(kept["keys"]) <= 201 and len(kept["liked"]) <= 500


@pytest.mark.parametrize("width", [320, 390, 900, 1120, 1280])
def test_layout_fits_and_targets_are_large_enough(board, width):
    page = board(width=width)
    page.get_by_text("還沒有人留言").wait_for()
    run = online.local(board.database)
    long = "長" * 60 + "A" * 300
    run(f"INSERT INTO posts(parent, kind, body, owner, likes, state, day, active) VALUES (0, 'bug', '{long}', printf('%064d', 1), 99999, 'declined', '{TODAY}', '{TODAY}')",
        f"INSERT INTO posts(parent, kind, body, owner, staff, day, active) VALUES (1, '', '{long}', '', 1, '{TODAY}', '{TODAY}')", *board_desk.RENEW)
    for path, ready in (("/board/", ".board-row"), ("/board/?t=1", ".is-staff"), ("/board/?new=1", "#board-write")):
        page.goto(board.origin + path)
        page.locator(ready).wait_for()
        assert page.evaluate("document.documentElement.scrollWidth <= innerWidth"), path
        sizes = page.locator(".board :is(button, select, .btn, .board-back, .board-kinds span):visible").evaluate_all("els => els.map(e => [e.textContent, e.getBoundingClientRect().height])")
        assert sizes and min(size for _, size in sizes) >= 40, (path, sizes)
        # 選單多了一項，仍然排成一行
        assert all(h < 45 for h in page.locator(".top-nav a").evaluate_all("els => els.map(e => e.offsetHeight)"))
    page.goto(board.origin + "/board/?t=1")
    page.get_by_role("button", name="檢舉").click()
    assert page.evaluate("document.documentElement.scrollWidth <= innerWidth")
