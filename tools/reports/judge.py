"""逐筆判讀 → 自動交叉檢查 → 每個校系的超篩結果。

用法：python tools/reports/judge.py 115 [學校]

判讀檔 data/reports/judge/<年>.csv（Claude 一筆一筆看原文寫的，一筆回報一列）：
    id       回報 id（reports.py 算的）
    code     校系代碼；空白＝用學校＋系名自動對；一筆回報適用好幾組時用 | 隔開
    own      本人分數，例「國15 英14 社15」「國+英+社=41」（只寫回報裡真的有的）
    outcome  本人結果：過／沒過／?
    route    對照官方最後一關：above 高於（不用超篩）／at 剛好在最低級分（有超篩的系就是進超篩）／below 某一關沒到／?
    over     本人在超篩各項的數值，例「1=44;2=14;3=15」（第幾項＝校系分則的超篩順序）
    claim    回報裡說的超篩門檻，例「1=52;2=14」（超篩一 52，同分再比超篩二要 14）
    flags    問題標記，用 ; 隔開（見 FLAGS）
    note     判讀理由

這支程式不改判讀，只做兩件事：
1. 檢查判讀和官方數字有沒有矛盾（例如 own 算出來在最低級分以下，route 卻寫 above）。
2. 每個有超篩的校系，把「進超篩的人過／沒過」疊成門檻範圍，再對照大家說的門檻。
"""
from __future__ import annotations

import re
import sys
from collections import Counter
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "official"))
from common import DATA, MIN_N, read_csv, write_csv  # noqa: E402
import over_order  # noqa: E402
import reports  # noqa: E402

FLAGS = {
    "未通過": "某一關沒到官方最低級分（沒過還來填）",
    "超篩等於最低級分": "填的超篩數字跟官方某一關的最低級分一樣：最後一關的通常是對的（超篩就在這個級分發生），其他關的可能是搞混，要特別看",
    "官方無超篩": "官方這系沒有超篩，卻填超篩",
    "低於最低級分": "說的超篩門檻比官方最低級分還低，不可能",
    "自己分數當超篩": "填的是本人分數，不是超篩門檻",
    "與他人矛盾": "跟同系其他回報對不起來",
    "種類選錯": "「此分數屬於哪一種」選錯",
    "組別不明": "系名沒寫組別，對不到校系",
    "與校系不符": "科目跟這個系的採計對不上，可能填錯系",
    "資料不足": "看不出能用的資訊",
    "亂填": "明顯亂填",
    "重複填寫": "同一人填了兩次",
    "外加名額": "外加名額，標準不同",
}
# 黃色＝要特別看但不一定錯；其他是紅色（確定有問題）
ATTENTION = {"超篩等於最低級分", "自己分數當超篩", "種類選錯", "組別不明", "資料不足", "外加名額"}
OUTCOMES = {"過", "沒過", "?"}
ROUTES = {"above", "at", "below", "?"}
SUBJ_RE = r"國|英|數A|數B|自|社"
TOKEN_RE = re.compile(rf"^((?:{SUBJ_RE})(?:\+(?:{SUBJ_RE}))*)=?(\d+)$")
INF = 999


# ── 小工具 ────────────────────────────────────────────────────
def parse_own(s: str) -> dict[frozenset, int]:
    """「國15 英14 國+英+社=41」→ {frozenset({國}):15, …}；看不懂的 token 丟例外。"""
    out = {}
    for tok in s.split():
        m = TOKEN_RE.match(tok)
        if not m:
            raise ValueError(f"own 看不懂：{tok}")
        out[frozenset(m.group(1).split("+"))] = int(m.group(2))
    return out


def value(own: dict, subjects: frozenset):
    """用本人分數算出某個科目組合的級分總和；算不出來回 None。"""
    if subjects in own:
        return own[subjects]
    singles = {next(iter(k)): v for k, v in own.items() if len(k) == 1}
    if all(s in singles for s in subjects):
        return sum(singles[s] for s in subjects)
    for k, v in own.items():               # 總和減掉已知的單科，或總和加上已知的單科
        if len(k) > 1 and k >= subjects and all(s in singles for s in k - subjects):
            return v - sum(singles[s] for s in k - subjects)
        if len(k) > 1 and k <= subjects and all(s in singles for s in subjects - k):
            return v + sum(singles[s] for s in subjects - k)
    return None


