"""產生整個靜態網站到 dist/。

    python tools/build.py                 # 優先使用 data/reports/published
    SITE_URL=https://example.tw python tools/build.py   # 設定網域後才會產生 canonical 與 sitemap
    SUBMIT_SITEKEY=<Turnstile 網站金鑰>                  # 設定後填寫頁才會出現「送出」，沒設定時只能下載

輸出：
    dist/index.html、d/<代碼>/、s/<學校代碼>/、g/<學群>/、check/、placement/、interviews/、data/、letter/、privacy/、submit/、report/、404.html
    dist/static/data/search.json   首頁與搜尋用的精簡索引
    dist/static/data/check.json    級分試算用的各關卡門檻
    dist/static/data/placement.json    僅供落點頁使用的預測、檢定、回測與超篩回報
    dist/static/data/criteria.json     僅供篩選標準頁查詢的分則與跨年對照
    dist/static/data/ceec.json     大考中心各科目組合的級分人數，落點頁換算全國名次用
    dist/static/data/intro.json    校系的資格標籤與學類；頁面在 intro/ 與 m/<學類>/
    dist/static/download/thresholds.csv
    dist/static/download/116-over.ics    放榜提醒，加到行事曆用
    dist/.well-known/security.txt    資安聯絡方式
    dist/_headers    Cloudflare Pages 的安全性與快取標頭

每個檔案寫出前都經過 safety.py 檢查，出現不該有的程式、外部資源或可疑連結就停止建置。
"""
from __future__ import annotations

import base64
import csv
import hashlib
import io
import json
import os
import re
import shutil
import time
from collections import Counter
from datetime import datetime, timedelta, timezone

import pages
import interviews
import safety
from aggregate import build_model
from audit import YEARS
from common import DIST, GROUP_SLUG, GROUPS, SITE, STAGE_NAMES, combo_key, combo_label
from cumulative import build_cumulative
from criteria_data import build_criteria
from intro.index import build as build_intro
from intro.page import load as load_intro
from placement_data import build_placement
from plan_data import build_plan, key
from submission import OPENS, YEAR, active_index
from web_reports import merge as merge_web, platforms


def write(path, text):
    safety.check(path.name, text, pages.THEME_SCRIPT)
    if path.suffix == ".html":
        # 嚴格的 Trusted Types 政策下，Cloudflare 的信箱解碼程式無法還原連結。
        # 先完整檢查原始 HTML，再只替站方的固定公開信箱加上官方指定的標記。
        for fragment in (pages.CONTACT_LINK, pages.CONTACT_BUTTON, pages.CONTACT_TEXT):
            text = text.replace(fragment, f"<!--email_off-->{fragment}<!--/email_off-->")
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(text, encoding="utf-8", newline="\n")


def dump_json(path, obj):
    write(path, json.dumps(obj, ensure_ascii=False, separators=(",", ":")))


def copy_static(assets=None):
    src = SITE / "static"
    dst = DIST / "static"
    if assets is None:
        assets = safety.public_assets(src)
    # 入口和每一層相對匯入共用版本。瀏覽器可能仍快取未帶版本的舊模組。
    files = [(p.relative_to(src), p.read_bytes()) for p in assets]
    h = hashlib.sha256(b"versioned-modules-1")
    for path, content in files:
        h.update(path.as_posix().encode("utf-8") + b"\0")
        h.update(content)
    version = h.hexdigest()[:12]
    # 包含 app.js 的按頁載入清單。限於本站真正的相對模組名稱。
    module = re.compile(rb"""(["'])(\./[a-zA-Z0-9_-]+\.js)\1""")
    scripts = {b"./" + path.name.encode("utf-8") for path, _ in files if path.suffix == ".js"}

    def versioned(match):
        quote, name = match.groups()
        return quote + name + b"?v=" + version.encode("ascii") + quote if name in scripts else match[0]

    for path, content in files:
        target = dst / path
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_bytes(module.sub(versioned, content) if path.suffix == ".js" else content)
    return version


