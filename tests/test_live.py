"""即時回報、檢舉，以及放榜當天的官方最低級分。

    python -m pytest -p no:cacheprovider -q tests/test_live.py

全部使用合成資料，在本機模擬收件端，不連網路。
"""

import base64
import csv
import io
import json
import re
import shutil
import sqlite3
import sys
import threading
import urllib.error
import urllib.request
from pathlib import Path
from urllib.parse import quote

import pytest

ROOT = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(ROOT / "tools"), str(ROOT / "tools/placement"), str(ROOT / "tests")]
import build  # noqa: E402
import flag_review  # noqa: E402
import minimums  # noqa: E402
import online_submissions as online  # noqa: E402
import pages  # noqa: E402
import worker_rules  # noqa: E402
from aggregate import build_model  # noqa: E402
from submission import YEAR, active_index  # noqa: E402
from test_worker import CASES, FAKE_TURNSTILE, OPEN_DAY, SITEKEY, browser, context, start  # noqa: E402, F401

EMPTY = {"year": YEAR, "made": 1806368400000, "rows": [], "held": {}}
ROWS = [["001012", "國+英+社", 38, 3, 0], ["001022", "英", 14, 1, 1], ["001032", "國", 12, 5, 0]]


# ── 官方最低級分 ─────────────────────────────────────────


@pytest.fixture
def floors(tmp_path, monkeypatch):
    """寫一份待填表再讀回來。關卡依簡章倍率由高到低。"""
    known = {
        "001012": {"school": "甲大學", "name": "中文系", "now": {"stages": [[8, "社"], [6, "英"], [3, "國"]]}},
        "001022": {"school": "甲大學", "name": "外文系", "now": {"stages": [[3, "英"]]}},
        "002012": {"school": "乙大學", "name": "體育系", "now": {"stages": [[5, "英+國"]]}},
        "002022": {"school": "乙大學", "name": "音樂系", "now": {"stages": [[5, "國"], [3, "國+英"]]}},
    }
    monkeypatch.setattr(minimums, "load_year_changes", lambda year: {"departments": known})
    monkeypatch.setattr(minimums, "FILE", tmp_path / "live/116.csv")

    def write(*rows):
        minimums.FILE.parent.mkdir(exist_ok=True)
        with minimums.FILE.open("w", encoding="utf-8-sig", newline="") as f:
            w = csv.writer(f)
            w.writerow(minimums.COLUMNS)
            w.writerows([code, "", "", "", steps, over] for code, steps, over in rows)
        return minimums.load()

    return write


def test_minimum_cases_agree_with_the_worker():
    """同一份案例，Worker 那邊由 check_worker.mjs 檢查。"""
    for case in CASES["minimums"]:
        table = {"001012": {"rows": [([tuple(s) for s in case["steps"]], bool(case["tie"]))], "none": False}}
        for subjects, value in case["fit"]:
            assert minimums.allows(table, "001012", subjects, value), (case, subjects, value)
        for subjects, value in case["not"]:
            assert not minimums.allows(table, "001012", subjects, value), (case, subjects, value)


def test_template_only_needs_numbers(floors, capsys):
    minimums.template()
    text = minimums.FILE.read_text(encoding="utf-8-sig")
    assert "001012,甲大學,中文系,,社=;英=;國=," in text and "002012,乙大學,體育系,,國+英=," in text
    assert minimums.load() == {}   # 還沒填就不擋任何人
    with pytest.raises(SystemExit, match="不覆蓋"):
        minimums.template()
    minimums.report()
    assert "已填 0／4" in capsys.readouterr().out


def test_full_directory_for_moderation_and_transcription(tmp_path, monkeypatch):
    monkeypatch.setattr(minimums, "FILE", tmp_path / "live/116.csv")
    minimums.template()
    with minimums.FILE.open(encoding="utf-8-sig") as f:
        rows = {r["code"]: r for r in csv.DictReader(f)}
    index = active_index({})["rows"]
    assert rows.keys() == index.keys()
    for code, row in rows.items():
        assert (row["school"], row["name"]) == (index[code]["school"], index[code]["name"])
    assert rows["001082"]["steps"] == "社=;數B=;國+英+數B+社=;國=;英="
    assert rows["001192"]["steps"] == "自+社=;數A="  # 科目順序依回報格式
    assert rows["001592"]["steps"] == rows["002042"]["steps"] == ""
    assert minimums.load() == {}
    # APCS 組的學測最低級分可以核對下限，不能逕當末關同分。
    assert minimums.parse({"steps": "英=8"}, minimums.settings()["001592"]) == ([("英", 8)], False)


