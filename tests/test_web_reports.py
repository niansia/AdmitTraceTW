"""公開文章的超篩級分：用合成案例檢查哪些能顯示、哪些要擋下，並確認不會進入試算。"""

import copy
import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "tools"))
import web_reports
from pages import calculation_chain, step_row

POST = "https://www.dcard.tw/f/freshman/p/100000001"
TOTAL = ["國", "英", "數A"]


def ratio(step, subj, value):
    return {"stage": "ratio", "step": step, "subj": subj, "value": value, "mult": 7 - step, "n": 0,
            "agree": None, "label": "official"}


def panel(**changes):
    """英文 13、數 A 12 兩關；末關同分者數 A 都是 12。比序先看三科總和，再看英文、數 A。"""
    base = {
        "code": "001012", "check": "國:均標", "incomplete": False, "over": True, "order_known": True,
        "over_order": [TOTAL, ["英"], ["數A"]], "bounds": None,
        "stages": [ratio(1, ["英"], 13), ratio(2, ["數A"], 12)],
    }
    return {**base, **changes}


def row(value, subjects="國+英+數A", source=POST, **changes):
    return {"year": 115, "code": "001012", "subjects": subjects, "value": value, "kind": "本人",
            "source": source, **changes}


def model(*panels):
    return {"depts": {str(i): {"school": "測試大學", "name": "測試學系", "years": {115: p}} for i, p in enumerate(panels)}}


def form(value, n=1, label="single", step=1, subj=TOTAL):
    return {"stage": f"over{step}", "step": step, "subj": subj, "value": value, "mult": None, "n": n,
            "agree": 1.0 if n > 1 else None, "label": label}


def test_new_value_is_added_in_order_but_never_used_for_calculation():
    p = panel()
    web_reports.merge(model(p), [row(14, "英"), row(39)])
    over = [s for s in p["stages"] if s["stage"].startswith("over")]
    assert [(s["stage"], s["value"], s["label"]) for s in over] == [("over1", 39, "web"), ("over2", 14, "web")]
    assert over[0]["web"] == [{"kind": "本人", "source": POST}]
    assert all(not item[0].startswith("over") for item in calculation_chain(p))
    page = step_row(over[0], 1)
    assert "網路分享" in page and POST in page and "筆回報" not in page


def test_same_value_only_adds_a_link():
    p = panel()
    p["stages"].append(form(39, 3, "confirmed"))
    before = copy.deepcopy(p["stages"][-1])
    assert web_reports.merge(model(p), [row(39)])[0][5] == "same"
    after = p["stages"][-1]
    assert {k: v for k, v in after.items() if k != "web"} == before
    assert "3 筆回報" in step_row(after, 1) and "Dcard 也有人分享" in step_row(after, 1)


@pytest.mark.parametrize("changes,rows,reason", [
    ({"over": False}, [row(39)], "當年沒有超篩"),
    ({"incomplete": True}, [row(39)], "倍率不全"),
    ({"order_known": False, "over_order": []}, [row(39)], "缺當年比序"),
    ({}, [row(13, "國")], "科目不在當年比序"),
    ({}, [row(12, "數A")], "同分者這一項都一樣，等於重述倍率"),
    ({}, [row(13, "數A")], "同分者這一項都是 12"),
    ({}, [row(44)], "超出可行範圍"),
    ({}, [row(39), row(40, source=POST + "/b/2")], "不同文章說法不一"),
    ({"bounds": {"subj": TOTAL, "ordered": True, "pass_min": 38, "fail_max": None, "n": 3}}, [row(39)],
     "和問卷的同分結果矛盾"),
])
def test_unverifiable_values_stay_hidden(changes, rows, reason):
    p = panel(**changes)
    before = copy.deepcopy(p)
    results = web_reports.merge(model(p), rows)
    assert results[0][5].startswith(reason)
    assert p == before


def test_conflict_with_forms_or_other_items_stays_hidden():
    p = panel()
    p["stages"].append(form(38))
    before = copy.deepcopy(p)
    assert web_reports.merge(model(p), [row(39)])[0][5] == "和問卷回報的 38 不同"
    assert p == before
    # 三科 42 需要國 15、英 15，和英文 13 不能同時成立。
    q = panel()
    results = web_reports.merge(model(q), [row(42), row(13, "英")])
    assert {r[5] for r in results} == {"和其他超篩項目無法同時成立"}
    assert len(q["stages"]) == 2


def test_ambiguous_or_missing_department_stays_hidden():
    a, b = panel(), panel()
    assert web_reports.merge(model(a, b), [row(39)])[0][5] == "同一代碼有多列"
    assert web_reports.merge(model(), [row(39)])[0][5] == "查無當年系組"
    assert len(a["stages"]) == len(b["stages"]) == 2


@pytest.mark.parametrize("line", [
    "115,001012,國+英+數A,39,本人,https://www.dcard.tw/search/comments?query=x",   # 搜尋頁不是原文
    "115,001012,國+英+數A,39,本人,https://www.dcard.tw/@someone",                    # 個人頁
    "115,001012,國+英+數A,39,本人,https://www.threads.com/@someone/post/abc",        # 含帳號
    "115,001012,英+國+數A,39,本人," + POST,
    "115,001012,國+英+數A,39,聽說," + POST,
    "115,1012,國+英+數A,39,本人," + POST,
])
def test_loader_rejects_accounts_and_malformed_rows(tmp_path, line):
    path = tmp_path / "over.csv"
    path.write_text(",".join(web_reports.FIELDS) + "\n" + line + "\n", encoding="utf-8")
    with pytest.raises(ValueError):
        web_reports.load(path)


def test_loader_rejects_extra_columns_and_duplicates(tmp_path):
    path = tmp_path / "over.csv"
    good = f"115,001012,國+英+數A,39,本人,{POST}\n"
    path.write_text(",".join(web_reports.FIELDS) + "\n" + good * 2, encoding="utf-8")
    with pytest.raises(ValueError, match="重複"):
        web_reports.load(path)
    path.write_text(",".join([*web_reports.FIELDS, "user"]) + "\n" + good.strip() + ",abc\n", encoding="utf-8")
    with pytest.raises(ValueError, match="欄位"):
        web_reports.load(path)


def test_published_file_is_clean():
    rows = web_reports.load()
    assert rows
    assert all(r["year"] in range(111, 116) for r in rows)
