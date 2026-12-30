"""ingest.py：欄位對應、個資欄丟棄、校系比對、人工校正。用暫存資料夾，不碰真的 data/。"""
import csv
import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "tools"))
import ingest  # noqa: E402


def write(path: Path, header, rows):
    path.parent.mkdir(parents=True, exist_ok=True)
    with open(path, "w", encoding="utf-8-sig", newline="") as f:
        w = csv.writer(f)
        w.writerow(header)
        w.writerows(rows)


def read(path: Path):
    with open(path, encoding="utf-8-sig", newline="") as f:
        return list(csv.DictReader(f))


@pytest.fixture
def data(tmp_path, monkeypatch):
    monkeypatch.setattr(ingest, "DATA", tmp_path)
    write(tmp_path / "departments" / "115.csv",
          ["year", "code", "school", "name", "group", "subjects", "screening", "over_order", "quota"],
          [[115, "001582", "國立臺灣大學", "資訊工程學系", "資訊", "英 數A 自", "英+自:10; 數A:2.5", "英+數A+自", 57],
           [115, "001012", "國立臺灣大學", "電機工程學系", "工程", "國 英 數A 自", "數A:5", "國+英+數A+自", 40]])
    write(tmp_path / "raw" / "115.csv",
          ["時間戳記", "電子郵件地址", "學校", "申請的科系名稱", "當年採計科目", "此分數屬於哪一種", "成績", "想對學弟妹說的話"],
          [["2026/3/31", "a@b.c", "台大", "資工", "英數A自", "超篩級分", "超篩級分=43", "加油"],
           ["2026/3/31", "x@y.z", "國立臺灣大學", "電機工程學系", "國英數A自", "自己通過的分數", "國14英13數A15自14 通過", ""],
           ["2026/3/31", "", "國立臺灣大學", "資訊系", "", "", "國英社15數a11（前標）", ""],
           ["", "", "", "", "", "", "", ""]])
    return tmp_path


def test_clean_output_drops_private_columns(data):
    ingest.ingest_year(115)
    rows = read(data / "clean" / "115.csv")
    assert len(rows) == 3                       # 空白列略過
    text = (data / "clean" / "115.csv").read_text(encoding="utf-8-sig")
    assert "a@b.c" not in text and "加油" not in text and "2026/3/31" not in text


def test_school_alias_and_fuzzy_dept(data):
    ingest.ingest_year(115)
    rows = read(data / "clean" / "115.csv")
    assert rows[0]["dept_code"] == "001582"     # 台大資工 → 國立臺灣大學 資訊工程學系
    assert rows[0]["cutoffs"] == "over:?=43"
    assert rows[0]["status"] == "review"        # 模糊比對的校系要人工看過
    assert rows[1]["dept_code"] == "001012"
    assert rows[1]["status"] == "ok"
    assert rows[1]["scores"] == "國14 英13 數A15 自14"
    assert rows[1]["passed"] == "1"


def test_low_confidence_goes_to_review(data):
    ingest.ingest_year(115)
    review = read(data / "review" / "115.csv")
    ids = {r["id"] for r in review}
    assert "115-0003" in ids                     # 國英社15 很可疑


def test_override_applies_and_survives_rerun(data):
    ingest.ingest_year(115)
    first = read(data / "clean" / "115.csv")
    write(data / "overrides" / "115.csv",
          ["id", "raw_hash", "dept_code", "kind", "passed", "scores", "sums", "cutoffs", "status", "note"],
          [["115-0001", first[0]["raw_hash"], "001582", "over", "", "", "", "over1:英+數A+自=43", "", "人工確認：資工＝資訊工程學系"],
           ["115-0003", first[2]["raw_hash"], "001582", "", "", "-", "", "", "rejected", "國英社15 無法判讀"]])
    ingest.ingest_year(115)
    rows = {r["id"]: r for r in read(data / "clean" / "115.csv")}
    assert rows["115-0001"]["status"] == "ok"
    assert rows["115-0001"]["parsed_by"] == "manual"
    assert rows["115-0001"]["cutoffs"] == "over1:英+數A+自=43"
    assert rows["115-0003"]["status"] == "rejected"
    assert rows["115-0003"]["scores"] == ""


def test_override_skipped_when_row_changed(data, capsys):
    write(data / "overrides" / "115.csv", ["id", "raw_hash", "dept_code", "status"],
          [["115-0001", "deadbeef", "001582", "ok"]])
    ingest.ingest_year(115)
    rows = read(data / "clean" / "115.csv")
    assert rows[0]["parsed_by"] == "rule"
    assert "原文變了" in capsys.readouterr().out


def test_bad_override_format_raises(data):
    ingest.ingest_year(115)
    first = read(data / "clean" / "115.csv")
    write(data / "overrides" / "115.csv", ["id", "raw_hash", "cutoffs"],
          [["115-0001", first[0]["raw_hash"], "超篩43"]])
    with pytest.raises(ValueError):
        ingest.ingest_year(115)
