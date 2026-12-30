"""各年回報格式不同。分開記錄本人級分、結果及明確聲稱的校系門檻。"""

from __future__ import annotations

import re
import unicodedata
from collections import defaultdict, deque
from dataclasses import dataclass, field

from common import DATA, SUBJECTS, read_csv
from parse_scores import explain_scores, parse_kind, parse_subjects

F = frozenset
SUB = set(SUBJECTS)


def norm(s):
    return (
        re.sub(r"\s+", "", unicodedata.normalize("NFKC", s).upper())
        .replace("Α", "A")
        .replace("Β", "B")
        .replace("➕", "+")
        .replace("數誒", "數A")
        .replace("數欸", "數A")
        .replace("數逼", "數B")
    )


def signature(r):
    return tuple(r[k].strip() for k in ("school", "dept", "subjects", "kind", "score"))


def prior_reviews(year):
    """用舊檔重建 id，再依內容而非匯出列號合併。不讀取未曾匯出的私人分頁。"""
    index = defaultdict(deque)
    path = DATA / f"reports/judge/{year}.csv"
    if year == 115 and path.exists():
        # 舊版命令列用 reports.py，模組模式則是 reports.reports。
        import reports

        if not hasattr(reports, "load"):
            from reports import reports
        judged = {r["id"]: r for r in read_csv(path)}
        for r in reports.load(year):
            if r["id"] in judged:
                index[signature(r)].append(judged.pop(r["id"]))
        if judged:
            raise ValueError("舊判讀缺少原始列，請核對試算表版本")
    return index


@dataclass
class Evidence:
    own: list = field(default_factory=list)  # [(科目集合, 級分)]
    outcome: str = ""
    claims: list = field(default_factory=list)  # [(科目集合, 級分, 分則項次或0)]
    issues: list = field(default_factory=list)
    rejected: list = field(default_factory=list)
    mentions_over: bool = False
    minimum: list = field(default_factory=list)
    pair: tuple | None = None


def reviewed(j, order):
    e = Evidence(outcome=j["outcome"] if j["outcome"] in ("過", "沒過") else "")
    for item in j["own"].split():
        match = re.fullmatch(r"([^=\d]+)=?(\d+)", item)
        if match:
            e.own.append((F(match[1].split("+")), int(match[2])))
        else:
            e.issues.append("人工判讀格式待核")
    for k, v in re.findall(r"(\d+)=(\d+)", j["claim"]):
        if 0 < int(k) <= len(order):
            e.claims.append((order[int(k) - 1], int(v), int(k)))
        else:
            e.issues.append("超篩順序缺項")
    if j["route"] == "at":
        for k, v in re.findall(r"(\d+)=(\d+)", j["over"]):
            if 0 < int(k) <= len(order):
                fact = order[int(k) - 1], int(v)
                if fact not in e.own:
                    e.own.append(fact)
            else:
                e.issues.append("人工同分科目待核")
    for flag in filter(None, j["flags"].split(";")):
        # 舊表「重複填寫」曾只依分數或文字相似註記，不能作為排除依據。
        # 仍以原列獨立核對，明示更正與撤回由逐列覆核處理。
        if flag in ("亂填", "外加名額", "官方無超篩", "低於最低級分"):
            e.rejected.append(flag)
        elif flag in ("組別不明", "與校系不符", "與他人矛盾", "資料不足"):
            e.issues.append(flag)
    e.mentions_over = bool(e.claims or j["over"])
    return e


