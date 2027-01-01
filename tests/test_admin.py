"""管理員：電腦上的名單、註冊頁、網頁後台。

    python -m pytest -p no:cacheprovider -q tests/test_admin.py

收件端的攻擊測試在 tests/check_admin.mjs。這裡用瀏覽器的虛擬指紋裝置跑真的 passkey 流程，全部是合成資料，不連網路。
"""

import hashlib
import json
import re
import sqlite3
import threading
import time

import pytest
from test_board import MARKUP, NOW
from test_live import ROOT, ask, dist, put  # noqa: F401
from test_worker import SITEKEY, browser, context, start  # noqa: F401

import admin_desk
import board_desk
import build
import flag_review
import online_submissions as online
import pages

SITE = "https://site.example.test"


@pytest.fixture
def cloud(tmp_path):
    path = tmp_path / "cloud.sqlite3"
    conn = sqlite3.connect(path)
    for file in sorted((ROOT / "migrations").glob("*.sql")):
        conn.executescript(file.read_text(encoding="utf-8"))
    conn.close()
    return online.local(path)


def join(run, name, code="AAAA-0001", role="helper"):
    """跳過瀏覽器，直接放一位已註冊、還沒確認的人。"""
    run(f"INSERT INTO admins(handle, name, role, day) VALUES ('{hashlib.md5(name.encode()).hexdigest()}', '{name}', '{role}', '2026-12-30')")
    key = "k" * 20 + code
    run(f"INSERT INTO passkeys(id, admin, alg, key, code, day) VALUES ('{key}', (SELECT MAX(id) FROM admins), -7, 'k', '{code}', '2026-12-30')")
    return key


def person(run, name):
    return next((p for p in admin_desk.overview(run)["people"] if p["name"] == name), None)


# ── 站長的電腦 ───────────────────────────────────────────


def test_invitation_is_shown_once_and_only_its_hash_is_stored(cloud):
    seen = []
    spy = lambda *steps: seen.extend(steps) or cloud(*steps)  # noqa: E731
    made = admin_desk.act(spy, {"act": "invite", "role": "chief", "reports": True, "id": 0}, SITE)
    # 邀請碼在 # 後面，不會傳到伺服器，也不會出現在交給 wrangler 的指令裡
    token = re.fullmatch(re.escape(SITE) + r"/admin/\?openExternalBrowser=1#invite=([A-Za-z0-9_-]{43})", made["link"])[1]
    hashed = hashlib.sha256(token.encode()).hexdigest()
    assert token not in "".join(seen) and hashed in "".join(seen)
    (row,) = cloud("SELECT * FROM admin_invites")
    assert row["token"] == hashed and (row["role"], row["reports"], row["admin"]) == ("chief", 1, 0)
    assert 23 * 3600000 < row["until"] - time.time() * 1000 <= 24 * 3600000
    assert token not in json.dumps(admin_desk.overview(cloud)) and hashed not in json.dumps(admin_desk.overview(cloud))
    other = admin_desk.act(cloud, {"act": "invite", "role": "helper", "reports": False, "id": 0}, SITE)
    assert other["link"] != made["link"]
    admin_desk.act(cloud, {"act": "cancel"}, SITE)
    assert cloud("SELECT * FROM admin_invites") == []
    with pytest.raises(ValueError, match="ORIGIN"):
        admin_desk.act(cloud, {"act": "invite", "role": "helper", "reports": False, "id": 0}, "")


def test_confirm_reject_permission_and_removal(cloud):
    chief, ming, hua = join(cloud, "年", "AAAA-0001", "chief"), join(cloud, "小明", "AAAA-0002"), join(cloud, "小華", "AAAA-0003")
    do = lambda **order: admin_desk.act(cloud, order, SITE)  # noqa: E731
    do(act="confirm", passkey=chief)
    do(act="confirm", passkey=ming)
    do(act="reject", passkey=hua)
    assert person(cloud, "小華") is None and [d["ready"] for d in person(cloud, "小明")["devices"]] == [1]
    with pytest.raises(ValueError, match="已經有站長"):
        do(act="invite", role="chief", reports=True, id=0)
    number = person(cloud, "小明")["id"]
    do(act="reports", id=number, on=True)
    assert person(cloud, "小明")["reports"] == 1
    # 加裝置時，權限照名單，不照送來的內容
    do(act="invite", role="chief", reports=False, id=number)
    assert cloud("SELECT role, reports, admin FROM admin_invites") == [{"role": "helper", "reports": 1, "admin": number}]
    cloud(f"INSERT INTO admin_sessions VALUES ('{'a' * 64}', {number}, '{ming}', 1, 1)")
    do(act="remove", id=number)
    assert person(cloud, "小明") is None
    assert [cloud(f"SELECT count(*) AS n FROM {t} WHERE admin = {number}")[0]["n"] for t in ("passkeys", "admin_sessions", "admin_invites")] == [0, 0, 0]
    with pytest.raises(ValueError, match="不在名單"):
        do(act="remove", id=number)
    log = [(line["who"], line["act"], line["target"]) for line in admin_desk.overview(cloud)["log"]][::-1]
    assert log == [("站長的電腦", "confirm", "AAAA-0001"), ("站長的電腦", "confirm", "AAAA-0002"), ("站長的電腦", "reject", "AAAA-0003"), ("站長的電腦", "reports-on", str(number)),
                   ("站長的電腦", "invite", str(number)), ("站長的電腦", "remove-admin", str(number))]


