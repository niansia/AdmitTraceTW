"""官方一覽表核對工作台（本機網頁）。

    python tools/official/review_server.py        # http://127.0.0.1:8790

- 背景自動處理：持續監看 data/official_raw/<年>/，新存（或重新存）的圖片自動辨識，不用手動執行。
- 網頁上逐列對照原圖與轉寫，點格子直接修正、按「核對無誤」標記；
  所有修改都往 data/official/fixes/<年>.csv 後面加，重新辨識也不會不見。
只綁 127.0.0.1，外面連不到。
"""
from __future__ import annotations

import csv
import json
import re
import sys
import threading
import time
import traceback
from datetime import datetime
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import parse_qs, unquote, urlparse

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
sys.path.insert(0, str(Path(__file__).resolve().parent))
from common import DATA  # noqa: E402
import official as O  # noqa: E402
sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "reports"))
import review_api as RA  # noqa: E402
import order_capture as OC  # noqa: E402

PORT = 8790
# 歷年原圖由 caac_archive 管理，不能讓舊工作台把每次掃到的單校覆寫成整年。
YEARS = sorted(set(range(111,116)) - O.archived_years())
EXTS = {".png", ".jpg", ".jpeg", ".webp"}
HTML = Path(__file__).with_name("review.html")
REPORTS_HTML = Path(__file__).resolve().parent.parent / "reports" / "review.html"
ORDER_HTML = Path(__file__).with_name("order.html")

lock = threading.RLock()          # 所有讀寫資料檔都要拿這把鎖
state = {}                        # (年, 檔名) → {"state": queued|processing|done|error, "msg": str}
log_lines = []


def log(msg):
    line = f"{datetime.now():%H:%M:%S} {msg}"
    print(line, flush=True)
    log_lines.append(line)
    del log_lines[:-200]


def images(year):
    folder = DATA / "official_raw" / str(year)
    if not folder.exists():
        return []
    return sorted(p for p in folder.iterdir() if p.suffix.lower() in EXTS)


# ── 背景處理 ──────────────────────────────────────────────────
def watcher():
    while True:
        try:
            todo = None
            for year in YEARS:
                with lock:
                    side = O.load_side(year)
                for p in images(year):
                    k = (year, p.name)
                    mtime = p.stat().st_mtime
                    done_mtime = side.get(p.name, {}).get("meta", {}).get("mtime")
                    if done_mtime and done_mtime >= mtime:
                        state.setdefault(k, {"state": "done", "msg": ""})
                        if state[k]["state"] in ("queued",):
                            state[k] = {"state": "done", "msg": ""}
                        continue
                    if state.get(k, {}).get("state") == "error" and state[k].get("mtime") == mtime:
                        continue
                    if time.time() - mtime < 2:          # 還在寫入中，等一下
                        continue
                    state[k] = {"state": "queued", "msg": ""}
                    if todo is None:
                        todo = (year, p, mtime)
            if todo:
                year, p, mtime = todo
                k = (year, p.name)
                state[k] = {"state": "processing", "msg": ""}
                log(f"{year} 開始辨識 {p.name}")
                t0 = time.time()
                new = O.process(year, [p], log=log)       # 慢的部分不拿鎖
                with lock:
                    side = O.load_side(year)
                    new[p.name]["meta"]["mtime"] = mtime
                    side.update(new)
                    O.save_side(year, side)
                    rows = O.rebuild_csv(year, side)
                s = O.summarize([r for r in rows if r["source"] == p.name])
                state[k] = {"state": "done", "msg": ""}
                log(f"{year} 完成 {p.name}（{time.time() - t0:.0f} 秒）：{s['total']} 列，待確認 {s['review']}，"
                    f"沒共識 {s['uncertain']}")
            else:
                time.sleep(2)
        except Exception as e:  # noqa: BLE001
            traceback.print_exc()
            if todo:
                state[(todo[0], todo[1].name)] = {"state": "error", "msg": str(e), "mtime": todo[2]}
                log(f"{todo[0]} 失敗 {todo[1].name}：{e}")
            time.sleep(3)


