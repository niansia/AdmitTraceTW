"""大考中心級分累計表：解析、核對、查詢。

    python tools/placement/ceec.py     # 由 data/official_raw/ceec/*.xls 重建 data/ceec/cumulative.csv

cumulative.csv 一列是「某年、某科目組合、某級分」：
  count   剛好這個級分的人數
  above   這個級分以上（含）的人數，即大考中心的「自高分往低分累計」
"""
from __future__ import annotations

import csv
import re
import sys
from functools import lru_cache
from pathlib import Path

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[1]
sys.path[:0] = [str(HERE), str(HERE.parent)]

from fetch_ceec import FILES, path, url  # noqa: E402

OUT = ROOT / "data/ceec/cumulative.csv"
SUBJECTS = ("國", "英", "數A", "數B", "社", "自")
NAMES = {"國文": "國", "英文": "英", "數學A": "數A", "數學B": "數B", "社會": "社", "自然": "自"}
SHARE = {"頂": 0.88, "前": 0.75, "均": 0.50, "後": 0.25, "底": 0.12}


def key(subjects):
    """科目集合的固定寫法，例如「國+英+數A+自」。"""
    if isinstance(subjects, str):
        subjects = subjects.split("+")
    return "+".join(sorted(subjects, key=SUBJECTS.index))


def _blocks(cells):
    for (r, c), head in sorted(cells.items()):
        if c != 0 or str(head).strip() != "級分":
            continue
        for left in (1, 7):
            title = re.sub(r"\s", "", str(cells.get((r, left), "")))
            if not title:
                continue
            subjects = key(NAMES[t] for t in title.split("、"))
            rows, k = [], r + 3
            while re.fullmatch(r"\d+(\.0)?", str(cells.get((k, 0), "")).strip()):
                if (k, left) in cells:
                    rows.append((int(float(cells[k, 0])), *(
                        float(cells[k, left + j]) for j in range(6))))
                k += 1
            yield subjects, rows


def check(year, subjects, rows):
    """同一張表內三組數字必須互相吻合，否則不收。"""
    where = f"{year} {subjects}"
    top = 15 * len(subjects.split("+"))
    if [r[0] for r in rows] != list(range(top, -1, -1)):
        raise ValueError(f"{where} 級分列不連續")
    total, seen = sum(r[1] for r in rows), 0
    for g, n, pct, low, low_pct, high, high_pct in rows:
        seen += n
        if high != seen or low != total - seen + n:
            raise ValueError(f"{where} {g} 級分的累計人數不符")
        for value, printed in ((n, pct), (low, low_pct), (high, high_pct)):
            if abs(value / total * 100 - printed) > 0.0151:
                raise ValueError(f"{where} {g} 級分的百分比不符：{value / total * 100:.3f} / {printed}")


def parse():
    import xls

    out = []
    for year, kind in FILES:
        for _, cells in xls.read(path((year, kind))):
            for subjects, rows in _blocks(cells):
                check(year, subjects, rows)
                out += [(year, subjects, r[0], int(r[1]), int(r[5])) for r in rows]
    return out


def benchmark(year, subject):
    """由人數分布重算五標（由低分往高分數，第 88／75／50／25／12 百分位的考生級分）。"""
    t = table(year, subject)
    total, out = t.total, []
    for share in SHARE.values():
        rank, seen = share * total, 0
        for g in range(t.top + 1):
            seen += t.count[g]
            if seen >= rank:
                out.append(g)
                break
    return out


class Table:
    """某年某組合的分布。above[g] 是 g 級分以上人數，above[top + 1] = 0。"""

    def __init__(self, rows):
        self.top = max(rows)
        self.count = [rows[g][0] for g in range(self.top + 1)]
        self.above = [rows[g][1] for g in range(self.top + 1)] + [0]
        self.total = self.above[0]

    def middle(self, g):
        """g 級分這一群的正中間排第幾名（占應考人數的比例，0 是最高分）。"""
        return (self.above[g] + self.above[g + 1]) / 2 / self.total


@lru_cache(maxsize=None)
def _load():
    data = {}
    with open(OUT, encoding="utf-8-sig", newline="") as f:
        for r in csv.DictReader(f):
            data.setdefault((int(r["year"]), r["subjects"]), {})[int(r["grade"])] = (
                int(r["count"]), int(r["above"]))
    return {k: Table(v) for k, v in data.items()}


def table(year, subjects):
    return _load().get((year, key(subjects)))


def convert(subjects, grade, source, target):
    """source 年的級分，相當於 target 年的幾級分（兩年累計人數位置相同）。"""
    a, b = table(source, subjects), table(target, subjects)
    rank = (a.above[int(grade)] + a.above[int(grade) + 1]) / 2
    return next((g for g in range(b.top, -1, -1) if b.above[g] >= rank), 0)


def years():
    return sorted({y for y, _ in _load()})


def main():
    rows = parse()
    combos = {(y, s) for y, s, *_ in rows}
    want = len({y for y, _ in FILES})
    if len(combos) != want * 56:
        sys.exit(f"應有 {want} 年 × 56 種（6 單科＋50 組合），實際 {len(combos)}")
    OUT.parent.mkdir(parents=True, exist_ok=True)
    rows.sort(key=lambda r: (r[0], r[1].count("+"), [SUBJECTS.index(s) for s in r[1].split("+")], -r[2]))
    with open(OUT, "w", encoding="utf-8-sig", newline="") as f:
        w = csv.writer(f, lineterminator="\n")
        w.writerow(["year", "subjects", "grade", "count", "above"])
        w.writerows(rows)
    with open(OUT.with_name("sources.csv"), "w", encoding="utf-8-sig", newline="") as f:
        w = csv.writer(f, lineterminator="\n")
        w.writerow(["year", "kind", "url"])
        w.writerows((y, k, url((y, k))) for y, k in FILES)
    _load.cache_clear()
    print(f"{len(rows)} 列，{len(combos)} 張分布，表內核對全部通過")

    from standards import CEEC

    bad = 0
    for year in years():
        for i, s in enumerate(("國", "英", "數A", "數B", "社", "自")):
            mine, official = benchmark(year, s), list(CEEC[year][1][i])
            if mine != official:
                bad += 1
                print(f"五標不符 {year} {s}：重算 {mine}，官方 {official}")
    print(f"五標重算：{6 * len(years())} 組中 {6 * len(years()) - bad} 組完全相同")


if __name__ == "__main__":
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(encoding="utf-8")
    main()
