"""產生示範資料（data/demo/），在真實資料整理好之前讓網站能開發與預覽。

⚠ 全部都是模擬的：校名、系名是真的，但代碼、篩選規則、門檻、回報都是亂數產生，
不代表任何真實結果。用示範資料建置時，網站每一頁頂端都會顯示「示範資料」橫幅。

做法：對每個校系每年模擬一批考生 → 依「倍率篩選 → 超額篩選」真的跑一次篩選 →
隨機挑一部分考生產生「回報」（有人報自己的級分、有人報超篩級分、偶爾報錯）。
這樣產生的門檻、通過／未通過分布彼此一致，能測到網站的所有邏輯。

    python tools/make_demo_data.py
"""
from __future__ import annotations

import math
import random
import shutil

from common import (
    DATA, DEPT_FIELDS, CLEAN_FIELDS, combo_key, format_facts, format_scores,
    format_screening, sort_subjects, subject_sum, write_csv,
)

YEARS = [111, 112, 113, 114, 115]
OUT = DATA / "demo"

# (學校, 校系, 學群, 每科平均水準)
DEPTS = [
    ("國立臺灣大學", "資訊工程學系", "資訊", 14.6),
    ("國立臺灣大學", "電機工程學系", "工程", 14.4),
    ("國立臺灣大學", "醫學系", "醫藥衛生", 14.9),
    ("國立臺灣大學", "法律學系", "法政", 14.2),
    ("國立臺灣大學", "經濟學系", "財經", 14.0),
    ("國立臺灣大學", "心理學系", "社會與心理", 14.1),
    ("國立臺灣大學", "外國語文學系", "外語", 14.2),
    ("國立臺灣大學", "化學系", "數理化", 13.8),
    ("國立臺灣大學", "生命科學系", "生命科學", 13.6),
    ("國立臺灣大學", "工商管理學系", "管理", 14.0),
    ("國立臺灣大學", "土木工程學系", "工程", 13.3),
    ("國立臺灣大學", "歷史學系", "文史哲", 13.4),
    ("國立臺灣大學", "地理環境資源學系", "地球與環境", 13.2),
    ("國立臺灣大學", "動物科學技術學系", "生物資源", 12.9),
    ("國立政治大學", "法律學系", "法政", 13.8),
    ("國立政治大學", "外交學系", "法政", 13.5),
    ("國立政治大學", "企業管理學系", "管理", 13.6),
    ("國立政治大學", "會計學系", "財經", 13.4),
    ("國立政治大學", "新聞學系", "大眾傳播", 13.5),
    ("國立政治大學", "心理學系", "社會與心理", 13.6),
    ("國立政治大學", "資訊科學系", "資訊", 13.4),
    ("國立政治大學", "英國語文學系", "外語", 13.7),
    ("國立政治大學", "教育學系", "教育", 13.0),
    ("國立政治大學", "中國文學系", "文史哲", 13.1),
    ("國立清華大學", "資訊工程學系", "資訊", 14.2),
    ("國立清華大學", "電機工程學系", "工程", 13.9),
    ("國立清華大學", "物理學系", "數理化", 13.4),
    ("國立清華大學", "化學工程學系", "工程", 13.3),
    ("國立清華大學", "經濟學系", "財經", 13.2),
    ("國立陽明交通大學", "資訊工程學系", "資訊", 14.2),
    ("國立陽明交通大學", "電機工程學系", "工程", 13.9),
    ("國立陽明交通大學", "醫學系", "醫藥衛生", 14.8),
    ("國立陽明交通大學", "牙醫學系", "醫藥衛生", 14.5),
    ("國立陽明交通大學", "管理科學系", "管理", 13.2),
    ("國立成功大學", "醫學系", "醫藥衛生", 14.8),
    ("國立成功大學", "電機工程學系", "工程", 13.8),
    ("國立成功大學", "資訊工程學系", "資訊", 13.9),
    ("國立成功大學", "建築學系", "建築與設計", 13.3),
    ("國立成功大學", "工業設計學系", "建築與設計", 13.0),
    ("國立成功大學", "機械工程學系", "工程", 13.2),
    ("國立成功大學", "護理學系", "醫藥衛生", 12.6),
    ("國立成功大學", "物理治療學系", "醫藥衛生", 13.3),
    ("國立臺灣師範大學", "英語學系", "外語", 13.5),
    ("國立臺灣師範大學", "教育學系", "教育", 13.1),
    ("國立臺灣師範大學", "數學系", "數理化", 13.0),
    ("國立臺灣師範大學", "地理學系", "地球與環境", 12.6),
    ("國立中央大學", "資訊工程學系", "資訊", 13.3),
    ("國立中央大學", "大氣科學學系", "地球與環境", 12.2),
    ("國立中央大學", "企業管理學系", "管理", 12.7),
    ("國立中興大學", "獸醫學系", "醫藥衛生", 13.6),
    ("國立中興大學", "森林學系", "生物資源", 11.9),
    ("國立中興大學", "應用數學系", "數理化", 12.2),
    ("國立中山大學", "資訊工程學系", "資訊", 13.0),
    ("國立中山大學", "企業管理學系", "管理", 12.6),
    ("國立中山大學", "海洋科學系", "地球與環境", 11.8),
    ("國立臺北大學", "法律學系", "法政", 13.0),
    ("國立臺北大學", "經濟學系", "財經", 12.6),
    ("國立臺北大學", "社會工作學系", "社會與心理", 12.5),
    ("國立臺北科技大學", "電機工程系", "工程", 12.8),
    ("國立臺北科技大學", "建築系", "建築與設計", 12.6),
    ("國立臺灣科技大學", "資訊工程系", "資訊", 13.0),
    ("國立臺灣科技大學", "工業管理系", "管理", 12.4),
    ("高雄醫學大學", "醫學系", "醫藥衛生", 14.6),
    ("高雄醫學大學", "藥學系", "醫藥衛生", 13.5),
    ("臺北醫學大學", "醫學系", "醫藥衛生", 14.7),
    ("臺北醫學大學", "藥學系", "醫藥衛生", 13.7),
    ("臺北醫學大學", "牙醫學系", "醫藥衛生", 14.4),
    ("中國醫藥大學", "中醫學系", "醫藥衛生", 14.3),
    ("中國醫藥大學", "醫學系", "醫藥衛生", 14.6),
    ("長庚大學", "醫學系", "醫藥衛生", 14.5),
    ("長庚大學", "物理治療學系", "醫藥衛生", 12.8),
    ("輔仁大學", "心理學系", "社會與心理", 12.3),
    ("輔仁大學", "新聞傳播學系", "大眾傳播", 11.9),
    ("輔仁大學", "法律學系", "法政", 11.8),
    ("東吳大學", "法律學系", "法政", 12.1),
    ("東吳大學", "會計學系", "財經", 11.6),
    ("淡江大學", "資訊工程學系", "資訊", 11.5),
    ("淡江大學", "英文學系", "外語", 11.4),
    ("逢甲大學", "資訊工程學系", "資訊", 11.6),
    ("逢甲大學", "建築專業學士學位學程", "建築與設計", 11.3),
    ("國立中正大學", "心理學系", "社會與心理", 12.3),
    ("國立中正大學", "資訊工程學系", "資訊", 12.4),
    ("國立暨南國際大學", "國際文教與比較教育學系", "教育", 10.9),
    ("國立東華大學", "自然資源與環境學系", "地球與環境", 10.8),
    ("國立臺灣海洋大學", "海洋環境資訊系", "地球與環境", 10.9),
    ("國立臺灣海洋大學", "食品科學系", "生物資源", 11.4),
    ("中國文化大學", "觀光事業學系", "遊憩與運動", 10.6),
    ("世新大學", "新聞學系", "大眾傳播", 11.0),
    ("銘傳大學", "觀光事業學系", "遊憩與運動", 10.4),
]

