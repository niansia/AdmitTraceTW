"""落點頁的全國名次：建置資料要和大考中心的表一致，預測用到的組合都要查得到。"""
import csv
import json
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "tools"))

import cumulative


def test_payload_keeps_every_official_number():
    data = cumulative.build_cumulative()
    with open(ROOT / "data/ceec/cumulative.csv", encoding="utf-8-sig", newline="") as f:
        rows = list(csv.DictReader(f))
    assert len(rows) == sum(len(t) for years in data["counts"].values() for t in years)
    for r in rows:
        table = data["counts"][r["subjects"]][data["years"].index(int(r["year"]))]
        grade = int(r["grade"])
        assert table[grade] == int(r["count"]) and sum(table[grade:]) == int(r["above"])


def test_every_forecast_stage_has_an_official_table():
    forecast = json.loads((ROOT / "data/placement/116.json").read_text(encoding="utf-8"))
    data = cumulative.build_cumulative()
    assert forecast["table_year"] in data["years"]
    used = {s["subjects"] for d in forecast["departments"].values() for s in d["stages"]}
    assert used and used <= data["counts"].keys()
    assert set(cumulative.source_links(forecast["table_year"])) == {"single", "combo"}
    assert cumulative.source_links(999) == {}


@pytest.mark.parametrize("broken, message", [
    ("115,國,15,1,1\n115,國,14,1,1\n", "不完整"),
    ("".join(f"115,國,{g},1,{16 - g + (g == 3)}\n" for g in range(15, -1, -1)), "累計人數不符")])
def test_broken_table_stops_the_build(tmp_path, monkeypatch, broken, message):
    (tmp_path / "cumulative.csv").write_text("year,subjects,grade,count,above\n" + broken, encoding="utf-8")
    monkeypatch.setattr(cumulative, "SOURCE", tmp_path)
    with pytest.raises(ValueError, match=message):
        cumulative.build_cumulative()
