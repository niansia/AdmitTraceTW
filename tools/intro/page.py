"""校系介紹：把資格限制、學類介紹、學長姐分享和連結配到每個校系，並產生 HTML。

資料都在 data/intro/，改內容不用動程式：
    groups.json   特殊組別的資格、綁約與修課方式（依系名比對）
    majors.tsv    131 個學類的「在學什麼」與「先知道的事」，本站自己寫
    voices.json   公開討論的改寫與原文連結，分學類、校系、學校三層
    collego.csv   校系屬於哪個學類；ioh.csv 是講座連結（由 fetch.py 產生）
"""
from __future__ import annotations

import csv
import json
import re
from collections import Counter, defaultdict
from difflib import SequenceMatcher
from functools import cached_property, lru_cache
from html import escape
from urllib.parse import quote

from common import DATA
from placement.panel import base_name, identity

FOLDER = DATA / "intro"
BROCHURE_YEAR = 116
BROCHURE = "https://www.cac.edu.tw/mobile_apply116/coLqrys_appLyk_cK84rTs6/html/116_{}.htm"
COLLEGO = "https://collego.edu.tw/Highschool/DepartmentIntro?dept_id={}"
COLLEGO_MAJOR = "https://collego.edu.tw/Highschool/MajorIntro?current_major_id={}"

# 對照表沒有的系名（停招、改名、學院名）依序用關鍵字歸類；歸不出來就不顯示學類。
FALLBACK = [
    ("華語文教", "華語文教育學類"), ("應用中|應用中國|華文|^文學", "中國語文學類"), ("中國戲劇|表演藝術|戲劇", "表演藝術學類"),
    ("電影", "廣電電影學類"), ("動畫|遊戲|特效|動漫|多媒體應用|新媒體設計|媒體設計|資訊模擬", "媒體設計學類"),
    ("翻譯|應用英語", "英語文學類"), ("俄國|德國", "歐語文學類"), ("東方語文|東南亞語言", "東方語文學類"),
    ("統計|大數據|資料科學|商業分析", "數據統計學類"), ("資訊科學|資訊工程|智慧網路|行動商務", "資訊工程學類"),
    ("資訊經營|商業自動化", "資訊管理學類"), ("圖文傳播|資訊傳播|運動資訊傳播", "資訊傳播學類"),
    ("電腦與通訊", "通訊工程學類"), ("電機資訊", "電機資訊學類"), ("奈米|紡織", "材料工程學類"), ("化工", "化學工程學類"),
    ("能源", "工程跨學類學類"), ("物理暨化學.*化學", "化學學類"), ("物理", "物理學類"), ("^數學", "數學學類"), ("地質", "地球科學學類"),
    ("建築", "建築學類"), ("都市規劃|城市發展", "都市計畫學類"), ("土地管理", "土地資產學類"), ("創意整合|創新設計", "藝術設計學類"),
    ("醫學系", "醫學學類"), ("牙醫", "牙醫學類"), ("藥學系", "藥學學類"), ("運動醫學|運醫", "運動保健學類"), ("護理", "護理學類"),
    ("醫療資訊與管理|健康管理", "醫務管理學類"), ("醫藥科學|精準醫學|生命科學", "生命科學學類"),
    ("園藝", "園藝學類"), ("生物農業", "農藝學類"),
    ("諮商|咨商", "輔導諮商學類"), ("史學", "歷史學類"), ("哲學", "哲學學類"), ("人類發展與家庭", "兒童家庭學類"),
    ("公民教育", "社科教育學類"), ("公共事務|公共政策", "行政管理學類"), ("勞動", "勞工關係學類"),
    ("稅務", "會計學類"), ("產業經濟|經濟與金融", "經濟學類"), ("財務|金融", "財務金融學類"), ("行銷", "行銷經營學類"),
    ("國際企業|國際商務|國際事務與企業|國際服務產業|東南亞智慧商務", "國際企業學類"), ("工業管理", "工業管理學類"),
    ("企業管理", "企業管理學類"), ("運動科技與休閒|休閒", "休閒管理學類"), ("餐旅|廚藝", "餐旅管理學類"), ("觀光|航空事業", "觀光事業學類"),
    ("光電工程", "光電工程學類"), ("學習科學", "數位學習學類"),
]

