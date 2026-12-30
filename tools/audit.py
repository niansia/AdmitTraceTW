"""五年表單逐列核對。原文、判讀與複核佇列留在本機，建站只讀彙整結果。"""

from __future__ import annotations

import csv
import hashlib
import json
import re
import sys
from collections import Counter, defaultdict

from common import DATA, MIN_N, SUBJECTS, combo_key, read_csv, sort_subjects, write_csv
from dept_match import DeptMatcher
from form_evidence import norm, prior_reviews, read_evidence, reviewed, signature
from second_pass import Batch
import fourth_pass
import fifth_pass
import sixth_pass
from standards import (
    EXTRAS,
    combos,
    complete,
    get_orders,
    gsat,
    limits,
    possible,
    report_key,
    rules,
    source_url,
    supplements,
    usable,
)

PUBLIC = DATA / "reports/published"
PRIVATE = DATA / "review/audit"
YEARS = range(111, 116)


def fingerprint(year):
    h = hashlib.sha256()
    for key in (
        f"official/{year}.csv",
        f"official/over_order/{year}.csv",
        *(f"official/over_order/{name}.csv" for name in EXTRAS),
        "mappings/dept_aliases.csv",
    ):
        path = DATA / key
        if path.exists():
            h.update(path.read_bytes().replace(b"\r\n", b"\n"))
    # 網站與 CI 只需要逐筆判讀的摘要，不散布原始判讀和個人成績。
    path = DATA / f"reports/judge/{year}.csv"
    digest = DATA / f"reports/published/judge-{year}.sha256"
    if path.exists():
        h.update(hashlib.sha256(path.read_bytes().replace(b"\r\n", b"\n")).digest())
    elif digest.exists():
        h.update(bytes.fromhex(digest.read_text(encoding="ascii").strip()))
    return h.hexdigest()


def csv_rows(year):
    """支援原表另存 CSV 或僅含五個資料欄的本機快照。"""
    p = DATA / f"raw/forms/{year}.csv"
    if not p.exists():
        p = DATA / f"raw/{year}.csv"
    with p.open(encoding="utf-8-sig", newline="") as f:
        stream = csv.reader(f)
        head = next(stream)
        canonical = ["school", "dept", "subjects", "kind", "score"]
        if all(k in head for k in canonical):
            pos = [head.index(k) for k in canonical]
        else:
            patterns = [
                r"^(?:申請的)?(?:學校(?!類別|排序)|大學名稱|校名)",
                "科系|^系組|^系名",
                "採計科目|超篩項目|超篩科目順序",
                "哪一種|通過還是未通過",
                "成績|超篩數據|未通過超篩級分",
            ]
            pos = []
            for k, regex in zip(canonical, patterns):
                hits = [i for i, s in enumerate(head) if re.search(regex, s.strip()) and i not in pos]
                if not hits and k == "kind" and year <= 113:
                    pos.append(-1)
                elif len(hits) == 1:
                    pos.append(hits[0])
                else:
                    raise ValueError(f"{year} 無法辨識 {k} 欄")
        for i, row in enumerate(stream, 2):
            if not any(row):
                continue
            if "year" in head and int(row[head.index("year")]) != year:
                raise ValueError("資料年度不一致")
            rid = int(row[head.index("row")]) if "row" in head else i
            rec = {k: row[j].strip() if 0 <= j < len(row) else "" for k, j in zip(canonical, pos)}
            if not any(rec.values()):
                continue
            if (
                year == 113
                and rec["school"] in ("以下為醫學大學", "以下為國立及市立大學", "以下為私立大學")
                and not rec["dept"]
                and not rec["score"]
            ):
                continue
            yield dict(rec, row=rid, year=year)


def known(own, sub):
    vals = dict(own)
    if sub in vals:
        return vals[sub]
    singles = {next(iter(s)): v for s, v in own if len(s) == 1}
    if sub <= singles.keys():
        return sum(singles[k] for k in sub)
    for key, total in own:
        if sub ^ key <= singles.keys():
            return total + sum(singles[k] for k in sub - key) - sum(singles[k] for k in key - sub)
    return None


