"""比對今年與去年的校系分則，列出名額、檢定、倍率、超篩順序的變動與校系異動。

    python tools/year_changes.py 116

寫入 data/placement/changes_116.json（逐項差異）與 programs_116.json（教育部核定的新設、更名、整併、停招）。

今年的名額、檢定、倍率取自 brochure_<年>.json，超篩順序取自 data/official/over_order/<年>.csv。
有 APCS 或術科篩選的系組，stages 只能表示學測級分，寫出來會像少一關，所以列入 missing，完整倍率看 brochure 的 mult。
校系代碼每年重編，跨年只比對「校碼＋系名」，改名與整併以 data/official/program_changes_<年>.csv 為據：
    same       去年有同校同名的系組
    renamed    教育部核定更名，組別寫法也相同，逐項比較
    regrouped  同一系的分組寫法改變，或由數系整併，不逐項比較
    added      去年有這個系，但沒有這個組別（例如新增公費生或資安組）
    unseen     去年查無這個系。是否為新設看 programs_<年>.json，沒有列的不能說是新設
"""
from __future__ import annotations

import json
import re
import sys
from collections import Counter, defaultdict
from pathlib import Path

sys.path[:0] = [str(Path(__file__).resolve().parent), str(Path(__file__).resolve().parent / "placement")]

import brochure  # noqa: E402
import panel  # noqa: E402
from changes import compare  # noqa: E402
from common import DATA, read_csv  # noqa: E402
from plan_data import key  # noqa: E402
from standards import get_orders  # noqa: E402

KINDS = (("青年儲蓄", "青年儲蓄帳戶"), ("APCS", "APCS"), ("資安組", "資安"), ("公費", "公費"))
MOE_KINDS = ("新設", "更名", "整併更名", "整併", "停招", "裁撤")
OTHER = re.compile("APCS|術科")
SUFFIX = re.compile(r"\((?:男|女)\)$")


def kind(name):
    return next((label for word, label in KINDS if word in name), "一般")


def plain(name):
    return SUFFIX.sub("", key(name).replace("咨商", "諮商"))


def base(name):
    """去掉括號與組別，只留系名。「單簧管(豎笛)」有兩層括號，要由內往外去。"""
    name, last = plain(name), None
    while name != last:
        name, last = re.sub(r"\([^()]*\)", "", name), name
    found = re.match(r".+?(?:學系|學位學程|學士班)", name)
    return found[0] if found else name


def screening(stages):
    return [{"subj": frozenset(s.split("+")), "mult": float(m)} for m, s in stages]


def past(year):
    """去年官表每列的設定。代碼沿用網站的 report_key，男女與主修分列各自保留。"""
    orders = get_orders(year)
    for d in panel.load([year]):
        yield dict(uid=d.uid, code=d.code, school=d.school, name=d.name, quota=d.quota, check=d.check,
                   stages=[(s.mult, s.subjects) for s in d.stages], incomplete=bool(d.other) or not d.resolved,
                   order=orders.get(d.code))


def current(year):
    orders = get_orders(year)
    listed = json.loads((DATA / f"placement/brochure_{year}.json").read_text(encoding="utf-8"))["departments"]
    for code, r in listed.items():
        stages = None if OTHER.search(r["mult"]) else brochure.stages(r["mult"])
        yield dict(code=code, school=r["school"], name=r["name"], quota=r["quota"], check=r["check"],
                   stages=stages, order=orders.get(code))


def official(year):
    """教育部核定的異動，{(校碼, 正規化名稱): 該列}。名稱可以是整個系，也可以寫到組。"""
    rows = {}
    for r in read_csv(DATA / f"official/program_changes_{year}.csv"):
        where = r["school_code"], plain(r["name"])
        if int(r["year"]) != year or where in rows or r["kind"] not in MOE_KINDS or not r["source"].startswith("https://"):
            raise ValueError(f"核定異動的學年、類型或來源有誤 {where}")
        rows[where] = dict(r, previous=[x for x in r["previous"].split("、") if x])
    return rows


def order_text(order):
    return None if order is None else ["+".join(s for s in panel.ACADEMIC if s in part) for part in order]


def setting(row):
    return dict(quota=row["quota"], check=row["check"],
                stages=None if row["stages"] is None else [[m, s] for m, s in row["stages"]],
                order=order_text(row["order"]))


def differences(old, new):
    """同一系組今年和去年的差異。任一邊缺資料就不比那一項。"""
    flags = []
    if None not in (old["quota"], new["quota"]) and old["quota"] != new["quota"]:
        flags.append("名額增加" if new["quota"] > old["quota"] else "名額減少")
    if new["check"] is not None:
        rows = [dict(check=r["check"], incomplete=old["incomplete"] or new["stages"] is None,
                     screening=screening(r["stages"] or []),
                     order_known=r["order"] is not None, over_order=r["order"] or []) for r in (old, new)]
        flags += compare(*rows)["flags"]
    return flags


