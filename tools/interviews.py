"""面試題庫。以校名、系名核對校系，建站不抓外部資料。"""
from __future__ import annotations

import hashlib
import json
import re
from collections import defaultdict
from urllib.parse import quote

from common import DATA, GROUP_SLUG
from pages import SCHOOL_SHORT, esc, fmt_int, icon, layout, short_name

ROOT = "/interviews/"
SCOPE = {"exact": "校系題目", "base": "本系共用", "archive": "原名紀錄",
         "common": "跨校練習", "mock": "模擬題"}
SCHOOL_KINDS = {"面試", "筆試", "術科", "參考題"}
# 原始工作表校名留白，整本改列跨校練習。保留先前分享的網址，避免誤指校系。
MOVED_TO_PRACTICE = {
    "99ef2eb9b2dd": "數學推理與自然現象",
    "282a370085a3": "數學推理與自然現象",
    "5a24a04c822f": "土木系",
    "82f3101a4f5e": "資訊科技與應用",
    "ec88bb4e2c42": "化學工程系",
}
ABBR = {"國際企業": "國企", "資訊管理": "資管", "財務金融": "財金", "職能治療": "職治",
        "呼吸治療": "呼治", "化學工程": "化工", "公共衛生": "公衛", "外國語文": "外文",
        "中國語文": "中文", "經濟": "經濟", "國際經營與貿易": "國貿", "口腔衛生": "口衛",
        "醫學檢驗": "醫技", "光電工程": "光電", "動力機械": "動機", "物理治療": "物治",
        "化工與材料": "化材", "化學工程與材料": "化材", "化學工程及材料": "化材"}


def validate(book):
    school, dept, group, scope = (book[k] for k in ("school", "department", "group", "scope"))
    if (set(book) != {"school", "department", "group", "scope", "sets"}
            or scope not in SCOPE or bool(school) != (scope in ("exact", "base", "archive"))
            or not dept or not book["sets"] or group and group not in GROUP_SLUG):
        raise ValueError(f"題本分類不符：{school} {dept}")
    allowed = SCHOOL_KINDS if school else {SCOPE[scope]}
    seen = set()
    for block in book["sets"]:
        year, kind = block["year"], block["kind"]
        if (set(block) != {"year", "kind", "questions"} or kind not in allowed
                or type(year) is not int or year and (not 80 <= year <= 150 or not school)
                or not isinstance(block["questions"], list) or not block["questions"]):
            raise ValueError(f"題型或年度不符：{school} {dept}")
        for q in block["questions"]:
            if (not isinstance(q, str) or not q.strip() or (kind, q) in seen
                    or re.search(r"https?://|www\.|@|\d{8}|[\x00-\x1f\ufffd]|提供者", q, re.I)):
                raise ValueError(f"題幹重複、空白或需檢查個資：{school} {dept}")
            seen.add((kind, q))


def ungrouped(name):
    """只取完整系名。例：政治學系公共行政組 → 政治學系。"""
    match = re.match(r"^(.{2,}?系)(?:[（(]|[^系]*(?:組|班|類|校區))", name)
    return match[1] if match and not match[1].endswith("不分系") else ""


def history_links(path, exact):
    """逐一指定核對過的完整系組，不推測簡稱，也不自動涵蓋以後新增的分組。"""
    links = {}
    for old_school, old_name, school, names in json.loads(path.read_text(encoding="utf-8")):
        key = old_school, old_name
        if (key in links or not isinstance(names, list) or not names
                or len(set(names)) != len(names)
                or any(len(exact.get((school, name), [])) != 1 for name in names)):
            raise ValueError(f"歷屆題本對應有誤：{old_school} {old_name}")
        links[key] = [exact[school, name][0] for name in names]
    return links


def dept_entry(book, extra):
    scope = book["scope"]
    label = {"exact": "本系面試題庫", "base": "本系共用題庫", "archive": "本系歷屆題目",
             "mock": "學群面試模擬題" if book["group"] else "通用面試模擬題"}[scope]
    kinds = {s["kind"] for s in book["sets"]}
    if scope in ("exact", "base") and kinds <= {"筆試", "術科", "參考題"}:
        label = ("本系共用" if scope == "base" else "本系") + "、".join(sorted(kinds))
        if "參考題" not in kinds:
            label += "題目"
    if scope == "archive":
        label = f'<span>{label}<small>{esc(book["school"])} · {esc(book["department"])}</small></span>'
    entry = (f'<a class="interview-link" href="{book["path"]}">{icon("talk", "ic ic-sm")}'
             f'{label}<small>{book["count"]} 題</small>{icon("arrow","ic ic-sm")}</a>')
    if extra:
        rows = "".join(f'<a href="{b["path"]}"><span>{esc(b["school"])} · {esc(b["department"])}</span>'
                       f'<small>{b["count"]} 題</small></a>' for b in extra)
        entry += (f'<details class="interview-more"><summary>其他歷屆題本（{len(extra)} 份）</summary>'
                  f'{rows}</details>')
    return entry


