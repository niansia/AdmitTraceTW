"""把逐筆回報（data/clean）和校系分則（data/departments）彙整成網站要用的資料模型。

只輸出彙整值：
- 每個關卡的門檻取回報的「眾數」，附上 n 與一致率。
- 通過／未通過者的級分分布只在 n ≥ MIN_N 時輸出。
- 可信度：已確認（n ≥ 3 且一致率 ≥ 60%）／待確認／資料不足。

沒有真實資料（data/clean 是空的）時自動改用 data/demo，並標記 demo=True。
"""
from __future__ import annotations

import statistics
from collections import Counter, defaultdict

from common import (
    CONFIRM_AGREE, CONFIRM_N, DATA, GROUP_SLUG, MIN_N, combo_key, parse_combo,
    parse_facts, parse_order, parse_scores_field, parse_screening, read_csv,
    sort_subjects, subject_sum,
)

USABLE_STATUS = {"ok", "approved"}


def pick_source():
    real = sorted((DATA / "clean").glob("*.csv"))
    if real:
        return DATA / "clean", DATA / "departments", False
    return DATA / "demo" / "clean", DATA / "demo" / "departments", True


def load_departments(dept_dir):
    """{code: {year: row}}"""
    out = defaultdict(dict)
    for path in sorted(dept_dir.glob("*.csv")):
        for row in read_csv(path):
            year = int(row["year"])
            out[row["code"]][year] = {
                "school": row["school"].strip(),
                "name": row["name"].strip(),
                "group": (row.get("group") or "").strip(),
                "subjects": sort_subjects((row.get("subjects") or "").split()),
                "screening": parse_screening(row.get("screening", "")),
                "over_order": parse_order(row.get("over_order", "")),
                "quota": int(row["quota"]) if (row.get("quota") or "").isdigit() else None,
            }
    return out


def label_for(n, agree):
    if n >= CONFIRM_N and agree >= CONFIRM_AGREE:
        return "confirmed"
    if n >= 1:
        return "pending"
    return "none"


def summarize_values(values):
    """眾數、n、一致率。眾數同票時取最接近中位數的值。"""
    n = len(values)
    if not n:
        return {"value": None, "n": 0, "agree": 0.0, "label": "none", "counts": {}}
    counts = Counter(values)
    top = max(counts.values())
    tied = [v for v, c in counts.items() if c == top]
    med = statistics.median(values)
    value = min(tied, key=lambda v: (abs(v - med), -v))
    agree = top / n
    return {
        "value": value, "n": n, "agree": round(agree, 2),
        "label": label_for(n, agree) if len(tied) == 1 else "pending",
        "counts": {str(k): v for k, v in sorted(counts.items())},
    }


def quartiles(values):
    vs = sorted(values)
    if len(vs) < 2:
        return None
    q = statistics.quantiles(vs, n=4, method="inclusive")
    return {"min": vs[0], "q1": q[0], "med": statistics.median(vs), "q3": q[2], "max": vs[-1]}


def resolve_stage(fact, info):
    """回報沒寫是哪一關（例如「數要14」）或只寫「超篩」時，用校系分則的科目組合推回。"""
    stage, subj = fact["stage"], fact["subj"]
    if stage not in (None, "over"):
        return stage
    if not subj:
        return "over1" if stage == "over" else "min"
    key = combo_key(subj)
    order = [combo_key(o) for o in (info["over_order"] if info else [])]
    if key in order:
        return f"over{order.index(key) + 1}"
    if stage == "over":
        return "over1"
    steps = [combo_key(s["subj"]) for s in (info["screening"] if info else [])]
    if key in steps:
        return "ratio"
    if info and key == combo_key(info["subjects"]):
        return "min"
    return "ratio"


def resolve_subj(fact, info):
    """回報沒寫科目（?）時，依關卡推回組合。"""
    if fact["subj"]:
        return fact["subj"]
    stage = fact["stage"]
    subjects = info["subjects"] if info else None
    order = info["over_order"] if info else []
    steps = info["screening"] if info else []
    if stage in ("over1", "over") and order:
        return order[0]
    if stage == "over2" and len(order) > 1:
        return order[1]
    if stage == "over3" and len(order) > 2:
        return order[2]
    if stage == "ratio" and steps:
        return steps[-1]["subj"]
    return subjects or None


