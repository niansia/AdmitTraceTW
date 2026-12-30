"""超篩回報核對頁的資料（給 tools/official/review_server.py 用）。

使用者核對與留言記在 data/reports/verify/<年>.csv（只往後加）：
    id, field（verified_user｜comment）, value, time
verified_user 的 value 是核對當下那一筆判讀的雜湊：Claude 之後改了判讀，雜湊就對不上，
頁面會顯示「判讀改過，請再看一次」，不會沿用舊的核對。
"""
from __future__ import annotations

import csv
import hashlib
import sys
from collections import Counter
from datetime import datetime
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "official"))
from common import DATA, read_csv  # noqa: E402
import judge as J  # noqa: E402
import over_order  # noqa: E402
import reports as R  # noqa: E402

JFIELDS = ("codes", "own", "outcome", "route", "over", "claim", "flags", "note")


def jhash(j) -> str:
    key = "|".join("|".join(j[f]) if f == "codes" else j[f] for f in JFIELDS)
    return hashlib.sha1(key.encode("utf-8")).hexdigest()[:8]


def verify_path(year):
    return DATA / "reports" / "verify" / f"{year}.csv"


def load_verify(year):
    ver, comments = {}, {}
    p = verify_path(year)
    if p.exists():
        for r in read_csv(p):
            if r["field"] == "verified_user":
                ver[r["id"]] = r["value"]
            elif r["field"] == "comment":
                comments.setdefault(r["id"], []).append({"text": r["value"], "time": r["time"]})
    return ver, comments


def append_verify(year, items):
    """items：[(id, field, value)]"""
    p = verify_path(year)
    p.parent.mkdir(parents=True, exist_ok=True)
    new = not p.exists()
    with open(p, "a", encoding="utf-8-sig", newline="") as f:
        w = csv.writer(f)
        if new:
            w.writerow(["id", "field", "value", "time"])
        stamp = f"{datetime.now():%Y-%m-%d %H:%M}"
        for i, field, value in items:
            w.writerow([i, field, value, stamp])


def _state(year):
    reps = R.match_codes(R.load(year), year)
    _, judged = J.load_judged(year)
    return reps, {j["id"]: j for j in judged}


def school_list(year):
    reps, judged = _state(year)
    ver, comments = load_verify(year)
    out = {}
    for r in reps:
        s = out.setdefault(r["school"], {"school": r["school"], "reports": 0, "judged": 0, "user": 0, "comments": 0})
        s["reports"] += 1
        j = judged.get(r["id"])
        if j:
            s["judged"] += 1
            if ver.get(r["id"]) == jhash(j):
                s["user"] += 1
        s["comments"] += len(comments.get(r["id"], []))
    return sorted(out.values(), key=lambda s: (-s["judged"], -s["reports"]))


def school_detail(year, school):
    reps, judged = _state(year)
    ver, comments = load_verify(year)
    off, oo = R.official(year), over_order.load(year)
    reps = [r for r in reps if r["school"] == school]
    js = [judged[r["id"]] for r in reps if r["id"] in judged]
    summary, _ = J.summarize(year, js, off, oo)
    summary = {s["code"]: s for s in summary}
    warns = J.check(year, js, off, oo)
    depts: dict[str, dict] = {}
    for r in reps:
        j = judged.get(r["id"])
        codes = (j["codes"] if j else [r["code"]]) or [""]
        for code in codes:
            d = depts.get(code)
            if d is None:
                rows = off.get(code, [])
                d = depts[code] = {
                    "code": code, "name": rows[0]["name"] if rows else f"（對不上官方：{r['dept']}）",
                    "official": [{k: o[k] for k in ("gender", "quota", "check", "mult", "steps", "over")} for o in rows],
                    "order": oo.get(code, []), "summary": summary.get(code), "reports": []}
            h = jhash(j) if j else ""
            steps = J.parse_steps(off[code][0]["steps"]) if off.get(code) else []
            matches = list({(m["token"], m["step"]): m for m in J.min_matches(r["score"] + " " + r["subjects"], steps)}.values())
            d["reports"].append({
                "id": r["id"], "kind": r["kind"], "subjects": r["subjects"], "score": r["score"],
                "comment": r["comment"], "dept": r["dept"],
                "judge": {f: j[f] for f in JFIELDS} if j else None,
                "user": "ok" if j and ver.get(r["id"]) == h else ("changed" if r["id"] in ver and ver[r["id"]] != "-unverify-" else ""),
                "hash": h, "comments": comments.get(r["id"], []), "matches": matches,
                "warns": [w for w in warns if w.startswith(f"[{r['id']}]")]})
    flags = Counter(f for j in js for f in j["flags"].split(";") if f)
    return {"school": school, "depts": sorted(depts.values(), key=lambda d: d["code"] or "z"),
            "flags": dict(flags), "flag_names": J.FLAGS, "attention": sorted(J.ATTENTION),
            "total": len(reps), "judged": len(js)}
