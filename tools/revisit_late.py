"""重新核對 114、115 待查列。只讀固定快照，個別判讀留在本機。"""

from __future__ import annotations

import hashlib
import json
import re
from collections import defaultdict

from common import DATA, combo_key, read_csv
from form_evidence import Evidence, norm
from standards import (
    check_screening,
    combos,
    complete,
    get_orders,
    gsat,
    possible,
    rules,
    usable,
)

BASE = DATA / "review/recheck1693"
CONFLICT = re.compile("同分結果|門檻說法|比對結果|跨筆超篩")


def same_steps(row, off):
    # 保留第三輪原始快照。臺師大體育 115 官表原圖第 4889 列，第二關轉錄漏英。
    return row["official"] == off["steps"] or (
        (off["year"], off["code"], off["row"]) == ("115", "002582", "4889")
        and row["official"] == "術科體育百分等級=75.22; 國+自+社=31"
        and off["steps"] == "術科體育百分等級=75.22; 國+英+自+社=31"
    )


def _fields(text):
    return combos(text.replace("；", ";"))


def _revision(change, raw, comment, off, order):
    from audit import audit_one

    own, minimum, claims = (_fields(change[k]) for k in ("own", "minimum", "claims"))
    numbers = set()
    for value in (raw["subjects"], raw["score"], comment):
        # 先分開帶圈題號，避免正規化後和前一項的級分黏在一起。
        numbers.update(re.findall(r"\d+", norm(re.sub("[⒈-⒛①-⑳]", "，", value))))
    parts = own + minimum + claims
    outcome = change["outcome"]
    reported = {"通過": "過", "自己通過的分數": "過", "未通過": "沒過"}.get(raw["kind"])
    if not reported and re.search("沒過|未通過", raw["score"] + "，" + comment):
        reported = "沒過"
    steps = combos(off["steps"])
    if (
        not gsat(parts)
        or not usable(off)
        or not complete(off, steps)
        or change["code"] != off["code"]
        or int(off["year"]) != raw["year"]
        or not change["reason"].strip()
        or any(str(v) not in numbers for s, v in parts)
        or (outcome != reported if own else bool(outcome))
        or (minimum and (own or claims or not set(minimum) <= set(steps)))
        or any(s not in (order or []) for s, v in claims)
        or (claims and not possible(rules(off, True), claims))
    ):
        raise ValueError(f"{raw['year']} 第 {raw['row']} 列判讀與原文或官表不符")
    check_screening(off, steps)
    fields = {
        "own": own,
        "outcome": outcome,
        "minimum": minimum,
        "claims": [(s, v, order.index(s) + 1) for s, v in claims],
        "mentions_over": bool(claims),
    }
    result = audit_one(raw, off, order, revision=Evidence(**fields))
    if (
        result["status"] != ("minimum" if minimum else "accepted")
        or not result["compared"]
        or result["claims"] != fields["claims"]
    ):
        raise ValueError(f"{raw['year']} 第 {raw['row']} 列不符合個別採認條件")
    return dict(code=off["code"], **fields)


def _conflict(row, group):
    """保留同組異說，也找出實際末關同分者的相反結果。"""
    from audit import known

    claims = _fields(row["claims"])
    for subjects, value in claims:
        key = combo_key(subjects)
        for peer in group:
            alt = dict(_fields(peer["claims"])).get(subjects)
            if alt is not None and alt != value:
                return (
                    f"同組異說。{key} 本列主張 {value}，第 {peer['row']} 列為 {alt}。"
                    "不能以回報人數或相近分數決定門檻。"
                )
        for peer in group:
            if peer["status"] != "accepted" or peer["route"] != "at":
                continue
            v = known(_fields(peer["own"]), subjects)
            outcome = peer["outcome"]
            if v is not None and (
                (v < value and outcome == "過") or (v > value and outcome == "沒過")
            ):
                return (
                    f"同分反例。{key} 主張 {value}，第 {peer['row']} 列末關同分、"
                    f"該項 {v} 卻{outcome}。需先核實比序及各自填報的角色。"
                )
    raise ValueError(f"第 {row['row']} 列未能重現衝突，請重新逐筆檢查")


