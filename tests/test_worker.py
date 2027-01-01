"""線上收件：從填寫頁送出一筆合成回報，進待審區，匯出後由審核工具讀到。

    python -m pytest -p no:cacheprovider -q tests/test_worker.py

使用 worker/dev.mjs 在本機模擬，Turnstile 換成假的程式，不連網路，也不會用到正式資料。
"""

import json
import re
import shutil
import sqlite3
import subprocess
import sys
from datetime import datetime
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(ROOT / "tools"), str(ROOT / "tools/placement")]
import build  # noqa: E402
import online_submissions as online  # noqa: E402
import pages  # noqa: E402
import review_submissions as review  # noqa: E402
import worker_rules  # noqa: E402
from aggregate import build_model  # noqa: E402
from submission import FORMAT, IMAGE_DAYS, KEEP_DAYS, OPENS, YEAR, active_index, validate  # noqa: E402

CASES = json.loads((ROOT / "tests/submission_cases.json").read_text(encoding="utf-8"))
SITEKEY = "1x00000000000000000000AA"  # Turnstile 官方公開的測試金鑰
OPEN_DAY = "2027-03-30T10:00:00+08:00"
NODE = shutil.which("node")
# 假的 Turnstile：按規則交出測試權杖，window.fail 時當作驗證失敗。
FAKE_TURNSTILE = """
window.turnstile = {
  render(box, options) {
    window.asked = { ...options, count: (window.asked?.count ?? 0) + 1 };
    box.append(Object.assign(document.createElement("i"), { textContent: "驗證框" }));
    if (window.hold) return "w1";
    setTimeout(() => window.fail ? options["error-callback"]() : options.callback("XXXX.DUMMY.TOKEN.XXXX"), 20);
    return "w1";
  },
  remove() { document.querySelector("#sub-human, #flag-human, #board-human").replaceChildren(); },
};
"""


@pytest.fixture(scope="module")
def index():
    return active_index(build_model())


# ── 兩邊的規則一致 ───────────────────────────────────────


def raw(fields):
    return json.dumps(CASES["base"] | fields, ensure_ascii=False, separators=(",", ":")).encode()


def accepted(data, mode):
    rows = {k: {"items": v if mode == "official" else []} for k, v in CASES["official"].items()}
    index = {"year": YEAR, "rows": rows} | ({"provisional": True} if mode == "provisional" else {})
    try:
        validate(data, {YEAR: index}, now=OPENS)
    except ValueError:
        return False
    return True


@pytest.mark.parametrize("mode", ["official", "provisional"])
def test_python_agrees_with_the_worker(mode):
    """同一份案例，Worker 那邊由 check_worker.mjs 檢查。"""
    assert CASES["base"]["format"] == FORMAT and CASES["base"]["year"] == YEAR
    for fields in CASES["accept"][mode]:
        assert accepted(raw(fields), mode), fields
    for fields in CASES["reject"][mode]:
        assert not accepted(raw(fields), mode), fields
    for text in CASES["raw"]:
        assert not accepted(text.encode(), "official"), text


def test_worker_rules_are_up_to_date(index):
    """官表、分則或開放時間改了，要重跑 tools/worker_rules.py 再部署。"""
    expected = worker_rules.render(worker_rules.worker_rules(index))
    assert worker_rules.OUT.read_text(encoding="utf-8") == expected
    rules = worker_rules.worker_rules(index)
    assert rules["opens"] == OPENS.isoformat() and rules["keepDays"] == KEEP_DAYS and rules["imageDays"] == IMAGE_DAYS
    if index.get("provisional"):
        assert rules["codes"] == sorted(index["rows"]) and rules["items"] == {}
    official = {"year": YEAR, "format": FORMAT, "rows": {k: {"items": v} for k, v in CASES["official"].items()}}
    assert worker_rules.worker_rules(official)["items"] == {k: v for k, v in CASES["official"].items() if v}
    assert worker_rules.worker_rules(official)["codes"] == ["001012", "001082", "099112"]


# ── 開關與安全政策 ───────────────────────────────────────


def context(sitekey=""):
    return {"site_url": "", "demo": False, "asset_version": "0", "submit_years": [YEAR], "sitekey": sitekey}