def test_revoking_a_device_signs_it_out_but_keeps_the_person(cloud):
    key = join(cloud, "小明")
    admin_desk.act(cloud, {"act": "confirm", "passkey": key}, SITE)
    cloud("INSERT INTO admin_log(at, admin, act, target) VALUES (1, 1, 'login', '')")
    cloud(f"INSERT INTO admin_sessions VALUES ('{'a' * 64}', 1, '{key}', 1, 1)")
    admin_desk.act(cloud, {"act": "reject", "passkey": key}, SITE)
    assert cloud("SELECT * FROM admin_sessions") == [] and person(cloud, "小明")["devices"] == []


def test_existing_owner_devices_posts_and_local_invites_survive_upgrade(tmp_path):
    """先在舊版確認站長的兩台裝置，再套用增量資料表。"""
    path = tmp_path / "upgrade.sqlite3"
    migrations = ROOT / "migrations"
    with sqlite3.connect(path) as conn:
        for file in sorted(migrations.glob("000[1-4]_*.sql")):
            conn.executescript(file.read_text(encoding="utf-8"))
    run = online.local(path)
    first = join(run, "夏", role="chief")
    second = "p" * 24
    run(f"INSERT INTO passkeys(id,admin,alg,key,code,day) VALUES ('{second}',1,-7,'synthetic','0000-0002','2026-12-30')")
    for key in (first, second):
        admin_desk.act(run, {"act": "confirm", "passkey": key}, SITE)
    post(run, "想看新的校系資料")
    admin_desk.act(run, {"act": "invite", "id": 0, "role": "helper", "reports": False}, SITE)
    run(f"INSERT INTO admin_sessions VALUES ('{'a' * 64}',1,'{first}',1,1)")
    tables = ("admins", "passkeys", "admin_sessions", "posts", "admin_invites", "admin_log")

    def snapshot():
        return [run(f"SELECT * FROM {table} ORDER BY rowid") for table in tables]

    before = snapshot()
    with sqlite3.connect(path) as conn:
        conn.executescript((migrations / "0005_team.sql").read_text(encoding="utf-8"))
    assert snapshot() == before
    assert len(person(run, "夏")["devices"]) == 2
    assert run("SELECT * FROM admin_passwords") == []
    # 本機確認或撤銷裝置不能順帶登出或移除另一位密碼管理員。
    run("INSERT INTO admins(handle,name,role,day) VALUES (printf('%032d',2),'阿禾','helper','2026-12-31')",
        "INSERT INTO admin_passwords(admin,salt,verifier,used_on) VALUES (2,printf('%032d',2),printf('%064d',2),'2026-12-31')",
        "INSERT INTO admin_sessions VALUES (printf('%064d',2),2,'',1,1)")
    admin_desk.act(run, {"act": "reject", "passkey": second}, SITE)
    assert [d["id"] for d in person(run, "夏")["devices"]] == [first]
    assert person(run, "阿禾")["role"] == "helper"
    assert run("SELECT admin FROM admin_sessions ORDER BY admin") == [{"admin": 1}, {"admin": 2}]
    admin_desk.act(run, {"act": "remove", "id": 2}, SITE)
    assert run("SELECT * FROM admin_passwords") == []
    assert run("SELECT admin FROM admin_sessions") == [{"admin": 1}]


