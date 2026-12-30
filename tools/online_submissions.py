"""處理線上的即時回報與留言板：看檢舉、決定保留或移除、回覆留言、匯出、依編號刪除。不更動 data/reports/。

    python tools/online_submissions.py review             開核對頁，截圖和回報並排，按一下就決定
    python tools/online_submissions.py board              開留言板後台，回覆、標示處理結果、隱藏留言
    python tools/online_submissions.py admins             開管理員名單，邀請、確認裝置、調整權限、移除
    python tools/online_submissions.py status             看這幾天的件數，有沒有人在灌水
    python tools/online_submissions.py flags              只在終端機列出被檢舉、等你決定的回報
    python tools/online_submissions.py keep <編號…>        保留，之後不再受檢舉影響
    python tools/online_submissions.py remove <編號…>      從即時清單移除
    python tools/online_submissions.py sweep              用官方最低級分重查一次，移除不可能的回報
    python tools/online_submissions.py pull               匯出成審核工具能匯入的檔案
    python tools/online_submissions.py forget <回報編號>   考生要求刪除時，線上與本機一起刪

透過 worker/ 裡的 wrangler 連線，使用你自己的 Cloudflare 登入，這裡不經手任何金鑰。
加上 --local <檔案> 時改用本機模擬的資料庫，不連網路。這時邀請連結用 --site 指定的網址。
"""

from __future__ import annotations

import argparse
import json
import re
import shutil
import sqlite3
import subprocess
from collections import Counter
from contextlib import closing
from datetime import datetime
from pathlib import Path

import minimums
import review_submissions
from common import ROOT
from submission import FORMAT, YEAR, parse_record

WORKER = ROOT / "worker"
DATABASE = "admittrace-submit"
PAGE = 1000
REASONS = {"note": "和自己的備註不同", "floor": "低於官方最低級分", "subject": "科目或系組不對", "fake": "像是亂填的"}
SAME = "{0}.year = p.year AND {0}.dept = p.dept AND {0}.subjects = p.subjects AND {0}.value = p.value"
# 一項是「某系組的某個科目與級分」，編號用其中最早一筆，不會隨新回報改變
GROUPS = f"""SELECT MIN(p.id) AS id, p.dept, p.subjects, p.value, SUM(p.counted) AS n, d.state, d.source,
    (SELECT group_concat(f.reason) FROM flags f WHERE {SAME.format("f")}) AS flags,
    (SELECT COUNT(*) FROM flags f WHERE {SAME.format("f")} AND f.image IS NOT NULL) AS images
  FROM pending_submissions p LEFT JOIN decisions d ON {SAME.format("d")}
  WHERE p.year = {YEAR} GROUP BY p.dept, p.subjects, p.value ORDER BY id"""


def remote(*steps):
    """依序執行幾句 SQL，回傳最後一句的結果。只會用到固定的句子，填入的值都先檢查過格式。"""
    cli, node = WORKER / "node_modules/wrangler/bin/wrangler.js", shutil.which("node")
    if not node or not cli.is_file():
        raise SystemExit("找不到 wrangler，請先照 worker/README.md 安裝")
    command = ["d1", "execute", DATABASE, "--remote", "--json", "--yes", "--command", ";\n".join(steps)]
    done = subprocess.run(
        [node, str(cli), *command], cwd=WORKER, capture_output=True, encoding="utf-8"
    )
    try:
        results = json.loads(done.stdout)
        if done.returncode or len(results) != len(steps) or not all(r["success"] is True for r in results):
            raise ValueError
        return results[-1]["results"]
    except (ValueError, TypeError, KeyError) as exc:
        raise SystemExit(f"查詢線上資料庫失敗\n{(done.stderr.strip() or done.stdout.strip())[-2000:]}") from exc


def local(path):
    def run(*steps):
        with closing(sqlite3.connect(path)) as conn, conn:
            conn.row_factory = sqlite3.Row
            return [[dict(row) for row in conn.execute(sql)] for sql in steps][-1]

    if not Path(path).is_file():
        raise SystemExit("找不到本機模擬的資料庫")
    return run


def to_line(row):
    """還原成考生送出的格式。雲端的內容也重新檢查，欄位不對就停下，不猜也不略過。"""
    record = {
        "format": FORMAT,
        "year": row["year"],
        "key": row["dept"],
        "step": row["step"],
        "subjects": row["subjects"],
        "value": row["value"],
        # 收件端只收附帶這兩項聲明的回報，所以資料表沒有另存
        "source": "own_over_note",
        "consent": True,
        "receipt": row["receipt"],
    }
    raw = json.dumps(record, ensure_ascii=False, separators=(",", ":")).encode()
    parse_record(raw)
    return raw


