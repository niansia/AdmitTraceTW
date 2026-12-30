"""重查 111–113 年的舊待查列。讀取本機快照，不執行或覆寫年度稽核。"""

from __future__ import annotations

import json
import re

from common import DATA, SUBJECTS, combo_key, read_csv
from form_evidence import Evidence, norm, signature
from standards import combos, complete, get_orders, limits, possible, rules, usable

YEARS = (111, 112, 113)
FOLDER = DATA / "review/recheck1693"


def _bare(r, o, order):
    """單一裸分只和同一組科目的倍率對照；不按分數相符程度猜組合。"""
    text = norm(r["score"])
    if not re.fullmatch(r"[國文英數學AB自然社會級分三四科總合計綜+、:=\d]+", text):
        return None
    numbers = re.findall(r"\d+", text)
    if (
        len(numbers) != 1
        or re.search("我|本人|未過|沒過|重填|超篩|被刷", r["comment"])
        or re.search(r"我|本人|過|超篩|\d|原民|外加|繁星|特殊選才", r["subjects"])
    ):
        return None
    tokens = re.findall("數學?[AB]?|國|英|自|社", text)
    if not tokens:
        if not re.fullmatch(r"[國文英數學AB自然社會+、]+", norm(r["subjects"])):
            return None
        tokens = re.findall("數學?[AB]?|國|英|自|社", norm(r["subjects"]))
    tokens = [t.replace("學", "") for t in tokens]
    if not tokens or len(tokens) != len(set(tokens)):
        return None
    steps = combos(o["steps"])
    if "數" in tokens:
        maths = set().union(*(s for s, _ in steps), *(order or [])) & {"數A", "數B"}
        stated = set(re.findall("數[AB]", norm(r["subjects"]).replace("數學", "數")))
        if len(maths) != 1 or (stated and maths != stated):
            return None
        tokens[tokens.index("數")] = next(iter(maths))
    if len(tokens) != len(set(tokens)):
        return None
    if ("三科" in text and len(tokens) != 3) or ("四科" in text and len(tokens) != 4):
        return None
    fact = frozenset(tokens), int(numbers[0])
    return fact if fact in steps else None


def _evidence(r, change, order):
    own, claims, minimum = (combos(change[k]) for k in ("own", "claims", "minimum"))
    if not (own or claims or minimum):
        return None
    source = "，".join(norm(r[k]) for k in ("score", "subjects", "comment"))
    if (
        change["outcome"] not in ("", "過", "沒過")
        or bool(change["outcome"]) != bool(own)
        or any(s not in (order or []) for s, _ in claims)
        or len(dict(claims)) != len(claims)
        or any(
            type(v) is not int or not s <= set(SUBJECTS) or not re.search(rf"(?<!\d){v}(?!\d)", source)
            for s, v in own + claims + minimum
        )
    ):
        raise ValueError(f"{r['year']} 第 {r['row']} 列判讀與原文或分則不符")
    return Evidence(
        own=own,
        outcome=change["outcome"],
        minimum=minimum,
        mentions_over=bool(claims),
        claims=[(s, v, order.index(s) + 1) for s, v in claims],
    )


def _subject_note(r, o, order):
    """補充該列所填組合在末關同分時能否成立，不將試算當成本人成績。"""
    steps = combos(o["steps"])
    if not complete(o, steps):
        if "APCS" in o["mult"] + o["check"]:
            return "另有 APCS 檢定或倍率，不能以學測級分單獨核定。"
        if "術科" in o["mult"] + o["check"]:
            return "含術科項目，不能將術科成績套入學測級分模型。"
        return "倍率表與有列出最低級分的關數不同，無法以缺關資料認定末關同分。"
    last, n = steps[-1]
    prefix = f"末關{combo_key(last)}最低{n}。"
    if o["over"] == "0":
        return prefix + "當年官表無超篩星號。"
    if order is None:
        prefix += "未收錄同年分則比序。"
    elif not order:
        prefix += "分則明列無比序。"
    else:
        prefix += f"分則首項{combo_key(order[0])}。"
    parsed = combos(r["own"].replace("；", ";"))
    if len(parsed) == 1 and len(re.findall(r"\d+", norm(r["score"]))) == 1:
        s, v = parsed[0]
        if s and s <= set(SUBJECTS):
            tied = tuple(rules(o, True))
            a, b = limits(tied, s)
            key = combo_key(s)
            if a == b:
                prefix += f"同分時{key}固定為{a}，不能單獨區分去留。"
            elif not possible(tied, [(s, v)]):
                prefix += f"若指{key}，同分可行範圍為{a}至{b}，此值無相容整數解。"
            else:
                prefix += f"若指{key}，同分可行範圍為{a}至{b}。"
    return prefix