def audit_one(r, off, order=None, prior=None, revision=None):
    row = {
        "compared": False,
        "own": [],
        "claims": [],
        "outcome": "",
        "detail": [],
        "reasons": [],
        "bounds": [],
        "route": "",
        "dist": None,
        "limits": [],
        "status": "review",
    }

    def finish(*reasons, reject=False):
        row["reasons"] = list(dict.fromkeys(reasons))
        row["status"] = "excluded" if reject else "review" if reasons else "accepted"
        return row

    if not usable(off):
        return finish("官表列尚待核對")
    row["official"] = off["steps"]
    row["check"] = off["check"]
    row["over"] = off["over"]
    row["official_name"] = off["name"]
    row["gender"] = off["gender"]
    row["image"] = off.get("source", "")
    row["top"] = off.get("row", "")
    steps = combos(off["steps"])
    if revision is not None:
        prior = None
    e = revision or (reviewed(prior, order or []) if prior else read_evidence(r, steps, order or []))
    if prior and not e.own and not e.claims:
        # 保留既有判讀的角色與結論，另外核對原文中能辨識的倍率數字。
        raw = read_evidence(r, steps, order or [])
        e.minimum.extend(raw.minimum)
        e.minimum.extend(item for item in raw.own if item in steps)
        e.minimum.extend((s, n) for s, n, _ in raw.claims if (s, n) in steps)
    row.update(own=e.own, outcome=e.outcome, claims=e.claims)
    row["original_claims"] = e.claims
    issues, reject = e.issues, e.rejected
    if prior and e.claims:
        stated_values = set(re.findall(r"\d+", norm(r["subjects"] + "，" + r["score"])))
        if any(str(n) not in stated_values for _, n, _ in e.claims):
            issues.append("舊判讀含推算或另欄數字，待核原文")
    if not complete(off, steps):
        issues.append("倍率不完整或含特殊項目")
    if not all(s and s <= set(SUBJECTS) for s, n in e.own):
        issues.append("本人科目不明")
        e.own = [(s, n) for s, n in e.own if s and s <= set(SUBJECTS)]
    for s, n in steps:
        if not s <= set(SUBJECTS):
            continue
        v = known(e.own, s)
        row["detail"].append(f"{combo_key(s)} {v if v is not None else '？'}/{n}")
        if v is not None:
            row["compared"] = True
    if (e.claims or e.mentions_over) and off["over"] == "0":
        row["compared"] = True
        if e.claims:
            reject.append("官表無超篩")
        else:
            issues.append("官表無超篩，回報提及超篩")
    if not gsat(steps):
        return finish(*reject, *issues, "非純學測倍率或無倍率", reject=bool(reject))
    last, floor = steps[-1]
    options = rules(off)
    tied = tuple(rules(off, True))
    if not possible(options) or (off["over"] == "1" and not possible(tied)):
        return finish("官表條件不相容，待核原圖")
    if off["over"] == "1" and order == []:
        issues.append("官表有超篩但分則無比序，待核原圖")
    if off["over"] == "0" and (e.claims or e.pair):
        row["compared"] = True
        return finish("官表無超篩", *reject, *issues, reject=True)
    if e.pair:
        s, low, high = e.pair
        row["compared"] = True
        lo, hi = limits(tied, s)
        row["limits"].append(f"{combo_key(s)} 未過 {low}／通過 {high}（同分可行 {lo}～{hi}）")
        if high < lo or high > hi:
            return finish("區間與官方超篩條件不符", reject=True)
        return finish(*issues, "未過／通過區間，非直接門檻")
    if e.own and not possible([()], e.own):
        issues.append("本人單科與總和不相容，可能混填門檻")
    for s, n in e.minimum:
        if (s, n) in steps:
            row["compared"] = True
            row["detail"].append(f"{combo_key(s)}={n} 符合倍率最低")
        elif any(s == key for key, _ in steps):
            row["compared"] = True
            issues.append("所填最低級分與倍率不符")
        else:
            if s and s <= set(SUBJECTS) and any(s & key for key, _ in steps):
                lo, hi = limits(tuple(options), s)
                if lo > 0:
                    row["compared"] = True
                    row["detail"].append(
                        f"所填最低 {combo_key(s)}={n}（通過倍率可行 {lo}～{hi}，非同一組合）"
                    )
            issues.append("最低級分組合不明")
    if e.own:
        # 只有多科合計時也能核對上下限，但不能反推某一科必然達標。
        relevant = set().union(*(s for s, n in steps))
        given = set().union(*(s for s, n in e.own))
        if relevant & {"數A", "數B"} and given & {"數A", "數B"} and not relevant & given & {"數A", "數B"}:
            issues.append("數學組別與官表不同")
        if not any(s <= given for s, n in steps) and not relevant <= given and not e.claims:
            issues.append("個人成績無法對應完整關卡")
        for s, n in e.own:
            if not s & relevant or any(s == k for k, _ in steps):
                continue
            lo, hi = limits(tuple(options), s)
            if lo > 0:
                row["compared"] = True
                row["detail"].append(f"{combo_key(s)}={n}（可行 {lo}～{hi}）")
        if not possible([()], e.own):
            row["route"] = "?"
        elif not possible(options, e.own):
            row.update(route="below", compared=True)
            if e.outcome == "過":
                (issues if issues else reject).append("自稱通過但低於檢定或倍率")
            elif e.outcome == "沒過":
                row["detail"].append("未達倍率或檢定，非同分超篩")
            else:
                issues.append("未達倍率或檢定，結果不明")
        else:
            v = known(e.own, last)
            if v is not None:
                row["route"] = "at" if v == floor else "above"
            elif (
                prior
                and prior["route"] == "at"
                and possible(tied, e.own)
                or e.outcome == "過"
                and not possible([rule + ((last, floor + 1, 15 * len(last)),) for rule in options], e.own)
            ):
                row["route"] = "at"
            if (row["route"] == "above" or off["over"] == "0") and e.outcome == "沒過":
                issues.append("未通過原因待查")
            if prior and prior["route"] == "at" and not possible(tied, e.own):
                issues.append("人工同分與官表矛盾")
        if e.outcome:
            subjects = frozenset().union(*(s for s, n in steps))
            total = known(e.own, subjects)
            if total is not None and set().union(*(s for s, n in e.own)) >= subjects:
                row["dist"] = (subjects, total)
                row["compared"] = True
            if row["route"] == "at" and off["over"] == "1" and possible(tied, e.own):
                for s in order or []:
                    if s == last or len(set(limits(tied, s))) == 1:
                        continue
                    n = known(e.own, s)
                    if n is not None:
                        row["bounds"].append((s, n))
                    break
                if order is None:
                    for s, n in dict(e.own).items():
                        if s > last and len(s) > 1:
                            row["bounds"].append((s, n))
                row["compared"] = True
        elif not e.claims:
            issues.append("缺少通過結果")
    if e.claims and row["route"] in ("below", "above") and not prior:
        issues.append("本人未進同分超篩，超篩說法待查")
    good_claims = []
    for s, n, k in e.claims:
        if not s or not s <= set(SUBJECTS):
            issues.append("超篩科目不明")
            continue
        if order is not None and s not in order:
            issues.append("分則沒有該超篩項")
        lo, hi = limits(tied, s)
        row["limits"].append(f"{combo_key(s)}={n}（同分可行 {lo}～{hi}）")
        row["compared"] = True
        if n < lo:
            reject.append("超篩低於可行下限")
        elif n > hi:
            reject.append("超篩超出可行上限")
        elif not possible(tied, [(s, n)]):
            reject.append("無相容的整數級分組合")
        elif lo == hi:
            row["detail"].append("同分固定值，不能區分超篩")
        elif not set().union(*(x for x, _ in steps)) & s and not order:
            issues.append("超篩科目無交集，待核分則")
        elif not order and (s, n) in steps:
            issues.append("與倍率最低相同，待核分則")
        else:
            good_claims.append((s, n, k))
    if len(e.claims) > 1 and not possible(tied, [(s, n) for s, n, k in e.claims if s <= set(SUBJECTS)]):
        reject.append("多項超篩數值不相容")
    row["claims"] = list(dict.fromkeys(good_claims))
    if not (row["claims"] or (e.own and e.outcome and row["compared"])) and not reject:
        if (
            not issues
            and e.minimum
            and not e.own
            and not e.claims
            and all(item in steps for item in e.minimum)
        ):
            row.update(status="minimum", reasons=["僅重述倍率最低級分"], outcome="")
            return row
        else:
            issues.append("僅倍率或資料不足")
    if not e.own:
        row["outcome"] = ""
    return finish(*reject, *issues, reject=bool(reject))