RAW_SUBJ = [("國文", "國"), ("英文", "英"), ("數學A", "數A"), ("數學B", "數B"), ("數學", "數"),
            ("社會", "社"), ("自然", "自"), ("數a", "數A"), ("數b", "數B"), ("數誒", "數A")]
RAW_TOKEN = re.compile(r"((?:國|英|數A|數B|數|社|自)+)(?:要|是|為|=|:)?(\d{1,2})(?!\d)")


def raw_tokens(text: str, official_subjects: set[str]) -> list[tuple[str, frozenset, int]]:
    """從原始回報文字抓「科目＋數字」：「國英社42」「超篩數a要15」「英+數A+自=41」。
    單寫「數」時看官方採計哪一種數學決定是數A還是數B。"""
    import unicodedata
    t = unicodedata.normalize("NFKC", text or "")
    for a, b in RAW_SUBJ:
        t = t.replace(a, b)
    t = re.sub(r"[+＋、,，\s]", "", t)
    math = "數A" if "數A" in official_subjects or "數B" not in official_subjects else "數B"
    out = []
    for m in RAW_TOKEN.finditer(t):
        subs = re.findall(r"數A|數B|國|英|數|社|自", m.group(1))
        subs = [math if x == "數" else x for x in subs]
        out.append((m.group(0), frozenset(subs), int(m.group(2))))
    return out


def min_matches(text: str, steps: list[tuple[frozenset, float]]) -> list[dict]:
    """原文裡跟官方某一關最低級分「科目、數字都一樣」的地方。"""
    subjects = {x for s, _ in steps for x in s}
    out = []
    for tok, subs, v in raw_tokens(text, subjects):
        for k, (s, mn) in enumerate(steps):
            if subs == s and v == mn:
                out.append({"token": tok, "step": k + 1, "last": k == len(steps) - 1})
    return out


def parse_steps(steps: str) -> list[tuple[frozenset, float]]:
    out = []
    for part in [p for p in steps.split("; ") if p]:
        subj, _, v = part.rpartition("=")
        out.append((frozenset(subj.split("+")), float(v)))
    return out


def parse_vec(s: str) -> dict[int, int]:
    """「1=44;2=14」→ {1:44, 2:14}"""
    out = {}
    for part in [p for p in s.split(";") if p]:
        k, _, v = part.partition("=")
        out[int(k)] = int(v)
    return out


def pad(vec: dict[int, int], n: int, fill: int) -> tuple:
    """超篩向量補成長度 n：從第一個不知道的項開始全部用 fill（過的人補 +∞、沒過的人補 −∞）。"""
    out, known = [], True
    for k in range(1, n + 1):
        known = known and k in vec
        out.append(vec[k] if known else fill)
    return tuple(out)


def fmt_vec(t: tuple, labels: list[str], trivial: list[bool] | None = None) -> str:
    """(44, 15, 14) →「超篩2數A15、超篩3自14」；跟最後一關一樣的項（同分的人都一樣）不寫。"""
    parts = []
    for k, (v, lab) in enumerate(zip(t, labels)):
        if abs(v) >= INF:
            break
        if trivial and trivial[k]:
            continue
        parts.append(f"{lab}{v}")
    return "、".join(parts)


def fmt_claim(vec: dict[int, int], labels: list[str], trivial: list[bool]) -> str:
    """說法可以跳項（例如只知道超篩一和超篩三），每一項照寫。"""
    return "、".join(f"{labels[k - 1]}{v}" for k, v in sorted(vec.items())
                    if k <= len(labels) and not trivial[k - 1])


def consensus(claims: Counter) -> tuple[dict, int, list[str]]:
    """把大家說的門檻合起來：互相不衝突的說法（共同的項數值一樣）算同一種，取最完整的那一個。
    回傳（共識門檻, 支持的筆數, 不同的說法）。"""
    if not claims:
        return {}, 0, []
    vecs = [(parse_vec(c), k) for c, k in claims.items()]
    agree = lambda a, b: all(a[x] == b[x] for x in a.keys() & b.keys())  # noqa: E731
    best, best_n = {}, -1
    for v, _ in vecs:
        n = sum(k for w, k in vecs if agree(v, w))
        if n > best_n or (n == best_n and len(v) > len(best)):
            best, best_n = v, n
    merged = dict(best)
    for v, _ in vecs:
        if agree(v, best):
            for x, y in v.items():
                merged.setdefault(x, y)
    others = [c for c, _ in claims.items() if not agree(parse_vec(c), merged)]
    return dict(sorted(merged.items())), best_n, others