# 各學群的採計科目候選與關鍵科目（k1 最重要、k2 其次）
GROUP_RULES = {
    "資訊": ([["國", "英", "數A", "自"], ["英", "數A", "自"]], "數A", "英"),
    "工程": ([["國", "英", "數A", "自"], ["英", "數A", "自"]], "數A", "自"),
    "數理化": ([["英", "數A", "自"], ["國", "英", "數A", "自"]], "數A", "自"),
    "醫藥衛生": ([["國", "英", "數A", "自"]], "自", "英"),
    "生命科學": ([["國", "英", "數A", "自"], ["英", "數A", "自"]], "自", "英"),
    "生物資源": ([["國", "英", "數A", "自"], ["英", "數A", "自"]], "自", "英"),
    "地球與環境": ([["國", "英", "數A", "自"], ["英", "數A", "自"]], "自", "數A"),
    "建築與設計": ([["國", "英", "數A", "自"], ["國", "英", "數B", "社"]], "英", "國"),
    "社會與心理": ([["國", "英", "數A/B", "社"], ["國", "英", "數B", "社"]], "英", "國"),
    "大眾傳播": ([["國", "英", "社"], ["國", "英", "數B", "社"]], "國", "英"),
    "外語": ([["國", "英", "社"]], "英", "國"),
    "文史哲": ([["國", "英", "社"], ["國", "英", "數B", "社"]], "國", "社"),
    "教育": ([["國", "英", "數A/B", "社"], ["國", "英", "社"]], "國", "英"),
    "法政": ([["國", "英", "數A/B", "社"], ["國", "英", "數B", "社"]], "國", "英"),
    "管理": ([["國", "英", "數A", "社"], ["國", "英", "數A/B", "社"]], "英", "數A"),
    "財經": ([["國", "英", "數A", "社"], ["國", "英", "數A", "自"]], "數A", "英"),
    "遊憩與運動": ([["國", "英", "社"], ["國", "英", "數B", "社"]], "英", "國"),
}