def test_sending_is_off_unless_configured(monkeypatch):
    monkeypatch.delenv("SUBMIT_SITEKEY", raising=False)
    assert build.submit_key() == ""
    page, privacy = pages.submit_page(context()), pages.privacy_page(context())
    assert "sub-send" not in page and "sitekey" not in page and "尚未開放線上收件" in page
    assert "不會自動送出" in privacy and "也不載入其他網站的內容" in privacy and "Turnstile" not in privacy
    assert "cloudflare" not in build.headers() and "/submit/*" not in build.headers()
    for bad in ("0x4AAA secret", "<script>", "短"):
        monkeypatch.setenv("SUBMIT_SITEKEY", bad)
        with pytest.raises(ValueError, match="SUBMIT_SITEKEY"):
            build.submit_key()
    monkeypatch.setenv("SUBMIT_SITEKEY", SITEKEY)
    assert build.submit_key() == SITEKEY


def test_only_the_sending_pages_get_the_wider_policy():
    before, after = build.headers(), build.headers(online=True)
    assert after.startswith(before)
    extra = after[len(before):].splitlines()
    assert extra[0::3] == ["/submit/*", "/flag/*", "/board/*"] and extra[1::3] == ["  ! Content-Security-Policy"] * 3 and len(extra) == 9
    policies = [
        dict(part.partition(" ")[::2] for part in line.split(": ", 1)[1].split("; "))
        for line in re.findall(r"  Content-Security-Policy: .+", after)
    ]
    site, form, flag, board = policies
    assert flag == board == form
    turnstile = "https://challenges.cloudflare.com"
    assert form.pop("frame-src") == turnstile and form.pop("script-src") == site.pop("script-src") + " " + turnstile
    assert form.pop("trusted-types") == "at-turnstile" and site.pop("trusted-types") == "'none'"
    assert form == site and "unsafe" not in after


def test_privacy_page_matches_what_the_worker_stores():
    text = pages.privacy_page(context(SITEKEY))
    for words in ("系組代碼", "收件日期", "回報編號", "IP 位址", f"最多保留 {KEEP_DAYS} 天", "怎麼刪除", "Turnstile", "除了填寫頁、檢舉頁和留言板的真人驗證", "不經人工審核", "檢舉只記錄", "隔天清晨刪除",
                  "檢舉附的截圖", "同一個網路最多 {} 筆回報、{} 次檢舉".format(*re.search(r"REPORTS_PER_NETWORK = (\d+), FLAGS_PER_NETWORK = (\d+)", (ROOT / "worker/src/submit.js").read_text(encoding="utf-8")).groups()), "只有站長和獲准處理檢舉的管理員看得到", f"最多留 {IMAGE_DAYS} 天"):
        assert words in text, words
    assert "不會自動送出" not in text
    columns = re.findall(r"^  (\w+) (?:TEXT|INTEGER)", (ROOT / "migrations/0001_pending.sql").read_text(encoding="utf-8").split("CREATE TABLE daily_count")[0], re.M)
    assert columns == ["id", "receipt", "year", "dept", "step", "subjects", "value", "received_on"]
    # 後來加的只有「計不計入筆數」。重複代號和回報、檢舉都沒有共同的欄位，無法對照。
    later = (ROOT / "migrations/0002_live.sql").read_text(encoding="utf-8")
    assert re.findall(r"ADD COLUMN (\w+)", later) == ["counted"]
    tables = {name: re.findall(r"^  (\w+) (?:TEXT|INTEGER)", body, re.M) for name, body in re.findall(r"CREATE TABLE (\w+) \((.*?)\n\) STRICT", later, re.S)}
    assert tables["seen_sources"] == ["tag", "day"]
    assert tables["flags"] == ["id", "year", "dept", "subjects", "value", "reason", "day", "image"]


# ── 匯出與刪除 ───────────────────────────────────────────

ROW = {"id": 1, "receipt": "a" * 32, "year": YEAR, "dept": "001012", "step": 0, "subjects": "國+英", "value": 25}


def test_export_pages_through_everything_and_refuses_odd_rows(tmp_path):
    rows = [ROW | {"id": i, "receipt": f"{i:032x}"} for i in range(1, online.PAGE * 2 + 1)]

    def run(sql):
        last = int(re.search(r"id > (\d+)", sql)[1])
        return [r for r in rows if r["id"] > last][: online.PAGE]

    path, count = online.pull(run, tmp_path / "inbox", datetime(2027, 3, 30, 12))
    lines = path.read_bytes().splitlines()
    assert count == len(lines) == len(rows) and path.name == "20270330-120000.jsonl"
    assert all(len(line) <= 2048 for line in lines)
    assert online.pull(lambda sql: [], tmp_path / "empty") == (None, 0) and not (tmp_path / "empty").exists()
    for bad in ({"value": "25"}, {"receipt": "x"}, {"subjects": "=1+1"}, {"step": 99}, {"value": 31}):
        with pytest.raises(ValueError):
            online.pull(lambda sql, bad=bad: [ROW | bad], tmp_path / "bad")
    assert not (tmp_path / "bad").exists()