def test_filled_rows_block_only_their_own_department(floors):
    table = floors(["001012", "社=10; 英=10; 國=15", "1"], ["001022", "", "0"], ["002012", "國+英=", ""], ["999999", "APCS=3", "1"])
    assert table.keys() == {"001012", "001022"}
    assert table["001012"] == {"rows": [([("社", 10), ("英", 10), ("國", 15)], True)], "none": False}
    allows = lambda *report: minimums.allows(table, *report)  # noqa: E731
    assert allows("001012", "國+英+社", 35) and not allows("001012", "國+英+社", 34)
    assert not allows("001022", "英", 15)   # 官方結果沒有超篩，任何級分都不會是真的
    assert allows("002012", "國", 1)        # 還沒填
    rules = worker_rules.worker_rules({"year": YEAR, "format": "x", "provisional": True, "rows": {"001012": {"code": "001012"}}}, table)
    assert rules["mins"] == {"001012": [[[["社", 10], ["英", 10], ["國", 15]], 1]]} and rules["none"] == ["001022"]
    # 正式官表核對完成後，不再使用快速轉錄
    assert "mins" not in worker_rules.worker_rules({"year": YEAR, "format": "x", "rows": {}}, table)


def test_shared_code_and_extra_stages_never_block_real_reports(floors):
    # 同一代碼分兩組，只填好一組時先不用，另一組的考生才不會被擋
    assert floors(["001022", "英=14", "1"], ["001022", "英=", "1"]) == {}
    table = floors(["001022", "英=14", "1"], ["001022", "英=11", "1"], ["001022", "英=5", "0"])
    assert [v for v in range(16) if minimums.allows(table, "001022", "英", v)] == [11, 14]
    # 關卡和簡章不同，或另有術科、APCS 時，只檢查下限
    table = floors(["001012", "英=10;國=12", "1"], ["001022", "英=9;APCS實作=3", "1"], ["002012", "國+英=20;術科主修=84.36", ""])
    assert minimums.allows(table, "001012", "國", 14) and not minimums.allows(table, "001012", "國", 11)
    assert minimums.allows(table, "001022", "英", 13) and not minimums.allows(table, "001022", "英", 8)


@pytest.mark.parametrize("row, message", [
    (("001012", "社=10;英=;國=15", "1"), "沒填完"), (("001012", "社=16", "1"), "滿級分"), (("001012", "英+國=20", "1"), "科目寫法"),
    (("001012", "物=10", "1"), "科目寫法"), (("001012", "社=10", "是"), "over"), (("00101", "社=10", "1"), "六碼"),
    (("002022", "國=12;國+英=10", "1"), "矛盾"), (("001012", "=cmd()", "1"), "格式"),
])
def test_typing_mistakes_stop_everything(floors, row, message):
    with pytest.raises(ValueError, match=message):
        floors(row)


# ── 站長的工具 ───────────────────────────────────────────


@pytest.fixture
def cloud(tmp_path):
    path = tmp_path / "cloud.sqlite3"
    conn = sqlite3.connect(path)
    for file in sorted((ROOT / "migrations").glob("*.sql")):
        conn.executescript(file.read_text(encoding="utf-8"))
    n = 0
    for dept, subjects, value, count, flags in [("001012", "國+英+社", 38, 3, []), ("001012", "國+英+社", 20, 1, ["floor", "fake"]), ("001022", "英", 14, 1, ["note"])]:
        for _ in range(count):
            n += 1
            conn.execute("INSERT INTO pending_submissions(receipt,year,dept,step,subjects,value,received_on) VALUES(?,?,?,0,?,?,'2027-03-30')",
                         (f"{n:032x}", YEAR, dept, subjects, value))
        for reason in flags:
            conn.execute("INSERT INTO flags(year,dept,subjects,value,reason,day) VALUES(?,?,?,?,?,'2027-03-30')", (YEAR, dept, subjects, value, reason))
    conn.commit()
    conn.close()
    run = online.local(path)
    run.states = lambda: {(r["dept"], r["value"]): (r["state"], r["source"]) for r in run("SELECT * FROM decisions")}
    return run


def test_flagged_items_wait_for_a_decision(cloud, capsys):
    online.show_flags(cloud)
    out = capsys.readouterr().out
    assert out.index("20 級分") < out.index("14 級分") and "38 級分" not in out
    assert "低於官方最低級分 1、像是亂填的 1" in out and "國立臺灣大學" in out
    before = cloud("SELECT n FROM changes")[0]["n"]
    with pytest.raises(SystemExit, match="999"):
        online.choose(cloud, [4, 999], "remove")
    assert cloud.states() == {}
    online.choose(cloud, [4], "remove")
    online.choose(cloud, [5], "keep")
    assert cloud.states() == {("001012", 20): ("remove", "owner"), ("001022", 14): ("keep", "owner")}
    assert cloud("SELECT n FROM changes")[0]["n"] > before   # 即時清單才會重算
    capsys.readouterr()
    online.show_flags(cloud)
    assert "沒有等你決定的檢舉" in capsys.readouterr().out
    online.choose(cloud, [4], "keep")   # 可以反悔
    assert cloud.states()[("001012", 20)] == ("keep", "owner")


