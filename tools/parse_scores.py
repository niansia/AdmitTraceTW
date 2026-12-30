#!/usr/bin/env python3
"""成績自由文字解析器（規則式，只用標準函式庫）。

AdmitTraceTW 第 0 階段：把 Google 表單「成績」欄的自由文字解析成結構化資料。
規格見 HANDOFF.md 第 3、5 節。

公開 API（其他程式依賴這些名稱，不要改名）：
    SUBJECTS                     正規科目順序
    normalize_subject(token)     單一科目寫法 → 正規代號
    parse_subjects(text)         「當年採計科目」欄 → 科目清單
    parse_kind(text)             「此分數屬於哪一種」欄 → "self" / "over" / "min" / None
    parse_scores(text, kind, context_subjects)  「成績」欄 → dict（見下）

另外提供 explain_scores()：回傳 (結果, 扣分原因清單)，方便人工審核時看為什麼信心低。

parse_scores 回傳固定的鍵：
    scores      填寫者自己的單科級分，例如 {"國": 14, "英": 13}
    sums        填寫者自己的組合總和 [{"subj": [...] 或 None, "value": 40, "stage": None}]
    cutoffs     校系門檻 [{"subj": [...] 或 None, "value": 27, "stage": "ratio"}]
    passed      True / False / None
    fail_at     在哪裡被刷掉：科目（"數"、"數A"…）或階段（"ratio"、"over"、"over1"…）或 None
    multiplier  篩選倍率（四倍率 → 4）或 None（出現多個時取第一個）
    notes       括號內的註記（大致照錄）與「前標」「頂標」等字樣
    leftover    規則吃不下的文字（去掉空白與標點）；完全解析時為 ""
    confidence  0.0～1.0；下游把 < 0.8 的送人工審核

stage 用語："ratio"（倍率篩選）、"over"（超篩，未編號）、"over1"/"over2"/…（超篩一、二…）、
"min"（最低通過標準／最低級分）、None（不明）。

判斷原則（摘要）：
- 有明確標記的數字是門檻：超篩、超篩級分、超篩一/二、最低、門檻、「要 N」、「…才會過」、
  kind 不是 self 時的「通過分數」、緊接在「沒過／未通過…」後面、只含一個數字的括號。
- 「進超篩」：自己在前一階段剛好卡在門檻上 → 同時記成自己的總和與該階段門檻。
- 沒有標記的數字：kind=over/min 且內文像校系資料（沒講自己有沒有過）→ 門檻；
  其餘當成填寫者自己的分數。kind=None 時分不清的情況會降低信心分數。
- 沒寫科目時 subj 一律是 None；context_subjects 只用來把「數」對應到數A 或數B。

命令列：
    python tools/parse_scores.py "英+數A=27進超篩"
    python tools/parse_scores.py "41" --kind 超篩級分 --subjects 國英數A自 --why
"""
from __future__ import annotations

import json
import re
import sys
import unicodedata
from collections import Counter
from dataclasses import dataclass, field

__all__ = [
    "SUBJECTS",
    "normalize_subject",
    "parse_subjects",
    "parse_kind",
    "parse_scores",
    "explain_scores",
]

SUBJECTS = ["國", "英", "數A", "數B", "自", "社"]

# 輸出排序用：除了正規科目，還有兩個「不確定是哪一種數學」的代號
#   "數A/B"：數A 或數B 擇一（校系兩種都收，或填寫者寫「數A/B」）
#   "數"   ：只寫「數」「數學」，無法判斷是數A 還是數B
_ORDER = ["國", "英", "數A", "數B", "數A/B", "數", "自", "社"]
_RANK = {s: i for i, s in enumerate(_ORDER)}

_KINDS = ("self", "over", "min")

# 單一「未知科目組合」的總和上限：數A、數B 同一節只能考一科，最多 5 科 × 15
_MAX_UNKNOWN_SUM = 75