# ── 資料 ──────────────────────────────────────────────────────
def listing(year):
    with lock:
        side = O.load_side(year)
        fixes = O.load_fixes(year)
    out = []
    for p in images(year):
        st = state.get((year, p.name), {"state": "queued", "msg": ""})
        item = {"source": p.name, "state": st["state"], "msg": st.get("msg", ""), "school": "", "prefix": "",
                "counts": None}
        sheet = side.get(p.name)
        if sheet:
            meta = O.sheet_meta(p.name, sheet, fixes)
            rows = [O.row_from_side(year, p.name, meta, int(r), v, fixes.get((p.name, int(r)), {}))[0]
                    for r, v in sheet["rows"].items()]
            item.update(school=meta["school"], prefix=meta["prefix"], counts=O.summarize(rows))
        out.append(item)
    return out


def sheet_detail(year, source):
    with lock:
        side = O.load_side(year)
        fixes = O.load_fixes(year)
    sheet = side.get(source)
    if not sheet:
        return None
    colmap, _ = O.column_map(25)
    meta = O.sheet_meta(source, sheet, fixes)
    rows = []
    for seq, (r, v) in enumerate(sorted(sheet["rows"].items(), key=lambda kv: int(kv[0])), start=1):
        fx = fixes.get((source, int(r)), {})
        row, cells = O.row_from_side(year, source, meta, int(r), v, fx)
        rows.append({
            "row": int(r), "seq": seq, "kind": v["kind"], "y": v["y"], "boxes": v["boxes"], "cells": cells,
            "auto": v["auto"], "uncertain": v["uncertain"], "fixed": [f for f in fx if not f.startswith("verified")],
            "fields": [colmap[j] for j in range(25)] if v["kind"] == "general" else [],
            "status": row["status"], "issues": row["issues"], "verified_by": row["verified_by"],
            "verified_user": row["verified_user"],
            "code": row["code"], "name": row["name"], "gender": row["gender"], "quota": row["quota"],
            "check": row["check"], "mult": row["mult"], "steps": row["steps"], "over": row["over"],
        })
    return {"meta": meta, "rows": rows}


def append_fixes(year, items):
    """items：[(source, row, field, value, note)]"""
    path = DATA / "official" / "fixes" / f"{year}.csv"
    path.parent.mkdir(parents=True, exist_ok=True)
    new = not path.exists()
    with open(path, "a", encoding="utf-8-sig", newline="") as f:
        w = csv.writer(f)
        if new:
            w.writerow(["source", "row", "field", "value", "note"])
        w.writerows(items)


