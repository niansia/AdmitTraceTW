"""HTML 版型與各頁面。純字串組合，不依賴模板引擎；所有資料字串一律經過 esc()。

視覺語言：「答案卡」。淺粉紙、玫瑰色的印刷線與欄位標籤、鉛筆黑的劃記與資料。
區塊標題用考卷題型的寫法（一、二、三…），級分輸入是真的劃卡。
"""
from __future__ import annotations

import json
from html import escape

from common import (
    GROUPS, MIN_N, STAGE_NAMES, STAGE_SHORT, SUBJECT_NAMES, combo_key, combo_label,
)
from intro.page import load as load_intro
from submission import OPENS, SCHEDULE, YEAR

SITE_NAME = "AdmitTraceTW"
CONTACT = "niansia930202@gmail.com"
REPO = "https://github.com/niansia/AdmitTraceTW"
AUTHOR = {"@type": "Person", "@id": "https://niansia.com/#me", "name": "Niansia", "url": "https://niansia.com/"}
LICENSE_URL = "https://creativecommons.org/licenses/by-nc/4.0/"
NUMERALS = "一二三四五六七八九十"


def esc(s) -> str:
    return escape(str(s), quote=True)


# ── 圖示（24×24 線條） ─────────────────────────────────────────────
ICONS = {
    "search": '<circle cx="11" cy="11" r="7"/><path d="m20 20-3.8-3.8"/>',
    "home": '<path d="M3 10.5 12 3l9 7.5V20a1 1 0 0 1-1 1h-5v-6H9v6H4a1 1 0 0 1-1-1z"/>',
    "card": '<rect x="4" y="3" width="16" height="18" rx="2"/><ellipse cx="9" cy="8.5" rx="2" ry="1.4"/><ellipse cx="15" cy="8.5" rx="2" ry="1.4" fill="currentColor"/><ellipse cx="9" cy="13" rx="2" ry="1.4" fill="currentColor"/><ellipse cx="15" cy="13" rx="2" ry="1.4"/><path d="M8 17.5h8"/>',
    "edit": '<path d="M4 20h4L19 9a2.8 2.8 0 0 0-4-4L4 16z"/><path d="m13.5 6.5 4 4"/>',
    "book": '<path d="M4 5.5A2.5 2.5 0 0 1 6.5 3H20v15H6.5A2.5 2.5 0 0 0 4 20.5z"/><path d="M4 20.5A2.5 2.5 0 0 0 6.5 23H20v-5"/>',
    "sun": '<circle cx="12" cy="12" r="4"/><path d="M12 2v2M12 20v2M4.9 4.9l1.4 1.4M17.7 17.7l1.4 1.4M2 12h2M20 12h2M4.9 19.1l1.4-1.4M17.7 6.3l1.4-1.4"/>',
    "moon": '<path d="M20.5 14.2A8.5 8.5 0 1 1 9.8 3.5a7 7 0 0 0 10.7 10.7z"/>',
    "arrow": '<path d="M5 12h14M13 6l6 6-6 6"/>',
    "check": '<path d="m5 12.5 4.5 4.5L19 7"/>',
    "flag": '<path d="M5 21V4h12l-2 4 2 4H5"/>',
    "placement": '<circle cx="11" cy="13" r="9"/><circle cx="11" cy="13" r="5"/><path d="m11 13 7-7m-1 1V4l3-3v3h3l-3 3h-3"/>',
    "letter": '<rect x="3" y="5" width="18" height="14" rx="2"/><path d="m4 7 8 6 8-6"/>',
    "close": '<path d="M6 6l12 12M18 6 6 18"/>',
    "info": '<circle cx="12" cy="12" r="9"/><path d="M12 11v5M12 7.5h.01"/>',
    "download": '<path d="M12 4v11M7 10l5 5 5-5M5 20h14"/>',
    "pencil": '<path d="M5 19l1-4L16.5 4.5a2.1 2.1 0 0 1 3 3L9 18z"/><path d="M5 19h14"/>',
}


def icon(name, cls="ic"):
    return (f'<svg class="{cls}" viewBox="0 0 24 24" aria-hidden="true" fill="none" stroke="currentColor" '
            f'stroke-width="1.8" stroke-linecap="round" stroke-linejoin="round">{ICONS[name]}</svg>')


# 標誌：信封裡的錄取卡，卡上三個劃記格（兩個空心、一個塗黑）。原圖在 output/branding/，
# 去背裁切後的各尺寸在 site/static/img/（logo-64/96/128、favicon、apple-touch-icon）。
LOGO = ('<img class="logo" src="/static/img/logo-64.png" '
        'srcset="/static/img/logo-64.png 2x, /static/img/logo-96.png 3x" width="32" height="32" alt="">')

LABELS = {"official": "甄選會", "reference": "機讀待核", "confirmed": "多筆一致",
          "single": "單筆參考", "double": "兩筆一致",
          "reported": "比序待核", "pending": "待確認", "none": "資料不足"}
LABEL_HELP = {
    "official": "甄選會公布的門檻，已經雙重核對",
    "reference": "取自甄選會表格的機器轉錄，尚未完成人工核對",
    "confirmed": "至少三筆學生回報說法一致，且已核對分則比序",
    "single": "僅一筆，已核對倍率與分則，仍缺其他人佐證，不納入試算",
    "double": "兩筆回報一致，已核對倍率與分則，樣本有限，不納入試算",
    "reported": "學生回報，比序尚未核對，不納入試算",
}
STANDARDS = {"official", "reference"}


def badge(label):
    mark = icon("check", "ic ic-xs") if label == "confirmed" else ""
    tip = f' title="{LABEL_HELP[label]}"' if label in LABEL_HELP else ""
    return f'<span class="badge b-{esc(label)}"{tip}>{mark}{LABELS.get(label, "待確認")}</span>'


def stage_title(st):
    if st["label"] == "reported":
        return "超篩回報（順序未核對）"
    if st["stage"] == "ratio":
        return "倍率篩選"
    return STAGE_NAMES.get(st["stage"], f'超額篩選第 {st.get("step")} 項' if st["stage"].startswith("over") else st["stage"])


def actual_code(d, year=None):
    return d["years"].get(year or max(d["years"]), {}).get("code") or d["code"].split("-")[0]


def short_stage(st):
    return "超篩線索" if st["label"] == "reported" else STAGE_SHORT.get(st["stage"], stage_title(st))


def subj_chips(subj):
    if not subj:
        return '<span class="subj">採計科目</span>'
    return "".join(f'<span class="subj" title="{esc(SUBJECT_NAMES.get(s, s))}">{esc(s)}</span>' for s in subj)


def fmt_int(n):
    return f"{n:,}"


def per_subject(h):
    if not h or not h.get("subj"):
        return None
    return round(h["value"] / len(h["subj"]), 2)


def latest_year(d):
    ys = [y for y, v in d["years"].items() if v["headline"]]
    return max(ys) if ys else None


def q_head(no, title, note="", right="", tag="h2", hid=None):
    """考卷題型式的區塊標題：一、各關卡門檻（附註）"""
    num = f'<span class="q-no">{NUMERALS[no - 1]}、</span>' if no else ""
    n = f'<span class="q-note">{note}</span>' if note else ""
    idattr = f' id="{hid}"' if hid else ""
    return f'<div class="q-head"><{tag}{idattr}>{num}{esc(title)}</{tag}>{n}{right}</div>'


def digits(code):
    boxes = "".join(f"<i>{esc(c)}</i>" for c in code)
    return f'<span class="digits" aria-label="校系代碼 {esc(code)}">{boxes}</span>'


# ── 版型 ────────────────────────────────────────────────────────
# 手機底部只放前五個，資料說明在頁尾和各頁的說明連結裡。
NAV = [("/", "查校系", "search"), ("/check/", "劃卡試算", "card"), ("/placement/", "落點分析", "placement"),
       ("/intro/", "校系介紹", "book"), ("/advice/", "學長姐的話", "letter"), ("/data/", "資料說明", "info")]


# 畫面出現前先套用深淺色，並標出「劃過卡」「只看一個系」，讓 CSS 預留正確的高度，資料到了畫面不會跳。
# 建站時會算出雜湊放進安全性標頭，改了內容不必另外登記。
THEME_SCRIPT = ('try{var d=document.documentElement.dataset,g=function(k){return localStorage.getItem("at."+k)||""},t=g("theme");'
                'if(t)d.theme=t;if(g("scores").length>2)d.scored="";if(/[?&]dept=./.test(location.search))d.single=""}catch(e){}')


def layout(ctx, *, path, title, desc, body, page="static", jsonld=None, active=None, full_title=False, index=True):
    site_url = ctx["site_url"]
    # canonical 不含查詢參數，篩選條件和指定校系都算同一頁，不會變成大量重複收錄。
    canonical = f'<link rel="canonical" href="{esc(site_url + path)}">' if site_url and index else ""
    robots = "" if index else '<meta name="robots" content="noindex">'
    og = ""
    if site_url:
        image = esc(site_url + "/static/img/og.png")
        og = (f'<meta property="og:url" content="{esc(site_url + path)}">\n<meta property="og:image" content="{image}">\n'
              '<meta property="og:image:width" content="1200">\n<meta property="og:image:height" content="630">\n'
              '<meta name="twitter:card" content="summary_large_image">')
    t = title if full_title else f"{title}｜{SITE_NAME}"
    ld = ""
    if jsonld:
        ld = '<script type="application/ld+json">' + json.dumps(jsonld, ensure_ascii=False).replace("<", "\\u003c") + '</script>'
    demo = ""
    if ctx["demo"]:
        demo = ('<div class="demo-banner" role="note"><span class="demo-stamp">示範資料</span>'
                '<span>目前的門檻與回報都是程式隨機產生的，只用來預覽版面，不是真實篩選結果。</span></div>')
    menu = [row for row in NAV if row[0] != "/placement/" or ctx.get("has_placement")]
    nav = "".join(
        f'<a href="{href}"{" aria-current=page" if active == href else ""}>{esc(label)}</a>' for href, label, _ in menu)
    tabbar = "".join(
        f'<a href="{href}"{" aria-current=page" if active == href else ""}>{icon(ic)}<span>{esc(label)}</span></a>'
        for href, label, ic in menu if href != "/data/")
    v = ctx["asset_version"]
    return f"""<!doctype html>
<html lang="zh-Hant-TW">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1, viewport-fit=cover">
<title>{esc(t)}</title>
<meta name="description" content="{esc(desc)}">
{canonical}{robots}
<meta property="og:type" content="website">
<meta property="og:site_name" content="{SITE_NAME}">
<meta property="og:title" content="{esc(t)}">
<meta property="og:description" content="{esc(desc)}">
<meta property="og:locale" content="zh_TW">
{og}
<meta name="theme-color" content="#fff6f8" media="(prefers-color-scheme: light)">
<meta name="theme-color" content="#171218" media="(prefers-color-scheme: dark)">
<link rel="icon" href="/favicon.ico" sizes="any">
<link rel="icon" href="/static/img/favicon-32.png" type="image/png" sizes="32x32">
<link rel="apple-touch-icon" href="/static/img/apple-touch-icon.png">
<link rel="stylesheet" href="/static/css/style.css?v={v}">
{'<link rel="stylesheet" href="/static/css/submit.css?v=' + v + '">' if page == "submit" else ""}
<script>{THEME_SCRIPT}</script>
{ld}
</head>
<body data-page="{page}">
<a class="skip" href="#main">跳到主要內容</a>
{demo}
<header class="site-header">
  <div class="wrap header-inner">
    <a class="brand" href="/" aria-label="{SITE_NAME} 首頁">{LOGO}<span class="brand-name">AdmitTrace<span class="brand-tw">TW</span></span></a>
    <nav class="top-nav" aria-label="主選單">{nav}</nav>
    <div class="header-tools">
      <button class="icon-btn" type="button" data-open-search aria-label="搜尋校系">{icon("search")}</button>
      <button class="icon-btn" type="button" data-theme-toggle aria-label="切換深色／淺色">{icon("moon", "ic ic-moon")}{icon("sun", "ic ic-sun")}</button>
    </div>
  </div>
</header>
<main id="main" class="wrap">
{body}
</main>
<footer class="site-footer">
  <div class="wrap footer-inner">
    <a class="author-card" href="https://niansia.com/" rel="author">
      <span class="author-avatar" aria-hidden="true">N</span>
      <span><span class="author-by">由 Niansia 製作</span><span class="author-link">niansia.com {icon("arrow", "ic ic-xs")}</span></span>
    </a>
    <nav class="footer-links" aria-label="頁尾">
      <a href="/over/">歷年超篩回報</a><a href="/#schools">依學校找</a><a href="/#groups">依學群找</a>
      <a href="/data/">資料來源與方法</a><a href="/privacy/">隱私說明</a>
      <a href="/submit/">超篩教學與回報</a><a href="/report/">聯絡與勘誤</a>
    </nav>
    <div class="footer-contact">
      <a href="mailto:{CONTACT}">{CONTACT}</a>
      <a href="https://github.com/niansia" rel="author">GitHub @niansia</a>
      <span>若這個專案對你有幫助，歡迎到 <a href="{REPO}">AdmitTraceTW 按 ★ Star</a>（目前為私人專案）。</span>
    </div>
    <p class="footer-note">倍率門檻與學生回報分開標示。歷年資料和落點預測都只供參考，不代表今年的錄取結果。最新規定請查閱<a href="https://www.cac.edu.tw/">大學甄選入學委員會</a>公告。</p>
  </div>
</footer>
<nav class="tabbar" aria-label="快速選單">{tabbar}</nav>
<dialog class="search-sheet" data-search-sheet aria-label="搜尋校系">
  <div class="sheet-panel">
    <div class="search-box" data-search>
      <label class="search-field"><span class="field-tag">校系</span><input type="search" placeholder="校名、科系或代碼" autocomplete="off" enterkeyhint="go" aria-label="搜尋校系" autofocus></label>
      <button class="icon-btn sheet-close" type="button" data-close-search aria-label="關閉">{icon("close")}</button>
      <ul class="search-results" role="listbox" hidden></ul>
    </div>
  </div>
</dialog>
<div class="tooltip" role="tooltip" hidden></div>
<script type="module" src="/static/js/app.js?v={v}"></script>
</body>
</html>
"""


