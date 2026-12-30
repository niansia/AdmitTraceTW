"""tools/parse_scores.py 的測試。

第一組是 HANDOFF.md 第 3 節的 22 筆真實原文，每筆都寫出完整的預期結果；
預期結果是依「填寫者想表達什麼」判斷的，真的分不清的案例預期信心分數 < 0.8（送人工審核）。
"""
import json
import os
import subprocess
import sys

import pytest

REPO = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(REPO, "tools"))

import parse_scores  # noqa: E402
from parse_scores import (  # noqa: E402
    SUBJECTS,
    normalize_subject,
    parse_kind,
    parse_scores as ps,
    parse_subjects,
)

KEYS = ["scores", "sums", "cutoffs", "passed", "fail_at", "multiplier",
        "notes", "leftover", "confidence"]
REVIEW = 0.8  # 下游：信心 < 0.8 送人工審核


def R(**kw):
    """預期結果：沒寫到的鍵用「空」的預設值，信心預設 1.0。"""
    base = {"scores": {}, "sums": [], "cutoffs": [], "passed": None, "fail_at": None,
            "multiplier": None, "notes": [], "leftover": "", "confidence": 1.0}
    base.update(kw)
    return base


def T(subj, value, stage=None):
    """sums / cutoffs 裡的一筆。"""
    return {"subj": subj, "value": value, "stage": stage}


EMPTY = R(confidence=0.0)