def test_wrangler_is_called_without_a_shell_and_errors_stop(monkeypatch, tmp_path):
    cli = tmp_path / "node_modules/wrangler/bin/wrangler.js"
    monkeypatch.setattr(online, "WORKER", tmp_path)
    with pytest.raises(SystemExit, match="wrangler"):
        online.remote("SELECT 1")
    cli.parent.mkdir(parents=True)
    cli.touch()
    seen = {}

    def fake(command, **options):
        seen.update(options, command=command)
        return subprocess.CompletedProcess(command, seen["code"], seen["out"], "登入過期")

    monkeypatch.setattr(online.subprocess, "run", fake)
    seen.update(code=0, out=json.dumps([{"results": [ROW], "success": True, "meta": {}}]))
    assert online.remote("SELECT 1") == [ROW]
    assert seen["command"][1:] == [str(cli), "d1", "execute", "admittrace-submit", "--remote", "--json", "--yes", "--command", "SELECT 1"]
    assert "shell" not in seen
    for code, out in ((1, ""), (1, "[]"), (0, '{"error":"x"}'), (0, '[{"success":false,"results":[]}]')):
        seen.update(code=code, out=out)
        with pytest.raises(SystemExit, match="登入過期"):
            online.remote("SELECT 1")
    toml = (ROOT / "worker/wrangler.toml").read_text(encoding="utf-8")
    assert f'database_name = "{online.DATABASE}"' in toml


def test_forget_rejects_anything_but_a_receipt(tmp_path):
    for bad in ("", "a" * 31, "A" * 32, "a" * 32 + "\n", "' OR 1=1 --"):
        with pytest.raises(SystemExit):
            online.forget(lambda sql: pytest.fail("不應查詢"), bad, tmp_path, tmp_path / "queue.sqlite3")


def test_import_reads_every_line_and_reports_bad_ones(index, tmp_path, monkeypatch, capsys):
    good = [raw({"step": 0, "receipt": f"{i:032x}"}) for i in range(3)]
    path = tmp_path / "batch.jsonl"
    path.write_bytes(b"\r\n".join([*good, good[0], b"{}", b"x" * 5000]) + b"\n")
    single = tmp_path / "one.json"
    single.write_bytes(raw({"step": 0, "receipt": "f" * 32}))
    monkeypatch.setattr(review, "DB", tmp_path / "queue.sqlite3")
    monkeypatch.setattr(review, "build_model", lambda: {"audit": {1: 1}, "demo": False})
    monkeypatch.setattr(review, "active_index", lambda model: index)
    enqueue = review.enqueue
    monkeypatch.setattr(review, "enqueue", lambda *args: enqueue(*args, now=OPENS))
    monkeypatch.setattr(sys, "argv", ["review", "import", str(path), str(single), str(tmp_path / "none.json")])
    assert review.main() == 1
    out = capsys.readouterr().out
    assert "待審 3 筆" in out and "不增加筆數 1 筆" in out and "第 5 筆 拒收" in out and "檔案無法讀取" in out
    with sqlite3.connect(tmp_path / "queue.sqlite3") as conn:
        assert conn.execute("SELECT count(*) FROM candidates").fetchone()[0] == 4
    conn.close()


# ── 本機走一遍 ───────────────────────────────────────────


@pytest.fixture(scope="module")
def dist(index, tmp_path_factory):
    """只建填寫流程用到的頁面，內容和正式建站相同。"""
    out = tmp_path_factory.mktemp("online") / "dist"
    with pytest.MonkeyPatch.context() as patch:
        patch.setattr(build, "DIST", out)
        ctx = context(SITEKEY) | {"asset_version": build.copy_static()}
        for row in index["rows"].values():
            row["short"] = pages.short_name(row)
        build.dump_json(out / f"static/data/submit/{YEAR}.json", index)
        build.write(out / "_headers", build.headers(online=True))
        build.write(out / "submit/index.html", pages.submit_page(ctx))
        build.write(out / "privacy/index.html", pages.privacy_page(ctx))
    shutil.copy(ROOT / "site/static/img/favicon.ico", out / "favicon.ico")
    return out


