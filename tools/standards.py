"""甄選會逐關門檻、大考中心五標與整數級分的可行性檢查。"""

from __future__ import annotations

import re
from functools import lru_cache

from common import DATA, SUBJECTS, read_csv

# 大考中心「各科成績標準一覽表」，依國英數A數B社自、頂前均後底標。
CEEC = {
    111: (
        "0M060346016377703465",
        [
            [13, 12, 10, 9, 7],
            [13, 12, 8, 5, 4],
            [10, 8, 6, 4, 3],
            [13, 11, 8, 4, 3],
            [13, 12, 11, 9, 7],
            [14, 12, 10, 7, 5],
        ],
    ),
    112: (
        "0N054401852297480494",
        [
            [13, 12, 11, 9, 8],
            [13, 11, 8, 5, 4],
            [11, 9, 7, 5, 4],
            [12, 10, 7, 4, 3],
            [12, 11, 9, 8, 6],
            [13, 11, 9, 6, 5],
        ],
    ),
    113: (
        "0O058282965491907814",
        [
            [13, 12, 11, 9, 8],
            [13, 11, 8, 5, 3],
            [12, 10, 7, 5, 3],
            [12, 9, 6, 4, 3],
            [13, 12, 10, 8, 6],
            [13, 12, 9, 6, 5],
        ],
    ),
    114: (
        "0P057387463512651539",
        [
            [13, 12, 10, 9, 7],
            [13, 11, 8, 4, 3],
            [11, 9, 6, 4, 3],
            [12, 10, 6, 4, 3],
            [13, 12, 10, 8, 7],
            [13, 12, 9, 7, 5],
        ],
    ),
    115: (
        "0Q056292151056444721",
        [
            [13, 12, 10, 9, 7],
            [13, 11, 8, 5, 3],
            [12, 10, 8, 5, 4],
            [11, 9, 5, 3, 2],
            [13, 12, 10, 8, 7],
            [13, 12, 9, 7, 5],
        ],
    ),
}


def ceec_url(year):
    return f"https://www.ceec.edu.tw/files/file_pool/1/{CEEC[year][0]}/各科成績標準一覽表.pdf"


def source_url(year, school=""):
    if year == 115:
        base = (
            "https://www.cac.edu.tw/CacLink/apply115/115Apply_sievE_Result_querY_615JG8Wgh9d/"
            "html_sieve_result_115_Zx57f1dW/Standard/"
        )
    else:
        base = f"https://www.cac.edu.tw/cacportal/apply_his_report/{year}/{year}_sieve_standard/"
    return base + (f"report/{school}.htm" if school else "collegeList.htm")


def report_key(o):
    # 男女分列、音樂主修可用相同校系代碼。跨列的成績絕不混算。
    if o["gender"] in ("男", "女"):
        return o["code"] + "-" + o["gender"]
    if "術科主修" in o["check"] or "術科主修" in o["mult"]:
        return o["code"] + "-" + o["name"]
    return o["code"]


def benchmark(year, check):
    return {
        s: CEEC[year][1][["國", "英", "數A", "數B", "社", "自"].index(s)]["頂前均後底".index(rank)]
        for s, rank in re.findall(r"(國|英|數A|數B|社|自):([頂前均後底])標", check)
    }


def combos(text):
    steps = []
    for item in filter(None, map(str.strip, text.split(";"))):
        s, _, v = item.rpartition("=")
        if not s or not re.fullmatch(r"\d+(?:\.\d+)?", v):
            raise ValueError(f"關卡格式錯誤 {item!r}")
        steps.append((frozenset(s.split("+")), float(v) if "." in v else int(v)))
    return steps


EXTRAS = (
    "study_guides",
    "verified_archives",
    "supplement",
    "ntu",
    "medical",
    "extra_medical",
    "extra_north",
    "extra_central",
    "extra114",
    "extra_old",
    "expanded",
    "remaining115",
    "none115",
    "matched115",
    "legacy_more",
    "cac115",
)


def supplements(year):
    for name in EXTRAS:
        extra = DATA / f"official/over_order/{name}.csv"
        for r in read_csv(extra) if extra.exists() else []:
            if int(r["year"]) == year:
                yield r