def test_sweep_removes_impossible_reports_and_can_undo(cloud, capsys):
    table = {"001012": {"rows": [([("社", 10), ("英", 10), ("國", 15)], True)], "none": False}}
    online.sweep(cloud, table)
    assert cloud.states() == {("001012", 20): ("remove", "rule")}
    # 官方數字轉錄錯了，更正後自動恢復
    online.sweep(cloud, {"001012": {"rows": [([("社", 1), ("英", 1), ("國", 13)], True)], "none": False}, "001022": {"rows": [], "none": True}})
    assert cloud.states() == {("001022", 14): ("remove", "rule")}
    # 站長決定保留的，自動檢查不再動它
    online.choose(cloud, [5], "keep")
    online.sweep(cloud, {"001022": {"rows": [], "none": True}})
    assert cloud.states() == {("001022", 14): ("keep", "owner")}
    with pytest.raises(SystemExit, match="data/official/live"):
        online.sweep(cloud, {})


@pytest.mark.parametrize("change", [{"dept": "001012'; DROP TABLE flags;--"}, {"dept": "001012-'"}, {"subjects": "國' OR 1=1"}, {"value": "38"}, {"value": True}])
def test_odd_content_never_reaches_sql(change):
    with pytest.raises(SystemExit, match="格式不對"):
        online.decide(lambda sql: pytest.fail(sql), [{"dept": "001012", "subjects": "國", "value": 12} | change], "remove")


# ── 核對頁 ───────────────────────────────────────────────


def jpeg(text="國＋英＋社 38", size=(900, 220), color="white"):
    from PIL import Image, ImageDraw

    image = Image.new("RGB", size, color)
    ImageDraw.Draw(image).rectangle([20, 20, 200, 60], fill="red")   # 假裝是姓名
    out = io.BytesIO()
    image.save(out, "JPEG", comment=text.encode())
    return out.getvalue()


@pytest.fixture
def desk(cloud, monkeypatch):
    """核對頁接到本機的合成資料庫。"""
    pytest.importorskip("PIL")
    shot = base64.b64encode(jpeg()).decode()
    cloud(f"UPDATE flags SET image = '{shot}' WHERE dept = '001022'")
    monkeypatch.setattr(minimums, "load", lambda *a: {"001012": {"rows": [([("社", 10), ("英", 10), ("國", 15)], True)], "none": False}})
    httpd = flag_review.server(cloud, 0)
    threading.Thread(target=httpd.serve_forever, daemon=True).start()
    cloud.url = f"http://127.0.0.1:{httpd.server_address[1]}"
    yield cloud
    httpd.shutdown()
    httpd.server_close()


def ask(url, data=None, **headers):
    request = urllib.request.Request(url, data=data and json.dumps(data).encode(), headers=headers)
    try:
        with urllib.request.urlopen(request, timeout=5) as reply:
            return reply.status, reply.read()
    except urllib.error.HTTPError as error:
        return error.code, error.read()


def test_only_this_computer_and_this_page_can_decide(desk):
    order, own = {"id": 4, "state": "remove"}, {"Content-Type": "application/json", "Origin": desk.url}
    assert ask(desk.url + "/items", Host="evil.test")[0] == 403 and ask(desk.url + "/", Host="evil.test")[0] == 404
    for headers in ({"Content-Type": "application/json"}, own | {"Origin": "https://evil.test"}, own | {"Origin": "null"}, own | {"Content-Type": "text/plain"}, own | {"Host": "evil.test"}):
        assert ask(desk.url + "/decide", order, **headers)[0] == 403, headers
    for bad in ({"id": "4", "state": "remove"}, {"id": 4, "state": "drop"}, {"id": 4}, {"id": 999, "state": "keep"}):
        assert ask(desk.url + "/decide", bad, **own)[0] == 500, bad
    assert desk.states() == {}
    assert ask(desk.url + "/decide", {"id": 4, "state": "remove" * 300}, **own)[0] == 413
    for path in ("/pictures/1;DROP", "/pictures/", "/../tools", "/flag_review.py"):
        assert ask(desk.url + path)[0] == 404
    assert flag_review.server(desk, 0).server_address[0] == "127.0.0.1"


def test_only_real_jpegs_are_shown(desk):
    for bad in ("/9j/<img src=x>", "iVBORw0KGgo=", "/9j/A", ""):
        assert flag_review.picture(bad) is None
    assert flag_review.picture(None) is None
    assert len(flag_review.pictures(desk, 5)) == 1 and flag_review.pictures(desk, 4) == flag_review.pictures(desk, 999) == []