@pytest.mark.parametrize("order", [
    None, [], {}, {"act": "invite"}, {"act": ["cancel"]}, {"act": "cancel", "id": 1}, {"act": "invite", "role": "owner", "reports": True, "id": 0}, {"act": "invite", "role": "helper", "reports": 1, "id": 0},
    {"act": "invite", "role": "helper", "reports": True, "id": "0"}, {"act": "invite", "role": "helper'--", "reports": True, "id": 0}, {"act": "confirm", "passkey": "x' OR 1=1 --"}, {"act": "confirm", "passkey": 5},
    {"act": "confirm", "passkey": "a" * 1401}, {"act": "remove", "id": True}, {"act": "remove", "id": -1}, {"act": "reports", "id": "1; DROP TABLE admins", "on": True},
])
def test_odd_orders_never_reach_sql(order):
    with pytest.raises((ValueError, TypeError)):
        admin_desk.act(lambda *steps: pytest.fail("不應執行"), order, SITE)


def test_only_this_computer_can_change_the_list(cloud):
    httpd = flag_review.server(cloud, 0, SITE)
    threading.Thread(target=httpd.serve_forever, daemon=True).start()
    url = f"http://127.0.0.1:{httpd.server_address[1]}"
    order, own = {"act": "invite", "role": "helper", "reports": False, "id": 0}, {"Content-Type": "application/json", "Origin": url}
    assert ask(url + "/admins/list", Host="evil.test")[0] == 403 and ask(url + "/admins", Host="evil.test")[0] == 404
    for headers in (own | {"Origin": "https://evil.test"}, own | {"Origin": "null"}, {"Content-Type": "application/json"}, own | {"Content-Type": "text/plain"}, own | {"Host": "evil.test"}):
        assert ask(url + "/admins/act", order, **headers)[0] == 403, headers
    assert cloud("SELECT * FROM admin_invites") == []
    assert ask(url + "/admins/act", order, **own)[0] == 200
    httpd.shutdown()
    httpd.server_close()


def test_replies_from_this_computer_carry_the_owners_name(cloud):
    cloud("INSERT INTO posts(parent, kind, body, owner, day, active) VALUES (0, 'idea', '建議', printf('%064d', 1), 'd', 'd')")
    answer = lambda text: board_desk.act(cloud, {"act": "answer", "id": 1, "text": text, "state": "", "upto": 1})  # noqa: E731
    answer("還沒註冊時回的")
    join(cloud, "Niansia", role="chief")
    answer("註冊後回的")
    assert [p["by"] for p in board_desk.threads(cloud)[0]["replies"]] == ["", "Niansia-站長"]
    assert [line["act"] for line in admin_desk.overview(cloud)["log"]] == ["answer", "answer"]


# ── 頁面與設定 ───────────────────────────────────────────


def test_admin_page_exists_only_online_and_nothing_links_to_it():
    page = pages.admin_page(context(SITEKEY))
    assert "noindex" in page and "admin.css" in page and "board.css" in page
    for other in (pages.board_page(context(SITEKEY)), pages.privacy_page(context(SITEKEY)), pages.report_page(context(SITEKEY)), pages.report_page(context())):
        assert "/admin/" not in other
    # 後台用全站最嚴格的安全政策，不載入任何外部程式
    assert "/admin" not in build.headers(online=True)
    config = (ROOT / "worker/wrangler.toml").read_text(encoding="utf-8")
    assert 'name = "WIDE_RATE"' in config and "\nenabled = false" in config


def test_privacy_page_tells_what_admins_can_see():
    text, table = pages.privacy_page(context(SITEKEY)), (ROOT / "migrations/0004_admin.sql").read_text(encoding="utf-8")
    for words in ("獲准處理檢舉的管理員看得到", "標出暱稱和身分", "都有紀錄，保存一年", "只有管理員登入後台時會用到一個必要的 cookie", "最多 12 小時", "考生的瀏覽器不會有"):
        assert words in text, words
    columns = re.findall(r"^  (\w+) (?:TEXT|INTEGER)", table, re.M)
    assert not {"email", "phone", "ip", "password"} & set(columns)


# ── 真的 passkey 流程 ────────────────────────────────────