# ---------------------------------------------------------------------------
# 信心分數扣分表（集中在這裡，方便日後依人工審核結果調整）
# ---------------------------------------------------------------------------
_P_LEFTOVER = 0.3           # 有吃不下的文字
_P_REJECT = 0.4             # 有超出範圍而被拒絕的數字
_P_MATH_UNRESOLVED = 0.25   # 只寫「數」，無法判斷數A/數B
_P_MATH_EITHER = 0.1        # 自己的單科寫成「數A/B」
_P_SMALL_SUM = 0.3          # 多科總和卻 ≤ 15（例如「國英社15」），很可疑
_P_BOTH_MATH = 0.3          # 自己同時有數A 和數B 的單科級分（同一節只能考一科）
_P_INCONSISTENT = 0.3       # 自己的單科加起來 ≠ 自己寫的總和
_P_DUPLICATE = 0.3          # 同一科寫了兩個不同的級分
_P_ROLE_AMBIGUOUS = 0.3     # 沒標記的數字與門檻並列、又沒講有沒有過，分不清是誰的分數
_P_PASSSCORE_NO_KIND = 0.3  # 「通過分數」但不知道是自己的還是校系的
_P_KIND_CONFLICT = 0.25     # 「此分數屬於哪一種」與內文矛盾
_P_KIND_NARRATIVE = 0.2     # 依 kind 把沒標記的數字當門檻，但內文又在講自己有沒有過
_P_MULTI_MULTIPLIER = 0.1   # 出現兩個不同的倍率
_P_PASS_AND_FAIL = 0.1      # 同時出現通過與沒過
_CAP_BARE_NO_KIND = 0.5     # 只有裸數字、又不知道 kind
_CONF_NO_SCORES = 0.3       # 只有通過與否／倍率，沒有任何級分


# ---------------------------------------------------------------------------
# 文字正規化
# ---------------------------------------------------------------------------
# NFKC 會把全形數字、英文字母與標點轉成半形（（）→ ()、：→ :、，→ , …）
_BRACKETS = str.maketrans({"【": "(", "】": ")", "[": "(", "]": ")", "〔": "(", "〕": ")"})


def _norm(text) -> str:
    if text is None:
        return ""
    s = unicodedata.normalize("NFKC", str(text))
    return s.translate(_BRACKETS).strip()


_CN_NUM = {"一": 1, "二": 2, "兩": 2, "三": 3, "四": 4, "五": 5,
           "六": 6, "七": 7, "八": 8, "九": 9, "十": 10}


def _is_stage(x) -> bool:
    return isinstance(x, str) and (x == "ratio" or x.startswith("over"))


# ---------------------------------------------------------------------------
# 科目
# ---------------------------------------------------------------------------
_MATH_LETTER = {"a": "A", "甲": "A", "b": "B", "乙": "B"}
_RE_MATH_COMPOUND = re.compile(
    r"數學?([AaBb甲乙])(?:(?:/|或|or|\||、)(?:數學?)?([AaBb甲乙]))?")
_RE_SIMPLE_SUBJ = [
    (re.compile(r"國(?:文|語文?|綜)?"), "國"),
    (re.compile(r"英(?:文|語)?"), "英"),
    (re.compile(r"自(?:然)?"), "自"),
    (re.compile(r"社(?:會)?"), "社"),
    (re.compile(r"數(?:學)?"), "數"),
]


def normalize_subject(token: str) -> str | None:
    """單一科目寫法 → 正規代號。

    國文/國→"國"、英文/英→"英"、數A/數a/數學A/數甲→"數A"、數B/數b/數學B/數乙→"數B"、
    自然/自→"自"、社會/社→"社"；只寫數/數學→"數"（不確定）；
    數A/B、數a/b、數A或數B→"數A/B"（擇一）；其他→None。
    """
    s = re.sub(r"\s+", "", _norm(token))
    if not s:
        return None
    m = _RE_MATH_COMPOUND.fullmatch(s)
    if m:
        letters = {_MATH_LETTER[g.lower()] for g in m.groups() if g}
        if letters == {"A", "B"}:
            return "數A/B"
        return "數" + letters.pop()
    for rx, canon in _RE_SIMPLE_SUBJ:
        if rx.fullmatch(s):
            return canon
    return None


def _canon_list(subjs) -> list[str]:
    """去重、數A+數B 合併成「數A/B」、依正規順序排序。"""
    out = []
    for s in subjs:
        if s and s not in out:
            out.append(s)
    if "數A" in out and "數B" in out:
        out = [s for s in out if s not in ("數A", "數B")]
        if "數A/B" not in out:
            out.append("數A/B")
    if "數" in out and any(s in out for s in ("數A", "數B", "數A/B")):
        out.remove("數")
    return sorted(out, key=lambda s: _RANK.get(s, 99))


# ---------------------------------------------------------------------------
# 斷詞
# ---------------------------------------------------------------------------
_OVERWORD = r"(?:超額篩選|超額篩|超額|超篩選|超篩)"

