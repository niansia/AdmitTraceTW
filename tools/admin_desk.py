"""管理員名單：邀請、確認裝置、調整權限、移除，以及看操作紀錄。

    python tools/online_submissions.py admins      http://127.0.0.1:8792/admins

初次註冊站長和更改既有權限用本機工具。日常邀請可用網頁後台的「管理員」。
邀請碼只在產生的當下顯示一次，資料庫和指令裡都只有它的雜湊。
"""

from __future__ import annotations

import hashlib
import json
import re
import secrets
import time
from datetime import datetime
from pathlib import Path

HOURS = 24
ROLES = {"chief": "站長", "helper": "管理"}
WRANGLER = Path(__file__).resolve().parents[1] / "worker/wrangler.toml"
ORDERS = {"invite": {"act", "role", "reports", "id"}, "cancel": {"act"}, "confirm": {"act", "passkey"}, "reject": {"act", "passkey"}, "reports": {"act", "id", "on"}, "remove": {"act", "id"}}
# 只清理未完成裝置註冊的帳號。相容尚未套用 0005 的資料庫。
TIDY = ("DELETE FROM admins WHERE state = 'active' AND NOT EXISTS (SELECT 1 FROM passkeys k WHERE k.admin = admins.id) "
        "AND NOT EXISTS (SELECT 1 FROM admin_log l WHERE l.admin = admins.id AND l.act = 'login')")
RENEW = ("UPDATE changes SET n = n + 1 WHERE id = 2", "UPDATE snapshot SET made = 0 WHERE id = 2")


def site():
    """邀請連結用的網址，和收件端的設定是同一個。"""
    found = re.search(r'^ORIGIN = "(https://[^"/]+)"', WRANGLER.read_text(encoding="utf-8"), re.M)
    return found[1] if found else ""


def group(table, fields, rest):
    pairs = ", ".join(f"'{f}', {f}" for f in fields)
    return f"(SELECT json_group_array(json_object({pairs})) FROM (SELECT {', '.join(fields)} FROM {table} {rest}))"


def overview(run):
    """一次讀完，線上每查一次要等好幾秒。"""
    now = int(time.time() * 1000)
    row = run(
        "SELECT " + group("admins", ["id", "name", "role", "reports", "day"], "WHERE state = 'active' ORDER BY role, id") + " AS people, "
        + group("passkeys", ["id", "admin", "ready", "code", "day", "used_on"], "ORDER BY ready, day") + " AS passkeys, "
        + group("admin_invites", ["role", "reports", "admin", "until"], f"WHERE until > {now} ORDER BY until") + " AS invites, "
        + group("admin_log", ["at", "admin", "act", "target"], "ORDER BY id DESC LIMIT 100") + " AS log, "
        + group("admins", ["id", "name", "role"], "") + " AS names"
    )[0]
    found = {key: json.loads(value) for key, value in row.items()}
    names = {p["id"]: f"{p['name']}-{ROLES[p['role']]}" for p in found.pop("names")}
    for p in found["people"]:
        p |= {"label": names[p["id"]], "devices": [k for k in found["passkeys"] if k["admin"] == p["id"]]}
    for line in found["log"]:
        line["who"] = names.get(line["admin"], "站長的電腦" if not line["admin"] else "已刪除的人")
    return {"people": found["people"], "invites": found["invites"], "log": found["log"]}