# ---------------------------------------------------------------------------
# HANDOFF.md 第 3 節的 22 筆真實案例（kind=None）
# ---------------------------------------------------------------------------
REAL_CASES = [
    # 1. 自己的四科；沒通過英文四倍率篩選，括號裡的英=14 是倍率門檻
    ("國14英13數A12自15 未通過四倍率篩選（英=14）",
     R(scores={"國": 14, "英": 13, "數A": 12, "自": 15},
       cutoffs=[T(["英"], 14, "ratio")],
       passed=False, fail_at="ratio", multiplier=4, notes=["英=14"])),
    # 2. 沒有 kind 時分不清是「我通過的分數」還是「校系最低通過分數」→ 當門檻、低信心
    ("通過分數=53",
     R(cutoffs=[T(None, 53, "min")], confidence=0.7)),
    # 3. 自己的四科，通過
    ("國13 英14 數A13 自14 通過",
     R(scores={"國": 13, "英": 14, "數A": 13, "自": 14}, passed=True)),
    # 4. 自己的英數A自=40 沒過；「數要14」是門檻，數依內文的數A 解析
    ("英數A自40沒過 數要14",
     R(sums=[T(["英", "數A", "自"], 40)],
       cutoffs=[T(["數A"], 14)],
       passed=False)),
    # 5. 超篩門檻，沒寫科目
    ("超篩級分=41",
     R(cutoffs=[T(None, 41, "over")])),
    # 6. 自己的三科（數依括號裡的數A 解析）；沒過，緊接的括號說超篩要數A 13
    ("數12 自14 英14 沒過 （超篩數A要13）",
     R(scores={"英": 14, "數A": 12, "自": 14},
       cutoffs=[T(["數A"], 13, "over")],
       passed=False, fail_at="over", notes=["超篩數A要13"])),
    # 7. 自己的國英總和與國文
    ("國英=29，國=15",
     R(scores={"國": 15}, sums=[T(["國", "英"], 29)])),
    # 8. 校系最低通過標準
    ("最低通過標準52",
     R(cutoffs=[T(None, 52, "min")])),
    # 9. 超篩的最低總和 → 超篩門檻（「超篩」優先於「最低」）
    ("超篩最低總和53",
     R(cutoffs=[T(None, 53, "over")])),
    # 10. 自己的英文與數A+自總和
    ("英13 數A自28",
     R(scores={"英": 13}, sums=[T(["數A", "自"], 28)])),
    # 11. 自己的四科總和，掉在數學（依內文解析成數A）
    ("國+英+數A+自=59掉數學",
     R(sums=[T(["國", "英", "數A", "自"], 59)], passed=False, fail_at="數A")),
    # 12. 自己的四科（數學寫數A/B，不知道考哪科 → 小扣分）；超篩要 53 才會過 → 沒過、掉在超篩
    ("國13英15數A/B10社會14，超篩53才會過",
     R(scores={"國": 13, "英": 15, "數A/B": 10, "社": 14},
       cutoffs=[T(None, 53, "over")],
       passed=False, fail_at="over", confidence=0.9)),
    # 13. 自己的英文與國英社總和
    ("英15，國英社42",
     R(scores={"英": 15}, sums=[T(["國", "英", "社"], 42)])),
    # 14. 自己的國英社總和與數B
    ("國英社45數b13",
     R(scores={"數B": 13}, sums=[T(["國", "英", "社"], 45)])),
    # 15. 同上，用 + = 寫
    ("國+英+社=45 數B12",
     R(scores={"數B": 12}, sums=[T(["國", "英", "社"], 45)])),
    # 16. 三科總和 15 不合理、又同時有數A 和數B（同一節只能考一科），
    #     前標／頂標比較像校系的檢定標準 → 照字面解析但信心很低
    ("國英社15數a11（前標）數b13（頂標）",
     R(scores={"數A": 11, "數B": 13}, sums=[T(["國", "英", "社"], 15)],
       notes=["前標", "頂標"], confidence=0.4)),
    # 17. 沒過；自己的四科；超篩四科總和 56
    ("沒過 國14 英13 數A13 自15 超篩國英數A自56",
     R(scores={"國": 14, "英": 13, "數A": 13, "自": 15},
       cutoffs=[T(["國", "英", "數A", "自"], 56, "over")],
       passed=False)),
    # 18. 國+英=30 可能是自己的，也可能是倍率篩選門檻（沒講有沒有過）→ 低信心
    ("國+英=30 超篩國+英+數B+社=57",
     R(sums=[T(["國", "英"], 30)],
       cutoffs=[T(["國", "英", "數B", "社"], 57, "over")],
       confidence=0.7)),
    # 19. 超篩門檻
    ("超篩 國英數A自=53",
     R(cutoffs=[T(["國", "英", "數A", "自"], 53, "over")])),
    # 20. 英+數A=27 剛好卡在倍率門檻（進超篩）→ 自己的總和也是倍率門檻；超篩級分 41；通過
    ("英+數A=27進超篩 超篩級分；國+數A+英=41通過",
     R(sums=[T(["英", "數A"], 27, "ratio")],
       cutoffs=[T(["英", "數A"], 27, "ratio"), T(["國", "英", "數A"], 41, "over")],
       passed=True)),
    # 21. 同上，超篩一、超篩二分開寫
    ("數A+英=27 進超篩 超篩一：國+英+數A=41 超篩二：數A=14 通過",
     R(sums=[T(["英", "數A"], 27, "ratio")],
       cutoffs=[T(["英", "數A"], 27, "ratio"),
                T(["國", "英", "數A"], 41, "over1"),
                T(["數A"], 14, "over2")],
       passed=True)),
    # 22. 沒有 kind 時當成自己的總和與數A（kind=over 時會變成超篩門檻，見下方測試）
    ("英+數A+自 43 數A 15",
     R(scores={"數A": 15}, sums=[T(["英", "數A", "自"], 43)])),
]


@pytest.mark.parametrize("text,expected", REAL_CASES,
                         ids=[f"case{i:02d}" for i in range(1, len(REAL_CASES) + 1)])
def test_real_cases(text, expected):
    assert ps(text) == expected


def test_real_cases_count():
    assert len(REAL_CASES) == 22


def test_real_cases_review_routing():
    """只有真的分不清的三筆（2、16、18）要送人工審核。"""
    low = [i for i, (text, _) in enumerate(REAL_CASES, 1) if ps(text)["confidence"] < REVIEW]
    assert low == [2, 16, 18]