@pytest.fixture
def start(dist, tmp_path):
    if not NODE:
        pytest.skip("沒有 Node.js")
    running = []

    def run(*options, released=True):
        database = tmp_path / "local" / "cloud.sqlite3"
        process = subprocess.Popen(
            [NODE, "--no-warnings", str(ROOT / "worker/dev.mjs"), *(["--open"] if released else []), "--port", "0", "--dist", str(dist), "--db", str(database), *options],
            stdout=subprocess.PIPE, encoding="utf-8",
        )
        running.append(process)
        return process.stdout.readline().strip(), database

    yield run
    for process in running:
        process.kill()
        process.communicate()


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
def form(browser):
    """打開填寫頁，填到最後的核對步驟。記下所有請求和錯誤，結束時檢查。"""
    opened, problems, requests = [], [], []

    def visit(url, width=390, script=FAKE_TURNSTILE):
        ctx = browser.new_context(viewport={"width": width, "height": 844}, accept_downloads=True)
        opened.append(ctx)
        page = ctx.new_page()
        page.set_default_timeout(8000)
        page.clock.set_fixed_time(OPEN_DAY)
        page.on("pageerror", lambda e: problems.append(str(e)))
        page.on("console", lambda m: problems.append(m.text) if m.type == "error" and "Failed to load resource" not in m.text else None)
        page.on("request", lambda r: requests.append(r))
        if script is None:
            page.route("https://challenges.cloudflare.com/**", lambda route: route.abort())
        else:
            page.route("https://challenges.cloudflare.com/**", lambda route: route.fulfill(body=script, content_type="text/javascript"))
        page.goto(url)
        fill(page)
        return page

    visit.requests, visit.problems = requests, problems
    yield visit
    for ctx in opened:
        ctx.close()
    assert not problems


def fill(page, code="001012", value="38", subjects=("國", "英", "社")):
    page.locator("#sub-origin input").first.check()
    page.locator("#sub-query").fill(code)
    page.locator("#sub-dept").select_option(code)
    for name in subjects:
        page.locator(f'#sub-subjects input[value="{name}"]').check()
    page.locator("#sub-score").fill(value)
    page.locator("#sub-review").click()


def stored(database):
    conn = sqlite3.connect(database)
    try:
        return conn.execute("SELECT receipt, year, dept, step, subjects, value FROM pending_submissions ORDER BY id").fetchall()
    finally:
        conn.close()


def test_one_report_from_form_to_review_queue(start, form, index, tmp_path, capsys):
    url, database = start()
    page = form(url)
    page.evaluate("""() => localStorage.setItem("at.scores", '{"國":13,"英":9}')""")
    send, done = page.locator("#sub-send"), page.locator("#sub-done")
    assert send.is_disabled() and page.locator("#sub-save").is_disabled()
    page.locator("#sub-agree").check()
    # 還沒按送出，不會連到 Cloudflare，也沒有送出任何內容
    assert not [r for r in form.requests if "cloudflare" in r.url or r.method != "GET"]
    send.click()
    done.get_by_text("已送出").wait_for()
    receipt = page.locator(".sub-receipt").inner_text()
    assert re.fullmatch(r"[0-9a-f]{32}", receipt) and page.locator("#sub-actions").is_hidden()
    assert page.evaluate("[asked.action, asked.sitekey, asked.count]") == ["submit", SITEKEY, 1]
    assert stored(database) == [(receipt, YEAR, "001012", 0, "國+英+社", 38)]

    # 只有一個送出請求，內容就是核對過的那一筆，網址不帶任何參數
    (sent,) = [r for r in form.requests if r.method != "GET"]
    assert sent.url.endswith("/api/submit") and "?" not in sent.url
    assert json.loads(sent.post_data) == CASES["base"] | {"step": 0, "receipt": receipt}
    assert "cookie" not in sent.headers and "13" not in sent.post_data.replace(receipt, "")   # 編號是隨機的，可能剛好出現 13
    assert all("38" not in r.url.split("/")[-1] for r in form.requests if "/static/" not in r.url)

    # 改填另一個系組，是新的一筆。去年分列男女，116 年的搜尋名單只有一組。
    fill(page, "001082", "45", ("國", "英", "數B", "社"))
    assert "戲劇學系" in page.locator("#sub-dept option:checked").inner_text()
    page.locator("#sub-agree").check()
    send.click()
    done.get_by_text("已送出").wait_for()
    assert [(r[2], r[3]) for r in stored(database)] == [("001012", 0), ("001082", 0)]

    # 匯出，交給審核工具
    run = online.local(database)
    path, count = online.pull(run, tmp_path / "inbox")
    assert count == 2
    queue = tmp_path / "queue.sqlite3"
    conn = review.connect(queue)
    indices = {YEAR: index}
    assert [review.enqueue(conn, indices, line, now=OPENS) for line in review.records(path)] == ["待審", "待審"]
    rows = conn.execute("SELECT * FROM candidates ORDER BY id").fetchall()
    assert [(r["state"], r["dept"], r["value"], r["receipt"]) for r in rows][0] == ("pending", "001012", 38, receipt)
    assert review.inspect_candidate(conn, rows[0], {}, indices)[0] == "需重新核對"
    conn.close()

    # 依回報編號刪除，三個地方都要清掉，另一筆不受影響
    online.forget(run, receipt, tmp_path / "inbox", queue)
    assert capsys.readouterr().out.count("刪除 1 筆") == 3
    assert [r[2] for r in stored(database)] == ["001082"]
    assert receipt.encode() not in path.read_bytes() and receipt.encode() not in queue.read_bytes()