def prepare(depts, source=DATA / "interviews/bank.jsonl", history=None):
    exact, bases = defaultdict(list), defaultdict(list)
    for d in depts.values():
        exact[d["school"], d["name"]].append(d)
        if base := ungrouped(d["name"]):
            bases[d["school"], base].append(d)
    books, direct, shared, practice = {}, {}, {}, {}
    if history is None and source == DATA / "interviews/bank.jsonl":
        history = source.with_name("history.json")
    reviewed = history_links(history, exact) if history else {}
    historical = defaultdict(list)
    for line in source.read_text(encoding="utf-8").splitlines():
        book = json.loads(line)
        validate(book)
        school, dept, scope = book["school"], book["department"], book["scope"]
        key = school, dept
        matches = (exact[key] if scope == "exact" else bases[key] if scope == "base"
                   else reviewed.pop(key, []) if scope == "archive" else [])
        if scope == "exact" and len(matches) != 1 or scope == "base" and not matches:
            raise ValueError(f"題庫無法確認對應校系：{school} {dept}")
        # 以名稱決定網址。不同年份的校系代碼可能已經換系。
        slug = hashlib.sha256(f"{school}\n{dept}".encode()).hexdigest()[:12]
        if scope == "mock":
            slug = "practice-" + GROUP_SLUG.get(book["group"], "all")
            practice[book["group"]] = book
        if slug in books:
            raise ValueError(f"題本重複：{school} {dept}")
        books[slug] = book
        book.update(path=f"{ROOT}{slug}/", matches=matches,
                    count=sum(len(s["questions"]) for s in book["sets"]))
        for d in matches:
            if scope == "archive":
                historical[d["code"]].append(book)
            else:
                (direct if scope == "exact" else shared)[d["code"]] = book
    if reviewed:
        raise ValueError(f"找不到對應的原名題本：{next(iter(reviewed))}")
    if practice.keys() != set(GROUP_SLUG) | {""}:
        raise ValueError("通用或學群模擬題有缺漏")
    entries = {}
    for code, d in depts.items():
        other = sorted(historical[code], key=lambda b: -b["count"])
        book = direct.get(code) or shared.get(code)
        if not book:
            book = other.pop(0) if other else practice.get(d["group"], practice[""])
        entries[code] = dept_entry(book, other)
    return list(books.values()), entries, practice, shared


def options(values):
    return "".join(f'<option value="{esc(value)}">{esc(label)}</option>' for value, label in values)


def crumb():
    return '<nav class="crumbs" aria-label="路徑"><a href="/">首頁</a><span>／</span><a href="/interviews/">面試題庫</a></nav>'


def book_row(b):
    school = b["school"]
    caption = school or "跨校練習"
    kinds = list(dict.fromkeys(s["kind"] for s in b["sets"]))
    year = max(s["year"] for s in b["sets"])
    tag = SCOPE[b["scope"]] if b["scope"] != "exact" else ""
    related = {}
    if b["scope"] == "archive" and b["matches"]:
        tag = "歷屆題本"
        target = b["matches"][0]["school"]
        short = SCHOOL_SHORT.get(target, target.removeprefix("國立").removesuffix("大學"))
        related = {"school": target, "short": short, "names": [d["name"] for d in b["matches"]],
                   "groups": sorted({d["group"] for d in b["matches"] if d["group"]})}
    if school:
        tag = " · ".join(filter(None, (tag, "、".join(kinds), f"{year} 年" if year else "")))
    aliases = [short for full, short in ABBR.items() if b["department"].startswith(full)]
    counts = {k: sum(len(s["questions"]) for s in b["sets"] if s["kind"] == k) for k in kinds}
    return dict(s=caption, d=b["department"], g=b["group"], scope=b["scope"], url=b["path"], aliases=aliases,
                n=b["count"], tag=tag, short=short_name({"school": school, "name": b["department"]}),
                abbr=SCHOOL_SHORT.get(school, ""), year=year, counts=counts, **({"related": related} if related else {}))


