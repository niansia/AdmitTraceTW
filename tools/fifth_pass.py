"""本機逐列比對原表與新增比序。覆核內容不進入網站。"""

from common import read_csv, write_csv


def identity(r):
    return tuple(r[k] for k in ("學年度", "校系代碼", "系組", "分列", "科目", "回報值"))


def trace(private, rows, entries):
    root = private.parent / "recheck1563"
    baseline = root / "baseline"
    if not (root / "decisions.csv").exists():
        return
    old = {(str(y), r["row"]): r for y in range(111, 116)
           for r in read_csv(baseline / f"{y}.csv") if r["status"] == "review"}
    notes = [r for name in ("early", "mid", "late") for r in read_csv(root / f"{name}.csv")]
    first = {(r["year"], r["row"]): r["reason"] for r in notes}
    if len(notes) != len(first) or len(first) != 1563 or old.keys() != first.keys() or not all(first.values()):
        raise ValueError("待查清單與初讀列號不符")
    decisions = {(d["year"], d["row"]): d["reason"] for d in read_csv(root / "decisions.csv")}
    guides = {(g["year"], g["code"]): g for p in sorted(root.glob("guide1??.csv")) for g in read_csv(p)}
    for g in read_csv(private.parents[1] / "official/over_order/study_guides.csv"):
        match = guides[g["year"], g["code"]]
        if any(g[k] != match[k] for k in ("guide", "subjects", "source")):
            raise ValueError("學群表與核對用的比序不一致")
    by_row = {(r["year"], r["row"]): r for r in rows}
    if len(by_row) != len(rows) or not old.keys() <= by_row.keys():
        raise ValueError("原表列號缺漏或重複")
    labels = {"review": "待查", "excluded": "排除", "minimum": "僅核對倍率", "accepted": "採用"}
    review = []
    for key, before in old.items():
        r = by_row[key]
        if any(before[k] != r[k] for k in ("school", "dept", "kind", "subjects", "score", "comment")):
            raise ValueError(f"待查原文有異動 {key}")
        g = guides.get((r["year"], r["code"]))
        basis = decisions.get(key, "")
        if g and r["order_url"] == g["source"]:
            basis += f" 同年學群表 {g['reference']}，代號 {g['guide']}，比序 {r['order']}。"
        if r["status"] == "accepted" and not basis:
            basis = "核對當年同組回報，採用" + (r["claims"] or "本人結果") + "。"
        if not basis:
            basis = first[key] if before["order"] == r["order"] else r["order"]
        r["fifth"] = " ".join(filter(None, [labels[r["status"]], basis.strip(), r["detail"], r["limits"], r["reasons"]]))
        review.append(dict(r, prior_reason=before["reasons"], first_read=first[key]))
    write_csv(private / "recheck-1563.csv", review, review[0].keys())

    # 以原年度分列識別，現行學系頁只供查找，不能替代同年比序。
    links = {(u["year"], u["code"], u["dept"]): u for u in read_csv(root / "university_tw.csv")}
    current = {identity(r): r for r in entries}
    if len(current) != len(entries):
        raise ValueError("相同年度及分列有重複項目")
    results = []
    for b in read_csv(baseline / "缺件優先順序.csv"):
        year, code = b["學年度"], b["校系代碼"]
        link = links[year, code, b["系組"]]
        original = [by_row[year, i] for i in b["原表列號"].split("、")]
        if (len({r["row"] for r in original}) != int(b["一致筆數"])
                or any((r.get("claim_code") or r["code"]) != code or r["official_name"] != b["系組"]
                       or (r["gender"] or "無") != b["分列"] for r in original)):
            raise ValueError(f"原始組別或筆數不符 {identity(b)}")
        g = guides.get((year, code), {})
        now = current.get(identity(b))
        if now and not {r["row"] for r in original} <= set(now["原表列號"].split("、")):
            raise ValueError("原回報筆數或來源變動")
        why = "；".join(dict.fromkeys(r["reasons"] for r in original if r["reasons"]))
        if not now and not why:
            raise ValueError(f"未列缺件結論 {identity(b)}")
        base = {k: b[k] for k in ("學年度", "校系代碼", "學校", "系組", "分列", "科目", "回報值",
                                    "一致筆數", "原表列號", "倍率最低", "甄選會")}
        results.append({**base, "現行同名代碼": link["code116"], "現行參考頁": link["url"],
                        "同年來源": original[0]["order_url"], "表列校系": g.get("reference", ""),
                        "表列頁碼": g.get("page", ""), "比序代號": g.get("guide", ""),
                        "同年比序": original[0]["order"], "核定項次": now["超篩項次"] if now else "",
                        "核定筆數": now["一致筆數"] if now else "",
                        "覆核結果": now["狀態"] if now else "暫緩，" + why,
                        "前輪查找紀錄": b["核對依據"]})
    priority = [r for r in results if r["一致筆數"] == "2"]
    if len(results) != 175 or len(set(map(identity, results))) != 175 or len(priority) != 19:
        raise ValueError("缺件或雙筆名單不符")
    write_csv(private / "recheck-175.csv", results, results[0].keys())
    write_csv(root / "優先19項.csv", priority, results[0].keys())
    for name, subset in (("缺件優先順序", [r for r in results if not r["同年比序"]]),
                         ("有比序仍暫緩", [r for r in results if r["覆核結果"].startswith("暫緩")])):
        write_csv(root / f"{name}.csv", subset, results[0].keys())