def content_policy(turnstile=False):
    theme = base64.b64encode(hashlib.sha256(pages.THEME_SCRIPT.encode()).digest()).decode()
    # 填寫頁和檢舉頁開放線上送出時，只多准許 Turnstile 的程式與框架，以及載入它的那一個具名規則。
    host, rule = (" https://challenges.cloudflare.com", "at-turnstile") if turnstile else ("", "'none'")
    return "; ".join([
        # 沒有列出的一律不准。就算資料裡混進程式碼，也不會執行，也連不到別的網站。
        "default-src 'none'", f"script-src 'self' 'sha256-{theme}'{host}", "style-src 'self'", "img-src 'self' data:",
        "connect-src 'self'", *([f"frame-src{host}"] if host else []), "base-uri 'none'", "form-action 'none'", "frame-ancestors 'none'",
        # 禁止把文字當成 HTML 或程式碼塞進頁面。前端一律用 h() 建立元素。
        "require-trusted-types-for 'script'", f"trusted-types {rule}"])


def headers(online=False):
    """Cloudflare Pages 讀取的回應標頭。瀏覽器只執行本站的程式，資料每次向伺服器確認新舊，更新後不會看到舊的。"""
    # 同名標頭會合併成兩份政策一起生效，所以這幾頁要先用「!」移除全站那一份。
    submit = "".join(f"""{path}
  ! Content-Security-Policy
  Content-Security-Policy: {content_policy(turnstile=True)}
""" for path in ("/submit/*", "/flag/*", "/board/*")) if online else ""
    return f"""/*
  ! Access-Control-Allow-Origin
  Content-Security-Policy: {content_policy()}
  X-Content-Type-Options: nosniff
  X-Frame-Options: DENY
  Referrer-Policy: same-origin
  Permissions-Policy: camera=(), microphone=(), geolocation=(), payment=(), usb=(), browsing-topics=()
  Strict-Transport-Security: max-age=31536000
  Cross-Origin-Opener-Policy: same-origin
  Cross-Origin-Resource-Policy: same-origin
/static/js/*
  Cache-Control: no-cache
/static/data/*
  Cache-Control: no-cache
/static/img/*
  Cache-Control: public, max-age=604800
{submit}"""


def reminder(site_url):
    """放榜提醒，手機點開會直接問要不要加進行事曆。只有公開的日期，不含任何使用者資料。"""
    start = OPENS.astimezone(timezone.utc)
    lines = ["BEGIN:VCALENDAR", "VERSION:2.0", "PRODID:-//AdmitTraceTW//over//ZH", "BEGIN:VEVENT",
             f"UID:over-{YEAR}@admittracetw", "DTSTAMP:20260101T000000Z",
             f"DTSTART:{start:%Y%m%dT%H%M%SZ}", f"DTEND:{start + timedelta(minutes=30):%Y%m%dT%H%M%SZ}",
             f"SUMMARY:{YEAR} 一階放榜，回報超篩級分",
             "DESCRIPTION:到甄選會查個人結果，",
             "  把備註列出的超篩科目和最低級分抄到 AdmitTraceTW。"]
    if site_url:
        lines.append(f"URL:{site_url}/submit/")
    lines += ["BEGIN:VALARM", "ACTION:DISPLAY", "DESCRIPTION:一階放榜", "TRIGGER:PT0S", "END:VALARM", "END:VEVENT", "END:VCALENDAR"]
    return "\r\n".join(lines) + "\r\n"


def security_txt(site_url):
    """讓發現漏洞的人知道要聯絡誰（RFC 9116）。規定要有到期日，每次建站往後延。"""
    expires = datetime.now(timezone.utc).date() + timedelta(days=330)
    canonical = f"Canonical: {site_url}/.well-known/security.txt\n" if site_url else ""
    return f"Contact: mailto:{pages.CONTACT}\nExpires: {expires}T00:00:00Z\nPreferred-Languages: zh-Hant, en\n{canonical}"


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
    return {"schools": schools, "years": model["years"], "depts": out,
            "school_short": pages.SCHOOL_SHORT, "dept_short": pages.DEPT_SHORT}


def thresholds_csv(model):
    buf = io.StringIO()
    w = safety.SheetWriter(buf)
    w.writerow(["year", "code", "school", "department", "group", "stage", "stage_name", "subjects", "threshold",
                "n", "agreement", "label", "step", "over", "gender", "source", "standard_url", "order_url",
                "confidence", "multiplier", "changes", "opening", "opening_url", "report_url"])
    for d in sorted(model["depts"].values(), key=lambda d: d["code"]):
        for year, y in sorted(d["years"].items()):
            for s in y["stages"]:
                if s["value"] is None:
                    continue
                w.writerow([year, y.get("code",d["code"]), d["school"], d["name"], d["group"], s["stage"],
                            STAGE_NAMES.get(s["stage"], s["stage"]), combo_key(s["subj"]), s["value"], s["n"],
                            s["agree"], s["label"], s["step"], y.get("over"), y.get("gender",""),
                            "甄選會" if s["stage"]=="ratio" and s["label"] in ("official","reference")
                            else platforms([s]) + " 公開文章" if s["label"]=="web" else "學生回報",
                            y.get("url",""), y.get("order_url",""),pages.LABELS.get(s["label"],""),
                            s.get("mult"), pages.change_description(year,y,model["years"][0]) if "comparison" in y else "",
                            (y.get("program") or {}).get("kind",""), (y.get("program") or {}).get("source",""),
                            " ".join(r["source"] for r in s.get("web") or [])])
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


