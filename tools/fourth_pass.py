"""再核對原表的具名列。只在本機有上一版快照和判讀檔時執行。"""

from collections import defaultdict
import re

from common import combo_key, read_csv, write_csv
from form_evidence import Evidence, norm
from standards import benchmark, combos, possible, report_key, rules, source_url


def decisions(data, year, folder="recheck1645"):
    base = data / "review" / folder
    path = base / "decisions.csv"
    if not path.exists():
        return {}
    old = {int(r["row"]): r for r in read_csv(base / f"baseline/{year}.csv")}
    result = {}
    for d in read_csv(path):
        if int(d["year"]) != year:
            continue
        i = int(d["row"])
        status = old[i]["status"]
        if folder == "recheck1563":
            eligible = (status == "review" and d["mode"] in ("normal", "partial", "group_conflict")
                        or status == "accepted" and d["mode"] == "subject_conflict"
                        or status == "excluded" and d["mode"] == "new_order" and not old[i]["order"])
        else:
            eligible = status in ("review", "minimum") and d["mode"] in ("normal", "partial", "ambiguous")
        if i in result or not d["reason"].strip() or not eligible:
            raise ValueError(f"{year} 第 {i} 列判讀重複或非待核資料")
        result[i] = d, old[i]
    return result


def field(text):
    return "'" + text if text.lstrip().startswith(("=", "-", "+", "@")) else text


def evidence(d, source, order, index, count):
    """只接受原文明列的數字。多組可共用本人級分，不可共用門檻。"""
    def part(key):
        values = d[key].split("|")
        if len(values) == 1:
            return values[0]
        if len(values) != count:
            raise ValueError("結果與系組數量不同")
        return values[index]

    own, minimum, claims = (combos(part(k)) for k in ("own", "minimum", "claims"))
    outcome = part("outcome")
    # 合填列的門檻須逐組指定，且只容許一個組別有明確門檻。
    scoped = d["claims"].split("|")
    if (outcome not in ("過", "沒過", "") or bool(own) != bool(outcome)
            or (count > 1 and d["claims"] and
                (len(scoped) != count or sum(bool(s) for s in scoped) != 1))
            or any(s not in (order or []) for s, _ in claims)):
        raise ValueError("本人結果、原表組數或同年度超篩分則不符")
    text = norm(source).replace("十四", ",14,").replace("三十", ",30,")
    values = set(re.findall(r"\d+", text))
    if any(str(n) not in values or type(n) is not int for _, n in own + minimum + claims):
        raise ValueError("原文未載明該級分")
    return Evidence(own=own, outcome=outcome, minimum=minimum, mentions_over=bool(claims),
                    claims=[(s, n, order.index(s) + 1) for s, n in claims])


def partial(trial, off):
    # 只保存確切的本人結果。缺科時不反推同分、不形成分布或超篩上下界。
    subjects = set().union(*(s for s, _ in combos(off["steps"])))
    related = subjects | set(benchmark(int(off["year"]), off["check"]))
    facts = trial["own"]
    if (not facts or not trial["outcome"] or trial["original_claims"] or trial["status"] == "excluded"
            or set(trial["reasons"]) - {"個人成績無法對應完整關卡", "僅倍率或資料不足"}
            or not any(s & subjects for s, _ in facts)
            or any(not s <= related for s, _ in facts)
            or not possible([()], facts)
            or (trial["outcome"] == "過" and not possible(rules(off), facts))
            or (trial["outcome"] == "沒過" and possible(rules(off), facts) and
                (off["over"] != "1" or not possible(rules(off, True), facts)))):
        raise ValueError("部分分數無法對應官表或本人結果")
    route = "below" if not possible(rules(off), facts) else "?"
    trial.update(status="accepted", compared=True, dist=None, route=route, bounds=[], reasons=[])
    trial["detail"].append("本人部分級分與官表相容，僅計筆數")