def subj_label(s: str) -> str:
    return s.replace("+", "")


# ── 主流程 ────────────────────────────────────────────────────
def load_judged(year):
    reps = {r["id"]: r for r in reports.match_codes(reports.load(year), year)}
    judged = []
    for j in read_csv(DATA / "reports" / "judge" / f"{year}.csv"):
        r = reps.get(j["id"])
        if not r:
            raise SystemExit(f"判讀檔有 {j['id']}，但原始檔找不到這筆")
        codes = [c for c in (j["code"] or r["code"]).split("|") if c]
        judged.append({**r, **{k: j[k] for k in ("own", "outcome", "route", "over", "claim", "flags", "note")},
                       "codes": codes})
    return reps, judged


def check(year, judged, off, oo):
    """判讀本身的格式，和判讀與官方數字之間的矛盾。"""
    warns = []
    for j in judged:
        w = lambda msg: warns.append(f"[{j['id']}] {j['school']}{j['dept']}：{msg}")  # noqa: E731
        if j["outcome"] not in OUTCOMES:
            w(f"outcome 不對：{j['outcome']}")
        if j["route"] not in ROUTES:
            w(f"route 不對：{j['route']}")
        for f in [f for f in j["flags"].split(";") if f]:
            if f not in FLAGS:
                w(f"不認得的 flag：{f}")
        try:
            own = parse_own(j["own"])
        except ValueError as e:
            w(str(e))
            continue
        for code in j["codes"]:
            rows = off.get(code)
            if not rows:
                w(f"官方沒有 {code}")
                continue
            o = rows[0]
            steps = parse_steps(o["steps"])
            if not steps:
                continue
            # 1. own 對照官方每一關
            auto = "?"
            for k, (subj, mn) in enumerate(steps):
                v = value(own, subj)
                if v is not None and v < mn:
                    auto = "below"
                    break
                if k == len(steps) - 1 and v is not None:
                    auto = "above" if v > mn else "at"
            if auto != "?" and auto != j["route"]:
                w(f"route 寫 {j['route']}，但本人分數對官方是 {auto}（{o['steps']}）")
            if auto == "below" and j["outcome"] == "過":
                w("本人分數低於官方最低級分，outcome 卻是過")
            # 2. own 算得出的超篩數值要跟 over 一致
            order = oo.get(code, [])
            vec = parse_vec(j["over"])
            for k, subj in enumerate(order, 1):
                v = value(own, frozenset(subj.split("+")))
                if v is not None and k in vec and v != vec[k]:
                    w(f"超篩{k}（{subj}）本人算出來是 {v}，over 卻寫 {vec[k]}")
            if vec and j["route"] != "at":
                w("只有剛好在最低級分的人才會進超篩，over 卻有值")
            if (vec or j["claim"]) and o["over"] != "1" and "官方無超篩" not in j["flags"]:
                w("官方沒有超篩，卻有超篩數值；要加 flag 官方無超篩")
            if j["claim"] and not order:
                w("有超篩門檻說法，但這系還沒有超篩順序")
    return warns


