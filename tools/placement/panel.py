"""把歷年官表攤平成「一列一關」，供建模與回測使用。只讀 data/official/，不寫任何檔案。"""
from __future__ import annotations

import csv
import re
import sys
import unicodedata
from collections import defaultdict
from dataclasses import dataclass, field
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from standards import report_key  # noqa: E402

ROOT = Path(__file__).resolve().parents[2]
OFFICIAL = ROOT / "data/official"
ACADEMIC = ("國", "英", "數A", "數B", "社", "自")
YEARS = tuple(sorted(int(p.stem) for p in OFFICIAL.glob("1[0-9][0-9].csv")))


def identity(name):
    """系名正規化。代碼每年會重編，跨年只能靠校碼＋系名＋性別。"""
    s = unicodedata.normalize("NFKC", name).replace("臺", "台").replace("専", "專")
    s = re.sub(r"[\s()\[\]【】〔〕、,.\-－–—．]", "", s)
    return s[:-1] if s.endswith("組") else s


def base_name(name):
    """去掉分組，只留系所主體：「資訊管理學系資安」→「資訊管理學系」。"""
    m = re.match(r".*?(?:學士學位學程|學士原住民專班|學程|學士班|學院|學系|系)", name)
    return m[0] if m else name


@dataclass
class Stage:
    subjects: str                 # 例如「國+英+數A+自」
    mult: float
    grade: float | None           # 官表最低級分；None 是「--」，這關沒有篩到人
    order: int
    last: bool


@dataclass
class Dept:
    year: int
    code: str
    uid: str                      # 與網站相同的校系代號；男女分列時是「代碼-男」
    key: tuple                    # (校碼, 正規化系名, 性別)
    school: str
    name: str
    quota: int
    over: bool                    # 末關是否發生同級分超額篩選
    check: str
    stages: list = field(default_factory=list)
    other: list = field(default_factory=list)   # APCS、術科等無法用級分判斷的關卡
    resolved: bool = True         # 倍率與科目是否完整對上


def _pairs(text, sep):
    for item in filter(None, map(str.strip, text.split(";"))):
        name, _, value = item.rpartition(sep)
        yield name.strip(), float(value)


def _key(subjects):
    return "+".join(sorted(subjects, key=ACADEMIC.index))


def stages(mult, steps):
    """還原每一關的科目與倍率。

    官表規則：由倍率大的先篩；單科倍率相同就加總成一關；「組合:5」只寫倍率，
    科目要從結果欄對回來。結果欄沒出現的單科關卡是「--」，代表沒有篩到人。
    """
    single, combo = defaultdict(set), []
    for name, m in _pairs(mult, ":"):
        if name == "組合":
            combo.append(m)
        else:
            single[m] |= set(name.split("+"))
    left = [(frozenset(n.split("+")), v) for n, v in _pairs(steps, "=")]
    found = []
    # 同科目可能同時是「組合」與「單科加總」兩關，倍率大的在前
    for m, subjects in sorted(single.items(), reverse=True):
        same = [x for x in left if x[0] == subjects]
        if len(same) == 2 and combo:
            hit = same[1] if max(combo) > m else same[0]
        else:
            hit = same[0] if same else None
        if hit:
            left.remove(hit)
        found.append((m, subjects, hit[1] if hit else None))
    ok = len(left) == len(combo)      # 組合關卡是「--」時，官表沒說是哪幾科
    if ok:
        found += [(m, s, v) for m, (s, v) in zip(sorted(combo, reverse=True), left)]
    found.sort(key=lambda x: -x[0])
    return found, ok


def load(years=YEARS):
    out = []
    for year in years:
        with open(OFFICIAL / f"{year}.csv", encoding="utf-8-sig", newline="") as f:
            for r in csv.DictReader(f):
                found, ok = stages(r["mult"], r["steps"])
                d = Dept(year, r["code"], report_key(r), (r["school_code"], identity(r["name"]), r["gender"]),
                         r["school"], r["name"], int(r["quota"]), r["over"] == "1", r["check"], resolved=ok)
                for i, (m, subjects, v) in enumerate(found):
                    if set(subjects) <= set(ACADEMIC):
                        d.stages.append(Stage(_key(subjects), m, v, i, i == len(found) - 1))
                    else:
                        d.other.append("+".join(sorted(subjects)))
                out.append(d)
    return out
