"""只比較同一校系相鄰學年的檢定、倍率、超額篩選規則。"""

from collections import Counter
from urllib.parse import urlsplit

from common import DATA, read_csv

KINDS = {"新設學系", "新設學程", "新增組別", "首度招生"}


def programs():
    """首招或新設必須另有公告，不能從歷史資料空缺推定。"""
    result = {}
    for r in read_csv(DATA / "official/new_programs.csv"):
        u = urlsplit(r["source"])
        key = int(r["year"]), r["code"], r["name"]
        if (
            key in result
            or r["kind"] not in KINDS
            or not r["note"].strip()
            or u.scheme != "https"
            or not (u.hostname or "").endswith((".edu.tw", ".gov.tw"))
        ):
            raise ValueError(f"請檢查新設系組來源 {key}")
        result[key] = dict(r, year=key[0])
    return result


def order_change(before, after, category):
    # 同一關內各科相加，書寫先後無關；不同關的次序必須保留。
    a, b = [tuple(map(frozenset, seq)) for seq in (before, after)]
    if a == b:
        return ""
    if not a or not b:
        return category + ("新增比序" if b else "取消比序")
    if set().union(*a) != set().union(*b):
        return category + "科目變更"
    if Counter(a) == Counter(b):
        return category + "順序調整"
    return category + "組合調整"


def compare(previous, current):
    flags = []
    checks = [
        {part.strip() for part in row["check"].split(";") if part.strip()} for row in (previous, current)
    ]
    if checks[0] != checks[1]:
        flags.append("檢定標準變更")
    ratio_known = not any(r["incomplete"] for r in (previous, current))
    if ratio_known:
        a, b = previous["screening"], current["screening"]
        diff = order_change([i["subj"] for i in a], [i["subj"] for i in b], "倍率")
        if diff:
            flags.append(diff)
        if len(a) == len(b) and [i["mult"] for i in a] != [i["mult"] for i in b]:
            flags.append("篩選倍率調整")
    comparable = ratio_known and not flags
    over_known = previous["order_known"] and current["order_known"]
    if over_known:
        diff = order_change(previous["over_order"], current["over_order"], "超篩")
        if diff:
            flags.append(diff)
    return {"flags": flags, "ratio_known": ratio_known, "over_known": over_known, "comparable": comparable}


def annotate_years(years):
    for year, row in years.items():
        row["comparison"] = compare(years[year - 1], row) if year - 1 in years else None
        row["first_seen"] = year == min(years)
