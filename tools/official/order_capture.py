"""從使用者在甄選會「校系分則詳細資料」頁擷取的文字，找出每個校系的「同級分(分數)超額篩選方式」。

擷取方式（都是使用者自己打開的頁面，程式不會去連甄選會）：
- 書籤「擷取這一頁」：把目前頁面的網址＋文字存在瀏覽器裡；「匯出」再一次複製成 JSON（[{u, t}, …]）。
- 或是在詳細資料頁按 Ctrl+A、Ctrl+C，直接貼純文字（可以好幾頁連在一起）。
找到的結果先給使用者看，按「存入」才寫進 data/official/over_order/<年>.txt（原始紀錄），再重建 .csv。
"""
from __future__ import annotations

import json
import re
import sys
import unicodedata
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
sys.path.insert(0, str(Path(__file__).resolve().parent))
from common import DATA, read_csv  # noqa: E402
import over_order as OO  # noqa: E402

MARK = OO.MARK
# 詳細資料表格裡「同級分(分數)超額篩選方式」下一列的標題（遇到就停）
NEXT_LABELS = ("備註", "備　註", "指定項目", "甄選總成績", "學測", "篩選倍率")


def _norm(s: str) -> str:
    return unicodedata.normalize("NFKC", s or "")


def official_rows(year):
    out = {}
    for r in read_csv(DATA / "official" / f"{year}.csv"):
        out.setdefault(r["code"], r)
    return out


def pages_from_input(text: str) -> list[dict]:
    """書籤匯出的 JSON，或貼上的純文字（每遇到一次 MARK 算一頁）。"""
    text = text.strip()
    if text.startswith("["):
        try:
            return [{"url": p.get("u", ""), "text": p.get("t", "")} for p in json.loads(text)]
        except (json.JSONDecodeError, AttributeError):
            pass
    # 純文字可能好幾頁連在一起：第 k 頁＝上一個 MARK 之後到下一個 MARK 之前。
    # 代碼、名稱都只在這一頁的 MARK 前面找，而且取最靠近 MARK 的，所以前一頁剩下的內容不會干擾。
    t = _norm(text)
    idx = [m.start() for m in re.finditer(re.escape(MARK), t)]
    pages = []
    for k, i in enumerate(idx):
        start = idx[k - 1] + len(MARK) if k else 0
        end = idx[k + 1] if k + 1 < len(idx) else len(t)
        pages.append({"url": "", "text": t[start:end]})
    return pages


def extract_body(text: str) -> str | None:
    """MARK 後面那一格的內容。"""
    t = _norm(text)
    i = t.find(MARK)
    if i < 0:
        return None
    rest = t[i + len(MARK):].lstrip(" \t:：")
    lines = []
    for line in rest.split("\n"):
        s = line.strip()
        if not s:
            if lines:
                break
            continue
        if lines and (s.startswith(NEXT_LABELS) or not re.match(r"^([一二三四五六七八九十]+、|\(?無\)?$|學測)", s)):
            break
        lines.append(s)
    return " ".join(lines).strip() or None


def find_code(page: dict, off: dict) -> str | None:
    """網址或內文裡的 6 位數校系代碼（要是官方有的代碼）；有好幾個時取最靠近 MARK 前面的。"""
    for m in re.finditer(r"(?<!\d)(\d{6})(?!\d)", page["url"]):
        if m.group(1) in off:
            return m.group(1)
    t = _norm(page["text"])
    stop = t.find(MARK) if MARK in t else len(t)
    hits = [m.group(1) for m in re.finditer(r"(?<!\d)(\d{6})(?!\d)", t[:stop]) if m.group(1) in off]
    return hits[-1] if hits else None


def find_by_name(page: dict, off: dict) -> str | None:
    """沒有代碼時：MARK 前面出現的系名，取最靠近 MARK 的（同位置取較長的，「中國文學系」不會被「文學系」搶走）。"""
    t = OO.norm(page["text"])
    stop = t.find(OO.norm(MARK)) if OO.norm(MARK) in t else len(t)
    head = t[:stop]
    best, best_key = None, None
    for code, r in off.items():
        nm = OO.norm(r["name"])
        if not nm or OO.norm(r["school"]) not in head:
            continue
        pos = head.rfind(nm)
        if pos < 0:
            continue
        key = (pos + len(nm), len(nm))
        if best_key is None or key > best_key:
            best, best_key = code, key
    return best


def parse(year, text: str) -> list[dict]:
    off = official_rows(year)
    have = OO.load(year)
    out = []
    for p in pages_from_input(text):
        body = extract_body(p["text"])
        code = find_code(p, off) or find_by_name(p, off)
        e = {"code": code or "", "school": off[code]["school"] if code else "", "name": off[code]["name"] if code else "",
             "body": body or "", "items": [], "status": "ok", "msg": ""}
        if body is None:
            e["status"], e["msg"] = "unparsed", "這一頁找不到「同級分(分數)超額篩選方式」"
        elif not code:
            e["status"], e["msg"] = "unmatched", "找不到校系代碼或名稱"
        else:
            if OO.NONE_RE.fullmatch(body):
                e["items"] = []
            else:
                raws = OO.split_items(body)
                e["items"] = [{"raw": r, "subjects": OO.parse_item(r) or "?"} for r in raws]
                if not raws or any(i["subjects"] == "?" for i in e["items"]):
                    e["status"], e["msg"] = "unparsed", "有項目看不懂，請檢查"
            if code in have and e["status"] == "ok":
                e["status"], e["msg"] = "exists", "已經有了（存入會略過）"
        out.append(e)
    return out


def save(year, entries: list[dict]) -> tuple[int, list[str]]:
    """把確認過的項目用原本貼上的格式加到 <年>.txt，重建 csv。"""
    have = OO.load(year)
    off = official_rows(year)
    path = DATA / "official" / "over_order" / f"{year}.txt"
    lines = []
    for e in entries:
        code = e.get("code")
        if not code or code in have or code not in off or e.get("status") not in ("ok",):
            continue
        r = off[code]
        lines.append(f"{r['school']}{r['name']} {MARK}\t{e['body']}")
        have[code] = []
    if lines:
        with open(path, "a", encoding="utf-8") as f:
            f.write("\n".join(lines) + "\n")
    rows, problems, _ = OO.build(year)
    return len(lines), problems


def todo(year) -> list[dict]:
    """每間學校：有超篩、有考生回報、還沒有超篩順序的校系（優先）；以及有超篩但沒回報的。"""
    sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "reports"))
    import reports as R
    off_all = R.official(year)
    have = OO.load(year)
    reps = R.match_codes(R.load(year), year)
    nrep = {}
    for r in reps:
        if r["code"]:
            nrep[r["code"]] = nrep.get(r["code"], 0) + 1
    schools: dict[str, dict] = {}
    for code, rs in sorted(off_all.items()):
        o = rs[0]
        s = schools.setdefault(o["school"], {"school": o["school"], "prefix": code[:3], "need": [], "later": [], "done": 0})
        if code in have:
            s["done"] += 1
            continue
        if not any(x["over"] == "1" for x in rs):
            continue
        item = {"code": code, "name": o["name"], "reports": nrep.get(code, 0)}
        (s["need"] if item["reports"] else s["later"]).append(item)
    return sorted(schools.values(), key=lambda s: (-len(s["need"]), s["prefix"]))
