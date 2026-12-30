"""校系介紹的索引頁：/intro/（特殊組別與學類總覽）、/m/<學類>/、以及給前端用的 intro.json。"""
from __future__ import annotations

import csv
from collections import defaultdict

import pages
from common import DATA
from intro.page import BROCHURE_YEAR, COLLEGO_MAJOR, esc, load, major_title, voice_block
from placement.panel import identity


def _by_major(model, intro):
    out = defaultdict(list)
    for d in model["depts"].values():
        major = intro.major(d["school_code"], d["name"])
        if major:
            out[major].append(d)
    return out


def index_page(ctx, model):
    intro = load()
    count = defaultdict(int)
    latest = max(model["years"])
    for d in model["depts"].values():
        if max(d["years"]) == latest:
            for g in intro.tags(d["school_code"], d["name"]):
                count[g["id"]] += 1
    kinds = []
    for kind, (label, meaning) in intro.config["kinds"].items():
        groups = [g for g in intro.groups if g["kind"] == kind]
        items = "".join(
            f'<details class="group-item" id="group-{g["id"]}"><summary>{esc(g["title"])}'
            + (f'<small>{count[g["id"]]} 個系組</small>' if count[g["id"]] else "")
            + f'</summary>{intro.group_block(g, "h4")}</details>' for g in groups)
        kinds.append(f'<div class="kind-row"><h3>{intro.kind_mark(kind)}</h3><p>{esc(meaning)}</p></div>{items}')
    by_major = _by_major(model, intro)
    majors = "".join(
        f'<a class="idx" href="/m/{intro.major_id[m]}/">{esc(major_title(m).removesuffix("學類"))}<span class="count">{len(by_major[m])}</span></a>'
        for m in intro.majors if by_major.get(m))
    tabs = pages.folio("校系介紹", [("groups", "特殊組別", len(intro.groups)), ("majors", "在學什麼", majors.count("<a "))])
    groups_page = pages.folio_page("groups", f"""<h2 class="sr-only">系名後面那串字是什麼意思</h2>
  <div class="sheet group-list">{"".join(kinds)}</div>
  <p class="note">系組數是 {latest} 學年度。條件整理自各校公告與法規，每年都可能改。報名前請以 {BROCHURE_YEAR} 學年度簡章的校系分則為準。</p>""", first=True)
    majors_page = pages.folio_page("majors", f"""<h2 class="sr-only">依學類看介紹</h2>
  <div class="idx-grid">{majors}</div>
  <p class="note">數字是收錄的校系數。</p>""")
    body = f"""
<header class="list-head">
  <h1>校系介紹</h1>
  <p class="lh-meta">有資格限制或綁約的組別，以及每個學類在學什麼。</p>
</header>
{tabs}
{groups_page}
{majors_page}
<details class="fold home-more"><summary>這些內容怎麼來的</summary>
  <div class="prose">
    <p>「在學什麼」和「先知道的事」由本站自己寫。學類的分法參考 ColleGo!。</p>
    <p>「學長姐怎麼說」依 Dcard 公開討論的搜尋摘要改寫，每一則都附原文連結，不放發文者和老師的名字。這是少數人的經驗，抱怨的人通常比滿意的人更愛發文，請多看幾篇。</p>
    <p>Threads、PTT 和 Reddit 不允許程式讀取，所以沒有收錄。看到寫錯、過時，或你就是那個系的學生，歡迎<a href="/report/">告訴我們</a>。</p>
  </div>
</details>"""
    return pages.layout(ctx, path="/intro/", title="校系介紹：資格限制、在學什麼、學長姐怎麼說",
                        desc="青年儲蓄帳戶組、公費生、弱勢招生等組別的資格與綁約，131 個學類在學什麼，以及學長姐的真實分享。",
                        body=body, page="intro", active="/intro/")