@pytest.fixture
def desk(start, browser):  # noqa: F811
    """模擬網站、站長的電腦，以及能開好幾支手機的瀏覽器。"""
    site, database = start("--limit", "200")
    origin, run = site.removesuffix("/submit/").replace("127.0.0.1", "localhost"), online.local(database)
    httpd = flag_review.server(run, 0, origin)
    threading.Thread(target=httpd.serve_forever, daemon=True).start()
    opened, problems, requests = [], [], []

    def phone(path="/admin/", width=390, verified=True, base=origin):
        ctx = browser.new_context(viewport={"width": width, "height": 844})
        opened.append(ctx)
        page = ctx.new_page()
        page.set_default_timeout(8000)
        page.on("pageerror", lambda e: problems.append(str(e)))
        page.on("console", lambda m: problems.append(m.text) if m.type == "error" and "Failed to load resource" not in m.text else None)
        page.on("request", lambda r: requests.append(r))
        page.keys = ctx.new_cdp_session(page)
        page.keys.send("WebAuthn.enable")
        page.key = page.keys.send("WebAuthn.addVirtualAuthenticator", {"options": {"protocol": "ctap2", "transport": "internal", "hasResidentKey": True, "hasUserVerification": True,
                                                                                    "isUserVerified": verified, "automaticPresenceSimulation": True}})["authenticatorId"]
        if path:
            page.goto(base + path)
        return page

    phone.run, phone.origin, phone.requests, phone.computer = run, origin, requests, f"http://127.0.0.1:{httpd.server_address[1]}"

    def member(name, role="helper", reports=False, width=390):
        """從邀請到登入，全部走畫面。"""
        page = phone(None, width)
        page.goto(admin_desk.act(run, {"act": "invite", "role": role, "reports": reports, "id": 0}, origin)["link"])
        page.locator("#admin-name").fill(name)
        page.locator("#admin-create").click()
        page.locator("#admin-made").wait_for()
        admin_desk.act(run, {"act": "confirm", "passkey": person(run, name)["devices"][0]["id"]}, origin)
        page.locator("#admin-made-enter").click()
        page.locator("#admin-desk").wait_for()
        return page

    phone.member = member
    yield phone
    for ctx in opened:
        ctx.close()
    httpd.shutdown()
    httpd.server_close()
    assert not problems


def post(run, text, parent=0):
    n = run("SELECT count(*) AS n FROM posts")[0]["n"] + 1
    day = NOW.date().isoformat()
    run(f"INSERT INTO posts(parent, kind, body, owner, day, active) VALUES ({parent}, '{'' if parent else 'idea'}', {board_desk.literal(text)}, printf('%064d', {n}), '{day}', '{day}')")
    return n


def test_a_slow_next_post_never_gets_the_wrong_reply(desk):
    """存好後下一則還沒載入時，上一則的欄位不能再用，打的字才不會送錯或不見。"""
    run = desk.run
    post(run, "第一則")
    post(run, "第二則")
    ming = desk.member("小明")
    ming.evaluate("() => { const real = fetch; window.fetch = async (...a) => { await new Promise(r => setTimeout(r, 500)); return real(...a); }; }")
    ming.get_by_text("第二則").click()
    ming.locator("#admin-reply").wait_for()
    ming.get_by_role("button", name="看過了，不用回").click()
    ming.get_by_text("已存好，接著看下一則").wait_for()
    assert "第二則" in ming.locator("#admin-body").inner_text() and not ming.locator("#admin-reply").is_editable()
    ming.locator("#admin-reply").fill("給第一則的回覆")
    ming.get_by_label("處理中").check()
    ming.locator("#admin-send").click()
    ming.get_by_text("都處理完了").wait_for()
    assert [(r["parent"], r["body"]) for r in run("SELECT parent, body FROM posts WHERE staff = 1")] == [(1, "給第一則的回覆")]
    assert [r["state"] for r in run("SELECT state FROM posts WHERE parent = 0 ORDER BY id")] == ["doing", ""]