def test_changing_your_mind_while_saving(desk, browser):  # noqa: F811
    """存檔很慢時馬上改主意，要等最後一次也存好才算存完。"""
    page = browser.new_page()
    page.add_init_script("const real = fetch; window.fetch = async (...a) => { if (a[0] === '/decide') await new Promise(r => setTimeout(r, 400)); return real(...a); }")
    page.goto(desk.url)
    page.locator("#pictures img").wait_for()
    page.keyboard.press("k")
    page.keyboard.press("ArrowLeft")
    page.get_by_text("已保留，可以改").wait_for()
    page.keyboard.press("r")
    for _ in range(100):
        if not page.evaluate("items.some(i => i.saving)"):
            break
        page.wait_for_timeout(50)
    assert desk.states() == {("001022", 14): ("remove", "owner")}
    page.close()


@pytest.mark.parametrize("width", [390, 1280])
def test_side_by_side_review(desk, browser, width):  # noqa: F811
    page, problems = browser.new_page(viewport={"width": width, "height": 800}), []
    page.on("pageerror", lambda e: problems.append(str(e)))
    page.on("console", lambda m: problems.append(m.text) if m.type == "error" else None)
    page.on("request", lambda r: problems.append(r.url) if not r.url.startswith((desk.url, "data:")) else None)
    page.goto(desk.url)
    # 有截圖的先看
    page.locator("#pictures img").wait_for()
    assert page.locator("#pictures img").evaluate("e => e.decode().then(() => e.naturalWidth)") == 900
    detail = page.locator("#detail")
    assert "外國語文學系" in detail.inner_text() and "和自己的備註不同" in detail.inner_text() and page.locator("#count").inner_text() == "1 / 2"
    assert page.evaluate("document.documentElement.scrollWidth <= innerWidth")
    page.keyboard.press("r")
    page.get_by_text("中國文學系").wait_for()
    text = detail.inner_text()
    assert "這個級分不可能出現" in text and "國＋英＋社 38 級分" in text and "沒有附截圖" in page.locator("#pictures").inner_text()
    page.locator("#keep").click()
    page.get_by_text("都看完了").wait_for()
    # 按錯可以回去改
    page.keyboard.press("ArrowLeft")
    page.get_by_text("已保留，可以改").wait_for()
    page.locator("#remove").click()
    for _ in range(100):   # 這一頁不准執行字串程式，不能用 wait_for_function
        if not page.evaluate("items.some(i => i.saving)"):
            break
        page.wait_for_timeout(50)
    assert desk.states() == {("001012", 20): ("remove", "owner"), ("001022", 14): ("remove", "owner")}
    assert desk("SELECT count(image) AS n FROM flags")[0]["n"] == 0   # 決定後截圖就刪除
    page.reload()
    page.get_by_text("沒有等你決定的檢舉").wait_for()
    assert not problems
    page.close()


# ── 頁面 ─────────────────────────────────────────────────


def test_nothing_is_shown_until_the_receiver_is_configured():
    off = context() | {"years": [115], "placement": None}
    assert pages.live_block(off, "001012") == "" and "/live/" not in pages.report_slip(off)
    on = context(SITEKEY)
    assert 'data-live="001012"' in pages.live_block(on, "001012") and pages.live_block(on, "") == ""
    assert set(dict(pages.FLAG_REASONS)) == set(online.REASONS)
    source = (ROOT / "worker/src/submit.js").read_text(encoding="utf-8")
    assert re.findall(r'"(\w+)"', re.search(r"const REASONS = (.+);", source)[1]) == list(online.REASONS)


@pytest.fixture(scope="module")
def dist(tmp_path_factory):
    """只建會用到的頁面，內容和正式建站相同。寫出時同樣經過安全檢查。"""
    out = tmp_path_factory.mktemp("live") / "dist"
    model = build_model()
    index = active_index(model)
    with pytest.MonkeyPatch.context() as patch:
        patch.setattr(build, "DIST", out)
        ctx = context(SITEKEY) | {"asset_version": build.copy_static(), "years": model["years"], "interviews": {}, "placement": {
            "codes": {"001012": "001012"}, "pages": {"001012"}, "year": YEAR, "schools": {}, "groups": {}, "majors": {}}}
        for code, row in index["rows"].items():
            row |= {"short": pages.short_name(row), "page": code}
        build.dump_json(out / f"static/data/submit/{YEAR}.json", index)
        build.dump_json(out / "static/data/search.json", [])
        build.write(out / "_headers", build.headers(online=True))
        for name, text in {"submit": pages.submit_page(ctx), "live": pages.live_page(ctx), "flag": pages.flag_page(ctx), "board": pages.board_page(ctx), "admin": pages.admin_page(ctx), "privacy": pages.privacy_page(ctx),
                           "d/001012": pages.dept_page(ctx, model["depts"]["001012"], model)}.items():
            build.write(out / name / "index.html", text)
    shutil.copy(ROOT / "site/static/img/favicon.ico", out / "favicon.ico")
    return out