# ── 共用元件 ─────────────────────────────────────────────────────
def sparkline(d, years, w=96, h=30):
    trend = d["trend"]
    if not trend or len(trend[0]["points"]) < 2:
        return ""
    years = range(years[0], years[-1] + 1)
    pts = {p["year"]: p["value"] for p in trend[0]["points"]}
    breaks = {p["year"] for p in trend[0]["points"] if p.get("break_before")}
    vals = list(pts.values())
    lo, hi = min(vals), max(vals)
    if hi - lo < 2:
        mid = (hi + lo) / 2
        lo, hi = mid - 1, mid + 1
    pad = 4
    xs = {y: pad + i * (w - 2 * pad) / max(1, len(years) - 1) for i, y in enumerate(years)}
    ys = lambda v: pad + (hi - v) * (h - 2 * pad) / (hi - lo)
    segs, cur = [], []
    for y in years:
        if y in breaks and cur:
            segs.append(cur)
            cur = []
        if y in pts:
            cur.append(f"{xs[y]:.1f},{ys(pts[y]):.1f}")
        elif cur:
            segs.append(cur)
            cur = []
    if cur:
        segs.append(cur)
    lines = "".join(f'<polyline points="{" ".join(s)}"/>' for s in segs if len(s) > 1)
    # 只畫最後一年和前後都斷掉的孤立點
    isolated = {s[0] for s in segs if len(s) == 1}
    last_y = max(pts)
    dots = ""
    for y, v in sorted(pts.items()):
        p = f"{xs[y]:.1f},{ys(v):.1f}"
        if y == last_y or p in isolated:
            dots += f'<circle cx="{xs[y]:.1f}" cy="{ys(v):.1f}" r="{2.8 if y == last_y else 2}"/>'
    return (f'<svg class="spark" viewBox="0 0 {w} {h}" width="{w}" height="{h}" aria-hidden="true">'
            f'{lines}{dots}</svg>')


SCHOOL_SHORT = {
    "國立臺灣大學": "臺大", "國立政治大學": "政大", "國立清華大學": "清大", "國立陽明交通大學": "陽明交大",
    "國立成功大學": "成大", "國立臺灣師範大學": "師大", "國立中央大學": "中央", "國立中興大學": "中興",
    "國立中山大學": "中山", "國立臺北大學": "北大", "國立臺北科技大學": "北科", "國立臺灣科技大學": "台科",
    "高雄醫學大學": "高醫", "臺北醫學大學": "北醫", "中國醫藥大學": "中國醫", "長庚大學": "長庚",
    "輔仁大學": "輔大", "東吳大學": "東吳", "淡江大學": "淡江", "逢甲大學": "逢甲", "國立中正大學": "中正",
    "國立暨南國際大學": "暨大", "國立東華大學": "東華", "國立臺灣海洋大學": "海大", "中國文化大學": "文化",
    "世新大學": "世新", "銘傳大學": "銘傳",
}
DEPT_SHORT = {
    "資訊工程": "資工", "電機工程": "電機", "機械工程": "機械", "化學工程": "化工", "土木工程": "土木",
    "企業管理": "企管", "工商管理": "工管", "外國語文": "外文", "資訊科學": "資科", "物理治療": "物治",
    "社會工作": "社工", "工業設計": "工設", "工業管理": "工管", "管理科學": "管科", "新聞傳播": "新傳",
    "英國語文": "英文", "中國文學": "中文", "動物科學技術": "動科", "地理環境資源": "地理",
    "大氣科學": "大氣", "海洋科學": "海科", "應用數學": "應數", "觀光事業": "觀光", "食品科學": "食科",
}


def short_name(d, sep=""):
    school = SCHOOL_SHORT.get(d["school"], d["school"].replace("國立", "").replace("大學", "大"))
    name = d["name"]
    for full, short in DEPT_SHORT.items():
        if name.startswith(full):
            return f"{school}{sep}{short}"
    for suffix in ("學士學位學程", "學系", "系"):
        if name.endswith(suffix) and len(name) > len(suffix) + 1:
            name = name[: -len(suffix)]
            break
    return f"{school}{sep}{name}"


def search_box(extra_cls="", autofocus=False):
    af = " autofocus" if autofocus else ""
    return f"""<div class="search-box {extra_cls}" data-search>
    <label class="search-field">{icon("search")}<input type="search" placeholder="搜尋校系、簡稱或代碼" autocomplete="off" enterkeyhint="go" aria-label="搜尋校系"{af}><kbd>/</kbd></label>
    <ul class="search-results" role="listbox" hidden></ul>
  </div>"""


def omr_scorecard(title="我的學測級分", sub="點橢圓格劃記，再點一次取消", foot=True, paths=""):
    ft = '<p class="omr-foot">級分只存在你的瀏覽器，不會上傳。</p>' if foot else ""
    return f"""<section class="omr omr-score" aria-label="{esc(title)}">
  <div class="omr-head"><h2>{esc(title)}</h2><span class="omr-sub">{esc(sub)}</span>
    <span class="omr-tools"><button type="button" class="link-btn" data-clear-scores hidden>清除</button><button type="button" class="link-btn omr-toggle" data-score-toggle hidden>修改級分</button></span></div>
  <div data-score-strip></div>
  <div class="score-editor" data-score-editor></div>
  {paths}{ft}
</section>"""


def year_span(years):
    if len(years) > 1 and years[-1] - years[0] + 1 == len(years):
        return f"{years[0]}–{years[-1]}"
    return "、".join(map(str, years))


def score_paths(ctx, years):
    """同一份級分的兩條路：左邊是已經發生的結果，右邊是模型估算。首頁用。"""
    latest = years[-1]
    forecast = ctx.get("placement")
    ahead = ""
    if forecast:
        ahead = f"""<a class="path path-next" href="/placement/">
      <span class="path-tag">估算今年</span><b>{forecast["year"]} 學年落點分析 {icon("arrow", "ic ic-sm")}</b>
      <small>用模型估算各關達到倍率門檻的機率</small></a>"""
    return f"""<div class="paths">
    <div class="path path-past"><a href="/check/"><span class="path-tag">對照歷年</span><b>{latest} 學年劃卡試算 {icon("arrow", "ic ic-sm")}</b>
      <small>和當年公布的實際門檻逐關比</small></a>
      <div class="omr-result" data-home-result aria-live="polite"></div></div>
    {ahead}
  </div>"""


def mode_switch(ctx, active):
    """試算與落點頁共用的切換列。級分是同一份，年度和意思不同，所以兩邊都寫清楚。"""
    forecast = ctx.get("placement")
    if not forecast:
        return ""
    span = year_span(ctx["years"])
    rows = (("check", "/check/", "劃卡試算", f"對照 {span} 年實際門檻"),
            ("placement", "/placement/", "落點分析", f"估算 {forecast['year']} 年達標機率"))
    return '<nav class="mode-switch" aria-label="級分的兩種看法">' + "".join(
        f'<a href="{href}" data-mode="{key}"{" aria-current=" + chr(34) + "page" + chr(34) if key == active else ""}><b>{name}</b><small>{note}</small></a>'
        for key, href, name, note in rows) + "</nav>"


# ── 首頁 ────────────────────────────────────────────────────────
def over_items(depts):
    """可公布的超篩回報，新年度、筆數多的在前。"""
    rows = [(year, d, st) for d in depts for year, y in d["years"].items() for st in y["stages"]
            if st["stage"].startswith("over") and st["value"] is not None and st["n"] >= 1]
    rows.sort(key=lambda r: (-r[0], -r[2]["n"], r[1]["school_code"], r[1]["name"], r[2]["stage"]))
    return rows


def over_row(year, d, st):
    """一列超篩回報，保留該年度的真實代碼與比序狀態。"""
    code = actual_code(d, year)
    search = " ".join([d["school"], d["name"], short_name(d), code])
    title = short_stage(st) if st["label"] != "reported" else "比序待核"
    return f"""<a class="over-row" href="/d/{esc(d["code"])}/?year={year}#over-{year}" data-over-year="{year}" data-trust="{st['label']}" data-keywords="{esc(search)}">
          <span class="over-dept"><small>{esc(d["school"])} · {esc(code)}</small><b>{esc(d["name"])}</b></span>
          <span class="over-subj"><small>{year} · {esc(title)}</small>{esc(combo_label(st["subj"]))}</span>
          <span class="over-score"><b>{esc(st["value"])}</b><small>{st["n"]} 筆 · {LABELS[st["label"]]}</small></span>
          {icon("arrow", "ic ic-sm")}</a>"""


OVER_NOTE = ('超篩只比最後一關同分的人。單筆與兩筆回報已核對當年倍率與分則，僅供參考。'
             '試算限比序已核、至少三筆一致的項目。<a href="/data/">可信度怎麼看</a>')


def over_page(ctx, model):
    depts = list(model["depts"].values())
    rows = over_items(depts)
    years = sorted({year for d in depts for year in d["years"]}, reverse=True)
    options = "".join(f'<option value="{yr}">{yr} 學年度</option>' for yr in years)
    span = year_span(model["years"])
    body = f"""
<nav class="crumbs" aria-label="路徑"><a href="/">首頁</a><span>／</span><span>超篩回報</span></nav>
<header class="list-head">
  <h1>歷年超篩級分回報</h1>
  <p class="lh-meta"><span>{span} 學年度</span><span>共 {len(rows)} 項</span></p>
  <p class="lede">最後一關剛好同分、人數又超過預計甄試人數時，才會再比超篩。公開的篩選標準表沒有列出超篩級分，這裡整理學生問卷的回報。<a href="/submit/">看結果截圖與填寫教學</a></p>
</header>
<section class="over-section" id="over" aria-label="超篩回報清單">
      <div class="over-filter">
        <label class="filter-field">{icon("search", "ic ic-sm")}<input type="search" data-over-search placeholder="校名、科系、簡稱或代碼" aria-label="篩選超篩回報"></label>
        <label class="select-field"><select data-over-filter aria-label="超篩回報學年度"><option value="">全部年度</option>{options}</select></label>
      </div>
      <div class="trust-tabs" role="group" aria-label="依回報可信度篩選">
        <button type="button" data-trust-filter="" aria-pressed="true">全部</button>
        <button type="button" data-trust-filter="confirmed" aria-pressed="false">多筆一致</button>
        <button type="button" data-trust-filter="double" aria-pressed="false">兩筆一致</button>
        <button type="button" data-trust-filter="single" aria-pressed="false">單筆參考</button>
        <button type="button" data-trust-filter="reported" aria-pressed="false">比序待核</button>
      </div>
      <div class="sheet flush over-rows">{"".join(over_row(*r) for r in rows)}
        <p class="empty" data-over-empty hidden>沒有符合條件的超篩回報，可用右上角的搜尋查閱倍率最低級分。</p>
      </div>
      <div class="over-footer"><span data-over-count role="status"></span><button type="button" class="link-btn" data-over-more hidden>顯示更多</button></div>
      <p class="note">{OVER_NOTE}</p>
</section>"""
    return layout(ctx, path="/over/", title="歷年超篩級分回報", page="over", active="/",
                  desc=f"{span} 學年度大學申請入學超額篩選實際比到幾級分，{len(rows)} 項學生回報，依學年度、校系與可信度查詢。",
                  body=body)