# 去掉分組後的系名會誤導的，先在這裡指定。
OVERRIDE = [
    ("工程學院學士班", "工程跨學類學類"), ("尖端材料", "材料工程學類"), ("化工與材料工程學系.*材料工程組", "材料工程學類"),
    ("東方語文學系中文組", "中國語文學類"), ("東方語文學系日文組", "日語文學類"), ("寰宇外語", "外語跨學類學類"),
    ("資訊傳播工程", "資訊工程學類"), ("^事業經營學系", "企業管理學類"), ("主修[:：]企業管理", "企業管理學類"), ("會計與資訊管理國際學士班", "會計學類"),
    ("^管理學院學士班$", "管理跨學類學類"),
]

# Dcard 文章編號會隨時間遞增。界線由標題寫明年份的文章推估，頁面標成「約」。
YEAR_FROM_ID = ((260_800_000, 2026), (257_600_000, 2025), (254_600_000, 2024), (241_300_000, 2023),
                (238_300_000, 2022), (235_200_000, 2021), (232_700_000, 2020))


def esc(s):
    return escape(str(s), quote=True)


def major_title(major):
    """「工程跨學類學類」唸起來卡，頁面上寫成「工程跨領域學類」。"""
    return major.replace("跨學類學類", "跨領域學類")


def post_year(pid):
    return next((y for start, y in YEAR_FROM_ID if pid >= start), 2019)


def _csv(name, delimiter=","):
    with open(FOLDER / name, encoding="utf-8-sig", newline="") as f:
        return list(csv.DictReader(f, delimiter=delimiter))


def _inner(name):
    """「薪火招生(醫學系)」→「醫學系」；括號內不是單一科系時回傳空字串。"""
    m = re.search(r"[（(]([^()（）、與暨類]*(?:系|學程))(?:公費生?)?[)）]", name)
    return m[1] if m else ""