def act(run, order, origin):
    """執行一個動作。每個欄位都先檢查，格式不對就完全不動資料庫。"""
    if not isinstance(order, dict) or not isinstance(order.get("act"), str) or ORDERS.get(order["act"]) != order.keys():
        raise ValueError("格式不對")
    kind, now, today = order["act"], int(time.time() * 1000), datetime.now().date().isoformat()
    target, key = order.get("id", 0), order.get("passkey", "")
    if type(target) is not int or not 0 <= target < 10**15 or not isinstance(key, str) or not re.fullmatch(r"[A-Za-z0-9_-]{0,1400}", key):
        raise ValueError("格式不對")

    def log(name, text):
        # 接在動作後面，真的改到東西才記
        return f"INSERT INTO admin_log(at, admin, act, target) SELECT {now}, 0, '{name}', {text} WHERE changes() > 0"

    if kind == "invite":
        role, reports = order["role"], order["reports"]
        if role not in ROLES or type(reports) is not bool:
            raise ValueError("格式不對")
        if not origin:
            raise ValueError("worker/wrangler.toml 還沒填 ORIGIN，網站上線後才能邀請")
        token = secrets.token_urlsafe(32)
        hashed = hashlib.sha256(token.encode()).hexdigest()
        # 替現有的人加裝置時，角色以名單上的為準。站長只有一位。
        allowed = (f"EXISTS (SELECT 1 FROM admins WHERE id = {target} AND state = 'active')" if target
                   else "NOT EXISTS (SELECT 1 FROM admins WHERE role = 'chief' AND state = 'active')" if role == "chief" else "1 = 1")
        chosen = f"COALESCE((SELECT role FROM admins WHERE id = {target}), '{role}')", f"COALESCE((SELECT reports FROM admins WHERE id = {target}), {int(reports)})"
        found = run(
            f"INSERT INTO admin_invites(token, role, reports, admin, until) SELECT '{hashed}', {chosen[0]}, {chosen[1]}, {target}, {now + HOURS * 3600000} WHERE {allowed}",
            log("invite", f"'{role if not target else target}'"),
            f"SELECT role FROM admin_invites WHERE token = '{hashed}'",
        )
        if not found:
            raise ValueError("已經有站長了" if not target else "這位管理員已經不在名單上")
        # LINE 看到這個參數會改用手機的瀏覽器開啟，它內建的瀏覽器不能用 passkey。# 後面的邀請碼不會傳到伺服器。
        return {"ok": True, "link": f"{origin}/admin/?openExternalBrowser=1#invite={token}", "hours": HOURS}
    if kind == "cancel":
        run("DELETE FROM admin_invites")
        return {"ok": True}
    if kind in ("confirm", "reject"):
        step = f"UPDATE passkeys SET ready = 1 WHERE id = '{key}' AND ready = 0" if kind == "confirm" else f"DELETE FROM passkeys WHERE id = '{key}'"
        found = run(f"SELECT code, EXISTS (SELECT 1 FROM sqlite_master WHERE type = 'table' AND name = 'admin_passwords') AS upgraded FROM passkeys WHERE id = '{key}'")
        if not found or not re.fullmatch(r"[0-9A-F]{4}-[0-9A-F]{4}", found[0]["code"]):
            raise ValueError("這台裝置已經不在名單上")
        tidy = TIDY + (" AND NOT EXISTS (SELECT 1 FROM admin_passwords p WHERE p.admin = admins.id)" if found[0]["upgraded"] else "")
        run(step, log(kind, f"'{found[0]['code']}'"), "DELETE FROM admin_sessions WHERE passkey <> '' AND passkey NOT IN (SELECT id FROM passkeys WHERE ready = 1)", tidy)
        return {"ok": True}
    if not run(f"SELECT id FROM admins WHERE id = {target} AND state = 'active'"):
        raise ValueError("這位管理員已經不在名單上")
    if kind == "reports":
        if type(order["on"]) is not bool:
            raise ValueError("格式不對")
        run(f"UPDATE admins SET reports = {int(order['on'])} WHERE id = {target}", log("reports-on" if order["on"] else "reports-off", str(target)))
        return {"ok": True}
    off = "SELECT id FROM admins WHERE state = 'off'"
    run(f"UPDATE admins SET state = 'off' WHERE id = {target}", log("remove-admin", str(target)),
        *(f"DELETE FROM {table} WHERE admin IN ({off})" for table in ("admin_sessions", "passkeys", "admin_invites")), *RENEW)
    return {"ok": True}
