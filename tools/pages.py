"""HTML 版型與各頁面。純字串組合，不依賴模板引擎；所有資料字串一律經過 esc()。

視覺語言：「答案卡」。淺粉紙、玫瑰色的印刷線與欄位標籤、鉛筆黑的劃記與資料。
區塊標題用考卷題型的寫法（一、二、三…），級分輸入是真的劃卡。
"""
from __future__ import annotations

import json
from html import escape
from pathlib import Path

from common import (
    GROUPS, MIN_N, STAGE_NAMES, STAGE_SHORT, SUBJECT_NAMES, combo_key, combo_label,
)
from cumulative import source_links
from intro.page import load as load_intro
from submission import BOARD_DAYS, HIDDEN_DAYS, IMAGE_DAYS, KEEP_DAYS, OPENS, SCHEDULE, YEAR
from web_reports import platform, platforms

SITE_NAME = "AdmitTraceTW"
CONTACT = "niansia930202@gmail.com"
CONTACT_LINK = f'<a href="mailto:{CONTACT}">{CONTACT}</a>'
CONTACT_BUTTON = (f'<a class="btn btn-ink" href="mailto:{CONTACT}?subject=AdmitTraceTW%20%E5%8B%98%E8%AA%A4">'
                  '寫信給 Niansia</a>')
CONTACT_TEXT = f'<p>{CONTACT}</p>'
REPO = "https://github.com/niansia/AdmitTraceTW"
BACKTEST = Path(__file__).resolve().parents[1] / "data/placement/backtest.json"
LETTER = Path(__file__).resolve().parents[1] / "site/letter.txt"  # 站長的話，空一行就是換段，第一段是問候，最後一段是署名
AUTHOR = {"@type": "Person", "@id": "https://niansia.com/#me", "name": "Niansia", "url": "https://niansia.com/"}
LICENSE_URL = "https://creativecommons.org/licenses/by-nc/4.0/"
NUMERALS = "一二三四五六七八九十"


# 一階放榜，也就是開放填寫的時間。版面上的「放榜前／放榜後」都由這個時間切換。
OPENS_DAY = f"{OPENS.month} 月 {OPENS.day} 日"
OPENS_TEXT = f"{OPENS_DAY}上午 {OPENS.hour} 點"
OPENS_WEEK = "一二三四五六日"[OPENS.weekday()]
REMINDER = f"/static/download/{YEAR}-over.ics"


def esc(s) -> str:
    return escape(str(s), quote=True)


# ── 圖示（24×24 線條） ─────────────────────────────────────────────
ICONS = {
    "talk": '<path d="M4 4h16a1 1 0 0 1 1 1v11a1 1 0 0 1-1 1h-9l-6 4v-4H4a1 1 0 0 1-1-1V5a1 1 0 0 1 1-1Z"/><path d="M7 9h10M7 13h6"/>',
    "search": '<circle cx="11" cy="11" r="7"/><path d="m20 20-3.8-3.8"/>',
    "home": '<path d="M3 10.5 12 3l9 7.5V20a1 1 0 0 1-1 1h-5v-6H9v6H4a1 1 0 0 1-1-1z"/>',
    "card": '<rect x="4" y="3" width="16" height="18" rx="2"/><ellipse cx="9" cy="8.5" rx="2" ry="1.4"/><ellipse cx="15" cy="8.5" rx="2" ry="1.4" fill="currentColor"/><ellipse cx="9" cy="13" rx="2" ry="1.4" fill="currentColor"/><ellipse cx="15" cy="13" rx="2" ry="1.4"/><path d="M8 17.5h8"/>',
    "edit": '<path d="M4 20h4L19 9a2.8 2.8 0 0 0-4-4L4 16z"/><path d="m13.5 6.5 4 4"/>',
    "book": '<path d="M12 6.4C9.8 4.9 6.8 4.4 3 4.7v13.6c3.8-.3 6.8.3 9 1.8 2.2-1.5 5.2-2.1 9-1.8V4.7c-3.8-.3-6.8.2-9 1.7Z"/><path d="M12 6.4v13.7"/>',
    "auto": '<circle cx="12" cy="12" r="8.5"/><path d="M12 3.5a8.5 8.5 0 0 1 0 17z" fill="currentColor"/>',
    "sun": '<circle cx="12" cy="12" r="4"/><path d="M12 2v2M12 20v2M4.9 4.9l1.4 1.4M17.7 17.7l1.4 1.4M2 12h2M20 12h2M4.9 19.1l1.4-1.4M17.7 6.3l1.4-1.4"/>',
    "moon": '<path d="M20.5 14.2A8.5 8.5 0 1 1 9.8 3.5a7 7 0 0 0 10.7 10.7z"/>',
    "arrow": '<path d="M5 12h14M13 6l6 6-6 6"/>',
    "check": '<path d="m5 12.5 4.5 4.5L19 7"/>',
    "flag": '<path d="M5 21V4h12l-2 4 2 4H5"/>',
    "placement": '<circle cx="12" cy="12" r="9"/><circle cx="12" cy="12" r="5"/><circle cx="12" cy="12" r="1.2" fill="currentColor"/>',
    "letter": '<rect x="3" y="5" width="18" height="14" rx="2"/><path d="m4 7 8 6 8-6"/>',
    "close": '<path d="M6 6l12 12M18 6 6 18"/>',
    "info": '<circle cx="12" cy="12" r="9"/><path d="M12 11v5M12 7.5h.01"/>',
    "download": '<path d="M12 4v11M7 10l5 5 5-5M5 20h14"/>',
    "report": '<path d="M12.5 21H6a2 2 0 0 1-2-2V5a2 2 0 0 1 2-2h9.5a2 2 0 0 1 2 2v3.5"/><path d="M8 8h5.5M8 12h3"/><path d="m12.8 17.7.5-2.7 5.7-5.7a1.56 1.56 0 0 1 2.2 2.2l-5.7 5.7z"/>',
    "calendar": '<rect x="4" y="5" width="16" height="16" rx="2"/><path d="M4 10h16M8 3v4M16 3v4M12 13v5M9.5 15.5h5"/>',
    "permit": '<rect x="3" y="5" width="18" height="14" rx="2"/><circle cx="8.5" cy="10.5" r="1.8"/><path d="M5.5 15.5c.6-1.3 1.7-1.8 3-1.8s2.4.5 3 1.8M14.5 10h3.5M14.5 14h3.5"/>',
    "board": '<rect x="4" y="4" width="16" height="17" rx="2"/><path d="M9 2.8h6v3H9z"/><path d="M8 11h8M8 15h5"/>',
    "plus": '<circle cx="12" cy="12" r="9"/><path d="M12 8v8M8 12h8"/>',
    "pencil": '<path d="M5 19l1-4L16.5 4.5a2.1 2.1 0 0 1 3 3L9 18z"/><path d="M5 19h14"/>',
}


def icon(name, cls="ic"):
    return (f'<svg class="{cls}" viewBox="0 0 24 24" aria-hidden="true" fill="none" stroke="currentColor" '
            f'stroke-width="1.8" stroke-linecap="round" stroke-linejoin="round">{ICONS[name]}</svg>')


# 捧著答案卡的貓頭鷹。分頁小圖示另有簡化的點陣版本。
LOGO = '<img class="logo" src="/static/img/logo.svg" width="36" height="36" alt="">'

LABELS = {"official": "甄選會", "reference": "機讀待核", "confirmed": "多筆一致",
          "single": "單筆參考", "double": "兩筆一致", "web": "網路分享",
          "reported": "比序待核", "pending": "待確認", "none": "資料不足"}
LABEL_HELP = {
    "official": "甄選會公布的門檻，已經雙重核對",
    "reference": "取自甄選會表格的機器轉錄，尚未完成人工核對",
    "confirmed": "至少三筆學生回報說法一致，且已核對分則比序",
    "single": "僅一筆，已核對倍率與同年比序，仍缺其他人佐證，不納入試算",
    "double": "兩筆回報一致，已核對倍率與同年比序，樣本有限，不納入試算",
    "web": "取自公開文章或留言，已核對倍率與同年比序，不納入試算",
    "reported": "學生回報，比序尚未核對，不納入試算",
}
STANDARDS = {"official", "reference"}


def badge(label):
    mark = icon("check", "ic ic-xs") if label == "confirmed" else ""
    tip = f' title="{LABEL_HELP[label]}"' if label in LABEL_HELP else ""
    return f'<span class="badge b-{esc(label)}"{tip}>{mark}{LABELS.get(label, "待確認")}</span>'


def count_text(st):
    """回報筆數。網路分享以篇數計，不和問卷筆數混在一起。"""
    return f'{st["n"]} {"篇" if st["label"] == "web" else "筆"}'


def web_links(st):
    """公開文章的原文連結。問卷也有相同數字時，說明是另外查到的。"""
    links = st.get("web") or []
    name = "原文" if st["label"] == "web" else "也有人分享"
    return "".join(f'<a class="step-web" href="{esc(r["source"])}">{platform(r["source"])} {name}{f" {i}" if len(links) > 1 else ""}</a>'
                   for i, r in enumerate(links, 1))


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


def folio(label, items):
    """索引標籤：把一頁分成幾份，一次只看一份。items 是 [(內容區的 id, 名稱, 數量)]，第一份預設打開。
    標籤是普通的錨點連結，內容區用 folio_page() 包。切換由 folio.js 負責，網址的 # 會跟著變，可以直接分享。"""
    links = "".join(
        f'<a href="#{hid}"><i aria-hidden="true">{NUMERALS[i]}</i>{esc(name)}{f"<small>{fmt_int(n)}</small>" if n else ""}</a>'
        for i, (hid, name, n) in enumerate(items))
    return f'<nav class="folio" data-folio aria-label="{esc(label)}">{links}</nav>'


def folio_page(hid, content, first=False, cls=""):
    """until-found：收起來的內容仍能用瀏覽器的「在頁面中尋找」找到，找到時會自動翻到那一份。"""
    hidden = "" if first else ' hidden="until-found"'
    return f'<section class="folio-page{" " + cls if cls else ""}" id="{hid}"{hidden}>{content}</section>'


def digits(code):
    boxes = "".join(f"<i>{esc(c)}</i>" for c in code)
    return f'<span class="digits" aria-label="校系代碼 {esc(code)}">{boxes}</span>'


# ── 版型 ────────────────────────────────────────────────────────
# 手機沿用主選單，留言板開放時固定在滑動區右側。
NAV = [("/", "查校系", "search"), ("/check/", "劃卡試算", "card"), ("/placement/", "落點分析", "placement"),
       ("/intro/", "校系介紹", "book"), ("/interviews/", "面試題庫", "talk"),
       ("/advice/", "學長姐的話", "letter"), ("/data/", "資料說明", "info")]


TABBAR = {"/advice/": "學長姐", "/interviews/": "面試題"}   # 窄螢幕放不下的短名稱


# 畫面出現前先套用深淺色，並標出「劃過卡」「只看一個系」，讓 CSS 預留正確的高度，資料到了畫面不會跳。
# 放榜時間一到就標上 data-open，「填寫回報」跟著變醒目，不必重新建站。
# 建站時會算出雜湊放進安全性標頭，改了內容不必另外登記。
THEME_SCRIPT = (f'if(Date.now()>={int(OPENS.timestamp() * 1000)})document.documentElement.dataset.open="";'
                'try{var d=document.documentElement.dataset,g=function(k){return localStorage.getItem("at."+k)||""},t=g("theme");'
                'if(t=="light"||t=="dark")d.theme=t;if(g("scores").length>2)d.scored="";if(/[?&]dept=./.test(location.search))d.single=""}catch(e){}')


