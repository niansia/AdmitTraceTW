"""校系分則的「同級分（分數）超額篩選方式」→ data/official/over_order/<年>.csv

用法：python tools/official/over_order.py 115

來源是 data/official/over_order/<年>.txt，使用者從校系分則逐校貼上，一行一個校系：
    國立臺灣大學中國文學系 同級分(分數)超額篩選方式<TAB>一、學測國文、英文、社會之級分總和 二、學測英文級分 …
txt 是原始紀錄，不要改；讀錯的地方在這支程式修。輸出每一項一列：
    year, code, school, name, k（第幾項）, subjects（國+英+社）, raw（原文）
校系名稱對不上官方一覽表、或某一項看不懂，都會列出來，不會默默略過。
"""
from __future__ import annotations

import csv
import re
import sys
import unicodedata
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
from common import DATA, read_csv, write_csv  # noqa: E402

FIELDS = ["year", "code", "school", "name", "k", "subjects", "raw"]
CN_NUM = "一二三四五六七八九十"
SUBJ = {"國文": "國", "英文": "英", "數學A": "數A", "數學B": "數B", "社會": "社", "自然": "自"}
SUBJ_ORDER = ["國", "英", "數A", "數B", "社", "自"]


def norm(s: str) -> str:
    s = unicodedata.normalize("NFKC", s or "").replace(" ", "").replace("台", "臺")
    return s


def parse_item(text: str) -> str | None:
    """「學測國文、英文、社會之級分總和」→「國+英+社」；「學測英文級分」→「英」。看不懂回 None。"""
    t = norm(text).rstrip("。；;，,")
    m = re.fullmatch(r"學測(.+?)(?:之級分總和|級分)", t)
    if not m:
        return None
    names = re.split(r"[、,，]", m.group(1))
    subs = [SUBJ.get(n) for n in names]
    if not subs or None in subs:
        return None
    return "+".join(sorted(subs, key=SUBJ_ORDER.index))


def split_items(text: str) -> list[str]:
    """「一、… 二、…」→ 每一項的文字。"""
    parts = re.split(rf"(?:^|\s)([{CN_NUM}]+)、", text.strip())
    return [p.strip() for p in parts[2::2]]


MARK = "同級分(分數)超額篩選方式"
NONE_RE = re.compile(r"\(?無\)?")


def parse_line(line: str):
    """回傳（學校＋系名, 各項文字）；「(無)」回傳空串列（校系分則寫明沒有超篩項目）。"""
    head, _, body = unicodedata.normalize("NFKC", line).partition(MARK)
    body = body.strip()
    return norm(head), ([] if NONE_RE.fullmatch(body) else split_items(body))


def logical_lines(text: str):
    """貼上時校系名稱可能被斷成兩行：沒有「同級分(分數)超額篩選方式」的行接到下一行前面。"""
    buf, n = "", 0
    for n, line in enumerate(text.splitlines(), 1):
        if not line.strip():
            continue
        if MARK not in unicodedata.normalize("NFKC", line):
            buf += line.strip()
            continue
        yield n, buf + line.strip()
        buf = ""
    if buf:
        yield n, buf


def official_index(year):
    import os
    idx, names = {}, {}
    for r in read_csv(DATA / "official" / f"{year}.csv"):
        idx.setdefault(norm(r["school"]) + norm(r["name"]), r)
        names.setdefault(r["code"], (r, set()))[1].add(norm(r["name"]))
    # 音樂系一種主修一列（「音樂學系(鋼琴)」…），校系分則只寫「音樂學系」：用共同的開頭對
    for r, ns in names.values():
        if len(ns) > 1:
            base = os.path.commonprefix(sorted(ns)).rstrip("(")
            if base:
                idx.setdefault(norm(r["school"]) + base, r)
    return idx


def build(year):
    src = DATA / "official" / "over_order" / f"{year}.txt"
    idx = official_index(year)
    rows, problems = [], []
    seen = set()
    for n, line in logical_lines(src.read_text(encoding="utf-8-sig")):
        if MARK not in unicodedata.normalize("NFKC", line):
            problems.append(f"第 {n} 行：找不到「{MARK}」：{line[:60]}")
            continue
        full, items = parse_line(line)
        off = idx.get(full)
        if not off:
            problems.append(f"第 {n} 行：校系名稱對不上官方一覽表：{full}")
            continue
        if off["code"] in seen:
            problems.append(f"第 {n} 行：{off['code']} {full} 重複")
            continue
        seen.add(off["code"])
        if not items:
            body = unicodedata.normalize("NFKC", line).partition(MARK)[2].strip()
            if NONE_RE.fullmatch(body):      # 校系分則寫「(無)」：記一列 k=0
                rows.append({"year": year, "code": off["code"], "school": off["school"], "name": off["name"],
                             "k": 0, "subjects": "", "raw": "(無)"})
            else:
                problems.append(f"第 {n} 行：沒有讀到任何一項：{line[:60]}")
            continue
        for k, raw in enumerate(items, 1):
            subj = parse_item(raw)
            if subj is None:
                problems.append(f"第 {n} 行 {full} 第 {k} 項看不懂：{raw}")
            rows.append({"year": year, "code": off["code"], "school": off["school"], "name": off["name"],
                         "k": k, "subjects": subj or "?", "raw": raw})
    write_csv(DATA / "official" / "over_order" / f"{year}.csv", rows, FIELDS)
    return rows, problems, seen


def load(year) -> dict[str, list[str]]:
    """{校系代碼: [第一項科目, 第二項科目, …]}；校系分則寫「(無)」的是空串列（有這個 key）。"""
    path = DATA / "official" / "over_order" / f"{year}.csv"
    out: dict[str, list[str]] = {}
    if path.exists():
        for r in read_csv(path):
            items = out.setdefault(r["code"], [])
            if r["k"] != "0":
                items.append(r["subjects"])
    return out


def main():
    year = int(sys.argv[1]) if len(sys.argv) > 1 else 115
    rows, problems, codes = build(year)
    print(f"{year}：{len(codes)} 個校系、{len(rows)} 項超篩條件 → data/official/over_order/{year}.csv")
    for p in problems:
        print("  ⚠", p)


if __name__ == "__main__":
    main()