def report_codes(criteria, submit):
    """只在 previous 與當年回報名單一致且一對一時預選，分組調整交給考生選擇。"""
    if not criteria or not submit or criteria["year"] != submit["year"]:
        return {}
    links = {}
    for row in criteria["rows"]:
        for old in row["history"]:
            links.setdefault(old["page"], []).append(row)
    codes = {}
    for page, options in links.items():
        row = options[0]
        if len(options) != 1 or len(row["previous"]) != 1 or row["status"] not in ("same", "renamed"):
            continue
        code = row["code"]
        item = submit["rows"].get(code)
        if item and item["code"] == code and all(key(item[k]) == key(row[k]) for k in ("school", "name")):
            codes[page] = code
    return codes


def placement_links(placement, submit=None, criteria=None):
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
            "schools": schools, "groups": groups, "majors": majors, "codes": report_codes(criteria, submit)}


def placement_criteria(placement, criteria):
    """沿用舊設定的預測只允許經 previous 找到唯一同系對象，不把比序帶入預測。"""
    current = {}
    prior = {}
    for row in criteria["rows"]:
        for uid in row["previous"]:
            prior.setdefault(uid, []).append(row)
        if row["id"]:
            current[row["code"]] = row
    for uid, prediction in placement["departments"].items():
        prefix, sep, old = uid.partition(":")
        if not sep or prefix != str(criteria["previous_year"]):
            continue
        candidates = prior.get(old, [])
        if len(candidates) != 1 or candidates[0]["status"] not in ("same", "renamed"):
            continue
        row = candidates[0]
        if any(item["page"] == prediction.get("page") for item in row["history"]):
            current[uid] = row
    return {uid: {"code": r["code"], "flags": r.get("flags", []), "status": r["status"],
                  "order": r["now"]["order"]} for uid, r in current.items()}


def submit_key(site_url=""):
    """Turnstile 的網站金鑰，會公開在網頁上。有設定才開放線上送出，寫錯就停止建置。"""
    key = os.environ.get("SUBMIT_SITEKEY", "").strip()
    if key and not re.fullmatch(r"[0-9A-Za-z_-]{10,29}", key):
        raise ValueError("SUBMIT_SITEKEY 格式不對。請填 Turnstile 的公開網站金鑰")
    if key and key == os.environ.get("TURNSTILE_SECRET", "").strip():
        raise ValueError("SUBMIT_SITEKEY 只能填公開網站金鑰。密鑰須留在收件端")
    if site_url and re.fullmatch(r"[123]x0{20}(?:AA|AB|BB|FF)", key):
        raise ValueError("正式網站不可使用測試用 SUBMIT_SITEKEY")
    return key


