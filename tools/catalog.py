"""從當年度甄選會表與已遮蔽的彙整資料產生校系頁。"""

from __future__ import annotations

import json
import re
import unicodedata
from collections import defaultdict

from audit import PUBLIC, fingerprint
from changes import annotate_years, programs
from common import DATA, GROUP_SLUG, MIN_N, SUBJECTS, read_csv, sort_subjects
from second_pass import check_text
from standards import (
    benchmark,
    ceec_url,
    check_screening,
    combos,
    complete,
    get_orders,
    limits,
    multipliers,
    possible,
    report_key,
    rules,
    source_url,
    supplements,
    usable,
)

# 只用做主題導覽，不代表官方學群。跨領域系名取第一個匹配類別。
TOPICS = [
    (
        "醫藥衛生",
        "醫|藥|護理|牙體|呼吸治療|物理治療|職能治療|聽力|聽語|語言治療|營養|公共衛生|助產|健康照護|高齡照顧|視光",
    ),
    (
        "資訊",
        "資訊工程|資訊管理|資訊科學|電腦科學|資安|資訊安全|人工智慧|數據科學|軟體工程|智慧運算|數位學習|資通訊",
    ),
    ("建築與設計", "建築|景觀|室內設計|工業設計|都市計畫|創意設計|服裝設計|視覺傳達|設計學系"),
    ("大眾傳播", "傳播|新聞|廣播|廣告|公共關係|數位媒體|媒體傳達"),
    ("生物資源", "森林|農業|農藝|園藝|動物科學|植物病|昆蟲|漁業|水產|食品|畜產|植醫|生物產業|木材"),
    ("工程", "工程|電機|電子|光電|半導體|機械|材料|通訊|工學院|能源|航太|機電|電信|電資|電腦與通訊"),
    ("生命科學", "生命科學|生物|生化|生技|基因|微生物|分子科學"),
    ("地球與環境", "地球|地理|地質|大氣|海洋|自然資源|環境|防災|氣候"),
    ("數理化", "數學|物理|化學|光子|理學院|科學教育"),
    ("社會與心理", "社會|心理|諮商|輔導|人類學|客家|社工|民族|族群"),
    ("法政", "法律|政治|外交|行政|財經法|學士財法|公法|司法|法學|國際事務|國際關係|公共事務"),
    ("遊憩與運動", "體育|運動|休閒|觀光|旅遊|餐旅|旅館|遊憩"),
    ("藝術", "藝術|音樂|美術|戲劇|舞蹈|雕塑|電影|劇場|動畫|表演"),
    ("教育", "教育|師資|幼兒|幼保|兒童"),
    ("財經", "財務|財經|金融|會計|經濟|財政|統計|保險|銀行|國際貿易|財稅"),
    ("管理", "管理|企業|經營|國際商|工商|行銷|企管|商學|商業|物流|人力資源|國際企業|資管"),
    (
        "外語",
        "外國|外語|英語|英文|日本|日語|法國|德國|西班牙|俄國|韓國|歐洲|阿拉伯|翻譯|語文學系英|應用英|應用日",
    ),
    ("文史哲", "中文|中國文學|中國語文|國文|文學|歷史|史學|哲學|宗教|華語|臺灣語|台灣語|語言學|人文"),
]


def topic(name):
    return next((g for g, pattern in TOPICS if re.search(pattern, name)), "")


def identity(s):
    return re.sub(r"\s+", "", unicodedata.normalize("NFKC", s)).replace("台", "臺").replace("専", "專")


def _variable(tied, key):
    low, high = limits(tied, key)
    return low < high


def _check_bounds(bounds, n_self, order, tied, claims):
    """同分界限是本人結果，兩側各需足夠樣本，不能與已知門檻相反。"""
    if not isinstance(bounds, dict) or bounds.keys() != {"subj", "ordered", "pass_min", "fail_max", "n"}:
        raise ValueError("同分範圍含缺漏或非公開欄位")
    key = frozenset(bounds["subj"])
    lo, hi = bounds["fail_max"], bounds["pass_min"]
    values = [v for v in (lo, hi) if v is not None]
    if (
        not key
        or not key <= set(SUBJECTS)
        or bounds["subj"] != sort_subjects(key)
        or not values
        or type(bounds["n"]) is not int
        or not MIN_N * len(values) <= bounds["n"] <= n_self
        or any(type(v) is not int or not possible(tied, [(key, v)]) for v in values)
        or (len(values) == 2 and lo > hi)
        or bounds["ordered"] is not bool(order)
    ):
        raise ValueError("同分範圍未達公開條件")
    if order is not None:
        # 例如末關數 A 固定 12 級，超篩第一項也是數 A 時，應看下一項。
        first = next((s for s in order if _variable(tied, s)), None)
        if key != first:
            raise ValueError("同分範圍非首個可區分的比序")
    cutoff = claims.get(key)
    if cutoff is not None and ((lo is not None and lo > cutoff) or (hi is not None and hi < cutoff)):
        raise ValueError("同分範圍與超篩回報矛盾")


