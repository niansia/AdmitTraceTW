"""本機第六輪判讀。把本人結果、直接門檻和無法判定的說法分開。"""

import hashlib
import json
import re
from collections import defaultdict

import fourth_pass
from common import SUBJECTS, combo_key, read_csv, write_csv
from form_evidence import norm
from standards import combos, complete, possible, rules, usable


TITLES = {
    "range": "僅列區間", "hypothesis": "推測或舉例", "unknown": "缺少分數或結果",
    "group": "無法唯一配對", "special": "特殊關卡或倍率缺項", "invalid": "與規則不符",
    "ambiguous": "原文歧義", "other": "非可用分數", "overlap": "局部同值，角色不明",
    "refuted": "同分歷程有反證", "conflict": "同組說法衝突", "missing": "比序缺件",
    "normal": "分項重核", "personal": "僅採本人，門檻存疑", "released": "交叉核實",
    "limited": "特殊關卡僅採可核部分",
}
SOURCE_FIELDS = ("school", "dept", "kind", "score", "subjects", "comment")


def digest(path):
    return hashlib.sha256(path.read_bytes().replace(b"\r\n", b"\n")).hexdigest()


def limited(a, d, off):
    """已逐列核過原圖的特殊關卡，只可保留可驗部分和本人結果，永不推成超篩。"""
    steps = combos(off["steps"])
    if (a["status"] != "review" or complete(off, steps) or not usable(off)
            or not a.get("official") or a["official"] != off["steps"]
            or a["over"] != off["over"] or d["claims"]):
        raise ValueError("非可按特殊關卡保留的列")
    academic = set(SUBJECTS)
    school_steps = [(s, n) for s, n in steps if s <= academic]
    text = norm(a["score"])
    facts = combos(d["own"] or d["minimum"])
    nums = set(re.findall(r"\d+(?:\.\d+)?", text))
    if (not facts or any(str(n) not in nums for _, n in facts)
            or bool(d["own"]) == bool(d["minimum"])):
        raise ValueError("缺少特殊關卡的原文分數")
    if d["minimum"]:
        if d["outcome"] or not all(item in steps for item in facts):
            raise ValueError("特殊關卡倍率不符")
        a.update(status="minimum", compared=True, reasons=["僅重述已核的倍率最低級分"],
                 own=[], outcome="", claims=[], original_claims=[], dist=None, bounds=[], route="")
        return
    if d["outcome"] != a["outcome"] or d["outcome"] not in ("過", "沒過"):
        raise ValueError("本人結果不一致")
    scores = [(s, n) for s, n in facts if s <= academic]
    if len(scores) != len(facts):
        # 非學測只接受原文明示、能逐項核對的術科，分數不套用學測級距。
        floors = dict(steps)
        if (scores or d["outcome"] != "過" or set(dict(facts)) != set(floors)
                or any(len(s) != 1 or not next(iter(s)).startswith("術科") or not floors[s] <= n <= 100
                       for s, n in facts)):
            raise ValueError("術科未能全數核對")
    else:
        # 只檢查已有值的關卡。-- 不補零，未報 APCS 或術科不擬造結果。
        known = dict(off, steps=";".join(f"{combo_key(s)}={n}" for s, n in school_steps))
        if (not school_steps or not any(s & t for s, _ in scores for t, _ in school_steps)
                or any(type(n) is not int or not 0 <= n <= 15 * len(s) for s, n in scores)
                or not possible([()], scores)):
            raise ValueError("特殊關卡無可核對的學測分數")
        passes = possible(rules(known), scores)
        if d["outcome"] == "過" and not passes:
            raise ValueError("本人通過分數不符已知倍率或檢定")
        if d["outcome"] == "沒過" and passes and (
            off["over"] != "1" or "超" not in text
            or (school_steps[-1] == steps[-1] and not possible(rules(known, True), scores))
        ):
            raise ValueError("未過結果與已知同分關卡不相容")
    a.update(status="accepted", compared=True, own=facts, claims=[], original_claims=[],
             route="?", dist=None, bounds=[], reasons=[])
    a["detail"].append("只計本人結果筆數，特殊或缺值關卡不估門檻、分布與同分範圍")