def test_owner_invites_a_friend_who_replies(desk):
    run = desk.run
    post(run, "可以比較兩個系嗎")
    post(run, MARKUP)
    # 站長在電腦上產生自己的註冊連結
    office = desk(None, 1280)
    office.goto(desk.computer + "/admins")
    office.get_by_role("button", name="產生站長的註冊連結").click()
    office.get_by_role("button", name="顯示連結").wait_for()
    assert not office.locator("#link").text_content()
    office.get_by_role("button", name="顯示連結").click()
    link = office.locator("#link").inner_text()
    chief = desk(None)
    chief.goto(link)
    chief.get_by_text("站長邀請你擔任「站長」").wait_for()
    # 名字先檢查，換掉後沿用同一把 passkey
    chief.locator("#admin-name").fill("站長本人")
    chief.locator("#admin-create").click()
    chief.get_by_text("職稱會自動加在後面").wait_for()
    chief.locator("#admin-name").fill("Niansia")
    assert chief.locator("#admin-preview").inner_text() == "Niansia-站長"
    chief.locator("#admin-create").click()
    code = chief.locator("#admin-code").inner_text() if chief.locator("#admin-made").wait_for() is None else ""
    assert len(chief.keys.send("WebAuthn.getCredentials", {"authenticatorId": chief.key})["credentials"]) == 1
    assert "invite" not in chief.url   # 用過的邀請不留在網址
    # 還沒確認就登入不了
    chief.locator("#admin-made-enter").click()
    chief.get_by_text("還在等站長確認").wait_for()
    assert run("SELECT * FROM admin_sessions") == []
    office.get_by_role("button", name="對方註冊好了").click()
    assert office.locator(".code").inner_text() == code
    office.get_by_role("button", name="確認碼相同，確認").click()
    # 「邀請管理員」按下之前就在畫面上，要等確認按鈕消失才算存好
    office.get_by_role("button", name="確認碼相同，確認").wait_for(state="detached")
    office.get_by_role("heading", name="邀請管理員").wait_for()
    chief.locator("#admin-enter").click()
    chief.locator("#admin-desk").wait_for()
    assert chief.locator("#admin-me").inner_text() == "Niansia-站長"
    # 憑證放在程式讀不到的地方，本機儲存也沒有
    (cookie,) = chief.context.cookies()
    assert cookie["httpOnly"] and cookie["sameSite"] == "Strict" and chief.evaluate("document.cookie + JSON.stringify(localStorage)").count(cookie["value"]) == 0
    # 朋友只有留言的權限
    ming = desk.member("小明")
    assert ming.locator("#admin-tabs").is_hidden()
    ming.get_by_text("{{7*7}}").click()
    ming.locator("#admin-reply").wait_for()
    assert ming.locator("#admin-body img, #admin-body script").count() == 0 and not ming.evaluate("window.pwned")
    ming.get_by_role("button", name="看過了，不用回").click()
    ming.get_by_text("已存好，接著看下一則").wait_for()
    ming.locator("#admin-reply").fill("下週就有，請看 https://a.example")
    ming.get_by_label("處理中").check()
    ming.locator("#admin-send").click()
    ming.get_by_text("都處理完了").wait_for()
    # 考生看到的樣子
    visitor = desk("/board/?t=1")
    visitor.locator(".is-staff").wait_for()
    assert visitor.locator(".board-seal").inner_text() == "小明-管理" and visitor.locator(".board-stamp").inner_text() == "處理中"
    assert visitor.locator(".is-staff a").count() == 0   # 只有站長寫的網址會變成連結
    assert visitor.context.cookies() == []
    # 站長看得到紀錄，也能移除。冒用邀請而被拒絕的人，不會被記成站長的電腦。
    admin_desk.act(run, {"act": "reject", "passkey": join(run, "冒名", "BBBB-0001")}, desk.origin)
    run(f"INSERT INTO admin_log(at, admin, act, target) VALUES ({int(time.time() * 1000)}, 99, 'register', 'BBBB-0001')")
    chief.get_by_role("link", name="管理員", exact=True).click()
    chief.get_by_role("heading", name="操作紀錄").wait_for()
    assert re.search(r"小明-管理\s*回覆留言　#1 處理中", chief.locator(".admin-log").inner_text())
    assert re.search(r"站長的電腦\s*撤銷裝置　BBBB-0001", chief.locator(".admin-log").inner_text()) and re.search(r"已刪除的人\s*註冊裝置　BBBB-0001", chief.locator(".admin-log").inner_text())
    chief.locator(".admin-person", has_text="小明").get_by_role("button", name="移除").click()
    chief.get_by_role("button", name="確定移除").click()
    chief.get_by_text("1 位管理員").wait_for()
    ming.reload()
    ming.locator("#admin-login").wait_for()
    ming.locator("#admin-enter").click()
    ming.get_by_text("已經被站長移除").wait_for()
    visitor.reload()
    assert visitor.locator(".board-seal").inner_text() == "管理"
    # 邀請碼只出現在瀏覽器裡，沒有傳進任何網址
    token = link.split("=")[-1]
    assert not any(token in r.url.split("#")[0] or token in r.headers.get("referer", "") for r in desk.requests)
    assert sum(token in (r.post_data or "") for r in desk.requests if r.url.endswith("/api/admin")) >= 2