def _hold(r, o, order):
    text = norm(r["score"])
    why = r["reasons"]
    if not o:
        return "校系分列待確認。" + r["followup"] + "不以成績推定分組或拆票。"
    if "矛盾" in why or "同系門檻說法不一" in why:
        return (
            "同組交叉核對仍有衝突。" + (r["followup"] or why + "。") + "須有額外證據才能解決，不能採多數決。"
        )
    if "倍率不完整" in why:
        return _subject_note(r, o, order) + f"官表可查項目為{r['official']}。"
    if "未過／通過區間" in why:
        return "區間待核。" + r["followup"].rstrip("。") + "。不得計為兩筆，也不能將較高端直接當成超篩最低。"
    if r["year"] == 113 and r["followup"]:
        note = r["followup"]
        if note.startswith("官表末關為"):
            note = "。".join(note.split("。")[2:])
        return _subject_note(r, o, order) + note
    if "特殊身分" in why:
        note = "屬特殊身分或管道，需相應的招生條件。"
    elif re.search("聽說|可能|應該|不知道|忘|不確定|[?？]", text):
        note = "文字帶猜測、轉述或缺漏，需確認實際科目、分數及當事人結果。"
    elif "混有多種結果" in why or "未過" in text and "/" in text:
        note = "過與未過併列，無法確認哪端屬本人，也未指明是必要門檻。"
    elif "推測可通過" in why or re.search("會過|能過|可過|可以過", text):
        note = "僅表示按此條件可能過關或落選，未確認本人實際結果，也未說是必要最低。"
    elif "數學組別" in why:
        note = "所報數學組別與採計不符，需確認原報數A或數B。"
    elif "超篩科目無交集" in why:
        note = "回報的超篩科目與倍率無交集，須補同年分則才能確認採計組合。"
    elif "個人成績無法對應完整關卡" in why:
        note = f"所報分項不足以驗證任一完整倍率，需補齊{r['official']}對應科目的本人分數。"
    elif "/" in text:
        note = "斜線可代表個案對照或不同科目，須確認每個數字對應的關卡與本人過否。"
    elif "總和科目不明" in why or "本人科目不明" in why:
        note = "所列數字不能唯一配回採計科目，需補明科目與加總範圍。"
    elif not re.search(r"\d", text):
        note = "沒有可核對的數字，需補級分與篩選結果。"
    elif re.search("自己|我|本人", text):
        note = "雖列本人分數，未交代一階結果，不能由級分反推通過。"
    elif len(re.findall(r"\d+", text)) > 1:
        note = "多個分數並列，未明確區分本人、倍率和同分要求，需逐項確認。"
    else:
        note = "只列分數，未標明本人通過與否，也未說該數為超篩所需最低。"
    return _subject_note(r, o, order) + note


def run():
    """每一個原待查列恰有一個決定；修訂仍須通過全表去重及同系交叉核對。"""
    from audit import audit_one

    manual = {}
    for change in read_csv(FOLDER / "early.csv"):
        key = int(change["year"]), int(change["row"])
        if key in manual or not change["reason"].strip():
            raise ValueError(f"人工覆核重複或缺說明 {key}")
        manual[key] = change
    result = []
    for year in YEARS:
        forms = DATA / "raw/forms"
        source = read_csv(forms / f"{year}.csv")
        raw = {int(r["row"]): r for r in source}
        if len(raw) != len(source):
            raise ValueError(f"{year} 原表列號重複")
        comments = json.loads((forms / f"advice/{year}.json").read_text(encoding="utf-8"))
        official = {
            (o["code"], o["gender"], o["name"]): o
            for o in read_csv(DATA / f"official/{year}.csv")
            if usable(o) and int(o["year"]) == year
        }
        orders = get_orders(year)
        seen = set()
        for r in read_csv(FOLDER / f"baseline/{year}.csv"):
            if r["status"] != "review":
                continue
            i, code = int(r["row"]), r["code"]
            r.update(year=year, row=i)
            if (
                i in seen
                or i not in raw
                or signature(raw[i]) != signature(r)
                or comments.get(str(i), "") != r["comment"]
                or int(raw[i]["year"]) != year
            ):
                raise ValueError(f"{year} 第 {i} 列與原始表或留言不符")
            seen.add(i)
            o = official.get((code, r["gender"], r["official_name"]))
            order = orders.get(code)
            expected_order = " → ".join(map(combo_key, order or [])) or ("無" if order is not None else "")
            if code and (
                not o
                or (r["order"] and expected_order != r["order"])
                or (o["steps"], o["check"], o["over"]) != (r["official"], r["check"], r["over"])
            ):
                raise ValueError(f"{year} 第 {i} 列官表或分則有變更")
            change = manual.pop((year, i), None)
            revision = None
            e = None
            if change:
                if not o or change["code"] != code:
                    raise ValueError(f"{year} 第 {i} 列校系不一致")
                e = _evidence(r, change, order)
                reason = change["reason"]
            elif o and complete(o, combos(o["steps"])) and (fact := _bare(r, o, order)):
                e = Evidence(minimum=[fact])
                reason = f"僅核實{combo_key(fact[0])}與官方倍率相同，未證明本人或門檻，不計票。"
            else:
                reason = _hold(r, o, order)
            if e:
                trial = audit_one(r, o, order, revision=e)
                if trial["status"] not in ("accepted", "minimum") or trial["claims"] != e.claims:
                    raise ValueError(f"{year} 第 {i} 列未通過官表檢查 {trial['reasons']}")
                revision = {
                    "code": code,
                    "own": e.own,
                    "outcome": e.outcome,
                    "claims": e.claims,
                    "minimum": e.minimum,
                    "mentions_over": e.mentions_over,
                }
            result.append(
                {
                    "year": year,
                    "row": i,
                    "action": "revise" if revision else "hold",
                    "reason": reason,
                    "revision": revision,
                }
            )
    if manual:
        raise ValueError(f"覆核列不屬於原待查清單 {list(manual)}")
    return result