def main():
    t0 = time.time()
    site_url = safety.site_origin(os.environ.get("SITE_URL", ""))
    model = build_model()
    if site_url and (model["demo"] or not set(YEARS).issubset(model.get("audit", {}))):
        raise ValueError("正式建置需要完整的歷年核對檔，請檢查 data/reports/published/")
    if not model["demo"]:
        merge_web(model)   # 公開文章講到的超篩級分，核對後才補上
    placement = build_placement(model) if not model["demo"] and model.get("audit") else None
    criteria = build_criteria(model, placement) if placement else None
    bank = interviews.prepare(model["depts"]) if not model["demo"] else None
    ready = bool(model.get("audit")) and not model["demo"]
    submit = active_index(model) if ready else None
    sitekey = submit_key(site_url) if submit else ""
    assets = safety.public_assets(SITE / "static")
    if DIST.exists():
        shutil.rmtree(DIST)
    DIST.mkdir(parents=True)
    # 一個舊組別可能拆成數組，不任選其中之一。複數對應改連同校清單。
    criteria_codes = {}
    for row in criteria["rows"] if criteria else []:
        for old in row["history"]:
            if old["page"]:
                criteria_codes.setdefault(old["page"], []).append(row["code"])
    ctx = {
        "demo": model["demo"],
        "site_url": site_url,
        "asset_version": copy_static(assets),
        "has_placement": placement is not None,
        "criteria_codes": criteria_codes,
        "criteria_names": {r["code"]: r["name"] for r in criteria["rows"]} if criteria else {},
        "interviews": bank[1] if bank else {},
        "placement": placement_links(placement, submit, criteria) if placement else None,
        "years": model["years"],
        "submit_years": [YEAR] if submit else [],
        "sitekey": sitekey,
    }

    dump_json(DIST / "static/data/search.json", search_index(model))
    dump_json(DIST / "static/data/check.json", check_index(model))
    dump_json(DIST / "static/data/advice.json", model.get("advice", []))
    if submit:
        for row in submit["rows"].values():
            row["short"] = pages.short_name(row)
        # 即時回報要連回校系頁。只連名稱對得上的，和填寫頁帶出代碼用同一份對照。
        for page, code in (ctx["placement"] or {}).get("codes", {}).items():
            submit["rows"][code].setdefault("page", page)
        dump_json(DIST / f"static/data/submit/{YEAR}.json", submit)
    write(DIST / "static/download/thresholds.csv", thresholds_csv(model))
    (DIST / f"static/download/{YEAR}-over.ics").write_bytes(reminder(ctx["site_url"]).encode())
    write(DIST / ".well-known/security.txt", security_txt(ctx["site_url"]))
    # 只有計數端點使用 Pages Functions。靜態頁與下載不消耗函式額度。
    dump_json(DIST / "_routes.json", {"version": 1, "include": ["/api/visits"], "exclude": []})
    shutil.copy(SITE / "static/img/favicon.ico", DIST / "favicon.ico")

    write(DIST / "_headers", headers(online=bool(sitekey)))

    # 尚未開放的頁面標了 noindex，不列入 sitemap
    urls = ["/", "/check/", "/over/", "/data/", "/advice/", "/letter/", "/privacy/", "/submit/"]
    if bank:
        urls += interviews.build(ctx, bank, write, DIST)
    if placement:
        # 詳細年表只在比較頁載入。落點頁只帶當年的異動欄位和已核對的比序。
        current = placement_criteria(placement, criteria)
        dump_json(DIST / "static/data/criteria.json", {**criteria, "school_short": pages.SCHOOL_SHORT, "dept_short": pages.DEPT_SHORT})
        write(DIST / "criteria/index.html", pages.criteria_page(ctx, criteria))
        urls.append("/criteria/")
        dump_json(DIST / "static/data/placement.json", {**placement_payload(placement), "criteria": current})
        dump_json(DIST / "static/data/second-stage.json", build_plan(placement))
        dump_json(DIST / "static/data/ceec.json", build_cumulative())
        write(DIST / "placement/index.html", pages.placement_page(ctx, placement))
        urls.append("/placement/")
    write(DIST / "advice/index.html", pages.advice_page(ctx, model))
    write(DIST / "index.html", pages.home_page(ctx, model))
    write(DIST / "check/index.html", pages.check_page(ctx, model))
    write(DIST / "over/index.html", pages.over_page(ctx, model))
    write(DIST / "data/index.html", pages.data_page(ctx, model))
    write(DIST / "letter/index.html", pages.letter_page(ctx))
    write(DIST / "privacy/index.html", pages.privacy_page(ctx))
    write(DIST / "submit/index.html", pages.submit_page(ctx))
    write(DIST / "report/index.html", pages.report_page(ctx))
    if sitekey:
        write(DIST / "live/index.html", pages.live_page(ctx))
        write(DIST / "flag/index.html", pages.flag_page(ctx))
        write(DIST / "board/index.html", pages.board_page(ctx))
        write(DIST / "admin/index.html", pages.admin_page(ctx))
        urls.append("/live/")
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
    if sitekey:
        print("填寫頁已開放線上送出，請確認收件端已經部署")
    print(f"建置完成（{kind}）：{len(urls)} 頁、{len(model['depts'])} 個校系、{model['n_reports']} 筆回報，"
          f"{time.time() - t0:.1f} 秒 → {DIST}")
    if model["skipped"]:
        print("未納入統計的回報：", model["skipped"])


if __name__ == "__main__":
    main()