def test_full_build_adds_the_live_pages(tmp_path, monkeypatch):
    """設定網站金鑰後完整建站一次。連回的校系頁都要存在，沒有把握對應的校系頁不放。"""
    written, mkdir = {}, Path.mkdir
    monkeypatch.setattr(build, "DIST", tmp_path / "dist")
    monkeypatch.setenv("SUBMIT_SITEKEY", SITEKEY)
    # 四千多頁只在記憶體裡檢查，不寫進硬碟。安全檢查照常執行。
    monkeypatch.setattr(Path, "write_text", lambda self, text, **k: written.__setitem__(self.relative_to(tmp_path / "dist").as_posix(), text))
    monkeypatch.setattr(Path, "mkdir", lambda self, *a, **k: mkdir(self, *a, **k) if self.name == "dist" or "static" in self.parts else None)
    build.main()
    rows = json.loads(written[f"static/data/submit/{YEAR}.json"])["rows"]
    linked = {code: row["page"] for code, row in rows.items() if "page" in row}
    assert len(linked) > 1500
    for code, page in linked.items():
        assert f'data-live="{code}"' in written[f"d/{page}/index.html"], code
    assert sum("data-live=" in text for text in written.values()) == len(linked)
    assert {"live/index.html", "flag/index.html", "board/index.html", "admin/index.html"} <= written.keys() and 'href="/board/"' in written["index.html"]
    # 後台沒有任何頁面連過去，也不進搜尋結果
    assert "noindex" in written["admin/index.html"] and [name for name, text in written.items() if re.search(r"(?<![\w.])/admin\b", text) and name != "admin/index.html"] == []
    assert "/board/" not in written.get("sitemap.xml", "") and 'href="/live/"' in written["index.html"]


@pytest.fixture
def visit(browser, start):  # noqa: F811
    """開一個和放榜當天相同的分頁。problems 記下所有錯誤，結束時檢查。"""
    opened, problems, requests = [], [], []
    site, database = start()
    origin = site.removesuffix("/submit/")

    def run(path, width=390, live=None, day=OPEN_DAY):
        ctx = browser.new_context(viewport={"width": width, "height": 844})
        opened.append(ctx)
        page = ctx.new_page()
        page.set_default_timeout(8000)
        page.clock.install(time=day)
        page.on("pageerror", lambda e: problems.append(str(e)))
        page.on("console", lambda m: problems.append(m.text) if m.type == "error" and "Failed to load resource" not in m.text else None)
        page.on("request", lambda r: requests.append(r))
        page.route("https://challenges.cloudflare.com/**", lambda route: route.fulfill(body=FAKE_TURNSTILE.replace("setTimeout(() =>", "queueMicrotask(() =>").replace(", 20);", ");"), content_type="text/javascript"))
        page.reply = live
        if live is not None:
            page.route("**/api/live", lambda route: route.fulfill(**page.reply) if "body" in page.reply else route.fulfill(json=page.reply))
        page.goto(origin + path)
        return page

    run.problems, run.requests, run.origin, run.database = problems, requests, origin, database
    yield run
    for ctx in opened:
        ctx.close()
    assert not problems


def put(database, rows):
    conn = sqlite3.connect(database)
    for i, (dept, subjects, value) in enumerate(rows):
        conn.execute("INSERT INTO pending_submissions(receipt,year,dept,step,subjects,value,received_on) VALUES(?,?,?,0,?,?,'2027-03-30')",
                     (f"{i + 1:032x}", YEAR, dept, subjects, value))
    conn.execute("UPDATE changes SET n = n + 1")
    conn.commit()
    conn.close()


def test_report_appears_can_be_flagged_and_goes_to_review(visit, capsys):
    put(visit.database, [("001012", "國+英+社", 38), ("001012", "國+英+社", 38), ("001012", "國+英+社", 20), ("001022", "英", 14)])
    page = visit("/d/001012/")
    page.locator(".live-row").first.wait_for()
    assert [re.sub(r"\s+", "", t) for t in page.locator(".live-row").all_inner_texts()] == ["國英社382筆檢舉", "國英社201筆檢舉"]
    page.locator(".live-flag").nth(1).click()
    page.locator("#flag-form").wait_for()
    assert "國立臺灣大學 中國文學系" in page.locator("#flag-state").inner_text()
    assert page.locator("#flag-items input:checked").evaluate("e => e.parentElement.textContent") == "國英社 20 級分，1 筆"
    send = page.locator("#flag-send")
    assert send.is_disabled() and not [r for r in visit.requests if "cloudflare" in r.url or r.method != "GET"]
    page.get_by_label("比官方公布的最低級分還低").check()
    send.click()
    page.get_by_text("已送出檢舉").wait_for()
    (sent,) = [r for r in visit.requests if r.method == "POST"]
    assert sent.url.endswith("/api/flag") and json.loads(sent.post_data) == {
        "format": "admittrace.flag.v1", "year": YEAR, "key": "001012", "subjects": "國+英+社", "value": 20, "reason": "floor"}
    # 送往伺服器的網址只帶系組代碼，級分留在 # 後面
    assert all(re.fullmatch(r"(dept=\d{6}|v=\w+)?", r.url.partition("?")[2].partition("#")[0]) for r in visit.requests if "cloudflare" not in r.url)
    online.show_flags(online.local(visit.database))
    out = capsys.readouterr().out
    assert "20 級分" in out and "低於官方最低級分 1" in out and out.count("[") == 1


