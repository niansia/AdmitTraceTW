"""超篩回報白名單。前端只供提示，收件時須重新依可信的當年資料檢查。"""

from __future__ import annotations

import json
import re
from datetime import datetime, timedelta, timezone
from urllib.parse import urlsplit

from common import DATA, SUBJECTS, combo_key, read_csv
from standards import limits, possible, report_key, rules

# 每筆只登記結果備註實際列明的那一項，不蒐集個人級分或自由文字。
FORMAT = "admittrace.over.v2"
YEAR = 116
OPENS = datetime(2027, 3, 30, 9, tzinfo=timezone(timedelta(hours=8)))
# 線上待審資料的保存天數。收件端照這個數字刪除，隱私說明也寫同一個數字。
KEEP_DAYS = 90
BOARD_DAYS = 365  # 留言板一整串多久沒有動靜就刪除
HIDDEN_DAYS = 14  # 站長隱藏的留言，幾天內可以恢復
IMAGE_DAYS = 14  # 檢舉附的截圖，站長沒處理時最多留幾天
SCHEDULE = "https://rd.asia.edu.tw/var/file/2/1002/img/907494675.pdf#page=1"
REASONS = {
    "unknown": "本站尚未核對這個系組當年的超篩順序，暫不收件。",
    "special": "這個系組有特殊項目或倍率資料不完整，暫不收件。",
    "none": "依當年篩選標準，這個系組沒有進行同級分超額篩選。",
    "fixed": "已核對的比序在末關同分時皆為固定值，沒有可另填的超篩門檻。",
}


def entry(dept, year, panel):
    """在已核對的校系頁按年重建規則，避免以最新年度的六碼回填舊年。"""
    ratios = [s for s in panel["stages"] if s["stage"] == "ratio"]
    order = panel["over_order"]
    source = panel["order_url"] or ""
    row = {
        "school": dept["school"],
        "name": dept["name"],
        "code": panel["code"],
        "official": panel["url"],
        "page": dept["code"],
        "items": [],
    }
    if urlsplit(source).scheme in {"https", "http"}:
        row["orderUrl"] = source
    if panel["over"] is not True:
        reason = "none" if panel["over"] is False else "unknown"
    elif panel["incomplete"] or not ratios:
        reason = "special"
    elif not order or not panel["order_known"] or not row.get("orderUrl"):
        reason = "unknown"
    elif any(not s or not set(s) <= set(SUBJECTS) for s in order):
        reason = "special"
    else:
        steps = ";".join(f"{combo_key(s['subj'])}={s['value']}" for s in ratios)
        options = tuple(
            rules({"year": year, "steps": steps, "check": panel["check"]}, tie=True)
        )
        if not possible(options):
            raise ValueError(f"{year} {report_key(panel)} 官表條件矛盾")
        reason = "fixed"
        row["last"] = [combo_key(ratios[-1]["subj"]), ratios[-1]["value"]]
        for index, subjects in enumerate(order, 1):
            key = frozenset(subjects)
            lo, hi = limits(options, key)
            if lo == hi:
                continue
            # 逐個檢查整數可行性，不能只比較不同科目組合的兩個總分。
            values = [v for v in range(lo, hi + 1) if possible(options, [(key, v)])]
            if len(values) > 1:
                row["items"].append([index, combo_key(key), values])
    if not row["items"]:
        row["reason"] = REASONS[reason]
    return row


def submission_index(model, year):
    rows = {}
    for dept in model["depts"].values():
        panel = dept["years"].get(year)
        if panel is None:
            continue
        key = report_key(panel)
        if key in rows:
            raise ValueError(f"{year} {key} 回報識別碼重複")
        rows[key] = entry(dept, year, panel)
    return {"year": year, "format": FORMAT, "rows": rows}


def active_index(model):
    """116 放榜前只有簡章校系，不能借用 115 的代碼、比序或預測門檻。"""
    if YEAR in model.get("audit", {}):
        return submission_index(model, YEAR)
    rows = {}
    for r in read_csv(DATA / f"placement/settings_{YEAR}.csv"):
        code = r["code"]
        if (
            r["year"] != str(YEAR)
            or not re.fullmatch(r"[0-9]{6}", code)
            or code in rows
            or not code.startswith(r["school_code"])
            or not r["school"]
            or not r["name"]
        ):
            raise ValueError("當年簡章系組缺漏或重複")
        rows[code] = {k: r[k] for k in ("school", "name", "code")}
    if not rows:
        raise ValueError("缺少當年簡章")
    return {"year": YEAR, "format": FORMAT, "provisional": True, "rows": rows}


def parse_record(raw):
    """檔案不帶姓名、網址、判讀、核准旗標或答案卡。拒收重複欄位。"""

    def unique(pairs):
        obj = dict(pairs)
        if len(obj) != len(pairs):
            raise ValueError("重複欄位")
        return obj

    if len(raw) > 2048:
        raise ValueError("檔案過大")
    try:
        record = json.loads(raw.decode("utf-8"), object_pairs_hook=unique)
    except (UnicodeError, json.JSONDecodeError, RecursionError) as exc:
        raise ValueError("回報格式無法辨認") from exc
    fields = {
        "format",
        "year",
        "key",
        "step",
        "subjects",
        "value",
        "source",
        "consent",
        "receipt",
    }
    if type(record) is not dict or record.keys() != fields:
        raise ValueError("回報欄位不符")
    if (
        record["format"] != FORMAT
        or record["source"] != "own_over_note"
        or record["consent"] is not True
    ):
        raise ValueError("請核對個人結果備註並確認授權")
    if any(type(record[k]) is not int for k in ("year", "step", "value")):
        raise ValueError("年度、項次與級分必須是整數")
    if any(not isinstance(record[k], str) for k in ("key", "subjects")):
        raise ValueError("校系或科目格式不符")
    if not isinstance(record["receipt"], str) or not re.fullmatch(
        r"[0-9a-f]{32}", record["receipt"]
    ):
        raise ValueError("缺少有效的單次回報編號")
    parts = record["subjects"].split("+")
    if (
        not set(parts) <= set(SUBJECTS)
        or len(set(parts)) != len(parts)
        or combo_key(parts) != record["subjects"]
        or not 0 <= record["value"] <= 15 * len(parts)
        or not 0 <= record["step"] <= 20
    ):
        raise ValueError("科目、項次或級分超出範圍")
    return record


def validate(raw, indices, *, now=None):
    record = parse_record(raw)
    if record["year"] != YEAR or (now or datetime.now(timezone.utc)) < OPENS:
        raise ValueError("此學年度不在回報期間")
    index = indices.get(record["year"])
    if not index or index["year"] != record["year"]:
        raise ValueError("尚未開放該學年度")
    row = index["rows"].get(record["key"])
    if not record["step"]:
        # 放榜當天下載的暫存檔可能在官表上線後才交到管理者手中。
        # 僅收進待審，仍須由 inspect_candidate 唯一比對校系、項次與分數。
        if not re.fullmatch(r"[0-9]{6}", record["key"]):
            raise ValueError("請核對當年六碼代碼")
        return record
    if index.get("provisional"):
        raise ValueError("當年官表尚未核對，項次必須留待覆核")
    if row is None:
        raise ValueError("查無該年度校系或分列")
    for step, subjects, values in row["items"]:
        if (step, subjects) == (record["step"], record["subjects"]):
            if record["value"] not in values:
                raise ValueError("與當年檢定、倍率或末關同分條件不符")
            return record
    raise ValueError("分則未核定此項，或該項不是可回報的超篩門檻")
