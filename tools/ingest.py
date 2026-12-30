"""原始匯出（data/raw/<學年度>.csv）→ 乾淨資料（data/clean/<學年度>.csv）＋ 待人工確認清單（data/review/）。

    python tools/ingest.py            # 處理 data/raw/ 底下所有年度
    python tools/ingest.py 115        # 只處理 115

流程（每一列）：
  1. 依欄名關鍵字找出「學校、科系、採計科目、此分數屬於哪一種、成績」；email、時間戳記、留言欄一律丟掉。
  2. 學校、科系名稱正規化 → 對應校系代碼（先查人工對照表 data/mappings/dept_aliases.csv，再比對校系分則）。
  3. 成績文字交給 parse_scores 解析。
  4. 合理性檢查（級分範圍、科目是否為採計科目…），有問題就標 flags。
  5. 套用人工校正 data/overrides/<學年度>.csv（逐筆清理的結果都記在這裡，重跑不會被蓋掉）。
  6. 信心 ≥ 0.8、對到校系代碼、沒有 flags 的標 ok，其餘標 review，列進 data/review/<學年度>.csv。

原始檔永遠不改。data/raw/ 與 data/review/ 不進 git。
"""
from __future__ import annotations

import hashlib
import re
import sys
import unicodedata
from collections import Counter, defaultdict

from common import (
    CLEAN_FIELDS, DATA, combo_key, format_facts, format_scores, parse_combo, parse_facts,
    parse_scores_field, read_csv, sort_subjects, write_csv,
)
from parse_scores import parse_kind, parse_scores, parse_subjects

AUTO_OK = 0.8

# 欄名關鍵字（依序比對，先中先贏）
COLUMNS = {
    "school": ["學校", "校名"],
    "dept": ["科系", "校系", "學系", "系所", "系名"],
    "subjects": ["採計"],
    "kind": ["哪一種", "種類", "類型", "分數屬於"],
    "score": ["成績", "級分", "分數"],
}
DROP = ["email", "e-mail", "信箱", "郵件", "時間戳記", "timestamp", "想對", "學弟妹", "的話", "留言", "備註"]

SCHOOL_ALIASES = {
    "臺大": "國立臺灣大學", "台大": "國立臺灣大學", "政大": "國立政治大學", "清大": "國立清華大學",
    "交大": "國立陽明交通大學", "陽明交大": "國立陽明交通大學", "陽交大": "國立陽明交通大學",
    "成大": "國立成功大學", "師大": "國立臺灣師範大學", "臺師大": "國立臺灣師範大學", "中央": "國立中央大學",
    "中興": "國立中興大學", "興大": "國立中興大學", "中山": "國立中山大學", "中正": "國立中正大學",
    "北大": "國立臺北大學", "北科": "國立臺北科技大學", "北科大": "國立臺北科技大學", "臺科": "國立臺灣科技大學",
    "台科": "國立臺灣科技大學", "臺科大": "國立臺灣科技大學", "高醫": "高雄醫學大學", "北醫": "臺北醫學大學",
    "中國醫": "中國醫藥大學", "長庚": "長庚大學", "輔大": "輔仁大學", "東吳": "東吳大學", "淡江": "淡江大學",
    "逢甲": "逢甲大學", "海大": "國立臺灣海洋大學", "暨大": "國立暨南國際大學", "東華": "國立東華大學",
    "文化": "中國文化大學", "世新": "世新大學", "銘傳": "銘傳大學",
}


def norm(text: str) -> str:
    """全形轉半形、台→臺、去空白與標點。"""
    t = unicodedata.normalize("NFKC", text or "").replace("台", "臺")
    return re.sub(r"[\s·・,，、()（）\-－_/]+", "", t)


def norm_school(text: str) -> str:
    t = norm(text)
    return SCHOOL_ALIASES.get(t, t)


def norm_dept(text: str) -> str:
    t = norm(text)
    for suffix in ("學士學位學程", "學位學程", "學系", "系"):
        if t.endswith(suffix) and len(t) > len(suffix):
            return t[: -len(suffix)]
    return t


def map_columns(header):
    mapping, dropped = {}, []
    for col in header:
        low = col.lower()
        if any(k in low for k in DROP):
            dropped.append(col)
            continue
        for key, words in COLUMNS.items():
            if key not in mapping and any(w in col for w in words):
                mapping[key] = col
                break
    return mapping, dropped


def load_departments(year):
    """(norm_school, norm_dept) → row；以及 code → row。"""
    path = DATA / "departments" / f"{year}.csv"
    by_name, by_code = {}, {}
    if not path.exists():
        return by_name, by_code
    for row in read_csv(path):
        row["subjects_list"] = sort_subjects(row.get("subjects", "").split())
        by_code[row["code"]] = row
        by_name[(norm_school(row["school"]), norm_dept(row["name"]))] = row
    return by_name, by_code


