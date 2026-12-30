"""留言板的站長後台：看新留言、回覆、標示處理結果、隱藏不適合的內容。

    python tools/online_submissions.py board       http://127.0.0.1:8792/board

在這台電腦上操作，用的是你自己的 Cloudflare 登入，不需要 passkey。朋友和你在手機上用網站的 /admin/。
"""

from __future__ import annotations

import re
import time
import unicodedata
from collections import Counter
from datetime import datetime

PAGE = 1000
MAX_TEXT = 1000
STATES = {"": "不標示", "doing": "處理中", "done": "已完成", "declined": "已否決"}
REASONS = {"private": "露出個人資料", "abuse": "罵人或騷擾", "spam": "廣告或洗版", "other": "其他不適合"}
# 有任何變動都要通知收件端重算清單
RENEW = ("UPDATE changes SET n = n + 1 WHERE id = 2", "UPDATE snapshot SET made = 0 WHERE id = 2")
# 你註冊過的話，從這裡回覆也會顯示你的暱稱
CHIEF = "COALESCE((SELECT id FROM admins WHERE role = 'chief' AND state = 'active'), 0)"
ORDERS = {"answer": {"act", "id", "text", "state", "upto"}, "seen": {"act", "id", "upto"}, "hide": {"act", "id"}, "show": {"act", "id"}, "withdraw": {"act", "id"}}


def threads(run):
    """全部留言，依主留言分串。最新的在前。"""
    last, rows = 0, []
    while True:
        found = run(
            "SELECT id, parent, kind, body, day, state, likes, staff, author, weight, cleared, hidden_on, gone, handled, shown, "
            "(SELECT a.name || CASE a.role WHEN 'chief' THEN '-站長' ELSE '-管理' END FROM admins a WHERE a.id = p.admin AND p.staff = 1) AS name, "
            "(SELECT group_concat(f.reason) FROM board_flags f WHERE f.post = p.id) AS flags "
            f"FROM posts p WHERE id > {last} ORDER BY id LIMIT {PAGE}"
        )
        rows += found
        if len(found) < PAGE:
            break
        last = int(found[-1]["id"])
    result = {}
    for r in rows:
        post = {
            "id": r["id"], "text": r["body"], "day": r["day"], "staff": bool(r["staff"]), "author": bool(r["author"]), "gone": bool(r["gone"]), "by": r["name"] or "",
            # 站長隱藏的可以恢復，被檢舉而自動隱藏的等站長決定
            "hidden": bool(r["hidden_on"]), "held": not r["hidden_on"] and not r["shown"], "cleared": bool(r["cleared"]),
            "flags": [[REASONS.get(k, k), n] for k, n in Counter((r["flags"] or "").split(",")).most_common() if k],
        }
        if r["parent"] == 0:
            result[r["id"]] = post | {"kind": r["kind"], "state": r["state"], "likes": r["likes"], "handled": r["handled"], "replies": []}
        elif r["parent"] in result:
            result[r["parent"]]["replies"].append(post)
    return sorted(result.values(), key=lambda t: -t["id"])


def clean(text):
    """站長的回覆也一樣不留看不見的控制字元。"""
    text = unicodedata.normalize("NFC", text.replace("\r\n", "\n").replace("\t", " "))
    return "".join(c for c in text if c == "\n" or unicodedata.category(c) not in ("Cc", "Cs", "Co")).strip()


def literal(text):
    """放進 SQL 的文字一律轉成十六進位，引號或分號都不會被當成指令。"""
    return f"CAST(X'{text.encode().hex()}' AS TEXT)"


def act(run, order):
    """執行一個動作。每個欄位都先檢查，格式不對就完全不動資料庫。"""
    if not isinstance(order, dict) or not isinstance(order.get("act"), str) or ORDERS.get(order["act"]) != order.keys():
        raise ValueError("格式不對")
    kind, target = order["act"], order["id"]
    if any(type(order[k]) is not int or not 0 < order[k] < 10**15 for k in ("id", "upto") if k in order):
        raise ValueError("格式不對")
    today = datetime.now().date().isoformat()
    if kind == "answer":
        text, state = order["text"], order["state"]
        if not isinstance(text, str) or state not in STATES:
            raise ValueError("格式不對")
        text = clean(text)
        if len(text) > MAX_TEXT:
            raise ValueError(f"回覆最多 {MAX_TEXT} 字")
        thread = f"id = {target} AND parent = 0 AND gone = 0"
        steps = [f"UPDATE posts SET state = '{state}', active = '{today}', handled = {order['upto']} WHERE {thread}"]
        if text:
            steps.append(
                "INSERT INTO posts(parent, kind, body, owner, staff, admin, day, active) "
                f"SELECT {target}, '', {literal(text)}, '', 1, {CHIEF}, '{today}', '{today}' WHERE EXISTS (SELECT 1 FROM posts WHERE {thread})"
            )
        done = f"SELECT id FROM posts WHERE {thread}"
        if text:
            done = f"SELECT MAX(id) AS id FROM posts WHERE parent = {target} AND staff = 1 AND EXISTS (SELECT 1 FROM posts WHERE {thread})"
    elif kind == "seen":
        steps = [f"UPDATE posts SET handled = {order['upto']} WHERE id = {target} AND parent = 0"]
        done = f"SELECT id FROM posts WHERE id = {target} AND parent = 0"
    elif kind == "withdraw":
        steps = [f"DELETE FROM posts WHERE id = {target} AND staff = 1"]
        done = None
    else:
        value = f"hidden_on = '{today}'" if kind == "hide" else "hidden_on = '', cleared = 1"
        steps = [f"UPDATE posts SET {value} WHERE id = {target} AND staff = 0 AND gone = 0"]
        done = f"SELECT id FROM posts WHERE id = {target} AND staff = 0 AND gone = 0"
    log = f"INSERT INTO admin_log(at, admin, act, target) SELECT {int(time.time() * 1000)}, 0, '{kind}', '{target}' WHERE changes() > 0"
    found = run(steps[0], log, *steps[1:], *RENEW, done or f"SELECT {target} AS id")
    if not found or not found[0]["id"]:
        raise ValueError("這則留言已經不在了，可能剛被本人刪除")
    return {"ok": True, "id": found[0]["id"], "day": today, "text": clean(order["text"]) if kind == "answer" else ""}


def waiting(thread):
    """還有沒看過的考生留言，或有等你決定的檢舉。"""
    posts = [thread, *thread["replies"]]
    return any(p["id"] > thread["handled"] and not p["staff"] and not p["gone"] and not p["hidden"] for p in posts) or any(
        p["flags"] and not p["cleared"] and not p["hidden"] for p in posts
    )


def show(run):
    """在終端機列出等你處理的。"""
    rows = [t for t in threads(run) if waiting(t)]
    print(f"{len(rows)} 則等你看" if rows else "沒有新的留言")
    for t in rows:
        mark = f"　[{STATES[t['state']]}]" if t["state"] else ""
        print(f"#{t['id']} {t['day']}{mark}　{re.sub(chr(10) + '+', ' ', t['text'])[:60]}　{len(t['replies'])} 則回覆，{t['likes']} 人同感")
