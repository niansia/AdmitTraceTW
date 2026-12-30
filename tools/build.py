"""產生整個靜態網站到 dist/。

    python tools/build.py                 # 優先使用 data/reports/published
    SITE_URL=https://example.tw python tools/build.py   # 設定網域後才會產生 canonical 與 sitemap

輸出：
    dist/index.html、d/<代碼>/、s/<學校代碼>/、g/<學群>/、check/、placement/、data/、privacy/、submit/、report/、404.html
    dist/static/data/search.json   首頁與搜尋用的精簡索引
    dist/static/data/check.json    級分試算用的各關卡門檻
    dist/static/data/placement.json    僅供落點頁使用的預測、檢定、回測與超篩回報
    dist/static/data/intro.json    校系的資格標籤與學類；頁面在 intro/ 與 m/<學類>/
    dist/static/download/thresholds.csv
    dist/_headers    Cloudflare Pages 的安全性與快取標頭
"""
from __future__ import annotations

import base64
import csv
import hashlib
import io
import json
import os
import shutil
import time
from collections import Counter

import pages
from aggregate import build_model
from audit import YEARS
from common import DIST, GROUP_SLUG, GROUPS, SITE, STAGE_NAMES, combo_key, combo_label
from intro.index import build as build_intro
from intro.page import load as load_intro
from placement_data import build_placement
from submission import YEAR, active_index


def write(path, text):
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(text, encoding="utf-8", newline="\n")


def dump_json(path, obj):
    write(path, json.dumps(obj, ensure_ascii=False, separators=(",", ":")))


def copy_static():
    src = SITE / "static"
    dst = DIST / "static"
    shutil.copytree(src, dst, dirs_exist_ok=True)
    h = hashlib.sha1()
    for p in sorted(src.rglob("*")):
        if p.is_file():
            h.update(p.read_bytes())
    return h.hexdigest()[:10]


def headers():
    """Cloudflare Pages 讀取的回應標頭。瀏覽器只執行本站的程式，資料每次向伺服器確認新舊，更新後不會看到舊的。"""
    theme = base64.b64encode(hashlib.sha256(pages.THEME_SCRIPT.encode()).digest()).decode()
    policy = "; ".join([
        "default-src 'self'", f"script-src 'self' 'sha256-{theme}'", "style-src 'self' 'unsafe-inline'",
        "img-src 'self' data:", "object-src 'none'", "base-uri 'none'", "form-action 'none'", "frame-ancestors 'none'"])
    return f"""/*
  Content-Security-Policy: {policy}
  X-Content-Type-Options: nosniff
  X-Frame-Options: DENY
  Referrer-Policy: same-origin
  Permissions-Policy: camera=(), microphone=(), geolocation=(), browsing-topics=()
/static/js/*
  Cache-Control: no-cache
/static/data/*
  Cache-Control: no-cache
/static/img/*
  Cache-Control: public, max-age=604800
"""


def search_index(model):
    """[代碼, 學校序號, 系名, 學群序號, 年, 門檻, 組合, 關卡, 可信度, 回報數, 短稱]"""
    schools = sorted({d["school"] for d in model["depts"].values()})
    s_idx = {s: i for i, s in enumerate(schools)}
    groups = [g for g, _ in GROUPS]
    g_idx = {g: i for i, g in enumerate(groups)}
    rows = []
    for d in model["depts"].values():
        y = pages.latest_year(d)
        h = d["years"][y]["headline"] if y else None
        rows.append([
            d["code"], s_idx[d["school"]], d["name"], g_idx.get(d["group"], -1),
            y, h["value"] if h else None, combo_label(h["subj"]) if h else None,
            h["stage"] if h else None, h["label"] if h else "none", d["n_reports"], pages.short_name(d),
            d["years"][max(d["years"])].get("code",d["code"]),
            {yr:info.get("code",d["code"]) for yr,info in d["years"].items()},
            {yr:year_tag(info) for yr,info in d["years"].items() if year_tag(info)},
        ])
    rows.sort(key=lambda r: -r[9])
    return {"schools": schools, "groups": groups, "short": pages.SCHOOL_SHORT, "places": place_index(model), "depts": rows}


def year_tag(panel):
    if panel.get("program"):
        return panel["program"]["kind"]
    return "規則變更" if (panel.get("comparison") or {}).get("flags") else ""


