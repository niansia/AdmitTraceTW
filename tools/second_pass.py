"""讀取本機逐列覆核。鎖定當時五欄與留言版本，避免換表後按錯誤列號套用。"""

from __future__ import annotations

import hashlib
import json
import re

from common import SUBJECTS, read_csv
from form_evidence import Evidence, norm
from standards import combos


def check_text(text):
    if (
        not isinstance(text, str)
        or not text.strip()
        or re.search(
            r"[@＠]|https?://|www\.|<[a-z/!]|[\x00-\x08\x0b\x0c\x0e-\x1f]|\d{4}|(?:\d{1,3}[- ]?){7}|(?:國文?|英文?|數[AB]?|自然|社會|總級)\s*\d{2}|\d+\s*級",
            text,
            re.IGNORECASE,
        )
    ):
        raise ValueError("公開留言含未核准的內容")
    return text


def indexed(paths, year):
    result = {}
    for path in paths:
        for r in read_csv(path):
            if int(r["year"]) != year:
                continue
            i = int(r["row"])
            if i in result:
                raise ValueError(f"{year} 第 {i} 列有重複判讀")
            result[i] = r
    return result


class Batch:
    def __init__(self, data, year):
        base = data / "review/baseline-3803"
        forms = data / "raw/forms"
        self.old = {}
        self.comments = {}
        self.approved = {}
        self.notes = {}
        self.unmatched = {}
        self.extra = {}
        self.corrections = {}
        self.followup = {}
        self.prior_run = {}
        self.holds = {}
        self.revisit = {}
        self.extra_holds = {}
        file = base / "manifest.json"
        if not file.exists():
            if (base / f"{year}.csv").exists() or (forms / f"advice/{year}.json").exists():
                raise ValueError("缺少快照核對檔，請核對來源後再套用覆核紀錄")
            return
        hashes = json.loads(file.read_text(encoding="utf-8"))[str(year)]
        for name in (f"{year}.csv", f"advice/{year}.json"):
            content = (forms / name).read_bytes().replace(b"\r\n", b"\n")
            if hashlib.sha256(content).hexdigest() != hashes[name]:
                raise ValueError(f"{year} 來源已變更，請先核對表單與留言列號")
        self.old = {int(r["row"]): r for r in read_csv(base / f"{year}.csv")}
        self.comments = {
            int(k): v
            for k, v in json.loads((forms / f"advice/{year}.json").read_text(encoding="utf-8")).items()
        }
        self.notes = indexed(base.glob(f"notes{year}*.csv"), year)
        self.extra = indexed([base / "notes_comment.csv"], year)
        self.corrections = indexed([base / "corrections.csv"], year)
        follow = data / "review/baseline-2053"
        if follow.exists():
            self.prior_run = {int(r["row"]): r for r in read_csv(follow / f"{year}.csv")}
            self.followup = indexed([follow / f"pass{year}.csv"], year)
            self.holds = indexed([follow / "exceptions.csv"], year)
            pending = {i for i, r in self.prior_run.items() if r["status"] == "review"}
            if self.followup.keys() != pending or self.prior_run.keys() != self.old.keys():
                raise ValueError(f"{year} 待查覆核與舊版列號不一致")
            for i, change in self.followup.items():
                if change["action"] not in ("keep", "revise", "exclude") or not change["note"].strip():
                    raise ValueError(f"{year} 第 {i} 列缺少覆核說明")
                if change["code"]:
                    self.corrections[i] = {**change, "action": "remap"}
        self.unmatched = indexed([base / "unmatched_notes.csv"], year)
        self.approved = indexed([base / f"advice{year}.csv"], year)
        more = base / "more_advice.csv"
        if more.exists():
            self.approved.update(indexed([more], year))
        if self.approved.keys() != self.comments.keys() or not self.comments.keys() <= self.old.keys():
            raise ValueError(f"{year} 留言與原表未一一對齊")
        if (
            not (self.notes.keys() | self.extra.keys() | self.unmatched.keys() | self.corrections.keys())
            <= self.old.keys()
        ):
            raise ValueError(f"{year} 覆核含未知列號")
        for i, decision in self.approved.items():
            if decision["text"] and check_text(decision["text"]) not in self.comments[i]:
                raise ValueError(f"{year} 第 {i} 列非原文或原文節錄")
        directory = data / "review/recheck1693"
        if (directory / f"baseline/{year}.csv").exists():
            from revisit_early import run as early
            from revisit_late import run as late

            baseline = {int(r["row"]): r for r in read_csv(directory / f"baseline/{year}.csv")}
            decisions = [d for d in (early if year <= 113 else late)() if d["year"] == year]
            self.revisit = {d["row"]: d for d in decisions}
            if (len(decisions) != len(self.revisit) or baseline.keys() != self.old.keys()
                    or self.revisit.keys() != {i for i, r in baseline.items() if r["status"] == "review"}):
                raise ValueError(f"{year} 本輪待核清單不完整")
            self.extra_holds = indexed([directory / "exceptions.csv"], year)
            for i, d in self.extra_holds.items():
                if (i not in baseline or d["code"] != baseline[i]["code"] or not d["note"].strip()
                        or baseline[i]["status"] != "accepted" or d["action"] != "hold"):
                    raise ValueError(f"{year} 第 {i} 列補充覆核未對齊")

    def evidence(self, r, code, order):
        i = r["row"]
        latest = self.revisit.get(i)
        if latest and latest["action"] == "revise":
            rev = latest["revision"]
            if rev["code"] != code:
                raise ValueError("本輪更正校系不符")
            return Evidence(**{k:rev[k] for k in ("own", "outcome", "claims", "minimum", "mentions_over")})
        change = self.followup.get(i, {})
        if change.get("action") == "revise":
            d = change
        else:
            d = self.extra.get(i) or self.notes.get(i)
            if not d or not any(d[k] for k in ("claims", "own", "minimum")) or "不確定本人" in d["note"]:
                return None
            if self.old[i]["code"] and code != self.old[i]["code"]:
                return None
        claims = combos(d["claims"])
        own = combos(d["own"])
        minimum = combos(d["minimum"])
        source = norm("，".join([r["score"], r["subjects"], self.comments.get(i, "")]))
        for s, v in own + minimum + claims:
            written = (
                str(v) in source
                or (v == 15 and "滿" in source)
                or {9: "九", 10: "十", 14: "十四"}.get(v, "#未指定#") in source
            )
            if not written or not s <= set(SUBJECTS) or type(v) is not int or v > len(s) * 15:
                raise ValueError(f"{r['year']} 第 {i} 列判讀與來源不符")
        if d["outcome"] not in ("", "沒過", "過"):
            raise ValueError("本人通過狀態與級分不一致")
        order = order or []
        e = Evidence(
            own=own,
            outcome=d["outcome"] if own else "",
            minimum=minimum,
            mentions_over=bool(claims),
            claims=[(s, v, order.index(s) + 1 if s in order else 0) for s, v in claims],
        )
        if self.corrections.get(i, {}).get("action") == "hold":
            e.issues.append("留言與成績欄矛盾")
        if len(claims) > 1 and not order:
            e.issues.append("多項回報缺少分則順序")
        if re.search("外加|原住民|原民|離島|繁星|特殊選才|願景", r["score"] + r["subjects"]):
            e.issues.append("特殊身分或管道")
        return e

    def annotate(self, a, r):
        i = r["row"]
        old = self.old.get(i, {})
        decision = self.approved.get(i, {})
        note = (self.corrections.get(i) or self.extra.get(i) or self.notes.get(i) or {}).get("note", "")
        if not a["code"]:
            note = self.unmatched.get(i, {}).get("note", note)
        elif old and old["code"] != a["code"] and i not in self.extra and i not in self.corrections:
            note = "重新配對校系，依新分組核對。" + a["match"]
        if old.get("status") == "review" and not note:
            raise ValueError(f"{r['year']} 第 {i} 列遺漏覆核")
        change = self.followup.get(i) or self.holds.get(i, {})
        last = self.revisit.get(i, {})
        if last.get("action") == "revise":
            change = {}
        if i in self.extra_holds:
            change = self.extra_holds[i]
        if change.get("action") == "exclude":
            a.update(status="excluded", reasons=["覆核排除", *a["reasons"]])
        if change.get("action") == "hold":
            a.update(status="review", reasons=["級分或科目歸屬待查", *a["reasons"]])
            a["claims"] = []
        a.update(
            recheck=last.get("reason", self.extra_holds.get(i, {}).get("note", "")),
            revisit_action=last.get("action", ""),
            previous_status=self.prior_run.get(i, {}).get("status", ""),
            followup=change.get("note", ""),
            old_status=old.get("status", ""),
            old_code=old.get("code", ""),
            note=note,
            comment=self.comments.get(i, ""),
            excerpt=decision.get("text", ""),
            publication=decision.get("reason", ""),
        )