def test_result_has_exactly_the_api_keys():
    for text, _ in REAL_CASES:
        assert list(ps(text).keys()) == KEYS
    assert list(ps("").keys()) == KEYS


# ---------------------------------------------------------------------------
# normalize_subject
# ---------------------------------------------------------------------------
@pytest.mark.parametrize("token,expected", [
    ("國文", "國"), ("國", "國"), ("國語文", "國"),
    ("英文", "英"), ("英", "英"),
    ("數A", "數A"), ("數a", "數A"), ("數學A", "數A"), ("數學a", "數A"), ("數甲", "數A"),
    ("數Ａ", "數A"), (" 數 A ", "數A"),
    ("數B", "數B"), ("數b", "數B"), ("數學B", "數B"), ("數乙", "數B"),
    ("自然", "自"), ("自", "自"),
    ("社會", "社"), ("社", "社"),
    ("數", "數"), ("數學", "數"),
    ("數A/B", "數A/B"), ("數a/b", "數A/B"), ("數A或數B", "數A/B"), ("數A/數B", "數A/B"),
    ("數B/A", "數A/B"),
    ("物理", None), ("", None), ("英聽", None), ("國英", None),
])
def test_normalize_subject(token, expected):
    assert normalize_subject(token) == expected


def test_subjects_constant():
    assert SUBJECTS == ["國", "英", "數A", "數B", "自", "社"]


# ---------------------------------------------------------------------------
# parse_subjects
# ---------------------------------------------------------------------------
@pytest.mark.parametrize("text,expected", [
    ("國英數A自", ["國", "英", "數A", "自"]),
    ("英/數A+自", ["英", "數A", "自"]),
    ("國英數a數b（擇一過標）社", ["國", "英", "數A/B", "社"]),
    ("國文、英文、數學A、自然", ["國", "英", "數A", "自"]),
    ("國 英 數Ａ 自", ["國", "英", "數A", "自"]),
    ("自數A英", ["英", "數A", "自"]),
    ("國英數A數B社", ["國", "英", "數A/B", "社"]),
    ("國英數A/B社", ["國", "英", "數A/B", "社"]),
    ("國英社", ["國", "英", "社"]),
    ("", []),
    (None, []),
])
def test_parse_subjects(text, expected):
    assert parse_subjects(text) == expected


# ---------------------------------------------------------------------------
# parse_kind
# ---------------------------------------------------------------------------
@pytest.mark.parametrize("text,expected", [
    ("自己通過的分數", "self"),
    ("自己的分數", "self"),
    ("我的分數", "self"),
    ("超篩級分", "over"),
    ("超額篩選", "over"),
    ("最低級分", "min"),
    ("最低通過分數", "min"),
    ("self", "self"), ("over", "over"), ("min", "min"),
    ("", None), (None, None), ("其他", None),
])
def test_parse_kind(text, expected):
    assert parse_kind(text) == expected


# ---------------------------------------------------------------------------
# kind 用來判斷沒有標記的數字
# ---------------------------------------------------------------------------
def test_kind_over_bare_number():
    assert ps("41", kind="over") == R(cutoffs=[T(None, 41, "over")])


def test_kind_min_bare_number():
    assert ps("52", kind="min") == R(cutoffs=[T(None, 52, "min")])


def test_kind_self_bare_total():
    assert ps("國英數A自 53", kind="self") == R(sums=[T(["國", "英", "數A", "自"], 53)])


def test_kind_self_bare_number():
    assert ps("53", kind="self") == R(sums=[T(None, 53)])


def test_kind_none_bare_number_is_low_confidence():
    r = ps("41")
    assert r == R(sums=[T(None, 41)], confidence=0.5)


def test_kind_over_explicit_label():
    assert ps("超篩級分=41", kind="over") == R(cutoffs=[T(None, 41, "over")])


def test_kind_accepts_raw_column_text():
    assert ps("41", kind="超篩級分") == ps("41", kind="over")