def reconcile(rows, order, off):
    """同系同年，直接聲稱門檻與同分者的上下界分開。矛盾留待複核。"""
    groups = defaultdict(list)
    for r in rows:
        if r["status"] == "accepted":
            for s, n, k in r["claims"]:
                groups[s].append((r, n, k))
    conflicts = defaultdict(set)
    for s, claims in groups.items():
        vals = {v for _, v, _ in claims}
        # 待查不能支持門檻，但同組合的相反說法必須先解決。
        for r in rows:
            held = r["claims"] if r["status"] == "review" else r.get("disputed", ())
            if any(subject == s and value not in vals for subject, value, _ in held):
                conflicts[s].add("待查回報另有門檻說法")
        if len(vals) > 1:
            conflicts[s].add("同系門檻說法不一")
        else:
            for r in rows:
                if r["status"] != "accepted":
                    continue
                v = dict(r["bounds"]).get(s)
                if r["route"] == "at" and order is None:
                    v = known(r["own"], s)
                if v is not None and (
                    (r["outcome"] == "過" and v < min(vals)) or (r["outcome"] == "沒過" and v > max(vals))
                ):
                    conflicts[s].add("同分結果與門檻矛盾")
    # 同系多個項次即使來自不同填表人，合在一起也必須可行。
    agreed = [(s, claims[0][1]) for s, claims in groups.items() if not conflicts[s]]
    if len(agreed) > 1 and not possible(rules(off, True), agreed):
        for s, _ in agreed:
            conflicts[s].add("跨筆超篩組合不相容")
    if order and agreed:
        thresholds = dict(agreed)
        for r in rows:
            if r["status"] != "accepted" or r["route"] != "at" or not r["outcome"]:
                continue
            for s in order:
                lo, hi = limits(tuple(rules(off, True)), s)
                if lo == hi:
                    continue
                v = known(r["own"], s)
                if v is None or s not in thresholds:
                    break
                if v != thresholds[s]:
                    if (v > thresholds[s]) != (r["outcome"] == "過"):
                        conflicts[s].add("同分者依序比對結果矛盾")
                    break
    for s, claims in groups.items():
        for r, _, _ in claims:
            if conflicts[s]:
                r.update(status="review", reasons=sorted(set(r["reasons"]) | conflicts[s]))

    approved = [r for r in rows if r["status"] == "accepted"]
    stages = []
    for s, claims in groups.items():
        counts = Counter(v for r, v, k in claims if r["status"] == "accepted")
        if len(counts) != 1:
            continue
        v, n = next(iter(counts.items()))
        k = claims[0][2]
        # 單筆和兩筆僅列出可由同年分則確認的項次。這些資料不參與試算。
        if n < MIN_N and (not order or not 1 <= k <= len(order) or order[k - 1] != s):
            continue
        stages.append(
            {
                "stage": f"over{k}" if k else "over",
                "step": k or None,
                "subj": sort_subjects(s),
                "value": v,
                "n": n,
                "agree": 1.0 if n > 1 else None,
                "label": ("single" if n == 1 else "double")
                if n < MIN_N
                else ("confirmed" if k else "reported"),
                "mult": None,
            }
        )
    stages.sort(key=lambda st: (st["step"] or 0, combo_key(st["subj"])))
    bounds = None
    by_subject = defaultdict(lambda: defaultdict(list))
    dist = defaultdict(Counter)
    for r in approved:
        outcome = "pass" if r["outcome"] == "過" else "fail"
        for key, n in r["bounds"]:
            by_subject[key][outcome].append(n)
        if r["dist"]:
            dist[outcome][r["dist"][1]] += 1
    for s, by in sorted(by_subject.items(), key=lambda x: -sum(map(len, x[1].values()))):
        hi = min(by["pass"]) if len(by["pass"]) >= MIN_N else None
        lo = max(by["fail"]) if len(by["fail"]) >= MIN_N else None
        if hi is not None or lo is not None:
            if by["pass"] and by["fail"] and max(by["fail"]) > min(by["pass"]):
                continue
            bounds = {
                "subj": sort_subjects(s),
                "ordered": bool(order),
                "pass_min": hi,
                "fail_max": lo,
                "n": sum(len(side) for side in by.values() if len(side) >= MIN_N),
            }
            break
    dist = {k: dict(sorted(v.items())) for k, v in dist.items() if sum(v.values()) >= MIN_N}
    if dist:
        subjects = next(r["dist"][0] for r in approved if r["dist"])
        dist = dict(dist, subj=sort_subjects(subjects), n=sum(sum(v.values()) for v in dist.values()))
    return {
        "stages": stages,
        "bounds": bounds,
        "dist": dist or None,
        "n_reports": len(approved),
        "n_self": sum(bool(r["outcome"] and r["own"]) for r in approved),
    }