def make_rules(rng: random.Random, group: str):
    options, k1, k2 = GROUP_RULES[group]
    subjects = list(rng.choice(options))
    if k1 not in subjects:
        k1 = subjects[0]
    if k2 not in subjects or k2 == k1:
        k2 = next(s for s in subjects if s != k1)
    shape = rng.choice(["A", "A", "B", "C"])
    if shape == "A":    # 單科 → 兩科 → 超篩總和
        steps = [{"subj": [k1], "mult": 5}, {"subj": sort_subjects([k1, k2]), "mult": 3}]
        over = [subjects, [k1], [k2]]
    elif shape == "B":  # 直接比總和 → 超篩單科
        steps = [{"subj": subjects, "mult": 3}]
        over = [[k1], [k2]]
    else:               # 單科 → 總和 → 超篩兩科
        steps = [{"subj": [k1], "mult": 6}, {"subj": subjects, "mult": 3}]
        over = [sort_subjects([k1, k2]), [k1]]
    return subjects, steps, over


def simulate_year(rng, level, subjects, steps, over, quota):
    """模擬一年的申請與篩選，回傳 (考生清單, 關卡門檻)。"""
    applicants = []
    for _ in range(int(quota * rng.uniform(5, 9))):
        ability = rng.gauss(level - 0.4, 1.25)
        sc = {s: max(0, min(15, round(ability + rng.gauss(0, 1.0)))) for s in ["國", "英", "數A", "數B", "自", "社"]}
        applicants.append({"scores": sc, "passed": False})

    cands = applicants
    cutoffs = []
    for i, st in enumerate(steps):
        target = math.ceil(quota * st["mult"])
        vals = sorted((subject_sum(c["scores"], st["subj"]) for c in cands), reverse=True)
        thr = vals[min(target, len(vals)) - 1]
        cutoffs.append({"stage": "ratio", "idx": i, "subj": st["subj"], "value": thr, "mult": st["mult"]})
        if i < len(steps) - 1:
            cands = [c for c in cands if subject_sum(c["scores"], st["subj"]) >= thr]

    last = steps[-1]
    target = math.ceil(quota * last["mult"])
    thr = cutoffs[-1]["value"]
    above = [c for c in cands if subject_sum(c["scores"], last["subj"]) > thr]
    tied = [c for c in cands if subject_sum(c["scores"], last["subj"]) == thr]
    winners = above
    slots = target - len(above)
    if tied and slots < len(tied):
        # 超額篩選：同分者依超篩順序逐項比較
        key = lambda c: tuple(subject_sum(c["scores"], o) for o in over)
        tied.sort(key=key, reverse=True)
        boundary = key(tied[max(slots, 1) - 1])
        winners = above + [c for c in tied if key(c) >= boundary]
        # 決勝發生在第幾項：比 boundary 低的人裡，最早在哪一項輸掉
        losers = [c for c in tied if key(c) < boundary]
        depth = 1
        for c in losers:
            k = key(c)
            for j in range(len(over)):
                if k[j] != boundary[j]:
                    depth = max(depth, j + 1)
                    break
        for j in range(depth):
            cutoffs.append({"stage": f"over{j + 1}", "subj": over[j], "value": boundary[j]})
    else:
        winners = above + tied
    for c in winners:
        c["passed"] = True
    passed_totals = [subject_sum(c["scores"], subjects) for c in winners]
    if passed_totals:
        cutoffs.append({"stage": "min", "subj": subjects, "value": min(passed_totals)})
    return applicants, cutoffs


