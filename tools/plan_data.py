"""把已交叉核對的當年分則接到落點，不改動預測或歷年頁面代碼。"""
import json
import re
from datetime import date
from urllib.parse import urlsplit

from catalog import identity
from common import DATA


def key(text):
    return identity(text).replace("覧", "覽").replace("–", "-").replace(".", "-").replace("_", "-")


def build_plan(placement):
    year = placement["year"]
    result = json.loads((DATA / f"placement/second_stage_{year}.json").read_text(encoding="utf-8"))
    if result["year"] != year:
        raise ValueError("二階分則與落點學年不同")
    rows, links = result["departments"], result["sources"]
    hosts = []
    for url in links + [result["rulesUrl"]]:
        parts = urlsplit(url)
        host = parts.hostname or ""
        if parts.scheme != "https" or not (host.endswith(".edu.tw") or host == "www.royalblue-education.com"):
            raise ValueError("二階分則來源網址錯誤")
        hosts.append(host)
    if set(result["limits"]) != {c[:3] for c in rows} or not all(1 <= n <= 6 for n in result["limits"].values()):
        raise ValueError("校別限填數未核對")
    for group in result["exclusive"]:
        if len(set(group)) < 2 or not set(group) <= rows.keys() or len({c[:3] for c in group}) != 1:
            raise ValueError("限擇一組校系代碼錯誤")
    if not result["special"].keys() <= rows.keys():
        raise ValueError("特殊限制不在本年度校系表")

    def valid(day):
        return date(year + 1911, 5, 1) <= date.fromisoformat(day) <= date(year + 1911, 5, 31)

    by_name = {}
    for code, row in rows.items():
        name = (key(row["school"]), key(row["name"]))
        if not re.fullmatch(r"[0-9]{6}", code) or name in by_name:
            raise ValueError(f"{code} 分則代碼或校系重複")
        by_name[name] = code
        refs = row["refs"]
        if (len(refs) not in (2, 3) or any(not 0 <= i < len(links) for i in refs)
                or [hosts[i] for i in refs[:2]] != ["k12.nnkieh.tn.edu.tw", "www.royalblue-education.com"]
                or (len(refs) == 3 and not hosts[refs[2]].endswith(".edu.tw"))):
            raise ValueError(f"{code} 來源不足")
        days = row["dates"]
        if (type(row["fee"]) is not int or not 0 <= row["fee"] <= 1500 or not valid(row["deadline"])
                or days != sorted(set(days)) or any(not valid(d) or d < row["deadline"] for d in days)):
            raise ValueError(f"{code} 日期或金額格式錯誤")
        if "result" in row and (len(refs) != 3 or "result" not in row["verified"] or
                                not valid(row["result"]) or row["result"] < max(days or [row["deadline"]])):
            raise ValueError(f"{code} 榜示日未核對")
    matches = {}
    for uid, dept in placement["departments"].items():
        name = key(dept["name"])
        # 115 男女分列，116 分則只有一列，規劃時依同一個 116 代碼防止重複。
        if uid.endswith(("-女", "-男")):
            name = name.removesuffix("(" + uid[-1] + ")")
        code = by_name.get((key(dept["school"]), name))
        # 116 年兩校的資科系更名資工系，僅限同一 APCS 組。另核對音樂主修項目表，
        # 只沿用列明的主修，擊樂、理論作曲不可據 115 年主修推論。
        if year == 116 and dept.get("setting_year") == 115 and not code:
            if uid in ("115:006432", "115:035172") and name == "資訊科學系(APCS組)":
                code = by_name.get((key(dept["school"]), "資訊工程學系(APCS組)"))
            elif ((uid.startswith("115:033252-") and name in
                   {f"音樂學系(A組)({s})" for s in ("鋼琴", "聲樂", "小提琴", "小號", "法國號")})
                  or (uid.startswith("115:038192-") and name == "音樂學系(A組)(鋼琴)")):
                code = by_name.get((key(dept["school"]), "音樂學系(A組)"))
        if "setting_year" not in dept:
            if code != uid:
                raise ValueError(f"{uid} 當年度分則校系不符")
        elif not code or code[:3] != uid.split(":")[-1][:3]:
            continue
        matches[uid] = code
    result["matches"] = matches
    return result