# 只有這幾頁需要的樣式
STYLES = {"submit": ("submit",), "flag": ("submit",), "interviews": ("interviews",), "board": ("board",),
          "admin": ("board", "admin"), "placement": ("plan",), "criteria": ("criteria",)}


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
    if ctx.get("sitekey"):
        menu.append(("/board/", "留言板", "board"))
    if not ctx.get("interviews"):
        menu = [row for row in menu if row[0] != "/interviews/"]
    nav = "".join(
        f'<a href="{href}"{" aria-current=page" if active == href else ""}>{esc(label)}</a>' for href, label, _ in menu)
    tabs = {
        href: f'<a href="{href}"{" aria-current=page" if active == href else ""}>{icon(ic)}<span>{esc(TABBAR.get(href, label))}</span></a>'
        for href, label, ic in menu
    }
    board_tab = tabs.pop("/board/", "")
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
<link rel="icon" href="/favicon.ico?v=owl" sizes="16x16 32x32 48x48">
<link rel="icon" href="/static/img/favicon-16.png?v=owl" type="image/png" sizes="16x16">
<link rel="icon" href="/static/img/favicon-32.png?v=owl" type="image/png" sizes="32x32">
<link rel="apple-touch-icon" href="/static/img/apple-touch-icon.png?v=owl">
<link rel="stylesheet" href="/static/css/style.css?v={v}">
{"".join(f'<link rel="stylesheet" href="/static/css/{name}.css?v={v}">' for name in STYLES.get(page, ()))}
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
      <a class="report-btn" href="/submit/"{" aria-current=page" if active == "/submit/" else ""} aria-label="填寫超篩回報">{icon("report", "ic ic-sm")}<span><span class="rb-more">填寫</span>回報</span></a>
      <button class="icon-btn" type="button" data-open-search aria-label="搜尋校系">{icon("search")}</button>
      <div class="theme-pick">
        <button class="icon-btn" type="button" data-theme-open aria-expanded="false" aria-controls="theme-menu" aria-label="畫面配色">{icon("auto", "ic ic-auto")}{icon("sun", "ic ic-sun")}{icon("moon", "ic ic-moon")}</button>
        <div class="theme-menu" id="theme-menu" role="radiogroup" aria-label="畫面配色" hidden>
          <label><input type="radio" name="theme" value="" checked>{icon("auto", "ic ic-sm")}<span>自動<small>跟著瀏覽器</small></span></label>
          <label><input type="radio" name="theme" value="light">{icon("sun", "ic ic-sm")}<span>淺色</span></label>
          <label><input type="radio" name="theme" value="dark">{icon("moon", "ic ic-sm")}<span>深色</span></label>
        </div>
      </div>
    </div>
  </div>
</header>
<main id="main" class="wrap">
{body}
</main>
<footer class="site-footer">
  <div class="wrap footer-inner">
    <section class="visit-strip" data-visits hidden aria-label="站內造訪統計">
      <dl>
        <div><dt>累計造訪</dt><dd data-visits-total></dd></div>
        <div><dt>今日造訪</dt><dd data-visits-today></dd></div>
      </dl>
      <a href="/privacy/#visits">計次方式<span aria-hidden="true"> ↗</span></a>
    </section>
    <a class="author-card" href="https://niansia.com/" rel="author">
      <span class="author-avatar" aria-hidden="true">N</span>
      <span><span class="author-by">由 Niansia 製作</span><span class="author-link">niansia.com {icon("arrow", "ic ic-xs")}</span></span>
    </a>
    <nav class="footer-links" aria-label="頁尾">
      <a href="/submit/">填寫超篩回報</a><a href="/over/">歷年超篩回報</a>
      <a href="/data/">資料來源與方法</a><a href="/letter/">站長的話</a><a href="/privacy/">隱私說明</a>
      {'<a href="/board/">留言板</a>' if ctx.get("sitekey") else ""}<a href="/report/">聯絡與勘誤</a>
    </nav>
    <div class="footer-contact">
      {CONTACT_LINK}
      <a href="https://github.com/niansia" rel="author">GitHub @niansia</a>
      <span>若這個專案對你有幫助，歡迎到 <a href="{REPO}">AdmitTraceTW 按 ★ Star</a>。</span>
    </div>
    <div class="footer-usage">
      <p><strong>本站免費，歡迎分享網址。</strong>請勿擅自收費轉傳或販售本站彙整資料。若侵害著作權，權利人可依法要求停止侵害，並視情形請求賠償。</p>
      <a href="/data/#license">資料授權說明 {icon("arrow", "ic ic-xs")}</a>
    </div>
    <p class="footer-note">倍率門檻與學生回報分開標示。歷年資料和落點預測都只供參考，不代表今年的錄取結果。最新規定請查閱<a href="https://www.cac.edu.tw/">大學甄選入學委員會</a>公告。</p>
  </div>
</footer>
<nav class="tabbar" aria-label="快速選單">
  <button type="button" class="tabbar-prev" aria-label="顯示左側選項" aria-controls="tabbar-links" hidden></button>
  <div id="tabbar-links" class="tabbar-links">{"".join(tabs.values())}</div>
  <button type="button" class="tabbar-next" aria-label="顯示右側選項" aria-controls="tabbar-links" hidden></button>
  {board_tab}
</nav>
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
def report_slip(ctx):
    """填寫回報的入口卡，像答案卡撕下來的回條。放榜前後兩種內容都寫在頁面上，由 data-open 切換，不等程式載入。"""
    live = '<a class="slip-cal" href="/live/">看即時回報</a>' if ctx.get("sitekey") else ""
    return f"""<section class="slip" aria-label="填寫超篩回報">
  <div class="slip-wait">
    <p class="slip-date"><small>開放填寫</small><b>{OPENS.month}/{OPENS.day}</b><small>上午 {OPENS.hour} 點</small></p>
    <div class="slip-main"><h2>放榜後，留下你看到的超篩</h2>
      <p>甄選會不公布超篩級分，要靠考生抄下自己的結果備註。</p>
      <p class="slip-go"><a class="btn btn-ghost" href="/submit/">先看怎麼填</a><a class="slip-cal" href="{REMINDER}" download>{icon("calendar", "ic ic-sm")}加到行事曆</a></p></div>
  </div>
  <div class="slip-now">
    <p class="slip-date">{icon("report")}</p>
    <div class="slip-main"><h2>放榜了，超篩備註寫了什麼？</h2>
      <p>把 {YEAR} 年備註裡的科目和最低級分抄過來就好，不用姓名、成績或截圖。</p>
      <p class="slip-go"><a class="btn btn-ink" href="/submit/">{icon("report", "ic ic-sm")}填寫回報</a>{live}</p></div>
  </div>
</section>"""


def report_line(code="", what="你也"):
    """清單和校系頁用的一行入口。code 是核對過的當年代碼，填寫頁會先帶出這個系組。"""
    href = "/submit/" + (f"?dept={esc(code)}" if code else "")
    return (f'<a class="report-line" href="{href}">{icon("report", "ic ic-sm")}'
            f'<span class="slip-wait">{what}有超篩級分？{YEAR} 學年度 {OPENS_DAY}放榜後開放填寫</span>'
            f'<span class="slip-now">{what}有 {YEAR} 年的超篩備註嗎？<b>填寫回報</b></span>{icon("arrow", "ic ic-xs")}</a>')


def live_block(ctx, code):
    """校系頁上的當年即時回報。放榜後才顯示，內容由 live.js 向收件端讀取。"""
    if not ctx.get("sitekey") or not code:
        return ""
    return f"""<section class="live slip-now" data-live="{esc(code)}" aria-labelledby="live-title">
      <div class="live-head"><h3 id="live-title">{YEAR} 年超篩回報</h3><a class="link-btn" href="/live/">看全部校系</a></div>
      <div data-live-rows></div>
      <p class="note" data-live-state role="status">{YEAR} 年回報載入中…</p>
    </section>"""


def live_page(ctx):
    body = f"""
<nav class="crumbs" aria-label="路徑"><a href="/">首頁</a><span>／</span><span>即時回報</span></nav>
<header class="list-head">
  <h1>{YEAR} 年超篩即時回報</h1>
  <p class="lede">考生從自己的篩選結果抄下來的超篩最低級分，送出後約一分鐘就會出現。看到不對的，按旁邊的「檢舉」。</p>
</header>
{report_line()}
<section class="slip-wait"><div class="sheet"><p class="empty">{OPENS_DAY}上午 {OPENS.hour} 點放榜後開始收件，屆時這裡會列出最新的回報。先看<a href="/over/">歷年超篩回報</a>。</p></div></section>
<section class="slip-now" data-live-all aria-label="{YEAR} 年回報清單">
  <div class="over-filter">
    <label class="filter-field">{icon("search", "ic ic-sm")}<input type="search" data-live-search placeholder="校名、科系或代碼" aria-label="篩選即時回報"></label>
    <label class="select-field"><select data-live-sort aria-label="排序"><option value="">最新的在前</option><option value="count">筆數多的在前</option></select></label>
  </div>
  <p class="note" data-live-state role="status">載入中…</p>
  <div class="sheet flush"><div class="live-list" data-live-rows></div><p class="empty" data-live-empty hidden></p></div>
  <button type="button" class="btn btn-ghost btn-block" data-live-more hidden>顯示更多</button>
  <p class="note">同一個網路一天內對同一系組只算一筆。{YEAR} 年的回報還沒納入劃卡試算。</p>
  <noscript><p class="note">請啟用 JavaScript 才能載入即時回報。</p></noscript>
</section>"""
    return layout(ctx, path="/live/", title=f"{YEAR} 年超篩即時回報", page="live", active="/", body=body,
                  desc=f"{YEAR} 學年度大學申請入學超額篩選最低級分，由考生依個人篩選結果即時回報，可依校系查詢。")


FLAG_REASONS = [("note", "和我自己的結果備註不同"), ("floor", "比官方公布的最低級分還低"),
                ("subject", "科目或系組不對"), ("fake", "看起來是亂填的")]


def flag_page(ctx):
    reasons = "".join(f'<label><input type="radio" name="reason" value="{k}">{esc(t)}</label>' for k, t in FLAG_REASONS)
    body = f"""
<nav class="crumbs" aria-label="路徑"><a href="/">首頁</a><span>／</span><a href="/live/">即時回報</a><span>／</span><span>檢舉</span></nav>
<div class="sub-wrap flag-wrap">
  <header class="list-head"><h1>檢舉一項回報</h1>
    <p class="lede">選出有問題的那一項和原因就能送出，不用留姓名。附上你的結果截圖會更快核對。</p></header>
  <div class="sheet sub-entry">
    <p id="flag-state" role="status">{OPENS_DAY}放榜後才開放。</p>
    <div id="flag-form" hidden>
      <fieldset><legend>哪一項有問題？</legend><div id="flag-items"></div></fieldset>
      <fieldset><legend>哪裡不對？</legend>{reasons}</fieldset>
      <div class="flag-shot" id="flag-shot" role="group" aria-labelledby="flag-shot-title">
        <strong id="flag-shot-title">附上你的結果截圖（選填）</strong>
        <p>只要拍到校系和備註那一列。電腦可以直接按 <kbd>Ctrl</kbd>+<kbd>V</kbd> 貼上，或把圖片拖進來。</p>
        <label class="btn btn-ghost flag-pick">選擇圖片<input id="flag-file" type="file" accept="image/png,image/jpeg,image/webp"></label>
        <p id="flag-shot-error" role="alert"></p>
        <div id="flag-edit" hidden>
          <p><strong>在圖上拖曳，把姓名、應試號碼和個人級分塗黑。</strong></p>
          <canvas id="flag-canvas" width="1" height="1" role="img" aria-label="你附上的截圖，可以拖曳塗黑"></canvas>
          <p class="flag-tools"><button type="button" class="link-btn" id="flag-undo" disabled>復原一格</button><button type="button" class="link-btn" id="flag-drop">移除圖片</button></p>
          <label><input id="flag-agree" type="checkbox">已塗掉個人資料，同意只給站長和獲准的管理員核對，核對後刪除</label>
        </div>
      </div>
      <button class="btn btn-ink btn-block" id="flag-send" type="button" disabled>送出檢舉</button>
      <div id="flag-human" data-sitekey="{esc(ctx["sitekey"])}"></div>
    </div>
    <p id="flag-done" role="status" tabindex="-1"></p>
    <p class="note">有人檢舉就會標示出來，並排進待審。三個不同網路都檢舉同一項時會先隱藏，由站長或管理員決定保留或移除。同一個網路一天對同一項只算一次。<a href="/privacy/#online">隱私說明</a></p>
  </div>
</div>"""
    return layout(ctx, path="/flag/", title="檢舉一項回報", desc="檢舉一項不正確的超篩即時回報。", body=body, page="flag", active="/", index=False)


BOARD_KINDS = [("idea", "建議"), ("bug", "回報問題"), ("talk", "聊聊")]
BOARD_REASONS = [("private", "露出個人資料"), ("abuse", "罵人或騷擾"), ("spam", "廣告或洗版"), ("other", "其他不適合公開的內容")]


