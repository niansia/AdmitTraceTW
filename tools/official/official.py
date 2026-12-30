"""甄選會「各校系篩選標準一覽表」圖片 → data/official/<學年度>.csv

    python tools/official/official.py 115              # 處理 data/official_raw/115/ 底下所有圖片
    python tools/official/official.py 115 台灣大學.png  # 只處理指定檔案（合併進既有結果）
    python tools/official/official.py 115 --rebuild    # 不重新辨識，只套用人工修正重建 CSV

每一列（校系）輸出：代碼、校名、系名、性別要求、名額、檢定、倍率、各篩選順序的最低級分、有沒有超篩（*）。

辨識流程（Windows 內建 OCR，見 ocr.ps1）：
  1. 三種讀法：整列排成長條（兩種放大倍數）、同一欄的格子上下疊成一張。
  2. 每一格加權投票；「合理」要看前後文（例如篩選順序的科目要和倍率推出來的一致）。
  3. 沒有共識的格子單獨切出來，用多種放大倍數、兩行的拆成單行，再辨識一次投票（補救）。
  4. 「--」「*」用筆畫形狀判斷，不靠 OCR。
自動檢查：檢定值合法、倍率是數字、由倍率推出的篩選順序（倍率高的先篩、同倍率合併）和表上一致、
級分在合理範圍、括號成對。沒通過的列標 review；投票沒有共識的格子記在 uncertain。
人工確認後的修正寫在 data/official/fixes/<學年度>.csv（以「圖檔＋列序號＋格子」為單位，見 load_fixes）。
核對用的對照圖用 proof.py 產生。
"""
from __future__ import annotations

import json
import re
import subprocess
import sys
import tempfile
from collections import Counter, defaultdict
from pathlib import Path

import numpy as np
from PIL import Image

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
sys.path.insert(0, str(Path(__file__).resolve().parent))
from common import DATA, combo_key, read_csv, sort_subjects, write_csv  # noqa: E402
from parse_scores import parse_subjects  # noqa: E402
from table import (DARK, INK, fill_cells, fill_column_stacks, find_rows, guillotine, load_gray,  # noqa: E402
                   make_column_stacks, make_rect_strips, make_strips, rect_symbol, symbol, _lines_to_text)

OCR_PS1 = Path(__file__).with_name("ocr.ps1")
SUBJ_COLS = ["國", "英", "數A", "數B", "社", "自"]
CHECK_COLS = SUBJ_COLS + ["英聽"]
MULT_COLS = SUBJ_COLS + ["組合"]
CHECK_VALUES = {"頂標", "前標", "均標", "後標", "底標"}
LISTEN_VALUES = {"A", "B", "C", "F", "A級", "B級", "C級", "F級"}
NUMERALS = ["一", "二", "三", "四", "五", "六", "七", "八", "九", "十", "十一", "十二"]
FIELDS = ["year", "school_code", "school", "code", "gender", "name", "quota", "check", "mult",
          "steps", "steps_raw", "over", "section", "status", "issues", "uncertain", "source", "row",
          "verified_by", "verified_user"]
STRIP_SCALES = (66, 84)            # 長條圖：讓一行字放大到約 30／38 像素高
RESCUE_SCALES = (0.8, 1.1, 1.4)    # 補救：相對於基準放大倍數
WEIGHTS = {"col": 1.0, "s0": 0.5, "s1": 0.5, "rescue": 1.0}


# ── OCR ───────────────────────────────────────────────────────
def run_ocr(paths, work: Path):
    lst = work / f"list_{len(paths)}.txt"
    lst.write_text("\n".join(str(p) for p in paths), encoding="utf-8")
    out = work / f"ocr_{len(paths)}.json"
    proc = subprocess.run(["powershell", "-NoProfile", "-ExecutionPolicy", "Bypass", "-File", str(OCR_PS1),
                           "-Out", str(out), "-Scale", "1", "-List", str(lst)], capture_output=True)
    if proc.returncode:
        sys.exit("OCR 失敗：\n" + proc.stderr.decode("cp950", "replace"))
    res = json.loads(out.read_text(encoding="utf-8"))
    if isinstance(res, dict):   # 只有一張時 PowerShell 會輸出單一物件
        res = [res]
    return {str(Path(r["path"])).lower(): r for r in res}


def key(path):
    return str(Path(path)).lower()


def binarize(a):
    return np.where(a < INK, 0, 255).astype(np.uint8)


def save_scaled(arr, path, s, pad=16):
    canvas = np.full((arr.shape[0] + pad * 2, arr.shape[1] + pad * 2), 255, np.uint8)
    canvas[pad:pad + arr.shape[0], pad:pad + arr.shape[1]] = arr
    img = Image.fromarray(canvas)
    img.resize((max(1, int(img.width * s)), max(1, int(img.height * s))), Image.LANCZOS).save(path)
    return str(path)


def split_lines(b):
    """格子裡有幾行字：用水平投影找空白。回傳 [(y0, y1)]"""
    ink = (b < 128).sum(axis=1)
    rows = np.where(ink > 0)[0]
    if not len(rows):
        return []
    out, start, prev = [], rows[0], rows[0]
    for y in rows[1:]:
        if y - prev > 2:
            out.append((start, prev + 1))
            start = y
        prev = y
    out.append((start, prev + 1))
    return [ln for ln in out if ln[1] - ln[0] >= 4]


# ── 正規化與合理性 ────────────────────────────────────────────
def norm_text(s: str) -> str:
    s = (s or "").replace("（", "(").replace("）", ")").replace("＋", "+").replace("十", "+")
    # Windows OCR 在這份表上的固定錯字
    for a, b in (("礻土", "社"), ("土會", "社會"), ("鈿", "數B"), ("É", "自"), ("囝", "圖"), ("晢", "哲"),
                 ("芵", "英"), ("數學八", "數學A"), ("數學呂", "數學B"), ("氵炎", "淡")):
        s = s.replace(a, b)
    # 數字旁邊的 I、l、|、! 其實是 1；O、o 其實是 0（例如「數學AI1」→「數學A11」）
    s = re.sub(r"[~～](?=\d)", "1", s)          # 「12」的 1 有時被讀成「~」
    s = re.sub(r"[Il|!][Oo]", "10", s)
    s = re.sub(r"[Il|!](?=\d)|(?<=\d)[Il|!]", "1", s)
    s = re.sub(r"(?<=\d)[Oo]|[Oo](?=\d)", "0", s)
    s = re.sub(r"(?<=\d)[·•‧。，,](?=\d)", ".", s)      # 術科分數的小數點（81·71）
    return s


def norm_number(s: str):
    """倍率：「25·」「2·5」→ 2.5；「10」→ 10。無法判讀回傳 None。"""
    s = s.replace("，", ".").replace(",", ".").replace("·", ".").replace("•", ".").replace("。", ".")
    digits = re.sub(r"[^\d.]", "", s)
    if not digits:
        return None
    if "." in digits:
        d = digits.replace(".", "")
        if len(d) == 2:
            return float(f"{d[0]}.{d[1]}")
        try:
            return float(digits)
        except ValueError:
            return None
    return float(digits)


STEP_RE = re.compile(r"^(.*?)(\d{1,3}(?:\.\d{1,2})?)$")
SUBJ_FULL = {"國文": "國", "英文": "英", "數學A": "數A", "數學B": "數B", "社會": "社", "自然": "自"}
APCS_NAMES = {"APCS識讀": "APCS識讀", "APCS觀念": "APCS識讀", "APCS實作": "APCS實作"}


def step_tokens(label: str, labels=()):
    """篩選順序格子的科目部分 → 科目清單。labels 是這一區表頭出現的術科名稱（主修、素描…）。"""
    lab = label.replace("(", "").replace(")", "").upper().replace("APCS", "APCS")
    lab = lab.replace("實作", "實作")
    out = []
    for tok in [x for x in lab.split("+") if x]:
        if tok.endswith("識讀") or tok.endswith("觀念"):
            tok = "APCS識讀"
        elif tok.endswith("實作"):
            tok = "APCS實作"
        if tok in SUBJ_FULL:
            out.append(SUBJ_FULL[tok])
        elif tok in APCS_NAMES:
            out.append(APCS_NAMES[tok])
        elif tok in labels:
            out.append("術科" + tok)
        else:
            subj = parse_subjects(tok)
            if not subj:
                return None
            out += subj
    return out or None


