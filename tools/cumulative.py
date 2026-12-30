"""把大考中心的級分人數表整理成網站用的 static/data/ceec.json。

只搬運已核對的 data/ceec/cumulative.csv，不推估。名次換算在瀏覽器進行（site/static/js/cumulative.js），級分不會送出。
"""
from __future__ import annotations

import csv
from pathlib import Path

SOURCE = Path(__file__).resolve().parents[1] / "data/ceec"


def _rows(name):
    with open(SOURCE / name, encoding="utf-8-sig", newline="") as f:
        return list(csv.DictReader(f))


def build_cumulative():
    """回傳 {years, counts}。counts[組合][第幾年][級分] 是剛好那個級分的人數，級分從 0 排起。"""
    tables = {}
    for r in _rows("cumulative.csv"):
        tables.setdefault((r["subjects"], int(r["year"])), {})[int(r["grade"])] = (int(r["count"]), int(r["above"]))
    years = sorted({y for _, y in tables})
    counts = {}
    for subjects in dict.fromkeys(s for s, _ in tables):
        top = 15 * len(subjects.split("+"))
        for year in years:
            table = tables.get((subjects, year), {})
            if sorted(table) != list(range(top + 1)):
                raise ValueError(f"{year} 年 {subjects} 的累計人數不完整，請重新執行 tools/placement/ceec.py")
            seen = 0
            for grade in range(top, -1, -1):
                count, above = table[grade]
                seen += count
                if seen != above:
                    raise ValueError(f"{year} 年 {subjects} {grade} 級分的累計人數不符")
            counts.setdefault(subjects, []).append([table[g][0] for g in range(top + 1)])
    return {"years": years, "counts": counts}


def source_links(year):
    """那一年兩張原始表的網址：{"single": 單科, "combo": 2 至 4 科組合}。"""
    return {r["kind"]: r["url"] for r in _rows("sources.csv") if int(r["year"]) == year}