def fetch(run):
    last, lines = 0, []
    while True:
        rows = run(
            "SELECT id, receipt, year, dept, step, subjects, value FROM pending_submissions "
            f"WHERE id > {int(last)} ORDER BY id LIMIT {PAGE}"
        )
        lines += [to_line(row) for row in rows]
        if len(rows) < PAGE:
            return lines
        last = rows[-1]["id"]


def pull(run, folder, now=None):
    lines = fetch(run)
    if not lines:
        return None, 0
    folder.mkdir(parents=True, exist_ok=True)
    path = folder / f"{now or datetime.now():%Y%m%d-%H%M%S}.jsonl"
    path.write_bytes(b"\n".join(lines) + b"\n")
    return path, len(lines)


def forget(run, receipt, folder, queue):
    """先刪線上，再刪本機，才不會下次匯出又拿回來。"""
    if not re.fullmatch(r"[0-9a-f]{32}", receipt):
        raise SystemExit("回報編號是 32 個小寫英數字")
    found = run(f"DELETE FROM pending_submissions WHERE receipt = '{receipt}' RETURNING id")
    print("線上待審區", f"刪除 {len(found)} 筆")
    for path in sorted(folder.glob("*.jsonl")):
        lines = path.read_bytes().splitlines(keepends=True)
        kept = [line for line in lines if json.loads(line)["receipt"] != receipt]
        if len(kept) < len(lines):
            path.write_bytes(b"".join(kept))
            print("匯出檔", path.name, f"刪除 {len(lines) - len(kept)} 筆")
    refresh(run)
    if queue.is_file():
        with closing(review_submissions.connect(queue)) as conn:
            conn.execute("PRAGMA secure_delete = ON")
            with conn:
                n = conn.execute("DELETE FROM candidates WHERE receipt = ?", (receipt,)).rowcount
        print("本機審核佇列", f"刪除 {n} 筆")


def refresh(run):
    """通知收件端重算即時清單，最慢約一分鐘後生效。"""
    run("UPDATE changes SET n = n + 1 WHERE id = 1")


def target(row):
    """寫進 SQL 的內容只可能是六碼代碼加分列、固定科目和整數，其餘一律停下。"""
    dept, subjects, value = row["dept"], row["subjects"], row["value"]
    if (
        not re.fullmatch(r"\d{6}(-[^\s'\"\\]{1,33})?", dept)
        or not re.fullmatch(r"(國|英|數A|數B|自|社)(\+(國|英|數A|數B|自|社))*", subjects)
        or type(value) is not int
    ):
        raise SystemExit("線上資料格式不對，停止處理")
    return f"{YEAR}, '{dept}', '{subjects}', {value}"


def decide(run, rows, state, source="owner"):
    """站長的決定會蓋過先前的結果，自動檢查則不會蓋過站長的決定。"""
    after = (
        "DO UPDATE SET state = excluded.state, source = excluded.source, day = excluded.day"
        if source == "owner"
        else "DO NOTHING"
    )
    day = datetime.now().date().isoformat()
    for i in range(0, len(rows), 100):
        values = ", ".join(f"({target(r)}, '{state}', '{source}', '{day}')" for r in rows[i : i + 100])
        run(
            "INSERT INTO decisions(year, dept, subjects, value, state, source, day) "
            f"VALUES {values} ON CONFLICT(year, dept, subjects, value) {after}"
        )
    # 截圖只用來決定去留，決定了就刪
    run(f"UPDATE flags AS p SET image = NULL WHERE image IS NOT NULL AND EXISTS (SELECT 1 FROM decisions d WHERE {SAME.format('d')})")
    refresh(run)


def describe(row, names):
    r = names.get(row["dept"][:6], {})
    return f"{row['dept']} {r.get('school', '')} {r.get('name', '')}　{row['subjects']} {row['value']} 級分　{row['n']} 筆"


def flagged(run):
    """檢舉多的排前面。已經決定過的不再列出。"""
    waiting = [r for r in run(GROUPS) if r["flags"] and not r["state"]]
    return sorted(waiting, key=lambda r: -len(r["flags"].split(",")))


def show_flags(run):
    names, rows = minimums.settings(), flagged(run)
    if not rows:
        print("沒有等你決定的檢舉")
    for r in rows:
        reasons = Counter(r["flags"].split(","))
        print(f"[{r['id']}] {describe(r, names)}")
        print("     檢舉", sum(reasons.values()), "：", "、".join(f"{REASONS.get(k, k)} {n}" for k, n in reasons.most_common()), f"　附 {r['images']} 張截圖" if r["images"] else "")


def limits():
    text = (WORKER / "wrangler.toml").read_text(encoding="utf-8")
    return [int(re.search(rf'^{name} = "(\d+)"', text, re.M)[1]) for name in ("DAILY_LIMIT", "BOARD_LIMIT")]