# 順序就是優先順序：同一個位置由第一個對上的規則吃掉
_TOKEN_SPECS = [
    ("WS", r"\s+"),
    ("YEAR", r"1\d{2}\s*(?:學年度|學年|年)"),
    ("NOTE", r"(?:擇一)?過標|[頂前均後底]標|英聽\s*[A-Fa-f]\s*級?"),
    ("NOTENTER", r"(?:沒有?|未)進(?:入|到)?" + _OVERWORD),
    ("ENTER", r"有?進(?:入|到)?了?" + _OVERWORD
     + r"(?:第?(?P<n>[一二三四五])|(?P<d>[1-5])(?!\d))?"),
    ("OVERN", r"第(?P<n>[一二三四五])(?:次|關|階段?)" + _OVERWORD),
    ("OVERN", _OVERWORD + r"\s*第?\s*(?P<n>[一二三四五])(?:次|關|階段?)?"),
    ("OVERN", _OVERWORD + r"\s*第?(?P<d>[1-5])(?!\d)(?:次|關|階段?)?"
     r"(?=\s*[:;,=、)]|\s*[國英數自社]|\s*$)"),
    ("OVER", _OVERWORD + r"(?:的)?(?:級分|分數|門檻|標準|總和|總分|分)?"),
    ("FILLER", r"超過"),
    ("FIRSTSTAGE", r"第?[一二]階(?:段)?(?:篩選)?"),
    ("MIN", r"最低(?:通過)?(?:的)?(?:標準|級分|分數|門檻|總和|總分|分)?|通過標準"),
    ("PASSSCORE", r"通過(?:的)?(?:分數|級分|總分|總和)"),
    ("THRESH", r"門檻|標準"),
    ("WOULD", r"才(?:會|能|可以|可)(?:通)?過"),
    ("FAIL", r"沒有通過|沒通過|未通過|不通過|沒有過|沒過|未過|被刷(?:掉|了)?|刷掉|落榜|沒上|掉了|掉"),
    ("PASS", r"通過了?|過了|有過|過關|有上|上了|錄取|(?:剛好|低空|才)(?:通)?過"),
    ("RATIO", r"倍率(?:篩選|篩)?|倍篩"),
    ("MULT", r"(?:(?P<m>10|[1-9](?:\.5)?)(?![\d.])|(?P<c>[一二兩三四五六七八九十]))"
             r"\s*倍(?:率)?(?:篩選|篩)?"),
    ("NEED", r"需要|需|要|至少"),
    ("SUBJ", r"數學?\s*[AaBb甲乙](?:\s*(?:/|或|or|\|)\s*(?:數學?)?\s*[AaBb甲乙](?![A-Za-z]))?"),
    ("SUBJ", r"數學|數"),
    ("FILLER", r"自己|本人"),  # 要排在「自」前面
    ("SUBJ", r"國語文|國文|國語|國綜|國"),
    ("SUBJ", r"英文|英語|英"),
    ("SUBJ", r"自然|自"),
    ("SUBJ", r"社會|社"),
    ("NUM", r"\d+(?:\.\d+)?"),
    ("PASS", r"過(?!標)"),  # 單獨的「過」優先度最低
    ("ASSIGN", r"[=:]|是|為"),
    ("SUMWORD", r"總和|總分|加總|合計|加起來|總計|共"),
    ("JOIN", r"[+、/&]|和|及|跟|與|加"),
    ("FILLER", r"級分|分數|級|分|科|篩選|篩|以上|左右|大約|約|我的|我|的|有|在|了|但是|但|"
               r"而且|結果|成績|剛好|只有|只|一樣|啦|喔|哦"),
    ("SEP", r"[,;.。!?~\-*…|'\"「」『』<>《》·]"),
]
_TOKEN_RES = [(k, re.compile(p)) for k, p in _TOKEN_SPECS]

# 不影響「前一個有意義的詞」判斷的詞類
_INSIG = {"WS", "SEP", "FILLER", "JOIN", "ASSIGN", "SUMWORD", "YEAR",
          "FIRSTSTAGE", "LP", "RP", "NOTE"}


@dataclass
class _Tok:
    kind: str
    text: str
    start: int
    end: int
    paren: bool
    val: object = None
    pid: int | None = None   # 所在最外層括號的左括號位置


@dataclass
class _Item:
    subj: list | None       # 科目清單；裸數字為 None
    value: object           # int（小數會被拒絕）
    start: int
    end: int
    paren: bool
    raw: str
    pid: int | None = None
    stage: str | None = None   # 前置標記給的階段
    cut: bool = False          # 明確標記為門檻
    passscore: bool = False    # 「通過分數」
    tie: str | None = None     # 「進超篩」：自己剛好卡在這個階段的門檻上
    assign: bool = False       # 科目與數字之間有「=」「:」（「數A=13」多半是校系資料）


def _tok_val(kind, m):
    g = m.groupdict()
    if kind == "SUBJ":
        return normalize_subject(m.group(0))
    if kind == "NUM":
        t = m.group(0)
        return int(t) if t.isdigit() else float(t)
    if kind == "MULT":
        if g.get("c"):
            return _CN_NUM[g["c"]]
        v = float(g["m"])
        return int(v) if v.is_integer() else v
    if kind == "OVERN":
        n = _CN_NUM[g["n"]] if g.get("n") else int(g["d"])
        return f"over{n}"
    if kind == "OVER":
        return "over"
    if kind == "ENTER":
        if g.get("n"):
            return _CN_NUM[g["n"]]
        if g.get("d"):
            return int(g["d"])
        return None
    return None