def match(r, notice, by_name, by_base, taken):
    """今年一組對去年的 (狀態, 去年各列)。"""
    school, full, root = r["code"][:3], plain(r["name"]), base(r["name"])
    if prev := by_name.get((school, full)):
        return "same", prev
    olds = [root]
    if notice and notice["kind"] == "更名":
        # 核定寫到組時直接用組名，只寫系名時保留原來的組別字樣再找
        exact = plain(notice["name"]) == full
        olds = [plain(x) for x in notice["previous"]]
        if prev := by_name.get((school, olds[0] if exact else olds[0] + full[len(root):])):
            return "renamed", prev
        olds = [base(x) for x in olds]
    elif notice and notice["previous"]:
        olds = [base(x) for x in notice["previous"]]
    # 青年儲蓄、公費等外加名額不算由一般組拆出來，只和同類的組別互相對照
    family = [p for name in dict.fromkeys(olds) for p in by_base.get((school, name), [])]
    prev = [p for p in family if kind(p["name"]) == kind(r["name"]) and (school, plain(p["name"])) not in taken]
    return ("regrouped" if prev else "added" if family else "unseen"), prev


def build(year):
    before, now, notices = list(past(year - 1)), list(current(year)), official(year)
    by_name, by_base = defaultdict(list), defaultdict(list)
    for r in before:
        by_name[r["code"][:3], plain(r["name"])].append(r)
        by_base[r["code"][:3], base(r["name"])].append(r)
    renames = {}  # 去年名稱 → 核定列，用來說明 gone
    for (school, _), n in notices.items():
        for name in n["previous"] or [n["name"]]:
            renames.setdefault((school, plain(name)), n)

    def notice_for(r, table):
        school = r["code"][:3]
        return table.get((school, plain(r["name"]))) or table.get((school, base(r["name"])))

    # 同名與改名先占走去年那一列，拆組、併組只分剩下的
    taken = {(r["code"][:3], plain(r["name"])) for r in now}
    for r in now:
        status, prev = match(r, notice_for(r, notices), by_name, by_base, taken)
        if status == "renamed":
            taken |= {(p["code"][:3], plain(p["name"])) for p in prev}

    out, used, programs = {}, set(), {"departments": {}, "gone": {}}
    for r in now:
        notice = notice_for(r, notices)
        status, prev = match(r, notice, by_name, by_base, taken)
        item = dict(school=r["school"], name=r["name"], kind=kind(r["name"]), status=status,
                    previous=[p["uid"] for p in prev], now=setting(r), missing=[
                        k for k in ("quota", "check", "stages", "order") if r[k] is None])
        if status == "renamed":
            item.update(was_name=prev[0]["name"], source=notice["source"])
        if status in ("same", "renamed") and len(prev) == 1:
            item["was"] = setting(prev[0])
            if prev[0]["incomplete"]:
                item["was"]["incomplete"] = True  # 去年官表有術科、APCS 或未列科目的關卡，倍率不比較
            item["flags"] = differences(prev[0], r)
        if notice and status != "same":
            # 新設的不該找到去年資料；更名與整併的至少要找得到原系，組別可以是新的
            if notice["kind"] in ("停招", "裁撤") or (prev if notice["kind"] == "新設" else status == "unseen"):
                raise ValueError(f"{r['code']} 與教育部核定的 {notice['kind']} 不符，請人工確認")
            programs["departments"][r["code"]] = dict(kind=notice["kind"], previous=notice["previous"])
        out[r["code"]] = item
        used.update(p["uid"] for p in prev)
    gone = {}
    for r in before:
        if r["uid"] in used:
            continue
        gone[r["uid"]] = dict(school=r["school"], name=r["name"], kind=kind(r["name"]), quota=r["quota"])
        if notice := notice_for(r, renames):
            if notice["kind"] != "新設":
                programs["gone"][r["uid"]] = dict(kind=notice["kind"])
                if notice["previous"]:
                    programs["gone"][r["uid"]]["now"] = notice["name"]
    source = {n["source"] for n in notices.values()}
    if len(source) != 1:
        raise ValueError("核定異動應出自同一份核定表")
    return (dict(year=year, previous_year=year - 1, departments=out, gone=gone),
            dict(year=year, source=source.pop(), **programs))


def write(path, result):
    """一組一行，改資料時看得出差在哪裡。"""
    pack = lambda obj: json.dumps(obj, ensure_ascii=False, separators=(",", ":"))  # noqa: E731
    head = pack({k: v for k, v in result.items() if k not in ("departments", "gone")})[:-1]
    body = ["\n" + pack(name) + ":{\n" + ",\n".join(f"{pack(k)}:{pack(v)}" for k, v in result[name].items()) + "\n}"
            for name in ("departments", "gone")]
    path.write_text(head + "," + ",".join(body) + "}\n", encoding="utf-8", newline="\n")


def main(year):
    result, programs = build(year)
    write(DATA / f"placement/changes_{year}.json", result)
    write(DATA / f"placement/programs_{year}.json", programs)
    rows = result["departments"].values()
    print(f"{year} 年 {len(rows)} 組，", dict(Counter(r["status"] for r in rows)), f"，去年有今年無 {len(result['gone'])}")
    print("變動", dict(Counter(f for r in rows for f in r.get("flags", []))))
    print("核定", dict(Counter(r["kind"] for r in programs["departments"].values())),
          "，去年有今年無", dict(Counter(r["kind"] for r in programs["gone"].values())))
    print("缺", dict(Counter(k for r in rows for k in r["missing"])))


if __name__ == "__main__":
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(encoding="utf-8")
    main(int(sys.argv[1]))