def test_failure_keeps_the_form_and_allows_download(start, form, tmp_path):
    url, database = start("--daily", "0")
    page = form(url)
    page.locator("#sub-agree").check()
    page.locator("#sub-send").click()
    page.locator("#sub-done.is-bad").wait_for()
    assert "收件數已滿" in page.locator("#sub-done").inner_text()
    assert page.locator("#sub-score").input_value() == "38" and page.locator("#sub-agree").is_checked()
    assert page.locator("#sub-form").evaluate("e => !e.inert") and stored(database) == []
    with page.expect_download() as info:
        page.locator("#sub-save").click()
    info.value.save_as(tmp_path / "one.json")
    saved = (tmp_path / "one.json").read_bytes()
    # 下載的和剛才嘗試送出的是同一份，編號也相同，之後匯入不會變成兩筆
    (sent,) = [r for r in form.requests if r.method == "POST"]
    assert saved.decode() == sent.post_data
    assert validate(saved, {YEAR: active_index(build_model())}, now=OPENS)


def test_retry_after_lost_reply_is_not_counted_twice(start, form):
    """伺服器收下了，但回應沒有傳回來。考生再按一次，仍然只有一筆。"""
    url, database = start()
    page = form(url)
    page.route("**/api/submit", lambda route: (route.fetch(), route.abort()), times=1)
    page.locator("#sub-agree").check()
    page.locator("#sub-send").click()
    page.locator("#sub-done.is-bad").wait_for()
    assert "不會重複計入" in page.locator("#sub-done").inner_text() and len(stored(database)) == 1
    page.locator("#sub-send").click()
    page.locator(".sub-receipt").wait_for()
    assert [r[0] for r in stored(database)] == [page.locator(".sub-receipt").inner_text()]


def test_too_many_reports_are_explained(start, form):
    url, database = start("--limit", "1")
    page = form(url)
    for wanted in ("已送出", "請等一分鐘"):
        page.locator("#sub-agree").check()
        page.locator("#sub-send").click()
        page.locator("#sub-done").get_by_text(wanted).wait_for()
        if wanted == "已送出":
            fill(page, "001022", "20", ("國", "英"))
    assert len(stored(database)) == 1


@pytest.mark.parametrize("reply", [
    {"status": 200, "body": "<!doctype html><title>其他頁面</title>", "content_type": "text/html"},
    {"status": 200, "body": '{"receipt":"' + "0" * 32 + '"}', "content_type": "application/json"},
    {"status": 503, "body": '{"error":"<img src=x onerror=window.pwned=1>"}', "content_type": "application/json"},
    {"status": 500, "body": "null", "content_type": "application/json"},
    {"status": 400, "body": '{"error":"__proto__"}', "content_type": "application/json"},
])
def test_strange_replies_never_look_like_success(start, form, reply):
    url, _ = start()
    page = form(url)
    page.route("**/api/submit", lambda route: route.fulfill(**reply))
    page.locator("#sub-agree").check()
    page.locator("#sub-send").click()
    page.locator("#sub-done.is-bad").wait_for()
    assert "沒有送出成功" in page.locator("#sub-done").inner_text() and not page.evaluate("window.pwned")
    assert page.locator("#sub-send").is_enabled()