def attach(page, how, data):
    if how == "file":
        page.locator("#flag-file").set_input_files({"name": "result.jpg", "mimeType": "image/jpeg", "buffer": data})
    else:
        # 貼上和拖曳都由瀏覽器帶著檔案觸發
        page.evaluate("""([how, data]) => {
          const bytes = Uint8Array.from(atob(data), c => c.charCodeAt(0)), box = new DataTransfer();
          box.items.add(new File([bytes], "result.jpg", { type: "image/jpeg" }));
          const event = how === "paste" ? new ClipboardEvent("paste", { clipboardData: box, bubbles: true, cancelable: true })
            : new DragEvent("drop", { dataTransfer: box, bubbles: true, cancelable: true });
          window.stopped = !document.body.dispatchEvent(event);
        }""", [how, base64.b64encode(data).decode()])
        assert page.evaluate("window.stopped")
    page.locator("#flag-edit").wait_for()


@pytest.mark.parametrize("how", ["paste", "drop", "file"])
def test_screenshot_is_masked_and_reencoded_before_sending(visit, how):
    image = pytest.importorskip("PIL.Image")
    put(visit.database, [("001012", "國+英+社", 20)])
    page = visit("/flag/?dept=001012", width=1280)
    page.get_by_label("和我自己的結果備註不同").check()
    send = page.locator("#flag-send")
    assert send.is_enabled()   # 截圖是選填
    source = jpeg("SECRET-LOCATION", size=(3000, 700))
    attach(page, how, source)
    assert send.is_disabled()  # 還沒確認塗掉個資
    canvas = page.locator("#flag-canvas")
    canvas.scroll_into_view_if_needed()
    box = canvas.bounding_box()
    page.mouse.move(box["x"] + 1, box["y"] + 1)
    page.mouse.down()
    page.mouse.move(box["x"] + box["width"] * .1, box["y"] + box["height"] * .12, steps=3)
    page.mouse.up()
    page.locator("#flag-agree").check()
    send.click()
    page.get_by_text("已送出檢舉").wait_for()
    assert "沒有留下" not in page.locator("#flag-done").inner_text()
    (row,) = online.local(visit.database)("SELECT image FROM flags")
    raw = base64.b64decode(row["image"])
    assert b"SECRET" in source and b"SECRET" not in raw and b"Exif" not in raw and len(raw) <= 300000
    saved = image.open(io.BytesIO(raw)).convert("RGB")
    assert saved.size == (2000, 467)
    assert max(saved.getpixel((60, 25))) < 30 and min(saved.getpixel((1500, 300))) > 240   # 姓名的位置已塗黑
    # 圖片只跟著這一次送出，沒有留在裝置上
    assert page.evaluate("localStorage.length + sessionStorage.length") == 0
    assert "/9j/" not in json.dumps(page.request.get(visit.origin + "/api/live").json())


def test_screenshot_can_be_undone_replaced_and_removed(visit):
    pytest.importorskip("PIL")
    page = visit("/flag/?dept=001012", live=EMPTY | {"rows": ROWS})
    page.get_by_label("看起來是亂填的").check()
    page.locator("#flag-shot").wait_for()
    for name, kind, data in [("a.svg", "image/svg+xml", b"<svg onload='window.pwned=1' xmlns='http://www.w3.org/2000/svg'/>"), ("a.jpg", "image/jpeg", b"<script>window.pwned=1</script>"), ("a.png", "image/png", b"")]:
        page.locator("#flag-file").set_input_files({"name": name, "mimeType": kind, "buffer": data})
        page.get_by_text("這張圖讀不出來").wait_for()
        assert page.locator("#flag-edit").is_hidden() and page.locator("#flag-send").is_enabled()
    attach(page, "file", jpeg(size=(400, 3000)))
    assert page.locator("#flag-shot-error").inner_text() == "" and page.locator("#flag-canvas").evaluate("e => [e.width, e.height]") == [267, 2000]
    dark = "() => { const c = document.getElementById('flag-canvas'); return c.getContext('2d').getImageData(c.width / 2, c.height / 2, 1, 1).data[0] < 30 }"
    canvas = page.locator("#flag-canvas")
    canvas.scroll_into_view_if_needed()
    box = canvas.bounding_box()
    page.mouse.move(box["x"] + 2, box["y"] + box["height"] * .3)
    page.mouse.down()
    page.mouse.move(box["x"] + box["width"] - 2, box["y"] + box["height"] * .7)
    page.mouse.up()
    assert page.evaluate(dark)
    page.locator("#flag-undo").click()
    assert not page.evaluate(dark) and page.locator("#flag-undo").is_disabled()
    page.locator("#flag-agree").check()
    attach(page, "paste", jpeg())
    assert not page.locator("#flag-agree").is_checked()   # 換一張要重新確認
    page.locator("#flag-drop").click()
    assert page.locator("#flag-edit").is_hidden() and page.locator("#flag-send").is_enabled() and not page.evaluate("window.pwned")