def summarize(year, judged, off, oo):
    """每個有回報的校系：門檻範圍＋大家的說法＋矛盾。"""
    by_code: dict[str, list] = {}
    for j in judged:
        for c in j["codes"]:
            by_code.setdefault(c, []).append(j)
    out, problems = [], []
    for code in sorted(by_code):
        rs, o = by_code[code], off[code][0]
        steps = parse_steps(o["steps"])
        order = oo.get(code, [])
        n = len(order)
        last = steps[-1] if steps else None
        trivial = [bool(last) and frozenset(s.split("+")) == last[0] for s in order]
        labels = [f"超篩{'一二三四五六七八九十'[k - 1]} {subj_label(s)} " for k, s in enumerate(order, 1)]
        tie = [j for j in rs if j["route"] == "at" and j["over"] and j["outcome"] in ("過", "沒過")]
        passes = [pad(parse_vec(j["over"]), n, INF) for j in tie if j["outcome"] == "過"]
        fails = [pad(parse_vec(j["over"]), n, -INF) for j in tie if j["outcome"] == "沒過"]
        upper = min(passes) if passes else None      # 門檻 ≤ 通過者裡最低的
        lower = max(fails) if fails else None        # 門檻 ＞ 沒過者裡最高的
        claims = Counter(j["claim"] for j in rs if j["claim"])
        if o["over"] != "1":
            status = "沒有超篩"
        elif order and all(trivial):
            status = "同分全過"      # 超篩比的都跟最後一關一樣，比到最後仍同分，一律通過
        elif not order:
            status = "缺超篩順序"
        else:
            status = "沒有資料" if not (tie or claims) else "一致"
        notes = []
        if upper is not None and lower is not None and lower >= upper:
            status = "矛盾"
            notes.append(f"有人 {fmt_vec(upper, labels)} 通過，卻有人 {fmt_vec(lower, labels)} 沒過")
        for c, k in claims.items():
            vec = parse_vec(c)
            lo, hi = pad(vec, n, -INF), pad(vec, n, INF)
            bad = (upper is not None and lo > upper) or (lower is not None and hi <= lower)
            if bad:
                notes.append(f"說法 {c}（{k} 筆）跟過／沒過的回報對不起來")
                if status == "一致":
                    status = "說法有出入"
        best, support, others = consensus(Counter({c: k for c, k in claims.items()
                                                   if not any(c in x for x in notes)}))
        if others:
            notes.append("不同說法：" + "、".join(others))
        if notes:
            problems.append(f"{code} {o['name']}：" + "；".join(notes))
        out.append({
            "year": year, "code": code, "school": o["school"], "name": o["name"], "over": o["over"],
            "last": f"{subj_label('+'.join(sorted(last[0], key=SUBJ_ORDER)))}{last[1]:g}" if last else "",
            "order": " → ".join(f"{k}.{subj_label(s)}{'（同最後一關）' if t else ''}"
                                for k, (s, t) in enumerate(zip(order, trivial), 1)),
            "reports": len(rs), "tie_pass": len(passes), "tie_fail": len(fails),
            "pass_min": fmt_vec(upper, labels, trivial) if upper else "",
            "fail_max": fmt_vec(lower, labels, trivial) if lower else "",
            "claims": "；".join(f"{c} ×{k}" for c, k in claims.most_common()),
            "consensus": fmt_claim(best, labels, trivial) if best else "",
            "consensus_n": support if best else 0,
            "evidence": evidence(support if best else 0, len(passes) + len(fails)),
            "status": status, "problems": "；".join(notes),
        })
    return out, problems


def SUBJ_ORDER(s):
    return ["國", "英", "數A", "數B", "社", "自"].index(s)


FIELDS = ["year", "code", "school", "name", "over", "last", "order", "reports", "tie_pass", "tie_fail",
          "pass_min", "fail_max", "claims", "consensus", "consensus_n", "evidence", "status", "problems"]


def evidence(direct: int, inferred: int) -> str:
    """超篩門檻的證據夠不夠。直接回報＝有人說「超篩要 53」；推算＝從剛好在最低級分的人自己的分數和過／沒過推。
    推算只能得到範圍（某分數有人過、某分數有人沒過），不是門檻本身。"""
    if direct >= MIN_N:
        return "直接回報足夠"
    if direct + inferred >= MIN_N:
        return "可參考"
    if direct + inferred:
        return "樣本少"
    return ""


def main():
    year = int(sys.argv[1]) if len(sys.argv) > 1 else 115
    school = sys.argv[2] if len(sys.argv) > 2 else ""
    reps, judged = load_judged(year)
    off, oo = reports.official(year), over_order.load(year)
    # 彙整檔永遠用全部的判讀重算；指定學校只影響下面印出來的內容
    all_rows, _ = summarize(year, judged, off, oo)
    write_csv(DATA / "reports" / "over" / f"{year}.csv", all_rows, FIELDS)
    if school:
        judged = [j for j in judged if j["school"] == school]
    warns = check(year, judged, off, oo)
    rows, problems = summarize(year, judged, off, oo)
    flags = Counter(f for j in judged for f in j["flags"].split(";") if f)
    print(f"{year}：判讀 {len(judged)} 筆（原始 {len(reps)} 筆）→ data/reports/over/{year}.csv，{len(rows)} 個校系")
    print("  標記：" + "、".join(f"{k} {v}" for k, v in flags.most_common()))
    print("  結果：" + "、".join(f"{k} {v}" for k, v in Counter(r['status'] for r in rows).most_common()))
    for w in warns:
        print("  ⚠", w)
    for p in problems:
        print("  ✗", p)


if __name__ == "__main__":
    main()
