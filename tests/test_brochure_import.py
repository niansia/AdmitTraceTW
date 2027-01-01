"""116 全國分則試算表的轉換。看不懂的內容要停下來，不能略過。"""
import json
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "tools"))

import brochure_import as bi  # noqa: E402
from common import read_csv  # noqa: E402
from standards import get_orders  # noqa: E402

DATA = ROOT / "data"


@pytest.fixture(scope="module")
def full():
    return json.loads((DATA / "placement/brochure_116.json").read_text(encoding="utf-8"))["departments"]


def example(**kw):
    """合成的一列，欄名與原檔相同。"""
    row = {"學系代碼": "999012", "學校代號": "999", "學校名稱": "臺灣測試大學", "學系名稱": "測試學系", "校系種類": "一般",
           "性別要求": "--", "大考英聽檢定": "--", "自設科目組合": "--", "自設科目組合倍率": "0", "招生名額": "10",
           "招收男生名額": "0", "招收女生名額": "0", "預定甄試人數": "30", "佔甄選總成績比例": "50",
           "指定項目1": "審查資料", "指定項目1成績比": "50", "指定項目1檢定": "0", "同級分_分數_超額篩選順序一": "學測英文級分"}
    for name in bi.SUBJECTS:
        row |= {name + "檢定": "--", name + "倍率": "0", name + "採計": "0"}
    return row | kw


def test_two_sources_agree_on_every_shared_department(full):
    settings = read_csv(DATA / "placement/settings_116.csv")
    assert len(full) == 2240 and len(settings) == 2008
    for s in settings:
        r = full[s["code"]]
        assert (str(r["quota"]), r["check"], r["mult"]) == (s["quota"], s["check"], s["mult"]), s["code"]


def test_order_file_covers_everyone_and_reads_back(full):
    orders = get_orders(116)
    assert orders.keys() == full.keys()
    for code, r in full.items():
        assert [frozenset(s.split("+")) for s in r["order"]] == orders[code], code
    # 使用者提供的簡章畫面：臺大牙醫只有一項
    assert full["001262"]["order"] == ["國+英+數A+自"]


def test_second_stage_shares_add_up(full):
    for code, r in full.items():
        s = r["second"]
        assert "total" not in s and sum(s["shares"].values()) + sum(i["share"] for i in s["items"]) == 100, code


def test_apcs_and_talent_are_kept():
    row = example(**{"程式識讀檢定": "4級", "程式實作檢定": "3級", "程式識讀篩選倍率": "--", "程式實作篩選倍率": "5", "數學A倍率": "3.5"})
    assert bi.checks(row) == "APCS識讀:4; APCS實作:3"
    assert bi.multipliers(row) == "數A:3.5; APCS實作:5"
    row = example(**{"校系種類": "美術", "術科項目1倍率": "4", "術科項目4倍率": "5.5", "術科項目4檢定": "均標", "術科項目2倍率": "0"})
    assert bi.checks(row) == "術科水墨書畫:均標"
    assert bi.multipliers(row) == "術科素描:4; 術科水墨書畫:5.5"
    row = example(**{"校系種類": "音樂", "術科項目1倍率": "◎"})
    assert bi.multipliers(row) == "術科主修:依主修"


def test_order_none_and_sequence():
    first, second, third = (f"同級分_分數_超額篩選順序{n}" for n in "一二三")
    assert bi.over_order(example(**{first: "(無)"})) == []
    assert [s for s, _ in bi.over_order(example(**{first: "學測國文、英文之級分總和", second: "學測自然級分"}))] == ["國+英", "自"]
    for bad in ({first: ""}, {second: "", third: "學測國文級分"}, {first: "面試成績"}, {second: "學測英文級分"}, {second: "(無)"}):
        with pytest.raises(ValueError):
            bi.over_order(example(**bad))


@pytest.mark.parametrize("bad", [
    {"國文檢定": "高標"}, {"自設科目組合": "國英體", "自設科目組合倍率": "3"}, {"自設科目組合": "國英"},
    {"校系種類": "體育", "術科項目2倍率": "5"}, {"術科項目1倍率": "5"}, {"性別要求": "混合", "招收男生名額": "3"},
])
def test_unknown_content_stops(bad):
    with pytest.raises(ValueError):
        bi.record(example(**bad))