def test_passscore_depends_on_kind():
    assert ps("通過分數=53", kind="self") == R(sums=[T(None, 53)], passed=True)
    assert ps("通過分數=53", kind="min") == R(cutoffs=[T(None, 53, "min")])
    assert ps("通過分數=53", kind="over") == R(cutoffs=[T(None, 53, "over")])


def test_kind_over_turns_unmarked_listing_into_cutoffs():
    # 沒講自己有沒有過的校系資料：kind=over 時沒標記的總和也是門檻
    assert ps("英+數A+自 43 數A 15", kind="over") == R(
        cutoffs=[T(["英", "數A", "自"], 43, "over"), T(["數A"], 15, "over")])
    assert ps("國英數A自 53", kind="over") == R(cutoffs=[T(["國", "英", "數A", "自"], 53, "over")])


def test_kind_over_chain_before_first_over_is_ratio():
    # 超篩之前的校系資料屬於倍率篩選階段；有 kind 時案例 18 就不再模糊
    assert ps("國+英=30 超篩國+英+數B+社=57", kind="over") == R(
        cutoffs=[T(["國", "英"], 30, "ratio"), T(["國", "英", "數B", "社"], 57, "over")])
    assert ps("數A=13 英+數A=29 超篩1：英+數A+自=42", kind="over") == R(
        cutoffs=[T(["數A"], 13, "ratio"), T(["英", "數A"], 29, "ratio"),
                 T(["英", "數A", "自"], 42, "over1")])


def test_kind_over_keeps_own_profile():
    # 兩科以上「國14」這種寫法是自己的成績單，不因 kind 變成門檻
    assert ps("國14英13數A12自15 超篩級分=41", kind="over") == R(
        scores={"國": 14, "英": 13, "數A": 12, "自": 15}, cutoffs=[T(None, 41, "over")])


def test_kind_over_with_own_narrative_keeps_own_sum():
    # 內文在講自己沒過、又有明確門檻 → 沒標記的總和仍是自己的
    assert ps("英數A自40沒過 數要14", kind="over") == R(
        sums=[T(["英", "數A", "自"], 40)], cutoffs=[T(["數A"], 14)], passed=False)


def test_kind_conflicts_lower_confidence():
    r = ps("國14英13數A12自15", kind="over")  # kind 說超篩，內文只有自己的分數
    assert r["scores"] == {"國": 14, "英": 13, "數A": 12, "自": 15}
    assert r["cutoffs"] == []
    assert r["confidence"] < REVIEW
    r = ps("超篩級分=41", kind="self")  # kind 說自己的，內文只有門檻
    assert r["cutoffs"] == [T(None, 41, "over")]
    assert r["confidence"] < REVIEW
    r = ps("英數A自40沒過", kind="over")  # 依 kind 當門檻，但內文在講自己沒過
    assert r["cutoffs"] == [T(["英", "數A", "自"], 40, "over")]
    assert r["confidence"] < 1.0


# ---------------------------------------------------------------------------
# context_subjects：只用來解析「數」
# ---------------------------------------------------------------------------
def test_bare_math_unresolved_without_context():
    r = ps("數12 自14")
    assert r["scores"] == {"數": 12, "自": 14}
    assert r["confidence"] < REVIEW


def test_bare_math_resolved_by_context():
    assert ps("數12 自14", context_subjects=["國", "英", "數A", "自"]) == R(
        scores={"數A": 12, "自": 14})
    assert ps("數12 自14", context_subjects="國英數B社") == R(scores={"數B": 12, "自": 14})


def test_bare_math_ambiguous_context_stays_unresolved():
    for ctx in (["國", "英", "數A/B", "社"], parse_subjects("國英數a數b（擇一過標）社"),
                ["國", "英", "數A", "數B"]):
        r = ps("數12 自14", context_subjects=ctx)
        assert r["scores"] == {"數": 12, "自": 14}
        assert r["confidence"] < REVIEW