def board_page(ctx):
    """留言板。清單、單則、寫留言同一時間只顯示一個，內容由 board.js 畫上。"""
    kinds = "".join(f'<label><input type="radio" name="kind" value="{k}"><span>{t}</span></label>' for k, t in BOARD_KINDS)
    reasons = "".join(f'<label><input type="radio" name="reason" value="{k}">{t}</label>' for k, t in BOARD_REASONS)
    states = "".join(f'<button type="button" data-state="{k}" aria-pressed="{str(not k).lower()}">{t}</button>'
                     for k, t in [("", "全部"), ("doing", "處理中"), ("done", "已完成"), ("declined", "已否決")])
    body = f"""
<nav class="crumbs" aria-label="路徑"><a href="/">首頁</a><span>／</span><a href="/board/" data-board-home>留言板</a></nav>
<div class="board">
  <section id="board-list">
    <header class="list-head board-head">
      <div><h1>留言板</h1><p class="lede">想要的功能、哪裡怪怪的、想聊的事都可以寫。站長和管理員會回覆，並標上處理結果。</p></div>
      <a class="btn btn-ink" href="?new=1" id="board-new">寫留言</a>
    </header>
    <div class="board-bar"><div class="board-tabs" role="group" aria-label="處理結果">{states}</div>
      <label class="quiet-select"><select id="board-sort" aria-label="排序"><option value="">最新的在前</option><option value="likes">最多同感</option></select></label></div>
    <div id="board-rows"></div>
    <p class="empty" id="board-state" role="status">載入中…</p>
    <button type="button" class="btn btn-ghost btn-block" id="board-more" hidden>載入更早的留言</button>
    <p class="note" id="board-mine" hidden>這台裝置記得你留過的留言，所以你可以自己刪除。<button type="button" class="link-btn" id="board-forget">清除紀錄</button></p>
  </section>
  <section id="board-thread" hidden>
    <h1 class="sr-only" tabindex="-1">一則留言</h1>
    <div id="board-posts"></div>
  </section>
  <section id="board-write" class="sheet" hidden>
    <h1 id="board-write-title" tabindex="-1">寫留言</h1>
    <fieldset class="board-kinds" id="board-kinds"><legend>這則是</legend><div>{kinds}</div></fieldset>
    <label class="board-text" for="board-text">內容</label>
    <textarea id="board-text" rows="4" maxlength="1200" aria-describedby="board-rule board-count"></textarea>
    <p class="board-meter"><span id="board-rule">送出後馬上公開。不要寫姓名、准考證號碼，也不能放網址、信箱或電話。</span><span id="board-count" aria-live="off">0／500</span></p>
    <p id="board-error" role="alert"></p>
    <button type="button" class="btn btn-ink" id="board-send" disabled>送出</button>
  </section>
  <section id="board-flag" class="sheet" hidden>
    <h2 id="board-flag-title" tabindex="-1">檢舉這則留言</h2>
    <blockquote id="board-flag-quote"></blockquote>
    <fieldset><legend>原因</legend>{reasons}</fieldset>
    <p id="board-flag-error" role="alert"></p>
    <p class="board-acts"><button type="button" class="btn btn-ink" id="board-flag-send" disabled>送出檢舉</button><button type="button" class="btn btn-ghost" id="board-flag-cancel">取消</button></p>
  </section>
  <div id="board-human" data-sitekey="{esc(ctx["sitekey"])}"></div>
  <p id="board-done" role="status" tabindex="-1"></p>
  <p class="note board-foot">名字蓋了章、寫著「站長」或「管理」的，才是本站的回覆。看到不適合的留言可以檢舉，累積幾個人檢舉會先隱藏。<a href="/privacy/#board">留言怎麼保存</a></p>
  <noscript><p class="note">請啟用 JavaScript 才能載入留言。</p></noscript>
</div>"""
    return layout(ctx, path="/board/", title="留言板", desc="對 AdmitTraceTW 的建議、問題回報和討論，站長和管理員會回覆並標示處理結果。", body=body, page="board", active="/board/", index=False)


def admin_page(ctx):
    """管理員後台。考生用不到，所以其他頁都不連過來。不放進網站地圖只是避免混淆，安全性不靠別人找不到。"""
    body = """
<div class="admin">
  <p id="admin-state" role="status">載入中…</p>
  <section id="admin-login" hidden><div class="sheet">
    <h1>管理員登入</h1>
    <p class="admin-intro">第一次加入？請先開啟站長傳來的邀請連結。</p>
    <button type="button" class="btn btn-ghost btn-block" id="admin-enter">用通行金鑰登入</button>
    <p class="note admin-centered">已註冊的手機和電腦，照常用指紋、臉部或 PIN</p>
    <div class="admin-or">或用密碼</div>
    <div id="admin-credentials" role="group" aria-label="密碼登入">
      <div class="admin-field">
        <div class="admin-line"><label for="admin-username">暱稱</label><button type="button" class="link-btn" id="admin-forget" hidden>忘記暱稱</button></div>
        <input type="text" id="admin-username" name="username" maxlength="24" autocomplete="username" enterkeyhint="next" autocapitalize="none" spellcheck="false" required disabled>
      </div>
      <div class="admin-field">
        <label for="admin-password">密碼</label>
        <div class="admin-secret">
          <input type="password" id="admin-password" name="password" autocomplete="current-password" enterkeyhint="go" spellcheck="false" autocapitalize="none" required disabled>
          <button type="button" class="link-btn" aria-controls="admin-password">顯示密碼</button>
        </div>
      </div>
      <label class="admin-check"><input type="checkbox" id="admin-remember">在這個瀏覽器記住暱稱</label>
      <button type="button" class="btn btn-ink btn-block" id="admin-signin">密碼登入</button>
      <p class="note admin-centered">忘記密碼？請站長傳給你重設連結和啟用碼。</p>
    </div>
  </div></section>
  <section id="admin-activate" hidden><div class="sheet">
    <h1 id="admin-purpose"></h1>
    <p id="admin-access" class="admin-intro"></p>
    <label class="admin-field" for="admin-activation">8 位啟用碼
      <input type="text" id="admin-activation" inputmode="numeric" autocomplete="one-time-code" placeholder="輸入 8 位數字" required disabled>
    </label>
    <div id="admin-setup" role="group" aria-label="設定密碼">
      <label class="admin-field" for="admin-nickname">暱稱
        <input type="text" id="admin-nickname" name="new-username" maxlength="24" autocomplete="username" enterkeyhint="next" autocapitalize="none" spellcheck="false" required disabled>
      </label>
      <p class="admin-preview">回覆會顯示為 <b class="board-seal is-helper" id="admin-signature"></b></p>
      <div class="admin-field">
        <label for="admin-new-password">設定自己的密碼</label>
        <div class="admin-secret">
          <input type="password" id="admin-new-password" name="new-password" autocomplete="new-password" aria-describedby="admin-guidance" enterkeyhint="done" spellcheck="false" autocapitalize="none" required disabled>
          <button type="button" class="link-btn" aria-controls="admin-new-password">顯示密碼</button>
        </div>
      </div>
      <p class="note" id="admin-guidance">15 至 128 個字，可用中文和空格。試試一句只有你知道的話，避開暱稱和常見密碼。</p>
      <label class="admin-check"><input type="checkbox" id="admin-save-name">在這個瀏覽器記住暱稱</label>
    </div>
    <button type="button" class="btn btn-ink btn-block" id="admin-accept">設定密碼並登入</button>
    <p class="note admin-centered">連結與啟用碼只能使用一次，發出後 24 小時內有效。</p>
  </div></section>
  <section id="admin-join" hidden><div class="sheet">
    <div id="admin-form">
      <h1 id="admin-role"></h1>
      <p id="admin-can"></p>
      <label class="admin-field" id="admin-name-row">暱稱<input type="text" id="admin-name" maxlength="24" autocomplete="off" spellcheck="false"></label>
      <p class="admin-preview">考生會看到 <b class="board-seal" id="admin-preview"></b></p>
      <button type="button" class="btn btn-ink btn-block" id="admin-create" disabled>用這台裝置註冊</button>
      <p class="note">這是使用通行金鑰的邀請。請用指紋、臉部或 PIN 註冊，再請站長核對確認碼。</p>
    </div>
    <div id="admin-made" hidden>
      <h1 tabindex="-1">請站長確認這台裝置</h1>
      <p class="admin-code" id="admin-code"></p>
      <p>請把上方確認碼告訴站長。如果你就是站長，請回到電腦的管理工具，按「對方註冊好了，重新讀取」，核對確認碼後再確認。</p>
      <button type="button" class="btn btn-ink btn-block" id="admin-made-enter">站長確認好了，登入</button>
    </div>
  </div></section>
  <section id="admin-desk" hidden>
    <header class="admin-head"><h1>後台</h1><p><b id="admin-me"></b><button type="button" class="link-btn" id="admin-leave">登出</button><button type="button" class="link-btn" id="admin-leave-all">登出所有裝置</button></p></header>
    <nav id="admin-tabs" aria-label="後台"></nav>
    <div id="admin-body"></div>
  </section>
  <p id="admin-alert" role="alert"></p>
  <noscript><p class="note">請啟用 JavaScript。</p></noscript>
</div>"""
    return layout(ctx, path="/admin/", title="管理員", desc="AdmitTraceTW 管理員後台。", body=body, page="admin", index=False)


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
      <span class="path-tag">估算今年</span><b>{forecast["year"]} 落點分析 {icon("arrow", "ic ic-sm")}</b></a>"""
    return f"""<div class="paths">
    <a class="path path-past" href="/check/"><span class="path-tag">對照歷年</span><b>{latest} 劃卡試算 {icon("arrow", "ic ic-sm")}</b></a>
    <p class="omr-result" data-home-result aria-live="polite"></p>
    {ahead}
  </div>"""


def mode_switch(ctx, active):
    """試算與落點頁共用的切換列。級分是同一份，年度和意思不同，所以兩邊都寫清楚。"""
    forecast = ctx.get("placement")
    if not forecast:
        return ""
    span = year_span(ctx["years"])
    rows = (("check", "/check/", "對照歷年", f"{span} 年實際門檻"),
            ("placement", "/placement/", "估算今年", f"{forecast['year']} 年達標機率"))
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
          <span class="over-score"><b>{esc(st["value"])}</b><small>{count_text(st)} · {LABELS[st["label"]]}</small></span>
          {icon("arrow", "ic ic-sm")}</a>"""


OVER_NOTE = ('超篩只比最後一關同分的人。單筆與兩筆回報已核對當年倍率與比序，僅供參考。'
             '試算限比序已核、至少三筆一致的項目。<a href="/data/">可信度怎麼看</a>')


