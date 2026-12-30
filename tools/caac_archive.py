"""以 111 至 114 年甄選會原表和已判讀的格子重建 CSV，無需連線或重新 OCR。"""

from __future__ import annotations

import argparse
import hashlib
import sys
from pathlib import Path

from common import DATA, read_csv, write_csv

# 與既有的 official.py 及測試共用同一個模組匯入方式。
sys.path.insert(0, str(Path(__file__).resolve().parent / "official"))

REFERENCE = DATA / "official" / "caac"
LAYOUT = {25: (4, 11, 18), 17: (4, 7, 10), 29: (4, 10, 17), 30: (5, 11, 18)}


def crop(ink):
    ys, xs = ink.nonzero()
    if not len(xs):
        return ink[:0, :0]
    return ink[ys.min() : ys.max() + 1, xs.min() : xs.max() + 1]


def rows(path):
    from table import find_rows, load_gray

    gray = load_gray(path)
    for row in find_rows(gray):
        if len(row["boxes"]) < 10:
            continue
        start, end = row["y"]
        cells = [crop(gray[start + 1 : end, left + 1 : right] < 140) for left, right in row["boxes"]]
        if 9 <= cells[0].shape[0] <= 13:
            yield start, cells


def fingerprint(cells):
    """雜湊包含各格的尺寸、順序和筆畫，避免不同換行或欄位排列併為一筆。"""
    digest = hashlib.sha256()
    for cell in cells:
        digest.update(str(cell.shape).encode("ascii"))
        digest.update(cell.tobytes())
    return digest.hexdigest()[:24]


def groups(cells):
    first, mid, last = LAYOUT[len(cells)]
    for i, field in enumerate(("code", "gender", "name", "quota")):
        yield field, [cells[i]]
    yield "check", cells[first:mid]
    yield "mult", cells[mid:last]
    for cell in cells[last:-1]:
        if cell.shape[0] > 3:
            yield "step", [cell]


def load_cells(path=REFERENCE / "cells.csv"):
    result = {}
    for row in read_csv(path):
        key = (row["field"], row["fingerprint"])
        if key in result:
            raise ValueError(f"重複的格子 {key}")
        result[key] = row["value"]
    return result


def validate_steps(cells, mult, steps, position):
    """先保留原表的空關卡位置，再對照每關採計科目。"""
    from official import expected_steps

    factors = dict(item.split(":") for item in mult.split("; ") if item)
    ordered = expected_steps({s: float(v) for s, v in factors.items()})
    start = LAYOUT[len(cells)][2]
    slots = [i for i, cell in enumerate(cells[start:-1]) if cell.shape[0] > 3]
    if len(slots) != len(steps):
        raise ValueError(f"{position} 篩選關卡數量不符")
    for index, step in zip(slots, steps):
        if index >= len(ordered):
            raise ValueError(f"{position} 篩選關卡超出倍率欄")
        _, subjects, combo = ordered[index]
        names, score = step.split("=")
        actual = names.split("+")
        if not combo and set(actual) != subjects:
            raise ValueError(f"{position} 科目與倍率不符")
        maximum = sum(100 if s.startswith("術科") else 5 if s.startswith("APCS") else 15 for s in actual)
        if not 0 < float(score) <= maximum:
            raise ValueError(f"{position} 級分超出範圍")


def decode(source, top, cells, lookup):
    fields = {}
    steps = []
    position = f"{source['source']} y={top}"
    for field, group in groups(cells):
        key = (field, fingerprint(group))
        if key not in lookup:
            raise ValueError(f"{position} 格子未判讀 {key}")
        value = lookup[key]
        if field == "step":
            steps.append(value)
        else:
            fields[field] = value

    validate_steps(cells, fields["mult"], steps, position)
    if cells[-1].shape not in {(6, 5), (6, 6), (6, 7), (1, 9), (1, 10), (1, 11)}:
        raise ValueError(f"{position} 超篩符號無法判斷")
    if len(fields["code"]) != 6 or not fields["code"].startswith(source["school_code"]):
        raise ValueError(f"{position} 校系代碼不符")
    return dict(
        year=source["year"],
        school_code=source["school_code"],
        school=source["school"],
        **fields,
        steps="; ".join(steps),
        steps_raw=" | ".join(s.replace("+", "").replace("=", "") for s in steps),
        over=str(int(cells[-1].shape[0] == 6)),
        section="一般" if len(cells) == 25 else f"兩層版型({len(cells)}欄)",
        status="ok",
        issues="",
        uncertain="",
        source=source["source"],
        row=str(top),
        verified_by="",
        verified_user="",
    )


def extract(source, lookup, raw):
    path = raw / source["year"] / source["source"]
    if hashlib.sha256(path.read_bytes()).hexdigest() != source["sha256"]:
        raise ValueError(f"{path} 與判讀時的原表不同")
    arts = set(map(int, filter(None, source["art_rows"].split(";"))))
    records = []
    total = 0
    for top, cells in rows(path):
        total += 1
        if len(cells) in (29, 30) and top not in arts:
            continue
        records.append(decode(source, top, cells, lookup))
    if total != int(source["total"]) or len(records) != int(source["included"]):
        raise ValueError(f"{path} 列數不符")
    return records


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--raw", type=Path, default=DATA / "official_raw")
    parser.add_argument("--out", type=Path, help="另存重建的 CSV，省略時只核對現有檔案")
    args = parser.parse_args()
    sources = read_csv(REFERENCE / "sources.csv")
    lookup = load_cells()
    for year in ("111", "112", "113", "114"):
        records = []
        for source in sources:
            if source["year"] == year:
                records.extend(extract(source, lookup, args.raw))
        records.sort(key=lambda r: (r["code"], int(r["row"])))
        if args.out:
            from official import FIELDS

            write_csv(args.out / f"{year}.csv", records, FIELDS)
        elif records != read_csv(DATA / "official" / f"{year}.csv"):
            raise ValueError(f"{year} 重建內容有差異，請用 --out 另存並比對")
        print(f"{year} 學年度 {len(records)} 筆")


if __name__ == "__main__":
    main()