def index(ctx, books):
    rows = sorted((book_row(b) for b in books), key=lambda r: (-r["n"], -r["year"], r["s"], r["d"]))
    schools = sorted({b["school"] for b in books if b["school"]} |
                     {r["related"]["school"] for r in rows if "related" in r})
    total = sum(r["n"] for r in rows if r["scope"] not in ("common", "mock"))
    data = json.dumps(rows, ensure_ascii=False, separators=(",", ":")).replace("<", "\\u003c")
    body = f"""
<div class="iv-index">
  <div class="iv-title"><h1>面試題庫</h1>
    <p data-lead>共 {fmt_int(total)} 題校系紀錄，選一本開始練習。</p>
  </div>
  <section class="omr iv-filter" aria-label="找題本">
    <div class="iv-switch" role="group" aria-label="題庫分類">
      <button type="button" data-set="school" aria-pressed="true">校系題目</button>
      <button type="button" data-set="practice" aria-pressed="false">跨校與模擬題</button>
    </div>
    <label class="iv-find">{icon("search","ic ic-sm")}<input type="search" data-find autocomplete="off" aria-label="搜尋題本" placeholder="試試「台大國企」或「物治」"></label>
    <div class="iv-fields">
      <select data-school aria-label="學校"><option value="">全部學校</option>{options((s,s) for s in schools)}</select>
      <select data-group aria-label="學群"><option value="">全部學群</option>{options((g,g+"學群") for g in GROUP_SLUG)}</select>
      <select data-kind aria-label="題型"></select>
    </div>
  </section>
  <div class="list-bar"><span role="status" data-total></span>
    <label class="quiet-select"><select data-order aria-label="排序"><option value="">題數多到少</option><option value="recent">年份新到舊</option><option value="school">依校名排列</option></select></label>
  </div>
  <div class="sheet flush iv-list" data-list></div>
  <div class="sheet empty-state" hidden data-empty><p>沒有符合的題本。可以放寬條件，或改練學群模擬題。</p><button type="button" class="btn btn-ghost" data-clear>清除條件</button></div>
  <nav class="iv-pager" aria-label="題本翻頁">
    <button class="btn btn-ghost" data-prev>上一頁</button><span data-page-no></span><button class="btn btn-ghost" data-next>下一頁</button>
  </nav>
  <details class="fold iv-help"><summary>校系名稱、年份和題數怎麼看？</summary>
    <p>「本系共用」是未標分組的紀錄。「歷屆題本」沿用當時的校系名或簡稱，可用對應的站內校系查找。「原名紀錄」尚無法確認對應的系組。</p>
    <p>無法確認學年的題目列為「歷屆題目」，仍可逐題練習。</p>
    <p>清單標出可確認的最近年份。相同題型的重複題幹在同一本內只列一次，優先保留能確認的較新年份。不同校系問過相同問題時各自保留。</p>
    <p>校系題數包含面試、筆試、術科和參考題。跨校練習與本站自編的模擬題另外列出。歷年題意經整理，當年的時事和甄試方式可能已改變，請以當年度簡章為準。</p>
  </details>
  <noscript>請啟用 JavaScript 篩選題本，或從校系頁直接開啟該系的題目。</noscript>
  <script type="application/json" id="iv-index">{data}</script>
</div>"""
    return layout(ctx, path=ROOT, title="面試題庫", desc="依學校、學群和題型查找校系面試、筆試與參考題，或選擇跨校與模擬題逐題練習。",
                  body=body, active=ROOT, page="interviews")