def build_year(info, reports):
    """一個校系一年的彙整。info 可能是 None（分則表裡找不到的校系）。"""
    cut_values = defaultdict(list)       # (stage, combo_key) → [values]
    cut_subj = {}
    selfs = []                          # (scores, sums, passed)
    for r in reports:
        for f in r["cutoffs"]:
            stage = resolve_stage(f, info)
            subj = resolve_subj({**f, "stage": stage}, info)
            if not subj:
                continue
            key = (stage, combo_key(subj))
            cut_values[key].append(f["value"])
            cut_subj[key] = subj
        if r["passed"] is not None and (r["scores"] or r["sums"]):
            selfs.append(r)

    stages = []
    used = set()
    for i, step in enumerate(info["screening"] if info else []):
        key = ("ratio", combo_key(step["subj"]))
        used.add(key)
        stages.append({"stage": "ratio", "step": i + 1, "subj": step["subj"], "mult": step["mult"],
                       **summarize_values(cut_values.get(key, []))})
    extra_ratio = sorted((k for k in cut_values if k[0] == "ratio" and k not in used),
                         key=lambda k: len(cut_subj[k]))
    for key in extra_ratio:
        stages.append({"stage": "ratio", "step": None, "subj": cut_subj[key], "mult": None,
                       **summarize_values(cut_values[key])})
    for st in ("over1", "over2", "over3", "min"):
        keys = sorted((k for k in cut_values if k[0] == st), key=lambda k: -len(cut_values[k]))
        for key in keys[:1]:  # 同一關卡只留回報最多的組合
            stages.append({"stage": st, "step": None, "subj": cut_subj[key], "mult": None,
                           **summarize_values(cut_values[key])})

    known = [s for s in stages if s["value"] is not None]
    headline = (next((s for s in known if s["stage"].startswith("over")), None)
                or next((s for s in reversed(known) if s["stage"] == "ratio"), None)
                or next((s for s in known if s["stage"] == "min"), None))

    # 分布：用採計科目總和
    dist = None
    subjects = info["subjects"] if info else None
    if subjects:
        passed, failed = [], []
        for r in selfs:
            total = subject_sum(r["scores"], subjects)
            if total is None:
                total = next((s["value"] for s in r["sums"] if s["subj"] and combo_key(s["subj"]) == combo_key(subjects)), None)
            if total is None:
                continue
            (passed if r["passed"] else failed).append(total)
        n = len(passed) + len(failed)
        dist = {"subj": subjects, "n": n}
        if n >= MIN_N:
            dist["pass"] = {str(k): v for k, v in sorted(Counter(passed).items())}
            dist["fail"] = {str(k): v for k, v in sorted(Counter(failed).items())}
            if len(passed) >= MIN_N:
                dist["pass_summary"] = quartiles(passed)
    return {
        "n_reports": len(reports),
        "n_self": len(selfs),
        "stages": stages,
        "headline": headline,
        "dist": dist,
    }


def load_reports(clean_dir):
    """{(code, year): [report]}，只取可用狀態。"""
    out = defaultdict(list)
    skipped = Counter()
    raw_names = {}
    for path in sorted(clean_dir.glob("*.csv")):
        for row in read_csv(path):
            status = (row.get("status") or "").strip()
            if status not in USABLE_STATUS:
                skipped[status or "(空白)"] += 1
                continue
            code = (row.get("dept_code") or "").strip()
            if not code:
                skipped["沒有校系代碼"] += 1
                continue
            year = int(row["year"])
            p = (row.get("passed") or "").strip()
            sums = []
            for f in parse_facts(row.get("sums", "")):
                sums.append(f)
            out[(code, year)].append({
                "passed": None if p == "" else p == "1",
                "scores": parse_scores_field(row.get("scores", "")),
                "sums": sums,
                "cutoffs": parse_facts(row.get("cutoffs", "")),
            })
            raw_names.setdefault(code, (row.get("school", "").strip(), row.get("dept_raw", "").strip()))
    return out, skipped, raw_names


def build_model():
    from catalog import PUBLIC, build_catalog
    if any(PUBLIC.glob("[0-9][0-9][0-9].json")):
        return build_catalog(make_trend)
    clean_dir, dept_dir, demo = pick_source()
    depts = load_departments(dept_dir)
    reports, skipped, raw_names = load_reports(clean_dir)

    years = sorted({y for (_, y) in reports} | {y for d in depts.values() for y in d})
    codes = sorted(set(depts) | {c for (c, _) in reports})
    model_depts = {}
    for code in codes:
        infos = depts.get(code, {})
        latest_info = infos[max(infos)] if infos else None
        school, name = (latest_info["school"], latest_info["name"]) if latest_info else raw_names.get(code, ("", code))
        group = latest_info["group"] if latest_info else ""
        per_year = {}
        for year in years:
            rs = reports.get((code, year), [])
            info = infos.get(year)
            if not rs and not info:
                continue
            y = build_year(info, rs)
            y["subjects"] = info["subjects"] if info else None
            y["screening"] = info["screening"] if info else []
            y["over_order"] = info["over_order"] if info else []
            y["quota"] = info["quota"] if info else None
            per_year[year] = y
        total = sum(y["n_reports"] for y in per_year.values())
        model_depts[code] = {
            "code": code, "school": school, "school_code": code[:3], "name": name,
            "group": group, "group_slug": GROUP_SLUG.get(group, ""),
            "years": per_year, "n_reports": total,
            "trend": make_trend(per_year),
        }

    n_reports = sum(d["n_reports"] for d in model_depts.values())
    return {
        "demo": demo,
        "years": years,
        "depts": model_depts,
        "n_reports": n_reports,
        "skipped": dict(skipped),
        "min_n": MIN_N,
    }


def make_trend(per_year):
    """依「代表門檻」的組合分組，最多 3 條，年數最多的排第一。"""
    series = defaultdict(list)
    for year, y in sorted(per_year.items()):
        h = y["headline"]
        if not h:
            continue
        family = "over" if h["stage"].startswith("over") else h["stage"]
        series[(family, combo_key(h["subj"]))].append({
            "year": year, "value": h["value"], "n": h["n"], "agree": h["agree"],
            "break_before": "comparison" in y and not (y["comparison"] or {}).get("comparable"),
            "label": h["label"], "stage": h["stage"], "subj": h["subj"],
        })
    ordered = sorted(series.items(), key=lambda kv: (-len(kv[1]), -kv[1][-1]["year"]))
    return [{"family": fam, "subj": parse_combo(key), "points": pts} for (fam, key), pts in ordered[:3]]


if __name__ == "__main__":
    m = build_model()
    print(f"{'示範' if m['demo'] else '真實'}資料：{len(m['depts'])} 個校系、{m['n_reports']} 筆回報、年度 {m['years']}")
    if m["skipped"]:
        print("未納入：", m["skipped"])
    d = m["depts"]["001012"]
    import json
    print(json.dumps(d["years"][115], ensure_ascii=False, indent=1)[:2500])
    print(json.dumps(d["trend"], ensure_ascii=False))