def status(run):
    """只讀件數。灌水時看得出是哪一種，以及是不是同一個網路。"""
    days = lambda table, n: f"(SELECT json_group_object(day, n) FROM (SELECT day, {n} AS n FROM {table} GROUP BY day ORDER BY day DESC LIMIT 7))"  # noqa: E731
    row = run(
        f"SELECT {days('daily_count', 'SUM(n)')} AS reports, {days('posts', 'COUNT(*)')} AS posts, {days('flag_count', 'SUM(n)')} AS flags, "
        "(SELECT MAX(n) FROM board_usage WHERE length(tag) = 32 AND day = (SELECT MAX(day) FROM board_usage)) AS top, "
        "(SELECT COUNT(*) FROM flags WHERE image IS NOT NULL) AS images, (SELECT COUNT(*) FROM pending_submissions) AS total"
    )[0]
    counts = {name: json.loads(row[name]) for name in ("reports", "posts", "flags")}
    print("日期　　　　回報　留言　檢舉")
    for day in sorted({day for found in counts.values() for day in found}, reverse=True)[:7]:
        print(day, *(f"{found.get(day, 0):>5}" for found in counts.values()))
    print(f"線上共 {row['total']} 筆回報，暫存 {row['images']} 張截圖。最近一天，同一個網路最多送出 {row['top'] or 0} 次。")
    for name, found, limit, setting in zip(("回報", "留言"), (counts["reports"], counts["posts"]), limits(), ("DAILY_LIMIT", "BOARD_LIMIT")):
        if limit and max(found.values(), default=0) >= limit * 0.8:
            print(f"注意：{name}有一天超過上限 {limit} 的八成。是真的考生就調高 worker/wrangler.toml 的 {setting}，是灌水就看 worker/README.md 的「被攻擊時」。")


def choose(run, ids, state):
    names = minimums.settings()
    found = {r["id"]: r for r in run(GROUPS)}
    missing = [str(i) for i in ids if i not in found]
    if missing:
        raise SystemExit("找不到編號 " + "、".join(missing) + "，沒有變更任何回報")
    decide(run, [found[i] for i in ids], state)
    for i in ids:
        print("保留" if state == "keep" else "移除", describe(found[i], names))


def sweep(run, floors=None):
    """放榜當天先收到的回報，補上官方最低級分後重查。官方數字更正時，也會恢復先前誤移的。"""
    floors = minimums.load() if floors is None else floors
    if not floors:
        raise SystemExit("還沒有官方最低級分，請先填 data/official/live/")
    names, bad, back = minimums.settings(), [], []
    for r in run(GROUPS):
        fine = minimums.allows(floors, r["dept"], r["subjects"], r["value"])
        if not fine and not r["state"]:
            bad.append(r)
        elif fine and r["state"] == "remove" and r["source"] == "rule":
            back.append(r)
    if bad:
        decide(run, bad, "remove", "rule")
    for r in back:
        year, dept, subjects, value = target(r).split(", ")
        run(
            f"DELETE FROM decisions WHERE year = {year} AND dept = {dept} "
            f"AND subjects = {subjects} AND value = {value} AND source = 'rule'"
        )
    if back:
        refresh(run)
    print(f"移除 {len(bad)} 項，恢復 {len(back)} 項")
    for r in bad:
        print("移除", describe(r, names))


def main():
    queue = review_submissions.DB
    parser = argparse.ArgumentParser(
        description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter
    )
    parser.add_argument("--local", type=Path, help="本機模擬的資料庫")
    parser.add_argument("--site", default="http://localhost:8791", help="本機模擬的網址")
    commands = parser.add_subparsers(dest="command", required=True)
    commands.add_parser("review")
    commands.add_parser("board")
    commands.add_parser("admins")
    commands.add_parser("flags")
    commands.add_parser("status")
    for name in ("keep", "remove"):
        commands.add_parser(name).add_argument("ids", nargs="+", type=int)
    commands.add_parser("sweep")
    commands.add_parser("pull")
    commands.add_parser("forget").add_argument("receipt")
    args = parser.parse_args()
    run = local(args.local) if args.local else remote
    # 模擬資料另放一處，不和正式回報混在一起
    folder = args.local.parent / "inbox" if args.local else queue.parent / "inbox"
    if args.command in ("review", "board", "admins"):
        import admin_desk
        import flag_review

        flag_review.serve(run, {"review": "/"}.get(args.command, "/" + args.command), args.site if args.local else admin_desk.site())
        return
    if args.command == "status":
        status(run)
        return
    if args.command == "flags":
        show_flags(run)
        return
    if args.command in ("keep", "remove"):
        choose(run, args.ids, args.command)
        return
    if args.command == "sweep":
        sweep(run)
        return
    if args.command == "forget":
        forget(run, args.receipt, folder, args.local.parent / queue.name if args.local else queue)
        return
    path, count = pull(run, folder)
    if not path:
        print("線上沒有回報")
        return
    print(f"匯出 {count} 筆")
    print(f'python tools/review_submissions.py import "{path}"')


if __name__ == "__main__":
    main()
