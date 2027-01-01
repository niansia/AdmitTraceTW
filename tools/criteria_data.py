"""共用年度分則清冊。變動以年度檔為準，術科與 APCS 倍率另取自當年簡章。"""

import json
import math
import re
from urllib.parse import urlsplit

from common import DATA, SUBJECTS
from standards import report_key

FIELDS = {"quota", "check", "stages", "order"}
REQUIRED = {"school", "name", "kind", "status", "previous", "now", "missing"}
OPTIONAL = {"was", "flags", "was_name", "source"}


def _unique(pairs):
    result = dict(pairs)
    if len(result) != len(pairs):
        raise ValueError("年度分則有重複代碼或欄位")
    return result


def _text(value):
    return isinstance(value, str) and bool(value.strip())


def _strings(values):
    return isinstance(values, list) and all(map(_text, values)) and len(values) == len(set(values))


def _subjects(text):
    return _text(text) and _strings(text.split("+")) and set(text.split("+")) <= set(SUBJECTS)


def _valid_setting(setting, *, past=False):
    if not isinstance(setting, dict) or not FIELDS <= setting.keys() <= FIELDS | ({"incomplete"} if past else set()):
        return False
    quota, check = setting["quota"], setting["check"]
    order, stages = setting["order"], setting["stages"]
    if (type(setting.get("incomplete", False)) is not bool
            or quota is not None and (type(quota) is not int or quota < 1)
            or check is not None and not isinstance(check, str)
            or order is not None and (not _strings(order) or not all(map(_subjects, order)))):
        return False
    if stages is None:
        return True
    if not isinstance(stages, list):
        return False
    previous = math.inf
    for stage in stages:
        if not isinstance(stage, list) or len(stage) != 2:
            return False
        ratio, subjects = stage
        if type(ratio) not in (int, float) or not 0 < ratio < previous or not _subjects(subjects):
            return False
        previous = ratio
    return True


def _valid_row(code, row):
    if not isinstance(row, dict) or not REQUIRED <= row.keys() <= REQUIRED | OPTIONAL:
        return False
    status, previous, now = row["status"], row["previous"], row["now"]
    if (not all(_text(row[k]) for k in ("school", "name", "kind"))
            or status not in ("same", "renamed", "regrouped", "added", "unseen")
            or not _strings(previous) or bool(previous) != (status in ("same", "renamed", "regrouped"))
            or any(not re.fullmatch(r"[0-9]{6}(?:-.+)?", uid) or uid[:3] != code[:3] for uid in previous)
            or not _valid_setting(now) or not _strings(row["missing"])
            or set(row["missing"]) != {k for k in FIELDS if now[k] is None}
            or not _strings(row.get("flags", []))):
        return False
    if status == "renamed":
        if not _text(row.get("was_name")) or not _text(row.get("source")):
            return False
        link = urlsplit(row["source"])
        if link.scheme != "https" or not link.hostname:
            return False
    if row.get("was") is None:
        return not row.get("flags")
    return status in ("same", "renamed") and len(previous) == 1 and _valid_setting(row["was"], past=True)


def load_year_changes(year):
    """回報清冊與分則頁共用同一份當年資料。保留 null、明列無比序和未提供的欄位。"""
    path = DATA / f"placement/changes_{year}.json"
    result = json.loads(path.read_text(encoding="utf-8"), object_pairs_hook=_unique)
    if (not isinstance(result, dict) or result.keys() != {"year", "previous_year", "departments", "gone"}
            or type(result["year"]) is not int or result["year"] != year
            or type(result["previous_year"]) is not int or result["previous_year"] != year - 1
            or not isinstance(result["departments"], dict) or not result["departments"]
            or not isinstance(result["gone"], dict)):
        raise ValueError("年度分則學年或校系清冊錯誤")
    schools, names, used = {}, set(), set()
    for code, row in result["departments"].items():
        if not re.fullmatch("[0-9]{6}", code) or not _valid_row(code, row):
            raise ValueError(f"{year} {code} 年度分則欄位不符")
        name = row["school"], row["name"]
        if name in names or schools.setdefault(code[:3], row["school"]) != row["school"]:
            raise ValueError(f"{year} {code} 年度分則校系重複或校碼不符")
        names.add(name)
        used.update(row["previous"])
    for uid, row in result["gone"].items():
        if (uid in used or not re.fullmatch(r"[0-9]{6}(?:-.+)?", uid)
                or not isinstance(row, dict) or row.keys() != {"school", "name", "kind", "quota"}
                or not all(_text(row[k]) for k in ("school", "name", "kind"))
                or type(row["quota"]) is not int or row["quota"] < 1):
            raise ValueError(f"{year - 1} {uid} 未對應組別欄位不符")
    return result


