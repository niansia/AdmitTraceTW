"""考生回報（Google 表單「115 超篩統計」）讀取與對應官方校系。

原始檔：data/raw/115超篩統計_公開版回覆.xlsx 的「整理版回覆_公開」分頁（不進 git）。
每筆回報用內容算出固定的 id（時間戳記、學校、系名、科目、種類、成績），
使用者重新匯出或排序都不會變；完全相同的兩筆加上 -2、-3 區分。

這支只讀不改：判讀結果另外寫在 data/reports/judge/<年>.csv（逐筆人工判讀）。
"""
from __future__ import annotations

import hashlib
import sys
import unicodedata
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
from common import DATA, read_csv  # noqa: E402

RAW = {115: DATA / "raw" / "115超篩統計_公開版回覆.xlsx"}
SHEET = "整理版回覆_公開"
# 表單欄位（依欄位標題的關鍵字找，不靠欄位順序）
COLS = {"time": "時間戳記", "school": "學校", "dept": "申請的科系名稱", "subjects": "採計科目",
        "kind": "此分數屬於哪一種", "score": "你/妳的成績", "comment": "想對往後幾屆學弟妹說的話"}


def norm(s) -> str:
    s = unicodedata.normalize("NFKC", str(s or "")).replace(" ", "").replace("台", "臺")
    return s.replace("（", "(").replace("）", ")")


def _cell(v) -> str:
    if v is None:
        return ""
    if isinstance(v, float) and v.is_integer():
        return str(int(v))          # 表單把「32」存成 32.0
    return str(v).strip()


def load(year: int = 115) -> list[dict]:
    import openpyxl
    wb = openpyxl.load_workbook(RAW[year], read_only=True)
    rows = list(wb[SHEET].iter_rows(values_only=True))
    head = [str(h or "") for h in rows[0]]
    col = {}
    for key, kw in COLS.items():
        hit = [i for i, h in enumerate(head) if kw in h]
        if key == "school":      # 「學校」也出現在「學校類別」「__學校排序」
            hit = [i for i, h in enumerate(head) if h == "學校"]
        if len(hit) != 1:
            raise SystemExit(f"找不到欄位「{kw}」（或不只一欄）：{head}")
        col[key] = hit[0]
    out, seen = [], {}
    for n, r in enumerate(rows[1:], 2):
        if not any(v not in (None, "") for v in r):
            continue
        rec = {k: _cell(r[i]) for k, i in col.items()}
        key = "|".join(rec[k] for k in ("time", "school", "dept", "subjects", "kind", "score"))
        h = hashlib.sha1(key.encode("utf-8")).hexdigest()[:8]
        seen[h] = seen.get(h, 0) + 1
        rec["id"] = h if seen[h] == 1 else f"{h}-{seen[h]}"
        rec["xlsx_row"] = n
        out.append(rec)
    return out


def official(year: int = 115) -> dict[str, list[dict]]:
    """{校系代碼: [官方列…]}（同一代碼可能因性別或主修分成好幾列）"""
    out: dict[str, list[dict]] = {}
    for r in read_csv(DATA / "official" / f"{year}.csv"):
        out.setdefault(r["code"], []).append(r)
    return out


def match_codes(reports, year: int = 115):
    """學校＋系名完全相同（正規化後）就對上；對不上的 code 留空，之後人工判斷組別。"""
    idx = {}
    for code, rs in official(year).items():
        idx.setdefault((norm(rs[0]["school"]), norm(rs[0]["name"])), code)
    for r in reports:
        r["code"] = idx.get((norm(r["school"]), norm(r["dept"])), "")
    return reports
