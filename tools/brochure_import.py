"""把學校公布的「116_申請入學校系資料.xlsx」轉成超篩順序與完整分則。維護時手動執行，不從網路取資料。

    python tools/brochure_import.py 116_申請入學校系資料.xlsx

來源：南科實中升學資訊網（SOURCE），2026-11-03 公布，共 2,240 組。輸出兩個檔：
    data/official/over_order/116.csv    同級分超額篩選順序，格式同 115.csv，k=0 是簡章寫明「(無)」
    data/placement/brochure_116.json    名額、檢定、倍率（含 APCS 與術科）、二階占比、同分參酌、審查資料

倍率與檢定的寫法和 settings_116.csv、115 官表相同，例如「數A:10; APCS實作:5」「術科素描:4; 國+英+社:6」。
欄名或內容不認得就停下來，不略過也不猜。
"""
from __future__ import annotations

import json
import re
import sys
from pathlib import Path
from xml.etree import ElementTree as ET
from zipfile import ZipFile

sys.path[:0] = [str(Path(__file__).resolve().parent), str(Path(__file__).resolve().parent / "official")]

from common import DATA, read_csv, write_csv  # noqa: E402
from over_order import FIELDS, NONE_RE, parse_item  # noqa: E402
from plan_data import key  # noqa: E402

YEAR = 116
SOURCE = "https://k12.nnkieh.tn.edu.tw/modules/tadnews/index.php?nsn=1383"
SUBJECTS = {"國文": "國", "英文": "英", "數學A": "數A", "數學B": "數B", "社會": "社", "自然": "自"}
RANKS = {"頂標", "前標", "均標", "後標", "底標"}
# 試算表只寫術科項目 1–5。項目名稱由同系 115 官表的倍率與檢定逐一對出，音樂另對照各系說明文字。
TALENT = {
    "音樂": ("術科主修", "術科副修", "術科樂理", "術科視唱", "術科聽寫"),
    "美術": ("術科素描", "術科彩繪技法", "術科創意表現", "術科水墨書畫", "術科美術鑑賞"),
    "體育": ("術科體育百分等級",),
}
BY_MAJOR = "◎"  # 主修倍率依樂器另列，這份試算表沒有


def read_sheet(path):
    with ZipFile(path) as z:
        names = [s.get("name") for s in ET.fromstring(z.read("xl/workbook.xml")).findall(".//{*}sheet")]
        if names != [f"_{YEAR}_申請入學校系資料"]:
            raise ValueError(f"請使用南科實中公布的 {YEAR} 年原始檔")
        head, rows = None, []
        with z.open("xl/worksheets/sheet1.xml") as src:
            for _, item in ET.iterparse(src):
                if not item.tag.endswith("}row"):
                    continue
                cells = {}
                for c in item:
                    if c.get("t") == "s" or c.find("{*}f") is not None:
                        raise ValueError("只支援未另存、未加公式的原檔")
                    cells[c.get("r").rstrip("0123456789")] = "".join(c.itertext()).replace("_x000d_", "").strip()
                item.clear()
                if head is None:
                    head = cells
                else:
                    rows.append({head[k]: v for k, v in cells.items()})
    return rows


def number(text):
    """「3.0」→ 3，空白和「--」→ 0。"""
    value = float(text) if text not in (None, "", "--") else 0
    return int(value) if value == int(value) else value


def filled(row, name):
    return row.get(name) not in (None, "", "--")


def talent_items(row):
    names = TALENT.get(row["校系種類"], ())
    for i in range(1, 6):
        used = any(filled(row, f"術科項目{i}{k}") and row[f"術科項目{i}{k}"] != "0" for k in ("檢定", "倍率", "採計"))
        if used and i > len(names):
            raise ValueError(f"{row['學系代碼']} 術科項目 {i} 不認得")
        if used:
            yield names[i - 1], row.get(f"術科項目{i}檢定"), row.get(f"術科項目{i}倍率"), row.get(f"術科項目{i}採計")


def checks(row):
    out = []
    for name, rank in [(s, row.get(n + "檢定")) for n, s in SUBJECTS.items()]:
        if rank not in (None, "", "--"):
            if rank not in RANKS:
                raise ValueError(f"{row['學系代碼']} 檢定 {rank} 不認得")
            out.append(f"{name}:{rank}")
    if filled(row, "大考英聽檢定"):
        out.append("英聽:" + re.fullmatch("([ABC])級", row["大考英聽檢定"])[1])
    for k in ("識讀", "實作"):
        if filled(row, f"程式{k}檢定"):
            out.append(f"APCS{k}:" + re.fullmatch("([1-5])級", row[f"程式{k}檢定"])[1])
    out += [f"{name}:{rank}" for name, rank, *_ in talent_items(row) if rank not in (None, "", "--")]
    return "; ".join(out)