def major_page(ctx, major, depts, model):
    intro = load()
    m, voice = intro.majors[major], intro.by_major.get(major)
    said = voice_block("讀這個學類的人", [voice]) if voice else '<p class="aside-note">還沒整理到這個學類的公開分享。</p>'
    note = ('<p class="note">依公開討論的搜尋摘要改寫，是個人經驗，沒有逐一查證。年份依文章編號推估。</p>' if voice else "")
    depts = sorted(depts, key=lambda d: -d["n_reports"])
    about = pages.folio_page("about", f"""<h2 class="sr-only">這個學類在學什麼</h2>
  <div class="sheet"><div class="intro-text"><h3>在學什麼</h3><p>{esc(m["learn"])}</p><h3>先知道的事</h3><p>{esc(m["real"])}</p></div>
  <div class="voices"><h3>學長姐怎麼說</h3>{said}{note}</div>
  <h3>繼續看</h3><ul class="more-links"><li><a href="{COLLEGO_MAJOR.format(intro.major_id[major])}" rel="noopener"><b>ColleGo! 的學類介紹</b><span>官方整理的正式版本</span></a></li></ul></div>""", first=True, cls="intro")
    listing = pages.folio_page("depts", '<h2 class="sr-only">開這個學類的校系</h2>' + pages.dept_table(depts, model["years"], show_school=True))
    body = f"""
<nav class="crumbs" aria-label="路徑"><a href="/">首頁</a><span>／</span><a href="/intro/#majors">校系介紹</a></nav>
{pages.list_head(major_title(major), len(depts), sum(d["n_reports"] for d in depts))}
{pages.placement_list_link(ctx, "major", intro.major_id[major], "本學類")}
{pages.folio(major_title(major), [("about", "介紹", 0), ("depts", "校系", len(depts))])}
{about}
{listing}"""
    return pages.layout(ctx, path=f"/m/{intro.major_id[major]}/", title=f"{major_title(major)}：在學什麼、學長姐怎麼說",
                        desc=f"{major_title(major)}在學什麼、選之前先知道的事、學長姐的分享，以及 {len(depts)} 個校系的篩選門檻。",
                        body=body, page="group", active="/intro/")


def data(model):
    """落點分析等前端頁面用：校系頁網址 → 標籤與學類；new 是最近一年官表沒有同名系組、因此沒有校系頁可連的 116 系組。

    k：標籤 [種類代號, 短名稱]；d／new：{代碼: [學類代號, [標籤索引…]]}
    related：new 裡跨系招生或改名的系組可以看哪些校系頁，{代碼: [說明, [[系名, 校系頁網址], …]]}
    """
    intro = load()
    ids = {g["id"]: i for i, g in enumerate(intro.groups)}

    def row(school, name):
        major = intro.major(school, name)
        return [int(intro.major_id[major]) if major else 0, [ids[g["id"]] for g in intro.tags(school, name)]]

    latest = max(model["years"])
    known = {(d["school_code"], identity(d["name"])): slug for slug, d in model["depts"].items() if latest in d["years"]}
    new, related = {}, {}
    with open(DATA / f"placement/settings_{BROCHURE_YEAR}.csv", encoding="utf-8-sig", newline="") as f:
        for r in csv.DictReader(f):
            if (r["school_code"], identity(r["name"])) not in known:
                new[r["code"]] = row(r["school_code"], r["name"])
                if found := intro.related(r["school_code"], r["name"]):
                    links = [[n, known.get((r["school_code"], identity(n)))] for n in found["depts"]]
                    related[r["code"]] = [found["label"], [x for x in links if x[1]]]
    return {"kinds": {k: v[0] for k, v in intro.config["kinds"].items()},
            "tags": [[g["kind"], g["title"], g["lead"]] for g in intro.groups],
            "majors": {v: major_title(k) for k, v in intro.major_id.items()},
            "d": {slug: row(d["school_code"], d["name"]) for slug, d in model["depts"].items()}, "new": new, "related": related}


def build(ctx, model, write, dump_json, dist):
    """由 build.py 呼叫，回傳新增的網址。"""
    write(dist / "intro/index.html", index_page(ctx, model))
    out = data(model)
    listed = sum(len(r["depts"]) for r in load().config["related"])
    linked = sum(len(depts) for _, depts in out["related"].values())
    if listed != linked:   # 系名改了或簡章換年度，名單要跟著更新，不能悄悄少連結
        raise SystemExit(f"groups.json 的 related 列了 {listed} 個系，只有 {linked} 個找得到校系頁")
    dump_json(dist / "static/data/intro.json", out)
    urls = ["/intro/"]
    for major, depts in _by_major(model, load()).items():
        mid = load().major_id[major]
        write(dist / f"m/{mid}/index.html", major_page(ctx, major, depts, model))
        urls.append(f"/m/{mid}/")
    return urls