STYLES = [
    lambda sc, subj: "".join(f"{s}{sc[s]}" for s in subj),
    lambda sc, subj: " ".join(f"{s}{sc[s]}" for s in subj),
    lambda sc, subj: "+".join(subj) + f"={sum(sc[s] for s in subj)}",
    lambda sc, subj: "".join(subj) + str(sum(sc[s] for s in subj)),
]


def own_scores(sc, subjects):
    out = {}
    for s in subjects:
        if s == "數A/B":
            out["數A"] = sc["數A"]
        else:
            out[s] = sc[s]
    return out


def failed_step(scores, cutoffs):
    """考生在哪一關倍率篩選被刷掉（沒被刷掉回傳 None）。"""
    for c in cutoffs:
        if c["stage"] == "ratio" and subject_sum(scores, c["subj"]) < c["value"]:
            return c
    return None


def make_report(rng, rid, year, code, school, name, subjects, applicant, cutoffs):
    main = [c for c in cutoffs if c["stage"].startswith("over")] or [c for c in cutoffs if c["stage"] == "ratio"][-1:]
    headline = main[0]
    minimum = next((c for c in cutoffs if c["stage"] == "min"), None)
    chain = [c for c in cutoffs if c["stage"] != "min"]
    roll = rng.random()
    row = {
        "id": rid, "year": year, "dept_code": code, "school": school, "dept_raw": name,
        "parsed_by": "rule", "confidence": 1.0, "status": "ok", "flags": "",
        "scores": "", "sums": "", "cutoffs": "", "passed": "",
    }
    passed = applicant["passed"]
    if roll < 0.55:
        sc = own_scores(applicant["scores"], subjects)
        row["kind"] = "self"
        row["passed"] = int(passed)
        row["scores"] = format_scores(sc)
        text = rng.choice(STYLES[:2])(sc, sort_subjects(sc)) + (" 通過" if passed else rng.choice([" 沒過", " 未通過"]))
        step = None if passed else failed_step(applicant["scores"], cutoffs)
        if step and rng.random() < 0.5:  # 被刷掉的人常會附上那一關的門檻
            row["cutoffs"] = format_facts([step])
            text += f"（{'+'.join(step['subj'])}={step['value']}）"
        elif rng.random() < 0.3:  # 順便報了超篩級分
            row["cutoffs"] = format_facts([headline])
            text += f" 超篩{''.join(headline['subj'])}{headline['value']}"
        row["raw_text"] = text
    elif roll < 0.85:
        row["kind"] = "over"
        if rng.random() < 0.3:  # 整串關卡都報：數A+英=27 進超篩 超篩一：…=41 超篩二：…=14
            row["cutoffs"] = format_facts(chain)
            row["raw_text"] = " ".join(
                f"{'超篩' + c['stage'][-1] + '：' if c['stage'].startswith('over') else ''}{'+'.join(c['subj'])}={c['value']}"
                for c in chain)
        else:
            value = headline["value"] + (rng.choice([-1, 1]) if rng.random() < 0.12 else 0)
            row["cutoffs"] = format_facts([{**headline, "value": value}])
            row["raw_text"] = rng.choice([f"超篩級分={value}", f"超篩{''.join(headline['subj'])}{value}", str(value)])
    else:
        if not minimum:
            return None
        value = minimum["value"] + (rng.choice([-1, 1]) if rng.random() < 0.12 else 0)
        row["kind"] = "min"
        row["cutoffs"] = format_facts([{**minimum, "value": value}])
        row["raw_text"] = rng.choice([f"最低通過標準{value}", f"最低級分{value}", f"通過分數={value}"])
    return row


