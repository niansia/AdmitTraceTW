"""放榜當天的官方最低級分：先快速轉錄，用來擋掉不可能的超篩回報。

    python tools/minimums.py template     產生待填表，校系和關卡順序都先帶好，只要填數字
    python tools/minimums.py check        檢查填好的內容，列出還沒填的學校

待填表在 data/official/live/116.csv，可以填一部分就先用。還沒填的系組照常收件，不會誤擋。
這份只求快。正式的年度官表仍照 data/official/ 的雙重核對流程，核對完成後以正式官表為準。
"""

from __future__ import annotations

import argparse
import csv
import re
from collections import Counter

from common import DATA, SUBJECTS, combo_key, read_csv
from standards import possible
from submission import YEAR

FILE = DATA / f"official/live/{YEAR}.csv"
COLUMNS = ["code", "school", "name", "group", "steps", "over"]


def stages(mult):
    """簡章的倍率由高到低排成關卡，相同倍率的科目合併計算。"""
    groups = {}
    for entry in filter(None, map(str.strip, mult.split(";"))):
        subjects, ratio = entry.split(":")
        groups.setdefault(float(ratio), set()).update(subjects.split("+"))
    return [combo_key(groups[r]) for r in sorted(groups, reverse=True)]


def settings():
    return {r["code"]: r for r in read_csv(DATA / f"placement/settings_{YEAR}.csv")}


def parse(row, setting):
    """一列轉成 (關卡, 是否同分)。完全沒填回傳 None，只填一半視為漏填。"""
    parts = [p.strip() for p in row["steps"].split(";") if p.strip()]
    if not parts or all(p.endswith("=") for p in parts):
        return None
    steps, skipped = [], False
    for part in parts:
        if re.fullmatch(r"(APCS|術科)[^=]*=\d+(\.\d+)?", part):
            skipped = True  # 回報只抄學測級分，這一關不比，其餘關卡照樣檢查
            continue
        m = re.fullmatch(r"([^=]+)=(\d{1,2})", part)
        if not m:
            raise ValueError(f"關卡沒填完或格式不對：{part}")
        names, value = m[1].split("+"), int(m[2])
        if not set(names) <= set(SUBJECTS) or combo_key(names) != m[1]:
            raise ValueError(f"科目寫法不對：{m[1]}")
        if value > 15 * len(names):
            raise ValueError(f"超過滿級分：{part}")
        steps.append((m[1], value))
    # 關卡和簡章完全一致，才能確定最後一列就是末關，會比超篩的人都在這一關同分
    tie = not skipped and [name for name, _ in steps] == stages(setting["mult"])
    if not possible([constraints(steps, tie)]):
        raise ValueError("各關最低級分互相矛盾，請對照官方表格")
    return steps, tie


def constraints(steps, tie):
    return tuple(
        (frozenset(name.split("+")), n, n if tie and i == len(steps) - 1 else 15 * len(name.split("+")))
        for i, (name, n) in enumerate(steps)
    )


def load(file=None):
    """回傳 {代碼: {"rows": [(關卡, 是否同分)], "none": 沒有做超篩}}。"""
    file = file or FILE
    if not file.exists():
        return {}
    known, found, errors = settings(), {}, []
    for line, row in enumerate(read_csv(file), 2):
        code = row["code"].strip()
        if code not in known:
            if not re.fullmatch(r"\d{6}", code):
                errors.append(f"第 {line} 列 {code}：代碼要是六碼數字")
            continue  # 本站沒有收錄的系組，照官方表格整份轉錄時會遇到
        try:
            parsed = parse(row, known[code])
            if row["over"].strip() not in ("", "0", "1"):
                raise ValueError("over 只能填 0（沒有超篩）、1（有超篩）或留空")
        except ValueError as e:
            errors.append(f"第 {line} 列 {code} {known[code]['name']}：{e}")
            continue
        found.setdefault(code, []).append((parsed, row["over"].strip()))
    if errors:
        raise ValueError("最低級分有誤\n" + "\n".join(errors[:40]))
    result = {}
    for code, rows in found.items():
        # 同一代碼分成幾列時，只看有超篩的那幾列。每一列都填好才用，免得把另一組的考生擋掉。
        active = [parsed for parsed, over in rows if over != "0"]
        if all(active):
            result[code] = {"rows": active, "none": not active}
    return result


def allows(minimums, dept, subjects, value):
    """這個級分和官方結果對得上嗎。還沒轉錄的系組一律放行。"""
    item = minimums.get(dept[:6])
    if not item:
        return True
    if item["none"]:
        return False
    fact = (frozenset(subjects.split("+")), value)
    return any(possible([constraints(steps, tie)], [fact]) for steps, tie in item["rows"])


def template():
    if FILE.exists():
        raise SystemExit(f"{FILE} 已經存在，不覆蓋")
    FILE.parent.mkdir(parents=True, exist_ok=True)
    with FILE.open("w", encoding="utf-8-sig", newline="") as f:
        w = csv.writer(f)
        w.writerow(COLUMNS)
        for code, r in settings().items():
            w.writerow([code, r["school"], r["name"], "", ";".join(s + "=" for s in stages(r["mult"])), ""])
    print(f"已產生 {FILE}")


def report():
    known, done = settings(), load()
    left = Counter(r["school"] for code, r in known.items() if code not in done)
    extra = sorted({r["code"] for r in read_csv(FILE)} - known.keys()) if FILE.exists() else []
    loose = [c for c, item in done.items() if not item["none"] and not all(tie for _, tie in item["rows"])]
    print(f"已填 {len(done)}／{len(known)} 個系組，其中 {sum(i['none'] for i in done.values())} 個沒有做超篩")
    if loose:
        print("關卡和簡章不同，只檢查下限：", "、".join(loose[:20]), f"等 {len(loose)} 個" if len(loose) > 20 else "")
    if extra:
        print("本站沒有收錄，略過：", "、".join(extra[:20]), f"等 {len(extra)} 個" if len(extra) > 20 else "")
    if left:
        print("還沒填：", "、".join(f"{s} {n}" for s, n in left.items()))


def main():
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("command", choices=["template", "check"])
    if parser.parse_args().command == "template":
        template()
        return
    try:
        report()
    except ValueError as e:
        raise SystemExit(str(e)) from e


if __name__ == "__main__":
    main()