def read_evidence(r, steps, order):
    year = int(r["year"])
    kind = parse_kind(r["kind"])
    text = norm(re.sub(r"(?<=\d)\s+(?=\d)", "，", r["score"]))
    subjects = norm(r["subjects"])
    context = set().union(*(s for s, _ in steps), *order)
    maths = context & {"數A", "數B"}
    if len(maths) == 1:
        subjects = re.sub(r"數(?:學)?(?![學AB])", next(iter(maths)), subjects)
    stated = F(parse_subjects(subjects))
    if not stated <= SUB or re.search(r"不知道|不確定|擇一|不清楚", subjects):
        stated = F()
    if year == 111 and "/" in subjects:
        stated = F(parse_subjects(subjects.split("/")[0]))
    e = Evidence()
    if len(maths) == 1 and stated & {"數A", "數B"} and not stated & maths:
        e.issues.append("數學組別與官表不同")
    if not text:
        e.issues.append("未填成績")
        return e
    if re.search(r"外加|離島|原住民|原民|願景|繁星|特殊選才", text + subjects):
        e.issues.append("特殊身分或管道")
    if re.search(r"不確定|應該|好像|忘了|不清楚|可能|大概|聽說|猜|不知道|[?~]|或是", text):
        e.issues.append("不確定說法")
    if re.search(r"\d\.\d(?!倍)|\d{3}|-\d", text):
        e.issues.append("數字格式不明")
    # 舊表把問卷中的「幾分會過」和本人結果放在同一欄，兩者不能合算分布。
    hypothetical = bool(re.search(r"(?<!才)會(?:通)?過|可以?通?過|以上", text)) and not re.search(
        r"本人|我|自己|有過", text
    )
    text = re.sub(
        "不會過|沒有過|沒有通過|沒上|沒通過|沒錄取|未錄取|過不了|不通過|被刷掉|被刷|沒中|不過|未通過|未過",
        "沒過",
        text,
    )
    text = re.sub(r"(?<=\d)級分?(?=過|沒過|有過|會過)", "", text)
    text = re.sub(r"才(?:能|有|會)?(?:通過|過|錄取|上)", "才會過", text)
    fail = bool(re.search(r"沒過|未通過|落榜|未過|刷掉|被篩掉|不過", text))
    passed = bool(
        re.search(
            r"(?<![未沒不])通過(?!標準|分數|級分)|(?<![未沒不])錄取|有過|(?<!才)會過|\d(?:級分?)?過", text
        )
    )
    e.outcome = "沒過" if fail else "過" if passed else ""
    if year == 114 and r["kind"] in ("通過", "未通過"):
        given = "過" if r["kind"] == "通過" else "沒過"
        if e.outcome and given != e.outcome:
            e.issues.append("通過欄與內文矛盾")
        e.outcome = given
    elif kind == "self" and not e.outcome:
        e.outcome = "過"
    explicit = bool(re.search(r"超(?:額)?篩|超額", text))
    e.mentions_over = (
        explicit and not re.search("沒進|沒有進|不用|無超篩|未進|沒超篩", text)
    ) or kind == "over"
    decisive = bool(re.search("才會過|要達|至少|門檻|最低|要[0-9]", text))
    ambiguous = (
        bool(re.search(r"我|自己|被|進超篩|通過|沒過|未過|過了|有過|會過|[0-9]過", text)) and not decisive
    )
    # 「超篩」表單常把本人通過分數填在門檻欄。過／沒過只能作為分布證據。
    treat_as_claim = kind == "over" and not ambiguous and not re.search("倍率|沒進|沒超篩|無超篩", text)
    if kind == "over" and not explicit and (passed or fail):
        treat_as_claim = False
    if fail and not decisive and explicit and not re.search("進超篩", text):
        treat_as_claim = False
    if kind != "over" and not explicit and not decisive and e.outcome and not hypothetical:
        # 只採明示順序的整組單科分數。裸長數字、未標明順序的混合數字留待查。
        labels = (
            re.sub("[+、,/]", "", subjects)
            .replace("國文", "國")
            .replace("英文", "英")
            .replace("自然", "自")
            .replace("社會", "社")
            .replace("數學", "數")
        )
        tokens = re.findall(r"數A|數B|國|英|自|社", labels)
        if "".join(tokens) == labels and len(tokens) == len(stated) >= 2 and stated <= SUB:
            data = re.sub(r"(?:有過|過|通過|沒過)$", "", text)
            data = (
                re.sub("國文", "國", data).replace("英文", "英").replace("自然", "自").replace("社會", "社")
            )
            if len(maths) == 1:
                data = re.sub(r"數(?:學)?(?![學AB])", next(iter(maths)), data)
            same = re.fullmatch(r"(?:[國英自社數AB+]+)?(?:都|皆|各)(\d{1,2})(?:級分?)?", data)
            scores = []
            if same and (not parse_subjects(data) or F(parse_subjects(data)) == stated):
                scores = [int(same[1])] * len(tokens)
            elif re.fullmatch(r"\d{1,2}(?:[/、,]\d{1,2})+", data):
                scores = [int(s) for s in re.split(r"[/、,]", data)]
            if len(scores) == len(tokens) and max(scores) <= 15:
                e.own = [(F([k]), v) for k, v in zip(tokens, scores)]
                return e
    # 111 欄名「未通過超篩級分/幾級分會通過」。兩個數字也可能是不同科目，
    # 只核對明確的同組合區間，不算成兩人、不當直接門檻。
    pair = re.fullmatch(r"(\d{1,2})/(\d{1,2})(?:會過|過)?", text) if year == 111 else None
    if pair and stated and stated <= SUB:
        a, b = map(int, pair.groups())
        if a < b <= 15 * len(stated) and (len(stated) == 1 and "/" not in subjects or a > 15):
            e.pair = (stated, a, b)
            return e
    if year <= 113 and "/" in text:
        # 僅辨識同一科目組合、兩端都有明確結果的兩個數字。
        interval = re.fullmatch(
            r"(?:超篩)?([國英數AB自社文學然會+]*)(?:超篩|總級分?)?[:=]?(\d{1,2})(?:級分?|分)?(沒過|會過|過|通過)/(\d{1,2})(?:級分?|分)?(沒過|會過|過|通過)",
            text,
        )
        if interval:
            label, x, first, y, second = interval.groups()
            if len(maths) == 1:
                label = re.sub(r"數(?:學)?(?![學AB])", next(iter(maths)), label)
            s = F(parse_subjects(label)) if label else stated
            low, high = (int(x), int(y)) if first == "沒過" else (int(y), int(x))
            if (
                (first == "沒過") != (second == "沒過")
                and s
                and s <= SUB
                and low < high <= 15 * len(s)
                and (len(s) == 1 or high > 15)
            ):
                e.pair = s, low, high
                return e
    if year == 111 and "/" in subjects and re.fullmatch(r"\d+(?:/\d+)+(?:通過|有過|過|沒過)", text):
        values = [int(v) for v in re.findall(r"\d+", text)]
        keys = [F(parse_subjects(part)) for part in subjects.split("/")]
        if len(keys) == len(values) and all(
            s and s <= SUB and v <= 15 * len(s) for s, v in zip(keys, values)
        ):
            e.own = list(zip(keys, values))
            return e
    if year == 111 and pair:
        e.issues.append("斜線可能是兩筆或不同項")
    cleaned = re.sub(
        r"(?:[一二三四五六23456]科|總級分?|總分|加總|相加|級分總和|之級分總和|總和|合計)", "", text
    )
    cleaned = re.sub(r"(?<!才)會過", "通過", cleaned)
    cleaned = re.sub(r"^最後的(?=超篩)", "", cleaned)
    cleaned = re.sub(
        r"^((?:國文?|英文?|數學?[AB]?|自(?:然)?|社會?|\+)+)超篩(?=要?[:=]?\d)", r"超篩\1", cleaned
    )
    # 「我38（超篩39）」有兩個不同角色。單一「超篩38有過」才是本人回報。
    separate = bool(re.search(r"\d.*超(?:額)?篩[^\d]*\d", text))
    if ambiguous and not separate:
        cleaned = re.sub(r"超(?:額)?篩(?:選)?(?![一二三四])", "", cleaned)
    # 舊表沒有分數種類。明示「超篩要 X」「X 才會過」不能套用「本人」欄的衝突扣分。
    role = "over" if treat_as_claim else None if (explicit or decisive) and not ambiguous else "self"
    p, reasons = explain_scores(cleaned, role, list(maths) or list(stated))
    if p["confidence"] < 0.8 and not re.fullmatch(r"[\s,，。:;()、的被只掉過分級要]*", p["leftover"]):
        e.issues.append("內文未完整解析")
    resolved = (
        year == 114
        and separate
        and e.outcome
        and len(reasons) == 1
        and reasons[0].startswith("沒標記的數字與門檻並列")
    )
    if p["confidence"] < 0.8 and not p["leftover"] and not resolved:
        e.issues.append("成績有歧義")
    e.own = [(F([k]), v) for k, v in p["scores"].items()]
    if kind == "over" and len(e.own) >= 2 and not e.outcome and not explicit:
        e.issues.append("單科分數與超篩種類混用")

    def subject(f, claim):
        if f["subj"]:
            return F(f["subj"])
        k = f["stage"] or ""
        if claim and order:
            if k[-1:].isdigit() and 0 < int(k[-1]) <= len(order):
                return order[int(k[-1]) - 1]
            if f["value"] > 15 and len(order[0]) > 1:
                return order[0]
        if stated and (len(stated) == 1 or f["value"] > 15):
            return stated
        return F()

    for f in p["sums"]:
        s = subject(f, False)
        if s and f["value"] <= len(s) * 15:
            e.own.append((s, f["value"]))
        else:
            e.issues.append("總和科目不明")
    for f in p["cutoffs"]:
        stage = f["stage"] or ""
        n = f["value"]
        claim = (
            stage.startswith("over")
            or treat_as_claim
            or (
                year <= 114
                and decisive
                and stage != "ratio"
                and "倍率" not in text
                and ("才會過" in text or year <= 112 or explicit)
            )
        )
        if stage == "ratio" or (kind == "min" and not explicit):
            claim = False
        s = subject(f, claim)
        if not s or not s <= SUB:
            e.issues.append("門檻科目不明")
        elif not claim or (not explicit and (s, n) in steps):
            e.minimum.append((s, n))
        elif (
            not explicit
            and not decisive
            and len(s) > 1
            and all(k in p["scores"] for k in s)
            and sum(p["scores"][k] for k in s) == n
        ):
            e.issues.append("超篩欄填入本人單科總和")
        elif (ambiguous and not separate) or (
            not decisive and re.search(r"超篩.*\d+(?:通過|有過|過|會過|沒過|未通過)", text)
        ):
            e.issues.append("個人成績或門檻不明")
        else:
            k = int(stage[-1]) if stage.startswith("over") and stage[-1:].isdigit() else 0
            if order:
                if s not in order or (k and (k > len(order) or order[k - 1] != s)):
                    e.issues.append("超篩科目與分則不符")
                else:
                    k = k or order.index(s) + 1
            else:
                k = 0
            e.claims.append((s, n, k))
    if not e.own and not e.claims and not e.minimum:
        e.issues.append("缺少可解析級分")
    if re.search(r"沒過|未通過", text) and passed:
        e.issues.append("混有多種結果")
    if len(e.claims) > 1 and not order and not re.search(r"超篩[一二三四1234]", text):
        e.issues.append("多項回報缺少分則順序")
    if hypothetical and e.own and not e.claims and year <= 113:
        e.issues.append("推測可通過級分或本人結果不明")
    if "重複" in text or "同一個寫過" in text or "重填" in text:
        e.issues.append("疑似重填")
    return e