def _distribution(dist, subjects, n_self, options):
    if (
        not isinstance(dist, dict)
        or dist.keys() - {"pass", "fail", "subj", "n"}
        or dist.get("subj") != subjects
        or type(dist.get("n")) is not int
        or not MIN_N <= dist["n"] <= n_self
    ):
        raise ValueError("個人成績分布與採計科目或樣本數不符")
    dist = dist.copy()
    total = 0
    key = frozenset(subjects)
    for field in ("pass", "fail"):
        counts = dist.setdefault(field, {})
        if not isinstance(counts, dict):
            raise TypeError("個人成績分布格式異常")
        for value, n in counts.items():
            # JSON 的級分鍵是字串，直接使用彙整結果時是整數。未過者可低於最低標準。
            if (
                not re.fullmatch(r"0|[1-9][0-9]?", str(value))
                or int(value) > 15 * len(key)
                or type(n) is not int
                or n <= 0
                or (field == "pass" and not possible(options, [(key, int(value))]))
            ):
                raise ValueError("個人成績分布的級分或筆數異常")
        size = sum(counts.values())
        if counts and size < MIN_N:
            raise ValueError("個人成績分布未達公開門檻")
        total += size
    if total != dist["n"]:
        raise ValueError("個人成績分布總數不符")
    return dist


def year_panel(o, orders, report):
    year = int(o["year"])
    steps = combos(o["steps"])
    regular = complete(o, steps)
    if regular:
        check_screening(o, steps)
    ratios = multipliers(o)
    stages = []
    for i, (s, n) in enumerate(steps):
        stages.append(
            {
                "stage": "ratio",
                "step": i + 1,
                "subj": sort_subjects(s),
                "value": n,
                "mult": ratios[i] if len(steps) == len(ratios) else None,
                "n": 0,
                "agree": None,
                "label": "official"
                if o["status"] == "verified" and o.get("verified_user") == "1"
                else "reference",
            }
        )
    headline = stages[-1] if regular else None
    n_reports, n_self = report.get("n_reports", 0), report.get("n_self", 0)
    if type(n_reports) is not int or type(n_self) is not int or not 0 <= n_self <= n_reports:
        raise ValueError(f"{year} {o['code']} 本人回報筆數異常")
    order = orders.get(o["code"])
    subjects = sort_subjects(x for x in SUBJECTS if any(x in s for s, _ in steps))
    tied = tuple(rules(o, True)) if report.get("stages") or report.get("bounds") else ()
    claims = {}
    for item in report.get("stages", []):
        if item.keys() != {"stage", "step", "subj", "value", "n", "agree", "label", "mult"}:
            raise ValueError("超篩回報含缺漏或非公開欄位")
        s = frozenset(item["subj"])
        k = item["step"]
        if (
            not regular
            or item["mult"] is not None
            or (k is not None and (type(k) is not int or k <= 0))
            or (k is None) != (order is None)
            or type(item["n"]) is not int
            or item["n"] < 1
            or (
                item["n"] < MIN_N
                and (
                    not k or not o.get("code") or item["label"] != ("single" if item["n"] == 1 else "double")
                )
            )
            or item["n"] > n_reports
            or type(item["value"]) is not int
            or o["over"] != "1"
            or isinstance(item["agree"], bool)
            or item["agree"] != (1.0 if item["n"] > 1 else None)
            or not s
            or not s <= set(SUBJECTS)
            or item["subj"] != sort_subjects(s)
            or s in claims
            or not _variable(tied, s)
            # 缺分則時，不能把完全無交集的科目或重述倍率最低當成超篩。
            or (order is None and (s.isdisjoint(subjects) or (s, item["value"]) in steps))
            or (
                k
                and (
                    not 1 <= k <= len(order)
                    or order[k - 1] != s
                    or item["stage"] != f"over{k}"
                    or (item["n"] >= MIN_N and item["label"] != "confirmed")
                )
            )
            or (not k and (item["stage"] != "over" or item["label"] != "reported"))
        ):
            raise ValueError(f"{year} {o['code']} 回報未達公開條件")
        claims[s] = item["value"]
        stages.append(item)
    if claims and not possible(tied, claims.items()):
        raise ValueError(f"{year} {o['code']} 超篩與官表矛盾")
    if report.get("bounds") is not None:
        if not regular or o["over"] != "1":
            raise ValueError("同分範圍未達公開條件")
        _check_bounds(report["bounds"], n_self, order, tied, claims)
    dist = report.get("dist")
    if dist is not None:
        if not regular:
            raise ValueError("倍率不完整，無法核對個人成績分布")
        dist = _distribution(dist, subjects, n_self, rules(o))
    return {
        "code": o["code"],
        "name": o["name"],
        "quota": int(o["quota"]) if o["quota"].isdigit() else None,
        "subjects": subjects,
        "over": o["over"] == "1",
        "stages": stages,
        "headline": headline,
        "check": o["check"],
        "mult": o["mult"],  # report_key 以術科主修區分同代碼的校系頁
        "order_known": o["code"] in orders,
        "marks": benchmark(year, o["check"]),
        "steps_raw": o["steps_raw"],
        "screening": [{"subj": s["subj"], "mult": s["mult"]} for s in stages if s["stage"] == "ratio"],
        "incomplete": not regular,
        "gender": o["gender"],
        "over_order": [sort_subjects(s) for s in orders.get(o["code"], [])],
        "dist": dist,
        "bounds": report.get("bounds"),
        "n_reports": n_reports,
        "n_self": n_self,
    }