def test_bare_math_resolved_in_sums_and_fail_at():
    assert ps("國+英+數+自=59掉數學", context_subjects=["國", "英", "數B", "自"]) == R(
        sums=[T(["國", "英", "數B", "自"], 59)], passed=False, fail_at="數B")
    r = ps("掉數學")
    assert r["fail_at"] == "數" and r["passed"] is False


def test_text_mention_wins_over_context():
    # 內文明確寫了數A，就以內文為準
    r = ps("英數A自40沒過 數要14", context_subjects=["英", "數B", "自"])
    assert r["cutoffs"] == [T(["數A"], 14)]


def test_context_never_fills_missing_subjects():
    assert ps("超篩級分=41", context_subjects=["英", "數A", "自"]) == R(
        cutoffs=[T(None, 41, "over")])
    assert ps("41", kind="over", context_subjects=["英", "數A", "自"]) == R(
        cutoffs=[T(None, 41, "over")])


def test_math_either_resolved_by_context():
    r = ps("國13英15數A/B10社會14", context_subjects=["國", "英", "數B", "社"])
    assert r["scores"] == {"國": 13, "英": 15, "數B": 10, "社": 14}
    assert r["confidence"] == 1.0


# ---------------------------------------------------------------------------
# 全形、範圍檢查、空白與亂打
# ---------------------------------------------------------------------------
def test_full_width_input():
    assert ps("國１４ 英１３") == R(scores={"國": 14, "英": 13})
    assert ps("國＋英＝２９") == R(sums=[T(["國", "英"], 29)])
    assert ps("超篩級分＝４１") == R(cutoffs=[T(None, 41, "over")])
    assert ps("數Ａ１２　自１４　通過") == R(scores={"數A": 12, "自": 14}, passed=True)


def test_out_of_range_single_rejected():
    r = ps("國17")
    assert r["scores"] == {} and r["sums"] == [] and r["cutoffs"] == []
    assert r["leftover"] == "國17"
    assert r["confidence"] == 0.0


def test_out_of_range_keeps_the_rest_but_low_confidence():
    r = ps("國17 英13")
    assert r["scores"] == {"英": 13}
    assert r["leftover"] == "國17"
    assert r["confidence"] < REVIEW


def test_out_of_range_sums_rejected():
    # 4 科最多 60、2 科最多 30、沒寫科目最多 75（5 科）
    assert ps("國英數A自80")["sums"] == []
    assert ps("國英數A自80")["leftover"] == "國英數A自80"
    assert ps("超篩國英31")["cutoffs"] == []
    assert ps("超篩級分=76")["cutoffs"] == []
    assert ps("數A 12.5")["scores"] == {}


def test_range_check_after_subject_merge():
    # 數A+數B 會合併成一科「數A/B」，範圍要用合併後的科目數檢查（回歸測試）
    r = ps("超篩數A數B22")
    assert r["cutoffs"] == [] and r["leftover"] != ""
    r = ps("超篩國英數A數B40")
    assert r["cutoffs"] == [T(["國", "英", "數A/B"], 40, "over")]


@pytest.mark.parametrize("text", ["", None, "   ", "？？？", "（前標）"])
def test_empty_input(text):
    r = ps(text)
    assert {k: r[k] for k in KEYS if k != "notes"} == {k: EMPTY[k] for k in KEYS if k != "notes"}


@pytest.mark.parametrize("text", ["哈哈哈", "asdf", "不知道耶"])
def test_garbage_input(text):
    r = ps(text)
    assert r["scores"] == {} and r["sums"] == [] and r["cutoffs"] == []
    assert r["passed"] is None and r["fail_at"] is None and r["multiplier"] is None
    assert r["confidence"] == 0.0
    assert r["leftover"] != ""


def test_leftover_lowers_confidence():
    r = ps("國14 英13 我覺得還好")
    assert r["scores"] == {"國": 14, "英": 13}
    assert r["leftover"] == "覺得還好"
    assert r["confidence"] < REVIEW


