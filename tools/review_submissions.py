"""本機核對超篩回報。獨立資料庫只保存結構化候選，永遠不寫入網站或年度公開檔。"""

from __future__ import annotations

import argparse
import sqlite3
from collections import Counter
from pathlib import Path

from aggregate import build_model
from common import DATA, combo_key
from standards import possible, rules
from submission import YEAR, active_index, validate

DB = DATA / "review" / "submissions" / "queue.sqlite3"


def connect(path):
    path.parent.mkdir(parents=True, exist_ok=True)
    conn = sqlite3.connect(path)
    conn.row_factory = sqlite3.Row
    # 舊佇列以分數當唯一鍵。原樣保留舊紀錄，遷移後僅用每份檔案的隨機編號識別重送。
    cols = {r[1] for r in conn.execute("PRAGMA table_info(candidates)")}
    migrate = bool(cols) and "receipt" not in cols
    conn.execute("BEGIN IMMEDIATE")
    if migrate:
        conn.execute("ALTER TABLE candidates RENAME TO legacy_candidates")
    conn.execute("""
        CREATE TABLE IF NOT EXISTS candidates(
            id INTEGER PRIMARY KEY,
            year INTEGER NOT NULL, dept TEXT NOT NULL, step INTEGER NOT NULL,
            subjects TEXT NOT NULL, value INTEGER NOT NULL,
            state TEXT NOT NULL DEFAULT 'pending' CHECK(state IN ('pending', 'checked', 'rejected')),
            created_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP,
            reviewed_at TEXT,
            receipt TEXT UNIQUE NOT NULL
        )
    """)
    if migrate:
        conn.execute("""INSERT INTO candidates
            SELECT *, 'legacy-' || id FROM legacy_candidates""")
    conn.commit()
    return conn


def enqueue(conn, indices, raw, *, now=None):
    record = validate(raw, indices, now=now)
    with conn:
        added = conn.execute(
            """
            INSERT INTO candidates(year,dept,step,subjects,value,receipt)
            VALUES(:year,:key,:step,:subjects,:value,:receipt)
            ON CONFLICT(receipt) DO NOTHING
        """,
            record,
        ).rowcount
        if not added:
            prior = conn.execute(
                "SELECT year,dept,step,subjects,value FROM candidates WHERE receipt=?",
                (record["receipt"],),
            ).fetchone()
            if tuple(prior) != tuple(
                record[k] for k in ("year", "key", "step", "subjects", "value")
            ):
                raise ValueError("回報編號已使用，資料不一致")
    return "待審" if added else "同一份檔案已匯入，不增加筆數"


def records(path):
    """下載的 .json 是一筆，線上匯出的 .jsonl 一列一筆。過大的內容只讀到上限，由 enqueue 拒收。"""
    with path.open("rb") as f:
        if path.suffix != ".jsonl":
            yield f.read(2049)
            return
        while line := f.readline(2050):
            yield line.rstrip(b"\r\n")


def inspect_candidate(conn, candidate, model, indices):
    year, key = candidate["year"], candidate["dept"]
    if indices.get(year, {}).get("provisional"):
        return "需重新核對", "當年官表、校系分列與分則尚待核對"
    item = indices.get(year, {}).get("rows", {}).get(key)
    if (
        not item
        or sum(
            (not candidate["step"] or step == candidate["step"])
            and subjects == candidate["subjects"]
            and candidate["value"] in values
            for step, subjects, values in item["items"]
        )
        != 1
    ):
        return "需重新核對", "目前官表或分則已不適用"
    panel = model["depts"][item["page"]]["years"][year]
    steps, facts = [], []
    for stage in panel["stages"]:
        if stage["stage"] == "ratio":
            steps.append(f"{combo_key(stage['subj'])}={stage['value']}")
        else:
            facts.append((frozenset(stage["subj"]), stage["value"]))
    own = (frozenset(candidate["subjects"].split("+")), candidate["value"])
    existing = own in facts
    opts = rules(
        {"year": year, "check": panel["check"], "steps": ";".join(steps)}, tie=True
    )
    if not possible(opts, [*facts, own]):
        return "矛盾", "與現有公開項目無法同時成立"
    bounds = panel.get("bounds")
    if bounds:
        # 後續項目也必須能與首個可區分項目的同分界限同時成立。
        subjects = frozenset(bounds["subj"])
        lo, hi = bounds["fail_max"], bounds["pass_min"]
        bound = (
            subjects,
            lo if lo is not None else 0,
            hi if hi is not None else 15 * len(subjects),
        )
        opts = [(*rule, bound) for rule in opts]
        if not possible(opts, [*facts, own]):
            return "矛盾", "與已公開的同分通過或未通過界限不相容"
    for other in conn.execute(
        """
        SELECT * FROM candidates WHERE year=? AND dept=? AND state='checked' AND id!=?
    """,
        (year, key, candidate["id"]),
    ):
        if not any(
            (not other["step"] or n == other["step"])
            and s == other["subjects"]
            and other["value"] in values
            for n, s, values in item["items"]
        ):
            return "需重新核對", "同組另有舊版候選"
        facts.append((frozenset(other["subjects"].split("+")), other["value"]))
    if not possible(opts, [*facts, own]):
        return "矛盾", "同一系組有不相容的候選，請先核對來源"
    notes = ["與現有公開值相同，不加票" if existing else "須人工核對來源"]
    for other in conn.execute(
        """SELECT subjects,value FROM candidates
        WHERE year=? AND dept=? AND state='pending' AND id!=?""",
        (year, key, candidate["id"]),
    ):
        if other["subjects"] == candidate["subjects"]:
            notes.append(
                "另有相同內容，需確認來源"
                if other["value"] == candidate["value"]
                else "另有異值待查，不影響本筆核對"
            )
    return "可複核", "。".join(dict.fromkeys(notes))