def apply(decision, r, a, sid, official, orders, urls, grouped, references, audit_one, school_id=None):
    d, old = decision
    codes = d["codes"].split("|")
    names = d.get("schools", "").split("|") if d.get("schools") else []
    if names:
        if (len(names) != len(codes) or not school_id or a["code"]
                or any(not name or name not in r["school"] for name in names)):
            raise ValueError("跨校列未列明校名或另有門檻")
        schools = [school_id(s) for s in names]
    else:
        schools = [sid] * len(codes)
    if (not all(schools) or not 1 <= len(codes) <= 6 or len(set(codes)) != len(codes)
            or any(old[k] != field(a[k]) for k in ("school", "dept", "kind", "score", "subjects", "comment"))
            or a["status"] == "excluded" or old["code"] != a["code"]
            or (codes[0] if len(codes) == 1 and not names else "") != a["code"]):
        raise ValueError(f"{r['year']} 第 {r['row']} 列原文、代碼或核對狀態異動")
    source = "，".join(a[k] for k in ("subjects", "score", "comment"))
    if d["mode"] == "ambiguous":
        if len(codes) != 1 or len(set(re.findall(r"\d+", norm(source)))) < 2:
            raise ValueError("缺少同列矛盾的證據")
        a.update(claims=[], status="review", reasons=[d["reason"]])
        return
    trials = []
    for j, code in enumerate(codes):
        if (len(official.get(code, [])) != 1 or official[code][0]["school_code"] != schools[j]
                or int(official[code][0]["year"]) != r["year"] or official[code][0]["code"] != code):
            raise ValueError("非同校當年唯一組別")
        off = official[code][0]
        if d["mode"] == "group_conflict":
            # 填的倍率對應另一組，只隔離該列，不把它轉作另一組的證據。
            others = official.get(d["other_code"], [])
            if (len(codes) != 1 or len(others) != 1 or others[0]["school_code"] != schools[j]
                    or int(others[0]["year"]) != r["year"] or not d["stated_mult"]
                    or others[0]["mult"] != d["stated_mult"] or off["mult"] == d["stated_mult"]
                    or not a["claims"] or any(d[k] for k in ("own", "outcome", "minimum", "claims"))):
                raise ValueError("組別倍率衝突未核實")
            a.update(claims=[], status="review", reasons=[d["reason"]])
            return
        order = orders.get(code)
        if d["mode"] == "subject_conflict":
            if (not order or not old["claims"] or len(codes) != 1 or not a["claims"]
                    or any(s in order for s, _ in combos(old["claims"].replace("；", ";")))
                    or any(d[k] for k in ("own", "outcome", "minimum", "claims"))):
                raise ValueError("新比序與原科目未見衝突")
            a.update(claims=[], original_claims=[], status="review", reasons=[d["reason"]])
            return
        if d["mode"] == "new_order" and (not order or len(codes) != 1 or old["over"] != "1"):
            raise ValueError("缺少同年新比序")
        e = evidence(d, source, order, j, len(codes))
        trial = audit_one(r, off, order, revision=e)
        if d["mode"] == "partial":
            partial(trial, off)
        if trial["status"] not in ("accepted", "minimum") or trial["claims"] != e.claims:
            raise ValueError(f"{r['year']} 第 {r['row']} 列 {code} 未通過核對 {trial['reasons']}")
        trials.append(trial)

    if len(codes) == 1 and not names:
        a.update(trials[0])
        return
    if len({t["status"] for t in trials}) != 1:
        raise ValueError("一列混有倍率和本人結果，須再確認")
    for code, trial in zip(codes, trials, strict=True):
        off = official[code][0]
        key = report_key(off)
        references[key] = off
        trial["row"] = r["row"]
        grouped[key].append(trial)
    scoped = next((c for c, t in zip(codes, trials, strict=True) if t["claims"]), "")
    a.update(code=d["codes"], match=d["reason"], candidates="", status=trials[0]["status"],
             url=source_url(r["year"], schools[0]) if len(set(schools)) == 1 else "",
             compared=True, reasons=trials[0]["reasons"], own=trials[0]["own"], outcome=d["outcome"],
             order_url=urls.get(scoped, ""), claim_code=scoped,
             original_claims=[claim for t in trials for claim in t["claims"]],
             order="；".join(c + " " + (" → ".join(map(combo_key, orders[c])) or "無")
                            for c in codes if c in orders),
             detail=[c + " " + "，".join(t["detail"] + t["limits"] + [t["outcome"]])
                     for c, t in zip(codes, trials, strict=True)])
    for name in ("official_name", "official", "check", "over"):
        a[name] = "／".join(t[name] for t in trials)