def load_aliases():
    """人工對照：(學年度或 *, 原始學校, 原始科系) → 校系代碼"""
    path = DATA / "mappings" / "dept_aliases.csv"
    out = {}
    if path.exists():
        for row in read_csv(path):
            out[(row.get("year") or "*", norm_school(row["school_raw"]), norm_dept(row["dept_raw"]))] = row["code"].strip()
    return out


def load_overrides(year):
    path = DATA / "overrides" / f"{year}.csv"
    if not path.exists():
        return {}
    return {row["id"]: row for row in read_csv(path)}


def subsequence_score(q: str, t: str):
    ti, prev, score = 0, -2, 0.0
    for ch in q:
        i = t.find(ch, ti)
        if i < 0:
            return None
        score += 3 if i == prev + 1 else 1 - min(i - prev - 1, 8) * 0.2
        prev, ti = i, i + 1
    return score - 0.05 * len(t)


def match_dept(year, school_raw, dept_raw, by_name, aliases):
    """回傳 (代碼或 None, 說明)。"""
    s, d = norm_school(school_raw), norm_dept(dept_raw)
    for key in ((str(year), s, d), ("*", s, d)):
        if key in aliases:
            return aliases[key], "alias"
    if (s, d) in by_name:
        return by_name[(s, d)]["code"], "exact"
    # 同校裡找最像的系名（子序列比對，例如「資工」→「資訊工程」）
    cands = []
    for (cs, cd), row in by_name.items():
        if cs != s:
            continue
        sc = subsequence_score(d, cd)
        if sc is not None:
            cands.append((sc, row))
    cands.sort(key=lambda t: -t[0])
    if len(cands) == 1 or (len(cands) > 1 and cands[0][0] - cands[1][0] >= 1.5):
        return cands[0][1]["code"], f"fuzzy:{cands[0][1]['name']}"
    if cands:
        return None, "候選：" + "／".join(f"{r['code']} {r['name']}" for _, r in cands[:4])
    return None, "找不到校系"


def validate(parsed, official_subjects):
    flags = []
    if official_subjects:
        allowed = set(official_subjects)
        if "數A/B" in allowed:
            allowed |= {"數A", "數B"}
        for f in parsed["cutoffs"] + parsed["sums"]:
            if f["subj"] and not set(f["subj"]) <= allowed | {"數A/B"}:
                flags.append(f"科目不在採計內:{combo_key(f['subj'])}")
    if "數" in parsed["scores"] or any(f["subj"] and "數" in f["subj"] for f in parsed["cutoffs"] + parsed["sums"]):
        flags.append("數學未分A/B")
    if parsed["leftover"]:
        flags.append(f"未解析:{parsed['leftover']}")
    if not parsed["scores"] and not parsed["sums"] and not parsed["cutoffs"]:
        flags.append("沒有數字")
    return flags


def apply_override(row, ov):
    """人工校正：空白＝不改，「-」＝清空。"""
    for field in ("dept_code", "kind", "passed", "scores", "sums", "cutoffs", "status"):
        v = (ov.get(field) or "").strip()
        if v == "":
            continue
        row[field] = "" if v == "-" else v
    # 格式檢查：寫錯就讓它報錯，不要默默吞掉
    parse_facts(row["sums"])
    parse_facts(row["cutoffs"])
    parse_scores_field(row["scores"])
    row["parsed_by"] = "manual"
    row["confidence"] = 1.0
    row["flags"] = (ov.get("note") or "").strip()
    if not (ov.get("status") or "").strip():
        row["status"] = "ok" if row["dept_code"] else "review"
    return row


