"""匯入同年分則的核對值。維護時手動執行，不從網路取資料。"""
import argparse
import json
import re
import unicodedata
from pathlib import Path

from common import DATA


def key(value):
    return re.sub(r"\s", "", unicodedata.normalize("NFKC", value)).replace("台", "臺").replace("覧", "覽")


def prepare(files):
    def read(name):
        return json.loads((files / (name + ".json")).read_text(encoding="utf-8-sig"))

    school, table = read("nk"), read("royal")
    if len(school) != 2240 or school.keys() != table.keys():
        raise ValueError("兩表未收齊 116 年 2240 組")
    extra = read("official")
    for code, item in read("bulletin").items():
        if code in extra:
            other = extra[code]
            for k in ("school", "name", "dates", "fee", "deadline", "result"):
                if item.get(k) is not None and other.get(k) is not None and key(str(item[k])) != key(str(other[k])):
                    raise ValueError(f"{code} 兩份校方資料 {k} 不一致")
                if other.get(k) is not None and item.get(k) is None and other[k] != school[code]["announce" if k == "result" else k]:
                    raise ValueError(f"{code} 校方 {k} 與全國表不一致")
        extra[code] = item
    uni = read("uni")
    if not (extra.keys() | uni.keys()) <= school.keys():
        raise ValueError("額外來源的代碼不在全國表")
    refs, rows = [], {}
    def link(url):
        if url not in refs:
            refs.append(url)
        return refs.index(url)

    for code, a in sorted(school.items()):
        b = table[code]
        def same(source):
            return key(a["school"]) == key(source["school"]) and key(a["name"]) == key(source["name"])

        if not same(b) or any(a[k] != b[k] for k in ("dates", "fee", "deadline")):
            raise ValueError(f"{code} 兩表不一致，請回查原始分則")
        row = {k: a[k] for k in ("school", "name", "dates", "fee", "deadline")}
        row["refs"] = [link(a["url"]), link(b["url"])]
        if code in uni:
            u = uni[code]
            if not same(u) or a["dates"] != u["dates"]:
                raise ValueError(f"{code} University TW 需另查")
            row["uni"] = True
        if code in extra:
            v = extra[code]
            # 靜宜公告漏「學程」，不採這份額外佐證。南華分隔符號已逐一核對。
            if code.startswith("059"):
                v = {**v, "name": v["name"].replace("－", "")}
                if v["name"].endswith("學系青年儲蓄帳戶組"):
                    v["name"] = v["name"].replace("學系青年儲蓄帳戶組", "學系(青年儲蓄帳戶組)")
            if not same(v):
                if code != "018402":
                    raise ValueError(f"{code} 校方名稱不合 {v['name']} / {a['name']}")
            else:
                for k in ("dates", "fee", "deadline", "result"):
                    if v.get(k) is not None and v[k] != a["announce" if k == "result" else k]:
                        raise ValueError(f"{code} 校方 {k} 需另查")
                if v.get("result"):
                    row["result"] = v["result"]
                row["refs"].append(link(v["url"]))
                row["verified"] = [k for k in ("dates", "fee", "deadline", "result") if v.get(k) is not None]
        rows[code] = row
    payload = {"year": 116, "limits": read("limits"), "exclusive": read("exclusive"), "special": read("special"),
               "rulesUrl": "https://www3.schs.ntpc.edu.tw/p/405-1000-14678,c861.php", "sources": refs}
    pack = lambda obj: json.dumps(obj, ensure_ascii=False, separators=(",", ":"))
    lines = [pack(payload)[:-1] + ',"departments":{']
    lines.append(",\n".join(pack(k) + ":" + pack(v) for k, v in rows.items()))
    lines.append("}}")
    return "\n".join(lines) + "\n"


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("files", type=Path)
    args = parser.parse_args()
    (DATA / "placement/second_stage_116.json").write_text(prepare(args.files), encoding="utf-8")