def parse_step(raw: str, labels=()):
    """「國英數B社43」「(英文+數學A+自然)41」「主修81.71」「(APCS識讀+APCS實作)4」→ (科目清單, 分數)"""
    raw = norm_text(raw)
    m = STEP_RE.match(raw)
    if not m:
        return None, None
    label, value = m.group(1), float(m.group(2))
    value = int(value) if value.is_integer() else value
    subj = step_tokens(label, labels)
    if not subj:
        return None, value
    xue = [s for s in subj if not s.startswith(("術科", "APCS"))]
    return sort_subjects(xue) + [s for s in subj if s.startswith(("術科", "APCS"))], value


LABEL_BASE = r"(?:APCS|CS)?(?:識讀|觀念|實作)|數學[AB]|國文|英文|社會|自然|數[AB]|[國英社自()+]"


def label_clean(v, labels=()):
    """篩選順序的格子只能有科目名稱、括號、加號，最後接分數；多出任何字（例如「社會乀4」「社會•12」）
    都代表 OCR 讀錯，連後面的數字都不能信。"""
    m = STEP_RE.match(norm_text(v))
    if not m or m.group(1) == "":
        return False
    extra = "|".join(re.escape(x) for x in sorted(labels, key=len, reverse=True))
    pat = (extra + "|" if extra else "") + LABEL_BASE
    return re.sub(pat, "", m.group(1).upper()) == ""


def canon(field, v):
    """把某一種讀法整理成可以比較的標準寫法。"""
    v = norm_text(v).strip()
    if v in ("", "一", "-", "—", "一一", "==", "--"):
        return "--" if v else ""
    if field == "code" or field == "quota":
        return re.sub(r"\D", "", v)
    if field == "gender":
        return v[:1] if v[:1] in "無男女" else v
    if field == "name":
        v = re.sub(r"[·・‧•]", "-", v)          # 系名裡的連字號常被讀成中間點
        v = v.replace("丶", "、")                 # 頓號常被讀成部首「丶」
        v = v.replace("蠉", "環")                 # 系名不會有「蠉」，都是「環」讀錯
        v = re.sub(r"(學系|學程)且(?=\(|$)", lambda m: m.group(1) + "A組", v)   # 「A組」兩字常被讀成一個「且」
        v = re.sub(r"\([^一-鿿()]*[cC][sS]組\)", "(APCS組)", v)   # 「(cS組)」「(æcS組)」
        v = re.sub(r"\(([A-Za-z])[^一-鿿()]{1,3}\)$", lambda m: f"({m.group(1)}組)", v)  # 「(B%ß)」＝「(B組)」
        return re.sub(r"([a-z])組", lambda m: m.group(1).upper() + "組", v)
    if field.startswith("mult:"):
        n = norm_number(v)
        return f"{n:g}" if n is not None else v
    if field == "check:英聽":
        return v.replace("級", "")
    if field.startswith("step:"):
        # APCS 兩科合併的關卡只有一種：「(APCS識讀+APCS實作)N」，但常被讀成「(APCSåü+APCSR亻句7」
        m = re.fullmatch(r"\(?(?:APCS|[cC][sS])[^+()]{0,6}\+(?:APCS|[cC][sS])[^()]{0,6}?\)?[^\d()]{0,2}(\d{1,2})", v)
        if m:
            return f"(APCS識讀+APCS實作){m.group(1)}"
    return v


def plausible(field, v, ctx):
    if v == "":
        return False
    if field == "code":
        return bool(re.fullmatch(r"\d{6}", v)) and (not ctx.get("prefix") or v.startswith(ctx["prefix"]))
    if field == "gender":
        return v in ("無", "男", "女")
    if field == "name":
        # 系名只會有中文、英文字母、括號、頓號、連字號；出現「〉」「|」這類符號就是讀錯了
        # 數字只出現在「3D」「2D3D」「5G」這種後面緊接英文字母的地方
        return len(v) >= 2 and re.fullmatch(r"(?:[一-鿿A-Za-z()（）、：_\-]|\d(?=[\dA-Z]))+", v) is not None
    if field == "quota":
        return v.isdigit() and 0 < int(v) < 500
    if field.startswith("check:"):
        key_ = field[6:]
        if key_ in CHECK_COLS:
            return v == "--" or v in (LISTEN_VALUES if key_ == "英聽" else CHECK_VALUES)
        # APCS、術科的檢定：標或分數（級分）
        return v == "--" or v in CHECK_VALUES or bool(re.fullmatch(r"\d{1,3}(\.\d{1,2})?", v))
    if field.startswith("mult:"):
        if v == "--":
            return True
        try:
            n = float(v)
        except ValueError:
            return False
        return 0 < n <= 40 and (n * 2).is_integer()
    if field.startswith("step:"):
        k = int(field[5:])
        exp = ctx.get("expected")
        if v == "--":
            return exp is None or k > len(exp)
        labels = ctx.get("labels", ())
        if v.count("(") != v.count(")") or not label_clean(v, labels):
            return False
        subj, value = parse_step(v, labels)
        if subj is None or value is None:
            return False
        if "數" in subj:          # 官方表一定寫數A 或數B；只剩「數」代表字母沒讀到
            return False
        xue = [s for s in subj if not s.startswith(("術科", "APCS"))]
        skill = [s for s in subj if s.startswith("術科")]
        if len(skill) >= 2 and value < 10 * len(skill):   # 幾個術科相加才 1.29 分：漏讀了前面的數字
            return False
        n = len(xue)
        # 下限每科 1 級分：後段校系真的有「英數B3」這種門檻；漏讀一位數（41 讀成 4）交給字寬檢查
        if len(xue) == len(subj) and (value > 15 * n or (n >= 2 and value < n) or value != int(value)):
            return False
        if exp is not None:
            if k > len(exp):
                return False
            _, subs, has_combo = exp[k - 1]
            got = set(subj)
            return (subs <= got and n >= 2) if has_combo else got == subs
        return True
    return True


def decide(field, cands, ctx):
    """cands：[(來源, 讀法)]。加權投票；回傳 (值, 是否有共識)。
    有共識＝至少兩種讀法支持、而且沒有其他像樣的對手（對手分數不到三分之一）。"""
    score, votes = defaultdict(float), defaultdict(int)
    order = []
    for src, raw in cands:
        c = canon(field, raw)
        if plausible(field, c, ctx):
            score[c] += WEIGHTS.get(src, 0.5)
            votes[c] += 1
            if c not in order:
                order.append(c)
    if not score:
        firsts = [canon(field, raw) for _, raw in cands if canon(field, raw)]
        return (firsts[0] if firsts else ""), False
    ranked = sorted(order, key=lambda c: -score[c])
    best = ranked[0]
    runner = score[ranked[1]] if len(ranked) > 1 else 0
    agreed = votes[best] >= 2 and runner <= score[best] / 3
    return best, agreed


# ── 版型 ──────────────────────────────────────────────────────
def column_map(n_cols):
    """一般校系的 25 欄版型。其他版型（APCS、術科）另外標記。"""
    if n_cols == 25:
        m = {0: "code", 1: "gender", 2: "name", 3: "quota"}
        m.update({4 + i: f"check:{s}" for i, s in enumerate(CHECK_COLS)})
        m.update({11 + i: f"mult:{s}" for i, s in enumerate(MULT_COLS)})
        m.update({18 + i: f"step:{i + 1}" for i in range(6)})
        m[24] = "over"
        return m, "一般"
    return None, None


def FIELD_LABEL(f):
    if f == "name":
        return "系名"
    if f == "quota":
        return "名額"
    if f.startswith("mult:"):
        return f"{f[5:]}倍率"
    if f.startswith("step:"):
        return "順序" + NUMERALS[int(f[5:]) - 1]
    return f


