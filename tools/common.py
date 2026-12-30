"""共用常數與小工具：科目、組合字串、篩選關卡、CSV 讀寫。

整條管線（ingest → aggregate → build）都用同一套寫法：

- 科目代號：國 英 數A 數B 自 社，另有「數A/B」表示數A、數B 擇一（取較高者）。
- 組合字串：「國+英+數A+自」。
- 關卡字串（clean CSV 的 cutoffs 欄）：「ratio:英+數A=27; over1:國+英+數A=41」，
  科目不明寫「?」，例如「over:?=41」。
- 個人級分（scores 欄）：「國14 英13 數A12 自15」。
"""
from __future__ import annotations

import csv
import re
import sys
from pathlib import Path

# Windows 主控台預設不是 UTF-8，印中文會變亂碼
for _stream in (sys.stdout, sys.stderr):
    if hasattr(_stream, "reconfigure"):
        _stream.reconfigure(encoding="utf-8")

ROOT = Path(__file__).resolve().parent.parent
DATA = ROOT / "data"
SITE = ROOT / "site"
DIST = ROOT / "dist"

SUBJECTS = ["國", "英", "數A", "數B", "自", "社"]
SUBJECT_ORDER = {s: i for i, s in enumerate(["國", "英", "數A", "數A/B", "數B", "數", "自", "社"])}
SUBJECT_NAMES = {
    "國": "國文", "英": "英文", "數A": "數學A", "數B": "數學B",
    "自": "自然", "社": "社會", "數A/B": "數學A/B 擇一", "數": "數學",
}

# 關卡：順序即篩選順序
STAGE_ORDER = ["ratio", "over1", "over2", "over3", "min"]
STAGE_NAMES = {
    "ratio": "倍率篩選",
    "over": "超額篩選",
    "over1": "超額篩選一",
    "over2": "超額篩選二",
    "over3": "超額篩選三",
    "over4": "超額篩選四",
    "over5": "超額篩選五",
    "over6": "超額篩選六",
    "min": "通過者最低總和",
}
STAGE_SHORT = {
    "ratio": "倍率", "over": "超篩", "over1": "超篩一", "over2": "超篩二",
    "over3": "超篩三", "min": "最低總和",
}

# 公布門檻：n 小於這個數不顯示分布（個資保護）
MIN_N = 3
# 已確認：n ≥ CONFIRM_N 且一致率 ≥ CONFIRM_AGREE
CONFIRM_N = 3
CONFIRM_AGREE = 0.6

# 18 學群（ColleGo!）→ 網址用的短代碼
GROUPS = [
    ("資訊", "it"), ("工程", "engineering"), ("數理化", "science"),
    ("醫藥衛生", "medical"), ("生命科學", "life"), ("生物資源", "bio"),
    ("地球與環境", "earth"), ("建築與設計", "design"), ("藝術", "arts"),
    ("社會與心理", "social"), ("大眾傳播", "media"), ("外語", "languages"),
    ("文史哲", "humanities"), ("教育", "education"), ("法政", "law"),
    ("管理", "management"), ("財經", "finance"), ("遊憩與運動", "sports"),
]
GROUP_SLUG = dict(GROUPS)


def sort_subjects(subj):
    return sorted(dict.fromkeys(subj), key=lambda s: SUBJECT_ORDER.get(s, 99))


def combo_key(subj) -> str:
    """["英","國"] → "國+英"；None → "?"。"""
    if not subj:
        return "?"
    return "+".join(sort_subjects(subj))


def combo_label(subj) -> str:
    """給人看的短寫法：國英數A自。"""
    if not subj:
        return "採計科目"
    return "".join(sort_subjects(subj))


def parse_combo(text: str):
    text = text.strip()
    if text in ("", "?", "*"):
        return None
    return sort_subjects(t.strip() for t in text.split("+") if t.strip())


_SCORE_RE = re.compile(r"(數A/B|數A|數B|國|英|自|社|數)\s*(\d{1,2})")


def format_scores(scores: dict) -> str:
    return " ".join(f"{s}{scores[s]}" for s in sort_subjects(scores))


def parse_scores_field(text: str) -> dict:
    return {m.group(1): int(m.group(2)) for m in _SCORE_RE.finditer(text or "")}


def format_facts(facts) -> str:
    """[{"stage":"ratio","subj":[...],"value":27}] → "ratio:英+數A=27; …"。"""
    parts = []
    for f in facts:
        stage = f.get("stage") or ""
        prefix = f"{stage}:" if stage else ""
        parts.append(f"{prefix}{combo_key(f.get('subj'))}={f['value']}")
    return "; ".join(parts)


_FACT_RE = re.compile(r"^(?:(\w+):)?\s*([^=]+?)\s*=\s*(\d+)$")


def parse_facts(text: str):
    out = []
    for part in (text or "").split(";"):
        part = part.strip()
        if not part:
            continue
        m = _FACT_RE.match(part)
        if not m:
            raise ValueError(f"看不懂的關卡寫法：{part!r}")
        out.append({"stage": m.group(1) or None, "subj": parse_combo(m.group(2)), "value": int(m.group(3))})
    return out


def format_screening(steps) -> str:
    """[{"subj":["英"],"mult":4}] → "英:4; 英+數A+自:2"。"""
    return "; ".join(f"{combo_key(s['subj'])}:{s['mult']:g}" for s in steps)


def parse_screening(text: str):
    steps = []
    for part in (text or "").split(";"):
        part = part.strip()
        if not part:
            continue
        combo, _, mult = part.rpartition(":")
        steps.append({"subj": parse_combo(combo), "mult": float(mult)})
    return steps


def parse_order(text: str):
    """超額篩選順序："國+英+數A+自; 數A; 英" → [[...], ["數A"], ["英"]]。"""
    return [parse_combo(p) for p in (text or "").split(";") if p.strip()]


def subject_sum(scores: dict, subj):
    """依組合加總；缺科回傳 None。數A/B 取兩者較高。"""
    if not subj:
        return None
    total = 0
    for s in subj:
        if s == "數A/B":
            vals = [scores[k] for k in ("數A", "數B") if k in scores]
            if not vals:
                return None
            total += max(vals)
        elif s in scores:
            total += scores[s]
        else:
            return None
    return total


def read_csv(path: Path):
    with open(path, encoding="utf-8-sig", newline="") as f:
        return list(csv.DictReader(f))


def write_csv(path: Path, rows, fields):
    path.parent.mkdir(parents=True, exist_ok=True)
    with open(path, "w", encoding="utf-8-sig", newline="") as f:
        w = csv.DictWriter(f, fieldnames=fields, extrasaction="ignore")
        w.writeheader()
        w.writerows(rows)


DEPT_FIELDS = ["year", "code", "school", "name", "group", "subjects", "screening", "over_order", "quota"]
CLEAN_FIELDS = [
    "id", "year", "dept_code", "school", "dept_raw", "kind", "passed",
    "scores", "sums", "cutoffs", "raw_text", "parsed_by", "confidence", "status", "flags",
]