def _unique_fields(pairs):
    row = dict(pairs)
    if len(row) != len(pairs):
        raise ValueError("公開核對檔含重複欄位")
    return row


def _published(p, year):
    raw = json.loads(p.read_text(encoding="utf-8"), object_pairs_hook=_unique_fields)
    if (
        not isinstance(raw, dict)
        or raw.keys() != {"year", "source", "audit", "departments", "advice"}
        or type(raw["year"]) is not int
        or not isinstance(raw["departments"], dict)
        or not isinstance(raw["advice"], list)
    ):
        raise ValueError(f"{year} 公開核對檔格式錯誤")
    stats = raw["audit"]
    if (
        not isinstance(stats, dict)
        or stats.keys() - {"extra_departments"} != {"total", "matched", "compared", "with_order", "prior", "advice",
                            "review", "accepted", "excluded", "minimum"}
        or any(type(n) is not int or n < 0 for n in stats.values())
        or not stats["total"]
        or stats.get("extra_departments", 0) > 5 * stats["accepted"]
        or max(stats["prior"], stats["advice"]) > stats["total"]
    ):
        raise ValueError(f"{year} 核對數量異常")
    for report in raw["departments"].values():
        if (
            not isinstance(report, dict)
            or report.keys() != {"stages", "bounds", "dist", "n_reports", "n_self"}
            or type(report["n_reports"]) is not int
            or report["n_reports"] < 1
            or not isinstance(report["stages"], list)
        ):
            raise ValueError(f"{year} 校系回報格式錯誤")
    return raw