def _paren_pairs(s: str) -> dict:
    stack, pairs = [], {}
    for i, ch in enumerate(s):
        if ch == "(":
            stack.append(i)
        elif ch == ")" and stack:
            pairs[stack.pop()] = i
    return pairs


def _tokenize(s: str):
    """回傳 (tokens, 括號註記)。不成對的括號當成一般標點。"""
    pairs = _paren_pairs(s)
    matched = set(pairs) | set(pairs.values())
    inside = [False] * len(s)
    for a, b in pairs.items():
        for x in range(a + 1, b):
            inside[x] = True
    # 最外層括號：內容 → 註記；範圍內每個字元記下屬於哪一組括號
    owner: list[int | None] = [None] * len(s)
    notes = []
    for a, b in sorted(pairs.items()):
        if not inside[a]:
            for x in range(a, b + 1):
                owner[x] = a
            content = s[a + 1:b].strip()
            if content:
                notes.append((a, content))

    toks: list[_Tok] = []
    pos = 0
    while pos < len(s):
        ch = s[pos]
        if ch in "()":
            kind = ("LP" if ch == "(" else "RP") if pos in matched else "SEP"
            toks.append(_Tok(kind, ch, pos, pos + 1, inside[pos], pid=owner[pos]))
            pos += 1
            continue
        for kind, rx in _TOKEN_RES:
            m = rx.match(s, pos)
            if m and m.end() > pos:
                toks.append(_Tok(kind, m.group(0), pos, m.end(), inside[pos],
                                 _tok_val(kind, m), pid=owner[pos]))
                pos = m.end()
                break
        else:
            last = toks[-1] if toks else None
            if last and last.kind == "UNK" and last.end == pos and last.paren == inside[pos]:
                last.text += ch
                last.end = pos + 1
            else:
                toks.append(_Tok("UNK", ch, pos, pos + 1, inside[pos], pid=owner[pos]))
            pos += 1
    return toks, notes


# ---------------------------------------------------------------------------
# 採計科目、分數種類
# ---------------------------------------------------------------------------
def parse_subjects(text: str) -> list[str]:
    """「當年採計科目」欄 → 正規科目清單（依 SUBJECTS 順序）。

    "國英數A自"→["國","英","數A","自"]；"英/數A+自"→["英","數A","自"]；
    "國英數a數b（擇一過標）社"→["國","英","數A/B","社"]。
    數A 與數B 同一節考試、只能擇一，所以兩者都出現時合併成 "數A/B"。
    """
    s = _norm(text)
    if not s:
        return []
    toks, _ = _tokenize(s)
    return _canon_list(t.val for t in toks if t.kind == "SUBJ")


def parse_kind(text: str) -> str | None:
    """「此分數屬於哪一種」欄 → "self" / "over" / "min" / None。"""
    s = re.sub(r"\s+", "", _norm(text)).lower()
    if not s:
        return None
    if s in _KINDS:
        return s
    if "超篩" in s or "超額" in s:
        return "over"
    if "最低" in s:
        return "min"
    if any(w in s for w in ("自己", "我的", "本人", "個人", "我")):
        return "self"
    return None


def _norm_kind(kind) -> str | None:
    if kind is None:
        return None
    if kind in _KINDS:
        return kind
    return parse_kind(kind)


def _norm_ctx(ctx) -> list[str] | None:
    if ctx is None:
        return None
    if isinstance(ctx, str):
        return parse_subjects(ctx)
    return _canon_list(normalize_subject(c) or c for c in ctx)


# ---------------------------------------------------------------------------
# 成績解析：第一步，逐詞掃描成「數值項目」與旗標
# ---------------------------------------------------------------------------
@dataclass
class _Scan:
    items: list = field(default_factory=list)
    leftover: list = field(default_factory=list)     # [(位置, 文字)]
    notes: list = field(default_factory=list)        # [(位置, 文字)]
    mults: list = field(default_factory=list)
    fail_seen: bool = False
    pass_seen: bool = False
    would_seen: bool = False
    fail_at: str | None = None
    paren_after_fail: dict = field(default_factory=dict)  # 括號 pid → 是否緊接在「沒過」後面
    math_in_text: set = field(default_factory=set)


