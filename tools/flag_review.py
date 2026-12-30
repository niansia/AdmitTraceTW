"""站長後台，只在這台電腦上開的網頁。這裡處理回報的檢舉，留言板在 board_desk.py，管理員名單在 admin_desk.py。

    python tools/online_submissions.py review      http://127.0.0.1:8792        截圖和回報並排，按一下就決定
    python tools/online_submissions.py board       http://127.0.0.1:8792/board  回覆留言
    python tools/online_submissions.py admins      http://127.0.0.1:8792/admins 邀請、確認與移除管理員

只綁 127.0.0.1，外面連不到。截圖只在記憶體裡，不存成檔案，決定後線上也一起刪除。
"""

from __future__ import annotations

import base64
import json
import re
import secrets
import threading
import webbrowser
from collections import Counter
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

import admin_desk
import board_desk
import minimums
import online_submissions as online

PORT = 8792
PAGES = {"/": Path(__file__).with_name("flag_review.html"), "/board": Path(__file__).with_name("board_desk.html"), "/admins": Path(__file__).with_name("admin_desk.html")}


def picture(text):
    """線上存的內容也不直接相信，確定是 JPEG 才交給瀏覽器顯示。"""
    if not isinstance(text, str) or not re.fullmatch(r"/9j/[A-Za-z0-9+/]+={0,2}", text):
        return None
    try:
        return text if base64.b64decode(text, validate=True)[:3] == b"\xff\xd8\xff" else None
    except ValueError:
        return None


def items(run):
    """等你決定的檢舉，加上判斷時要對照的資料：官方最低級分、同系其他回報。"""
    names, floors, groups = minimums.settings(), minimums.load(), run(online.GROUPS)
    result = []
    for r in sorted((g for g in groups if g["flags"] and not g["state"]), key=lambda g: (-g["images"], -len(g["flags"].split(",")))):
        code = r["dept"][:6]
        dept, floor = names.get(code, {}), floors.get(code)
        result.append({
            "id": r["id"], "dept": r["dept"], "school": dept.get("school", ""), "name": dept.get("name", ""),
            "subjects": r["subjects"], "value": r["value"], "n": r["n"], "images": r["images"],
            "reasons": [[online.REASONS.get(k, k), n] for k, n in Counter(r["flags"].split(",")).most_common()],
            "official": None if not floor else "官方結果沒有做超篩" if floor["none"] else "；".join(
                "、".join(f"{s} {v}" for s, v in steps) for steps, _ in floor["rows"]),
            "possible": minimums.allows(floors, r["dept"], r["subjects"], r["value"]),
            "others": [[g["subjects"], g["value"], g["n"], g["state"]] for g in groups if g["dept"][:6] == code and g["id"] != r["id"]],
        })
    return result


def pictures(run, item_id):
    row = next((g for g in run(online.GROUPS) if g["id"] == item_id), None)
    if row is None:
        return []
    year, dept, subjects, value = online.target(row).split(", ")
    found = run(f"SELECT reason, image FROM flags WHERE year = {year} AND dept = {dept} AND subjects = {subjects} "
                f"AND value = {value} AND image IS NOT NULL ORDER BY id LIMIT 6")
    return [[online.REASONS.get(r["reason"], ""), picture(r["image"])] for r in found if picture(r["image"])]


def handler(run, port, site):
    lock, hosts = threading.Lock(), {f"127.0.0.1:{port}", f"localhost:{port}"}

    class Handler(BaseHTTPRequestHandler):
        def log_message(self, *args):
            pass

        def reply(self, status, body, kind="application/json", nonce=""):
            body = body if isinstance(body, bytes) else json.dumps(body, ensure_ascii=False).encode()
            self.send_response(status)
            for key, value in {
                "Content-Type": kind + "; charset=utf-8", "Content-Length": str(len(body)), "Cache-Control": "no-store",
                "X-Content-Type-Options": "nosniff", "Referrer-Policy": "no-referrer", "Cross-Origin-Resource-Policy": "same-origin",
                "Content-Security-Policy": f"default-src 'none'; script-src 'nonce-{nonce}'; style-src 'nonce-{nonce}'; "
                                           "img-src data:; connect-src 'self'; base-uri 'none'; form-action 'none'; frame-ancestors 'none'",
            }.items():
                self.send_header(key, value)
            self.end_headers()
            self.wfile.write(body)

        def answer(self, work):
            # 其他網站可能把網域指到這台電腦，所以只認自己的位址
            if self.headers.get("Host") not in hosts:
                return self.reply(403, {"error": "只能從本機開啟"})
            try:
                with lock:
                    return self.reply(200, work())
            except (SystemExit, ValueError, KeyError, TypeError) as error:
                return self.reply(500, {"error": str(error)[:500] or "讀取失敗"})

        def do_GET(self):
            if self.path in PAGES and self.headers.get("Host") in hosts:
                nonce = secrets.token_urlsafe(16)
                return self.reply(200, PAGES[self.path].read_text(encoding="utf-8").replace("NONCE", nonce).encode(), "text/html", nonce)
            if self.path == "/items":
                return self.answer(lambda: items(run))
            if self.path == "/board/threads":
                return self.answer(lambda: board_desk.threads(run))
            if self.path == "/admins/list":
                return self.answer(lambda: admin_desk.overview(run))
            if found := re.fullmatch(r"/pictures/(\d{1,12})", self.path):
                return self.answer(lambda: pictures(run, int(found[1])))
            return self.reply(404, {"error": "沒有這一頁"})

        def do_POST(self):
            # 別的網頁不能替你按決定
            size = self.headers.get("Content-Length") or ""
            if not re.fullmatch(r"\d{1,4}" if self.path in ("/board/act", "/admins/act") else r"\d{1,3}", size):
                # 沒讀完就回覆，Windows 會直接中斷連線，頁面看不到原因
                if re.fullmatch(r"\d{1,6}", size):
                    self.rfile.read(int(size))
                self.close_connection = True
                return self.reply(413, {"error": "內容太長"})
            raw = self.rfile.read(int(size))
            if self.headers.get("Origin", "").removeprefix("http://") not in hosts or self.headers.get("Content-Type") != "application/json":
                return self.reply(403, {"error": "只能從核對頁操作"})

            def work():
                order = json.loads(raw)
                if order.keys() != {"id", "state"} or type(order["id"]) is not int or order["state"] not in ("keep", "remove"):
                    raise ValueError("格式不對")
                online.choose(run, [order["id"]], order["state"])
                return {"ok": True}

            if self.path == "/board/act":
                return self.answer(lambda: board_desk.act(run, json.loads(raw)))
            if self.path == "/admins/act":
                return self.answer(lambda: admin_desk.act(run, json.loads(raw), site))
            return self.answer(work) if self.path == "/decide" else self.reply(404, {"error": "沒有這一頁"})

    return Handler


def server(run, port=PORT, site=""):
    httpd = ThreadingHTTPServer(("127.0.0.1", port), BaseHTTPRequestHandler)
    httpd.RequestHandlerClass = handler(run, httpd.server_address[1], site)
    return httpd


def serve(run, path="/", site=""):
    httpd = server(run, site=site)
    url = f"http://127.0.0.1:{httpd.server_address[1]}{path}"
    print(f"站長後台：{url}　結束請按 Ctrl+C")
    webbrowser.open(url)
    try:
        httpd.serve_forever()
    except KeyboardInterrupt:
        pass