class Review:
    def __init__(self, data, year, source):
        base = data / "review/recheck1467"
        self.items = {}
        self.checked = set()
        self.required = set()
        if not base.exists():
            return
        manifest = json.loads((base / "manifest.json").read_text(encoding="utf-8"))
        baseline = base / f"baseline/{year}.csv"
        path = base / "decisions.csv"
        if (manifest[str(year)] != source or manifest[baseline.name] != digest(baseline)
                or manifest[path.name] != digest(path)):
            raise ValueError(f"{year} 第六輪官表、分則、判讀或基準異動，請重新核對")
        self.old = {int(r["row"]): r for r in read_csv(baseline)}
        for d in read_csv(path):
            if int(d["year"]) != year:
                continue
            i = int(d["row"])
            mode = d["mode"]
            if (i in self.items or mode not in TITLES or not d["reason"].strip()
                    or self.old[i]["code"] != d["codes"]):
                raise ValueError(f"{year} 第 {i} 列第六輪判讀無效")
            if mode not in ("normal", "personal", "limited") and any(d[k] for k in ("own", "outcome", "claims")):
                raise ValueError("未採用的數字不得混入判讀")
            if mode == "personal" and (not self.old[i]["claims"] or not d["own"] or d["claims"]
                                       or d["own"] != self.old[i]["own"].replace("；", ";")
                                       or d["outcome"] != self.old[i]["outcome"]):
                raise ValueError("單獨保留的本人結果不符")
            refs = [int(j) for j in d["proof"].split("|") if j]
            if (mode in ("refuted", "released") and not refs
                    or any(j == i or not d["codes"] or self.old[j]["code"] != d["codes"]
                           or self.old[j]["gender"] != self.old[i]["gender"] for j in refs)):
                raise ValueError("缺少同年同組反證或更正紀錄")
            self.required.update(refs)
            self.items[i] = d
        if self.items.keys() != {i for i, r in self.old.items() if r["status"] == "review"}:
            raise ValueError(f"{year} 第六輪逐列判讀與基準待查不符")
        self.required.update(self.items)

    def apply(self, r, a, sid, official, *context):
        i = r["row"]
        if i not in self.required:
            return
        old = self.old[i]
        if (i in self.checked or any(old[k] != fourth_pass.field(a[k]) for k in SOURCE_FIELDS)
                or any(old[k] != a.get(k, "") for k in ("code", "gender", "order", "order_url"))):
            raise ValueError(f"{r['year']} 第 {i} 列原文或同年分組、比序異動")
        self.checked.add(i)
        if i not in self.items:
            return
        d = self.items[i]
        mode = d["mode"]
        if a["status"] == "excluded":
            raise ValueError(f"不能重新啟用已排除的第 {i} 列")
        if mode == "limited":
            options = official.get(a["code"], [])
            if len(options) != 1 or options[0]["school_code"] != sid or int(options[0]["year"]) != r["year"]:
                raise ValueError("特殊關卡未確認同年度唯一系組")
            limited(a, d, options[0])
        elif mode == "refuted":
            if not a.get("claims") or a["status"] != "accepted":
                raise ValueError("原有相反說法已異動")
            a.update(status="excluded", claims=[], reasons=[TITLES[mode]])
        elif mode in ("normal", "personal"):
            held = a.get("claims", [])
            fourth_pass.apply((d, old), r, a, sid, official, *context)
            if mode == "personal":
                # 本人結果可用，仍保留對同項其他門檻的否決作用。
                if not held or a["claims"] or a["status"] != "accepted":
                    raise ValueError("缺少待核的相反說法或本人結果")
                a["disputed"] = held
                a["detail"].append("僅計本人，另述門檻仍存疑：" + old["claims"])
        elif mode == "overlap":
            if not d["minimum"] or not all(item in combos(a["official"]) for item in combos(d["minimum"])):
                raise ValueError("倍率同科同值與官表不符")

    def finish(self, rows):
        if self.checked != self.required:
            raise ValueError("缺少第六輪原表或佐證列")
        for a in rows:
            i = a["row"]
            if i not in self.required:
                continue
            if i not in self.items:
                if a["status"] != self.old[i]["status"]:
                    raise ValueError(f"第 {i} 列佐證已異動")
                continue
            d = self.items[i]
            mode = d["mode"]
            if mode in ("normal", "personal", "released", "limited"):
                expected = "minimum" if d["minimum"] else "accepted"
            elif mode == "refuted":
                expected = "excluded"
            else:
                expected = "review"
            if a["status"] != expected:
                raise ValueError(f"第 {i} 列與第六輪預期不符，請重新核對 {a['reasons']}")
            if expected == "review":
                # 同組相反說法已參與 reconcile，不能因資料不足的結案而解禁門檻。
                if mode not in ("conflict", "missing"):
                    a["status"] = "excluded"
                a["reasons"] = [TITLES[mode], *a["reasons"]]