def _scan(s: str, toks: list) -> _Scan:
    sc = _Scan()
    n = len(toks)
    items = sc.items
    # 前置標記（超篩、最低、要、通過分數、倍率…）等待套用到下一個數值
    pend = {"stage": None, "cut": False, "passscore": False, "owner": None, "active": False}
    st = {"prev": None, "prev_idx": None, "fail_idx": None}

    def clear_pend():
        pend.update(stage=None, cut=False, passscore=False, owner=None, active=False)

    def set_pend(stage=None, cut=False, passscore=False):
        if not pend["active"]:
            pend["owner"] = items[-1] if (st["prev"] == "ITEM" and items) else None
            pend["active"] = True
        if stage is not None:
            pend["stage"] = stage
        pend["cut"] = pend["cut"] or cut
        pend["passscore"] = pend["passscore"] or passscore

    def set_fail_at(value, idx):
        if sc.fail_at is None:
            sc.fail_at = value
            st["fail_idx"] = idx

    def new_item(subj, num_tok, start, assign=False):
        it = _Item(subj=subj, value=num_tok.val, start=start, end=num_tok.end,
                   paren=num_tok.paren, raw=s[start:num_tok.end], pid=num_tok.pid,
                   stage=pend["stage"], cut=pend["cut"], passscore=pend["passscore"],
                   assign=assign)
        clear_pend()
        items.append(it)
        return it

    def next_sig(j):
        while j < n and toks[j].kind in _INSIG:
            j += 1
        return toks[j].kind if j < n else None

    i = 0
    while i < n:
        t = toks[i]
        k = t.kind
        if k == "SUBJ" and t.val in ("數A", "數B"):
            sc.math_in_text.add(t.val)

        if k == "SUBJ":
            # 收集連續的科目（中間可以有空白、+、/、、）
            group, last, j = [t], i, i + 1
            while j < n and toks[j].paren == t.paren:
                tj = toks[j]
                if tj.kind == "SUBJ":
                    if tj.val in {g.val for g in group}:
                        break
                    if tj.val in ("數A", "數B"):
                        sc.math_in_text.add(tj.val)
                    group.append(tj)
                    last = j
                    j += 1
                elif tj.kind in ("WS", "JOIN"):
                    j += 1
                else:
                    break
            # 往後找數值：中間可以有 = : 要 總和 等
            k2, need, assign = last + 1, False, False
            while k2 < n and toks[k2].paren == t.paren and toks[k2].kind in (
                    "WS", "ASSIGN", "NEED", "SUMWORD", "FILLER", "JOIN"):
                need = need or toks[k2].kind == "NEED"
                assign = assign or toks[k2].kind == "ASSIGN"
                k2 += 1
            subj_vals = [g.val for g in group]
            if k2 < n and toks[k2].kind == "NUM" and toks[k2].paren == t.paren:
                it = new_item(subj_vals, toks[k2], t.start, assign)
                it.cut = it.cut or need
                st["prev"], st["prev_idx"] = "ITEM", k2
                i = k2 + 1
                continue
            if k2 < n and toks[k2].kind == "MULT":
                # 「英4倍」：描述倍率篩選的科目與倍率，不是分數
                sc.mults.append(toks[k2].val)
                st["prev"], st["prev_idx"] = "MULT", k2
                i = k2 + 1
                continue
            # 沒有數值的科目
            if len(group) == 1 and (st["prev"] == "FAIL" or next_sig(last + 1) == "FAIL"):
                set_fail_at(subj_vals[0], last)        # 「掉數學」「數學沒過」
            elif (t.paren and items and st["prev"] == "ITEM" and items[-1].subj is None
                  and all(x.kind in ("LP", "WS") for x in toks[st["prev_idx"] + 1:i])):
                items[-1].subj = subj_vals              # 「53（國英數A自）」
            elif not t.paren:
                sc.leftover.append((t.start, s[t.start:toks[last].end]))
            st["prev"], st["prev_idx"] = "SUBJ", last
            i = last + 1
            continue

        if k == "NUM":
            new_item(None, t, t.start)
            st["prev"], st["prev_idx"] = "ITEM", i
            i += 1
            continue

        if k == "LP" and t.pid == t.start:
            sc.paren_after_fail[t.pid] = (
                st["fail_idx"] is not None and st["prev_idx"] == st["fail_idx"])
        elif k in ("OVER", "OVERN"):
            if st["prev"] == "FAIL":
                set_fail_at(t.val, i)                 # 「沒過超篩」
            set_pend(stage=t.val, cut=True)
        elif k == "MIN":
            stage = pend["stage"] if (pend["stage"] or "").startswith("over") else "min"
            set_pend(stage=stage, cut=True)
        elif k == "THRESH":
            set_pend(cut=True)
        elif k == "PASSSCORE":
            set_pend(passscore=True)
        elif k in ("RATIO", "MULT"):
            if k == "MULT":
                sc.mults.append(t.val)
            if st["prev"] == "FAIL":
                set_fail_at("ratio", i)               # 「未通過四倍率篩選」
            if pend["stage"] is None:
                set_pend(stage="ratio")
        elif k == "ENTER":
            target = t.val
            tie_stage = "ratio" if target in (None, 1) else f"over{target - 1}"
            if st["prev"] == "ITEM" and items and items[-1].tie is None:
                items[-1].tie = items[-1].stage or tie_stage
        elif k == "NOTENTER":
            sc.fail_seen = True
            st["fail_idx"] = i
            set_fail_at("ratio", i)
        elif k == "FAIL":
            sc.fail_seen = True
            st["fail_idx"] = i
            if _is_stage(pend["stage"]):
                set_fail_at(pend["stage"], i)         # 「超篩沒過」「倍率沒過」
            clear_pend()
        elif k == "PASS":
            sc.pass_seen = True
            clear_pend()
        elif k == "WOULD":
            sc.would_seen = True                      # 「…才會過」＝沒過，前面的數字是門檻
            if st["prev"] == "ITEM" and items:
                it = items[-1]
                if it.tie is None:
                    it.cut = True
                if _is_stage(it.stage):
                    set_fail_at(it.stage, i)
            clear_pend()
        elif k == "NEED":
            set_pend(cut=True)
        elif k == "NOTE":
            if not t.paren:
                sc.notes.append((t.start, t.text))
        elif k == "UNK":
            if not t.paren:
                sc.leftover.append((t.start, t.text))

        if k not in _INSIG:
            st["prev"], st["prev_idx"] = k, i
        i += 1

    # 沒被下一個數值用掉的標記，若緊跟在某個數值後面，就往回套用（例如「53 超篩」）
    if pend["active"] and pend["owner"] is not None:
        o = pend["owner"]
        if not (o.cut or o.tie or o.stage or o.passscore):
            o.stage, o.cut, o.passscore = pend["stage"], pend["cut"], pend["passscore"]
    return sc