class Intro:
    def __init__(self):
        self.config = json.loads((FOLDER / "groups.json").read_text(encoding="utf-8"))
        self.groups = self.config["groups"]
        self.voices = json.loads((FOLDER / "voices.json").read_text(encoding="utf-8"))
        self.majors = {r["major"]: r for r in _csv("majors.tsv", "\t")}
        self.major_id, self.exact, self.dept_page = {}, {}, {}
        self.in_school, self.anywhere = defaultdict(list), defaultdict(Counter)
        for r in _csv("collego.csv"):
            code, base = r["dept_id"][:3], identity(base_name(r["text"]))
            self.major_id[r["major"]] = r["major_id"]
            self.exact[code, identity(r["text"])] = r["major"]
            self.dept_page[code, identity(r["text"])] = r["dept_id"]
            self.in_school[code, base].append((identity(r["text"]), r["major"]))
            self.anywhere[base][r["major"]] += 1
        self.talks = defaultdict(list)
        for r in _csv("ioh.csv"):
            if r["degree"] == "學士":
                self.talks[r["school_code"], identity(base_name(r["department"]))].append(r["url"])
        with open(DATA / f"placement/settings_{BROCHURE_YEAR}.csv", encoding="utf-8-sig", newline="") as f:
            self.brochure = {(r["school_code"], identity(r["name"])): r["code"] for r in csv.DictReader(f)}

    # ── 配對 ────────────────────────────────────────────────
    def tags(self, school, name):
        """這個系組的特殊條件，依 groups.json 的順序。綁定校名的組別優先於通用規則。"""
        out = []
        for g in self.groups:
            if g.get("school", school) != school or not re.search(g["match"], name):
                continue
            if g["id"] == "teacher-gov" and any(x["id"] == "doctor-gov" for x in out):
                continue
            out.append(g)
        order = list(self.config["kinds"])
        return sorted(out, key=lambda g: order.index(g["kind"]))

    def is_cross(self, name):
        """先錄取到組、再依志願分到各系的聯合招生。"""
        return not _inner(name) and any(re.search(p, name) for p in self.config["cross"])

    def related(self, school, name):
        """跨系招生實際會分到的系，或改名前的系名。只收有官方名單或公告可查的。"""
        return next((r for r in self.config["related"] if r["school"] == school and re.search(r["match"], name)), None)

    def major(self, school, name):
        if self.is_cross(name):
            return None
        name = _inner(name) if any(re.search(p, name) for p in self.config["cross"]) or "晨光" in name else name
        base = identity(base_name(name))
        if (school, identity(name)) in self.exact:
            return self.exact[school, identity(name)]
        fixed = next((m for pattern, m in OVERRIDE if re.search(pattern, name)), None)
        if fixed:
            return fixed
        if (school, base) in self.in_school:   # 同系多個分組時，挑名稱最像的那一組
            return max(self.in_school[school, base], key=lambda x: SequenceMatcher(None, x[0], identity(name)).ratio())[1]
        if base in self.anywhere:
            return self.anywhere[base].most_common(1)[0][0]
        return next((m for pattern, m in FALLBACK if re.search(pattern, name)), None)

    def dept_voices(self, school, name):
        return [v for v in self.voices["depts"] if v["school"] == school and re.search(v["name"], name)]

    def school_voices(self, school):
        return [v for v in self.voices["schools"] if v["school"] == school]

    @cached_property
    def by_major(self):
        return {m: v for v in self.voices["majors"] for m in v["to"]}

    def find(self, school, name):
        major = self.major(school, name)
        key = (school, identity(name))
        base = identity(base_name(_inner(name) or name))
        return {
            "tags": self.tags(school, name), "major": major, "cross": self.is_cross(name),
            "dept": self.dept_voices(school, name), "school": self.school_voices(school),
            "same": self.by_major.get(major), "talks": self.talks.get((school, base), []),
            "collego": self.dept_page.get(key), "brochure": self.brochure.get(key),
        }

    def short_tags(self, school, name):
        """清單用的短標籤，同一種只列一次；修課方式不列。"""
        kinds = dict.fromkeys(g["kind"] for g in self.tags(school, name))
        return [self.config["kinds"][k][0] for k in kinds if k != "style"]

    # ── HTML ────────────────────────────────────────────────
    def kind_mark(self, kind):
        return f'<b class="kind k-{kind}">{esc(self.config["kinds"][kind][0])}</b>'

    def group_block(self, g, heading="h3", with_id=False):
        points = "".join(f"<li>{esc(p)}</li>" for p in g["points"])
        see = "、".join(f'<a href="{esc(u)}" rel="noopener">{esc(t)}</a>' for t, u in g["see"])
        see = f'<p class="note">依據：{see}</p>' if see else ""
        hid = f' id="group-{g["id"]}"' if with_id else ""
        voice = voice_block("過來人怎麼說", [g["voice"]]) if g.get("voice") else ""
        return (f'<div class="limit-block"{hid}><{heading}>{self.kind_mark(g["kind"])}{esc(g["title"])}</{heading}>'
                f'<p class="limit-lead">{esc(g["lead"])}</p><ul>{points}</ul>{voice}{see}</div>')

    def notice(self, d, link=True):
        """答案卡表頭：有特殊條件的系組先提醒。頁面自己有介紹分頁時，不必再放一次入口（link=False）。"""
        tags = [g for g in self.tags(d["school_code"], d["name"]) if g["kind"] != "style"]
        alert = "".join(f'<a class="limit-note" href="#intro">{self.kind_mark(g["kind"])}<span>{esc(g["lead"])}</span></a>'
                        for g in tags)
        return alert + ('<a class="intro-link" href="#intro"><span>在學什麼、學長姐怎麼說</span><b>看校系介紹</b></a>' if link else "")

    def section(self, d, head):
        """校系頁的介紹區塊。head 是 pages.q_head 產生的標題。"""
        x = self.find(d["school_code"], d["name"])
        parts = [self.group_block(g) for g in x["tags"]]
        if x["major"]:
            m = self.majors[x["major"]]
            parts.append(f'<div class="intro-text"><h3>在學什麼 <a class="major-link" href="/m/{self.major_id[x["major"]]}/">'
                         f'{esc(major_title(x["major"]))}</a></h3><p>{esc(m["learn"])}</p>'
                         f'<h3>先知道的事</h3><p>{esc(m["real"])}</p></div>')
        elif x["cross"]:
            covers = ""
            if r := self.related(d["school_code"], d["name"]):
                title, url = r["see"]
                covers = (f'<p>{esc(r["label"])}：{"、".join(map(esc, r["depts"]))}。</p>'
                          f'<p class="note">依據：<a href="{esc(url)}" rel="noopener">{esc(title)}</a></p>')
            parts.append('<div class="intro-text"><h3>在學什麼</h3><p>這是好幾個系一起招生的組別：先錄取到這一組，再依你填的志願分到各系，'
                         f'讀的內容看最後分到哪一系。可以選哪些系寫在簡章分則裡，每年會變。</p>{covers}</div>')
        voices = "".join((
            voice_block("這個系的學長姐", x["dept"]),
            voice_block("讀同一個學類的人", [x["same"]] if x["same"] else [], open_=not x["dept"]),
            voice_block("這間學校的人", x["school"], open_=not x["dept"] and not x["same"]),
        ))
        if voices:
            voices += ('<p class="note">以上由本站依公開討論的搜尋摘要改寫，是個人經驗，沒有逐一查證，也不代表整個系。'
                       '年份依文章編號推估。點連結看原文和其他人的回應。</p>')
        own = [(y, len(v["advice"])) for y, v in own_comments(d)]
        if own:
            links = "、".join(f'<a href="?year={y}#advice-{y}">{y} 年 {n} 則</a>' for y, n in own)
            voices += f'<p class="own-voice">本站問卷也收到這個系的留言：{links}</p>'
        if voices:
            parts.append(f'<div class="voices"><h3>學長姐怎麼說</h3>{voices}</div>')
        if not x["dept"]:
            parts.append('<p class="aside-note">還沒找到專門談這個系的公開分享。上面是同學類的一般情況，各校會有差異。</p>'
                         if x["same"] else '<p class="aside-note">還沒找到學長姐公開談這個系，先看學校的正式介紹。</p>')
        parts.append(self.links(d, x))
        return f'<section class="dsec intro">{head}<div class="sheet">{"".join(parts)}</div></section>'

    def links(self, d, x):
        rows = []
        if x["brochure"]:
            rows.append((BROCHURE.format(x["brochure"]), f"{BROCHURE_YEAR} 學年度簡章分則", "資格、名額、書審項目，以這份為準"))
        for i, url in enumerate(x["talks"][:3], 1):
            rows.append((url, f"IOH 學長姐講座{f' {i}' if len(x['talks']) > 1 else ''}", "影片，聽這個系的人自己說"))
        if x["collego"]:
            rows.append((COLLEGO.format(x["collego"]), "ColleGo! 的系所介紹", "學校提供的正式版本"))
        elif x["major"]:
            rows.append((COLLEGO_MAJOR.format(self.major_id[x["major"]]), "ColleGo! 的學類介紹", "官方整理的正式版本"))
        q = quote(f'{d["school"]} {base_name(d["name"])}')
        rows.append((f"https://www.dcard.tw/search?query={q}", "在 Dcard 搜尋這個系", "找更新、更多人的說法"))
        items = "".join(f'<li><a href="{esc(u)}" rel="noopener"><b>{esc(t)}</b><span>{esc(s)}</span></a></li>' for u, t, s in rows)
        return f'<h3>繼續看</h3><ul class="more-links">{items}</ul>'


def own_comments(d):
    return [(y, v) for y, v in sorted(d["years"].items(), reverse=True) if v.get("advice")]


@lru_cache(maxsize=1)
def load():
    return Intro()


def voice_block(title, items, open_=True):
    if not items:
        return ""
    say = "".join(f"<li>{esc(s)}</li>" for v in items for s in v["say"])
    seen = {}
    for v in items:
        for board, pid, text in v["see"]:
            seen.setdefault(pid, (board, text))
    links = "".join(f'<li><a href="https://www.dcard.tw/f/{esc(b)}/p/{pid}" rel="noopener">{esc(t)}</a>'
                    f'<small>Dcard · 約 {post_year(pid)} 年</small></li>' for pid, (b, t) in seen.items())
    return (f'<details class="voice"{" open" if open_ else ""}><summary>{esc(title)}</summary>'
            f'<ul class="voice-say">{say}</ul><p class="voice-from">原討論</p><ul class="voice-see">{links}</ul></details>')
