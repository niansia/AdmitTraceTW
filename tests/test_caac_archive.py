"""歷年甄選會最低標準的來源、組別、欄位與重建防呆。"""

import sys
from collections import Counter
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "tools"))
from caac_archive import (
    DATA,
    REFERENCE,
    decode,
    extract,
    load_cells,
    read_csv,
    validate_steps,
)


@pytest.mark.parametrize("year,count", [("111", 1781), ("112", 1644), ("113", 1845), ("114", 1734)])
def test_archive(year, count):
    sources = [r for r in read_csv(REFERENCE / "sources.csv") if r["year"] == year]
    records = read_csv(DATA / "official" / f"{year}.csv")
    assert len(records) == count
    assert Counter(r["source"] for r in records) == {r["source"]: int(r["included"]) for r in sources}
    assert len({(r["school_code"], r["name"], r["gender"]) for r in records}) == count
    for source in sources:
        assert source["url"].startswith("https://www.cac.edu.tw/")
        assert source["url"].endswith(f"/{source['school_code']}.png")
        assert source["source"] == f"{year}_{source['school_code']}.png"
    for row in records:
        assert row["year"] == year
        assert row["code"].startswith(row["school_code"])
        assert row["status"] == "ok" and row["verified_user"] == ""
        assert row["over"] in ("0", "1")
        for step in filter(None, row["steps"].split("; ")):
            subjects, value = step.split("=")
            maximum = sum(
                100 if s.startswith("術科") else 5 if s.startswith("APCS") else 15
                for s in subjects.split("+")
            )
            assert 0 < float(value) <= maximum


def test_groups_not_merged():
    rows = read_csv(DATA / "official" / "111.csv")
    names = {row["code"]: row["name"] for row in rows}
    assert names["099042"] != names["099052"]
    assert names["099122"] != names["099132"]
    assert names["020282"] == "電機工程學系(APCS組)"
    assert {r["gender"]: r["steps"] for r in rows if r["code"] == "031192"} == {
        "男": "國=6; 英=3; 數B=3",
        "女": "國=3; 英=2",
    }


def test_unknown_cells_stop_import():
    np = pytest.importorskip("numpy")
    with pytest.raises(ValueError, match="格子未判讀"):
        decode({"source": "test.png"}, 15, [np.zeros((4, 4), dtype=bool)] * 25, {})


def test_empty_step_keeps_its_position():
    np = pytest.importorskip("numpy")
    pytest.importorskip("PIL")
    cells = [np.zeros((1, 10), dtype=bool)] * 25
    cells[19] = np.ones((12, 35), dtype=bool)
    validate_steps(cells, "國:9; 英:5", ["英=10"], "test")
    with pytest.raises(ValueError, match="科目與倍率不符"):
        validate_steps(cells, "國:9; 英:5", ["國=10"], "test")
    with pytest.raises(ValueError, match="級分超出範圍"):
        validate_steps(cells, "國:9; 英:5", ["英=16"], "test")


def test_edited_picture_stops_import(tmp_path):
    source = read_csv(REFERENCE / "sources.csv")[0]
    path = tmp_path / source["year"] / source["source"]
    path.parent.mkdir()
    path.write_bytes(b"changed")
    with pytest.raises(ValueError, match="與判讀時的原表不同"):
        extract(source, {}, tmp_path)


def test_first_source_when_available():
    first = read_csv(REFERENCE / "sources.csv")[0]
    raw = DATA / "official_raw"
    if not (raw / first["year"] / first["source"]).is_file():
        pytest.skip("未附原圖")
    pytest.importorskip("numpy")
    pytest.importorskip("PIL")
    rows = extract(first, load_cells(), raw)
    assert rows[0]["steps"] == "社=11; 英=9; 國=15"
    assert rows[0]["over"] == "1"
