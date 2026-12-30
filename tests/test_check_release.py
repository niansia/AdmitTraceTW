"""用合成資料檢查離線重播，不依賴本機原表或更動現有檔案。"""

import json
import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "tools"))
import audit
import check_release
from common import write_csv


@pytest.fixture
def replay(tmp_path, monkeypatch):
    public, private = tmp_path / "published", tmp_path / "audit"
    public.mkdir()
    private.mkdir()
    monkeypatch.setattr(audit, "PUBLIC", public)
    monkeypatch.setattr(audit, "PRIVATE", private)
    for year in audit.YEARS:
        (public / f"{year}.json").write_text(json.dumps({"year": year, "n": 1}), encoding="utf-8")
    calls = []

    def fake_audit(year):
        assert audit.PUBLIC != public and audit.PRIVATE != private
        calls.append((year, audit.PUBLIC, audit.PRIVATE))
        audit.PUBLIC.mkdir(exist_ok=True)
        (audit.PUBLIC / f"{year}.json").write_text(
            json.dumps({"n": 1, "year": year}, indent=2), encoding="utf-8"
        )
        row = {"code": "001012", "status": "accepted", "previous": "舊判讀ID", "comment": "私人留言"}
        rows = [
            dict(row, row=2, route="above", score="不應外流 Ａ，14"),
            dict(row, row=3, route="at", score="不應外流a14"),
            dict(row, row=4, route="below", score="另一份原文"),
            dict(row, row=5, route="above", score="私下待查"),
            dict(row, row=6, route="below", score="非舊判讀", previous=""),
        ]
        write_csv(audit.PRIVATE / f"{year}.csv", rows, rows[0].keys())
        item = {
            "校系代碼": "001012",
            "學校": "測試大學",
            "系組": "外交學系",
            "分列": "女",
            "超篩項次": "2",
            "科目": "英",
            "一致筆數": "3",
            "原表列號": "2、3、6",
            "狀態": "比序已核",
        }
        evidence = [
            item,
            dict(item, 超篩項次="1", 科目="國", 一致筆數="1", 原表列號="4", 狀態="單筆參考"),
            dict(item, 科目="數B", 原表列號="2、3、5", 狀態="缺同年分則，暫不公開"),
        ]
        write_csv(audit.PRIVATE / f"{year}-evidence.csv", evidence if year == 115 else [], item.keys())

    monkeypatch.setattr(audit, "audit_year", fake_audit)
    return public, private, calls


def test_replay_only_writes_redacted_checklist(replay):
    public, private, calls = replay
    before = {p: p.read_bytes() for p in public.iterdir()}
    path = check_release.check_release()
    assert path == private / "上線前複核.md"
    assert list(private.iterdir()) == [path]
    assert {p: p.read_bytes() for p in public.iterdir()} == before
    assert [year for year, _, _ in calls] == list(range(111, 116))
    assert audit.PUBLIC == public and audit.PRIVATE == private
    assert all(not a.exists() and not b.exists() for _, a, b in calls)
    text = path.read_text(encoding="utf-8")
    assert "（2 項）" in text and "（1 項）" in text
    assert "115 | 001012 測試大學 外交學系（女） | 2 | 英 | 3 | 2、3" in text
    assert "2（高於末關）" in text and "4（未達檢定或倍率）" in text
    assert "仍可能是不同人" in text
    for value in ("私人留言", "舊判讀ID", "不應外流", "另一份原文", "私下待查", "數B", "6（"):
        assert value not in text


@pytest.mark.parametrize("problem", ["missing", "changed", "broken", "type_changed"])
def test_failure_keeps_existing_checklist_and_restores_paths(replay, problem):
    public, private, calls = replay
    path = private / "上線前複核.md"
    path.write_text("前次紀錄", encoding="utf-8")
    last = public / "115.json"
    if problem == "missing":
        last.unlink()
    elif problem == "broken":
        last.write_text("{", encoding="utf-8")
    else:
        n = True if problem == "type_changed" else 2
        last.write_text(json.dumps({"year": 115, "n": n}), encoding="utf-8")
    with pytest.raises(ValueError):
        check_release.check_release()
    assert path.read_text(encoding="utf-8") == "前次紀錄"
    assert audit.PUBLIC == public and audit.PRIVATE == private
    assert calls and all(not a.exists() and not b.exists() for _, a, b in calls)