def place_index(model):
    """搜尋時可直達的清單頁：[類別, 名稱, 簡稱, 網址, 校系數]"""
    by_school, by_group = {}, {}
    for d in model["depts"].values():
        by_school.setdefault(d["school_code"], []).append(d)
        by_group[d["group"]] = by_group.get(d["group"], 0) + 1
    out = []
    for code, ds in sorted(by_school.items()):
        name = max(ds, key=lambda d: max(d["years"]))["school"]
        out.append(["學校", name, pages.SCHOOL_SHORT.get(name, ""), f"/s/{code}/", len(ds)])
    out += [["學群", g + "學群", g, f"/g/{slug}/", by_group[g]] for g, slug in GROUPS if by_group.get(g)]
    return out


def check_index(model):
    """每校系每年：採計科目與各關卡（有門檻的）。
    關卡：[stage, 組合, 門檻, 可信度, n]；ratio 依篩選順序、接著 over1..3；min 另外放。"""
    schools = sorted({d["school"] for d in model["depts"].values()})
    s_idx = {s: i for i, s in enumerate(schools)}
    out = []
    for d in model["depts"].values():
        years = {}
        for year, y in d["years"].items():
            chain = pages.calculation_chain(y)
            minimum = next(([combo_key(s["subj"]), s["value"], s["label"], s["n"]]
                            for s in y["stages"] if s["stage"] == "min" and s["value"] is not None), None)
            if chain or minimum:
                years[year] = {"c": chain, "m": minimum, "code": y.get("code",d["code"]),
                               "marks":y.get("marks",{}), "over":y.get("over"), "incomplete":y.get("incomplete",False),
                               "check":y.get("check",""), "over_order":y["over_order"], "tag":year_tag(y)}
        if years:
            out.append({"c": d["code"], "s": s_idx[d["school"]], "n": d["name"], "g": d["group"], "y": years})
    return {"schools": schools, "years": model["years"], "depts": out}


def thresholds_csv(model):
    buf = io.StringIO()
    w = csv.writer(buf)
    w.writerow(["year", "code", "school", "department", "group", "stage", "stage_name", "subjects", "threshold",
                "n", "agreement", "label", "step", "over", "gender", "source", "standard_url", "order_url",
                "confidence", "multiplier", "changes", "opening", "opening_url"])
    for d in sorted(model["depts"].values(), key=lambda d: d["code"]):
        for year, y in sorted(d["years"].items()):
            for s in y["stages"]:
                if s["value"] is None:
                    continue
                w.writerow([year, y.get("code",d["code"]), d["school"], d["name"], d["group"], s["stage"],
                            STAGE_NAMES.get(s["stage"], s["stage"]), combo_key(s["subj"]), s["value"], s["n"],
                            s["agree"], s["label"], s["step"], y.get("over"), y.get("gender",""),
                            "甄選會" if s["stage"]=="ratio" and s["label"] in ("official","reference") else "學生回報",
                            y.get("url",""), y.get("order_url",""),pages.LABELS.get(s["label"],""),
                            s.get("mult"), pages.change_description(year,y,model["years"][0]) if "comparison" in y else "",
                            (y.get("program") or {}).get("kind",""), (y.get("program") or {}).get("source","")])
    return "﻿" + buf.getvalue()


def placement_payload(placement):
    """只在傳輸時將大量重複的關卡欄名抽出，保留零值和完整的機率陣列。"""
    fields = ["subjects", "mult", "last", "years", "mid", "low", "high", "from", "pass"]
    departments = {}
    for uid, dept in placement["departments"].items():
        stages = [[stage[key] for key in fields] for stage in dept["stages"]]
        departments[uid] = {**dept, "stages": stages}
        if not dept["reports"]:
            del departments[uid]["reports"]
    return {**placement, "stage_fields": fields, "departments": departments, "group_slugs": GROUP_SLUG,
            "school_short": pages.SCHOOL_SHORT, "dept_short": pages.DEPT_SHORT}


def placement_links(placement):
    """其他頁面通往落點分析時需要的最小資訊：哪些校系頁有預測，各校、學群、學類有幾個系組。

    只用 placement_data 核對過的 page，不從歷年代碼推測 116 年的系組。
    """
    intro = load_intro()
    schools, groups, majors = Counter(), Counter(), Counter()
    for uid, row in placement["departments"].items():
        code = uid.split(":")[-1][:3]
        schools[code] += 1
        groups[GROUP_SLUG.get(row["group"], "")] += 1
        major = intro.major(code, row["name"])
        if major:
            majors[intro.major_id[major]] += 1
    return {"year": placement["year"], "setting_year": placement["setting_year"], "table_year": placement["table_year"],
            "pages": {row["page"] for row in placement["departments"].values() if "page" in row},
            "schools": schools, "groups": groups, "majors": majors}


