"""本機執行 python tools/check_release.py。離線重播五年資料，僅輸出上線前複核清單。"""

from __future__ import annotations

import json
import re
import tempfile
from collections import defaultdict
from pathlib import Path

import audit
from common import read_csv
from form_evidence import norm


def _line(year, item, refs):
    gender = item["分列"]
    suffix = f"（{gender}）" if gender in {"男", "女"} else ""
    department = f"{item['校系代碼']} {item['學校']} {item['系組']}{suffix}".replace("|", "｜")
    return f"| {year} | {department} | {item['超篩項次']} | {item['科目']} | {item['一致筆數']} | {refs} |"


def _items(directory, year):
    rows = {int(r["row"]): r for r in read_csv(directory / f"{year}.csv")}
    for item in read_csv(directory / f"{year}-evidence.csv"):
        if item["狀態"] not in {"單筆參考", "兩筆一致", "比序已核", "比序待核"}:
            continue
        groups = defaultdict(list)
        routes = []
        for i in map(int, item["原表列號"].split("、")):
            row = rows[i]
            code = row.get("claim_code") or row["code"]
            if row["status"] != "accepted" or code != item["校系代碼"] or code not in row["code"].split("|"):
                raise ValueError(f"{year} 原表第 {i} 列與公開佐證不符")
            if row["previous"] and row["route"] in {"above", "below"}:
                label = "高於末關" if row["route"] == "above" else "未達檢定或倍率"
                routes.append(f"{i}（{label}）")
            # 僅在同一公開項目內找相似文字，不推斷是否同一人。
            key = re.sub(r"[\W_]+", "", norm(row["score"]))
            if key:
                groups[key].append(i)

        if routes:
            yield "route", _line(year, item, "、".join(routes))
        duplicates = ["、".join(map(str, group)) for group in groups.values() if len(group) > 1]
        if duplicates:
            yield "duplicate", _line(year, item, "；".join(duplicates))


def _report(items):
    lines = [
        "# 上線前複核",
        "",
        "僅供本機核對，請勿上傳。各年度重算結果與現行公開檔一致。清單只列已公開項目，未更動資料。",
        "現有筆數是整項的公開回報數，原表列號只列需要核對的部分。",
    ]
    for kind, title, note in (
        (
            "route",
            "舊判讀的本人結果與明示門檻",
            "本人未進同分超篩。請核對原列是否另有明確的門檻依據，避免誤把個人成績當作門檻。",
        ),
        (
            "duplicate",
            "成績欄疑似重複",
            "忽略全半形、大小寫、空白和標點後文字相同，仍可能是不同人。請逐組查核更正或重填紀錄，保留待複核。",
        ),
    ):
        entries = items[kind]
        lines.extend(["", f"## {title}（{len(entries)} 項）", "", note, ""])
        if entries:
            lines.extend(
                [
                    "| 學年度 | 校系組 | 超篩項次 | 科目 | 現有筆數 | 原表列號 |",
                    "| --- | --- | --- | --- | --- | --- |",
                    *entries,
                ]
            )
        else:
            lines.append("本次無需複核的項目。")
    return "\n".join(lines) + "\n"


def _canonical(path):
    if not path.is_file():
        raise ValueError(f"缺少年度資料 {path.name}")
    # 忽略檔案縮排與物件鍵序，保留 JSON 數值、布林與陣列順序的差異。
    return json.dumps(json.loads(path.read_text(encoding="utf-8")), sort_keys=True, allow_nan=False)


def check_release():
    public, private = audit.PUBLIC, audit.PRIVATE
    items = defaultdict(list)
    with tempfile.TemporaryDirectory(prefix="check-release-") as tmp:
        try:
            audit.PUBLIC = Path(tmp) / "published"
            audit.PRIVATE = Path(tmp) / "audit"
            for year in audit.YEARS:
                name = f"{year}.json"
                expected = _canonical(public / name)
                audit.audit_year(year)
                if _canonical(audit.PUBLIC / name) != expected:
                    raise ValueError(f"{year} 學年度重算結果與公開檔不一致，請重新複核")
                for kind, line in _items(audit.PRIVATE, year):
                    items[kind].append(line)
        finally:
            audit.PUBLIC, audit.PRIVATE = public, private

    report = _report(items)
    private.mkdir(parents=True, exist_ok=True)
    path = private / "上線前複核.md"
    path.write_text(report, encoding="utf-8")
    return path


if __name__ == "__main__":
    print("離線重播一致，複核清單已寫入", check_release())