def over_page(ctx, model):
    depts = list(model["depts"].values())
    rows = over_items(depts)
    years = sorted({year for d in depts for year in d["years"]}, reverse=True)
    options = "".join(f'<option value="{yr}">{yr} 學年度</option>' for yr in years)
    span = year_span(model["years"])
    live_link = f'<p class="slip-now live-go"><a href="/live/">看 {YEAR} 年即時回報 {icon("arrow", "ic ic-xs")}</a></p>' if ctx.get("sitekey") else ""
    body = f"""
<nav class="crumbs" aria-label="路徑"><a href="/">首頁</a><span>／</span><span>超篩回報</span></nav>
<header class="list-head">
  <h1>歷年超篩級分回報</h1>
  <p class="lh-meta"><span>{span} 學年度</span><span>共 {len(rows)} 項</span></p>
  <p class="lede">最後一關同分又超過名額時，才會比超篩。甄選會沒有公布超篩級分，這裡整理學生問卷的回報，以及 Dcard 和 Threads 上公開分享的級分。</p>
</header>
{report_line()}{live_link}
<section class="over-section" id="over" aria-label="超篩回報清單">
      <div class="over-filter">
        <label class="filter-field">{icon("search", "ic ic-sm")}<input type="search" data-over-search placeholder="校名、科系或代碼" aria-label="篩選超篩回報"></label>
        <label class="select-field"><select data-over-filter aria-label="超篩回報學年度"><option value="">全部年度</option>{options}</select></label>
      </div>
      <div class="trust-tabs" role="group" aria-label="依回報可信度篩選">
        <button type="button" data-trust-filter="" aria-pressed="true">全部</button>
        <button type="button" data-trust-filter="confirmed" aria-pressed="false">多筆一致</button>
        <button type="button" data-trust-filter="double" aria-pressed="false">兩筆一致</button>
        <button type="button" data-trust-filter="single" aria-pressed="false">單筆參考</button>
        <button type="button" data-trust-filter="reported" aria-pressed="false">比序待核</button>
        <button type="button" data-trust-filter="web" aria-pressed="false">網路分享</button>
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
    # 三種找法收成索引標籤，一次只看一種
    items, tabs = [], []

    def add(hid, name, n, title, content):
        tabs.append(folio_page(hid, f'<h2 class="sr-only">{title}</h2>{content}', first=not items))
        items.append((hid, name, n))

    over = over_items(depts)
    if group_links:
        add("groups", "學群", len([g for g, _ in GROUPS if group_counts.get(g)]), "依學群找",
            f'<div class="idx-grid">{group_links}</div>')
    add("schools", "學校", len(schools), "依學校找", f"""
    <label class="filter-field school-filter">{icon("search", "ic ic-sm")}<input type="search" data-school-filter aria-label="篩選學校" placeholder="輸入校名或簡稱，如成大"></label>
    <div class="idx-grid idx-wide">{school_links}</div>
    <p class="empty" data-school-empty role="status" hidden>查無這間學校，請試試校名或代碼。</p>""")
    if over:
        add("over", "超篩", len(over), "超篩比到幾級分",
            f'<div class="sheet flush over-rows">{"".join(over_row(*r) for r in over[:5])}</div>'
            f'<p class="note">{over[0][0]} 學年回報最多的校系。<a href="/over/">查全部 {len(over)} 項</a></p>')
    browse = folio("找校系的方式", items) + "".join(tabs)

    # 選系除了分數，還要看資格、內容和別人的經驗
    comments = len(model.get("advice") or [])
    new = any(d.get("program") for d in depts)
    rows = [("/intro/#groups", "這個組別我能報嗎", "permit"), ("/intro/#majors", "這個系在學什麼", "book")]
    if ctx.get("interviews"):
        rows.append(("/interviews/", "面試會問什麼", "talk"))
    if comments:
        rows.append(("/advice/", "學長姐怎麼準備", "letter"))
    if new:
        rows.append(("/data/#new-programs", "今年有哪些新系組", "plus"))
    if ctx.get("sitekey"):
        rows.append(("/board/", "想說什麼都可以留言", "board"))
    beyond = '<nav class="ask" aria-label="分數以外">' + "".join(
        f'<a href="{href}">{icon(ic, "ic ask-ic")}<span>{title}</span>{icon("arrow", "ic ic-xs")}</a>' for href, title, ic in rows) + "</nav>"
    ahead = ""
    if forecast:
        ahead = f"""<div class="ex"><span class="ex-no">4</span><div><h3>落點分析是估算，不是門檻</h3><p>劃卡試算比的是已經公布的結果。落點分析用歷年分布和 {forecast["setting_year"]} 年倍率推估 {forecast["year"]} 年第一階段的達標機率，不含同分超篩和第二階段，也不是錄取機率。<a href="/placement/#method">機率怎麼看</a></p></div></div>"""
    explain = f"""<details class="fold"><summary>第一次來？先看懂這些數字</summary>
    <div class="explain">
      <div class="ex"><span class="ex-no">1</span><div><h3>先看倍率最低級分</h3><p>先確認通過檢定，再依序比每一關。若同一關列出多科，請加總這幾科的級分。</p></div></div>
      <div class="ex"><span class="ex-no">2</span><div><h3>最後一關同分才看超篩</h3><p>最後一關剛好達標，又因同分超出預計甄試人數時，才會依校系規定逐項比序。</p></div></div>
      <div class="ex"><span class="ex-no">3</span><div><h3>分清楚數字的來源</h3><p>甄選會公布各關倍率門檻。超篩級分來自 {fmt_int(model["n_reports"])} 筆學生回報，個人通過分數不等於門檻。<a href="/data/">查看核對方法</a></p></div></div>
      {ahead}
    </div></details>"""
    examples = f'<p class="quick-links"><span>試試看</span>{quick_links}</p>' if quick else ""
    intro = f"{yr} 年各校系的倍率與超篩" + (f"，加上 {forecast['year']} 年落點估算" if forecast else "")
    if ctx.get("criteria_codes"):
        intro += f'　<a class="nowrap" href="/criteria/">{forecast["year"]} 篩選標準有何改變？</a>'
    body = f"""
<div class="home">
  <section class="home-search">
    <h1 class="home-title">申請入學第一階段門檻</h1>
    <p class="home-meta">{intro}</p>
    {search_box("home-search-box")}
    {examples}
  </section>
  <aside class="home-card">{omr_scorecard(paths=score_paths(ctx, years))}</aside>
  <div class="home-browse">{browse}</div>
  <div class="home-slip">{report_slip(ctx)}</div>
  <div class="home-more">{beyond}{explain}</div>
  {letter_line()}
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
    stats = "" if st["label"] in STANDARDS | {"web"} or not st["n"] else f'<span>{st["n"]} 筆回報</span>'
    stats += web_links(st)
    cls = "step" + (" step-over" if over else "") + (" step-empty" if st["value"] is None else "")
    data = (f' data-subj="{esc(combo_key(st["subj"]))}" data-value="{esc(st["value"]) if st["value"] is not None else ""}"'
            f' data-stage="{esc(st["stage"])}" data-label="{esc(st["label"])}"')
    title = stage_title(st) if over else "倍率"
    return (f'<li class="{cls}"{data}><span class="step-no">{"·" if st["label"] == "reported" else st.get("step") or no}</span>'
            f'<div class="step-main"><div class="step-title"><span>{esc(title)}{mult}</span>'
            f'<span class="step-subj">{subj_chips(st["subj"])}</span></div>'
            f'<div class="step-meta">{badge(st["label"]) if show_badge else ""}{stats}</div><div class="step-you" data-step-you></div></div>'
            f'<div class="step-val">{val}</div></li>')


def year_advice(year, comments):  # 校系頁「留言」分頁的一年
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
    """規則和前一年相同時不提醒，有變才佔版面。"""
    if "comparison" not in panel:
        return ""
    changed = (panel.get("comparison") or {}).get("flags")
    if not changed and not panel.get("program"):
        return ""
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
            detail = f'{count_text(st)} · {LABELS[st["label"]]}' if over else f'{st["mult"]:g} 倍'
            extra = f'<small>{esc(detail)}</small>'
        parts.append(f'<li><span><i>{i}</i>{esc(combo_key(subjects))}{value}</span>{extra}</li>')
    return f'<ol class="seq">{"".join(parts)}</ol>'


def year_line(panel):
    """一行寫完當年各關的最低級分。"""
    parts = [f'<span>{esc(combo_label(s["subj"]))} <b>{esc(s["value"])}</b></span>' for s in panel["stages"]
             if s["stage"] == "ratio" and s["value"] is not None]
    return "".join(parts) or '<span class="seq-empty">倍率資料不全</span>'


def criteria_section(d, years_all):
    """歷年採計與比序。先列各關最低級分，每年可以各自展開。"""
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
        if panel.get("order_guide"):
            caption = "學群表比序"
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
        mark = "、".join(cmp.get("flags") or []) or (panel["program"]["kind"] if panel.get("program") else "")
        rows.append(f"""<details class="criteria-row" data-criteria-year="{year}">
  <summary><b class="cy">{year}</b><span class="cy-line">{year_line(panel)}</span>{f'<small class="cy-mark">{esc(mark)}</small>' if mark else ""}</summary>
  <p class="change-label{alert}">{esc(change_description(year,panel,years_all[0]))}</p>
  {changes}<div class="criteria-grid">
    <div><h3>倍率篩選<small>最低級分{status}</small></h3>{sequence(panel)}
      <p>檢定　{esc(check) if check else "未列檢定"}</p></div>
    <div><h3>同分超篩<small>分則順序</small></h3>{sequence(panel,True)}<p>{actual}</p></div>
  </div>
  <p class="criteria-links"><a href="?year={year}#yp-{year}" data-select-year="{year}">對照我的級分</a><a href="{esc(panel["url"])}">原表</a>{source}<small>{esc(panel["code"])}</small></p>
</details>""")
    foot = ""
    if missing:
        foot = (f'<p class="note">本站未收錄 {"、".join(missing)} 學年度的同名系組。可能涉及更名、分組或資料缺漏，'
                '僅憑缺年無法判定新設或停招。</p>')
    return f"""<h3>各年採計與比序</h3>
    <div class="criteria-list">{"".join(rows)}</div>
    <p class="note">每年依序比各關，科目寫在一起的要加總。超篩級分來自學生回報，只列科目時表示還沒有級分。</p>{foot}"""


def calculation_chain(panel):
    return [[s["stage"], combo_key(s["subj"]), s["value"], s["label"], s["n"]]
            for s in panel["stages"] if s["value"] is not None and s["stage"] != "min"
            and s["label"] not in {"single","double","reported","web"}]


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
    if y["n_reports"]:
        meta.append(f'<span class="ym"><span class="ym-k">回報</span>{y["n_reports"]} 筆</span>')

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
            labels = {s["label"] == "web" for s in over}
            origin = "學生回報"
            if True in labels:
                names = platforms(s for s in over if s["label"] == "web")
                origin = ("學生回報與 " if False in labels else "") + names + " 公開文章"
            extra.append(f"最後一關同分時才比。以下級分來自{origin}。")
    elif not over:
        extra.append("尚無法確認這一年是否有超額篩選。")
    if any(s["label"] == "reported" for s in over):
        extra.append("比序尚未經校系分則核對，僅供參考，不列入試算。")
    if any(s["label"] in ("single","double") for s in over):
        source = "學群表所列比序" if y.get("order_guide") else "分則"
        extra.append(f"單筆或兩筆回報已核對當年度倍率與{source}，樣本少，僅供參考，不列入試算。")
    if any(s["label"] == "web" for s in over):
        extra.append("標為網路分享的級分，已核對當年度倍率與比序，但無法向發文者確認，不列入試算。")
    if y.get("over_order"):
        order = " → ".join("+".join(esc(k) for k in subj) for subj in y["over_order"])
        label = f'<a href="{esc(y["order_url"])}">分則比序</a>' if y.get("order_url") else "分則比序"
        if y.get("order_guide"):
            label = f'<a href="{esc(y["order_url"])}">桃園儒林學群表</a>（比序代號 {esc(y["order_guide"])}）'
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
            bounds_html = (f'<div class="bounds"><h4>同分回報 · {esc(combo_label(bounds["subj"]))}<small>{bounds["n"]} 筆 · {ordered}</small></h4>'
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
            f'<h3 id="over-{year}" class="over-heading">同級分超額篩選</h3>{extra}{over_html}{bounds_html}{dist_html}</div>')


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
    codes = ctx.get("criteria_codes", {}).get(d["code"], [])
    current_name = ctx.get("criteria_names", {}).get(codes[0]) if len(codes) == 1 else None
    rules = ""
    if codes:
        target = f"dept={codes[0]}" if len(codes) == 1 else f"school={d['school_code']}"
        label = f"對照 {year} 年篩選標準與超篩比序" if len(codes) == 1 else f"分組有調整，查看同校 {year} 年標準"
        if current_name and current_name != d["name"]:
            label = f'{year} 年 {esc(current_name)} · 篩選標準與超篩比序'
        rules = f'<a class="rule-entry" href="/criteria/?{esc(target)}">{label} {icon("arrow", "ic ic-xs")}</a>'
    if d["code"] in forecast["pages"]:
        return (f'<a class="placement-link" href="/placement/?dept={esc(d["code"])}">'
                f'<strong>查看本系落點分析 {icon("arrow", "ic ic-xs")}</strong>'
                f'<small>估算 {year} 年第一階段的達標機率</small></a>' + rules)
    last = max(d["years"])
    why = (f"{year} 學年找不到能確認對應到本系組的預測，可能改名、改組或沒有招生。" if last == years_all[-1]
           else f"這個系組最近的資料是 {last} 學年，沒有 {year} 年落點預測。")
    if codes:
        why = f"本頁保留歷年資料。請從下方 {year} 年篩選標準查看今年的系組與可用的落點分析。"
    n = forecast["schools"].get(d["school_code"], 0)
    other = (f'<a href="/placement/?school={esc(d["school_code"])}">看同校 {year} 年的 {n} 個系組</a>' if n else "")
    return f'<p class="placement-none">{icon("info", "ic ic-sm")}<span>{why}{other}</span></p>' + rules