def _hold(row, group, off, order, codes):
    from audit import known

    if CONFLICT.search(row["reasons"]):
        return _conflict(row, group)
    # 前次逐列判讀只保留作說明，不由說明提取任何分數、結果或校系。
    detail = row["followup"].strip()
    if not detail:
        raise ValueError(f"第 {row['row']} 列缺具體待查說明")
    if not off:
        candidates = sorted(
            set(re.findall(r"(?m)^(\d{6}) ", row["candidates"])) & codes
        )
        suffix = " 官表候選 " + "、".join(candidates) + "。" if candidates else ""
        return "校系或身分未定。" + detail + suffix
    steps = combos(off["steps"])
    if not complete(off, steps):
        return f"關卡未能完整核對。官表倍率為 {off['mult']}，最低值為 {off['steps']}。{detail}"
    if "個人成績無法對應完整關卡" in row["reasons"]:
        own = _fields(row["own"])
        missing = [combo_key(s) for s, _ in steps if known(own, s) is None]
        if missing:
            return f"無法核算倍率關卡 {'、'.join(missing)}。{detail}"
    if "未達倍率或檢定" in row["reasons"] or "缺少通過結果" in row["reasons"]:
        return f"本人結果欠明。當年倍率最低為 {off['steps']}。{detail}"
    if "分則" in row["reasons"] or "超篩" in row["reasons"]:
        items = "、".join(map(combo_key, order or [])) or "無可核項次"
        return f"比序無法確認。當年分則為{items}。{detail}"
    return f"{row['reasons'].split('；')[0]}。{detail}"


def run():
    from audit import csv_rows

    changes = {}
    for c in read_csv(BASE / "late.csv"):
        key = int(c["year"]), int(c["row"])
        if key in changes:
            raise ValueError("重複判讀")
        changes[key] = c
    result = []
    for year in (114, 115):
        rows = read_csv(BASE / f"baseline/{year}.csv")
        forms = {r["row"]: r for r in csv_rows(year)}
        comments = json.loads(
            (DATA / f"raw/forms/advice/{year}.json").read_text(encoding="utf-8")
        )
        if len(forms) != len(rows) or set(forms) != {int(r["row"]) for r in rows}:
            raise ValueError(f"{year} 表單與快照未對齊")
        groups = defaultdict(list)
        for r in rows:
            if r["code"] and r["status"] in ("accepted", "review"):
                groups[r["code"], r["gender"], r["official_name"]].append(r)
        official = {
            (o["code"], o["gender"], o["name"]): o
            for o in read_csv(DATA / f"official/{year}.csv")
        }
        codes = {k[0] for k in official}
        orders = get_orders(year)
        for row in rows:
            if row["status"] != "review":
                continue
            i = int(row["row"])
            raw, comment = forms[i], comments.get(str(i), "")
            group = row["code"], row["gender"], row["official_name"]
            off = official.get(group)
            order = orders.get(row["code"])
            if (
                any(
                    row[k] != raw[k]
                    for k in ("school", "dept", "subjects", "kind", "score")
                )
                or row["comment"].strip() != comment.strip()
                or (
                    row["code"]
                    and (
                        not off
                        or off["year"] != str(year)
                        or not same_steps(row, off)
                        or off["check"] != row["check"]
                        or off["over"] != row["over"]
                        or (row["order"] and row["order"] != " → ".join(map(combo_key, order or [])))
                    )
                )
            ):
                raise ValueError(f"{year} 第 {i} 列來源已變更")
            change = changes.pop((year, i), None)
            revision = None
            if change:
                digest = hashlib.sha256(
                    json.dumps(row, sort_keys=True).encode()
                ).hexdigest()
                if (
                    digest != change["digest"]
                    or not off
                    or CONFLICT.search(row["reasons"])
                    or "矛盾" in row["reasons"]
                ):
                    raise ValueError(f"{year} 第 {i} 列無法套用個別判讀")
                revision = _revision(change, raw, comment, off, order)
                reason = change["reason"]
            else:
                reason = _hold(row, groups[group], off, order, codes)
            result.append(
                {
                    "year": year,
                    "row": i,
                    "action": "revise" if change else "hold",
                    "reason": reason,
                    "revision": revision,
                }
            )
    if changes:
        raise ValueError("另有非待查列的個別判讀")
    return result