def home_page(ctx, model):
    depts = list(model["depts"].values())
    years = model["years"]
    yr, latest = year_span(years), years[-1]
    forecast = ctx.get("placement")
    # 搜尋範例：回報多、名稱短，而且學群不重複
    hot = sorted((d for d in depts if d["n_reports"]), key=lambda d: -d["n_reports"])[:60]
    quick, seen = {}, set()
    for d in hot:
        if len(short_name(d)) <= 6 and d["group"] not in seen and len(quick) < 3:
            seen.add(d["group"])
            quick[short_name(d, " ")] = d["code"]
    quick_links = "".join(f'<a href="/d/{esc(code)}/">{esc(name)}</a>' for name, code in quick.items())
    group_counts, schools, school_names = {}, {}, {}
    for d in depts:
        group_counts[d["group"]] = group_counts.get(d["group"], 0) + 1
        key = d["school_code"]
        schools[key] = schools.get(key, 0) + 1
        school_names[key] = max(school_names.get(key, (0, "")), (max(d["years"]), d["school"]))
    group_links = "".join(
        f'<a class="idx" href="/g/{slug}/"><span>{esc(g)}</span><span class="count">{group_counts[g]}</span></a>'
        for g, slug in GROUPS if group_counts.get(g))
    school_links = "".join(
        f'<a class="idx" href="/s/{esc(c)}/" data-school="{esc(name + SCHOOL_SHORT.get(name, "") + c)}">'
        f'<span>{esc(name)}</span><span class="count">{n}</span></a>'
        for c, n in sorted(schools.items()) for _, name in (school_names[c],))
    sections = []

    def add(cls, title, note, content, right="", hid=None):
        sections.append(f'<section class="{cls}"{f" id={chr(34)}{hid}{chr(34)}" if hid else ""}>'
                        f'{q_head(len(sections) + 1, title, note, right)}{content}</section>')

    over = over_items(depts)
    if over:
        more = f'<a class="more-link" href="/over/">查全部 {len(over)} 項 {icon("arrow", "ic ic-xs")}</a>'
        add("home-top", "超篩比到幾級分", f"{over[0][0]} 學年，回報最多的校系",
            f'<div class="sheet flush over-rows">{"".join(over_row(*r) for r in over[:6])}</div><p class="note">{OVER_NOTE}</p>',
            more, "over")
    if group_links:
        add("home-groups", "依學群找", "依系名分類，數字為歷年校系數", f'<div class="idx-grid">{group_links}</div>', hid="groups")
    add("home-schools", "依學校找", f"共 {len(schools)} 校", f"""
    <label class="filter-field school-filter">{icon("search", "ic ic-sm")}<input type="search" data-school-filter aria-label="篩選學校" placeholder="輸入校名或簡稱，如成大"></label>
    <div class="idx-grid idx-wide">{school_links}</div>
    <p class="empty" data-school-empty role="status" hidden>查無這間學校，請試試校名或代碼。</p>""", hid="schools")

    # 選系除了分數，還要看資格、內容和別人的經驗
    comments = len(model.get("advice") or [])
    new = any(d.get("program") for d in depts)
    rows = [("/intro/#groups", "這個組別我能報嗎", "青年儲蓄、公費、弱勢等組別的資格與綁約"),
            ("/intro/#majors", "這個系在學什麼", "依學類看課程內容和入學前該知道的事")]
    if comments:
        rows.append(("/advice/", "學長姐怎麼選、怎麼準備", f"{fmt_int(comments)} 則歷年問卷的匿名留言"))
    if new:
        rows.append(("/data/#new-programs", "今年有哪些新系組", "新設與首次招生的校系，沒有歷年門檻可比"))
    add("home-beyond", "分數以外", "填志願前再看一眼", '<ul class="sheet more-links link-grid">' + "".join(
        f'<li><a href="{href}"><b>{title}</b><span>{text}</span></a></li>' for href, title, text in rows) + "</ul>")
    ahead = ""
    if forecast:
        ahead = f"""<div class="ex"><span class="ex-no">4</span><div><h3>落點分析是估算，不是門檻</h3><p>劃卡試算比的是已經公布的結果。落點分析用歷年分布和 {forecast["setting_year"]} 年倍率推估 {forecast["year"]} 年第一階段的達標機率，不含同分超篩和第二階段，也不是錄取機率。<a href="/placement/#method">機率怎麼看</a></p></div></div>"""
    add("home-explain", "怎麼讀這些數字", "", f"""
    <div class="explain">
      <div class="ex"><span class="ex-no">1</span><div><h3>先看倍率最低級分</h3><p>先確認通過檢定，再依序比每一關。若同一關列出多科，請加總這幾科的級分。</p></div></div>
      <div class="ex"><span class="ex-no">2</span><div><h3>最後一關同分才看超篩</h3><p>最後一關剛好達標，又因同分超出預計甄試人數時，才會依校系規定逐項比序。</p></div></div>
      <div class="ex"><span class="ex-no">3</span><div><h3>分清楚數字的來源</h3><p>甄選會公布各關倍率門檻。超篩級分來自 {fmt_int(model["n_reports"])} 筆學生回報，個人通過分數不等於門檻。<a href="/data/">查看核對方法</a></p></div></div>
      {ahead}
    </div>""")
    examples = f'<p class="quick-links"><span>試試看</span>{quick_links}</p>' if quick else ""
    n_groups = len([g for g, _ in GROUPS if group_counts.get(g)])
    intro = f"查 {yr} 年各校系的倍率與超篩門檻"
    intro += f"，劃上級分對照歷年，再估算 {forecast['year']} 年落點。" if forecast else "，劃上級分就能逐關對照。"
    body = f"""
<div class="home">
  <section class="home-search">
    <div class="home-heading"><div><p class="kicker">大學申請入學<span>／</span>{yr} 學年度</p>
    <h1 class="home-title">第一階段篩選門檻</h1>
    <p class="home-meta">{intro}</p></div>
    <img src="/static/img/logo-512.png" alt="" width="112" height="112"></div>
    {search_box("home-search-box")}
    {examples}
    <nav class="entries" aria-label="其他查法"><a class="entry" href="#schools"><span class="e-label">依學校找</span><span class="e-value">{len(schools)}<small>所</small></span></a>{f'<a class="entry" href="#groups"><span class="e-label">依學群找</span><span class="e-value">{n_groups}<small>類</small></span></a>' if group_links else ""}{f'<a class="entry" href="/over/"><span class="e-label">超篩回報</span><span class="e-value">{len(over)}<small>項</small></span></a>' if over else ""}</nav>
  </section>
  <aside class="home-card">{omr_scorecard(paths=score_paths(ctx, years))}</aside>
  {"".join(sections)}
</div>
"""
    jsonld = {"@context": "https://schema.org", "@type": "WebSite", "name": SITE_NAME,
              "description": "大學申請入學第一階段篩選（含超額篩選）歷年門檻與落點分析", "inLanguage": "zh-Hant-TW",
              "author": AUTHOR}
    if ctx["site_url"]:
        jsonld["url"] = ctx["site_url"] + "/"
    title = f"{SITE_NAME}｜申請入學第一階段篩選門檻" + ("與落點分析" if forecast else "")
    return layout(ctx, path="/", title=title, full_title=True,
                  desc=f"查詢 {yr} 學年度大學申請入學第一階段倍率與超額篩選門檻"
                       + (f"，輸入學測級分對照歷年並估算 {forecast['year']} 年落點" if forecast else "")
                       + f"。整理各關最低級分與 {model['n_reports']:,} 筆學生回報，級分不上傳。",
                  body=body, page="home", jsonld=jsonld, active="/")


# ── 校系頁 ──────────────────────────────────────────────────────
def check_chips(y):
    """檢定標準：一科一格，標準和換算級分寫在一起；前端再依使用者的級分標出是否達標。"""
    marks = y.get("marks") or {}
    chips = []
    for part in str(y.get("check") or "").split(";"):
        subj, _, mark = part.strip().partition(":")
        if not subj:
            continue
        cut = marks.get(subj)
        if cut is None:
            chips.append(f'<li class="ck ck-self"><span>{esc(subj)} {esc(mark)}</span></li>')
        else:
            chips.append(f'<li class="ck" data-check="{esc(subj)}" data-cut="{esc(cut)}"><span>{esc(subj)} {esc(mark)}</span>'
                         f'<b>{esc(cut)}</b><span class="ck-you" data-check-you></span></li>')
    if not chips:
        return ""
    notes = []
    if "數A" in marks and "數B" in marks:
        notes.append("數 A、數 B 擇一達標即可。")
    if any("ck-self" in c for c in chips):
        notes.append("虛線框的項目無法用學測級分換算，請自行確認。")
    note = f'<p class="note">{"".join(notes)}</p>' if notes else ""
    return f'<h3>先通過檢定</h3><ul class="checks">{"".join(chips)}</ul>{note}'


def step_row(st, no, show_badge=True):
    mult = f'<span class="step-mult">{st["mult"]:g} 倍</span>' if st.get("mult") else ""
    over = st["stage"].startswith("over")
    val = '<span class="step-none">資料不足</span>'
    if st["value"] is not None:
        val = f'<b>{esc(st["value"])}</b>'
    stats = "" if st["label"] in STANDARDS or not st["n"] else f'<span>{st["n"]} 筆回報</span>'
    cls = "step" + (" step-over" if over else "") + (" step-empty" if st["value"] is None else "")
    data = (f' data-subj="{esc(combo_key(st["subj"]))}" data-value="{esc(st["value"]) if st["value"] is not None else ""}"'
            f' data-stage="{esc(st["stage"])}" data-label="{esc(st["label"])}"')
    title = stage_title(st) if over else "倍率"
    return (f'<li class="{cls}"{data}><span class="step-no">{"·" if st["label"] == "reported" else st.get("step") or no}</span>'
            f'<div class="step-main"><div class="step-title"><span>{esc(title)}{mult}</span>'
            f'<span class="step-subj">{subj_chips(st["subj"])}</span></div>'
            f'<div class="step-meta">{badge(st["label"]) if show_badge else ""}{stats}</div><div class="step-you" data-step-you></div></div>'
            f'<div class="step-val">{val}</div></li>')


def year_advice(year, comments):
    """只顯示去識別後的文字，不連結任何單筆回報。"""
    if not comments:
        return ""
    def quotes(items):
        return "".join(f'<blockquote>{esc(text)}</blockquote>' for text in items)
    extra = ""
    if len(comments) > 2:
        extra = (f'<details><summary>再看 {len(comments) - 2} 則留言</summary>'
                 f'{quotes(comments[2:])}</details>')
    return f"""<section class="dept-advice" id="advice-{year}" aria-labelledby="advice-title-{year}">
    <div class="advice-label">
      <h3 id="advice-title-{year}">{icon("letter", "ic ic-sm")}{year} 學年 · 學長姐的話</h3>
      <a href="/advice/?year={year}">看同年其他留言 {icon("arrow", "ic ic-xs")}</a>
    </div>
    {quotes(comments[:2])}{extra}
    <p class="note">匿名原句或節錄，僅供參考。留言不納入門檻與試算。</p>
  </section>"""


def change_description(year, panel, first_year):
    compare = panel.get("comparison")
    if panel.get("program"):
        return f'{year} 學年度{panel["program"]["kind"]}'
    if not compare:
        if panel.get("first_seen"):
            return "本站收錄起始年" if year == first_year else "本站首次收錄，尚無前一年可比資料"
        return "缺前一年可比資料"
    flags = list(compare["flags"])
    if not compare["ratio_known"]:
        flags.append("倍率資料不全")
    if not compare["over_known"]:
        flags.append("超篩比序未齊")
    if not flags:
        flags.append("檢定、倍率與超篩規則相同")
    return f'與 {year-1} 年相比，' + "、".join(flags)


def rule_details(previous, current):
    """只列改變的欄位，左側為上一年，右側為目前學年。"""
    fields = []
    flags = (current.get("comparison") or {}).get("flags", [])
    if not flags:
        return ""
    if "檢定標準變更" in flags:
        fields.append(("檢定", [p["check"].replace(";", "、").replace(":", " ") or "未列檢定"
                              for p in (previous, current)]))
    if any("倍率" in f for f in flags):
        fields.append(("倍率", [" → ".join(f'{combo_key(r["subj"])} {r["mult"]:g} 倍'
                                          for r in p["screening"]) for p in (previous,current)]))
    if any("超篩" in f for f in flags):
        fields.append(("超篩", [" → ".join(map(combo_key, p["over_order"])) or "分則列無"
                              for p in (previous,current)]))
    return "".join(f'<div class="rule-diff"><b>{k}</b><span>{esc(a)}</span><span>{esc(b)}</span></div>'
                   for k,(a,b) in fields)


