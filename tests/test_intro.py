"""校系介紹：資料完整性、資格標籤的比對，以及介紹區塊的顯示規則。"""
import json
import re
import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "tools"))

import pages  # noqa: E402
from intro import page  # noqa: E402

I = page.load()


def ids(school, name):
    return [g["id"] for g in I.tags(school, name)]


def dept(school_code, name, years=None, school="測試大學"):
    return {"school_code": school_code, "school": school, "name": name, "years": years or {115: {}}}


@pytest.mark.parametrize("school,name,want", [
    ("002", "地理學系(青年儲蓄帳戶組)", ["youth-saving"]),
    ("001", "醫學系(公費生)", ["doctor-gov"]),              # 醫師公費不能套用師資公費的規定
    ("031", "語文教育學系(公費生A組)", ["teacher-gov"]),
    ("004", "成星招生己組(醫學系公費生)", ["ncku-star", "doctor-gov"]),
    ("001", "希望組乙組(地理及生傳)", ["ntu-hope"]),
    ("041", "希望組", []),                                   # 校內專屬組名不套用到別校
    ("003", "資訊工程學系(資安組)", ["security"]),
    ("001", "電機工程學系", []),
])
def test_tags_match_by_name_and_school(school, name, want):
    assert ids(school, name) == want


@pytest.mark.parametrize("school,name,want", [
    ("004", "電機工程學系(乙組)", "電機工程學類"),
    ("007", "薪火招生(醫學系)", "醫學學類"),                 # 括號裡是真正的科系
    ("001", "希望組乙組(地理及生傳)", None),                 # 跨系招生不硬套學類
    ("099", "不存在的新系", None),
    ("108", "東方語文學系日文組", "日語文學類"),
    ("007", "薪火招生(牙醫系)", "牙醫學類"),
    ("004", "成星招生己組(醫學系公費)", "醫學學類"),
    ("007", "薪火招生B組(醫事證照類學系)", None),
])
def test_major_is_matched_or_left_empty(school, name, want):
    assert I.major(school, name) == want


def test_source_files_are_consistent():
    assert set(I.majors) == set(I.major_id)
    assert all(m["learn"] and m["real"] for m in I.majors.values())
    assert {m for _, m in page.FALLBACK + page.OVERRIDE} <= set(I.majors)
    known = [m for v in I.voices["majors"] for m in v["to"]]
    assert set(known) <= set(I.majors) and len(known) == len(set(known))
    kinds = I.config["kinds"]
    for g in I.groups:
        assert g["kind"] in kinds and g["lead"] and g["points"]
        assert all(url.startswith("https://") for _, url in g["see"])
        re.compile(g["match"])
    voices = [v for part in I.voices.values() for v in part] + [g["voice"] for g in I.groups if "voice" in g]
    for v in voices:
        assert v["say"] and v["see"]
        for board, pid, title in v["see"]:
            assert re.fullmatch(r"[a-z_]+", board) and isinstance(pid, int) and title
            assert page.post_year(pid) >= 2020


def test_every_quoted_thread_is_labelled_as_personal_experience():
    html = I.section(dept("004", "電機工程學系(乙組)"), "")
    assert "這個系的學長姐" in html and "約 2025 年" in html
    assert "個人經驗" in html and "搜尋摘要改寫" in html
    assert "還沒找到" not in html
    # 沒有該系分享時要講明，不能讓同學類的說法看起來像在講這個系
    html = I.section(dept("050", "電機工程學系"), "")
    assert "這個系的學長姐" not in html and "還沒找到專門談這個系的公開分享" in html


def test_notice_shows_limits_before_scores_and_links_to_section():
    html = I.notice(dept("002", "地理學系(青年儲蓄帳戶組)"))
    assert "限定資格" in html and html.count('href="#intro"') == 2
    # 修課方式不是報名限制，不佔用表頭
    html = I.notice(dept("004", "全校不分系學士學位學程"))
    assert "limit-note" not in html and html.count('href="#intro"') == 1
    assert I.short_tags("004", "全校不分系學士學位學程") == []


def test_own_comments_link_to_their_year():
    html = I.section(dept("001", "電機工程學系", {114: {"advice": ["a", "b"]}, 115: {}}), "")
    assert '<a href="?year=114#advice-114">114 年 2 則</a>' in html


def test_text_is_escaped():
    html = I.section(dept("050", '<script>x</script>'), "")
    assert "<script>" not in html


def test_placement_file_covers_new_departments():
    from intro import index
    model = {"years": [114, 115], "depts": {"001572": {"years": {115: {}}, "school_code": "001", "name": "電機工程學系", "code": "001572"}}}
    data = index.data(model)
    assert data["majors"][str(data["d"]["001572"][0])] == "電機工程學類"
    assert "001572" not in data["new"] and data["new"]
    for major, tags in list(data["d"].values()) + list(data["new"].values()):
        assert major == 0 or str(major) in data["majors"]
        assert all(0 <= t < len(data["tags"]) for t in tags)
    json.dumps(data, ensure_ascii=False)


def test_every_new_group_leads_to_an_introduction():
    """116 新系組沒有校系頁，至少要有學類或相關校系可看。跨系組別的名單要和官方文件的系數一致。"""
    from aggregate import build_model
    from intro import index
    model = build_model()
    data = index.data(model)
    placement = json.loads((page.DATA / "placement/116.json").read_text(encoding="utf-8"))["departments"]
    new = {uid: row for uid, row in placement.items() if "page" not in row}
    assert len(new) == 206
    assert not [uid for uid in new if not data["new"][uid][0] and uid not in data["related"]]
    assert {uid: len(depts) for uid, (_, depts) in data["related"].items()} == {
        "007292": 6, "007302": 3, "007312": 2, "007322": 2, "007332": 3, "041332": 1}
    for uid, (_, depts) in data["related"].items():
        for name, slug in depts:
            assert (model["depts"][slug]["name"], model["depts"][slug]["school_code"]) == (name, uid[:3])
    # 往年 C 組收的是運醫系，不能套用 115 年的名單
    assert I.related("007", "薪火招生C組(運醫、醫化與香粧品學系)") is None
    assert "醫學檢驗生物技術學系" in I.section(dept("007", "薪火招生B組(醫事證照類)"), "")


def test_lists_show_the_limit_as_text():
    d = {**dept("002", "地理學系(青年儲蓄帳戶組)", {115: {"headline": None}}), "code": "002222", "group": "", "n_reports": 0,
         "trend": []}
    assert '<span class="dept-tag">限定資格</span>' in pages.table_rows([d], [115])
