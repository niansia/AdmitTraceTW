"""把網路上公開分享的超篩級分補進校系頁，建站時才合併，不改動問卷彙整。

資料在 data/reports/web/over.csv，一列是一篇文章或留言講到的一個數字，只有年度、代碼、科目、級分、
說法類別與原文連結，不收帳號和個人成績。每次建站都重新對照當年官表與分則：

- 沒有超篩、倍率不全、缺比序、科目不在比序、同分者必然相同或超出可行範圍的，都不顯示。
- 和問卷回報不同，或不同文章說法不一時，也不顯示。之後補上比序或更正官表，會自動重新判斷。
- 通過的標為 web（網路分享），只供參考，不進試算，也不計入問卷筆數。
- 問卷已經有相同數字時不另列一項，只附上原文連結。

    python tools/web_reports.py    # 列出每一筆的結果
"""

from __future__ import annotations

import re
from collections import Counter, defaultdict
from functools import lru_cache

from changes import annotate_years
from common import DATA, SUBJECTS, combo_key, read_csv, sort_subjects
from standards import limits, possible, rules

FILE = DATA / "reports/web/over.csv"
HELD = DATA / "reports/web/held.csv"
ORDERS = FILE.with_name("orders.csv")
FIELDS = ["year", "code", "subjects", "value", "kind", "source"]
KINDS = {"本人", "留言", "整理文"}
# Threads 的短連結能直達單篇或單則留言，不必在資料檔中保存帳號。
SOURCE = re.compile(
    r"https://www\.(?:dcard\.tw/f/[a-z_]+/p/[0-9]+(?:/b/[0-9]+)?|threads\.com/t/[A-Za-z0-9_-]{11})"
)


def platform(source):
    if not SOURCE.fullmatch(source):
        raise ValueError("不是已核對格式的公開文章網址")
    return "Threads" if source.startswith("https://www.threads.com/") else "Dcard"


def platforms(stages):
    return "、".join(sorted({platform(link["source"]) for s in stages for link in s.get("web", [])}))


def load(path=FILE):
    """讀取並檢查欄位。格式有誤就停止建站，避免帶進帳號或個人成績。"""
    out, seen = [], set()
    for i, r in enumerate(read_csv(path) if path.exists() else [], 2):
        if list(r) != FIELDS:
            raise ValueError(f"{path.name} 欄位應為 {FIELDS}")
        subjects = r["subjects"].split("+")
        if (
            not re.fullmatch(r"\d{3}", r["year"])
            or not re.fullmatch(r"\d{6}", r["code"])
            or not set(subjects) <= set(SUBJECTS)
            or subjects != sort_subjects(set(subjects))
            or not re.fullmatch(r"\d{1,2}", r["value"])
            or r["kind"] not in KINDS
            or not SOURCE.fullmatch(r["source"])
        ):
            raise ValueError(f"{path.name} 第 {i} 列格式錯誤")
        key = tuple(r[k] for k in FIELDS if k != "kind")
        if key in seen:
            raise ValueError(f"{path.name} 第 {i} 列重複")
        seen.add(key)
        out.append({**r, "year": int(r["year"]), "value": int(r["value"])})
    return out


def article_orders(path=ORDERS):
    """只供公開文章補件。保留原問卷核對時使用的分則和判讀。"""
    out = {}
    for r in read_csv(path):
        year, code = int(r["year"]), r["code"]
        items = [s.split("+") for s in r["subjects"].split(";")]
        if (not re.fullmatch(r"\d{6}", code) or (year, code) in out
                or not r["name"] or int(r["quota"]) < 1
                or not r["source"].startswith("https://")
                or len(set(map(tuple, items))) != len(items)
                or any(not set(s) <= set(SUBJECTS) or sort_subjects(set(s)) != s for s in items)):
            raise ValueError(f"網路分享比序格式錯誤 {year} {code}")
        out[year, code] = (r, items)
    return out


def with_order(panel, evidence):
    if not evidence or panel["order_known"]:
        return panel
    row, items = evidence
    if (row["name"] != panel["name"] or int(row["quota"]) != panel["quota"]
            or any(s["stage"].startswith("over") for s in panel["stages"])):
        return panel
    fields = dict(order_known=True, over_order=items, order_url=row["source"])
    if row["guide"]:
        fields["order_guide"] = row["guide"]
    return panel | fields


@lru_cache(maxsize=None)
def _tied(year, steps, check):
    return tuple(rules({"year": year, "steps": steps, "check": check}, tie=True))


def held_items():
    """建置環境沒有原始問卷，只讀仍有矛盾的年度、系組和科目。"""
    items = set()
    for r in read_csv(HELD):
        subj = r["subjects"].split("+")
        if (list(r) != ["year", "code", "subjects"] or not re.fullmatch(r"\d{3}", r["year"])
                or not re.fullmatch(r"\d{6}", r["code"]) or not set(subj) <= set(SUBJECTS)
                or subj != sort_subjects(set(subj))):
            raise ValueError("待查門檻索引格式錯誤")
        items.add((int(r["year"]), r["code"], frozenset(subj)))
    return items