def test_noisy_screenshot_still_fits_the_limit(visit):
    image = pytest.importorskip("PIL.Image")
    put(visit.database, [("001012", "國+英+社", 20)])
    page = visit("/flag/?dept=001012")
    page.get_by_label("看起來是亂填的").check()
    out = io.BytesIO()
    image.effect_noise((2400, 2400), 120).convert("RGB").save(out, "JPEG", quality=95)
    attach(page, "file", out.getvalue())
    page.locator("#flag-agree").check()
    page.locator("#flag-send").click()
    page.get_by_text("已送出檢舉").wait_for()
    assert 50000 < len(online.local(visit.database)("SELECT image FROM flags")[0]["image"]) <= 400000


def test_own_score_is_shown_only_in_the_browser(visit):
    page = visit("/privacy/", live=EMPTY | {"rows": ROWS})
    page.evaluate("""() => localStorage.setItem("at.scores", '{"國":13,"英":9,"社":7}')""")
    page.goto(visit.origin + "/d/001012/")
    page.locator(".live-you").wait_for()
    assert page.locator(".live-you").inner_text() == "你 29"
    assert not [r for r in visit.requests if r.method != "GET"]


def test_list_refreshes_without_moving_what_you_are_using(visit):
    page = visit("/live/", live=EMPTY | {"rows": ROWS})
    rows = page.locator(".live-row")
    rows.nth(2).wait_for()
    assert "共 3 項" in page.locator("[data-live-state]").inner_text() and page.locator(".live-mark").count() == 1
    rows.nth(1).locator(".live-flag").focus()
    page.reply = EMPTY | {"made": EMPTY["made"] + 60000, "rows": [["001042", "社", 13, 1, 0], *ROWS], "held": {"001012": 2}}
    page.clock.run_for(75000)
    page.get_by_text("共 4 項").wait_for()
    assert "另有 2 項因多人檢舉暫時隱藏" in page.locator("[data-live-state]").inner_text()
    assert "哲學系" in rows.first.inner_text() and page.evaluate("document.activeElement.closest('.live-row')?.innerText.includes('外國語文')")
    # 連不上時保留原本的內容
    page.reply = {"status": 503, "body": '{"error":"storage"}', "content_type": "application/json"}
    page.clock.run_for(75000)
    page.get_by_text("連線不穩").wait_for()
    assert rows.count() == 4
    page.locator("[data-live-search]").fill("外文")
    assert rows.count() == 1
    page.locator("[data-live-search]").fill("不存在的系")
    assert page.get_by_text("沒有符合的回報").is_visible()
    page.locator("[data-live-search]").fill("")
    page.locator("[data-live-sort]").select_option("count")
    assert "歷史" in rows.first.inner_text() and page.url.endswith("/live/?sort=count")


def test_long_list_is_shown_in_parts(visit):
    page = visit("/live/", live=EMPTY | {"rows": [[f"{n:06d}", "國", 12, 1, 0] for n in range(3000)]})
    rows = page.locator(".live-row")
    rows.first.wait_for()
    assert rows.count() == 30
    page.locator("[data-live-more]").click()
    assert rows.count() == 60 and page.evaluate("document.activeElement.closest('.live-row') === document.querySelectorAll('.live-row')[30]")


@pytest.mark.parametrize("day, asked", [("2027-03-30T08:59:59+08:00", 0), (OPEN_DAY, 1)])
def test_before_the_release_nothing_is_requested(browser, start, day, asked):  # noqa: F811
    site, _ = start(released=False)
    ctx = browser.new_context()
    page, calls = ctx.new_page(), []
    page.clock.set_fixed_time(day)
    page.on("request", lambda r: calls.append(r.url) if "/api/" in r.url else None)
    for path, wait_text in (("/live/", "放榜後開始收件"), ("/flag/?dept=001012", "放榜後才開放"), ("/d/001012/", "放榜後開放填寫")):
        calls.clear()
        page.goto(site.removesuffix("/submit/") + path, wait_until="load")
        page.wait_for_timeout(400)
        assert len(calls) == asked, path
        assert page.get_by_text(wait_text).first.is_visible() == (not asked), path
    assert page.locator("[data-live]").is_visible() == bool(asked)
    ctx.close()


