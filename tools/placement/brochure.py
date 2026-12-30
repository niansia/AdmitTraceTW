"""把 fetch_brochure.py 存下的網頁整理成當年各校系的名額、檢定與倍率。

    python tools/placement/brochure.py 116      # 寫入 data/placement/settings_116.csv

來源是第三方網站 University TW 對簡章的整理，不是官方檔案，以正式簡章為準。
網站沒有列出需要 APCS、術科或男女分列名額的校系；predict.py 會沿用前一年設定並標明。
青年儲蓄帳戶組也沒列，但只有檢定、沒有倍率，本來就沒有門檻可預測。
116 年抽 60 系，把該站的 115 年欄位與本專案的官表比對：可比的 53 系，倍率、科目、檢定、名額全部相同。
"""
from __future__ import annotations

import csv
import html
import re
import sys
from collections import defaultdict
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path[:0] = [str(HERE), str(HERE.parent)]

import panel  # noqa: E402

RAW = panel.ROOT / "data/raw/university_tw"
OUT = panel.ROOT / "data/placement"
FIELDS = ("year", "school_code", "school", "code", "name", "quota", "check", "mult")
TIERS = {"頂", "前", "均", "後", "底"}


def _mult(cells, combos, where):
    """單科寫「國:3」，組合寫「國+英:5」。"""
    out = [f"{s}:{m}" for s, m in cells if m != "--"]
    if combos != "--":
        for item in filter(None, re.split(r"<br\s*/?>|</?div>|、|\n", combos)):
            m = re.fullmatch(r"\s*([\d.]+) \(((?:國|英|數A|數B|社|自)+)\)\s*", item)
            if not m:
                raise ValueError(f"{where} 看不懂的組合：{item!r}")
            out.append("+".join(re.findall("國|英|數A|數B|社|自", m[2])) + ":" + m[1])
    return "; ".join(out)


def parse(page, year, school_code):
    table = re.search(r"<table class=deps-table>(.*?)</table>", page, re.S)[1]
    school = html.unescape(re.search(r"<th rowspan=2>([^<]+)</th>", table)[1])
    if "國英數A數B社自英聽相加項" not in re.sub(r"<[^>]+>", "", table):
        raise ValueError(f"{school_code} 欄位順序和預期不同")
    for tr in re.findall(r"<tr data-code.*?</tr>", table, re.S):
        code = re.search(rf"/{year}_(\d{{6}})\.htm", tr)[1]
        name = html.unescape(re.search(r"class=name-link>([^<]+)<", tr)[1])
        td = re.findall(r"<td[^>]*>(.*?)</td>", tr, re.S)
        cells = [re.findall(r"<div>([^<]*)</div>", c) for c in td[2:8]]
        if len(td) != 10 or any(len(c) != 2 or c[0] not in TIERS | {"--"} for c in cells):
            raise ValueError(f"{code} 欄位不符")
        if code[:3] != school_code:
            raise ValueError(f"{code} 不屬於 {school_code}")
        check = [f"{s}:{c[0]}標" for s, c in zip(panel.ACADEMIC, cells) if c[0] != "--"]
        if td[8] != "--":
            check.append(f"英聽:{td[8]}")
        yield dict(year=year, school_code=school_code, school=school, code=code, name=name, quota=int(td[1]),
                   check="; ".join(check),
                   mult=_mult([(s, c[1]) for s, c in zip(panel.ACADEMIC, cells)], td[9], code))


def stages(mult):
    """倍率由大到小；單科倍率相同加總成一關。規則同 panel.stages()，只是組合已寫明科目。"""
    single, found = defaultdict(set), []
    for name, m in panel._pairs(mult, ":"):
        if "+" in name:
            found.append((m, 1, frozenset(name.split("+"))))
        else:
            single[m].add(name)
    found += [(m, 0, frozenset(s)) for m, s in single.items()]
    return [(m, panel._key(s)) for m, _, s in sorted(found, key=lambda x: (-x[0], x[1]))]


def load(year):
    """回傳當年的 Dept（門檻都是 None）；沒有檔案就回傳空串列。"""
    path = OUT / f"settings_{year}.csv"
    if not path.exists():
        return []
    out = []
    with open(path, encoding="utf-8-sig", newline="") as f:
        for r in csv.DictReader(f):
            found = stages(r["mult"])
            out.append(panel.Dept(
                year, r["code"], r["code"], (r["school_code"], panel.identity(r["name"]), "無"),
                r["school"], r["name"], int(r["quota"]), False, r["check"],
                stages=[panel.Stage(s, m, None, i, i == len(found) - 1) for i, (m, s) in enumerate(found)]))
    return out


def main(year):
    rows = [r for p in sorted((RAW / str(year)).glob("*.html"))
            for r in parse(p.read_text(encoding="utf-8"), year, p.stem)]
    if len({r["code"] for r in rows}) != len(rows) or len(rows) < 1500:
        sys.exit(f"{len(rows)} 筆，代碼重複或數量不足，停止")
    path = OUT / f"settings_{year}.csv"
    with open(path, "w", encoding="utf-8-sig", newline="") as f:
        w = csv.DictWriter(f, FIELDS, lineterminator="\n")
        w.writeheader()
        w.writerows(rows)
    print(f"{path.relative_to(panel.ROOT)}：{len({r['school_code'] for r in rows})} 校、{len(rows)} 個校系，"
          f"{sum(not r['mult'] for r in rows)} 個沒有倍率")


if __name__ == "__main__":
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(encoding="utf-8")
    main(int(sys.argv[1]))