def evidence_index(year, grouped, references, public, urls):
    """本機用。列出能成立的直接說法及其來源列，保留未滿三筆的核對線索。"""
    entries = []
    for rid, rows in sorted(grouped.items()):
        off = references[rid]
        evidence = defaultdict(set)
        for row in rows:
            if row["status"] == "accepted":
                for subjects, value, step in row["claims"]:
                    evidence[combo_key(subjects), value, step].add(row["row"])
        published = {
            (combo_key(s["subj"]), s["value"], s["step"] or 0): s["n"]
            for s in public.get(rid, {}).get("stages", [])
        }
        for key, ids in sorted(evidence.items()):
            subjects, value, step = key
            if (len(ids) >= MIN_N or bool(step)) != (key in published) or published.get(key, len(ids)) != len(
                ids
            ):
                raise ValueError(f"{year} {rid} 公開門檻與獨立來源列數不一致")
            entries.append(
                {
                    "學年度": year,
                    "校系代碼": off["code"],
                    "學校": off["school"],
                    "系組": off["name"],
                    "分列": off["gender"],
                    "超篩項次": step or "待核",
                    "科目": subjects,
                    "回報值": value,
                    "一致筆數": len(ids),
                    "狀態": (
                        "單筆參考"
                        if len(ids) == 1
                        else "兩筆一致"
                        if len(ids) == 2
                        else "比序已核"
                        if step
                        else "比序待核"
                    )
                    if key in published
                    else "缺同年分則，暫不公開",
                    "原表列號": "、".join(map(str, sorted(ids))),
                    "倍率最低": off["steps"],
                    "甄選會": source_url(year, off["school_code"]),
                    "分則": urls.get(off["code"], ""),
                }
            )
    return entries