STRANGE = [
    {"status": 200, "body": "<!doctype html><title>別的網頁</title>", "content_type": "text/html"},
    {"status": 200, "body": "null", "content_type": "application/json"},
    {"status": 200, "body": '{"year":116,"made":1,"rows":{"length":9e9}}', "content_type": "application/json"},
    {"status": 403, "body": '{"error":"closed"}', "content_type": "application/json"},
]


@pytest.mark.parametrize("path", ["/live/", "/d/001012/", "/flag/?dept=001012"])
def test_unreadable_replies_leave_the_page_usable(visit, path):
    for reply in STRANGE:
        page = visit(path, live=reply)
        page.get_by_text("暫時讀不到回報").wait_for()
        assert page.locator(".live-row").count() == 0 and page.locator(".page-alert").count() == 0


@pytest.mark.parametrize("path", ["/live/", "/d/001012/", "/flag/?dept=001012"])
def test_hostile_rows_are_dropped(visit, path):
    markup = "<img src=x onerror=window.pwned=1>"
    bad = [[markup, "國", 12, 1, 0], ["001012", markup, 12, 1, 0], ["001012", "國", markup, 1, 0], ["001012", "國", 12, "9", 0], ["001012", "國", 91, 1, 0],
           ["001012", "國", 1.5, 1, 0], ["__proto__", "國", 12, 1, 0], None, "001012", {"0": "001012"}, ["001012-" + markup, "國", 12, 1, 0]]
    page = visit(path, live=EMPTY | {"rows": [*bad, ["001012", "國", 12, 1, markup]], "held": {markup: markup, "001012": "x"}})
    page.locator(".live-row, #flag-items label").first.wait_for()
    assert page.locator(".live-row, #flag-items label").count() == 1
    assert "img" not in page.locator("main").inner_text() and not page.evaluate("window.pwned")


@pytest.mark.parametrize("path", [
    "/live/?sort=__proto__", "/live/?sort=" + quote("<script>"), "/live/#%E0%A4%A", "/flag/?dept=001012#%E0%A4%A", "/flag/?dept=001012#constructor",
    "/flag/?dept=__proto__", "/flag/?dept=" + "9" * 3000, "/flag/", "/flag/?dept=999999#" + quote("999999|國|12"),
])
def test_hostile_addresses_do_not_break_the_pages(visit, path):
    page = visit(path, live=EMPTY | {"rows": ROWS})
    page.locator(".live-row, #flag-items label").first.wait_for() if "001012" in path or "/live/" in path else page.get_by_text(re.compile("即時回報.*檢舉|目前沒有公開")).first.wait_for()
    assert page.locator(".page-alert").count() == 0 and page.locator("#flag-items input:checked").count() <= 1


@pytest.mark.parametrize("error, words", [("rate", "請等一分鐘"), ("gone", "已經不在清單上"), ("__proto__", "沒有送出成功"), ("turnstile", "真人驗證")])
def test_failed_flags_say_so(visit, error, words):
    page = visit("/flag/?dept=001012", live=EMPTY | {"rows": ROWS})
    page.route("**/api/flag", lambda route: route.fulfill(status=429, json={"error": error}))
    page.get_by_label("看起來是亂填的").check()
    page.locator("#flag-send").click()
    page.locator("#flag-done.is-bad").wait_for()
    assert words in page.locator("#flag-done").inner_text() and page.locator("#flag-send").is_enabled()


@pytest.mark.parametrize("width", [320, 390, 1280])
def test_layout_fits_and_targets_are_large_enough(visit, width):
    long = [["001012", "國+英+數A+數B+自+社", 88, 128, 1], *ROWS]
    for path in ("/live/", "/d/001012/", "/flag/?dept=001012"):
        page = visit(path, width=width, live=EMPTY | {"rows": long})
        page.locator(".live-row, #flag-items label").first.wait_for()
        assert page.evaluate("document.documentElement.scrollWidth <= innerWidth"), path
        sizes = page.locator(".live-flag, #flag-form label:not(#flag-edit label), #flag-send").evaluate_all("els => els.map(e => e.getBoundingClientRect().height)")
        assert min(sizes) >= 40, (path, sizes)


def test_other_pages_are_not_affected_by_the_live_list(visit):
    """收件端完全連不上時，歷年門檻和試算照常可用。"""
    page = visit("/d/001012/", live={"status": 503, "body": "", "content_type": "text/plain"})
    page.get_by_text("暫時讀不到回報").wait_for()
    assert page.locator(".year-panel:not([hidden])").count() == 1 and page.locator("#gates").is_visible()