def build_catalog(make_trend):
    announcements = programs()
    audit, sources, records = {}, {}, defaultdict(dict)
    advice = []
    all_years = set()
    for p in sorted(PUBLIC.glob("[0-9][0-9][0-9].json")):
        year = int(p.stem)
        raw = _published(p, year)
        if raw["year"] != year or fingerprint(year) != raw["source"]:
            raise ValueError(f"{year} 官表或判讀已變更，請重新執行 tools/audit.py")
        audit[year] = raw["audit"]
        order_sources = {r["code"]: r for r in supplements(year)}
        urls = {code: r["source"] for code, r in order_sources.items()}
        guides = {code: r["guide"] for code, r in order_sources.items() if r.get("guide")}
        orders = get_orders(year)
        path = DATA / f"official/{year}.csv"
        entries = [o for o in read_csv(path) if usable(o)]
        if not entries:
            raise ValueError(f"{year} 無可用官表")
        if any(int(o["year"]) != year for o in entries):
            raise ValueError(f"{year} 官表內含其他學年度")
        stats = raw["audit"]
        if (
            not stats["accepted"] + stats["minimum"]
            <= stats["compared"]
            <= stats["matched"]
            <= stats["total"]
            or sum(stats[k] for k in ("accepted", "review", "excluded", "minimum")) != stats["total"]
            or len(raw["advice"]) != stats["advice"]
            or not 0 <= stats["with_order"] <= stats["compared"]
        ):
            raise ValueError(f"{year} 核對數量不一致")
        assigned = set()
        by_department = defaultdict(list)
        for item in raw["advice"]:
            if item.keys() != {"key", "text"}:
                raise ValueError("留言含非公開欄位")
            text = check_text(item["text"])
            if item["key"]:
                by_department[item["key"]].append(text)
            else:
                advice.append({"year": year, "code": "", "school": "", "name": "", "text": text})
        all_years.add(year)
        sources[year] = {
            "url": source_url(year),
            "name": "甄選會各校系篩選標準一覽表",
            "marks_url": ceec_url(year),
        }
        for o in entries:
            gender = o["gender"] if o["gender"] in ("女", "男") else ""
            name = o["name"] + (f"（{gender}）" if gender else "")
            # 代碼每年可能移動；同名但限性別或分主修的列各有一頁。
            key = o["school_code"], identity(o["school"]), identity(name)
            if year in records[key]:
                raise ValueError(f"{year} 同名校系須區分組別 {key}")
            rid = report_key(o)
            if rid in raw["departments"]:
                if rid in assigned:
                    raise ValueError(f"{year} {rid} 重複分配回報")
                assigned.add(rid)
            panel = year_panel(o, orders, raw["departments"].get(rid, {}))
            panel["url"] = source_url(year, o["school_code"])
            panel["order_url"] = urls.get(o["code"])
            if o["code"] in guides:
                panel["order_guide"] = guides[o["code"]]
            panel["program"] = announcements.pop((year, o["code"], o["name"]), None)
            if not panel["order_url"] and any(s["label"] in {"single", "double"} for s in panel["stages"]):
                raise ValueError(f"{year} {rid} 少量回報缺分則來源")
            panel["advice"] = by_department.pop(rid, [])
            records[key][year] = (o["school"], name, panel)
        if (
            by_department
            or assigned != raw["departments"].keys()
            or sum(d["n_reports"] for d in raw["departments"].values())
            != stats["accepted"] + stats.get("extra_departments", 0)
        ):
            raise ValueError(f"{year} 校系分配與核對數不一致")
    if any(key[0] in all_years for key in announcements):
        raise ValueError(f"新設系組與官表不一致 {list(announcements)[:3]}")
    depts = {}
    # 以最新年為網址；同碼撞到不同科系時，加學年或組別後綴。
    for key, entries in sorted(records.items(), key=lambda kv: (-max(kv[1]), kv[0])):
        y = max(entries)
        school, name, latest = entries[y]
        code = latest["code"]
        slug = code if code not in depts else f"{code}-{y}"
        n = 2
        while slug in depts:
            slug = f"{code}-{y}-{n}"
            n += 1
        group = topic(name)
        data = {yr: item[2] for yr, item in entries.items()}
        annotate_years(data)
        openings = [row["program"] for row in data.values() if row["program"]]
        if len(openings) > 1 or (openings and min(data) < openings[0]["year"]):
            raise ValueError(f"新設系組與歷年紀錄不一致 {key}")
        for yr, (old_school, old_name, panel) in entries.items():
            advice.extend(
                {"year": yr, "code": slug, "school": old_school, "name": old_name, "text": t}
                for t in panel["advice"]
            )
        depts[slug] = {
            "code": slug,
            "school": school,
            "school_code": key[0],
            "name": name,
            "group": group,
            "group_slug": GROUP_SLUG.get(group, ""),
            "years": data,
            "program": openings[0] if openings else None,
            "trend": make_trend(data),
            "n_reports": sum(v["n_reports"] for v in data.values()),
        }
    n_reports = sum(x["accepted"] for x in audit.values())
    memberships = n_reports + sum(x.get("extra_departments", 0) for x in audit.values())
    if not depts or sum(d["n_reports"] for d in depts.values()) != memberships:
        raise ValueError("官表或回報數量不一致，停止建置")
    advice.sort(key=lambda a: (-a["year"], not a["school"], a["school"], a["name"], a["text"]))
    return {
        "demo": False,
        "advice": advice,
        "years": sorted(all_years),
        "audit": audit,
        "sources": sources,
        "depts": depts,
        "n_reports": n_reports,
        "min_n": MIN_N,
        "skipped": {},
    }