# ---------------------------------------------------------------------------
# 成績解析：第二步，決定每個數值的角色並計算信心分數
# ---------------------------------------------------------------------------
def _empty() -> dict:
    return {
        "scores": {},
        "sums": [],
        "cutoffs": [],
        "passed": None,
        "fail_at": None,
        "multiplier": None,
        "notes": [],
        "leftover": "",
        "confidence": 0.0,
    }


def _clean_piece(t: str) -> str:
    return re.sub(r"^[\W_]+|[\W_]+$", "", t)


def _math_target(text_variants: set, ctx: list | None) -> str | None:
    """把只寫「數」的科目對應到數A 或數B：先看內文有沒有明確寫出唯一一種，再看採計科目。"""
    if len(text_variants) == 1:
        return next(iter(text_variants))
    if ctx and "數A/B" not in ctx:
        found = {s for s in ctx if s in ("數A", "數B")}
        if len(found) == 1:
            return found.pop()
    return None


def _in_range(subj, value) -> bool:
    if not isinstance(value, int) or value < 0:
        return False
    if subj is None:
        return value <= _MAX_UNKNOWN_SUM
    return value <= 15 * len(subj)


def explain_scores(text: str, kind: str | None = None,
                   context_subjects: list[str] | None = None) -> tuple[dict, list[str]]:
    """同 parse_scores，但另外回傳扣信心分數的原因（給人工審核看）。"""
    res = _empty()
    s = _norm(text)
    kind = _norm_kind(kind)
    ctx = _norm_ctx(context_subjects)
    if not s:
        return res, ["空白輸入"]

    toks, paren_notes = _tokenize(s)
    sc = _scan(s, toks)
    reasons: list[str] = []
    penalty = 0.0
    leftover = list(sc.leftover)
    fail_at = sc.fail_at
    passed = False if (sc.fail_seen or sc.would_seen) else (True if sc.pass_seen else None)

    target = _math_target(sc.math_in_text, ctx)   # 「數」要對應到的數A／數B（可能是 None）

    # --- 數值範圍檢查（先把科目清單正規化：數A+數B 合併、「數」解析後去重，科目數可能變少）---
    valid: list[_Item] = []
    for it in sc.items:
        if it.subj is not None:
            it.subj = _canon_list(target if (x == "數" and target) else x for x in it.subj)
        if _in_range(it.subj, it.value):
            valid.append(it)
        else:
            leftover.append((it.start, it.raw))
            penalty += _P_REJECT
            reasons.append(f"數值超出範圍而拒絕：{it.raw}")

    # --- 決定每個數值是自己的分數還是門檻 ---
    per_paren = Counter(it.pid for it in valid if it.pid is not None)

    def after_fail_paren(it):
        # 「沒過（英=14）」「未通過四倍率篩選（英=14）」：緊接在沒過後面、只含一個數字的括號
        return (it.pid is not None and passed is False and per_paren[it.pid] == 1
                and sc.paren_after_fail.get(it.pid, False))

    def marked(it):
        return bool(it.cut or it.tie or it.passscore or after_fail_paren(it))

    explicit_cut = any(it.cut or it.tie or (it.passscore and kind != "self")
                       or after_fail_paren(it) for it in valid)
    over_cut_pos = [it.start for it in valid if it.cut and (it.stage or "").startswith("over")]
    first_over_pos = min(over_cut_pos) if over_cut_pos else None
    # 「國14 英13 數A12 自15」這種兩科以上、沒有「=」的單科清單，視為填寫者自己的成績單
    profile = [it for it in valid
               if it.subj and len(it.subj) == 1 and not marked(it) and not it.assign]
    is_profile = len(profile) >= 2

    def chain_stage(it, default):
        # 在第一個超篩門檻之前的校系資料，屬於倍率篩選階段
        return "ratio" if first_over_pos is not None and it.start < first_over_pos else default

    own_singles: list[tuple[str, int]] = []
    own_sums: list[dict] = []
    cuts: list[dict] = []
    ambiguous_own = False
    passscore_self = False
    bare_own_no_kind = False
    kind_flipped = False

    def add_own(subj, value, stage=None):
        if subj is not None and len(subj) == 1:
            own_singles.append((subj[0], value))
        else:
            own_sums.append({"subj": subj, "value": value, "stage": stage})

    def add_cut(subj, value, stage):
        cuts.append({"subj": subj, "value": value, "stage": stage})

    for it in valid:
        subj = it.subj
        if it.tie:
            add_own(subj, it.value, it.tie)
            add_cut(subj, it.value, it.tie)
        elif it.passscore and not it.cut:
            if kind == "self":
                add_own(subj, it.value)
                passscore_self = True
            else:
                add_cut(subj, it.value, "over" if kind == "over" else "min")
                if kind is None:
                    penalty += _P_PASSSCORE_NO_KIND
                    reasons.append("「通過分數」沒有 kind，當成校系最低通過分數")
        elif it.cut:
            add_cut(subj, it.value, it.stage)
        elif after_fail_paren(it):
            add_cut(subj, it.value, it.stage or (fail_at if _is_stage(fail_at) else None))
        elif subj is None:
            if kind in ("over", "min"):
                add_cut(None, it.value, it.stage or chain_stage(it, kind))
            else:
                add_own(None, it.value, it.stage)
                if kind is None:
                    bare_own_no_kind = True
        else:
            own_like = len(subj) == 1 and is_profile and not it.assign
            if (kind in ("over", "min") and not own_like
                    and (passed is None or not explicit_cut)):
                # kind 說這是超篩／最低級分，內文又像校系資料 → 門檻
                add_cut(subj, it.value, it.stage or chain_stage(it, kind))
                kind_flipped = kind_flipped or passed is not None
            else:
                add_own(subj, it.value, it.stage)
                if not own_like:
                    ambiguous_own = True

    if passscore_self and passed is None:
        passed = True

    # --- 「數」→ 數A/數B ---
    math_unresolved = False

    def resolve(sub):
        nonlocal math_unresolved
        if sub == "數":
            if target:
                return target
            math_unresolved = True
        return sub

    def resolve_list(lst):
        return None if lst is None else _canon_list(resolve(x) for x in lst)

    scores: dict = {}
    for sub, v in own_singles:
        key = resolve(sub)
        if key == "數A/B" and target:
            key = target
        if key in scores and scores[key] != v:
            penalty += _P_DUPLICATE
            reasons.append(f"{key} 出現兩個不同的級分：{scores[key]}、{v}")
            continue
        scores[key] = v
    scores = {k: scores[k] for k in sorted(scores, key=lambda x: _RANK.get(x, 99))}

    def dedupe(lst):
        out = []
        for d in lst:
            d = {"subj": resolve_list(d["subj"]), "value": d["value"], "stage": d["stage"]}
            if d not in out:
                out.append(d)
        return out

    sums = dedupe(own_sums)
    cutoffs = dedupe(cuts)
    if isinstance(fail_at, str) and not _is_stage(fail_at):
        fail_at = resolve(fail_at)

    # --- 信心分數 ---
    if math_unresolved:
        penalty += _P_MATH_UNRESOLVED
        reasons.append("只寫「數」，無法判斷是數A 還是數B")
    if "數A/B" in scores:
        penalty += _P_MATH_EITHER
        reasons.append("自己的數學級分寫成「數A/B」，不知道考哪一科")
    if "數A" in scores and "數B" in scores:
        penalty += _P_BOTH_MATH
        reasons.append("同時有數A 和數B 的單科級分（同一節只能考一科），其中可能是標準或門檻")
    for d in sums + cutoffs:
        if d["subj"] and len(d["subj"]) >= 2 and d["value"] <= 15:
            penalty += _P_SMALL_SUM
            reasons.append(f"{'+'.join(d['subj'])} 總和只有 {d['value']}，看起來像單科級分")
    for d in sums:
        if d["subj"] and len(d["subj"]) >= 2 and all(x in scores for x in d["subj"]):
            total = sum(scores[x] for x in d["subj"])
            if total != d["value"]:
                penalty += _P_INCONSISTENT
                reasons.append(f"單科加總 {total} 與寫的總和 {d['value']} 不一致")
    if kind != "self" and cutoffs and ambiguous_own and passed is None:
        penalty += _P_ROLE_AMBIGUOUS
        reasons.append("沒標記的數字與門檻並列、又沒寫有沒有過，分不清是自己的還是校系的")
    if kind_flipped:
        penalty += _P_KIND_NARRATIVE
        reasons.append("依 kind 把沒標記的數字當門檻，但內文在講自己有沒有過")
    if kind in ("over", "min") and not cutoffs and (scores or sums):
        penalty += _P_KIND_CONFLICT
        reasons.append(f"kind={kind}，內文卻只有自己的分數")
    if kind == "self" and cutoffs and not scores and not sums:
        penalty += _P_KIND_CONFLICT
        reasons.append("kind=self，內文卻只有門檻")
    if len(set(sc.mults)) > 1:
        penalty += _P_MULTI_MULTIPLIER
        reasons.append(f"出現多個倍率：{sc.mults}")
    if sc.pass_seen and (sc.fail_seen or sc.would_seen):
        penalty += _P_PASS_AND_FAIL
        reasons.append("同時出現通過與沒過")

    left = " ".join(p for p in (_clean_piece(x) for _, x in sorted(leftover)) if p)
    if left:
        penalty += _P_LEFTOVER
        reasons.append(f"有吃不下的文字：{left}")

    if scores or sums or cutoffs:
        conf = 1.0 - penalty
        if bare_own_no_kind:
            conf = min(conf, _CAP_BARE_NO_KIND)
            reasons.append("只有沒標科目的數字、又不知道 kind，無法判斷是誰的分數")
    elif not left and (passed is not None or fail_at or sc.mults):
        conf = _CONF_NO_SCORES
        reasons.append("只有通過與否或倍率，沒有任何級分")
    else:
        conf = 0.0
        reasons.append("沒有解析出任何級分")

    res.update(
        scores=scores,
        sums=sums,
        cutoffs=cutoffs,
        passed=passed,
        fail_at=fail_at,
        multiplier=sc.mults[0] if sc.mults else None,
        notes=[x for _, x in sorted(paren_notes + sc.notes)],
        leftover=left,
        confidence=round(max(0.0, min(1.0, conf)), 2),
    )
    return res, reasons