def judge(year, panel, rows, held=None):
    """同一系組同一年的說法。回傳 [(科目, 級分, 狀態, 該項的列)]，狀態是 new、same 或不採用的原因。"""
    claims = defaultdict(list)
    if held is None:
        held = held_items()
    for r in rows:
        claims[frozenset(r["subjects"].split("+"))].append(r)
    ratios = [s for s in panel["stages"] if s["stage"] == "ratio"]
    known = {frozenset(s["subj"]): s["value"] for s in panel["stages"] if s["stage"].startswith("over")}
    order = [frozenset(s) for s in panel["over_order"]]
    tied = ()
    if not panel["incomplete"] and ratios:
        tied = _tied(year, "; ".join(f"{combo_key(s['subj'])}={s['value']}" for s in ratios), panel["check"])
    bounds = panel.get("bounds") or {}
    out, fresh = [], {}
    for key, group in claims.items():
        values = {r["value"] for r in group}
        value = group[0]["value"]
        lo, hi = limits(tied, key) if tied else (0, 0)
        if panel["over"] is not True:
            why = "當年沒有超篩"
        elif not tied:
            why = "倍率不全"
        elif not panel["order_known"]:
            why = "缺當年比序"
        elif key not in order:
            why = "科目不在當年比序"
        elif (year, panel["code"], key) in held:
            why = "問卷同項仍有相反證據"
        elif len(values) > 1:
            why = "不同文章說法不一"
        elif key in known:
            why = "same" if known[key] == value else f"和問卷回報的 {known[key]} 不同"
        elif lo == hi:
            why = "同分者這一項都一樣，等於重述倍率" if value == lo else f"同分者這一項都是 {lo}"
        elif not lo <= value <= hi:
            why = f"超出可行範圍 {lo}–{hi}"
        elif bounds and frozenset(bounds["subj"]) == key and (
            (bounds["fail_max"] is not None and bounds["fail_max"] > value)
            or (bounds["pass_min"] is not None and bounds["pass_min"] < value)
        ):
            why = "和問卷的同分結果矛盾"
        else:
            why = "new"
            fresh[key] = value
        out.append([key, value, why, group])
    # 各項門檻必須能由同一組成績達成，否則至少有一項是錯的，新的全部不採用。
    if fresh and not possible(tied, (known | fresh).items()):
        for item in out:
            if item[2] == "new":
                item[2] = "和其他超篩項目無法同時成立"
    return out


def merge(model, rows=None):
    """併入 build_model() 的結果，回傳每一筆的判斷。"""
    rows = load() if rows is None else rows
    held = held_items()
    orders = article_orders()
    pending = defaultdict(list)
    for r in rows:
        pending[r["year"], r["code"]].append(r)
    panels = defaultdict(list)
    for dept in model["depts"].values():
        for year, panel in dept["years"].items():
            if (year, panel["code"]) in pending:
                panels[year, panel["code"]].append((dept, panel))
    results = []
    for (year, code), group in pending.items():
        found = panels[year, code]
        if len(found) != 1:  # 男女或主修分列時，文章沒寫清楚是哪一列
            why = "查無當年系組" if not found else "同一代碼有多列"
            results += [(year, code, "", r["subjects"], r["value"], why, 1) for r in group]
            continue
        dept, panel = found[0]
        candidate = with_order(panel, orders.get((year, code)))
        decisions = judge(year, candidate, group, held)
        if candidate is not panel and any(item[2] == "new" for item in decisions):
            panel.update(candidate)
            annotate_years(dept["years"])
        for key, value, why, sources in decisions:
            links = [{"kind": r["kind"], "source": r["source"]} for r in sources]
            if why == "same":
                stage = next(s for s in panel["stages"] if s["stage"].startswith("over") and set(s["subj"]) == key)
                stage["web"] = links
            elif why == "new":
                step = [frozenset(s) for s in panel["over_order"]].index(key) + 1
                panel["stages"].append({
                    "stage": f"over{step}", "step": step, "subj": sort_subjects(key), "value": value,
                    "mult": None, "n": len(links), "agree": None, "label": "web", "web": links,
                })
                head = [s for s in panel["stages"] if not s["stage"].startswith("over")]
                over = [s for s in panel["stages"] if s["stage"].startswith("over")]
                panel["stages"] = head + sorted(over, key=lambda s: (s["step"] is None, s["step"] or 0))
            name = dept["school"] + dept["name"]
            results.append((year, code, name, combo_key(sort_subjects(key)), value, why, len(links)))
    return results


def main():
    from aggregate import build_model

    results = merge(build_model())
    for year, code, name, subjects, value, why, n in sorted(results, key=lambda r: (-r[0], r[5], r[1])):
        print(year, code, name, subjects, value, {"new": "新增", "same": "和問卷相同"}.get(why, "不顯示：" + why), f"{n} 篇")
    counts = Counter({"new": "新增", "same": "和問卷相同"}.get(r[5], "不顯示") for r in results)
    print("、".join(f"{k} {v} 項" for k, v in counts.items()))


if __name__ == "__main__":
    main()