def test_used_or_wrong_links_and_other_devices_get_nowhere(desk):
    ming = desk.member("小明")
    for link in ("#invite=" + "A" * 43, "#invite=short", "#invite=" + "A" * 43 + "'\"<b>"):
        page = desk("/admin/" + link)
        page.locator("#admin-login").wait_for()
        assert page.locator("#admin-join").is_hidden() and page.locator("#admin-desk").is_hidden()
    # 沒註冊過的裝置沒有鑰匙可用
    stranger = desk()
    stranger.locator("#admin-enter").click()
    stranger.get_by_text("沒有完成，可以再按一次").wait_for()
    assert not stranger.context.cookies()
    # 按登出後，存下來的憑證也沒用
    saved = ming.context.cookies()
    ming.locator("#admin-leave").click()
    ming.get_by_text("已登出").wait_for()
    ming.context.add_cookies(saved)
    ming.reload()
    ming.locator("#admin-login").wait_for()
    # 沒有通過指紋驗證
    ming.keys.send("WebAuthn.setUserVerified", {"authenticatorId": ming.key, "isUserVerified": False})
    ming.locator("#admin-enter").click()
    ming.locator("#admin-alert:not(:empty)").wait_for()
    assert ming.locator("#admin-desk").is_hidden() and desk.run("SELECT * FROM admin_sessions") == []


def test_flagged_reports_need_permission_and_show_pictures(desk):
    run = desk.run
    put(run.__closure__[0].cell_contents, [("001012", "國+英+社", 38), ("001012", "國+英+社", 20)])
    picture = __import__("base64").b64encode((ROOT / "worker/sample.jpg").read_bytes()).decode()
    run(f"INSERT INTO flags(year, dept, subjects, value, reason, day, image) VALUES (116, '001012', '國+英+社', 38, 'fake', '{NOW.date().isoformat()}', '{picture}')")
    page = desk.member("小華", reports=True, width=1280)
    page.get_by_role("link", name="回報檢舉").click()
    page.locator(".admin-shots img").wait_for()
    assert page.locator(".admin-shots img").evaluate("img => img.decode().then(() => img.naturalWidth)") > 100
    text = page.locator("#admin-body").inner_text()
    assert "中國文學系" in text and "像是亂填的　1 人" in text and "國英社 20 級分" in text
    page.get_by_role("button", name="移除").click()
    page.get_by_text("都看完了").wait_for()
    assert run("SELECT state FROM decisions") == [{"state": "remove"}] and run("SELECT count(image) AS n FROM flags") == [{"n": 0}]


def test_expired_login_keeps_the_draft(desk):
    post(desk.run, "建議")
    page = desk.member("小明")
    page.locator(".admin-row").click()
    page.locator("#admin-reply").fill("寫到一半")
    desk.run("DELETE FROM admin_sessions")
    page.locator("#admin-send").click()
    page.get_by_text("登入已經過期").wait_for()
    page.locator("#admin-enter").click()
    page.locator("#admin-reply").wait_for()
    assert page.locator("#admin-reply").input_value() == "寫到一半"
    page.locator("#admin-send").click()
    page.get_by_text("都處理完了").wait_for()
    assert desk.run("SELECT body FROM posts WHERE staff = 1") == [{"body": "寫到一半"}]


@pytest.mark.parametrize("width", [320, 390, 1280])
def test_layout_fits_and_targets_are_large_enough(desk, width):
    run = desk.run
    post(run, "很長的留言" * 60)
    post(run, "隱藏這則", 1)
    put(run.__closure__[0].cell_contents, [("001012", "國+英+社", 38)])
    run("INSERT INTO flags(year, dept, subjects, value, reason, day) VALUES (116, '001012', '國+英+社', 38, 'note', '2026-12-30')")
    page = desk.member("十二個字的暱稱也要排得下", role="chief", width=width)
    for link, ready in (("#board", ".admin-row"), ("#t1", "#admin-reply"), ("#reports", ".admin-claim"), ("#team", ".admin-log")):
        page.evaluate("hash => { location.hash = hash; }", link)
        page.locator(ready).first.wait_for()
        assert page.evaluate("document.documentElement.scrollWidth <= innerWidth"), link
        assert not re.search(r"\b(false|null|undefined|NaN)\b", page.locator(".admin").inner_text()), link
        small = page.locator(".admin :is(button, a, .admin-states label):visible").evaluate_all("els => els.map(e => [e.textContent, e.getBoundingClientRect().height]).filter(([, h]) => h < 39.5)")
        assert not small, (link, small)