def audit_year(year):
    source = DATA / f"official/{year}.csv"
    off = read_csv(source)
    if not off:
        raise ValueError(f"缺少 {year} 甄選會資料")
    official = defaultdict(list)
    for o in off:
        if int(o["year"]) != year:
            raise ValueError("官表年度不一致")
        official[o["code"]].append(o)
    matcher = DeptMatcher(year, off)
    orders = get_orders(year)
    urls = {r["code"]: r["source"] for r in supplements(year)}
    batch = Batch(DATA, year)
    decisions = fourth_pass.decisions(DATA, year)
    more = fourth_pass.decisions(DATA, year, "recheck1563")
    if decisions.keys() & more.keys():
        raise ValueError("同列有兩次指定判讀")
    decisions.update(more)
    review = sixth_pass.Review(DATA, year, fingerprint(year))
    advice = []
    prior = prior_reviews(year)
    rows, grouped, references = [], defaultdict(list), {}
    for r in csv_rows(year):
        advice_key = ""
        manual = prior[signature(r)].popleft() if prior.get(signature(r)) else None
        code, why = matcher.match(r["school"], r["dept"], r["subjects"], r["score"])
        if manual and code and code != manual["code"] and why == "回報另欄明示組別":
            manual = None
        if manual and manual["code"]:
            code, why = manual["code"], "原有人工對照"
        correction = batch.corrections.get(r["row"], {})
        if correction.get("action") == "remap":
            code = correction["code"]
            if not code.startswith(matcher.school_id(r["school"]) or "unknown") or code not in official:
                raise ValueError(f"{year} 更正組別非同校當年度代碼")
            why, manual = "原回報另欄明示更正組別", None
        candidates = official.get(code, [])
        sid = matcher.school_id(r["school"])
        if manual and code and (not sid or any(not c.startswith(sid) for c in code.split("|"))):
            candidates = []
            why = "人工代碼與當年校名不符"
        if len(candidates) > 1:
            gender = matcher.match_gender(r["dept"])
            if gender:
                candidates = [o for o in candidates if o["gender"] == gender]
            else:
                candidates = [
                    o for o in candidates if o["gender"] == "無" and norm(o["name"]) == norm(r["dept"])
                ]
        if not code or len(candidates) != 1:
            targets = code.split("|") if code else matcher.alternatives(r["school"], r["dept"])
            alternatives = []
            for option in targets:
                for o in official.get(option, []):
                    if not sid or o["school_code"] != sid:
                        continue
                    trial = audit_one(r, o, orders.get(option), manual)
                    label = o["name"] + (f"（{o['gender']}）" if o["gender"] in ("男", "女") else "")
                    star = "有超篩" if o["over"] == "1" else "無超篩"
                    parts = [
                        f"{option} {label}　{star}",
                        o["check"],
                        o["steps"],
                        *trial["limits"],
                        *trial["detail"],
                    ]
                    alternatives.append(" ｜ ".join(filter(None, parts)))
            if code and why != "人工代碼與當年校名不符":
                why = "同碼分列或跨組，待核身分"
            code = ""
            a = {
                "status": "review",
                "reasons": [why],
                "compared": False,
                "candidates": "\n".join(alternatives),
            }
        else:
            o = candidates[0]
            index = report_key(o)
            advice_key = index if usable(o) else ""
            references[index] = o
            revision = batch.evidence(r, code, orders.get(code))
            a = audit_one(r, o, orders.get(code), manual, revision)
            # 原表列號在整份問卷內唯一。相同門檻的不同列可能來自不同人。
            if correction.get("action") in ("withdraw", "duplicate"):
                a["status"] = "excluded"
                a["reasons"].append(
                    "填表人更正，排除舊列" if correction["action"] == "withdraw" else "自述重填，保守去重"
                )
            grouped[index].append(a)
        a.update(
            row=r["row"],
            order=" → ".join(map(combo_key, orders.get(code, []))) or ("無" if code in orders else ""),
            order_url=urls.get(code, ""),
            code=code,
            url=source_url(year, code[:3] or sid),
            match=why,
            previous=manual["id"] if manual else "",
            school=r["school"],
            dept=r["dept"],
            score=r["score"],
            subjects=r["subjects"],
            kind=r["kind"],
        )
        batch.annotate(a, r)
        if decision := decisions.pop(r["row"], None):
            if correction.get("action") in ("withdraw", "duplicate"):
                raise ValueError("撤回或自述重填不可重新納入")
            fourth_pass.apply(decision, r, a, sid, official, orders, urls, grouped, references,
                              audit_one, matcher.school_id)
        review.apply(r, a, sid, official, orders, urls, grouped, references, audit_one, matcher.school_id)
        if a["excerpt"]:
            advice.append({"key": advice_key, "text": a["excerpt"]})
        rows.append(a)

    if decisions or (batch.old and batch.old.keys() != {r["row"] for r in rows}):
        raise ValueError("原表與舊版覆核列號不一致")
    advice.sort(key=lambda a: (a["key"], a["text"]))
    public = {}
    for c, rs in sorted(grouped.items()):
        result = reconcile(rs, orders.get(references[c]["code"]), references[c])
        if result["n_reports"]:
            public[c] = result
    review.finish(rows)
    stats = dict(
        total=len(rows),
        matched=sum(bool(r["code"]) for r in rows),
        compared=sum(r["compared"] for r in rows),
        with_order=sum(bool(r["order"]) and r["compared"] for r in rows),
        prior=sum(bool(r["previous"]) for r in rows),
        advice=len(advice),
        **{s: sum(r["status"] == s for r in rows) for s in ("review", "accepted", "excluded", "minimum")},
    )
    extra = sum(r["code"].count("|") for r in rows if r["status"] == "accepted")
    if extra:
        stats["extra_departments"] = extra
    if sum(d["n_reports"] for d in public.values()) != stats["accepted"] + extra:
        raise ValueError("原表列數與逐組核對數量不一致")
    if len({r["row"] for r in rows}) != len(rows) or any(r["row"] < 2 for r in rows):
        raise ValueError("來源列號重複或無效")
    if not rows or any(r["status"] == "accepted" and not r["compared"] for r in rows):
        raise ValueError("無回報或有未核對資料進入統計")
    if sum(stats[s] for s in ("review", "accepted", "excluded", "minimum")) != stats["total"]:
        raise ValueError("狀態統計不一致")
    entries = evidence_index(year, grouped, references, public, urls)
    write_csv(PRIVATE / f"{year}-evidence.csv", entries, entries[0].keys() if entries else ["學年度"])
    print(
        year,
        stats,
        "公開超篩項",
        sum(len(d["stages"]) for d in public.values()),
        "同分範圍",
        sum(bool(d["bounds"]) for d in public.values()),
        "分布",
        sum(bool(d["dist"]) for d in public.values()),
    )
    reasons = Counter(s for r in rows for s in r["reasons"])
    print(reasons.most_common(14))
    PUBLIC.mkdir(parents=True, exist_ok=True)
    (PUBLIC / f"{year}.json").write_text(
        json.dumps(
            {
                "year": year,
                "source": fingerprint(year),
                "audit": stats,
                "departments": public,
                "advice": advice,
            },
            ensure_ascii=False,
            indent=1,
        )
        + "\n",
        encoding="utf-8",
    )
    for r in rows:
        for field in ("detail", "limits", "reasons"):
            r[field] = "；".join(r.get(field, []))
        r["claims"] = r.get("original_claims", [])
        for field in ("own", "claims"):
            r[field] = "；".join(f"{combo_key(t[0])}={t[1]}" for t in r.get(field, []))
        # 複核 CSV 可能以試算表開啟，輸入欄一律當成文字。
        for field in ("school", "dept", "subjects", "kind", "score", "comment", "excerpt"):
            if r[field].lstrip().startswith(("=", "-", "+", "@")):
                r[field] = "'" + r[field]
    keys = (
        "row",
        "code",
        "school",
        "dept",
        "status",
        "reasons",
        "compared",
        "match",
        "previous",
        "check",
        "official",
        "over",
        "own",
        "outcome",
        "route",
        "detail",
        "claims",
        "claim_code",
        "limits",
        "subjects",
        "kind",
        "score",
        "official_name",
        "gender",
        "url",
        "candidates",
        "image",
        "top",
        "old_status",
        "previous_status",
        "followup",
        "recheck",
        "revisit_action",
        "old_code",
        "note",
        "order",
        "order_url",
        "comment",
        "excerpt",
        "publication",
    )
    write_csv(PRIVATE / f"{year}.csv", rows, keys)
    write_csv(PRIVATE / f"{year}-review.csv", [r for r in rows if r["status"] == "review"], keys)
    return stats