def placement_list_link(ctx, key, value, label):
    """清單頁通往落點分析的連結，帶著同一個學校、學群或學類。"""
    forecast = ctx.get("placement")
    n = forecast[key + "s"].get(value, 0) if forecast else 0
    if not n:
        return ""
    return (f'<a class="placement-chip" href="/placement/?{key}={esc(value)}">{icon("placement", "ic ic-sm")}'
            f'{label} {n} 個系組的 {forecast["year"]} 年落點 {icon("arrow", "ic ic-xs")}</a>')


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
    picker = (f'<div class="year-picker"><span class="yp-label">學年度</span>'
              f'<div class="year-tabs" role="tablist" aria-label="學年度">{tabs}</div></div>')
    this_year = (ctx.get("placement") or {}).get("codes", {}).get(d["code"], "")
    items = [("gates", "各關門檻", 0)]
    sections = [folio_page("gates", f"""<h2 class="sr-only">各關卡門檻</h2>
  <div class="sheet">{live_block(ctx, this_year)}{picker}{panels}
    {report_line(this_year, "你在本系")}
    <details class="howto"><summary>這些關卡怎麼看？</summary>
      <p>通過檢定後，依序比各關的級分。同一關列出好幾科時，加總這些科目再比。</p>
      <p>最後一關剛好達到最低級分，且同分人數超出預計甄試人數時，才會逐項比超篩。歷年結果只供參考，請另核對檢定及其他資格。</p>
      <ul class="badge-help">{"".join(f"<li>{badge(k)}<span>{t}</span></li>" for k, t in LABEL_HELP.items())}</ul>
    </details>
  </div>""", first=True)]
    # 歷年：先看走勢，再看每一年，完整數字收在表格裡
    trend = table = ""
    if any(s["value"] is not None for y in d["years"].values() for s in y["stages"]):
        table = trend_table(d)
        if any(len(t["points"]) > 1 for t in d["trend"]):
            trend = ('<h3>末關門檻走勢</h3><div class="chart-stack" data-chart="trend"></div>'
                     '<p class="note">只連接相鄰年度，而且檢定和倍率規則相同的門檻。</p>')
    history = trend + criteria_section(d, years_all) + table
    if history:
        items.append(("criteria", "歷年", 0))
        sections.append(folio_page("criteria", f'<h2 class="sr-only">歷年採計與比序</h2><div class="sheet compare-sheet">{history}</div>'))
    items.append(("intro", "介紹", 0))
    sections.append(folio_page("intro", '<h2 class="sr-only">校系介紹</h2>' + intro.section(d, "")))
    comments = [(y, v["advice"]) for y, v in sorted(d["years"].items(), reverse=True) if v.get("advice")]
    if comments:
        items.append(("words", "留言", sum(len(c) for _, c in comments)))
        sections.append(folio_page("words", '<h2 class="sr-only">學長姐的話</h2><div class="sheet">'
                                   + "".join(year_advice(y, c) for y, c in comments)
                                   + '<p class="note">匿名原句或節錄，僅供參考。留言不納入門檻與試算。</p></div>'))

    payload = json.dumps(dept_payload(d, years_all), ensure_ascii=False, separators=(",", ":")).replace("<", "\\u003c")
    title = f"{d['school']} {d['name']}"
    y = latest_year(d)
    desc = f"{title}（{actual_code(d, default)}）申請入學第一階段篩選歷年門檻與超額篩選資料。"
    if y:
        h = d["years"][y]["headline"]
        desc += f"{y} 學年度{short_stage(h)} {combo_label(h['subj'])} {h['value']} 級分（{LABELS[h['label']]}）。"
    body = f"""
<nav class="crumbs" aria-label="路徑"><a href="/">首頁</a><span>／</span><a href="/s/{esc(d["school_code"])}/">{esc(d["school"])}</a></nav>
<div class="dept-layout">
<section class="omr dept-sheet" aria-label="校系資料">
  <div class="fields">
    <div class="field f-school"><span class="f-label">學校</span><a class="f-value" href="/s/{esc(d["school_code"])}/">{esc(d["school"])}</a></div>
    <div class="field f-code"><span class="f-label">校系代碼</span>{codes}</div>
    <div class="field f-name"><span class="f-label">校系名稱</span><h1 class="f-value">{esc(d["name"])}</h1></div>
    {headlines}
  </div>
  {program_note(d)}
  {intro.notice(d, link=False)}
  <div class="you-box" data-you-box></div>
  <div class="you-editor score-editor" data-editor-panel hidden></div>
  {placement_entry(ctx, d, years_all)}
  {ctx.get("interviews", {}).get(d["code"], "")}
</section>

<div class="dept-main">
{folio(title + "的資料", items)}
{"".join(sections)}
<nav class="next-links" aria-label="接著看">
  <a href="/s/{esc(d["school_code"])}/">同校其他科系</a>
  {f'<a href="/g/{esc(d["group_slug"])}/">{esc(d["group"])}學群其他校系</a>' if d["group_slug"] else ""}
  <a href="/check/" data-check-link>用我的級分對照歷年</a>
</nav>
</div>
</div>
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
        details = " · ".join(filter(None, [code, "" if show_school else d["group"]]))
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
  <label class="select-field">
    <select data-table-tag aria-label="篩選校系標示">
      <option value="">全部系組</option>
      <option value="changed">最近一年規則變更</option>
      <option value="opening">新設與首招</option>
    </select></label>
  <label class="toggle"><input type="checkbox" data-table-reports>只看有回報</label>
</div>
<div class="list-bar"><span data-table-count role="status"></span><p class="table-me" data-table-me hidden></p>
  <label class="quiet-select"><select data-table-sort aria-label="排序方式">
      <option value="n">回報多 → 少</option>
      <option value="ps">平均高 → 低</option>
      <option value="ps-asc">平均低 → 高</option>
      <option value="name">名稱</option>
    </select></label></div>
<div class="sheet flush">
<table class="dept-table" data-sortable>
  <thead><tr><th>校系</th><th>最近一次門檻</th><th class="num" title="門檻 ÷ 科目數">每科平均</th><th>歷年走勢</th><th class="num">回報</th><th>來源</th></tr></thead>
  <tbody>{table_rows(depts, years, show_school)}</tbody>
</table>
</div>
<button type="button" class="btn btn-ghost btn-block" data-table-more hidden>顯示更多</button>
<div class="sheet empty-state" data-table-empty hidden><p>沒有符合的校系。請調整篩選條件或換個關鍵字。</p><button type="button" class="btn btn-ghost" data-table-reset>清除條件</button></div>
<p class="note">每科平均是門檻除以科目數。各年採計科目與倍率可能不同，請點進校系頁查看完整關卡。</p>"""


def list_head(name, n_depts, n_reports):
    return f"""<header class="list-head">
  <h1>{esc(name)}</h1>
  <p class="lh-meta"><span>{n_depts} 個校系</span><span>{fmt_int(n_reports)} 筆回報</span></p>
</header>"""


def school_page(ctx, code, name, depts, model):
    depts = sorted(depts, key=lambda d: -d["n_reports"])
    n = sum(d["n_reports"] for d in depts)
    body = f"""
<nav class="crumbs" aria-label="路徑"><a href="/">首頁</a><span>／</span><a href="/#schools">學校</a></nav>
{list_head(name, len(depts), n)}
{placement_list_link(ctx, "school", code, "本校")}
<section class="list-body"><h2 class="sr-only">各校系篩選門檻</h2>{dept_table(depts, model["years"])}</section>
"""
    return layout(ctx, path=f"/s/{code}/", title=f"{name} 各校系篩選門檻",
                  desc=f"{name}各校系申請入學第一階段篩選、超額篩選歷年門檻一覽，共 {len(depts)} 個校系、{n} 筆回報。",
                  body=body, page="school", active="/")


def group_page(ctx, group, slug, depts, model):
    depts = sorted(depts, key=lambda d: -d["n_reports"])
    n = sum(d["n_reports"] for d in depts)
    body = f"""
<nav class="crumbs" aria-label="路徑"><a href="/">首頁</a><span>／</span><a href="/#groups">學群</a></nav>
{list_head(group + "學群", len(depts), n)}
{placement_list_link(ctx, "group", slug, "本學群")}
<section class="list-body"><h2 class="sr-only">校系一覽</h2>{dept_table(depts, model["years"], show_school=True)}</section>
"""
    return layout(ctx, path=f"/g/{slug}/", title=f"{group}學群 校系篩選門檻比較",
                  desc=f"{group}學群 {len(depts)} 個校系的申請入學第一階段篩選門檻比較，換算每科平均級分排序。",
                  body=body, page="group", active="/")


# ── 落點分析 ────────────────────────────────────────────────────
def criteria_page(ctx, data):
    """一階篩選規則按學年對照，與預估機率、歷年分數分頁。"""
    year, base = data["year"], data["previous_year"]
    rows = data["rows"]
    schools = len({r["code"][:3] for r in rows})
    known = sum(r["now"]["order"] is not None for r in rows)
    edited = sum(any(f.startswith("超篩") for f in r.get("flags", [])) for r in rows)
    scope = (f'{edited:,} 組超篩比序有變動' if known else f'{year} 年超篩比序尚未收錄，請查簡章')
    past = f"""
  <details class="fold cr-help" data-cr-past>
    <summary>{base} 年有、{year} 年申請入學未列的系組（{len(data["gone"])}）</summary>
    <p>可能涉及改名、分組或特殊名額調整，未列不代表停招。點選系組可看歷年標準。</p>
    <label class="filter-field">{icon("search", "ic ic-sm")}<input type="search" maxlength="80" autocomplete="off"
       placeholder="查{base} 年校名、科系或代碼" aria-label="搜尋去年未對應組別"></label>
    <div class="cr-history"></div>
  </details>""" if data["gone"] else ""
    title = f"{year} 學年度篩選標準"
    body = f"""
<div class="cr" data-cr>
  <header class="list-head cr-heading">
    <div><h1>{title}</h1><p class="lh-meta"><span>{schools} 校 · {len(rows):,} 系組</span><span>對照 {base} 學年度</span></p></div>
    <a href="/placement/" class="cr-route">前往落點分析 {icon("arrow", "ic ic-sm")}</a>
  </header>
  <div class="cr-tools">
    <label class="filter-field">{icon("search", "ic ic-sm")}<input type="search" data-cr-search placeholder="校名、科系或 {year} 年代碼" aria-label="搜尋校系或當年代碼" autocomplete="off" maxlength="80"></label>
    <label class="select-field"><select data-cr-school aria-label="依學校篩選"><option value="">全部學校</option></select></label>
    <label class="select-field"><select data-cr-group aria-label="依學群篩選"><option value="">全部學群</option></select></label>
    <button type="button" class="pocket-tab" data-cr-pocket aria-pressed="false">口袋名單 <b>0</b></button>
  </div>
  <div class="cr-filter" role="group" aria-label="依變動項目篩選" data-cr-filters></div>
  <p class="cr-caption">{icon("info", "ic ic-sm")}<span>{scope}。實際通過級分須等一階放榜，篩選規則以正式簡章為準。</span></p>
  <p class="cr-special" data-cr-explain hidden>「易漏看」列出超篩有變動、檢定和倍率未標示變動的系組。名額可能增減，去年關卡不完整的系組會另外註明。</p>
  <div class="cr-body">
    <section class="cr-directory" aria-label="篩選結果">
      <div class="cr-bar"><span data-cr-count role="status">正在載入篩選標準…</span><button type="button" class="link-btn" data-cr-clear hidden>清除篩選</button></div>
      <div class="sheet flush cr-list" data-cr-list></div>
      <nav class="letters-pages" data-cr-pages aria-label="校系分頁" hidden></nav>
    </section>
    <article class="cr-detail sheet flush" tabindex="-1" data-cr-detail aria-label="校系篩選標準對照" hidden></article>
  </div>
  <noscript><p>請啟用 JavaScript 查詢校系，或直接查看下方的簡章來源。</p></noscript>
  <details class="fold cr-help"><summary>檢定、倍率和超篩怎麼看？</summary>
    <p>先核對檢定，再依倍率從大到小逐關篩選。相同倍率的單科加總比較，「＋」代表合計級分。數學 A 和 B 同列檢定時，任一科達標即可。</p>
    <p>最後一關同分且超出預計甄試人數，才可能依簡章逐項超額篩選。「簡章未列超篩比序」表示簡章明列為無。超篩科目或順序有變時，去年的分界不能直接套用。</p>
    <p>各項變動可能重疊。「易漏看」是超篩比序有變動、檢定和倍率未標示變動的系組。去年資料不完整時不比較倍率，分組調整時只連回歷年資料。</p>
  </details>{past}
  <p class="note cr-source">{year} 年分則依<a href="https://k12.nnkieh.tn.edu.tw/modules/tadnews/index.php?nsn=1383">南科實中升學資訊網</a>整理，部分校系的名額、檢定和倍率另與 <a href="https://university-tw.ldkrsi.men/caac/">University TW</a> 核對。超篩比序只有一份來源，請以正式簡章及更正公告為準。<a href="/data/">歷年資料與核對方法</a></p>
</div>"""
    return layout(ctx, path="/criteria/", title=title, page="criteria", active="/placement/", body=body,
                  desc=f"查詢 {year} 學年度申請入學第一階段各校系名額、檢定、倍率及同級分超額篩選比序，逐項對照 {base} 學年度變動。")