def test_browser_without_passkeys_is_told_what_to_do(desk):
    link = admin_desk.act(desk.run, {"act": "invite", "role": "helper", "reports": False, "id": 0}, desk.origin)["link"]
    page = desk(None)
    page.add_init_script("delete window.PublicKeyCredential")
    page.goto(link)
    page.get_by_text("改用手機的 Safari 或 Chrome").wait_for()
    assert page.url == link   # 邀請還沒用掉，要能複製到別的瀏覽器


STRANGE = [{"status": 500, "body": "<h1>oops</h1>"}, {"body": "<b>x", "content_type": "text/html"}, {"json": []}, {"json": None}, {"json": {}}, {"json": {"name": MARKUP, "role": "owner"}},
           {"json": {"name": {}, "role": "__proto__", "reports": "x"}}]


def test_strange_replies_never_open_the_desk(desk):
    page = desk("/privacy/")
    page.route("**/api/admin", lambda route: route.fulfill(**page.reply))
    for page.reply in STRANGE:
        page.goto(desk.origin + "/admin/")
        page.locator("#admin-login").wait_for()
        assert page.locator("#admin-desk").is_hidden() and page.locator(".page-alert").count() == 0, page.reply
        page.locator("#admin-enter").click()
        page.locator("#admin-alert:not(:empty)").wait_for()
        assert page.locator("#admin-desk").is_hidden() and not page.evaluate("window.pwned"), page.reply


def test_strange_addresses_fall_back_to_the_board(desk):
    post(desk.run, "建議")
    page = desk.member("小明")
    for link in ("#%E0%A4%A", "#t" + "9" * 40, "#t1<script>", "#__proto__", "#reports", "#team", "#t0", ""):
        page.goto(desk.origin + "/admin/?" + str(len(link)) + link)
        page.locator(".admin-row, .board-empty, #admin-alert:not(:empty)").first.wait_for()
        assert page.locator("#admin-desk").is_visible() and page.locator(".page-alert").count() == 0, link


# ── 直接在後台邀請、設定密碼和新增站長裝置 ─────────────────────


def web_invite(desk, chief, button):
    """剪貼簿只在這個測試頁面裡，避免碰到電腦上原來的內容。"""
    chief.bring_to_front()
    chief.evaluate("""() => {
        window.copies = [];
        Object.defineProperty(navigator, 'clipboard', {
            configurable: true, value: {writeText: async text => { window.copies.push(text); }}
        });
    }""")
    start = len(desk.requests)
    chief.locator(button).click()
    chief.locator("#admin-link").wait_for()
    assert chief.evaluate("document.documentElement.scrollWidth <= innerWidth")
    actions = [r.post_data_json["act"] for r in desk.requests[start:] if r.url.endswith("/api/admin")]
    assert [a for a in actions if a in ("authorize", "issue")] == ["authorize", "issue"]
    # 預設遮住，也能直接複製。兩個欄位不能同時展開。
    def masked(key):
        return set(chief.locator("#admin-" + key).input_value()) == {"•"}

    assert masked("link") and masked("pin")
    chief.locator("#admin-copy-link").click()
    chief.locator("#admin-copy-pin").click()
    link, pin = chief.evaluate("window.copies")
    assert re.fullmatch(re.escape(desk.origin) + r"/admin/(?:\?openExternalBrowser=1)?#join=[A-Za-z0-9_-]{43}", link)
    assert re.fullmatch(r"[0-9]{8}", pin)
    assert masked("link") and masked("pin")
    chief.get_by_role("button", name="顯示連結").click()
    assert chief.locator("#admin-link").input_value() == link and masked("pin")
    chief.get_by_role("button", name="顯示啟用碼").click()
    assert chief.locator("#admin-pin").input_value() == pin and masked("link")
    chief.locator("#admin-share-done").click()
    chief.locator("#admin-link").wait_for(state="hidden")
    chief.locator(".admin-cancel").first.wait_for()
    return link, pin


def activate_helper(desk, invitation, password, *, reset=False, remember=False):
    link, pin = invitation
    page = desk(None, width=390)
    page.add_init_script("delete window.PublicKeyCredential")
    page.goto(link)
    page.locator("#admin-activation").fill(pin)
    name = page.locator("#admin-nickname")
    if reset:
        assert name.input_value() == "庭安" and not name.is_editable()
    else:
        name.fill("庭安")
    page.locator("#admin-new-password").fill(password)
    page.locator("#admin-save-name").set_checked(remember)
    assert page.evaluate("document.documentElement.scrollWidth <= innerWidth")
    page.locator("#admin-accept").click()
    page.locator("#admin-desk").wait_for()
    assert page.locator("#admin-me").inner_text() == "庭安-管理" and "#join=" not in page.url
    assert page.get_by_role("link", name="管理員", exact=True).count() == 0
    return page