def main():
    rng = random.Random(115)
    if OUT.exists():
        shutil.rmtree(OUT)
    school_codes = {}
    dept_rows = {y: [] for y in YEARS}
    report_rows = {y: [] for y in YEARS}
    rid = 1
    seq = {}
    for school, name, group, level in DEPTS:
        sc_code = school_codes.setdefault(school, f"{len(school_codes) + 1:03d}")
        seq[school] = seq.get(school, 0) + 1
        code = f"{sc_code}{seq[school] * 2 + 10:03d}"
        subjects, steps, over = make_rules(rng, group)
        quota = rng.choice([8, 10, 12, 15, 20, 25, 30, 40, 50])
        drift = 0.0
        for year in YEARS:
            drift += rng.gauss(0, 0.18)
            if year == 114 and rng.random() < 0.15:  # 偶爾換採計科目
                subjects, steps, over = make_rules(rng, group)
            dept_rows[year].append({
                "year": year, "code": code, "school": school, "name": name, "group": group,
                "subjects": " ".join(subjects), "screening": format_screening(steps),
                "over_order": "; ".join(combo_key(o) for o in over), "quota": quota,
            })
            if rng.random() < 0.08:  # 某些年沒人回報
                continue
            applicants, cutoffs = simulate_year(rng, level + drift, subjects, steps, over, quota)
            n = max(1, int(rng.gauss(4 + (level - 10) * 3.2, 4)))
            n = min(n, len(applicants))
            # 通過的人比較願意回報
            weights = [3 if a["passed"] else 1 for a in applicants]
            chosen = rng.choices(applicants, weights=weights, k=n)
            for a in chosen:
                row = make_report(rng, rid, year, code, school, name, subjects, a, cutoffs)
                if row:
                    report_rows[year].append(row)
                    rid += 1
    for year in YEARS:
        write_csv(OUT / "departments" / f"{year}.csv", dept_rows[year], DEPT_FIELDS)
        write_csv(OUT / "clean" / f"{year}.csv", report_rows[year], CLEAN_FIELDS)
    total = sum(len(v) for v in report_rows.values())
    print(f"示範資料：{len(DEPTS)} 個校系 × {len(YEARS)} 年，共 {total} 筆回報 → {OUT}")


if __name__ == "__main__":
    main()
