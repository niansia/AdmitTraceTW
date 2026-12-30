"""組合既有的落點預測與公開校系資料，建站不訓練模型。"""

from __future__ import annotations

import json

from catalog import identity, topic
from common import DATA, combo_key
from standards import benchmark, report_key


def _pages(model, year):
    """由網站已核對的當年官表列重建 page 與網址的對照，保留性別及主修分列。"""
    pages = {}
    for slug, dept in model["depts"].items():
        panel = dept["years"].get(year)
        if not panel:
            continue
        key = report_key(panel)
        if key in pages:
            raise ValueError(f"{year} {key} 對應多個校系頁")
        pages[key] = slug
    return pages


def _name_key(name):
    # 清大及銘傳的分組、校區分隔符在 116 預測檔中作「–」「.」，115 官表作「-」。
    return identity(name).replace("–", "-").replace(".", "-")


def _reports(dept, history):
    """僅取 catalog 已驗證的超篩項目。未核定比序的回報排在同年已知項次之後。"""
    reports = []
    for year in sorted(history, reverse=True):
        stages = dept["years"].get(year, {}).get("stages", [])
        items = (s for s in stages if s["stage"].startswith("over"))
        for s in sorted(items, key=lambda s: (s["step"] is None, s["step"] or 0)):
            reports.append([year, s["step"], combo_key(s["subj"]), s["value"], s["n"], s["label"]])
    return reports


def build_placement(model):
    """讀取預測、回測與已公開的歷年回報。最末歷史年度與級分刻度年度各自獨立。"""
    folder = DATA / "placement"
    forecast = json.loads((folder / "116.json").read_text(encoding="utf-8"))
    backtest = json.loads((folder / "backtest.json").read_text(encoding="utf-8"))
    students = backtest["students"]
    forecast["backtest_years"] = sorted(int(year) for year in students if year.isdigit())
    forecast["students"] = students["全部"]["students"]
    forecast["bands"] = [{"name": b["name"], "passed": b["passed"]} for b in students["全部"]["bands"]]
    base_year = max(forecast["history"])
    pages = _pages(model, base_year)
    for uid, row in forecast["departments"].items():
        row["marks"] = benchmark(forecast["table_year"], row["check"])
        if "page" not in row:
            # 新系或更名時，即使外層代碼恰巧是既有網址，也不借用其他系的回報。
            row.update(group=topic(row["name"]), reports=[])
            continue
        key = row["page"]
        if key not in pages:
            raise ValueError(f"{uid} 查不到 {base_year} 校系頁 {key}")
        slug = pages[key]
        dept = model["depts"][slug]
        panel = dept["years"][base_year]
        gender = panel["gender"]
        display = panel["name"] + (f"（{gender}）" if gender in ("男", "女") else "")
        if (
            uid.split(":", 1)[-1][:3] != dept["school_code"]
            or identity(row["school"]) != identity(dept["school"])
            or _name_key(row["name"]) != _name_key(panel["name"])
            or identity(display) != identity(dept["name"])
            or (gender in ("男", "女") and ":" not in uid)
            or (":" in uid and uid != f"{base_year}:{key}")
            or row.get("new")
        ):
            raise ValueError(f"{uid} 與 {base_year} 校系頁 {key} 不符")
        row.update(
            page=slug,
            school=dept["school"],
            name=dept["name"],
            group=dept["group"],
            reports=_reports(dept, forecast["history"]),
        )
    return forecast