def trace(private, rows, entries):
    """以原表列號追蹤本輪待查，另用學年、分列、項目和數值追蹤弱樣本。"""
    root = private.parent / "recheck1645"
    baseline = root / "baseline"
    if not (root / "decisions.csv").exists():
        return
    old = {(str(year), r["row"]): r for year in range(111, 116)
           for r in read_csv(baseline / f"{year}.csv") if r["status"] == "review"}
    notes = {(d["year"], d["row"]): d["reason"] for d in read_csv(root / "decisions.csv")}
    lookup = {(x["year"], x["code"]): x for p in sorted(root.glob("search*.csv")) for x in read_csv(p)}
    peers = defaultdict(lambda: defaultdict(set))
    for r in rows:
        if r["code"] and r["claims"] and r["status"] in ("accepted", "review"):
            for claim in r["claims"].split("；"):
                subject, value = claim.split("=")
                peers[r["year"], r.get("claim_code") or r["code"], r["gender"] or "無", subject][value].add(r["row"])
    reviewed = []
    for r in rows:
        key = r["year"], r["row"]
        if key not in old:
            continue
        previous = old[key]
        if any(previous[k] != r[k] for k in ("school", "dept", "kind", "subjects", "score", "comment")):
            raise ValueError(f"待查原文更動 {key}")
        match = lookup.get((r["year"], r["code"]), {})
        lines = []
        if key in notes:
            lines.append(notes[key])
        if not r["code"]:
            labels = [s.split("　")[0] for s in r["candidates"].splitlines()]
            lines.append("未確認組別，" + (f"已逐組試核 {len(labels)} 個候選。" if labels else "無可安全配對的當年官表列。"))
        else:
            lines.append(f"{r['code']} {r['official_name']}，倍率最低 {r['official'] or '未列全'}。")
            if r["order"]:
                lines.append("分則比序 " + r["order"] + "。")
            elif r["over"] == "1":
                lines.append("官表有超篩，缺可核對的同年比序。")
            elif r["over"] == "0":
                lines.append("官表無超篩。")
        for name in ("detail", "limits"):
            if r[name]:
                lines.append(r[name] + "。")
        peer_text = []
        for claim in dict.fromkeys(filter(None, r["claims"].split("；"))):
            subject = claim.split("=")[0]
            counts = peers[r["year"], r.get("claim_code") or r["code"], r["gender"] or "無", subject]
            others = [f"{n} 分 {len(ids - {r['row']})} 列" for n, ids in sorted(counts.items()) if ids - {r["row"]}]
            peer_text.append(subject + " 其他列原判讀（含待核）" + ("、".join(others) or "無"))
        if peer_text:
            lines.append("；".join(peer_text) + "。")
        if r["reasons"]:
            lines.append("本次結論依據 " + r["reasons"] + "。")
        r["fourth"] = " ".join(lines)
        reviewed.append(dict(r, before=previous["status"], prior_reason=previous["reasons"],
                             school_source=match.get("note", "")))
    if len(reviewed) != len(old) or len(old) != 1645:
        raise ValueError("本輪待查原表列號不齊")
    write_csv(private / "recheck-1645.csv", reviewed, ["year", *[k for k in reviewed[0] if k != "year"]])

    def identity(r):
        return tuple(r[k] for k in ("學年度", "校系代碼", "系組", "分列", "科目", "回報值"))

    current = {identity(r): r for r in entries}
    by_row = {(r["year"], r["row"]): r for r in rows}
    results = []
    for b in read_csv(baseline / "evidence.csv"):
        if b["狀態"] != "缺同年分則，暫不公開":
            continue
        source = lookup[b["學年度"], b["校系代碼"]]
        now = current.get(identity(b))
        if not source["note"].strip():
            raise ValueError("缺查核紀錄")
        if now and now["分則"] and not set(b["原表列號"].split("、")) <= set(now["原表列號"].split("、")):
            raise ValueError("原始回報筆數或來源有變動")
        original = [by_row[b["學年度"], i] for i in b["原表列號"].split("、")]
        why = "；".join(dict.fromkeys(r["reasons"] for r in original if r["reasons"]))
        results.append({**b, "本輪分則": source["source"], "完整順序": source["subjects"],
                        "核對依據": source["note"], "本輪項次": now["超篩項次"] if now else "",
                        "本輪結論": now["狀態"] if now else "暫緩，" + why,
                        "本輪筆數": now["一致筆數"] if now else ""})
    if len(results) != 227 or len({identity(r) for r in results}) != len(results):
        raise ValueError("缺分則項目未全部回查")
    write_csv(private / "recheck-227.csv", results, results[0].keys())