def trace(private, rows):
    base = private.parent / "recheck1467"
    if not base.exists():
        return
    by_key = {(r["year"], r["row"]): r for r in rows}
    old = {(str(y), r["row"]): r for y in range(111, 116)
           for r in read_csv(base / f"baseline/{y}.csv") if r["status"] == "review"}
    notes = []
    pending = defaultdict(list)
    for d in read_csv(base / "decisions.csv"):
        key = d["year"], d["row"]
        if key not in by_key:
            continue
        r, before = by_key[key], old[key]
        mode = d["mode"]
        r["sixth"] = f"{TITLES[mode]}。{d['reason']}"
        item = {
            "學年度": key[0], "原表列號": key[1], "校系代碼": r["code"], "學校": r["school"],
            "系組": r["official_name"] or r["dept"], "分列": r["gender"], "狀態": r["status"],
            "處理": TITLES[mode], "原填科目": r["subjects"], "類型": r["kind"], "原填分數": r["score"],
            "檢定": r["check"], "倍率": r["official"], "有無超篩": r["over"], "同分比序": r["order"],
            "原判門檻": before["claims"], "已核本人": r["own"] if r["status"] == "accepted" else "",
            "已核結果": r["outcome"] if r["status"] == "accepted" else "",
            "僅核倍率": d["minimum"] if r["status"] == "minimum" else "",
            "覆核說明": fourth_pass.field(d["reason"]), "官表": r["url"], "分則": r["order_url"],
        }
        notes.append(item)
        if r["status"] == "review" or mode == "personal":
            pending[key[0], r["code"], r["gender"]].append(item)
    if len(notes) != len(old) or len(old) != 1467:
        raise ValueError("第六輪清單遺漏")
    write_csv(private / "recheck-1467.csv", notes, notes[0].keys())
    groups = []
    for (year, code, gender), items in sorted(pending.items()):
        first = items[0]
        groups.append({
            "學年度": year, "校系代碼": code, "學校": first["學校"], "系組": first["系組"], "分列": gender,
            "待查列": "、".join(x["原表列號"] for x in items if x["狀態"] == "review"),
            "已採本人另查門檻": "、".join(x["原表列號"] for x in items if x["狀態"] == "accepted"),
            "各列說法": "；".join(f"{x['原表列號']} 列 {x['原判門檻'] or x['原填分數']}" for x in items),
            "倍率": first["倍率"], "比序": first["同分比序"], "官表": first["官表"], "分則": first["分則"],
            "尚缺": "當年校系分則與原結果通知" if not first["同分比序"] else "含未通過項次、科目及最低級分的當年結果通知",
        })
    if groups:
        write_csv(base / "待查系組.csv", groups, groups[0].keys())