def block_of(text):
    """表頭文字 → 區塊。"""
    t_ = re.sub(r"\s", "", text or "")
    if "檢定" in t_:
        return "check"
    if "超額" in t_:
        return "over"
    if "最低" in t_ or "通過" in t_ or "篩選順序" in t_:
        return "step"
    if "倍率" in t_:
        return "mult"
    for word, b in (("代碼", "code"), ("性別", "gender"), ("名稱", "name"), ("名額", "quota")):
        if word in t_:
            return b
    return None


LABEL_KEYS = {"國文": "國", "英文": "英", "數學A": "數A", "數學B": "數B", "社會": "社", "自然": "自", "英聽": "英聽",
              "學測科目組合": "組合", "學測科目": "組合", "科目組合": "組合", "組合": "組合",
              "APCS識讀": "APCS識讀", "APCS觀念": "APCS識讀", "APCS實作": "APCS實作"}
CN_NUM = {n: i + 1 for i, n in enumerate(NUMERALS)}


def label_key(block, text):
    """表頭的小標題 → 欄位名稱（check:國、mult:術科主修、step:3…）；認不得回傳 None。"""
    t_ = re.sub(r"\s|\(.*?\)|（.*?）", "", norm_text(text or "")).upper()
    if not t_:
        return None
    if block == "step":
        m = re.search(r"順序([一二三四五六七八九十]+)", t_)
        return f"step:{CN_NUM[m.group(1)]}" if m and m.group(1) in CN_NUM else None
    if block in ("check", "mult"):
        key_ = LABEL_KEYS.get(t_)
        if key_ is None:
            if block_of(t_) or len(t_) > 8:      # 讀到的是上一層的大標題，不是小標題
                return None
            key_ = "術科" + t_
        return f"{block}:{key_}"
    return None


def expected_steps(mult):
    """倍率 → 篩選順序：倍率高的先篩，同倍率的科目合併。回傳 [(倍率, 科目集合, 含組合?)]"""
    groups = {}
    for s, v in mult.items():
        if v:
            groups.setdefault(v, []).append(s)
    return [(v, set(s for s in groups[v] if s != "組合"), "組合" in groups[v]) for v in sorted(groups, reverse=True)]