# ---------------------------------------------------------------------------
# 其他語意
# ---------------------------------------------------------------------------
def test_multiplier_chinese_and_digits():
    assert ps("三倍率沒過") == R(passed=False, fail_at="ratio", multiplier=3, confidence=0.3)
    r = ps("英4倍 國英數A自53")
    assert r["multiplier"] == 4
    assert r["sums"] == [T(["國", "英", "數A", "自"], 53)]


def test_fail_after_stage_marker():
    r = ps("超篩沒過，國英數A自50")
    assert r["fail_at"] == "over" and r["passed"] is False
    assert r["sums"] == [T(["國", "英", "數A", "自"], 50)]
    assert ps("沒進超篩")["fail_at"] == "ratio"


def test_fail_paren_is_cutoff():
    # 緊接在「沒過」後面、只含一個數字的括號 → 門檻（沒寫階段 → None）
    assert ps("國13英14數A14自11 未通過（自=14）") == R(
        scores={"國": 13, "英": 14, "數A": 14, "自": 11},
        cutoffs=[T(["自"], 14)], passed=False, notes=["自=14"])


def test_paren_breakdown_is_own():
    # 括號裡是自己的單科明細，不是門檻
    assert ps("英數A自40(英13數A14自13)") == R(
        scores={"英": 13, "數A": 14, "自": 13}, sums=[T(["英", "數A", "自"], 40)],
        notes=["英13數A14自13"])


def test_enter_over_numbered():
    # 進超篩二：在超篩一剛好卡在門檻上
    assert ps("國英數A=41進超篩二") == R(
        sums=[T(["國", "英", "數A"], 41, "over1")],
        cutoffs=[T(["國", "英", "數A"], 41, "over1")])


def test_over_digit_stage():
    assert ps("超篩1：英+數A+自=42 超篩2：數A=14") == R(
        cutoffs=[T(["英", "數A", "自"], 42, "over1"), T(["數A"], 14, "over2")])


def test_inconsistent_sum_lowers_confidence():
    assert ps("國14 英13 國英=27")["confidence"] == 1.0
    assert ps("國14 英13 國英=28")["confidence"] < REVIEW


def test_trailing_marker_applies_backwards():
    assert ps("國英數A自53 超篩") == R(cutoffs=[T(["國", "英", "數A", "自"], 53, "over")])


def test_subjects_in_paren_label_bare_number():
    assert ps("53（國英數A自）") == R(sums=[T(["國", "英", "數A", "自"], 53)],
                                  notes=["國英數A自"])


def test_explain_scores_gives_reasons():
    result, reasons = parse_scores.explain_scores("國+英=30 超篩國+英+數B+社=57")
    assert result == ps("國+英=30 超篩國+英+數B+社=57")
    assert reasons


# ---------------------------------------------------------------------------
# 命令列
# ---------------------------------------------------------------------------
def test_cli_prints_utf8_json():
    env = {k: v for k, v in os.environ.items() if k not in ("PYTHONIOENCODING", "PYTHONUTF8")}
    proc = subprocess.run(
        [sys.executable, os.path.join(REPO, "tools", "parse_scores.py"), "英+數A=27進超篩"],
        capture_output=True, env=env, timeout=60)
    assert proc.returncode == 0, proc.stderr.decode("utf-8", "replace")
    out = proc.stdout.decode("utf-8")
    assert "英" in out and "\\u" not in out          # ensure_ascii=False
    assert '\n  "scores"' in out                     # indent=2
    data = json.loads(out)
    assert data == ps("英+數A=27進超篩")
    assert data["sums"] == [T(["英", "數A"], 27, "ratio")]
    assert data["cutoffs"] == [T(["英", "數A"], 27, "ratio")]


def test_cli_kind_and_subjects_options():
    proc = subprocess.run(
        [sys.executable, os.path.join(REPO, "tools", "parse_scores.py"), "數12 自14",
         "--kind", "自己通過的分數", "--subjects", "國英數A自"],
        capture_output=True, timeout=60)
    assert proc.returncode == 0
    assert json.loads(proc.stdout.decode("utf-8"))["scores"] == {"數A": 12, "自": 14}