def multipliers(row):
    out = [f"{s}:{number(row[n + '倍率'])}" for n, s in SUBJECTS.items() if number(row[n + "倍率"])]
    if (combo := row["自設科目組合"]) != "--":
        parts = re.findall("國|英|數A|數B|社|自", combo)
        if "".join(parts) != combo or len(parts) < 2 or not number(row["自設科目組合倍率"]):
            raise ValueError(f"{row['學系代碼']} 科目組合 {combo} 不認得")
        out.append(f"{'+'.join(parts)}:{number(row['自設科目組合倍率'])}")
    out += [f"APCS{k}:{number(row[f'程式{k}篩選倍率'])}" for k in ("識讀", "實作") if number(row.get(f"程式{k}篩選倍率"))]
    for name, _, mult, _ in talent_items(row):
        if mult == BY_MAJOR:
            out.append(f"{name}:依主修")
        elif number(mult):
            out.append(f"{name}:{number(mult)}")
    return "; ".join(out)


def over_order(row):
    """[(科目, 原文)]；簡章寫明「(無)」回傳空串列。"""
    texts = [row.get(f"同級分_分數_超額篩選順序{n}") or "" for n in "一二三四"]
    used = [t for t in texts if t]
    if not used or texts[:len(used)] != used:
        raise ValueError(f"{row['學系代碼']} 超篩順序空白或中間缺項")
    if NONE_RE.fullmatch(used[0]) and len(used) == 1:
        return []
    found = [(parse_item(t), t) for t in used]
    if any(s is None for s, _ in found) or len({s for s, _ in found}) != len(found):
        raise ValueError(f"{row['學系代碼']} 超篩順序看不懂或重複 {used}")
    return found


def record(row):
    shares = {"學測": number(row["佔甄選總成績比例"]), "術科": number(row.get("術科佔分比例"))}
    items = [dict(name=row[f"指定項目{i}"], share=number(row[f"指定項目{i}成績比"]), minimum=number(row[f"指定項目{i}檢定"]))
             for i in range(1, 7) if filled(row, f"指定項目{i}")]
    total = sum(shares.values()) + sum(i["share"] for i in items)
    out = dict(school=row["學校名稱"], name=row["學系名稱"], type=row["校系種類"], quota=int(row["招生名額"]))
    if row["性別要求"] != "--":
        out["by_gender"] = {"男": int(row["招收男生名額"]), "女": int(row["招收女生名額"])}
        if sum(out["by_gender"].values()) != out["quota"]:
            raise ValueError(f"{row['學系代碼']} 男女名額與總額不符")
    extra = {k: number(row.get(f"{k}外加名額")) for k in ("原住民", "離島", "願景計畫")}
    out.update(extra={k: v for k, v in extra.items() if v}, second_stage_seats=int(row["預定甄試人數"]),
               check=checks(row), mult=multipliers(row), order=[s for s, _ in over_order(row)])
    out["second"] = dict(
        shares={k: v for k, v in shares.items() if v}, items=items,
        weights={s: number(row[n + "採計"]) for n, s in SUBJECTS.items() if number(row[n + "採計"])},
        talent={name: number(w) for name, *_, w in talent_items(row) if number(w)},
        tiebreak=[row[f"同分參酌順序{i}"] for i in range(1, 5) if filled(row, f"同分參酌順序{i}")],
        documents=[row[f"審查資料{i}"] for i in range(1, 7) if filled(row, f"審查資料{i}")])
    if total != 100:
        out["second"]["total"] = total  # 原檔加總不是 100，照實保留供查核
    return out


def convert(rows):
    listed = json.loads((DATA / f"placement/second_stage_{YEAR}.json").read_text(encoding="utf-8"))["departments"]
    settings = {r["code"]: r for r in read_csv(DATA / f"placement/settings_{YEAR}.csv")}
    result, orders = {}, []
    for row in rows:
        code = row["學系代碼"]
        if code in result or code not in listed or code[:3] != row["學校代號"] or key(listed[code]["name"]) != key(row["學系名稱"]):
            raise ValueError(f"{code} 與今年校系清冊不符或重複")
        item = result[code] = record(row)
        if code in settings and (str(item["quota"]), item["check"], item["mult"]) != tuple(
                settings[code][k] for k in ("quota", "check", "mult")):
            raise ValueError(f"{code} 與 University TW 的名額、檢定或倍率不同，請查簡章")
        base = dict(year=YEAR, code=code, school=row["學校名稱"], name=row["學系名稱"])
        orders += [dict(base, k=k, subjects=s, raw=t) for k, (s, t) in enumerate(over_order(row), 1)] or [
            dict(base, k=0, subjects="", raw="(無)")]
    if result.keys() != listed.keys():
        raise ValueError("校系不完整")
    return result, orders


def main(path):
    result, orders = convert(read_sheet(path))
    write_csv(DATA / f"official/over_order/{YEAR}.csv", orders, FIELDS)
    pack = lambda obj: json.dumps(obj, ensure_ascii=False, separators=(",", ":"))  # noqa: E731
    body = ",\n".join(f"{pack(k)}:{pack(v)}" for k, v in result.items())
    (DATA / f"placement/brochure_{YEAR}.json").write_text(
        f'{{"year":{YEAR},"source":{pack(SOURCE)},"departments":{{\n{body}\n}}}}\n', encoding="utf-8", newline="\n")
    print(f"{len(result)} 組，超篩 {len(orders)} 列，明載無比序 {sum(r['k'] == 0 for r in orders)} 組")
    odd = {k: v["second"]["total"] for k, v in result.items() if "total" in v["second"]}
    print("二階占比加總不是 100：", odd or "無")


if __name__ == "__main__":
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(encoding="utf-8")
    main(Path(sys.argv[1]))