def _history(model, year):
    """同碼分列以 report_key 區分。找不到或不能唯一對應的列不產生連結。"""
    pages = {}
    for slug, dept in model["depts"].items():
        panel = dept["years"].get(year)
        if panel:
            uid = report_key(panel)
            pages[uid] = (slug, dept, panel) if uid not in pages else None
    return pages


def _special_multipliers(data):
    """只補無法用學測級分表示的倍率。明列 stages=[] 的組別沒有倍率篩選。"""
    from plan_data import key

    year = data["year"]
    path = DATA / f"placement/brochure_{year}.json"
    if not path.exists():
        return {}
    brochure = json.loads(path.read_text(encoding="utf-8"), object_pairs_hook=_unique)
    if (not isinstance(brochure, dict) or type(brochure.get("year")) is not int
            or brochure["year"] != year or not isinstance(brochure.get("departments"), dict)):
        raise ValueError(f"{year} 完整分則學年或清冊不符")
    result = {}
    for code, row in data["departments"].items():
        if row["now"]["stages"] is not None or code not in brochure["departments"]:
            continue
        entry = brochure["departments"][code]
        if not isinstance(entry, dict) or any(
            not _text(entry.get(field)) or key(entry[field]) != key(row[field]) for field in ("school", "name")
        ):
            raise ValueError(f"{year} {code} 完整分則校系不符")
        mult = entry.get("mult")
        if mult is None or mult == "":
            continue
        if not _text(mult):
            raise ValueError(f"{year} {code} 完整分則倍率格式不符")
        result[code] = mult
    return result


def build_criteria(model, placement):
    # 回報端只需要清冊，避免載入 catalog 的相依模組。
    from catalog import topic
    from plan_data import key

    year = placement["year"]
    data = load_year_changes(year)
    pages = _history(model, data["previous_year"])
    multipliers = _special_multipliers(data)

    def link(uid, row):
        match = pages.get(uid)
        if not match:
            return None
        slug, dept, panel = match
        if key(dept["school"]) != key(row["school"]) or dept["school_code"] != uid[:3]:
            return None
        # 分組調整由年度檔明列所有關聯組別，不能再以同名限制為一列。
        if row.get("status") != "regrouped":
            old_name = row.get("was_name", row["name"])
            if key(panel["name"]).replace("咨商", "諮商") != key(old_name).replace("咨商", "諮商"):
                return None
        return {"page": slug, "name": dept["name"], "code": panel["code"]}

    rows = []
    for code, row in data["departments"].items():
        history = [item for uid in row["previous"] if (item := link(uid, row))]
        prediction = placement["departments"].get(code)
        pid = None
        if (prediction and prediction.get("setting_year", placement.get("setting_year", year)) == year
                and all(key(row[k]) == key(prediction[k]) for k in ("school", "name"))):
            pid = prediction.get("page") or f"{year}-{code}"
        item = dict(row, code=code, group=topic(row["name"]), id=pid, history=history)
        if pid and row["status"] == "renamed" and not {"page", "former"} & prediction.keys():
            item["unlinked"] = True  # 預測沒有接上舊系名的歷年資料，頁面要提醒
        if code in multipliers:
            item["mult"] = multipliers[code]
        rows.append(item)
    gone = []
    for uid, row in data["gone"].items():
        match = link(uid, row)
        gone.append(dict(row, code=uid[:6], page=match["page"] if match else None))
    return {"year": year, "previous_year": data["previous_year"], "rows": rows, "gone": gone}