def placement_note(data):
    """落點分析的說明：是預估、怎麼分析、和常見做法哪裡不同。第一次進來會自己打開，之後按頁首的按鈕看。
    「常見做法」整理自各家公開說明，不點名。回測數字一律讀 backtest.json，不手寫。"""
    stages = json.loads(BACKTEST.read_text(encoding="utf-8"))["stages"]["全部"]
    ours, before = stages["D"], stages["A"]
    years, test = data["history"], data["backtest_years"]
    rows = (("看什麼", "近年的最低級分，或站上考生的選填與瀏覽", f"{years[0]}–{years[-1]} 年門檻，加上大考中心的全國累計人數"),
            ("給什麼", "星號、燈號或分區", "達標機率，以及每一關門檻可能的範圍"),
            ("準不準", "公開說明多半沒提", f'用過去年度驗證，<a href="#method" data-pl-note-more>結果公開</a>'))
    table = "".join(f'<tr><th scope="row">{a}</th><td>{b}</td><td>{c}</td></tr>' for a, b, c in rows)
    return f"""<dialog class="how" id="pl-note" aria-labelledby="pl-note-title">
  <div class="how-card">
    <h2 id="pl-note-title" tabindex="-1" autofocus>這裡的落點怎麼來的？</h2>
    <p class="how-warn">{icon("info", "ic ic-sm")}<span><b>這是預估落點，僅供參考。</b>請以 {data["year"]} 年實際的簡章、成績和甄選會公告為準。這裡只估第一階段的學測倍率，不含超篩、英聽、術科、APCS 和第二階段，也不保證錄取。</span></p>
    <h3>怎麼分析</h3>
    <ol>
      <li><b>先換成全國位置。</b>每年題目難易不同，所以用累計人數，把歷年門檻換成全國大約第幾名，再拿來比較。</li>
      <li><b>再看多年走勢。</b>近年的比重較高，並由統計模型依今年的名額、倍率變動和過去的起伏修正。</li>
      <li><b>最後給範圍和機率。</b>逐關估出門檻可能落在哪裡，再合併成每一關都達標的機率。</li>
    </ol>
    <h3>和常見的落點工具哪裡不同</h3>
    <table><thead><tr><td></td><th scope="col">常見做法</th><th scope="col">這裡</th></tr></thead><tbody>{table}</tbody></table>
    <p class="note">{test[0]}–{test[-1]} 年共 {ours["n"]:,} 個關卡，預測和實際門檻平均差 {ours["mae"]:.2f} 級分，直接照抄前一年是 {before["mae"]:.2f} 級分。標示「歷史資料少」的系組誤差更大。</p>
    <p class="note">各家做法不同，也有工具同樣使用累計人數。整理自各家公開說明，2026 年 12 月。</p>
  </div>
  <div class="how-go"><button class="btn btn-ink" type="button" data-pl-note-close>我知道了</button></div>
</dialog>"""


def placement_page(ctx, data):
    year, scale = data["year"], data["table_year"]
    title = f"{year} 學年度落點分析"
    switch = (f'<details class="fold"><summary>為什麼用 {scale} 年的級分？</summary><p>每年一個級分代表的位置不同，{year} 年級分不能直接套用。'
              f'{year} 年 2 月 25 日公布成績後，請等本站更新刻度。</p></details>' if scale != year else "")
    years = data["backtest_years"]
    period = f"{years[0]}–{years[-1]}" if len(years) > 1 else str(years[0])
    n = len(data["departments"])
    n_previous = sum("setting_year" in d for d in data["departments"].values())
    intervals = ("90% 以上", "70% 至未滿 90%", "40% 至未滿 70%", "15% 至未滿 40%", "未滿 15%")
    bands = "".join(
        f'<tr><th scope="row">{esc(b["name"])}</th><td>{interval}</td><td class="num">{b["passed"]:.2%}</td></tr>'
        for b, interval in zip(data["bands"], intervals))
    tabs = [("", "全部", "")] + [(str(i), b["name"], r) for i, (b, r) in enumerate(zip(data["bands"], intervals))]
    tabs += [("missing", "缺級分", "補上科目再算"), ("failed", "檢定未過", "")]
    band_tabs = "".join(
        f'<button type="button" data-pl-band="{key}" data-name="{esc(name)}" aria-pressed="{"false" if key else "true"}"'
        f'{f" title={chr(34)}{note}{chr(34)}" if note else ""}>{esc(name)}<b>—</b></button>' for key, name, note in tabs)
    listing = f"""<fieldset class="pl-tools" data-pl-tools disabled>
  <legend class="sr-only">篩選</legend>
  <div class="filter-row">
    <label class="filter-field grow">{icon("search","ic ic-sm")}<input type="search" data-pl-search placeholder="校名、科系、簡稱或代碼" aria-label="搜尋落點校系"></label>
    <button type="button" class="filter-toggle" data-pl-toggle aria-expanded="false" aria-controls="pl-more">條件</button>
    <div class="filter-more" id="pl-more">
      <label class="select-field"><span class="field-tag">學校</span><select data-pl-school aria-label="學校"><option value="">全部學校</option></select></label>
      <label class="select-field"><span class="field-tag">學群</span><select data-pl-group aria-label="學群"><option value="">全部學群</option></select></label>
      <label class="select-field" hidden><span class="field-tag">學類</span><select data-pl-major aria-label="學類"><option value="">全部學類</option></select></label>
    </div>
  </div>
  <div class="pl-bands" role="group" aria-label="依預測等級篩選" data-pl-bands hidden>{band_tabs}</div>
  <div class="pl-applied"><div class="chips" data-pl-chips hidden></div><button type="button" class="link-btn" data-pl-reset hidden>清除全部</button>
    <button type="button" class="pocket-tab" data-pl-pocket aria-pressed="false" hidden></button><a class="pn-jump" data-pl-plan hidden href="#plan">排六志願</a><button type="button" class="link-btn" data-pl-pocket-clear hidden>清空名單</button></div>
</fieldset>
<div class="list-bar"><div class="pl-status" data-pl-status role="status">正在載入落點資料…</div>
  <label class="quiet-select pl-sort"><select data-pl-sort aria-label="排序" disabled>
    <option value="high">機率高 → 低</option><option value="low">機率低 → 高</option>
    <option value="middle">最接近五成</option><option value="school">學校名稱</option><option value="code">校系代碼</option></select></label></div>
<div data-pl-results class="pl-results"></div>
<nav class="letters-pages" data-pl-pages aria-label="落點結果分頁" hidden>
  <button type="button" class="btn btn-ghost" data-pl-prev>上一頁</button>
  <label class="select-field"><select data-pl-page aria-label="落點結果頁碼"></select></label>
  <button type="button" class="btn btn-ghost" data-pl-next>下一頁</button>
</nav>"""
    sources = source_links(scale)
    links = "、".join(f'<a href="{esc(sources.get(kind, "https://www.ceec.edu.tw/"))}">{name}</a>'
                     for kind, name in (("single", "單科"), ("combo", "2 至 4 科組合")))
    position = f"""<div data-pl-standing></div>
<p class="note">{scale} 年大考中心累計人數：{links}。人數是報考這些科目的全國考生，扣掉全部缺考的人，不是申請某個校系的人。同級分名次相同，所以是一段範圍。</p>"""
    body = f"""
<header class="list-head pl-head">
  <h1>{title}</h1>
  {mode_switch(ctx, "placement")}
  <p class="lh-meta">估算第一階段達標機率，不是錄取機率。<b>目前以 {scale} 年級分表示。</b><a class="nowrap" href="#method">機率怎麼看</a>
    {f'<a class="nowrap" href="/criteria/">對照 {year} 年篩選標準與超篩比序</a>' if ctx.get("criteria_codes") else ""}</p>
  <p class="pl-warn">{icon("info", "ic ic-sm")}<span>預估落點僅供參考，<span class="nowrap">請以 {year} 年實際情況為準。</span></span><button type="button" class="link-btn" data-pl-note-open aria-haspopup="dialog">怎麼算的？和別家哪裡不同</button></p>
</header>
<div class="check-layout pl-layout is-loading">
  <div class="pl-focus" data-pl-focus role="group" aria-label="目前只看一個系組" hidden></div>
  <aside class="check-card" id="scores">{omr_scorecard(sub=f"{scale} 年刻度")}</aside>
  <section class="check-results" id="matches" aria-label="{year} 學年度校系落點">
    {folio("落點分析內容", [("odds", "校系落點", 0), ("standing", "科目組合位置", 0), ("plan", "六志願", 0)])}
    {folio_page("odds", listing, first=True)}
    {folio_page("standing", position)}
    {folio_page("plan", '<div data-plan><p class="note">正在整理口袋名單…</p></div>')}
    <noscript><p class="sheet">需啟用 JavaScript，才能在這台裝置計算落點。</p></noscript>
  </section>
</div>
<a class="live-bar" href="#matches" data-live-bar hidden></a>
<section class="pl-method" id="method" data-open-first>
  {q_head(0, "如何解讀落點", f"{n:,} 個系組，以 {period} 學年度回測")}
  <div class="sheet pl-guide">
    <details class="fold"><summary>先看檢定，再比倍率</summary>
      <p>數 A、數 B 同列檢定時，任一達標即可。倍率仍須採計指定科目。同一關列出多科時，將級分加總。英聽、術科、APCS 與其他資格請自行核對。</p>
      <p>門檻列出預測中位數和中間八成範圍。合併機率考量各關的相關性。最可能卡住的關卡是單關達標機率最低的一關。「資料少」表示同科目的歷史資料只有一年或更少，預測較不穩定。</p>
      <p>末關同分機率只估算你的級分剛好等於該關門檻的可能性。若同分使通過人數超出預計甄試人數，可能再比超篩。歷年超篩為學生回報，未計入預測。</p>
    </details>
    <details class="fold"><summary>相同預測等級，過去有多少人達標？</summary>
      <table><thead><tr><th>等級</th><th>合併機率</th><th class="num">回測過關率</th></tr></thead><tbody>{bands}</tbody></table>
      <p>回測依大考中心分布模擬 {data["students"]:,} 人次，選取接近前一年末關門檻、歷年資料可比的案例，以當年實際倍率門檻核對。未計入檢定、超篩及二階，結果不代表今年的個人錄取機率。</p>
    </details>
    <details class="fold"><summary>全國名次怎麼換算？</summary>
      <p>大考中心公布每一科和 2 至 4 科組合的各級分人數。從最高分往下累加，就知道你的級分排在第幾名到第幾名。校系各關採計的組合都有官方人數，沒有自行估算。</p>
      <p>預測門檻也用同一張表換成名次，方便比較差多少人。其他年的級分取累計人數相同的位置，各年報考人數不同，只能約略對照。</p>
    </details>
    {switch}
  </div>
  <p class="note pl-source">{data["setting_year"]} 年名額與倍率由 <a href="https://university-tw.ldkrsi.men/caac/">University TW</a> 整理，另有 {n_previous} 個系組沿用前一年設定。級分分布來自<a href="https://www.ceec.edu.tw/">大考中心</a>。歷年資料可能有缺漏，請以正式招生簡章為準。<a href="/data/">歷年回報核對方式</a></p>
</section>
{placement_note(data)}"""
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
  <p class="lh-meta">和當年公布的門檻逐關比，不代表今年的結果，也不是錄取機率。</p>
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
      <label class="toggle"><input type="checkbox" data-f-confirmed><span>只看已複核倍率</span></label>
      </div>
    </div>
    <div class="list-bar" data-strip-legend hidden><span data-tab-hint role="status"></span>
      <label class="quiet-select"><select data-f-sort aria-label="排序">
        <option value="margin-asc">離門檻最近</option><option value="margin-desc">差距最大</option><option value="ps">平均高 → 低</option><option value="name">名稱</option></select></label></div>
    <div class="result-list" data-results><p class="empty-state">載入校系門檻中…</p></div>
    <button type="button" class="btn btn-ghost btn-block" data-more hidden>顯示更多</button>
    <p class="note">先比對可換算的學測檢定與倍率。末關同分時，僅接續比對順序已核對且至少三筆一致的超篩回報。英聽、術科、APCS 等資格請另行核對。</p>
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
  <img src="/static/img/logo.svg" width="96" height="96" alt="">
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