def decide(conn, ident, state, model, indices):
    if state not in ("checked", "rejected", "reopen"):
        raise ValueError("未知審核狀態")
    with conn:
        conn.execute("BEGIN IMMEDIATE")
        row = conn.execute("SELECT * FROM candidates WHERE id=?", (ident,)).fetchone()
        if state == "reopen":
            if not row or row["state"] == "pending":
                raise ValueError("找不到已審核項目")
            conn.execute(
                "UPDATE candidates SET state='pending', reviewed_at=NULL WHERE id=?",
                (ident,),
            )
            return
        if not row or row["state"] != "pending":
            raise ValueError("找不到待審項目")
        if state == "checked":
            status, reason = inspect_candidate(conn, row, model, indices)
            if status != "可複核":
                raise ValueError(reason)
        conn.execute(
            "UPDATE candidates SET state=?, reviewed_at=CURRENT_TIMESTAMP WHERE id=?",
            (state, ident),
        )


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    commands = parser.add_subparsers(dest="command", required=True)
    commands.add_parser("import").add_argument("files", nargs="+", type=Path)
    commands.add_parser("list")
    for name in ("checked", "rejected", "reopen"):
        commands.add_parser(name).add_argument("id", type=int)
    args = parser.parse_args()
    model = build_model()
    if not model.get("audit") or model["demo"]:
        parser.error("需要核對過的正式年度官表")
    indices = {YEAR: active_index(model)}
    db = connect(DB)
    failed = False
    try:
        if args.command == "import":
            for i, path in enumerate(args.files, 1):
                counts = Counter()
                try:
                    for n, raw in enumerate(records(path), 1):
                        try:
                            counts[enqueue(db, indices, raw)] += 1
                        except ValueError as e:
                            print(i, f"第 {n} 筆", "拒收", e)
                            counts["拒收"] += 1
                            failed = True
                except OSError:
                    print(i, "拒收", "檔案無法讀取")
                    failed = True
                print(i, "、".join(f"{k} {v} 筆" for k, v in counts.items()) or "沒有資料")
        elif args.command == "list":
            for row in db.execute("SELECT * FROM candidates ORDER BY id"):
                status, reason = inspect_candidate(db, row, model, indices)
                entry = (
                    indices.get(row["year"], {}).get("rows", {}).get(row["dept"], {})
                )
                print(
                    row["id"],
                    row["state"],
                    row["year"],
                    row["dept"],
                    entry.get("school", ""),
                    entry.get("name", ""),
                    f"第 {row['step']} 項" if row["step"] else "項次待查",
                    row["subjects"],
                    row["value"],
                    status,
                    reason,
                )
                print(entry.get("official", ""), entry.get("orderUrl", ""))
        else:
            try:
                decide(db, args.id, args.command, model, indices)
                print("已更新本機審核結果，未公開或計入筆數。")
            except ValueError as e:
                parser.error(str(e))
    finally:
        db.close()
    return int(failed)


if __name__ == "__main__":
    raise SystemExit(main())