# ── HTTP ──────────────────────────────────────────────────────
class Handler(BaseHTTPRequestHandler):
    def log_message(self, *a):
        pass

    def send(self, code, body, ctype="application/json; charset=utf-8"):
        if isinstance(body, (dict, list)):
            body = json.dumps(body, ensure_ascii=False).encode("utf-8")
        elif isinstance(body, str):
            body = body.encode("utf-8")
        self.send_response(code)
        self.send_header("Content-Type", ctype)
        self.send_header("Content-Length", str(len(body)))
        self.send_header("Cache-Control", "no-store")
        self.end_headers()
        self.wfile.write(body)

    def own(self, write=False):
        """只回應從工作台自己的網址來的請求，擋掉其他網頁借用瀏覽器連進來讀檔或改資料。"""
        hosts = {f"{name}:{self.server.server_port}" for name in ("127.0.0.1", "localhost")}
        ok = self.headers.get("Host") in hosts
        if write:
            ok = ok and self.headers.get("Origin", "").removeprefix("http://") in hosts \
                and self.headers.get("Content-Type") == "application/json"
        if not ok:
            self.close_connection = True
            self.send(403, {"error": "請從工作台的網址操作"})
        return ok

    def do_GET(self):
        if not self.own():
            return
        u = urlparse(self.path)
        q = {k: v[0] for k, v in parse_qs(u.query).items()}
        if u.path == "/":
            return self.send(200, HTML.read_bytes(), "text/html; charset=utf-8")
        if u.path == "/order":
            return self.send(200, ORDER_HTML.read_bytes(), "text/html; charset=utf-8")
        if u.path == "/api/order/todo":
            with lock:
                return self.send(200, OC.todo(int(q.get("year", 115))))
        if u.path == "/reports":
            return self.send(200, REPORTS_HTML.read_bytes(), "text/html; charset=utf-8")
        if u.path == "/api/reports/schools":
            with lock:
                return self.send(200, RA.school_list(int(q.get("year", 115))))
        if u.path == "/api/reports/school":
            with lock:
                return self.send(200, RA.school_detail(int(q.get("year", 115)), q["school"]))
        if u.path == "/api/list":
            year = int(q.get("year", 115))
            return self.send(200, {"year": year, "items": listing(year), "log": log_lines[-12:],
                                   "years": {y: len(images(y)) for y in YEARS}})
        if u.path == "/api/sheet":
            d = sheet_detail(int(q["year"]), q["source"])
            return self.send(200 if d else 404, d or {"error": "還沒處理完"})
        if u.path.startswith("/raw/"):
            _, _, year, name = u.path.split("/", 3)
            # 只送清單裡有的原圖。不拿網址拼路徑，才不會讀到別的檔案
            listed = images(int(year)) if re.fullmatch(r"[0-9]{3}", year) else []
            p = next((p for p in listed if p.name == unquote(name)), None)
            if p is None:
                return self.send(404, {"error": "not found"})
            ctype = {".png": "image/png", ".webp": "image/webp"}.get(p.suffix.lower(), "image/jpeg")
            return self.send(200, p.read_bytes(), ctype)
        return self.send(404, {"error": "not found"})

    def do_POST(self):
        if not self.own(write=True):
            return
        u = urlparse(self.path)
        body = json.loads(self.rfile.read(int(self.headers.get("Content-Length", 0))) or b"{}")
        if u.path.startswith("/api/order/"):
            year = int(body["year"])
            with lock:
                if u.path == "/api/order/parse":
                    return self.send(200, OC.parse(year, body["text"]))
                if u.path == "/api/order/save":
                    n, problems = OC.save(year, body["entries"])
                    log(f"{year} 超篩順序存入 {n} 個系")
                    return self.send(200, {"saved": n, "problems": problems})
            return self.send(404, {"error": "not found"})
        if u.path.startswith("/api/reports/"):
            year = int(body["year"])
            with lock:
                if u.path == "/api/reports/verify":
                    RA.append_verify(year, [(i, "verified_user", h if body.get("on", True) else "-unverify-")
                                            for i, h in body["items"]])
                elif u.path == "/api/reports/comment":
                    RA.append_verify(year, [(body["id"], "comment", body["text"].strip())])
                else:
                    return self.send(404, {"error": "not found"})
                return self.send(200, RA.school_detail(year, body["school"]))
        year, source = int(body["year"]), body["source"]
        if year not in YEARS:
            return self.send(400, {"error": "歷年原圖請使用 caac_archive.py 核對"})
        stamp = f"工作台 {datetime.now():%Y-%m-%d %H:%M}"
        with lock:
            if u.path == "/api/fix":
                append_fixes(year, [(source, body["row"], body["field"], body["value"], f"{body.get('by', 'user')} {stamp}")])
            elif u.path == "/api/verify":
                by = body.get("by", "user")
                field = "verified_user" if by == "user" else "verified"
                value = ("1" if by == "user" else "claude") if body.get("on", True) else "-unverify-"
                append_fixes(year, [(source, r, field, value, f"{by} {stamp}") for r in body["rows"]])
            else:
                return self.send(404, {"error": "not found"})
            O.rebuild_csv(year)
        return self.send(200, sheet_detail(year, source))


def main():
    threading.Thread(target=watcher, daemon=True).start()
    log(f"核對工作台 http://127.0.0.1:{PORT}")
    ThreadingHTTPServer(("127.0.0.1", PORT), Handler).serve_forever()


if __name__ == "__main__":
    main()