def ingest_year(year):
    raw_path = DATA / "raw" / f"{year}.csv"
    rows = read_csv(raw_path)
    if not rows:
        print(f"{year}：檔案是空的")
        return
    mapping, dropped = map_columns(list(rows[0].keys()))
    missing = [k for k in ("school", "dept", "score") if k not in mapping]
    if missing:
        sys.exit(f"{year}：找不到欄位 {missing}。現有欄名：{list(rows[0].keys())}")
    if any(k in c.lower() for c in dropped for k in ("email", "信箱", "時間戳記", "timestamp")):
        print(f"⚠ {year}：檔案裡還有 email／時間戳記欄，已忽略；建議從 data/raw 的檔案刪掉這些欄。")

    by_name, by_code = load_departments(year)
    aliases = load_aliases()
    overrides = load_overrides(year)
    clean, review = [], []
    stats = Counter()
    unmatched = Counter()

    for i, raw in enumerate(rows, start=1):
        rid = f"{year}-{i:04d}"
        school_raw = (raw.get(mapping["school"]) or "").strip()
        dept_raw = (raw.get(mapping["dept"]) or "").strip()
        text = (raw.get(mapping["score"]) or "").strip()
        subj_raw = (raw.get(mapping.get("subjects", ""), "") or "").strip()
        kind_raw = (raw.get(mapping.get("kind", ""), "") or "").strip()
        if not (school_raw or dept_raw or text):
            stats["空白列"] += 1
            continue

        code, how = match_dept(year, school_raw, dept_raw, by_name, aliases)
        official = by_code.get(code, {}).get("subjects_list") if code else None
        ctx = official or (parse_subjects(subj_raw) if subj_raw else None)
        kind = parse_kind(kind_raw) if kind_raw else None
        parsed = parse_scores(text, kind=kind, context_subjects=ctx)

        flags = validate(parsed, official)
        if not code:
            flags.insert(0, f"校系:{how}")
        elif how.startswith("fuzzy"):
            flags.append(f"校系模糊比對→{how[6:]}")
        if subj_raw and official and parse_subjects(subj_raw) and \
                combo_key(parse_subjects(subj_raw)) != combo_key(official):
            flags.append(f"回報採計({combo_key(parse_subjects(subj_raw))})≠官方({combo_key(official)})")

        notes = []
        if parsed["fail_at"]:
            notes.append(f"fail_at={parsed['fail_at']}")
        if parsed["multiplier"]:
            notes.append(f"mult={parsed['multiplier']:g}")
        notes += parsed["notes"]

        row = {
            "id": rid, "year": year, "dept_code": code or "",
            "school": school_raw, "dept_raw": dept_raw,
            "kind": kind or "",
            "passed": "" if parsed["passed"] is None else int(parsed["passed"]),
            "scores": format_scores(parsed["scores"]),
            "sums": format_facts(parsed["sums"]),
            "cutoffs": format_facts(parsed["cutoffs"]),
            "raw_text": text,
            "parsed_by": "rule",
            "confidence": round(parsed["confidence"], 2),
            "flags": "; ".join(flags),
            "notes": "; ".join(notes),
            "raw_hash": hashlib.sha1(f"{school_raw}|{dept_raw}|{text}".encode()).hexdigest()[:8],
        }
        auto_ok = parsed["confidence"] >= AUTO_OK and code and not flags
        row["status"] = "ok" if auto_ok else "review"
        stats["規則解析 ok" if auto_ok else "需人工確認"] += 1

        if rid in overrides:
            ov = overrides[rid]
            if ov.get("raw_hash") and ov["raw_hash"] != row["raw_hash"]:
                print(f"⚠ {rid}：人工校正對應的原文變了（列的順序可能改變），這筆校正先不套用")
            else:
                row = apply_override(row, ov)
                stats["人工校正"] += 1
        if not row["dept_code"]:
            unmatched[(school_raw, dept_raw)] += 1
        clean.append(row)
        if row["status"] == "review":
            review.append(row)

    fields = CLEAN_FIELDS + ["notes", "raw_hash"]
    write_csv(DATA / "clean" / f"{year}.csv", clean, fields)
    write_csv(DATA / "review" / f"{year}.csv", review, fields)
    write_csv(DATA / "review" / f"{year}-unmatched-depts.csv",
              [{"school_raw": s, "dept_raw": d, "count": n} for (s, d), n in unmatched.most_common()],
              ["school_raw", "dept_raw", "count"])

    total = len(clean)
    ok = sum(1 for r in clean if r["status"] == "ok")
    auto = stats["規則解析 ok"]
    print(f"{year}：{total} 筆｜自動解析 ok {auto}（{auto / total:.0%}）｜"
          f"人工校正 {stats['人工校正']}｜目前可用 {ok}（{ok / total:.0%}）｜待確認 {len(review)}｜"
          f"對不到校系 {sum(unmatched.values())} 筆（{len(unmatched)} 種寫法）")
    if not by_name:
        print(f"   （還沒有 data/departments/{year}.csv 校系分則表，所以全部對不到校系代碼）")
    if dropped:
        print(f"   忽略的欄位：{dropped}")
    top = Counter(f.split(":")[0] for r in review for f in r["flags"].split("; ") if f)
    if top:
        print("   待確認原因：" + "、".join(f"{k} {v}" for k, v in top.most_common(6)))


def main():
    years = sys.argv[1:] or sorted(p.stem for p in (DATA / "raw").glob("*.csv") if p.stem.isdigit())
    if not years:
        print("data/raw/ 裡沒有檔案。請把各年度匯出的 CSV 命名為 111.csv … 115.csv 放進去。")
        return
    for y in years:
        ingest_year(int(y))


if __name__ == "__main__":
    main()