# ── 站長的話 ────────────────────────────────────────────────────
def letter():
    return [" ".join(part.split()) for part in LETTER.read_text(encoding="utf-8").split("\n\n") if part.strip()]


def letter_line():
    """首頁最下面的一行入口，全文放在自己的頁面。"""
    return (f'<a class="home-letter" href="/letter/"><img src="/static/img/logo.svg" width="40" height="40" alt="">'
            f'<span><b>站長寫給考生的話</b><small>{esc(letter()[0])}</small></span>{icon("arrow", "ic ic-sm")}</a>')


def letter_page(ctx):
    hello, *parts, sign = letter()
    text = "".join(f"<p>{esc(part)}</p>" for part in parts)
    body = f"""
<article class="note-paper">
  <header>
    <div><span class="lh-kind">給考生</span><h1>站長寫給考生的話</h1></div>
    <img src="/static/img/logo.svg" width="60" height="60" alt="">
  </header>
  <div class="note-lines"><p class="note-hello">{esc(hello)}</p>{text}<p class="note-sign">{esc(sign)}</p></div>
</article>
<nav class="note-next" aria-label="接著看"><a href="/advice/">學長姐的話</a><a href="/intro/#majors">各系在學什麼</a></nav>
"""
    return layout(ctx, path="/letter/", title="站長寫給考生的話", page="letter", body=body,
                  desc="第一屆新課綱考生、AdmitTraceTW 站長寫給準備申請入學的學弟妹。")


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
        reports = model.get("audit", {}).get(year, {}).get("accepted", sum(y["n_reports"] for y in annual))
        counts = (ratio, sum(y.get("over") is True for y in annual), over, reports)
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
<p class="note">配對指能確認當年校系，實際比對指可核對分數或有無超篩。「另有分則」是其中取得當年同分比序資料的筆數。原始回報分為納入、僅重述倍率、待查與排除四類。納入包括未達公開筆數的有效回報。同一列明列多個系組結果時，全站只計一筆，各系組分別計一次。部分個人成績經核對後可計入筆數，不據此推估門檻或補分。僅重述倍率只計與甄選會同科同值的項目。排除包含推測、僅列區間、無法辨識組別或缺少必要資料等情形，不代表填報有誤。留言另計。</p>"""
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
  <p>超篩順序依當年校系分則核對。部分 112 至 114 學年度的比序取自桃園儒林學群表，校系頁會附上來源與比序代號。整理表可能有誤，請以該年正式簡章為準。超篩級分來自學生回報。</p>
  <p>學生透過歷年問卷自行回報分數與篩選結果。學群依校系名稱歸類，僅協助查找。</p>
  <p>{badge("web")} 問卷沒有的級分，另外從 Dcard 和 Threads 公開文章與留言逐篇查找，附上原文連結。本站只記下校系、學年度、科目與級分，不記發文者帳號。</p>
  <p><a href="/advice/">學長姐的話</a>收錄問卷中給後輩的留言，去識別後刊登原句或節錄。若填表人在留言中更正分組或補充分數，會併回同一筆問卷覆核，不重複計票。無法確認校系的留言只收在留言頁。</p>
</div></section>
<section>{q_head(3, "哪些回報會顯示")}<div class="sheet"><ol>
  <li>依學年度、校名與系組配對，再核對各關科目、最低級分與有無超篩。科目不同時不能直接比較總分。</li>
  <li>超篩說法若低於同組合可行下限，或該年沒有超篩，便不列為門檻。低於倍率門檻的未通過回報，可以是合理的個人成績。</li>
  <li>筆數按符合條件的問卷列計算，無法確認每列都來自不同人。文字一樣會列入複核，確認重填或撤回才排除。矛盾數字須另查來源，可信度不代表錄取機率。</li>
  <li>{badge("single")} 只有一筆，缺乏其他回報佐證。{badge("double")} 兩筆說法相同。兩者都須符合當年倍率、檢定與超篩比序，僅供參考，不納入試算。</li>
  <li>{badge("confirmed")} 至少 {MIN_N} 筆一致且已核對比序，試算按順序逐項比對，遇到缺項就停下。{badge("reported")} 至少 {MIN_N} 筆一致、比序未確認，僅供查閱。</li>
  <li>{badge("web")} 文章要看得出學年度與系組，並符合當年倍率、檢定與超篩比序。和問卷數字不同，或文章之間說法不一時不顯示。這類級分不計入問卷筆數，也不納入試算。</li>
  <li>個人成績另外彙整，通過者最低或未過者最高都不能當成超篩門檻。未達公開筆數的分布不顯示。</li>
</ol></div></section>
<section>{q_head(4, "試算與限制")}<div class="sheet">
  <p>先比較可換算的學測檢定，再按倍率順序比較。國、英同列一關時，取國文與英文級分總和。最後一關同分時，才比較已核對順序的超篩回報。</p>
  <p>英聽、術科、APCS 和其他資格需自行確認。舊年度代碼可能不同，請先選學年度。歷年回報可能有偏差或缺漏，不適合推估錄取機率。</p>
  <p>歷年對照只比較同校同名系組的相鄰年度。同一關科目調換書寫次序不算變更。倍率採計及超篩比序分別比較，超篩是否發生另依當年甄選會標記。各年分數高低或五標對應級分浮動，不視為改變採計規則。</p>
</div></section>
<section>{q_head(5, "下載與引用", hid="license")}<div class="sheet">
  <p><a class="btn btn-ghost" href="/static/download/thresholds.csv" download>{icon("download", "ic ic-sm")}下載門檻彙整 CSV</a></p>
  <p>本站彙整資料暫採<a href="{LICENSE_URL}" rel="license">創用 CC 姓名標示－非商業性 4.0</a>。非商業分享時，請標註 AdmitTraceTW、附上資料來源與授權連結，並註明是否修改。若要收費提供或販售，請先取得權利人授權。</p>
  <p>這項授權只適用於本站享有權利的部分。原始公告及站外文章請參閱各來源的使用規定。本站不提供逐筆原始回報。</p>
  <p>依<a href="https://law.moj.gov.tw/LawClass/LawAll.aspx?PCode=J0070017">《著作權法》</a>第 7 條，資料的選擇與編排具有創作性時，受編輯著作保護。上述授權條件不限制你使用個別門檻級分等客觀事實，也不影響第 65 條規定的合理使用。</p>
  <p>若構成侵權，權利人可依第 84 條要求停止侵害。因故意或過失侵害著作財產權者，依第 88 條負損害賠償責任。</p>
</div></section>
{program_directory(model)}
</div>
"""
    return layout(ctx, path="/data/", title="資料來源與方法", desc="AdmitTraceTW 的資料來源、核對方法、已知限制與下載。",
                  body=body, active="/data/")


REPORT_OFFLINE = """  <p>本站沒有廣告，不販售個人資料。<a href="/submit/">超篩回報</a>僅在瀏覽器核對與下載，不會自動送出。檔案包含學年度、系組代碼、比序、科目、超篩門檻、來源聲明、同意狀態、格式版本與單次隨機回報編號。編號只供辨識同一份檔案，與帳號或裝置無關。使用共用裝置時請刪除下載的檔案。</p>"""


BOARD_KEPT = """    <div><dt>留言紀錄</dt><dd>記住哪幾則留言是你寫的、你對哪幾則按過同感，這樣才能自己刪除，也不會重複按。</dd><dd><b>清除</b>到<a href="/board/">留言板</a>清單底部按「清除紀錄」。清除後就不能自己刪除之前的留言。</dd></div>
"""


def online_privacy():
    """線上收件的說明。收件端 worker/ 的實際做法有變動時，這裡要一起改。"""
    return f"""
<section>{q_head(2, "線上送出的回報")}<div class="sheet" id="online">
  <p>在<a href="/submit/">填寫頁</a>按下「送出」後，只有你核對過的那一筆會傳給本站，約一分鐘內公開在<a href="/live/">即時回報</a>，不經人工審核。其他人可以檢舉，再由站長或管理員決定保留或移除。</p>
  <dl class="keep-list">
    <div><dt>收了什麼</dt><dd>學年度、系組代碼、比序、科目、超篩最低級分、收件日期，以及一組隨機的回報編號。檢舉只記錄對象、選的原因和日期。</dd><dd><b>不存</b>姓名、准考證號碼、你的級分、IP 位址或任何自由填寫的文字。</dd></div>
    <div><dt>保存多久</dt><dd>線上的回報與檢舉最多保留 {KEEP_DAYS} 天，到期自動刪除。資料庫服務的還原備份最多再留 30 天。</dd><dd><b>整理</b>回報會下載到站長的電腦，核對後併入歷年資料，內容和你送出的相同。</dd></div>
    <div><dt>檢舉附的截圖</dt><dd>選填。你可以先塗黑個人資料，圖片在你的裝置上縮小並重新編碼，拍攝時間、地點和塗黑前的內容都不會傳出來。</dd><dd><b>用途</b>只有站長和獲准處理檢舉的管理員看得到，不會公開。決定保留或移除後就刪除，還沒處理的最多留 {IMAGE_DAYS} 天。</dd></div>
    <div><dt>怎麼刪除</dt><dd>寄信到 <a href="mailto:{CONTACT}">{CONTACT}</a>，附上送出後顯示的回報編號。</dd><dd><b>注意</b>沒有編號就無法分辨哪一筆是你的。</dd></div>
    <div><dt>防止灌票</dt><dd>同一個網路短時間送出太多次會暫停。判斷用的代號由 IP 單向換算，無法還原，每小時更換，不寫進資料庫。</dd><dd><b>每天上限</b>同一個網路最多 200 筆回報、30 次檢舉，一個人才不會用完大家的額度。</dd><dd><b>重複</b>同一個網路一天內對同一系組只算一筆，對同一項也只算一次檢舉。計算次數和判斷重複的代號同樣無法還原，和回報分開存放，隔天清晨刪除。</dd><dd><b>驗證</b>按下「送出」後會載入 Cloudflare Turnstile，確認送出的是真人。</dd></div>
  </dl>
  <p>Turnstile 由 Cloudflare 提供，會讀取瀏覽器與連線資訊來分辨機器人，做法見 <a href="https://www.cloudflare.com/turnstile-privacy-policy/" target="_blank" rel="noopener noreferrer">Turnstile 隱私說明</a>。只有在填寫頁、檢舉頁或留言板按下「送出」時才會載入，選擇下載就不會。</p>
  <p>公開的只有校系、科目、級分、筆數和有沒有人檢舉，不列回報編號與日期。改用下載時，檔案內容和送出的相同，請自行保管，使用共用裝置時請刪除。</p>
</div></section>"""