def test_human_check_can_fail_or_not_load(start, form):
    url, database = start()
    page = form(url)
    page.evaluate("window.fail = true")
    page.locator("#sub-agree").check()
    page.locator("#sub-send").click()
    page.locator("#sub-done.is-bad").wait_for()
    assert "真人驗證沒有完成" in page.locator("#sub-done").inner_text()
    page.evaluate("window.fail = false")
    page.locator("#sub-send").click()
    page.locator(".sub-receipt").wait_for()
    assert len(stored(database)) == 1

    blocked = form(url, script=None)
    blocked.locator("#sub-agree").check()
    blocked.locator("#sub-send").click()
    blocked.locator("#sub-done.is-bad").wait_for()
    assert blocked.locator("#sub-save").is_enabled() and len(stored(database)) == 1


def test_changing_the_answer_cancels_the_pending_send(start, form):
    url, database = start()
    page = form(url)
    page.evaluate("window.hold = true")
    page.locator("#sub-agree").check()
    page.locator("#sub-send").click()
    page.locator("#sub-human i").wait_for()
    page.locator("#sub-agree").uncheck()
    assert page.locator("#sub-human i").count() == 0
    page.evaluate("asked.callback('XXXX.DUMMY.TOKEN.XXXX')")
    page.locator("#sub-agree").check()
    page.locator("#sub-send").click()
    page.locator("#sub-human i").wait_for()
    page.locator("#sub-score").fill("39")
    page.evaluate("asked.callback('XXXX.DUMMY.TOKEN.XXXX')")
    page.wait_for_timeout(300)
    assert page.locator("#sub-confirm").is_hidden()
    assert stored(database) == [] and not [r for r in form.requests if r.method == "POST"]


def test_unlisted_code_can_only_be_downloaded(start, form):
    url, _ = start()
    page = form(url)
    fill(page, "999999", "20", ("國", "英"))
    assert page.locator("#sub-detail a").count() == 0
    assert page.locator("#sub-send").is_hidden() and "請改為下載" in page.locator("#sub-done").inner_text()
    page.locator("#sub-agree").check()
    with page.expect_download():
        page.locator("#sub-save").click()


def test_provisional_order_is_guidance_only(start, form):
    url, database = start()
    page = form(url)
    detail = page.locator("#sub-detail")
    for code, hint in [("001022", "國＋英＋數B＋社 → 國 → 英 → 社"), ("002042", "簡章未列超篩比序")]:
        page.locator("#sub-query").fill(code)
        page.locator("#sub-dept").select_option(code)
        assert hint in detail.inner_text()
        assert detail.locator("a").get_attribute("href") == "/criteria/?dept=" + code
        assert page.locator("#sub-subjects input:checked").count() == 0
        assert page.locator("#sub-score").input_value() == ""
        assert page.locator("#sub-step").input_value() == "0"
        assert page.locator("#sub-confirm").is_hidden()
    assert stored(database) == [] and not [r for r in form.requests if r.method == "POST"]


def test_other_pages_keep_the_strict_policy(start, form):
    url, _ = start()
    page = form(url)
    load = """() => new Promise(done => { try {
      const rule = trustedTypes.createPolicy('at-turnstile', { createScriptURL: u => u });
      const s = document.createElement('script'); s.src = rule.createScriptURL('https://challenges.cloudflare.com/x.js');
      s.onload = () => done('loaded'); s.onerror = () => done('blocked'); document.head.append(s);
    } catch { done('refused') } })"""
    assert page.evaluate(load) == "loaded"
    evil = load.replace("https://challenges.cloudflare.com", "https://evil.test")
    assert page.evaluate("async () => { try { await fetch('https://evil.test/'); return false } catch { return true } }")
    # 同名規則只能建立一次，注入的程式也無法另開一個
    assert page.evaluate(evil) == "refused"
    strict = page.context.new_page()
    strict.goto(url.replace("/submit/", "/privacy/"))
    assert strict.evaluate(load) == "refused"
    # 上面故意違規，瀏覽器應該每次都有回報，而且只有安全政策的訊息
    assert form.problems and all("Content Security Policy" in p for p in form.problems)
    form.problems.clear()