def trace_small_samples(entries):
    """沿用上次的校系、分列與科目核對，即使本輪已補足三筆也能追溯。"""
    baseline = DATA / "review/baseline-2053/evidence.csv"
    if not baseline.exists():
        return

    def key(r):
        return tuple(r[k] for k in ("學年度", "校系代碼", "系組", "分列", "科目", "回報值"))

    by_key = {key(r): r for r in entries}
    results = []
    for old in read_csv(baseline):
        if int(old["一致筆數"]) >= MIN_N:
            continue
        new = by_key.get(key(old), {})
        results.append(
            {
                **old,
                "本輪結果": new.get("狀態", "重新判讀後撤下"),
                "本輪筆數": new.get("一致筆數", 0),
                "本輪項次": new.get("超篩項次", ""),
                "本輪列號": new.get("原表列號", ""),
                "本輪分則": new.get("分則", ""),
            }
        )
    if results:
        write_csv(PRIVATE / "recheck-680.csv", results, results[0].keys())


def review_page():
    template = (DATA.parent / "tools/reports/audit.html").read_text(encoding="utf-8")
    rows = [
        dict(r, year=str(year))
        for year in reversed(YEARS)
        if (PRIVATE / f"{year}.csv").exists()
        for r in read_csv(PRIVATE / f"{year}.csv")
    ]
    revisited = [r for r in rows if r.get("old_status") == "review"]
    followup = [r for r in rows if r.get("previous_status") == "review"]
    recent = [r for r in rows if r.get("revisit_action")]
    if recent:
        write_csv(PRIVATE / "recheck-1693.csv", recent, ["year", *[k for k in recent[0] if k != "year"]])
    if followup:
        write_csv(PRIVATE / "recheck-2053.csv", followup, ["year", *[k for k in followup[0] if k != "year"]])
    if revisited:
        write_csv(
            PRIVATE / "recheck-3803.csv", revisited, ["year", *[k for k in revisited[0] if k != "year"]]
        )
    entries = [
        r
        for year in reversed(YEARS)
        if (PRIVATE / f"{year}-evidence.csv").exists()
        for r in read_csv(PRIVATE / f"{year}-evidence.csv")
    ]
    if entries:
        entries.sort(key=lambda r: (-int(r["一致筆數"]), -int(r["學年度"]), r["校系代碼"]))
        write_csv(PRIVATE / "evidence.csv", entries, entries[0].keys())
        trace_small_samples(entries)
        fourth_pass.trace(PRIVATE, rows, entries)
        fifth_pass.trace(PRIVATE, rows, entries)
        sixth_pass.trace(PRIVATE, rows)
    labels = defaultdict(list)
    for entry in entries:
        if entry["狀態"] in ("單筆參考", "兩筆一致"):
            for i in entry["原表列號"].split("、"):
                labels[entry["學年度"], i].append(
                    f"{entry['科目']} {entry['回報值']}（{entry['一致筆數']} 筆，{entry['狀態']}）"
                )
    for r in rows:
        r["low_sample"] = "、".join(labels.get((r["year"], r["row"]), []))
    payload = json.dumps(rows, ensure_ascii=False, separators=(",", ":")).replace("<", r"\u003c")
    (PRIVATE / "index.html").write_text(template.replace("__AUDIT_JSON__", payload), encoding="utf-8")


if __name__ == "__main__":
    for y in map(int, sys.argv[1:] or YEARS):
        audit_year(y)
    review_page()