def parse_scores(text: str, kind: str | None = None,
                 context_subjects: list[str] | None = None) -> dict:
    """「成績」欄自由文字 → 結構化 dict（鍵見模組說明）。

    kind：「此分數屬於哪一種」（"self" / "over" / "min" / None，也可直接給欄位原文）。
      用來判斷沒有標記的數字：over → 超篩門檻、min → 最低門檻、self → 自己的分數。
    context_subjects：「當年採計科目」（清單或原文）。只用來把「數」對應到數A 或數B，
      不會拿來補沒寫出的科目（沒寫科目時 subj 一律是 None）。
    """
    return explain_scores(text, kind, context_subjects)[0]


# ---------------------------------------------------------------------------
# 命令列
# ---------------------------------------------------------------------------
def main(argv=None) -> int:
    import argparse

    for stream in (sys.stdout, sys.stderr):
        try:
            stream.reconfigure(encoding="utf-8")
        except (AttributeError, ValueError):
            pass
    ap = argparse.ArgumentParser(description="解析成績欄自由文字，輸出 JSON")
    ap.add_argument("text", nargs="+", help="成績欄原文")
    ap.add_argument("--kind", help="「此分數屬於哪一種」欄原文，或 self / over / min")
    ap.add_argument("--subjects", help="「當年採計科目」欄原文，例如 國英數A自")
    ap.add_argument("--why", action="store_true", help="在 stderr 列出扣信心分數的原因")
    args = ap.parse_args(argv)

    result, reasons = explain_scores(" ".join(args.text), args.kind, args.subjects)
    print(json.dumps(result, ensure_ascii=False, indent=2))
    if args.why:
        for r in reasons:
            print("- " + r, file=sys.stderr)
    return 0


if __name__ == "__main__":
    sys.exit(main())