def change_notice(year, panel, first_year):
    if "comparison" not in panel:
        return ""
    changed = (panel.get("comparison") or {}).get("flags")
    style = " changed" if changed else ""
    if panel.get("program"):
        style = " opening"
    return (f'<a class="compare-link{style}" href="#criteria"><span>{esc(change_description(year,panel,first_year))}</span>'
            f'<b>對照各年順序 {icon("arrow","ic ic-xs")}</b></a>')


def program_note(d):
    p = d.get("program")
    if not p:
        return ""
    return (f'<div class="opening-note"><b>{p["year"]} 年{esc(p["kind"])}</b><span>{esc(p["note"])}'
            f' 本站沒有這個系組更早的同名紀錄。<a href="{esc(p["source"])}">查公告</a></span></div>')


def sequence(panel, over=False):
    if over and not panel["order_known"]:
        return '<span class="seq-empty">尚缺當年分則比序</span>'
    if over and not panel["over_order"]:
        return '<span class="seq-empty">分則列為「無」</span>'
    if not over and panel["incomplete"]:
        return '<span class="seq-empty">資料不全或含特殊項目，請查當年原表</span>'
    steps = {st["step"]: st for st in panel["stages"] if st["stage"].startswith("over") == over
             and st["stage"] != "min" and st.get("step")}
    groups = panel["over_order"] if over else [r["subj"] for r in panel["screening"]]
    parts = []
    for i, subjects in enumerate(groups, 1):
        st = steps.get(i)
        extra = value = ""
        if st:
            value = f'<b>{esc(st["value"])}</b>'
            detail = f'{st["n"]} 筆 · {LABELS[st["label"]]}' if over else f'{st["mult"]:g} 倍'
            extra = f'<small>{esc(detail)}</small>'
        parts.append(f'<li><span><i>{i}</i>{esc(combo_key(subjects))}{value}</span>{extra}</li>')
    return f'<ol class="seq">{"".join(parts)}</ol>'


def criteria_section(d, years_all):
    if not any("comparison" in panel for panel in d["years"].values()):
        return ""
    rows = []
    missing = []
    for year in reversed(years_all):
        panel = d["years"].get(year)
        if not panel:
            if not d.get("program") or year >= d["program"]["year"]:
                missing.append(str(year))
            continue
        cmp = panel["comparison"] or {}
        alert = " changed" if cmp.get("flags") else ""
        caption = "分則存檔（原連結可能失效）" if "availability=archived" in (panel.get("order_url") or "") else "分則"
        source = (f'<a href="{esc(panel["order_url"])}">{caption}</a>' if panel.get("order_url") else "")
        actual = "當年有超篩" if panel["over"] else "當年未超篩"
        if panel["over"] and not any(s["stage"].startswith("over") for s in panel["stages"]):
            actual += "，尚無可列級分"
        if any(s["label"]=="reported" for s in panel["stages"]):
            actual += "，回報順序待核"
        check = "、".join(t.strip().replace(":", " ") for t in panel["check"].split(";") if t.strip())
        status = " · 機讀待核" if any(s["label"]=="reference" for s in panel["stages"]) else ""
        changes = rule_details(d["years"].get(year-1),panel)
        if changes:
            changes = (f'<details class="rule-info"><summary>查看 {year-1} → {year} 年變更明細</summary>'
                       f'<div class="rule-diff"><b>項目</b><b>{year-1} 學年</b><b>{year} 學年</b></div>'
                       f'{changes}</details>')
        rows.append(f"""<article class="criteria-row" data-criteria-year="{year}">
  <div class="criteria-summary"><a href="?year={year}#yp-{year}" data-select-year="{year}">{year} 學年</a>
    <span class="change-label{alert}">{esc(change_description(year,panel,years_all[0]))}</span>
    <small>{esc(panel["code"])}　<a href="{esc(panel["url"])}">原表</a> {source}</small>
  </div>
  {changes}<div class="criteria-grid">
    <div><h3>倍率篩選<small>最低級分{status}</small></h3>{sequence(panel)}
      <p>檢定　{esc(check) if check else "未列檢定"}</p></div>
    <div><h3>同分超篩<small>分則順序</small></h3>{sequence(panel,True)}<p>{actual}</p></div>
  </div>
</article>""")
    foot = ""
    if missing:
        foot = (f'<p class="note">本站未收錄 {"、".join(missing)} 學年度的同名系組。可能涉及更名、分組或資料缺漏，'
                '僅憑缺年無法判定新設或停招。</p>')
    return f"""<section id="criteria" class="dsec">
    {q_head(2, "歷年採計與比序")}
    <div class="sheet compare-sheet">
    <p class="note top">依編號順序篩選，「+」表示同一關加總。倍率看甄選會最低級分，超篩看校系分則。超篩級分來自學生回報，只有科目時表示尚無該項可列級分。</p>
    {"".join(rows)}{foot}</div></section>"""


def calculation_chain(panel):
    return [[s["stage"], combo_key(s["subj"]), s["value"], s["label"], s["n"]]
            for s in panel["stages"] if s["value"] is not None and s["stage"] != "min"
            and s["label"] not in {"single","double","reported"}]


def program_directory(model):
    items = [d for d in model["depts"].values() if d.get("program")]
    if not items:
        return ""
    sections = []
    for year in reversed(model["years"]):
        batch = [d for d in items if d["program"]["year"]==year]
        if not batch:
            continue
        links = []
        for d in sorted(batch, key=lambda d:d["program"]["code"]):
            p = d["program"]
            links.append(f'<li><span>{esc(p["kind"])}</span><a href="/d/{esc(d["code"])}/?year={year}">'
                         f'{esc(d["school"])}　{esc(p["name"])}</a><a href="{esc(p["source"])}">公告</a></li>')
        opened = "" if sections else " open"
        sections.append(f'<details{opened}><summary>{year} 學年度 · {len(batch)} 個系組</summary><ul>{"".join(links)}</ul></details>')
    return f"""<section id="new-programs">{q_head(6,"新設與首招系組", f"已查證 {len(items)} 個系組")}
    <div class="sheet openings">
    <p>依教育部核定資料及校方公告整理，僅列本站能核對的項目。新增組別與既有學系分開看，首次收錄也可能來自改名或資料缺漏。</p>
    {"".join(sections)}</div></section>"""


def year_panel(year, y, active, source, dept_name="", first_year=111):
    ratio = [s for s in y["stages"] if s["stage"] == "ratio"]
    over = [s for s in y["stages"] if s["stage"].startswith("over")]
    minimum = next((s for s in y["stages"] if s["stage"] == "min"), None)

    def steps(stages, show_badge=True):
        return f'<ol class="steps">{"".join(step_row(s, i + 1, show_badge) for i, s in enumerate(stages))}</ol>'

    meta = []
    if y.get("name") and y["name"] != dept_name:   # 當年系名不同才需要再寫一次
        meta.append(f'<span class="ym">{esc(y["name"])}</span>')
    if y.get("subjects"):
        meta.append(f'<span class="ym"><span class="ym-k">採計</span>{subj_chips(y["subjects"])}</span>')
    if y.get("quota"):
        meta.append(f'<span class="ym"><span class="ym-k">名額</span>{esc(y["quota"])}</span>')
    meta.append(f'<span class="ym"><span class="ym-k">回報</span>{y["n_reports"]} 筆</span>')
    comments = y.get("advice") or []
    if comments:
        meta.append(f'<a class="ym" href="#advice-{year}">{icon("letter", "ic ic-sm")}學長姐的話 {len(comments)} 則</a>')

    # 各關來源相同時只在標題標一次，不用每一列重複
    labels = {s["label"] for s in ratio}
    one_source = len(labels) == 1
    ratio_badge = badge(ratio[0]["label"]) if one_source else ""
    ratio_html = steps(ratio, not one_source) if ratio else '<p class="empty">缺少可辨識的倍率門檻。</p>'
    if y.get("incomplete"):
        ratio_html += '<p class="aside-note">倍率資料不完整或含特殊項目，這一年不提供試算。</p>'
        if y.get("steps_raw") and not ratio and str(y["steps_raw"]).count("|") <= 6:
            ratio_html += f'<p class="aside-note">原表記載 {esc(y["steps_raw"])}</p>'
    if source:
        name = esc(source["name"])
        report = y.get("url") or source.get("url")
        src = f'<a href="{esc(report)}">{name}</a>' if report else name
        if source.get("marks_url") and y.get("marks"):
            src += f' · <a href="{esc(source["marks_url"])}">大考中心五標</a>'
        ratio_html += f'<p class="note">倍率資料取自 {src}</p>'
    if any(s["label"] == "reference" for s in ratio):
        ratio_html += '<p class="note">機讀待核代表由甄選會表格轉錄，尚未完成雙重人工核對。</p>'

    extra = []
    if y.get("over") is False:
        extra.append("這一年未進行同級分超額篩選。")
    elif y.get("over") is True:
        if not any(s["value"] is not None for s in over):
            extra.append("這一年有超篩。甄選會未公布超篩級分，目前沒有足夠一致的門檻回報。")
        else:
            extra.append("最後一關同分時才比。以下級分來自學生回報。")
    elif not over:
        extra.append("尚無法確認這一年是否有超額篩選。")
    if any(s["label"] == "reported" for s in over):
        extra.append("比序尚未經校系分則核對，僅供參考，不列入試算。")
    if any(s["label"] in ("single","double") for s in over):
        extra.append("單筆或兩筆回報已核對當年度倍率與分則，樣本少，僅供參考，不列入試算。")
    if y.get("over_order"):
        order = " → ".join("+".join(esc(k) for k in subj) for subj in y["over_order"])
        label = f'<a href="{esc(y["order_url"])}">分則比序</a>' if y.get("order_url") else "分則比序"
        extra.append(f"{label}　{order}" if y.get("over") else f"分則預列順序　{order}（當年未啟用）")
        if "availability=archived" in (y.get("order_url") or ""):
            extra.append("比序依校方歷年簡章存檔核對，原校連結可能已失效。")
    elif y.get("order_known"):
        extra.append("分則的同級分超額篩選方式列為「無」。")
    elif y.get("over") and "order_known" in y:
        extra.append("尚缺當年的校系分則比序，不能沿用其他年份的科目順序。")
    bounds = y.get("bounds")
    bounds_html = ""
    if bounds and bounds["n"] >= MIN_N:
        nums = []
        for key, label in (("pass_min", "通過者最低"), ("fail_max", "未過者最高")):
            if bounds.get(key) is not None:
                nums.append(f'{label} <b>{esc(bounds[key])}</b>')
        ordered = "首個可區分的比序" if bounds.get("ordered") else "比序待核對"
        if nums:
            bounds_html = (f'<div class="bounds"><h4>同分回報 · {esc(combo_label(bounds["subj"]))}（{bounds["n"]} 筆，{ordered}）</h4>'
                           f'<p>{" ／ ".join(nums)}</p><small>這是最後一關同分者的個人成績，不能當作超篩門檻。</small></div>')
    if minimum and minimum["value"] is not None:
        extra.append(f'通過者回報的 {esc(combo_label(minimum["subj"]))} 最低總和為 {minimum["value"]}（{minimum["n"]} 筆），不能當作超篩門檻。')
    extra = "".join(f'<p class="aside-note">{msg}</p>' for msg in extra)
    over_html = steps(over) if over else ""
    dist = y.get("dist")
    if dist and (dist.get("pass") or dist.get("fail")):
        s = dist.get("pass_summary")
        summary = ""
        if s:
            summary = (f'<p class="dist-summary">通過者：最低 <b>{s["min"]:g}</b> · 中位數 <b>{s["med"]:g}</b> · 最高 <b>{s["max"]:g}</b></p>')
        dist_html = (f'<div class="dist-block"><h3>回報者的 {esc(combo_label(dist["subj"]))} 總和分布 <span class="n">n={dist["n"]}</span></h3>'
                     f'<div class="chart" data-chart="dist" data-year="{year}"></div>{summary}</div>')
    elif dist and dist.get("n"):
        dist_html = '<p class="empty small dist-block">為保護回報者，樣本不足時不顯示級分分布。</p>'
    else:
        dist_html = ""
    hidden = "" if active else " hidden"
    return (f'<div class="year-panel" role="tabpanel" id="yp-{year}" aria-labelledby="yt-{year}" data-year="{year}"{hidden}>'
            f'<div class="year-meta">{"".join(meta)}</div>{change_notice(year,y,first_year)}'
            f'{check_chips(y)}<h3>倍率篩選最低級分{ratio_badge}</h3>{ratio_html}'
            f'<h3 id="over-{year}" class="over-heading">同級分超額篩選</h3>{extra}{over_html}{bounds_html}{dist_html}'
            f'{year_advice(year, comments)}</div>')