def test_invited_helper_replies_and_returns_with_password_only(desk):
    post(desk.run, "請問校系代碼在哪裡？")
    chief = desk.member("年", role="chief", width=1280)
    chief.get_by_role("link", name="管理員", exact=True).click()
    assert not chief.locator("#admin-include-reports").is_checked()
    link, pin = web_invite(desk, chief, "#admin-issue")
    password = "小徑旁的山茶花在春天開了三朵！"
    page = activate_helper(desk, (link, pin), password, remember=True)
    assert page.locator("#admin-tabs").is_hidden()
    page.locator(".admin-row").click()
    page.locator("#admin-reply").fill("請看校系名稱旁的六位數。")
    page.locator("#admin-send").click()
    page.get_by_text("都處理完了").wait_for()
    page.locator("#admin-leave").click()
    page.locator("#admin-login").wait_for()
    page.reload()
    page.locator("#admin-password").wait_for()
    assert page.locator("#admin-username").input_value() == "庭安"
    assert page.locator("#admin-password").input_value() == ""
    page.locator("#admin-password").fill(password)
    page.locator("#admin-signin").click()
    page.locator("#admin-desk").wait_for()
    assert page.locator("#admin-me").inner_text() == "庭安-管理"
    # 只有暱稱可以記住，原始密碼也不該出現在請求裡。
    token = link.split("#join=")[1]
    stored = page.evaluate("JSON.stringify([localStorage, sessionStorage])")
    assert all(item not in stored for item in (password, pin, token))
    assert page.evaluate("JSON.parse(localStorage.getItem('at.admin-name'))") == "庭安"
    assert all(r.post_data_json["secret"] not in stored for r in desk.requests
               if r.url.endswith("/api/admin") and r.post_data_json["act"] in ("password", "activate"))
    for request in desk.requests:
        assert token not in request.url.split("#")[0] and token not in request.headers.get("referer", "")
        if request.url.endswith("/api/admin"):
            assert password not in json.dumps(request.post_data_json, ensure_ascii=False)
    page.locator("#admin-leave").click()
    page.locator("#admin-forget").click()
    page.reload()
    page.locator("#admin-username").wait_for()
    assert page.locator("#admin-username").input_value() == ""


def test_owner_adds_a_device_without_losing_the_first_one(desk):
    chief = desk.member("年", role="chief", width=320)
    chief.get_by_role("link", name="管理員", exact=True).click()
    link, pin = web_invite(desk, chief, "#admin-add-device")
    other = desk(None, width=1280)
    other.goto(link)
    other.locator("#admin-activation").fill(pin)
    assert other.locator("#admin-new-password").is_hidden()
    other.locator("#admin-accept").click()
    other.locator("#admin-enter").click()
    other.locator("#admin-desk").wait_for()
    assert other.locator("#admin-me").inner_text() == "年-站長"
    assert [k["ready"] for k in person(desk.run, "年")["devices"]] == [1, 1]
    chief.reload()
    chief.locator("#admin-desk").wait_for()
    assert chief.locator("#admin-me").inner_text() == "年-站長"


def test_password_reset_keeps_approved_passkeys_and_replaces_only_password_sessions(desk):
    chief = desk.member("年", role="chief")
    original = desk.member("庭安", reports=True)
    chief.get_by_role("link", name="管理員", exact=True).click()
    first = web_invite(desk, chief, ".admin-reset")
    previous = activate_helper(desk, first, "剛烤好的紅豆麵包出爐，大家都來了！", reset=True)
    chief.reload()
    second = web_invite(desk, chief, ".admin-reset")
    current = activate_helper(desk, second, "星期六沿著海岸線騎單車去看日落。", reset=True)
    assert current.evaluate("localStorage.getItem('at.admin-name')") is None
    previous.reload()
    previous.locator("#admin-login").wait_for()
    for page in (original, current):
        page.reload()
        page.get_by_role("link", name="回報檢舉").wait_for()
        assert page.locator("#admin-me").inner_text() == "庭安-管理"
    original.bring_to_front()
    original.locator("#admin-leave").click()
    original.locator("#admin-enter").click()
    original.locator("#admin-desk").wait_for()
    assert original.locator("#admin-me").inner_text() == "庭安-管理"