# ── 一張圖 ────────────────────────────────────────────────────
class Sheet:
    """一張一覽表的辨識狀態。"""

    def __init__(self, path: Path, work: Path):
        self.path = path
        self.gray = load_gray(path)
        self.rows = find_rows(self.gray)
        # 不是 25 欄的列（兩層版型的資料列、它們的表頭）：每一格遞迴切到最小的子格
        dark = self.gray < DARK
        self.nongen = [i for i, r in enumerate(self.rows) if len(r["boxes"]) != 25]
        self.leaves = {i: [(j, rect) for j, (x0, x1) in enumerate(self.rows[i]["boxes"])
                           for rect in guillotine(dark, x0, x1, *self.rows[i]["y"])] for i in self.nongen}
        # 單行字的高度（判斷「--」「*」、決定放大倍數的基準）：一般列的高度加上子格的高度一起估，
        # 只有兩層版型的表（例如北藝大）才不會高估
        single = sorted([r["y"][1] - r["y"][0] for r in self.rows] +
                        [rc[3] - rc[2] for lv in self.leaves.values() for _, rc in lv if rc[3] - rc[2] >= 12])
        self.band = single[len(single) // 4] if single else 22
        self.base = STRIP_SCALES[0] / self.band
        self.stem = re.sub(r"\W", "_", path.stem)
        self.work = work
        self.general = [i for i, r in enumerate(self.rows) if len(r["boxes"]) == 25]
        self.strips = [make_strips(self.gray, self.rows, work, f"{self.stem}_s{k}", t / self.band)
                       for k, t in enumerate(STRIP_SCALES)]
        self.stacks = make_column_stacks(self.gray, self.rows, self.general, 25, work, f"{self.stem}_col", self.base)
        top = self.rows[0]["y"][0] if self.rows else 200
        head = binarize(self.gray[: max(10, top - 5)])
        self.head = save_scaled(head, work / f"{self.stem}_head.png", self.base / 2, pad=4)
        self.cands = defaultdict(list)       # (列, 欄) → [(來源, 讀法)]
        self.rescue = {}                     # (列, 欄) 或 ("t", 列, 子格) → [[路徑, ...], ...]
        self.symbols = {}
        self.leaf_strips = [make_rect_strips(self.gray, [[rc for _, rc in self.leaves[i]] for i in self.nongen],
                                             work, f"{self.stem}_t{k}", tgt / self.band)
                            for k, tgt in enumerate(STRIP_SCALES)]
        self.leaf_cands = defaultdict(list)  # (列, 子格) → [(來源, 讀法)]
        self.tiered = {}                     # 列 → {"fields": [...], "labels": [...]}
        self.width_flags = {}                # (列, 欄位) → 說明
        self.wcoef = None

    def paths(self):
        return ([m["path"] for metas in self.strips for m in metas] + [m["path"] for m in self.stacks] + [self.head]
                + [m["path"] for metas in self.leaf_strips for m in metas if m])

    def read_first_pass(self, ocr):
        for k, metas in enumerate(self.strips):
            for r, meta in enumerate(metas):
                for j, t in enumerate(fill_cells(meta, ocr[key(meta["path"])])):
                    self.cands[(r, j)].append((f"s{k}", t))
        for m in self.stacks:
            for (r, j), t in fill_column_stacks(m, ocr[key(m["path"])]).items():
                self.cands[(r, j)].append(("col", t))
        # 表頭（每頁重複的「校系代碼、校系名稱…」）也是 25 格，第一格有數字、又不是表頭字樣才算資料列。
        # 代碼常被吃掉兩個 0（100012 讀成 112），所以不要求位數，缺的位數之後由前後列推斷
        def is_data(r):
            texts = [t for j in (0, 2) for _, t in self.cands[(r, j)]]
            if any(w in t for t in texts for w in ("校系", "代碼", "名稱")):
                return False
            return any(re.search(r"\d", t) for _, t in self.cands[(r, 0)])
        self.general = [r for r in self.general if is_data(r)]
        m = re.search(r"校名[:：]?(.+?大學|.+?學院)", norm_text("".join(w[0] for w in ocr[key(self.head)]["words"])))
        self.school = re.sub(r"^[^一-鿿]+", "", m.group(1)) if m else ""
        codes = [canon("code", t) for r in self.general for _, t in self.cands[(r, 0)]]
        prefix = Counter(c[:3] for c in codes if len(c) == 6).most_common(1)
        self.prefix = prefix[0][0] if prefix else ""
        for r in self.general:
            for j in range(25):
                self.symbols[(r, j)] = symbol(self.gray, self.rows[r], j, self.band)
        for k, metas in enumerate(self.leaf_strips):
            for i, meta in zip(self.nongen, metas):
                if meta:
                    for n, txt in enumerate(fill_cells(meta, ocr[key(meta["path"])])):
                        self.leaf_cands[(i, n)].append((f"s{k}", txt))
        # 其他版型的資料列：第一格有校系代碼（一樣可能被吃掉 0，只要有數字、又不是表頭字樣）
        def is_other(i):
            first = [txt for n, (j, _) in enumerate(self.leaves[i]) if j == 0 for _, txt in self.leaf_cands[(i, n)]]
            if any(w in t for t in first for w in ("校系", "代碼")):
                return False
            return any(len(re.sub(r"\D", "", t)) >= 3 for t in first)
        self.others = [i for i in self.nongen if is_other(i)]
        if not self.prefix:        # 整張表都是兩層版型（例如北藝大）：從它們的代碼推校碼
            codes = [re.sub(r"\D", "", txt) for i in self.others for n, (j, _) in enumerate(self.leaves[i]) if j == 0
                     for _, txt in self.leaf_cands[(i, n)]]
            prefix = Counter(c[:3] for c in codes if len(c) == 6).most_common(1)
            self.prefix = prefix[0][0] if prefix else ""

    def leaf_text(self, i, n):
        c = [txt for _, txt in self.leaf_cands[(i, n)] if txt]
        return max(c, key=len) if c else ""

    def header_rows(self, r):
        """兩層版型資料列 r 的表頭：往上跳過同版型的資料列，再收集緊鄰的表頭列（最多 4 列）。"""
        data = set(self.general) | set(self.others)
        adj = lambda a, b: self.rows[b]["y"][0] - self.rows[a]["y"][1] <= 8  # noqa: E731
        k = r - 1
        while k >= 0 and k in data and len(self.rows[k]["boxes"]) == len(self.rows[r]["boxes"]) and adj(k, k + 1):
            k -= 1
        hdr = []
        while k >= 0 and k not in data and k in self.leaves and adj(k, k + 1 if not hdr else hdr[0]) and len(hdr) < 4:
            hdr.insert(0, k)
            k -= 1
        return hdr

    def plan_header_rescue(self):
        """兩層版型的表頭小標題：每個子格用幾種放大倍數各辨識一次，之後投票。"""
        self.hdr_of = {}
        for r in self.others:
            hdr = self.header_rows(r)
            self.hdr_of[r] = hdr
            for h in hdr:
                for n, (_, rc) in enumerate(self.leaves[h]):
                    if ("t", h, n) in self.rescue:
                        continue
                    x0, x1, y0, y1 = rc
                    b = binarize(self.gray[y0 + 1:y1, x0 + 1:x1])
                    if (b < 128).sum() < 3:
                        continue
                    self.rescue[("t", h, n)] = [[save_scaled(b, self.work / f"{self.stem}_h{h}_{n}_{k}.png", self.base * s)]
                                                for k, s in enumerate(RESCUE_SCALES)]

    def header_votes(self, h, n):
        """表頭子格的各種讀法 → Counter（已正規化）。"""
        c = Counter()
        for _, txt in self.leaf_cands[(h, n)]:
            t_ = re.sub(r"[^\u4e00-\u9fffA-Za-z0-9]", "", norm_text(txt)).upper()
            if not t_:
                continue
            if "APCS" in t_ or "識讀" in t_ or "實作" in t_:
                t_ = "APCS實作" if "實" in t_ else "APCS識讀"
            elif t_ in ("英聽", "英廳", "英") or ("英" in t_ and "聽" in t_):
                t_ = "英聽"
            elif "組合" in t_ or "科目" in t_:
                t_ = "組合"
            c[t_] += 1
        return c

    def plan_tiered(self):
        """每一列兩層版型的資料列：用位置與表頭把每個子格對到欄位。
        學測科目依位置（上層一定是 國文、英文、數學A、數學B、社會、自然），篩選順序依位置（一、二、三…），
        只有術科名稱（主修、素描…）要讀表頭，而且檢定、倍率兩區的術科順序相同，兩邊的讀法一起投票。"""
        for r in self.others:
            hdr = self.hdr_of.get(r) or self.header_rows(r)
            if not hdr:
                continue
            hleaves = [(rc, h, n) for h in hdr for n, (_, rc) in enumerate(self.leaves[h])]
            data = self.leaves[r]
            info = []                                  # 每個子格：(n, j, rect, k, i, block, 表頭投票)
            for n, (j, rc) in enumerate(data):
                x0, x1, y0, y1 = rc
                cx = (x0 + x1) / 2
                stack = sorted((q for jj, q in data if jj == j and q[0] <= cx <= q[1]), key=lambda q: q[2])
                k_, i_ = len(stack), stack.index(rc)
                hstack = sorted(((q, h, m) for q, h, m in hleaves if q[0] <= cx <= q[1]), key=lambda x: x[0][2])
                votes = [self.header_votes(h, m) for _, h, m in hstack]
                block = next((b for b in (block_of(v.most_common(1)[0][0]) if v else None for v in votes) if b), None)
                idx = len(votes) - k_ + i_
                info.append((n, j, rc, k_, i_, block, votes[idx] if 0 <= idx < len(votes) else Counter()))
            fields = [None] * len(data)
            check_seen = False
            for n, j, rc, k_, i_, block, _ in info:
                if j < 4:
                    fields[n] = ["code", "gender", "name", "quota"][j]
                elif block in ("code", "gender", "name", "quota", "over"):
                    fields[n] = block
                elif block in ("check", "mult", "step"):
                    check_seen = True
                elif not check_seen:
                    fields[n] = "sub"
            # 篩選順序：依位置
            steps = sorted((x for x in info if x[5] == "step"), key=lambda x: x[2][0])
            for num, x in enumerate(steps, start=1):
                fields[x[0]] = f"step:{num}"
            # 檢定、倍率
            skill = {}
            for block in ("check", "mult"):
                xs = [x for x in info if x[5] == block]
                tops = sorted((x for x in xs if x[3] >= 2 and x[4] == 0), key=lambda x: x[2][0])
                bots = sorted((x for x in xs if x[3] >= 2 and x[4] == x[3] - 1), key=lambda x: x[2][0])
                singles = sorted((x for x in xs if x[3] == 1), key=lambda x: x[2][0])
                if len(tops) == 6:
                    for x, s_ in zip(tops, SUBJ_COLS):
                        fields[x[0]] = f"{block}:{s_}"
                else:
                    for x in tops:
                        best = x[6].most_common(1)[0][0] if x[6] else ""
                        fields[x[0]] = f"{block}:{LABEL_KEYS[best]}" if best in LABEL_KEYS else None
                skill[block] = [x for x in bots]
                for x in singles:
                    best = x[6].most_common(1)[0][0] if x[6] else ""
                    fields[x[0]] = f"{block}:{LABEL_KEYS.get(best, '英聽' if block == 'check' else '組合')}"
            # 下層（術科／APCS／英聽）：兩區依順序合併投票
            cb, mb = skill.get("check", []), skill.get("mult", [])
            used = set()
            apcs_pos = [pos for pos in range(max(len(cb), len(mb)))
                        if any(any(k_.startswith("APCS") for k_ in x[6]) for x in
                               (cb[pos] if pos < len(cb) else None, mb[pos] if pos < len(mb) else None) if x)]
            for pos in range(max(len(cb), len(mb))):
                pair = [x for x in (cb[pos] if pos < len(cb) else None, mb[pos] if pos < len(mb) else None) if x]
                votes = Counter()
                for x in pair:
                    votes.update(x[6])
                if not votes:
                    continue
                # 兩區都讀到的寫法優先（同一個術科名稱在檢定、倍率兩區都會出現）
                both = {name for name in votes if all(name in x[6] for x in pair)} if len(pair) == 2 else set()
                ranked = sorted(votes.items(), key=lambda kv: (-(kv[1] + (3 if kv[0] in both else 0)), -len(kv[0])))
                if len(apcs_pos) == 2 and pos in apcs_pos:
                    # APCS 兩欄的順序固定是「識讀、實作」（兩個小標長得很像，常被讀成同一個）
                    name = "APCS識讀" if pos == apcs_pos[0] else "APCS實作"
                else:
                    name = next((nm for nm, _ in ranked if nm not in used or nm == "英聽"), ranked[0][0])
                used.add(name)
                key_ = LABEL_KEYS.get(name, None) if name in ("英聽", "APCS識讀", "APCS實作") else "術科" + name
                for x in pair:
                    blk = x[5]
                    own = x[6].most_common(1)[0][0] if x[6] else ""
                    if own == "英聽" or (name == "英聽" and blk == "check"):
                        fields[x[0]] = f"{blk}:英聽"
                    else:
                        fields[x[0]] = f"{blk}:{key_}"
            named = [f for f in fields if f]
            if len(set(named)) != len(named) or not any(f.startswith("step:") for f in named):
                continue                       # 對不起來：留給人工
            labels = sorted({f.split(":", 1)[1][2:] for f in named if f.startswith(("check:術科", "mult:術科"))})
            self.tiered[r] = {"fields": fields, "labels": labels}

    def decide_tiered(self, r):
        info = self.tiered[r]
        ctx = {"prefix": self.prefix, "labels": info["labels"]}
        out = {}
        order = sorted(range(len(info["fields"])),
                       key=lambda n: (not (info["fields"][n] or "").startswith("mult:"), n))
        for n in order:
            f = info["fields"][n]
            if not f:
                continue
            if f.startswith("step:") and "expected" not in ctx:
                mult = {ff[5:]: (float(v) if v not in ("--", "") else None)
                        for ff, (v, _) in out.items() if ff.startswith("mult:") and re.fullmatch(r"[\d.]+|--", v)}
                ctx["expected"] = expected_steps(mult) if mult else None
            rect = self.leaves[r][n][1]
            sym = rect_symbol(self.gray, rect, self.band)
            if sym in ("", "--", "*") and f not in ("name", "sub"):
                out[f] = (sym, True)
                continue
            cands = self.leaf_cands[(r, n)]
            if f == "over":
                txt = "".join(tx for _, tx in cands)
                out[f] = ("*" if re.search(r"[*＊米※]", txt) else (sym or ""), sym is not None)
                continue
            if f == "sub":
                cands, bad_width = self.width_filter(f, rect, cands)
                if bad_width:
                    self.width_flags[(r, f)] = "主修／組別的字數和原圖寬度對不上（可能漏字，例如雙簧管讀成管）"
                c = [canon("name", tx) for _, tx in cands if tx]
                best = Counter(c).most_common(1)[0][0] if c else ""
                longer = [x for x in c if best and best in x and len(x) > len(best)]   # 「管」與「雙簧管」
                if longer:
                    best = max(longer, key=len)
                out[f] = (best, len(set(c)) == 1 and len(c) >= 2)
                continue
            cands, bad_width = self.width_filter(f, rect, cands)
            out[f] = decide(f, cands, ctx)
            if bad_width:
                out[f] = (out[f][0], False)
                self.width_flags[(r, f)] = f"{FIELD_LABEL(f)}的字數和原圖寬度對不上（可能漏字）"
            else:
                self.width_flags.pop((r, f), None)
            if sym is None and out[f][0] == "":
                out[f] = ("?", False)
        return out

    def plan_rescue_tiered(self, r, decided):
        for n, f in enumerate(self.tiered[r]["fields"]):
            if not f or f == "over" or (decided.get(f, ("", True))[1] and f != "sub"):
                continue
            x0, x1, y0, y1 = self.leaves[r][n][1]
            b = binarize(self.gray[y0 + 1:y1, x0 + 1:x1])
            recipes = [[save_scaled(b, self.work / f"{self.stem}_y{r}_{n}_{k}.png", self.base * s)]
                       for k, s in enumerate(RESCUE_SCALES)]
            lines = split_lines(b)
            if len(lines) > 1:
                for k, s in enumerate(RESCUE_SCALES[:2]):
                    recipes.append([save_scaled(b[a:c], self.work / f"{self.stem}_y{r}_{n}_L{k}_{m}.png", self.base * s)
                                    for m, (a, c) in enumerate(lines)])
            self.rescue[("t", r, n)] = recipes

    # ── 字數 vs 原圖寬度 ───────────────────────────────────
    # OCR 有時整段漏字而且每次都漏得一樣（「國英數B社31」讀成「國英社31」），投票抓不到。
    # 同一張表字型固定：用已確定的格子估「中文字寬、半形字寬」，每格比對轉出文字的預估寬度和墨跡實際寬度。
    WIDTH_FIELDS = staticmethod(lambda f: f in ("name", "sub", "quota") or f.startswith(("step:", "mult:")))
    NUMERIC_FIELDS = staticmethod(lambda f: f == "quota" or f.startswith("mult:"))

    def ink_box(self, rect):
        x0, x1, y0, y1 = rect
        ink = self.gray[y0 + 1:y1, x0 + 1:x1] < INK
        xs = np.where(ink.any(axis=0))[0]
        ys = np.where(ink.any(axis=1))[0]
        return (int(xs.max() - xs.min() + 1), int(ys.max() - ys.min() + 1)) if len(xs) else (0, 0)

    def cell_rect(self, r, j):
        x0, x1 = self.rows[r]["boxes"][j]
        y0, y1 = self.rows[r]["y"]
        return (x0, x1, y0, y1)

    @staticmethod
    def text_units(v):
        v = re.sub(r"\s", "", v or "")
        c = len(re.findall(r"[一-鿿、，：；（）]", v))     # 全形標點和中文字一樣寬
        return c, len(v) - c

    def calibrate_width(self):
        self.wcoef = None
        samples = []
        colmap, _ = column_map(25)
        for r in self.general:
            d = self.decide_row(r, {}, use_templates=False, use_width=False)
            for j, f in colmap.items():
                v, ok = d[f]
                if not self.WIDTH_FIELDS(f) or self.NUMERIC_FIELDS(f) or not ok or v in ("", "--", "?"):
                    continue
                w, h = self.ink_box(self.cell_rect(r, j))
                if w:
                    samples.append((*self.text_units(v), w, h))
        if len(samples) < 12:
            return
        # 單行字的墨跡高度：取中位數；比它高很多的是兩行的格子，不拿來估字寬
        self.text_h = float(np.median([h for *_, h in samples]))
        samples = [s_ for s_ in samples if s_[3] <= self.text_h * 1.35]
        if len(samples) < 12:
            return
        A = np.array([[c, o] for c, o, _, _ in samples], float)
        W = np.array([w for _, _, w, _ in samples], float)
        keep = np.ones(len(W), bool)
        for _ in range(3):                         # 排除離群（本身就讀錯的）後重算
            coef, *_ = np.linalg.lstsq(A[keep], W[keep], rcond=None)
            res = W - A @ coef
            keep = np.abs(res) <= max(8.0, coef[0] * 0.5)
        if coef[0] > 4:
            self.wcoef = (float(coef[0]), float(coef[1]))

    def width_res(self, rect, v):
        """預估寬度與實際寬度的差（正＝原圖比較寬，可能漏字）；兩行的格子或沒模型回傳 None。"""
        if not getattr(self, "wcoef", None) or v in ("", "--", "?"):
            return None
        w, h = self.ink_box(rect)
        if not w or h > getattr(self, "text_h", self.band * 0.6) * 1.35:
            return None
        c, o = self.text_units(v)
        return w - (c * self.wcoef[0] + o * self.wcoef[1])

    def num_res(self, rect, v):
        """數字格（倍率、名額）：原圖比「位數 × 數字寬」寬多少。正得多＝漏讀了一位（12 讀成 2）。
        小數點很窄，算 0.4 位；「1」很窄所以只看正的一邊。"""
        if not getattr(self, "wcoef", None) or not re.fullmatch(r"\d+(\.\d+)?", v or ""):
            return None
        w, h = self.ink_box(rect)
        if not w or h > getattr(self, "text_h", self.band * 0.6) * 1.35:
            return None
        n = len(v.replace(".", "")) + 0.4 * v.count(".")
        return w - n * self.wcoef[1]

    def width_filter(self, field, rect, cands):
        """回傳 (要拿去投票的讀法, 寬度都對不上嗎)。有寬度吻合的讀法就只用那些。"""
        if not self.WIDTH_FIELDS(field) or not getattr(self, "wcoef", None):
            return cands, False
        if self.NUMERIC_FIELDS(field):
            tol = self.wcoef[1] * 0.6
            scored = [(s_, raw, self.num_res(rect, canon(field, raw))) for s_, raw in cands]
            ok = lambda res: res <= tol  # noqa: E731
        else:
            tol = self.wcoef[0] * 0.75
            scored = [(s_, raw, self.width_res(rect, canon(field, raw))) for s_, raw in cands]
            ok = lambda res: abs(res) <= tol  # noqa: E731
        if all(res is None for *_, res in scored):
            return cands, False
        good = [(s_, raw) for s_, raw, res in scored if res is not None and ok(res)]
        return (good, False) if good else (cands, True)

    # ── 同一張表找同款字 ───────────────────────────────────
    # 整張表同一種字型：同校已經確定的「3」「無」「A」和讀不出來的格子逐點比對字形。
    TEMPLATE_FAMILY = staticmethod(lambda f: "gender" if f == "gender" else "listen" if f == "check:英聽"
                                   else "num" if f.startswith("mult:") or f == "quota" else None)

    def glyph(self, r, j):
        y0, y1 = self.rows[r]["y"]
        x0, x1 = self.rows[r]["boxes"][j]
        ink = self.gray[y0 + 1:y1, x0 + 1:x1] < INK
        ys, xs = np.where(ink)
        if not len(ys):
            return None
        sub = ink[ys.min():ys.max() + 1, xs.min():xs.max() + 1]
        h, w = sub.shape
        s_ = max(h, w)
        pad = np.zeros((s_, s_), bool)
        pad[(s_ - h) // 2:(s_ - h) // 2 + h, (s_ - w) // 2:(s_ - w) // 2 + w] = sub
        img = Image.fromarray((pad * 255).astype(np.uint8)).resize((24, 24), Image.BILINEAR)
        return np.array(img) > 96, h / self.band, w / self.band

    def build_templates(self):
        self.templates = defaultdict(list)          # 類別 → [(值, 字形)]
        for r in self.general:
            d = self.decide_row(r, {}, use_templates=False)
            for j, f in column_map(25)[0].items():
                fam = self.TEMPLATE_FAMILY(f)
                v, ok = d[f]
                if fam and ok and v not in ("", "--", "*", "?"):
                    g = self.glyph(r, j)
                    if g is not None and g[2] <= g[1] * 1.15:
                        self.templates[fam].append((v, g))

    def template_guess(self, r, j, field):
        """回傳 (值, 很確定?)；比不出來回傳 None。"""
        fam = self.TEMPLATE_FAMILY(field)
        g = self.glyph(r, j) if fam else None
        if g is None or not getattr(self, "templates", None) or not self.templates.get(fam):
            return None
        if g[2] > g[1] * 1.15:          # 只比單一字元；兩位數（名額 44、62）整格比對容易猜錯
            return None
        best = {}
        for v, (bm, gh, gw) in self.templates[fam]:
            dist = (g[0] != bm).mean() + (abs(g[1] - gh) + abs(g[2] - gw)) * 0.5
            best[v] = min(best.get(v, 9), dist)
        ranked = sorted(best.items(), key=lambda kv: kv[1])
        v, d1 = ranked[0]
        d2 = ranked[1][1] if len(ranked) > 1 else 9
        if d1 < 0.08 and d2 - d1 > 0.06:
            return v, True
        if d1 < 0.16:
            return v, False
        return None

    def decide_row(self, r, fixes, use_templates=True, use_width=True):
        """回傳 {欄位: (值, 有共識?)}；先決定倍率，再用倍率推出的關卡檢查篩選順序。
        寬度對不上的格子另外記在 self.width_flags[(列, 欄位)]。"""
        colmap, _ = column_map(25)
        ctx = {"prefix": self.prefix}
        out = {}
        order = sorted(colmap.items(), key=lambda kv: (not kv[1].startswith("mult:"), kv[0]))
        for j, field in order:
            if field.startswith("step:") and "expected" not in ctx:
                mult = {f[5:]: (float(v) if v not in ("--", "") else None)
                        for f, (v, _) in out.items() if f.startswith("mult:") and v not in ("",)
                        and re.fullmatch(r"[\d.]+|--", v)}
                ctx["expected"] = expected_steps(mult) if mult else None
            if field in fixes:
                out[field] = (fixes[field], True)
                continue
            sym = self.symbols.get((r, j))
            if sym in ("", "--", "*") and field != "name":
                out[field] = (sym, True)
                continue
            if field == "over":
                txt = "".join(t for _, t in self.cands[(r, j)])
                out[field] = ("*" if re.search(r"[*＊米※]", txt) else (sym or ""), sym is not None)
                continue
            cands = self.cands[(r, j)]
            bad_width = False
            if use_width:
                cands, bad_width = self.width_filter(field, self.cell_rect(r, j), cands)
            out[field] = decide(field, cands, ctx)
            if bad_width:
                out[field] = (out[field][0], False)
                self.width_flags[(r, field)] = f"{FIELD_LABEL(field)}的字數和原圖寬度對不上（可能漏字）"
            else:
                self.width_flags.pop((r, field), None)
            if use_templates and not out[field][1]:
                tg = self.template_guess(r, j, field)
                if tg and (tg[1] or out[field][0] in ("", "?") or not plausible(field, out[field][0], ctx)):
                    out[field] = (tg[0], tg[1] or tg[0] == out[field][0])
            if sym is None and out[field][0] == "":
                # 格子裡明明有字卻讀不出來（例如單獨一個字母的英聽 A）：填「?」讓自動檢查擋下來
                out[field] = ("?", False)
        return out

    def plan_rescue(self, r, decided):
        colmap, _ = column_map(25)
        for j, field in colmap.items():
            v, ok = decided[field]
            if ok or field == "over":
                continue
            y0, y1 = self.rows[r]["y"]
            x0, x1 = self.rows[r]["boxes"][j]
            b = binarize(self.gray[y0 + 1:y1, x0 + 1:x1])
            recipes = []
            for k, f in enumerate(RESCUE_SCALES):
                recipes.append([save_scaled(b, self.work / f"{self.stem}_x{r}_{j}_{k}.png", self.base * f)])
            lines = split_lines(b)
            if len(lines) > 1:
                for k, f in enumerate(RESCUE_SCALES[:2]):
                    recipes.append([save_scaled(b[a:c], self.work / f"{self.stem}_x{r}_{j}_L{k}_{n}.png", self.base * f)
                                    for n, (a, c) in enumerate(lines)])
            self.rescue[(r, j)] = recipes

    def rescue_paths(self):
        return [p for recipes in self.rescue.values() for recipe in recipes for p in recipe]

    def read_rescue(self, ocr):
        for k_, recipes in self.rescue.items():
            for recipe in recipes:
                text = "".join(_lines_to_text([(w[2], w[2] + w[4], w[1], w[0]) for w in ocr[key(p)]["words"]])
                               for p in recipe)
                if k_[0] == "t":
                    self.leaf_cands[(k_[1], k_[2])].append(("rescue", text))
                else:
                    self.cands[k_].append(("rescue", text))


# ── 組成一列 ──────────────────────────────────────────────────
def build_record(decided, colmap):
    rec = {"check": {}, "mult": {}, "steps": {}, "issues": [], "cells": [""] * (max(colmap) + 1), "uncertain": []}
    for j, field in colmap.items():
        v, ok = decided[field]
        rec["cells"][j] = v
        if not ok:
            rec["uncertain"].append(field)
        if field == "code":
            rec["code"] = v
        elif field == "gender":
            rec["gender"] = v if v in ("男", "女") else ("無" if v in ("無", "", "--") else v)
        elif field == "name":
            rec["name"] = v
        elif field == "quota":
            rec["quota"] = v
        elif field == "sub":
            rec["sub"] = v
        elif field.startswith("check:"):
            rec["check"][field[6:]] = v
        elif field.startswith("mult:"):
            rec["mult"][field[5:]] = None if v in ("--", "") else norm_number(v)
            if v not in ("--", "") and rec["mult"][field[5:]] is None:
                rec["issues"].append(f"倍率看不懂:{field[5:]}={v}")
        elif field.startswith("step:"):
            rec["steps"][int(field[5:])] = v
        elif field == "over":
            rec["over"] = {"*": "1", "--": "0", "": ""}.get(v, v)
    return rec


def validate(rec, prefix, labels=()):
    iss = rec["issues"]
    if not re.fullmatch(r"\d{6}", rec.get("code", "")):
        iss.append(f"代碼格式:{rec.get('code')}")
    elif prefix and not rec["code"].startswith(prefix):
        iss.append(f"代碼前三碼不是本校:{rec['code']}")
    if not (rec.get("quota") or "").isdigit():
        iss.append(f"名額:{rec.get('quota')}")
    for s, v in rec["check"].items():
        if v not in ("--", "") and not plausible(f"check:{s}", v, {}):
            iss.append(f"檢定:{s}={v}")
    if rec.get("over") not in ("1", "0"):
        iss.append(f"超篩欄:{rec.get('over')}")
    if rec.get("gender") not in ("無", "男", "女"):
        iss.append(f"性別:{rec.get('gender')}")
    if rec.get("name") and not plausible("name", rec["name"], {}):
        iss.append(f"系名有奇怪的符號:{rec['name']}")
    exp = expected_steps(rec["mult"])
    parsed = []
    for k in range(1, 13):
        raw = rec["steps"].get(k, "")
        if raw in ("--", ""):
            continue
        field = f"step:{k}"
        ctx = {"expected": exp, "labels": labels}
        if not plausible(field, raw, ctx):
            subj, value = parse_step(raw, labels)
            why = ("看不懂" if subj is None else "括號不成對" if raw.count("(") != raw.count(")")
                   else "有多餘的字" if not label_clean(raw, labels) else "與倍率或級分範圍不符")
            iss.append(f"順序{NUMERALS[k - 1]}{why}:{raw}")
        subj, value = parse_step(raw, labels)
        if subj:
            parsed.append((subj, raw, value))
    n_steps = sum(1 for k in range(1, 13) if rec["steps"].get(k, "") not in ("--", ""))
    # 某一關沒有淘汰任何人時，官方表在那一關寫「--」，所以表上的關卡可以比倍率推出的少，但不能多
    # 每一關都是「--」也可能是真的（例如 115 中山「西灣南星H組」），「--」是用筆畫形狀判斷的，可信
    if n_steps > len(exp):
        iss.append(f"關卡數:倍率推出{len(exp)}關、表上{n_steps}關")
    rec["parsed_steps"] = parsed


def fmt_kv(d):
    return "; ".join(f"{k}:{(f'{v:g}' if isinstance(v, float) else v)}" for k, v in d.items() if v not in (None, "", "--"))


def to_row(year, source, school, prefix, rec, row_index, verified_by="", verified_user="", section="一般"):
    steps = "; ".join(f"{'+'.join(s)}={v}" for s, raw, v in rec["parsed_steps"])
    name = rec.get("name", "")
    if rec.get("sub") not in (None, "", "--") and not name.endswith(f"({rec['sub']})"):
        name = f"{name}({rec['sub']})"
    return {
        "year": year, "school_code": prefix, "school": school, "code": rec.get("code", ""),
        "gender": rec.get("gender", ""), "name": name, "quota": rec.get("quota", ""),
        "check": fmt_kv(rec["check"]), "mult": fmt_kv(rec["mult"]), "steps": steps,
        "steps_raw": " | ".join(rec["steps"].get(k, "") for k in range(1, 13)).rstrip(" |-"),
        "over": rec.get("over", ""), "section": section,
        "status": "review" if rec["issues"] else ("verified" if verified_by or verified_user else "ok"),
        "issues": "; ".join(rec["issues"]), "uncertain": ",".join(rec["uncertain"]),
        "source": source, "row": row_index, "verified_by": verified_by, "verified_user": verified_user,
    }


def infer_codes(side_rows):
    """代碼讀錯時，用前後列推斷：表上代碼由小到大排，通常每系差 10（例如 001122、?、001142 → 001132）。
    直接改自動判讀的值並留下註記；推斷的代碼一律要人工看過。"""
    order = sorted((int(r), v) for r, v in side_rows.items() if v["kind"] == "general")
    ok = lambda v: re.fullmatch(r"\d{6}", v["auto"][0] or "")  # noqa: E731
    for i, (r, v) in enumerate(order):
        if ok(v):
            continue
        prev = next((order[j][1] for j in range(i - 1, -1, -1) if ok(order[j][1])), None)
        nxt = next((order[j][1] for j in range(i + 1, len(order)) if ok(order[j][1])), None)
        if prev and nxt and int(nxt["auto"][0]) - int(prev["auto"][0]) == 20:
            guess = f"{int(prev['auto'][0]) + 10:06d}"
            v["notes"] = v.get("notes", []) + [f"代碼由前後列推斷:{v['auto'][0]}→{guess}"]
            v["auto"][0] = guess
            if "code" not in v["uncertain"]:
                v["uncertain"].append("code")


def load_fixes(year):
    """data/official/fixes/<年>.csv：source,row,field,value,note（row＝該列上緣在原圖的 y 座標）
    field 用格子名稱（code、name、quota、check:國、mult:組合、step:2、over…），value 照表上的寫法
    （over 填 * 或 --）；field 填 verified（Claude 核對）或 verified_user（使用者核對）表示這一列逐格核對過，
    兩道核對分開記錄（雙重保障）。
    其他版型的列（APCS、術科）直接填輸出欄位：code、gender、name、quota、check、mult、steps、over。
    同一格有多筆時以最後一筆為準（網頁工作台會一直往後加）；核對欄 value 填 -unverify- 表示取消。"""
    path = DATA / "official" / "fixes" / f"{year}.csv"
    out = {}
    if path.exists():
        for r in read_csv(path):
            d = out.setdefault((r["source"], int(r["row"])), {})
            if r["field"].startswith("verified") and r["value"] == "-unverify-":
                d.pop(r["field"], None)
            else:
                d[r["field"]] = r["value"]
    return out


def row_from_side(year, source, meta, r, v, fx):
    """由自動判讀結果（側檔）＋人工修正組出輸出的一列。回傳 (列, 每格最後的值)。"""
    verified_by = fx.get("verified", "")
    if verified_by in ("1", "user"):
        verified_by = "claude"
    verified_user = "1" if fx.get("verified_user") else ""
    if v["kind"] == "general":
        colmap, _ = column_map(25)
        decided = {f: ((fx[f], True) if f in fx else (v["auto"][j], f not in v["uncertain"]))
                   for j, f in colmap.items()}
        rec = build_record(decided, colmap)
        validate(rec, meta["prefix"])
        if "code" not in fx and not verified_by:
            rec["issues"] += v.get("notes", [])
        if not verified_by and not verified_user:
            rec["issues"] += [msg for f, msg in v.get("width", {}).items() if f not in fx]
        return to_row(year, source, meta["school"], meta["prefix"], rec, r, verified_by, verified_user), rec["cells"]
    if v["kind"] == "tiered":
        colmap = {n: f for n, f in enumerate(v["fields"]) if f}
        decided = {f: ((fx[f], True) if f in fx else (v["auto"][n], f not in v["uncertain"]))
                   for n, f in colmap.items()}
        rec = build_record(decided, colmap)
        validate(rec, meta["prefix"], v.get("labels", ()))
        if not verified_by and not verified_user:
            rec["issues"] += [msg for f, msg in v.get("width", {}).items() if f not in fx]
        row = to_row(year, source, meta["school"], meta["prefix"], rec, r, verified_by, verified_user,
                     section=v.get("section", "兩層版型"))
        # 舊的整欄人工轉寫（check／mult／steps 整串）優先
        whole = [k for k in ("check", "mult", "steps") if k in fx]
        for k in whole:
            row[k] = fx[k]
        if whole:
            row["issues"] = ""
            row["status"] = "verified" if verified_by or verified_user else "ok"
        # 對照圖、工作台用：每一大格裡的子格值用 / 串起來
        by_box = defaultdict(list)
        for n, (j, _) in enumerate(v["leaf_boxes"]):
            if n in colmap:
                by_box[j].append(str(decided[colmap[n]][0]))
        cells = ["/".join(by_box.get(j, [])) for j in range(len(v["boxes"]))]
        return row, cells
    texts = v["auto"]
    first = re.sub(r"\D", "", texts[0]) if texts else ""
    row = {
        "year": year, "school_code": meta["prefix"], "school": meta["school"],
        "code": fx.get("code", first), "gender": fx.get("gender", ""),
        "name": fx.get("name", texts[2] if len(texts) > 2 else ""), "quota": fx.get("quota", ""),
        "check": fx.get("check", ""), "mult": fx.get("mult", ""), "steps": fx.get("steps", ""),
        "steps_raw": " | ".join(texts), "over": fx.get("over", ""), "section": f"其他版型({len(texts)}欄)",
        "status": "verified" if verified_by or verified_user else "review",
        "issues": "" if verified_by or verified_user else "非一般版型，需人工轉寫",
        "uncertain": "", "source": source, "row": r, "verified_by": verified_by, "verified_user": verified_user,
    }
    return row, texts


def process(year, files, log=print):
    """辨識圖片 → 側檔（每列的位置、自動判讀值、沒共識的格子）。不套用人工修正。"""
    side = {}
    with tempfile.TemporaryDirectory() as tmp:
        work = Path(tmp)
        sheets = [Sheet(f, work) for f in files]
        ocr = run_ocr([p for s in sheets for p in s.paths()], work)
        for s in sheets:
            s.read_first_pass(ocr)
            s.build_templates()
            s.calibrate_width()
            for r in s.general:
                s.plan_rescue(r, s.decide_row(r, {}))
            s.plan_header_rescue()
        rescue = [p for s in sheets for p in s.rescue_paths()]
        if rescue:
            ocr2 = run_ocr(rescue, work)
            for s in sheets:
                s.read_rescue(ocr2)
                s.rescue = {}
                s.build_templates()
        # 表頭讀好之後才對應兩層版型的欄位，再補救沒共識的子格
        for s in sheets:
            s.plan_tiered()
            for r in s.tiered:
                s.plan_rescue_tiered(r, s.decide_tiered(r))
        rescue = [p for s in sheets for p in s.rescue_paths()]
        if rescue:
            ocr3 = run_ocr(rescue, work)
            for s in sheets:
                s.read_rescue(ocr3)
        colmap, _ = column_map(25)
        for s in sheets:
            rows = {}
            for r in s.general:
                d = s.decide_row(r, {})
                cells = [""] * 25
                for j, f in colmap.items():
                    cells[j] = d[f][0]
                # 列的編號用上緣的 y 座標：切法改變時（例如某一列上下兩層合併）其他列的編號不會跟著位移
                rows[str(s.rows[r]["y"][0])] = {"kind": "general", "y": s.rows[r]["y"], "boxes": s.rows[r]["boxes"],
                                "auto": cells, "uncertain": [f for f, (_, ok) in d.items() if not ok],
                                "width": {f: msg for (rr, f), msg in s.width_flags.items() if rr == r}}
            infer_codes(rows)
            # 兩層版型（APCS、術科、音樂…）：用表頭對應欄位自動轉
            for r in s.tiered:
                d = s.decide_tiered(r)
                info = s.tiered[r]
                row = s.rows[r]
                rows[str(row["y"][0])] = {
                    "kind": "tiered", "y": row["y"], "boxes": row["boxes"],
                    "leaves": [list(rc) for _, rc in s.leaves[r]], "leaf_boxes": [[j, 0] for j, _ in s.leaves[r]],
                    "fields": info["fields"], "labels": info["labels"],
                    "auto": [d.get(f, ("", True))[0] if f else "" for f in info["fields"]],
                    "uncertain": [f for f, (_, ok) in d.items() if not ok],
                    "width": {f: msg for (rr, f), msg in s.width_flags.items() if rr == r},
                    "section": f"兩層版型({len(row['boxes'])}欄)"}
            # 其他對不起來的資料列：原樣留下，人工轉寫後寫進 fixes
            for r, row in enumerate(s.rows):
                if r in s.general or r in s.tiered:
                    continue
                texts = [next((t for src, t in s.cands[(r, j)] if src == "s0"), "") for j in range(len(row["boxes"]))]
                if len(re.sub(r"\D", "", texts[0]) if texts else "") < 3 or re.search("校系|代碼", texts[0]):
                    continue
                rows[str(row["y"][0])] = {"kind": "other", "y": row["y"], "boxes": row["boxes"], "auto": texts,
                                "uncertain": []}
            side[s.path.name] = {"meta": {"school": s.school, "prefix": s.prefix,
                                          "size": [int(s.gray.shape[1]), int(s.gray.shape[0])]},
                                 "rows": rows}
            n = sum(1 for v in rows.values() if v["kind"] == "general")
            log(f"  {s.path.name}：{s.school or '（校名未辨識）'} {s.prefix}，{n} 個校系，補救 {len(s.rescue)} 格")
    return side


def side_path(year):
    return DATA / "official" / "proof" / f"{year}.json"


def load_side(year):
    p = side_path(year)
    return json.loads(p.read_text(encoding="utf-8")) if p.exists() else {}


def save_side(year, side):
    p = side_path(year)
    p.parent.mkdir(parents=True, exist_ok=True)
    p.write_text(json.dumps(side, ensure_ascii=False), encoding="utf-8")


def sheet_meta(source, sheet, fixes):
    """整張表的資訊（校名、校碼）；fixes 的 row 0 是整張表的修正（例如校名讀錯）。"""
    return {**sheet["meta"], **{k: v for k, v in fixes.get((source, 0), {}).items() if k in ("school", "prefix")}}


def archived_years():
    path = DATA / "official/caac/sources.csv"
    return {int(r["year"]) for r in read_csv(path)} if path.exists() else set()


def rebuild_csv(year, side=None):
    """側檔＋人工修正 → data/official/<年>.csv。不需要重新辨識，改一格之後呼叫這個就好。"""
    if int(year) in archived_years():
        raise ValueError(f"{year} 使用歷年原圖判讀，請用 tools/caac_archive.py 核對，避免單校側檔覆寫整年")
    side = side if side is not None else load_side(year)
    fixes = load_fixes(year)
    rows = []
    for source, sheet in side.items():
        meta = sheet_meta(source, sheet, fixes)
        for r, v in sheet["rows"].items():
            row, _ = row_from_side(year, source, meta, int(r), v, fixes.get((source, int(r)), {}))
            rows.append(row)
    rows.sort(key=lambda x: (x["code"], x.get("gender", ""), x["source"], int(x["row"])))
    write_csv(DATA / "official" / f"{year}.csv", rows, FIELDS)
    return rows


def update_year(year, files, log=print):
    """辨識指定圖片，合併進該年度的側檔，再重建 CSV。"""
    if int(year) in archived_years():
        raise ValueError(f"{year} 請用 tools/caac_archive.py 核對")
    new = process(year, files, log)
    side = load_side(year)
    side.update(new)
    save_side(year, side)
    return rebuild_csv(year, side)


def summarize(rows):
    ok = sum(1 for r in rows if r["status"] in ("ok", "verified"))
    ver = sum(1 for r in rows if r["status"] == "verified")
    unc = sum(1 for r in rows if r["status"] == "ok" and r.get("uncertain"))
    return {"total": len(rows), "verified": ver, "ok": ok - ver, "uncertain": unc, "review": len(rows) - ok,
            "claude": sum(1 for r in rows if r.get("verified_by")),
            "user": sum(1 for r in rows if r.get("verified_user"))}


def main():
    if len(sys.argv) < 2:
        sys.exit(__doc__)
    year = int(sys.argv[1])
    folder = DATA / "official_raw" / str(year)
    if sys.argv[2:] == ["--rebuild"]:
        rows = rebuild_csv(year)
    else:
        files = [folder / n for n in sys.argv[2:]] or sorted(
            p for p in folder.iterdir() if p.suffix.lower() in (".png", ".jpg", ".jpeg", ".webp"))
        print(f"{year}：{len(files)} 張圖")
        rows = update_year(year, files)
    s = summarize(rows)
    print(f"→ data/official/{year}.csv：{s['total']} 列｜Claude 核對 {s['claude']}｜使用者核對 {s['user']}"
          f"｜自動檢查通過 {s['ok']}"
          f"（其中 {s['uncertain']} 列有沒共識的格子）｜待確認 {s['review']}")
    reasons = Counter(re.split(r"[:：]", i)[0] for r in rows for i in (r.get("issues") or "").split("; ") if i)
    if reasons:
        print("   待確認原因：" + "、".join(f"{k} {v}" for k, v in reasons.most_common(8)))


if __name__ == "__main__":
    main()