def trend_table(d):
    rows = []
    for year, y in sorted(d["years"].items(), reverse=True):
        for st in y["stages"]:
            if st["value"] is None:
                continue
            agree = f'{round(st["agree"] * 100)}%' if st.get("agree") is not None and st["n"]>1 else "—"
            stats = ('<td colspan="2" class="num">不適用</td>' if st["label"] in STANDARDS else
                     f'<td class="num">{st["n"]}</td><td class="num">{agree}</td>')
            rows.append(f'<tr><td>{year}</td><td>{esc(stage_title(st))}</td><td>{esc(combo_label(st["subj"]))}</td>'
                        f'<td class="num">{esc(st["value"])}</td>{stats}<td>{LABELS[st["label"]]}</td></tr>')
    if not rows:
        return ""
    return ('<details class="table-view"><summary>看表格（所有年度、所有關卡）</summary><div class="table-scroll"><table>'
            '<thead><tr><th>學年度</th><th>關卡</th><th>科目</th><th class="num">門檻</th><th class="num">回報</th><th class="num">一致率</th><th>來源</th></tr></thead>'
            f'<tbody>{"".join(rows)}</tbody></table></div></details>')


def headline_field(d, y, active):
    hidden = "" if y == active else " hidden"
    attrs = f'data-headline="{y}"{hidden}'
    h = d["years"][y]["headline"]
    if not h:
        listed = any(s["value"] is not None for s in d["years"][y]["stages"])
        text = "含無法用學測級分換算的項目，請看下方各關門檻。" if listed else "這一年沒有可比較的門檻。"
        return (f'<div class="field f-hl" {attrs}><span class="f-label">{y} 學年度</span>'
                f'<span class="f-value f-empty">{text}</span></div>')
    description = []
    before = [s for s in d["years"][y]["stages"] if s["stage"] == "ratio" and s["value"] is not None
              and not (h["stage"] == "ratio" and combo_key(s["subj"]) == combo_key(h["subj"]))]
    if before:
        description.append("前面還要過 " + "、".join(f'{combo_label(s["subj"])} {s["value"]}' for s in before))
    if h["label"] in STANDARDS:
        if d["years"][y].get("over") is True:
            tie = next((s for s in d["years"][y]["stages"] if s["stage"] == "over1" and s["label"] == "confirmed"
                        and s["value"] is not None), None)
            description.append(f'同分再比 {combo_label(tie["subj"])} {tie["value"]}（回報）' if tie else "同分時另有超額篩選")
    else:
        description.append(f'{h["n"]} 筆回報，一致率 {round(h["agree"] * 100)}%')
    for py in sorted(d["years"], reverse=True):
        ph = d["years"][py]["headline"]
        if (py == y-1 and ph and (d["years"][y].get("comparison") or {}).get("comparable")
                and combo_key(ph["subj"]) == combo_key(h["subj"]) and ph["stage"] == h["stage"]):
            diff = h["value"] - ph["value"]
            word = f"高 {diff}" if diff > 0 else f"低 {-diff}"
            description.append(f"與 {py} 年持平" if not diff else f"比 {py} 年{word}")
            break
    stage = stage_title(h) if h["stage"] != "ratio" else "最後一關倍率最低級分"
    return f"""<div class="field f-hl" {attrs}><span class="f-label">{y} 學年度</span>
  <div class="f-value hl">
    <b class="hl-num">{esc(h["value"])}</b>
    <div class="hl-desc"><div class="hl-stage">{esc(stage)} {subj_chips(h["subj"])}{badge(h["label"])}</div>
    <div class="hl-sub">{esc(" · ".join(description))}</div></div>
  </div></div>"""


def dept_payload(d, years_all):
    """給前端畫圖、對照級分用的精簡資料。chain 的格式和 check.json 一樣。"""
    years = {}
    for year, y in d["years"].items():
        years[year] = {
            "dist": y.get("dist"),
            "marks": y.get("marks") or {}, "over_order": y.get("over_order") or [],
            "over": y.get("over"), "incomplete": y.get("incomplete", False),
            "code": actual_code(d, year),
            "subjects": y["subjects"],
            "chain": calculation_chain(y),
            "headline": {k: y["headline"][k] for k in ("stage", "subj", "value", "n", "label")} if y["headline"] else None,
        }
    return {"code": d["code"], "years_all": years_all, "trend": d["trend"], "years": years}


def placement_entry(ctx, d, years_all):
    """本系落點的入口。只認建站時核對過的 page 對應，找不到就說明，不拿歷年代碼去猜 116 年的系組。"""
    forecast = ctx.get("placement")
    if not forecast:
        return ""
    year = forecast["year"]
    if d["code"] in forecast["pages"]:
        return (f'<a class="placement-link" href="/placement/?dept={esc(d["code"])}">{icon("placement")}'
                f'<span><b>{year} 學年落點分析</b><small>用模型估算今年各關的達標機率，和上面的歷年門檻分開看</small></span>'
                f'<strong>查看本系落點分析 {icon("arrow", "ic ic-xs")}</strong></a>')
    last = max(d["years"])
    why = (f"{year} 學年找不到能確認對應到本系組的預測，可能改名、改組或沒有招生。" if last == years_all[-1]
           else f"這個系組最近的資料是 {last} 學年，沒有 {year} 年落點預測。")
    n = forecast["schools"].get(d["school_code"], 0)
    other = (f'<a href="/placement/?school={esc(d["school_code"])}">看同校 {year} 年的 {n} 個系組</a>' if n else "")
    return f'<p class="placement-none">{icon("info", "ic ic-sm")}<span>{why}{other}</span></p>'


def placement_list_link(ctx, key, value, label):
    """清單頁通往落點分析的連結，帶著同一個學校、學群或學類。"""
    forecast = ctx.get("placement")
    n = forecast[key + "s"].get(value, 0) if forecast else 0
    if not n:
        return ""
    return (f'<a class="placement-link in-list" href="/placement/?{key}={esc(value)}">{icon("placement")}'
            f'<span><b>{label} {forecast["year"]} 學年落點</b><small>用同一份級分估算 {n} 個系組的達標機率</small></span>'
            f'<strong>看落點分析 {icon("arrow", "ic ic-xs")}</strong></a>')


def dept_page(ctx, d, model):
    intro = load_intro()
    years_all = model["years"]
    ys = sorted(d["years"])
    default = ys[-1] if ys else None
    tabs = "".join(
        f'<button type="button" role="tab" id="yt-{y}" aria-controls="yp-{y}" aria-selected="{"true" if y == default else "false"}"'
        f' data-year-tab="{y}"{" class=has-data" if d["years"][y]["headline"] else ""}>{y}</button>' for y in ys)
    panels = "".join(year_panel(y, d["years"][y], y == default, model.get("sources", {}).get(y), d["name"], years_all[0]) for y in ys)
    codes = "".join(f'<span data-year-code="{y}"{"" if y == default else " hidden"}>{digits(actual_code(d, y))}</span>' for y in ys)
    headlines = "".join(headline_field(d, y, default) for y in ys)
    sections = [f"""<section class="dsec">
  {q_head(1, "各關卡門檻")}
  <div class="sheet">{panels}
    <details class="howto"><summary>這些關卡怎麼看？</summary>
      <p>通過檢定後，依序比各關的級分。同一關列出好幾科時，加總這些科目再比。</p>
      <p>最後一關剛好達到最低級分，且同分人數超出預計甄試人數時，才會逐項比超篩。歷年結果只供參考，請另核對檢定及其他資格。</p>
      <ul class="badge-help">{"".join(f"<li>{badge(k)}<span>{t}</span></li>" for k, t in LABEL_HELP.items())}</ul>
    </details>
  </div>
</section>"""]
    criteria = criteria_section(d, years_all)
    if criteria:
        sections.append(criteria)
    if any(s["value"] is not None for y in d["years"].values() for s in y["stages"]):
        trend = ""
        if any(len(t["points"]) > 1 for t in d["trend"]):
            trend = ('<p class="note top">只連接相鄰年度、檢定和倍率規則相同的末關門檻。超篩順序請看上方對照。</p>'
                     '<div class="chart-stack" data-chart="trend"></div>')
        sections.append(f"""<section class="dsec">
  {q_head(len(sections)+1, "歷年篩選紀錄")}
  <div class="sheet">{trend}{trend_table(d) if trend else trend_table(d).replace("<details ", "<details open ")}</div>
</section>""")
    sections.append(intro.section(d, q_head(len(sections) + 1, "校系介紹", hid="intro")))

    payload = json.dumps(dept_payload(d, years_all), ensure_ascii=False, separators=(",", ":")).replace("</", "<\\/")
    group_val = (f'<a class="f-value" href="/g/{esc(d["group_slug"])}/">{esc(d["group"])}</a>' if d["group_slug"]
                 else '<span class="f-value f-empty">未分類</span>')
    title = f"{d['school']} {d['name']}"
    y = latest_year(d)
    desc = f"{title}（{actual_code(d, default)}）申請入學第一階段篩選歷年門檻與超額篩選資料。"
    if y:
        h = d["years"][y]["headline"]
        desc += f"{y} 學年度{short_stage(h)} {combo_label(h['subj'])} {h['value']} 級分（{LABELS[h['label']]}）。"
    body = f"""
<nav class="crumbs" aria-label="路徑"><a href="/">首頁</a><span>／</span><a href="/s/{esc(d["school_code"])}/">{esc(d["school"])}</a></nav>
<div class="year-picker"><span class="yp-label">學年度</span><span class="yp-name" aria-hidden="true">{esc(SCHOOL_SHORT.get(d["school"], d["school"]))} {esc(d["name"])}</span><div class="year-tabs" role="tablist" aria-label="學年度">{tabs}</div></div>
<section class="omr dept-sheet" aria-label="校系資料">
  <div class="fields">
    <div class="field f-school"><span class="f-label">學校</span><a class="f-value" href="/s/{esc(d["school_code"])}/">{esc(d["school"])}</a></div>
    <div class="field f-code"><span class="f-label">校系代碼</span>{codes}</div>
    <div class="field f-name"><span class="f-label">校系名稱</span><h1 class="f-value">{esc(d["name"])}</h1></div>
    <div class="field f-group"><span class="f-label">學群</span>{group_val}</div>
    <div class="field f-n"><span class="f-label">歷年回報</span><span class="f-value">{d["n_reports"]} 筆</span></div>
    {headlines}
  </div>
  {program_note(d)}
  {intro.notice(d)}
  <div class="you-box" data-you-box></div>
  <div class="you-editor score-editor" data-editor-panel hidden></div>
  {placement_entry(ctx, d, years_all)}
</section>

{"".join(sections)}

<section class="action-row">
  <a class="btn btn-ghost" href="/s/{esc(d["school_code"])}/">同校其他科系</a>
  {f'<a class="btn btn-ghost" href="/g/{esc(d["group_slug"])}/">同學群其他校系</a>' if d["group_slug"] else ""}
  <a class="btn btn-ink" href="/check/" data-check-link>用我的級分對照歷年 {icon("arrow", "ic ic-sm")}</a>
</section>
<script type="application/json" id="dept-data">{payload}</script>
"""
    jsonld = {
        "@context": "https://schema.org", "@type": "Dataset",
        "name": f"{title} 申請入學第一階段篩選歷年門檻",
        "description": desc,
        "creator": AUTHOR, "license": LICENSE_URL, "isAccessibleForFree": True, "inLanguage": "zh-Hant-TW",
        "keywords": [d["school"], d["name"], "申請入學", "第一階段篩選", "超額篩選", "學測級分"],
    }
    if ys:
        jsonld["temporalCoverage"] = f"{1911 + min(ys)}/{1911 + max(ys)}"
    if ctx["site_url"]:
        jsonld["url"] = f"{ctx['site_url']}/d/{d['code']}/"
    return layout(ctx, path=f"/d/{d['code']}/", title=f"{title} 篩選門檻", desc=desc, body=body, page="dept", jsonld=jsonld, active="/")