def get_orders(year):
    def subjects(text):
        parts = text.strip().split("+")
        names = frozenset(parts)
        if not names <= set(SUBJECTS) or len(names) != len(parts):
            raise ValueError(f"{year} 超篩分則科目異常 {text!r}")
        return names

    file = DATA / f"official/over_order/{year}.csv"
    by_code = {}
    for r in read_csv(file) if file.exists() else []:
        code, k = r["code"], int(r["k"])
        if int(r["year"]) != year:
            raise ValueError(f"超篩分則學年不符 {year} {code}")
        # k=0 是分則明載無比序，不能再與其他項次合併。
        if k == 0:
            if code in by_code or r["subjects"].strip():
                raise ValueError(f"無比序與分則內容矛盾 {year} {code}")
            by_code[code] = []
        else:
            if by_code.get(code) == [] or k != len(by_code.get(code, [])) + 1:
                raise ValueError(f"超篩順序缺項或矛盾 {year} {code}")
            by_code.setdefault(code, []).append(subjects(r["subjects"]))
    for r in supplements(year):
        order = [] if r["subjects"] == "無" else [subjects(p) for p in r["subjects"].split(";")]
        if r["code"] in by_code and by_code[r["code"]] != order:
            raise ValueError(f"分則來源不一致 {year} {r['code']}")
        by_code[r["code"]] = order
    return by_code


def usable(r):
    return (
        r["status"] in ("verified", "ok")
        and r["over"] in ("0", "1")
        and re.fullmatch(r"\d{6}", r["code"])
        and r["code"].startswith(r["school_code"])
        and r["school"]
        and r["name"]
    )


def gsat(steps):
    return bool(steps) and all(
        s <= set(SUBJECTS) and isinstance(n, int) and 0 <= n <= len(s) * 15 for s, n in steps
    )


def multipliers(row):
    return sorted({float(v) for v in re.findall(r":([\d.]+)", row["mult"])}, reverse=True)


def complete(row, steps):
    return (
        gsat(steps)
        and len(steps) == len(multipliers(row))
        and not re.search("術科|APCS", row["check"] + row["mult"])
    )


def check_screening(row, steps):
    """已知完整的普通學測列，還要逐關核對倍率與最低級分是否屬於同一組科目。"""
    groups = {}
    for entry in row["mult"].split(";"):
        if entry.strip():
            subjects, value = entry.strip().split(":")
            groups.setdefault(float(value), set()).update(subjects.split("+"))
    for ratio, (subjects, _) in zip(sorted(groups, reverse=True), steps, strict=True):
        # 「組合」沒有列出科目，保留最低級分欄的明文組合。
        expected = groups[ratio]
        if expected != {"組合"} and expected != subjects:
            raise ValueError(f"{row['year']} {row['code']} 倍率與最低級分科目不一致")


def rules(row, tie=False):
    """各科檢定、倍率下限。數 A/B 檢定同時列出者，任一達標即可。"""
    steps = combos(row["steps"])
    if not gsat(steps):
        return []
    marks = benchmark(int(row["year"]), row["check"])
    common = [(s, n, n if tie and i == len(steps) - 1 else len(s) * 15) for i, (s, n) in enumerate(steps)]
    choices = [[]]
    if "數A" in marks and "數B" in marks:
        choices = [[(frozenset([s]), marks.pop(s), 15)] for s in ("數A", "數B")]
    common += [(frozenset([s]), n, 15) for s, n in marks.items()]
    return [tuple(common + choice) for choice in choices]


def feasible(constraints):
    """六科整數域 0..15，逐步收窄各科的區間。處理重疊科目，絕不直接加總兩關。"""
    indices = [(tuple(SUBJECTS.index(s) for s in key), a, b) for key, a, b in constraints]

    def search(low, high):
        while True:
            changed = False
            split = None
            for ids, a, b in indices:
                lo = sum(low[j] for j in ids)
                hi = sum(high[j] for j in ids)
                if lo > b or hi < a or a > b:
                    return False
                if lo >= a and hi <= b:
                    continue
                for j in ids:
                    x, y = max(low[j], a - hi + high[j]), min(high[j], b - lo + low[j])
                    if x > y:
                        return False
                    if x != low[j] or y != high[j]:
                        low[j], high[j] = x, y
                        changed = True
                    if x < y:
                        split = j
            if not changed:
                break
        if split is None:
            return True
        mid = (low[split] + high[split]) // 2
        left, right = high.copy(), low.copy()
        left[split], right[split] = mid, mid + 1
        return search(low.copy(), left) or search(right, high)

    return search([0] * 6, [15] * 6)


def possible(options, facts=()):
    extra = tuple((s, n, n) for s, n in facts)
    return any(feasible(rule + extra) for rule in options)


@lru_cache(maxsize=16384)
def limits(options, subjects):
    """符合所有已知條件且末關同分的人，該超篩組合的最低與最高可達分。"""

    def edge(minimum):
        a, b = 0, len(subjects) * 15
        while a < b:
            m = (a + b + int(not minimum)) // 2
            cut = (subjects, 0, m) if minimum else (subjects, m, len(subjects) * 15)
            if any(feasible(rule + (cut,)) for rule in options) == minimum:
                b = m if minimum else m - 1
            else:
                a = m + 1 if minimum else m
        return a

    return edge(True), edge(False)