def detail(ctx, b, practice, shared):
    scope, g, school, name = (b[k] for k in ("scope", "group", "school", "department"))
    subtitle = {"exact": "依過往題意整理，實際甄試方式請以當年簡章為準。",
                "base": "紀錄未標明組別，僅供同系各組練習。",
                "archive": "保留原校系名或簡稱，尚未對應本站系組。校名或招生方式可能已改變。",
                "common": "跨校整理的練習題，未指定學校。",
                "mock": "本站自編練習，與各校歷屆試題分開收錄。"}[scope]
    kinds = list(dict.fromkeys(s["kind"] for s in b["sets"]))
    years = sorted({s["year"] for s in b["sets"]}, reverse=True)
    def year_label(y):
        return f"{y} 學年" if y else "歷屆題目"

    groups = []
    for s in b["sets"]:
        label = s["kind"] + (" · " + year_label(s["year"]) if school else "")
        qs = "".join(f'<li>{esc(q)}</li>' for q in s["questions"])
        groups.append(f'<details class="fold" data-block data-label-text="{label}" data-kind="{s["kind"]}" data-year="{s["year"]}"'
                      f'{" open" if len(b["sets"]) == 1 else ""}><summary>{label} · {len(s["questions"])} 題</summary><ol>{qs}</ol></details>')
    filters = ""
    if len(kinds) > 1:
        filters += f'<select data-kind aria-label="選擇題型"><option value="">全部題型</option>{options((k,k) for k in kinds)}</select>'
    if len(years) > 1:
        filters += f'<select data-year aria-label="選擇學年"><option value="">全部年份</option>{options((y,year_label(y)) for y in years)}</select>'
    links = []
    related = ""
    badge = SCOPE[scope]
    if scope == "archive" and b["matches"]:
        badge = "歷屆題本"
        subtitle = "保留原紀錄的校系名稱。歷年分組與甄試方式可能不同，請以當年度簡章為準。"
        targets = "".join(f'<a href="/d/{esc(d["code"])}/">{esc(d["name"])}</a>' for d in b["matches"])
        heading = esc(b["matches"][0]["school"]) + " · 對應校系"
        related = (f'<details class="iv-related fold"{" open" if len(b["matches"]) == 1 else ""}>'
                   f'<summary>{heading}（{len(b["matches"])}）</summary>'
                   f'<nav class="next-links" aria-label="對應校系">{targets}</nav></details>')
    if len(b["matches"]) == 1 and scope == "exact":
        code = b["matches"][0]["code"]
        links.append((f"/d/{code}/", "查看校系資料"))
        if code in shared:
            links.append((shared[code]["path"], "本系共用題庫"))
    if school:
        links.append((ROOT + "?school=" + quote(school), "同校其他題本"))
    if scope != "mock":
        links.append((practice.get(g, practice[""])["path"], (g or "通用") + "模擬題"))
    elif g:
        links.append((ROOT + "?group=" + quote(g), "這個學群的校系題目"))
    if g:
        links.append((ROOT + "?set=practice&group=" + quote(g) + "&kind=" + quote("跨校練習"), "同學群跨校練習"))
    links.append((ROOT + "?set=practice", "所有練習題本"))
    nav = "".join(f'<a href="{esc(url)}">{esc(title)}</a>' for url, title in links)
    label = school or SCOPE[scope]
    body = f"""
<div class="iv-book">{crumb()}
  <div class="iv-title">
    <p class="iv-school">{esc(label)}{(" · " + badge) if school and scope!="exact" else ""}</p>
    <h1>{esc(name)}</h1><p>{subtitle}</p>
  </div>
  {related}
  <div class="iv-tools" hidden>{filters}<button type="button" class="btn btn-ghost" data-shuffle>隨機抽題</button></div>
  <section class="omr iv-card" aria-label="逐題練習" hidden>
    <div aria-live="polite" aria-atomic="true">
      <div class="iv-line"><span data-label></span><span data-position></span></div>
      <p data-question></p>
    </div>
    <progress max="{b["count"]}" value="1" aria-label="目前題次"></progress>
    <div class="iv-turn"><button type="button" class="btn btn-ghost" data-prev>上一題</button>
      <button type="button" class="btn btn-ink" data-next>下一題 {icon("arrow", "ic ic-sm")}</button></div>
  </section>
  <div class="iv-outline sheet">
    <h2>題目一覽 <small data-count>共 {b["count"]} 題</small></h2>
    {"".join(groups)}
  </div>
  <nav class="next-links" aria-label="接著看">{nav}</nav>
</div>"""
    return layout(ctx, path=b["path"], title=f"{label} {name}｜面試題庫",
                  desc=f'{label} {name}，共 {b["count"]} 題，包含{"、".join(kinds)}。{subtitle}',
                  body=body, active=ROOT, page="interviews")


def build(ctx, bank, write, dist):
    books, _, practice, shared = bank
    write(dist / "interviews/index.html", index(ctx, books))
    for b in books:
        write(dist / b["path"].strip("/") / "index.html", detail(ctx, b, practice, shared))
    common = {b["department"]: b["path"] for b in books if b["scope"] == "common"}
    paths = {b["path"] for b in books}
    for slug, topic in MOVED_TO_PRACTICE.items():
        path = f"{ROOT}{slug}/"
        if path in paths:
            continue
        notice = "原紀錄沒有標明學校，題目已移到跨校練習。"
        body = (f'<section class="sheet">{crumb()}<h1>題目已移至跨校練習</h1><p>{notice}</p>'
                f'<a class="btn btn-ink" href="{common[topic]}">練習「{esc(topic)}」</a></section>')
        write(dist / path.strip("/") / "index.html", layout(ctx, path=path, title="跨校練習", desc=notice,
                                                         body=body, index=False, active=ROOT))
    return [ROOT] + [b["path"] for b in books]