# ── 學校頁、學群頁 ──────────────────────────────────────────────
def table_rows(depts, years, show_school=False):
    rows = []
    for d in depts:
        y = latest_year(d)
        if y:
            h = d["years"][y]["headline"]
            ps = per_subject(h)
            val = (f'<b class="t-val">{h["value"]}</b><span class="t-sub">{esc(short_stage(h))} '
                   f'{esc(combo_label(h["subj"]))} · {y}</span>')
            lab = h["label"]
        else:
            val, ps, lab = '<span class="t-none">查看各關</span>', None, "none"
        code = actual_code(d, y)
        query = f"?year={y}" if y else ""
        tags = []
        if d.get("program"):
            tags.append(f'{d["program"]["year"]} 年{d["program"]["kind"]}')
        current = max(d["years"])
        if (d["years"][current].get("comparison") or {}).get("flags"):
            tags.append(f"{current} 年規則變更")
        tags += load_intro().short_tags(d["school_code"], d["name"])
        search = " ".join((d["school"], d["name"], short_name(d), code, *tags))
        tags_html = "".join(f'<span class="dept-tag">{esc(t)}</span>' for t in tags)
        details = " · ".join(filter(None, [code, d["group"]]))
        name = f'<small class="t-school">{esc(d["school"])}</small>' if show_school else ""
        rows.append(
            f'<tr data-name="{esc(search)}" data-code="{esc(d["code"])}" data-year="{y or ""}" data-source="{lab}" data-ps="{ps if ps is not None else -1}" data-n="{d["n_reports"]}" '
            f'data-opening="{int(bool(d.get("program")))}" data-changed="{int(any("規則變更" in t for t in tags))}">'
            f'<td class="t-name"><a href="/d/{esc(d["code"])}/{query}">{name}<span class="t-dept">{esc(d["name"])}</span></a>'
            f'{tags_html}<small class="t-code">{esc(details)}</small></td>'
            f'<td class="t-thr">{val}<span class="t-you" data-you></span></td>'
            f'<td class="num t-ps">{f"{ps:.1f}" if ps is not None else "無"}</td>'
            f'<td class="t-spark">{sparkline(d, years)}</td>'
            f'<td class="num t-n">{d["n_reports"]}</td><td class="t-lab">{badge(lab)}</td></tr>')
    return "".join(rows)


def dept_table(depts, years, show_school=False):
    return f"""
<div class="table-tools">
  <label class="filter-field">{icon("search", "ic ic-sm")}<input type="search" placeholder="科系、簡稱或代碼" data-table-filter aria-label="篩選科系名稱"></label>
  <label class="select-field"><span class="field-tag">排序</span>
    <select data-table-sort aria-label="排序方式">
      <option value="n">回報多 → 少</option>
      <option value="ps">平均高 → 低</option>
      <option value="ps-asc">平均低 → 高</option>
      <option value="name">名稱</option>
    </select></label>
  <label class="select-field"><span class="field-tag">標示</span>
    <select data-table-tag aria-label="篩選校系標示">
      <option value="">全部系組</option>
      <option value="changed">最近一年規則變更</option>
      <option value="opening">新設與首招</option>
    </select></label>
  <label class="toggle"><input type="checkbox" data-table-reports>只看有回報</label>
  <span data-table-count role="status"></span>
</div>
<p class="table-me" data-table-me hidden></p>
<div class="sheet flush">
<table class="dept-table" data-sortable>
  <thead><tr><th>校系</th><th>最近一次門檻</th><th class="num" title="門檻 ÷ 科目數">每科平均</th><th>歷年走勢</th><th class="num">回報</th><th>來源</th></tr></thead>
  <tbody>{table_rows(depts, years, show_school)}</tbody>
</table>
</div>
<button type="button" class="btn btn-ghost btn-block" data-table-more hidden>顯示更多</button>
<div class="sheet empty-state" data-table-empty hidden><p>沒有符合的校系。請調整篩選條件或換個關鍵字。</p><button type="button" class="btn btn-ghost" data-table-reset>清除條件</button></div>
<p class="note">每科平均是門檻除以科目數。各年採計科目與倍率可能不同，請點進校系頁查看完整關卡。</p>"""


def list_head(kind, name, n_depts, n_reports):
    return f"""<header class="list-head">
  <span class="lh-kind">{esc(kind)}</span>
  <h1>{esc(name)}</h1>
  <p class="lh-meta"><span>{n_depts} 個校系</span><span>{fmt_int(n_reports)} 筆回報</span></p>
</header>"""


def school_page(ctx, code, name, depts, model):
    depts = sorted(depts, key=lambda d: -d["n_reports"])
    n = sum(d["n_reports"] for d in depts)
    body = f"""
<nav class="crumbs" aria-label="路徑"><a href="/">首頁</a><span>／</span><a href="/#schools">學校</a></nav>
{list_head("學校", name, len(depts), n)}
{placement_list_link(ctx, "school", code, "本校")}
<section>{q_head(1, "各校系篩選門檻")}{dept_table(depts, model["years"])}</section>
"""
    return layout(ctx, path=f"/s/{code}/", title=f"{name} 各校系篩選門檻",
                  desc=f"{name}各校系申請入學第一階段篩選、超額篩選歷年門檻一覽，共 {len(depts)} 個校系、{n} 筆回報。",
                  body=body, page="school", active="/")


def group_page(ctx, group, slug, depts, model):
    depts = sorted(depts, key=lambda d: -d["n_reports"])
    n = sum(d["n_reports"] for d in depts)
    body = f"""
<nav class="crumbs" aria-label="路徑"><a href="/">首頁</a><span>／</span><a href="/#groups">學群</a></nav>
{list_head("學群", group + "學群", len(depts), n)}
{placement_list_link(ctx, "group", slug, "本學群")}
<section>{q_head(1, "校系一覽", "依系名分類，供查找參考")}{dept_table(depts, model["years"], show_school=True)}</section>
"""
    return layout(ctx, path=f"/g/{slug}/", title=f"{group}學群 校系篩選門檻比較",
                  desc=f"{group}學群 {len(depts)} 個校系的申請入學第一階段篩選門檻比較，換算每科平均級分排序。",
                  body=body, page="group", active="/")


# ── 落點分析 ────────────────────────────────────────────────────
def placement_page(ctx, data):
    year, scale = data["year"], data["table_year"]
    title = f"{year} 學年度落點分析"
    switch = (f'{year} 年級分不能直接套用。{year} 年 2 月 25 日公布成績後，請等本站更新刻度。'
              if scale != year else "")
    years = data["backtest_years"]
    period = f"{years[0]}–{years[-1]}" if len(years) > 1 else str(years[0])
    n = len(data["departments"])
    n_previous = sum("setting_year" in d for d in data["departments"].values())
    intervals = ("90% 以上", "70% 至未滿 90%", "40% 至未滿 70%", "15% 至未滿 40%", "未滿 15%")
    bands = "".join(
        f'<tr><th scope="row">{esc(b["name"])}</th><td>{interval}</td><td class="num">{b["passed"]:.2%}</td></tr>'
        for b, interval in zip(data["bands"], intervals))
    ranges = ("90% 以上", "70–90%", "40–70%", "15–40%", "未滿 15%")
    tabs = [("", "全部", "")] + [(str(i), b["name"], r) for i, (b, r) in enumerate(zip(data["bands"], ranges))]
    tabs += [("missing", "缺級分", "補科目再算"), ("failed", "檢定未過", "")]
    band_tabs = "".join(
        f'<button type="button" data-pl-band="{key}" data-name="{esc(name)}" aria-pressed="{"false" if key else "true"}">'
        f'<span>{esc(name)}</span><b>—</b><small>{note}</small></button>' for key, name, note in tabs)
    body = f"""
<header class="list-head pl-head">
  <h1>{title}</h1>
  {mode_switch(ctx, "placement")}
  <dl class="scope">
    <div><dt>估算</dt><dd>第一階段各關都達到學測倍率門檻的機率。</dd></div>
    <div><dt>不包含</dt><dd>這不是錄取機率，不含同分超篩及第二階段。<a class="nowrap" href="#method">機率怎麼看</a></dd></div>
    <div class="is-warn"><dt>刻度</dt><dd><strong>目前以 {scale} 年級分表示。</strong>{switch}</dd></div>
  </dl>
</header>
<div class="check-layout pl-layout is-loading">
  <div class="pl-focus" data-pl-focus role="group" aria-label="目前只看一個系組" hidden></div>
  <aside class="check-card" id="scores">{omr_scorecard(sub=f"{scale} 年刻度")}</aside>
  <section class="check-results" id="matches" aria-label="{year} 學年度校系落點">
    <fieldset class="pl-tools" data-pl-tools disabled>
      <legend class="sr-only">篩選與排序</legend>
      <div class="filter-row">
        <label class="filter-field grow">{icon("search","ic ic-sm")}<input type="search" data-pl-search placeholder="校名、科系、簡稱或代碼" aria-label="搜尋落點校系"></label>
        <button type="button" class="filter-toggle" data-pl-toggle aria-expanded="false" aria-controls="pl-more">條件</button>
        <label class="select-field pl-sort"><span class="field-tag">排序</span><select data-pl-sort aria-label="排序">
          <option value="high">機率高 → 低</option><option value="low">機率低 → 高</option>
          <option value="middle">最接近五成</option><option value="school">學校名稱</option><option value="code">校系代碼</option>
        </select></label>
        <div class="filter-more" id="pl-more">
          <label class="select-field"><span class="field-tag">學校</span><select data-pl-school aria-label="學校"><option value="">全部學校</option></select></label>
          <label class="select-field"><span class="field-tag">學群</span><select data-pl-group aria-label="學群"><option value="">全部學群</option></select></label>
        </div>
      </div>
      <div class="pl-bands" role="group" aria-label="依預測等級篩選" data-pl-bands hidden>{band_tabs}</div>
      <div class="pl-applied"><div class="chips" data-pl-chips hidden></div><button type="button" class="link-btn" data-pl-reset hidden>清除全部</button>
        <button type="button" class="pocket-tab" data-pl-pocket aria-pressed="false" hidden></button><button type="button" class="link-btn" data-pl-pocket-clear hidden>清空名單</button></div>
    </fieldset>
    <div class="pl-status" data-pl-status role="status">正在載入落點資料…</div>
    <div data-pl-results class="pl-results"></div>
    <nav class="letters-pages" data-pl-pages aria-label="落點結果分頁" hidden>
      <button type="button" class="btn btn-ghost" data-pl-prev>上一頁</button>
      <label class="select-field"><select data-pl-page aria-label="落點結果頁碼"></select></label>
      <button type="button" class="btn btn-ghost" data-pl-next>下一頁</button>
    </nav>
    <noscript><p class="sheet">需啟用 JavaScript，才能在這台裝置計算落點。</p></noscript>
  </section>
</div>
<a class="live-bar" href="#matches" data-live-bar hidden></a>
<section class="pl-method" id="method">
  {q_head(0, "如何解讀落點", f"{n:,} 個系組，以 {period} 學年度回測")}
  <div class="sheet pl-guide">
    <div><h3>先看檢定，再比倍率</h3>
      <p>數 A、數 B 同列檢定時，任一達標即可。倍率仍須採計指定科目。同一關列出多科時，將級分加總。英聽、術科、APCS 與其他資格請自行核對。</p>
      <p>門檻列出預測中位數和中間八成範圍。合併機率考量各關的相關性。最可能卡住的關卡是單關達標機率最低的一關。「資料少」表示同科目的歷史資料只有一年或更少，預測較不穩定。</p>
      <p>末關同分機率只估算你的級分剛好等於該關門檻的可能性。若同分使通過人數超出預計甄試人數，可能再比超篩。歷年超篩為學生回報，未計入預測。</p>
    </div>
    <div><h3>相同預測等級，過去有多少人達標？</h3>
      <table><thead><tr><th>等級</th><th>合併機率</th><th class="num">回測過關率</th></tr></thead><tbody>{bands}</tbody></table>
      <p>回測依大考中心分布模擬 {data["students"]:,} 人次，選取接近前一年末關門檻、歷年資料可比的案例，以當年實際倍率門檻核對。未計入檢定、超篩及二階，結果不代表今年的個人錄取機率。</p>
    </div>
  </div>
  <p class="note pl-source">{data["setting_year"]} 年名額與倍率由 <a href="https://university-tw.ldkrsi.men/caac/">University TW</a> 整理，另有 {n_previous} 個系組沿用前一年設定。級分分布來自<a href="https://www.ceec.edu.tw/">大考中心</a>。歷年資料可能有缺漏，請以正式招生簡章為準。<a href="/data/">歷年回報核對方式</a></p>
</section>"""
    return layout(ctx, path="/placement/", title=title,
                  desc=f"{title}，以 {scale} 年級分估算申請入學第一階段學測倍率達標機率，查閱各關預測範圍與歷年超篩回報。",
                  body=body, page="placement", active="/placement/")