def main():
    t0 = time.time()
    model = build_model()
    if os.environ.get("SITE_URL") and (model["demo"] or not set(YEARS).issubset(model.get("audit", {}))):
        raise ValueError("正式建置需要完整的歷年核對檔，請檢查 data/reports/published/")
    placement = build_placement(model) if not model["demo"] and model.get("audit") else None
    if DIST.exists():
        shutil.rmtree(DIST)
    DIST.mkdir(parents=True)
    ctx = {
        "demo": model["demo"],
        "site_url": os.environ.get("SITE_URL", "").rstrip("/"),
        "asset_version": copy_static(),
        "has_placement": placement is not None,
        "placement": placement_links(placement) if placement else None,
        "years": model["years"],
        "submit_years": [YEAR] if model.get("audit") and not model["demo"] else [],
    }

    dump_json(DIST / "static/data/search.json", search_index(model))
    dump_json(DIST / "static/data/check.json", check_index(model))
    dump_json(DIST / "static/data/advice.json", model.get("advice", []))
    for year in ctx["submit_years"]:
        index = active_index(model)
        for row in index["rows"].values():
            row["short"] = pages.short_name(row)
        dump_json(DIST / f"static/data/submit/{year}.json", index)
    write(DIST / "static/download/thresholds.csv", thresholds_csv(model))
    shutil.copy(SITE / "static/img/favicon.ico", DIST / "favicon.ico")

    write(DIST / "_headers", headers())

    # 尚未開放的頁面標了 noindex，不列入 sitemap
    urls = ["/", "/check/", "/over/", "/data/", "/advice/", "/privacy/", "/submit/"]
    if placement:
        dump_json(DIST / "static/data/placement.json", placement_payload(placement))
        write(DIST / "placement/index.html", pages.placement_page(ctx, placement))
        urls.append("/placement/")
    write(DIST / "advice/index.html", pages.advice_page(ctx, model))
    write(DIST / "index.html", pages.home_page(ctx, model))
    write(DIST / "check/index.html", pages.check_page(ctx, model))
    write(DIST / "over/index.html", pages.over_page(ctx, model))
    write(DIST / "data/index.html", pages.data_page(ctx, model))
    write(DIST / "privacy/index.html", pages.privacy_page(ctx))
    write(DIST / "submit/index.html", pages.submit_page(ctx))
    write(DIST / "report/index.html", pages.report_page(ctx))
    write(DIST / "404.html", pages.not_found_page(ctx))

    for d in model["depts"].values():
        write(DIST / f"d/{d['code']}/index.html", pages.dept_page(ctx, d, model))
        urls.append(f"/d/{d['code']}/")

    schools = {}
    for d in model["depts"].values():
        schools.setdefault(d["school_code"], []).append(d)
    for code, ds in schools.items():
        name = max(ds,key=lambda d:max(d["years"]))["school"]
        write(DIST / f"s/{code}/index.html", pages.school_page(ctx, code, name, ds, model))
        urls.append(f"/s/{code}/")

    for group, slug in GROUPS:
        ds = [d for d in model["depts"].values() if d["group"] == group]
        if ds:
            write(DIST / f"g/{slug}/index.html", pages.group_page(ctx, group, slug, ds, model))
            urls.append(f"/g/{slug}/")

    urls += build_intro(ctx, model, write, dump_json, DIST)

    if ctx["site_url"]:
        items = "".join(f"<url><loc>{ctx['site_url']}{u}</loc></url>" for u in urls)
        write(DIST / "sitemap.xml",
              f'<?xml version="1.0" encoding="UTF-8"?><urlset xmlns="http://www.sitemaps.org/schemas/sitemap/0.9">{items}</urlset>')
        write(DIST / "robots.txt", f"User-agent: *\nAllow: /\nSitemap: {ctx['site_url']}/sitemap.xml\n")
    else:
        write(DIST / "robots.txt", "User-agent: *\nAllow: /\n")

    kind = "示範資料" if model["demo"] else "真實資料"
    print(f"建置完成（{kind}）：{len(urls)} 頁、{len(model['depts'])} 個校系、{model['n_reports']} 筆回報，"
          f"{time.time() - t0:.1f} 秒 → {DIST}")
    if model["skipped"]:
        print("未納入統計的回報：", model["skipped"])


if __name__ == "__main__":
    main()