def board_privacy():
    """留言板的說明。worker/src/board.js 與 migrations/0003_board.sql 有變動時一起改。"""
    return f"""
<section>{q_head(3, "留言板")}<div class="sheet" id="board">
  <p>在<a href="/board/">留言板</a>寫的內容送出後馬上公開，任何人都看得到，不必登入，也不會顯示是誰寫的。請不要寫出自己或別人的姓名、准考證號碼和聯絡方式。</p>
  <dl class="keep-list">
    <div><dt>收了什麼</dt><dd>留言內容、分類、日期、同感人數、檢舉原因和處理結果，以及一組刪除金鑰的雜湊。</dd><dd><b>不存</b>姓名、暱稱、IP 位址和幾點幾分。網址、信箱、電話和像證號的長數字會直接退回。</dd></div>
    <div><dt>保存多久</dt><dd>整串 {BOARD_DAYS} 天沒有新的回覆或處理，就自動刪除。被隱藏的留言 {HIDDEN_DAYS} 天後刪除。</dd></div>
    <div><dt>怎麼刪除</dt><dd>用留言的那台裝置打開那一則，按「刪除」。底下已經有回覆時，你的內容會清空，別人的回覆會留著。</dd><dd><b>換了裝置</b>寄信到 <a href="mailto:{CONTACT}">{CONTACT}</a>，附上留言頁的網址。</dd></div>
    <div><dt>檢舉</dt><dd>兩個不同網路檢舉露出個資，或三個不同網路檢舉其他原因，就先隱藏，再由站長或管理員決定。</dd></div>
    <div><dt>管理員</dt><dd>站長邀請的管理員可以回覆和隱藏留言，每則回覆都會標出暱稱和身分，考生不必註冊。每個動作都有紀錄，保存一年。</dd><dd><b>登入</b>只有管理員登入後台時會用到一個必要的 cookie，最多 12 小時。考生的瀏覽器不會有。</dd>
    <dd>站長使用通行金鑰。管理員也能設定個人密碼，瀏覽器在裝置上換算後才送出，網站只保存驗證資料。移除管理員時會刪除密碼驗證資料。網頁邀請限用一次，24 小時後失效。</dd>
    <dd>選擇記住暱稱時，這台裝置的瀏覽器會保存暱稱。可在登入頁移除或清除本站的瀏覽器資料。本站不會把密碼或啟用碼寫入瀏覽器的本機儲存空間。</dd></div>
    <div><dt>防止洗版</dt><dd>全站每分鐘最多 10 則新留言。同一個網路每分鐘最多 5 則、一天最多 30 則，檢舉一天最多 20 次，對同一則留言只算一次同感和一次檢舉。判斷用的代號由 IP 單向換算，無法還原，和留言分開存放，隔天清晨刪除。</dd></div>
  </dl>
</div></section>"""


def privacy_page(ctx):
    online = bool(ctx.get("sitekey"))
    body = f"""
{doc_head("隱私", "隱私說明", "本站公開校系彙整資料與匿名留言。你在答案卡劃記的級分只留在自己的瀏覽器。")}
<div class="prose">
<section>{q_head(1, "歷年回報")}<div class="sheet">
  <p>歷年問卷的級分與篩選結果以校系為單位彙整，不公開個別考生的成績紀錄。通過與未通過的分布各須至少 {MIN_N} 筆才會顯示。</p>
  <p><a href="/advice/">學長姐的話</a>保留去識別後的原句或節錄，移除姓名、聯絡資訊與個人級分。留言可依學年度及校系查閱，不會連結到填寫者的分數或原始問卷列號。</p>
{"  <p>本站沒有廣告，不販售個人資料。</p>" if online else REPORT_OFFLINE}
</div></section>{online_privacy() + board_privacy() if online else ""}
<section>{q_head(4 if online else 2, "留在這台裝置的內容")}<div class="sheet">
  <p>劃卡試算與落點分析共用同一份級分，計算都在你的瀏覽器裡完成。級分不會上傳，也不會出現在網址裡，分享網址時對方看不到你的級分。</p>
  <dl class="keep-list">
    <div><dt>學測級分</dt><dd>各頁共用，不必重填。</dd><dd><b>清除</b>到<a href="/check/">劃卡試算</a>或任何一張答案卡按「清除」。</dd></div>
    <div><dt>口袋名單</dt><dd>記住你在校系頁和落點分析收藏的系組。</dd><dd><b>清除</b>打開<a href="/placement/?list=pocket">口袋名單</a>，按「清空名單」。留在當頁可復原，重新整理後即無法復原。</dd></div>
    <div><dt>六志願</dt><dd>這台裝置只記住挑選的校系代碼與順序。匯出的志願表含一階預估，請妥善保管。</dd><dd><b>清除</b>在<a href="/placement/#plan">六志願</a>逐一移出。清空口袋名單會同步移出有落點的志願，僅有二階分則的志願會保留。已下載的檔案請另行刪除。</dd></div>
    <div><dt>最近看過的校系</dt><dd>搜尋時快速回到看過的系。</dd><dd><b>清除</b>點開搜尋框，按「清除紀錄」。</dd></div>
{BOARD_KEPT if online else ""}    <div><dt>深淺色</dt><dd>記住你選的淺色或深色。</dd><dd><b>清除</b>右上角的配色改回「自動」。</dd></div>
    <div><dt>看過落點說明</dt><dd>記住你看過落點分析的說明，下次不再自動跳出。</dd><dd><b>清除</b>清除瀏覽器的網站資料。</dd></div>
    <div><dt>篩選條件與捲動位置</dt><dd>按上一頁時回到原來的地方。</dd><dd><b>清除</b>關閉分頁就會消失。</dd></div>
  </dl>
  <p>學校、學群、排序等篩選條件會寫在網址上，方便重新整理與分享。輸入的搜尋文字不會。校系頁的「分享」只給頁面網址和學年度，放榜提醒的行事曆檔只有公開的日期。使用共用裝置時，請記得離開前清除級分與名單。</p>
  <p>本站沒有廣告或第三方追蹤工具，{"除了填寫頁、檢舉頁和留言板的真人驗證，" if online else "也"}不載入其他網站的內容。</p>
  <h3 id="visits">造訪次數怎麼算？</h3>
  <p>頁尾從計數啟用當天起累計造訪次數。臺灣時間每天零點換日。同一分頁在 30 分鐘內換頁或重新整理合計一次，開新分頁或換日可能另計。這是造訪次數，無法用來判斷有多少位不同考生。</p>
  <p>分頁暫存計數和時間，關閉分頁即可清除。本站的計數資料庫只存日期、今日次數和累計次數，不記錄 IP、個別瀏覽紀錄或訪客識別碼。計數請求不帶級分、搜尋內容或收藏。Cloudflare 會處理連線所需的網路資訊。</p>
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


def countdown():
    """還沒放榜時打開填寫頁會跳出的倒數。時間一到，同一個視窗換成可以填寫。"""
    units = "".join(f'<div><p data-count="{key}"><i>0</i><i>0</i></p><small>{label}</small></div>'
                    for key, label in (("day", "天"), ("hour", "時"), ("minute", "分"), ("second", "秒")))
    return f"""<dialog class="until" id="sub-count" aria-labelledby="sub-count-title" aria-describedby="sub-count-text">
  <div class="until-card">
    <p class="until-tag">{YEAR} 學年度申請入學</p>
    <h2 id="sub-count-title" tabindex="-1" autofocus><span class="slip-wait">距離第一階段放榜還有</span><span class="slip-now">放榜了，可以填寫了</span></h2>
    <div class="until-cells slip-wait" role="timer" aria-live="off">{units}</div>
    <p id="sub-count-text"><span class="slip-wait"><b>{OPENS.year} 年 {OPENS_DAY}（{OPENS_WEEK}）上午 {OPENS.hour} 點</b><br>現在還不能填寫，放榜後再回到這一頁。</span><span class="slip-now">請先準備好你的第一階段篩選結果，再照備註填寫。</span></p>
    <div class="until-go">
      <button class="btn btn-ink" type="button" data-count-close><span class="slip-wait">知道了，先看怎麼填</span><span class="slip-now">開始填寫</span></button>
      <a class="slip-cal slip-wait" href="{REMINDER}" download>{icon("calendar", "ic ic-sm")}加到行事曆</a>
    </div>
  </div>
</dialog>"""


def submit_page(ctx):
    enabled = YEAR in ctx.get("submit_years", [])
    sitekey = ctx.get("sitekey", "") if enabled else ""
    intro, paper = "填完會在你的裝置產生待審檔，尚未開放線上收件。", "檔案"
    after, consent = "只會留待人工審核", "同意經人工審核後匿名彙整"
    human, actions = "", '<button class="btn btn-ink btn-block" id="sub-save" type="button" disabled>下載回報檔</button>'
    if sitekey:
        intro, paper = '核對後按「送出」，約一分鐘內會出現在<a href="/live/">即時回報</a>。送不出去時可以改為下載。', "回報"
        after, consent = "只比對官方公布的最低級分，有人檢舉時再由站長或管理員核對", "同意匿名公開在即時回報"
        actions = """<button class="btn btn-ink btn-block" id="sub-send" type="button" disabled>送出回報</button>
              <button class="btn btn-ghost btn-block" id="sub-save" type="button" disabled>改為下載</button>"""
        human = f'<div id="sub-human" data-sitekey="{esc(sitekey)}"></div>'
    options = "".join(f'<option disabled value="{y}">{y} 學年度 · 已截止</option>' for y in range(115,110,-1))
    subjects = "".join(f'<label><input type="checkbox" value="{s}">{s}</label>' for s in ("國","英","數A","數B","自","社"))
    title = "填寫超篩回報"
    lede = "先打開你的第一階段篩選結果。只填備註中明列的超篩門檻，不用提供個人成績、姓名或截圖。"
    body = f"""
<div class="sub-wrap">
  {doc_head("申請入學", title, lede)}
  <div class="sub-mode">
    <p class="slip-date slip-wait"><small>開放填寫</small><b>{OPENS.month}/{OPENS.day}</b><small>上午 {OPENS.hour} 點</small></p>
    <p class="slip-date slip-now">{icon("report")}</p>
    <div>
      <strong id="sub-state" role="status">{YEAR} 學年度 · 尚未開放</strong>
      <p class="slip-wait">依<a href="{SCHEDULE}" target="_blank" rel="noopener noreferrer">一階放榜時程</a>，<time id="sub-opens" datetime="{OPENS.isoformat()}">{OPENS.year} 年 {OPENS_TEXT}（臺灣時間）</time>開放。111～115 學年度已截止。</p>
      <p class="slip-wait sub-left" hidden>距離放榜還有 <b data-count-line></b></p>
      <p class="slip-now">已經找到備註，可以<a href="#sub-start">直接填寫</a>。111～115 學年度已截止。</p>
      <p class="slip-wait"><a class="slip-cal" href="{REMINDER}" download>{icon("calendar", "ic ic-sm")}把開放時間加到行事曆</a></p>
    </div>
  </div>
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
        <ol class="sub-steps" id="sub-steps" aria-label="填寫進度">
          <li aria-current="step"><i>1</i>看備註</li><li><i>2</i>選系組</li><li><i>3</i>填級分</li><li><i>4</i>核對</li>
        </ol>
        <p class="note top">{intro}</p>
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
          <p class="note">請以當年個人結果為準。正式官表與分則核對完成前，{paper}{after}。</p>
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
            <div id="sub-actions">
              <label><input id="sub-agree" type="checkbox">我已核對本人一般名額的結果備註，{consent}。</label>
              {actions}
            </div>
            <p id="sub-done" role="status" tabindex="-1"></p>{human}
          </div>
        </div>
        <noscript>請啟用 JavaScript 才能核對級分。</noscript>
        <p class="note">請勿填寫推測值、轉述或外加名額結果。重複填寫不會增加可信度。<a href="/privacy/">隱私說明</a></p>
      </div>
    </section>
  </div>
</div>
{countdown() if enabled else ""}"""
    return layout(ctx, path="/submit/", title=title, desc=lede, body=body, page="submit", active="/submit/")


def report_page(ctx):
    body = f"""
{doc_head("聯絡", "聯絡與勘誤", "發現校系資料有誤，或想提出網站建議，歡迎寫信給 Niansia。")}
<div class="prose">
<section>{q_head(1, "回報資料問題")}<div class="sheet">
{'  <p>想要新功能，或有想公開討論的事，可以寫在<a href="/board/">留言板</a>，不必留信箱。</p>' if ctx.get("sitekey") else ""}
  <p>請附上頁面連結、學年度、校名與系組、需要更正的項目。若有公開的校系分則或公告，也請附上連結。</p>
  <p>{CONTACT_BUTTON}</p>
  {CONTACT_TEXT}
  <p class="note">寄信時對方會看見寄件地址。請勿寄送身分證字號、准考證號碼、登入資料或未遮蔽個資的截圖。超篩填寫請先看<a href="/submit/">備註範例與開放時間</a>。</p>
</div></section>
<section>{q_head(2, "參與專案")}<div class="sheet">
  <p>網站的程式和公開資料放在 GitHub 的 <a href="{REPO}">AdmitTraceTW</a>，歡迎<a href="{REPO}/issues/new/choose">提出 Issue</a> 或<a href="{REPO}/pulls">提交 Pull Request</a>。所有變更由 Niansia 最後確認。</p>
  <p>若這個專案對你有幫助，歡迎到 GitHub 按一顆 ★ Star。沒有 GitHub 帳號也沒關係，直接寫信給我就好。</p>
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