# ── 劃卡試算 ────────────────────────────────────────────────────
def check_page(ctx, model):
    groups = {d["group"] for d in model["depts"].values()}
    group_opts = "".join(f'<option value="{esc(g)}">{esc(g)}</option>' for g, _ in GROUPS if g in groups)
    year_opts = "".join(f'<option value="{y}">{y} 學年度</option>' for y in reversed(model["years"]))
    body = f"""
<header class="list-head">
  <h1>劃卡試算</h1>
  {mode_switch(ctx, "check")}
  <p class="lh-meta">逐關比較當年公布的門檻，是已經發生的結果，不代表今年會不會過，也不是錄取機率。</p>
</header>
<div class="check-layout is-loading">
  <aside class="check-card" id="scores">{omr_scorecard()}</aside>
  <section class="check-results" id="results" aria-label="對照結果">
    <div class="verdict-tabs" role="group" aria-label="依對照結果分類" data-verdict-tabs></div>
    <div class="filter-row">
      <label class="filter-field grow">{icon("search", "ic ic-sm")}<input type="search" placeholder="學校、科系或代碼" data-f-q aria-label="篩選學校或科系"></label>
      <button type="button" class="filter-toggle" data-filter-toggle aria-expanded="false" aria-controls="check-filters">條件</button>
      <div class="filter-more" id="check-filters">
      <label class="select-field"><span class="field-tag">學群</span><select data-f-group aria-label="學群"><option value="">全部</option>{group_opts}</select></label>
      <label class="select-field"><span class="field-tag">年度</span><select data-f-year aria-label="對照學年度">{year_opts}<option value="">各系最新</option></select></label>
      <label class="select-field"><span class="field-tag">排序</span><select data-f-sort aria-label="排序">
        <option value="margin-asc">離門檻最近</option><option value="margin-desc">差距最大</option><option value="ps">平均高 → 低</option><option value="name">名稱</option></select></label>
      <label class="toggle"><input type="checkbox" data-f-confirmed><span>只看已複核倍率</span></label>
      </div>
    </div>
    <p class="warn-line">{icon("info", "ic ic-sm")}<span>只比對可換算的學測檢定與倍率。英聽、術科、APCS 等資格請另行核對，同分時還要看超篩。</span></p>
    <div class="strip-legend" data-strip-legend hidden><span data-tab-hint role="status"></span><span>↑ 高於　= 同分　↓ 低於　? 缺科　· 無資料</span></div>
    <div class="result-list" data-results><p class="empty-state">載入校系門檻中…</p></div>
    <button type="button" class="btn btn-ghost btn-block" data-more hidden>顯示更多</button>
  </section>
</div>
<a class="live-bar" href="#results" data-live-bar hidden></a>
"""
    return layout(ctx, path="/check/", title="劃卡試算：我的級分落在哪些校系的門檻內",
                  desc="輸入學測各科級分，對照各校系申請入學第一階段篩選歷年門檻。純前端計算，級分不上傳。",
                  body=body, page="check", active="/check/")


# ── 匿名心得 ────────────────────────────────────────────────────
def advice_page(ctx, model):
    comments = model.get("advice") or []
    years = sorted({int(item["year"]) for item in comments}, reverse=True)
    schools = sorted({item["school"] for item in comments if item.get("school")})
    year_opts = "".join(f'<option value="{y}">{y} 學年度</option>' for y in years)
    school_opts = "".join(
        f'<option value="{esc(s)}" data-short="{esc(SCHOOL_SHORT.get(s, ""))}">{esc(s)}</option>'
        for s in schools)
    topics = "".join(f'<button type="button" class="link-btn" data-topic>{word}</button>'
                     for word in ("超篩", "保底", "落點分析", "學習歷程", "面試"))
    body = f"""
<header class="list-head letters-head">
  <div>
    <span class="lh-kind">匿名留言</span>
    <h1>學長姐的話</h1>
    <p class="lede">從選填志願到準備面試，看看當時的考生怎麼想。</p>
  </div>
  <img src="/static/img/logo-128.png" width="96" height="96" alt="">
</header>
<section class="letters" aria-label="查詢歷年留言">
  <div class="letters-filters">
    <label class="filter-field">{icon("search", "ic ic-sm")}<input type="search" placeholder="搜尋校系或留言關鍵字" aria-label="搜尋校系或留言關鍵字" data-advice-search></label>
    <label class="select-field"><select data-advice-year aria-label="篩選留言學年度">
      <option value="">全部年度</option>{year_opts}
    </select></label>
    <label class="select-field"><select data-advice-school aria-label="篩選留言學校">
      <option value="">全部學校</option>{school_opts}
    </select></label>
  </div>
  <div class="letters-topics"><span>找話題</span>{topics}</div>
  <div class="letters-status">
    <h2 tabindex="-1" data-advice-count aria-live="polite">共 {fmt_int(len(comments))} 則留言</h2>
    <button type="button" class="link-btn" data-advice-reset hidden>清除篩選</button>
  </div>
  <div data-advice-list class="letters-list" data-aliases="{esc(json.dumps(DEPT_SHORT, ensure_ascii=False))}">
    <p class="empty">正在載入留言…</p>
  </div>
  <nav class="letters-pages" aria-label="留言分頁" data-advice-pages hidden>
    <button type="button" class="btn btn-ghost" data-advice-prev>上一頁</button>
    <label class="select-field"><select data-advice-index aria-label="跳至留言頁次"></select></label>
    <button type="button" class="btn btn-ghost" data-advice-next>下一頁</button>
  </nav>
</section>
<p class="note letters-note">留言取自歷年問卷，去識別後以原句或節錄刊登，不連結個人級分。考生經驗僅供參考，篩選規定請依當年公告。<a href="/privacy/">隱私說明</a></p>
"""
    return layout(ctx, path="/advice/", title="學長姐的話", page="advice", active="/advice/",
                  desc="依學年度、校系和關鍵字查詢歷屆考生的匿名留言，了解選填志願、超篩與準備面試的經驗。",
                  body=body)


# ── 靜態說明頁 ──────────────────────────────────────────────────
def doc_head(kind, title, lede):
    return f"""<header class="list-head">
  <span class="lh-kind">{esc(kind)}</span>
  <h1>{esc(title)}</h1>
  <p class="lede">{lede}</p>
</header>"""


def data_page(ctx, model):
    rows, audits, links = [], [], []
    for year in reversed(model["years"]):
        annual = [d["years"][year] for d in model["depts"].values() if year in d["years"]]
        ratio = sum(any(s["stage"] == "ratio" and s["value"] is not None for s in y["stages"]) for y in annual)
        over = sum(any(s["stage"].startswith("over") and s["value"] is not None for s in y["stages"]) for y in annual)
        counts = (ratio, sum(y.get("over") is True for y in annual), over, sum(y["n_reports"] for y in annual))
        rows.append(f'<tr><td>{year}</td>' + "".join(f'<td class="num">{fmt_int(n)}</td>' for n in counts) + '</tr>')
        a = model.get("audit", {}).get(year)
        if a:
            cells = "".join(f'<td class="num">{fmt_int(a.get(k, 0))}</td>'
                            for k in ("total", "matched", "compared", "with_order", "accepted", "minimum", "review", "excluded", "advice"))
            audits.append(f'<tr><td>{year}</td>{cells}</tr>')
        source = model.get("sources", {}).get(year)
        if source:
            name = esc(source["name"])
            link = f'<a href="{esc(source["url"])}">{name}</a>' if source.get("url") else name
            if source.get("marks_url"):
                link += f' · <a href="{esc(source["marks_url"])}">大考中心五標</a>'
            links.append(f'<li>{year} 學年度　{link}</li>')
    sources = f'<ul>{"".join(links)}</ul>' if links else ""
    audit = ""
    if audits:
        totals = "".join(f'<td class="num">{fmt_int(sum(a.get(k,0) for a in model["audit"].values()))}</td>'
                         for k in ("total", "matched", "compared", "with_order", "accepted", "minimum", "review", "excluded", "advice"))
        audit = f"""<h3>回報核對進度</h3><div class="table-scroll" tabindex="0"><table>
<thead><tr><th>學年度</th><th class="num">原始回報</th><th class="num">配對校系</th><th class="num">實際比對</th><th class="num">另有分則</th><th class="num">納入</th><th class="num">僅重述倍率</th><th class="num">待查</th><th class="num">排除</th><th class="num">收錄留言</th></tr></thead>
<tbody>{"".join(audits)}</tbody><tfoot><tr><th>合計</th>{totals}</tr></tfoot></table></div>
<p class="note">配對指能唯一對應該年校系，實際比對指可核對分數或有無超篩。「另有分則」是其中取得當年同分比序資料的筆數。原始回報分為納入、僅重述倍率、待查與排除四類。納入包括未達公開筆數的有效回報。僅重述倍率的數字與甄選會最低級分相符，不算作超篩或個人成績。留言另計。</p>"""
    body = f"""
{doc_head("資料說明", "資料來源與核對方法", "甄選會公布各關倍率最低級分。最後一關同分時，超額篩選實際比到多少，則須另看學生回報。")}
<div class="prose">
<section>{q_head(1, "各年度資料")}<div class="sheet">
<div class="table-scroll" tabindex="0"><table>
  <thead><tr><th>學年度</th><th class="num">有倍率門檻</th><th class="num">有超篩標記</th><th class="num">有超篩回報值</th><th class="num">納入回報</th></tr></thead>
  <tbody>{"".join(rows)}</tbody>
</table></div>
<p class="note">前三欄為系組數，不同性別、術科主修分列。超篩標記只表示該年有超篩，不代表已取得超篩級分。</p>
{audit}
</div></section>
<section>{q_head(2, "資料來源")}<div class="sheet">
  <p>{badge("official")} 各校系篩選標準一覽表經雙重核對的倍率門檻。{badge("reference")} 同樣取自甄選會表格，機讀轉錄尚未完成雙重人工核對，請對照原表。</p>
  {sources}
  <p>111 至 114 學年度以問卷涉及的學校為主，部分術科與主修分組未收錄。查無資料不代表當年沒有招生或沒有超篩。</p>
  <p>學生透過歷年問卷自行回報分數與篩選結果。學群依校系名稱歸類，僅協助查找。</p>
  <p><a href="/advice/">學長姐的話</a>收錄問卷中給後輩的留言，去識別後刊登原句或節錄。若填表人在留言中更正分組或補充分數，會併回同一筆問卷覆核，不重複計票。無法確認校系的留言只收在留言頁。</p>
</div></section>
<section>{q_head(3, "哪些回報會顯示")}<div class="sheet"><ol>
  <li>依學年度、校名與系組配對，再核對各關科目、最低級分與有無超篩。科目不同時不能直接比較總分。</li>
  <li>超篩說法若低於同組合可行下限，或該年沒有超篩，便不列為門檻。低於倍率門檻的未通過回報，可以是合理的個人成績。</li>
  <li>筆數按符合條件的問卷列計算，無法確認每列都來自不同人。文字一樣會列入複核，確認重填或撤回才排除。矛盾數字須另查來源，可信度不代表錄取機率。</li>
  <li>{badge("single")} 只有一筆，缺乏其他回報佐證。{badge("double")} 兩筆說法相同。兩者都須符合當年倍率、檢定與校系分則，僅供參考，不納入試算。</li>
  <li>{badge("confirmed")} 至少 {MIN_N} 筆一致且已核對比序，試算按順序逐項比對，遇到缺項就停下。{badge("reported")} 至少 {MIN_N} 筆一致、比序未確認，僅供查閱。</li>
  <li>個人成績另外彙整，通過者最低或未過者最高都不能當成超篩門檻。未達公開筆數的分布不顯示。</li>
</ol></div></section>
<section>{q_head(4, "試算與限制")}<div class="sheet">
  <p>先比較可換算的學測檢定，再按倍率順序比較。國、英同列一關時，取國文與英文級分總和。最後一關同分時，才比較已核對順序的超篩回報。</p>
  <p>英聽、術科、APCS 和其他資格需自行確認。舊年度代碼可能不同，請先選學年度。歷年回報可能有偏差或缺漏，不適合推估錄取機率。</p>
  <p>歷年對照只比較同校同名系組的相鄰年度。同一關科目調換書寫次序不算變更。倍率採計及超篩比序分別比較，超篩是否發生另依當年甄選會標記。各年分數高低或五標對應級分浮動，不視為改變採計規則。</p>
</div></section>
<section>{q_head(5, "下載與引用")}<div class="sheet">
  <p><a class="btn btn-ghost" href="/static/download/thresholds.csv" download>{icon("download", "ic ic-sm")}下載門檻彙整 CSV</a></p>
  <p>引用本站彙整資料請標註 AdmitTraceTW，暫採<a href="{LICENSE_URL}" rel="license">創用 CC 姓名標示－非商業性 4.0</a>。原始公告請參考各資料來源。本站不提供逐筆原始回報。</p>
</div></section>
{program_directory(model)}
</div>
"""
    return layout(ctx, path="/data/", title="資料來源與方法", desc="AdmitTraceTW 的資料來源、核對方法、已知限制與下載。",
                  body=body, active="/data/")


def privacy_page(ctx):
    body = f"""
{doc_head("隱私", "隱私說明", "本站公開校系彙整資料與匿名留言。你在答案卡劃記的級分只留在自己的瀏覽器。")}
<div class="prose">
<section>{q_head(1, "歷年回報")}<div class="sheet">
  <p>歷年問卷的級分與篩選結果以校系為單位彙整，不公開個別考生的成績紀錄。通過與未通過的分布各須至少 {MIN_N} 筆才會顯示。</p>
  <p><a href="/advice/">學長姐的話</a>保留去識別後的原句或節錄，移除姓名、聯絡資訊與個人級分。留言可依學年度及校系查閱，不會連結到填寫者的分數或原始問卷列號。</p>
  <p>本站沒有廣告，不販售個人資料。<a href="/submit/">超篩回報</a>僅在瀏覽器核對與下載，不會自動送出。檔案包含學年度、系組代碼、比序、科目、超篩門檻、來源聲明、同意狀態、格式版本與單次隨機回報編號。編號只供辨識同一份檔案，與帳號或裝置無關。使用共用裝置時請刪除下載的檔案。</p>
</div></section>
<section>{q_head(2, "留在這台裝置的內容")}<div class="sheet">
  <p>劃卡試算與落點分析共用同一份級分，計算都在你的瀏覽器裡完成。級分不會上傳，也不會出現在網址裡，分享網址時對方看不到你的級分。</p>
  <dl class="keep-list">
    <div><dt>學測級分</dt><dd>各頁共用，不必重填。</dd><dd><b>清除</b>到<a href="/check/">劃卡試算</a>或任何一張答案卡按「清除」。</dd></div>
    <div><dt>口袋名單</dt><dd>記住你在落點分析收藏的系組。</dd><dd><b>清除</b>打開<a href="/placement/?list=pocket">口袋名單</a>，按「清空名單」。</dd></div>
    <div><dt>最近看過的校系</dt><dd>搜尋時快速回到看過的系。</dd><dd><b>清除</b>點開搜尋框，按「清除紀錄」。</dd></div>
    <div><dt>深淺色</dt><dd>記住你選的畫面顏色。</dd><dd><b>清除</b>清除瀏覽器的網站資料。</dd></div>
    <div><dt>篩選條件與捲動位置</dt><dd>按上一頁時回到原來的地方。</dd><dd><b>清除</b>關閉分頁就會消失。</dd></div>
  </dl>
  <p>學校、學群、排序等篩選條件會寫在網址上，方便重新整理與分享。輸入的搜尋文字不會。使用共用裝置時，請記得離開前清除級分與名單。</p>
  <p>本站沒有廣告、追蹤工具或流量分析程式，也不載入其他網站的內容。</p>
</div></section>
</div>
"""
    return layout(ctx, path="/privacy/", title="隱私說明", desc="AdmitTraceTW 公開哪些資料，級分與口袋名單存在哪裡、怎麼清除。", body=body)


def soon_page(ctx, *, path, title, kind, heading, lede, items, active=None):
    lis = "".join(f'<li><span class="ex-no">{i + 1}</span><span>{t}</span></li>' for i, t in enumerate(items))
    body = f"""
{doc_head(kind, heading, lede)}
<section>
  {q_head(1, "預計填寫項目", '<span class="soon-tag">尚未開放</span>')}
  <div class="sheet"><ol class="soon-steps">{lis}</ol>
  <p class="note">在這之前，可以先<a href="/check/">劃卡試算你的級分</a>，或看看<a href="/data/">資料怎麼整理的</a>。</p></div>
</section>
"""
    return layout(ctx, path=path, title=title, desc=lede, body=body, active=active, index=False)


def submit_page(ctx):
    enabled = YEAR in ctx.get("submit_years", [])
    options = "".join(f'<option disabled value="{y}">{y} 學年度 · 已截止</option>' for y in range(115,110,-1))
    subjects = "".join(f'<label><input type="checkbox" value="{s}">{s}</label>' for s in ("國","英","數A","數B","自","社"))
    title = "填寫超篩回報"
    lede = "先打開你的第一階段篩選結果。只填備註中明列的超篩門檻，不用提供個人成績、姓名或截圖。"
    body = f"""
<div class="sub-wrap">
  {doc_head("申請入學", title, lede)}
  <div class="sub-grid">
    <section aria-labelledby="sub-guide">
      {q_head(1, "去哪裡找超篩級分？", hid="sub-guide")}
      <div class="sheet sub-guide">
        <ol>
          <li>到<a href="https://www.cac.edu.tw/" target="_blank" rel="noopener noreferrer">大學甄選入學委員會</a>，依學年度選「申請入學」及「第一階段篩選結果查詢」。</li>
          <li>查詢<strong>個人篩選結果</strong>，核對校系和組別。只在甄選會網站登入。查詢期結束後，請查看自己留存的結果。</li>
          <li>在「未通過」旁的備註找<strong>未通過同級分超額篩選</strong>，讀出「通過本項目篩選最低級分」後面的科目和數字。</li>
        </ol>
        <figure class="sub-example">
          <a href="/static/img/over-result.png" target="_blank" rel="noopener noreferrer">
            <span class="sub-shot"><img src="/static/img/over-result.png" width="1204" height="157" alt="國立臺北大學會計學系未通過。右側備註寫著未通過同級分超額篩選，通過本項目篩選最低級分為學測國文、英文、數學 A、社會之級分總和 50 級分。"></span>
            <span class="sub-zoom">篩選結果截圖 · 點開看完整一列 {icon("arrow", "ic ic-xs")}</span>
          </a>
          <figcaption>
            <strong>國＋英＋數 A＋社，合計 50 級分</strong>
            50 是通過這一項的最低級分，不能當成本人的成績。截圖未顯示學年度，僅供辨認欄位。
          </figcaption>
        </figure>
        <h3>什麼是超額篩選？</h3>
        <p>例如預計讓 9 人進二階，篩到最後一關卻有 11 人達標，其中 4 人同分壓線。這 4 人才需要依校系分則的順序再比較，爭取剩下 2 個名額。比到最後一項仍同分，就一起通過。</p>
        <p>公開標準表的星號只代表有超篩。若只看到「通過」、倍率最低級分或個人級分，請不要推算門檻。</p>
        <div class="sub-links">
          <a href="https://www.cac.edu.tw/apply115/result.php" target="_blank" rel="noopener noreferrer">115 年篩選結果入口 {icon("arrow", "ic ic-xs")}</a>
          <a href="https://www.cac.edu.tw/apply116/index.php" target="_blank" rel="noopener noreferrer">116 年申請入學入口 {icon("arrow", "ic ic-xs")}</a>
          <a href="https://hmjh.chc.edu.tw/storage/074323/posts/5169/files/115申請入學宣導說明會簡報校內用.pdf#page=5" target="_blank" rel="noopener noreferrer">甄選會超篩圖解（PDF）{icon("arrow", "ic ic-xs")}</a>
          <a href="https://admission.ntou.edu.tw/info.aspx?v=2295" target="_blank" rel="noopener noreferrer">海大招生問答實例 {icon("arrow", "ic ic-xs")}</a>
        </div>
      </div>
    </section>
    <section aria-labelledby="sub-start">
      {q_head(2, "核對結果備註", hid="sub-start")}
      <div class="sheet sub-entry">
        <div class="sub-mode">
          <strong id="sub-state" role="status">{YEAR} 學年度 · 尚未開放</strong>
          <p>111～115 學年度已截止。依<a href="{SCHEDULE}" target="_blank" rel="noopener noreferrer">一階放榜時程</a>，{YEAR} 學年度自 <time id="sub-opens" datetime="{OPENS.isoformat()}">2027 年 3 月 30 日上午 9 點（臺灣時間）</time>開放。</p>
          只在本機產生待審檔，尚未開放線上收件。其他人的回報不影響你填寫。
        </div>
        <fieldset id="sub-origin" disabled>
          <legend>你在個人篩選結果看到什麼？</legend>
          <label><input type="radio" name="source" value="over">一般名額未通過超篩，備註有該項科目與最低級分</label>
          <label><input type="radio" name="source" value="ratio">未通過檢定或倍率篩選</label>
          <label><input type="radio" name="source" value="unsure">只有通過結果、個人成績，或不確定</label>
          <label><input type="radio" name="source" value="other">外加名額或其他招生管道</label>
        </fieldset>
        <div id="sub-info" role="status"></div>
        <div id="sub-form" hidden>
          <label>申請學年度<select id="sub-year" disabled><option value="{YEAR if enabled else ''}" selected>{YEAR} 學年度</option>{options}</select></label>
          <p class="note">請以當年個人結果為準。正式官表與分則核對完成前，檔案只會留待人工審核。</p>
          <div id="sub-find" hidden>
            <label>搜尋校系<input id="sub-query" type="search" autocomplete="off" maxlength="80" placeholder="校名、系名或當年六碼代碼"></label>
            <label>確認學校與系組<select id="sub-dept"></select></label>
          </div>
          <div id="sub-detail"></div>
          <div id="sub-values" hidden>
            <fieldset id="sub-subjects" hidden><legend>備註中的採計科目（可複選）</legend><div>{subjects}</div></fieldset>
            <label>備註列出的超篩項目<select id="sub-step"></select></label>
            <label>通過本項目篩選最低級分<input id="sub-score" type="text" inputmode="numeric" placeholder="照備註填整數" autocomplete="off" aria-describedby="sub-error"></label>
            <div id="sub-error" role="alert"></div>
            <button class="btn btn-ink btn-block" id="sub-review" type="button">核對回報內容</button>
          </div>
          <div id="sub-confirm" hidden>
            <h3 tabindex="-1">請再核對一次</h3>
            <div id="sub-summary"></div>
            <label><input id="sub-agree" type="checkbox">我已核對本人一般名額的結果備註，同意經人工審核後匿名彙整。</label>
            <button class="btn btn-ink btn-block" id="sub-save" type="button" disabled>下載回報檔</button>
            <p id="sub-done" role="status"></p>
          </div>
        </div>
        <noscript>請啟用 JavaScript 才能核對級分。</noscript>
        <p class="note">請勿填寫推測值、轉述或外加名額結果。重複填寫不會增加可信度。<a href="/privacy/">隱私說明</a></p>
      </div>
    </section>
  </div>
</div>"""
    return layout(ctx, path="/submit/", title=title, desc=lede, body=body, page="submit", active="/submit/")


def report_page(ctx):
    body = f"""
{doc_head("聯絡", "聯絡與勘誤", "發現校系資料有誤，或想提出網站建議，歡迎寫信給 Niansia。")}
<div class="prose">
<section>{q_head(1, "回報資料問題")}<div class="sheet">
  <p>請附上頁面連結、學年度、校名與系組、需要更正的項目。若有公開的校系分則或公告，也請附上連結。</p>
  <p><a class="btn btn-ink" href="mailto:{CONTACT}?subject=AdmitTraceTW%20%E5%8B%98%E8%AA%A4">寫信給 Niansia</a></p>
  <p>{CONTACT}</p>
  <p class="note">寄信時對方會看見寄件地址。請勿寄送身分證字號、准考證號碼、登入資料或未遮蔽個資的截圖。超篩填寫請先看<a href="/submit/">備註範例與開放時間</a>。</p>
</div></section>
<section>{q_head(2, "參與專案")}<div class="sheet">
  <p><a href="{REPO}">AdmitTraceTW</a> 目前是私人專案，有存取權的夥伴可<a href="{REPO}/issues/new/choose">提出 Issue</a> 或<a href="{REPO}/pulls">提交 Pull Request</a>。所有變更由 Niansia 最後確認。</p>
  <p>若這個專案對你有幫助，歡迎到 GitHub 按一顆 ★ Star。無法開啟專案時，可以先透過信箱聯絡我。</p>
</div></section></div>"""
    return layout(ctx, path="/report/", title="聯絡與勘誤", desc="聯絡站長、更正校系資料與參與開發。", body=body, index=False)


def not_found_page(ctx):
    body = f"""
<section class="notfound">
  <p class="nf-code"><span>4</span><span>0</span><span>4</span></p>
  <h1>找不到這一頁</h1>
  <p>可能是校系代碼換了，或網址打錯。試試搜尋：</p>
  {search_box()}
  <p><a class="btn btn-ghost" href="/">回首頁</a></p>
</section>"""
    return layout(ctx, path="/404", title="找不到頁面", desc="找不到這一頁", body=body, page="static", index=False)
