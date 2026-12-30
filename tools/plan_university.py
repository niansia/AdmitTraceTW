"""整理申請入學二階甄試日期、費用與選填限制，僅供同年校系逐項比對。

    python tools/plan_university.py D:/path/to/cache --fetch --schools 001 004
    python tools/plan_university.py D:/path/to/cache
    python tools/plan_university.py CACHE --excel NK.xlsx --limits-pdf LIMITS.pdf --exclusive-pdf GROUPS.pdf

不加 --fetch 時只讀本機。University TW 只列日期，存入 uni.json。
南科實中的 116_申請入學校系資料.xlsx 原檔轉為 nk.json，含費用與日期。
三重高中的 116「招生學校暨可選填學系(組)數一覽表」與「限擇一組或特殊報名
限制校系一覽表」轉為 limits.json、exclusive.json、special.json。
僅另指定 PDF 時需 PyMuPDF。網站建置不使用本工具，也不應直接發布單一來源。
"""
from __future__ import annotations

import argparse
import csv
from datetime import date, datetime, timedelta
import html
import json
from pathlib import Path
import re
import time
import unicodedata
import urllib.request
import urllib.robotparser
from xml.etree import ElementTree as ET
from zipfile import ZipFile


ROOT = Path(__file__).resolve().parents[1]
HOST = "https://university-tw.ldkrsi.men"
AGENT = "brochure-reader/1.0"
WEEK = "一二三四五六日"
EXCEL_SOURCE = "https://k12.nnkieh.tn.edu.tw/modules/tadnews/index.php?nsn=1383"
PDF_SOURCE = "https://www3.schs.ntpc.edu.tw/p/405-1000-14678,c861.php"


def compact(text):
    return "".join(unicodedata.normalize("NFKC", text).split()).replace("臺", "台")


def sheet_day(value):
    # 原檔起迄日為 Excel 序號，另列第 2、3 天時常以日期文字儲存。
    if value.isdecimal():
        day = date(1899, 12, 30) + timedelta(days=int(value))
    else:
        day = datetime.strptime(value, "%Y/%m/%d %H:%M").date()
    if day.year != 2027:
        raise ValueError("校系資料含非 116 年的日期")
    return day


def sheet_record(row):
    fields = "".join(col for col in "KLMNO" if row.get(col))
    if fields not in ("", "KL", "M", "MN", "MNO"):
        raise ValueError("日期起迄不完整或和列舉混用")
    days = [sheet_day(row[col]) for col in fields]
    raw = ("～" if fields == "KL" else "、").join(f"{d.month}/{d.day}" for d in days)
    if fields == "KL":
        # 保留區間原意，展開僅供找出可能撞期的日期。
        start, end = days
        if start > end:
            raise ValueError("甄試日期起迄顛倒")
        days = [start + timedelta(days=i) for i in range((end - start).days + 1)]
    if days != sorted(set(days)) or not row["BR"].isdecimal():
        raise ValueError("日期順序、重複或甄試費用異常")
    return dict(school=row["B"], name=row["D"], dates=[d.isoformat() for d in days],
                fee=int(row["BR"]), raw=raw, url=EXCEL_SOURCE,
                deadline=sheet_day(row["J"]).isoformat(), announce=sheet_day(row["P"]).isoformat(),
                notice=sheet_day(row["I"]).isoformat(), review=sheet_day(row["Q"]).isoformat())


def read_excel(path):
    headers = dict(A="學校代號", B="學校名稱", C="學系代碼", D="學系名稱",
                   I="寄發或公告甄試通知", J="審查資料收件截止日", K="甄試日期起",
                   L="甄試日期迄", M="甄試日期1", N="甄試日期2", O="甄試日期3",
                   P="榜示日期", Q="複查日期", BR="甄試費用")
    result = {}
    with ZipFile(path) as z:
        sheets = ET.fromstring(z.read("xl/workbook.xml")).findall(".//{*}sheet")
        if len(sheets) != 1 or sheets[0].get("name") != "_116_申請入學校系資料":
            raise ValueError("請使用南科實中 116 年原始 Excel 檔")
        header_pending = True
        with z.open("xl/worksheets/sheet1.xml") as src:
            for _, item in ET.iterparse(src, events=["end"]):
                if not item.tag.endswith("}row"):
                    continue
                row = {}
                for cell in item:
                    col = cell.get("r", "").rstrip("0123456789")
                    if col in headers:
                        if cell.get("t") == "s" or cell.find("{*}f") is not None:
                            raise ValueError("只支援未另存、未加公式的原檔")
                        row[col] = "".join(cell.itertext()).strip()
                item.clear()
                if header_pending:
                    if row != headers:
                        raise ValueError("Excel 欄名或順序不符")
                    header_pending = False
                    continue
                code = row["C"]
                if not re.fullmatch("[0-9]{6}", code) or code[:3] != row["A"] or code in result:
                    raise ValueError(f"請核對表頭與校系代碼 {code}")
                result[code] = sheet_record(row)
    if len(result) != 2240:
        raise ValueError("116 年資料應有 2240 組，請確認來源版本")
    return result


def read_limits(pages, departments):
    schools = {code[:3]: row["school"] for code, row in departments.items()}
    limits = {}
    for page in pages:
        text = page.get_text()
        if "116學年度大學申請入學招生" not in compact(text):
            raise ValueError("選填數一覽表年份不符")
        for code, name, count in re.findall(r"^([0-9]{3})\s+([^\n]+)\s*\n([一二三四五六])\s*\n", text, re.M):
            if code in limits or compact(name) != compact(schools[code]):
                raise ValueError(f"選填數一覽表中校名或代碼不符 {code}")
            limits[code] = "零一二三四五六".index(count)
    if limits.keys() != schools.keys():
        raise ValueError("選填數一覽表學校不完整")
    return limits


def read_exclusive(pages, departments):
    groups, special = [], {}
    for page in pages:
        text = compact(page.get_text())
        if "116學年度大學申請入學招生" not in text:
            raise ValueError("選填限制一覽表年份不符")
        # 以最右欄跨列合併儲存格的上下框線分群。欄中文字常和中間那列同高。
        lines = [item["rect"] for item in page.get_drawings()]
        bounds = sorted({round((r.y0 + r.y1) / 2, 2) for r in lines
                         if r.x1 > 520 and r.width > 5 and r.height < 2})
        words = page.get_text("words")
        seen = []
        for top, bottom in zip(bounds[1:], bounds[2:]):
            cells = [w for w in words if top < (w[1] + w[3]) / 2 < bottom]
            codes = [w[4] for w in cells if re.fullmatch("[0-9]{6}", w[4])]
            title = compact("".join(w[4] for w in cells if w[0] > 488))
            for code in codes:
                row = departments[code]
                if compact(row["school"] + code + row["name"]) not in text:
                    raise ValueError(f"選填限制一覽表的校系名稱不符 {code}")
            if title == "限擇一組" and len(codes) >= 2 and len({c[:3] for c in codes}) == 1:
                groups.append(codes)
            elif title == "限衛福部審定符合申請資格學生報名":
                special.update(dict.fromkeys(codes, title))
            else:
                raise ValueError(f"無法確認選填限制 {title} {codes}")
            seen.extend(codes)
        if seen != re.findall(r"[0-9]{6}", text):
            raise ValueError("選填限制一覽表出現遺漏或順序不符")
    # 099292 兩項限制都要套用，不在這兩張清單之間去重。
    codes = [code for group in groups for code in group]
    if ((len(groups), len(codes), len(set(codes))) != (120, 302, 302)
            or set(special) != {"020592", "026292", "099292"}
            or set(codes).intersection(special) != {"099292"}):
        raise ValueError("116 年限擇一組或特殊報名限制表內容變動，請人工確認")
    return groups, special


def parse_dates(year, raw):
    """只收列舉且星期相符的日期。不把日期範圍當成需每日到場。"""
    if raw in ("", "--", "無", "無須到校", "免到校", "沒有舉辦或自由參加"):
        return []
    dates = []
    for part in raw.split("、"):
        m = re.fullmatch(r"\s*([0-9]{1,2})/([0-9]{1,2})\s*\(([一二三四五六日])\)\s*", part)
        if not m:
            raise ValueError("未支援的日期格式")
        day = date(year + 1911, int(m[1]), int(m[2]))
        if WEEK[day.weekday()] != m[3] or day.isoformat() in dates:
            raise ValueError("星期不符或日期重複")
        dates.append(day.isoformat())
    return sorted(dates)


def url_for(code):
    if not re.fullmatch(r"[0-9]{6}", code):
        raise ValueError("不是六碼校系代碼")
    return f"{HOST}/caac/{code[:3]}/{code}"


def parse(page, row):
    year, code = int(row["year"]), row["code"]
    header = re.search(rf"<h1 class=container>([^<]+)<br><small>{year}年個人申請</small>", page)
    if not header or html.unescape(header[1]) != row["school"] + row["name"]:
        raise ValueError("年度、學校或系組不符")
    if code[:3] != row["school_code"] or not re.search(
            rf"<dt>代碼</dt><dd><a [^>]*?/{year}_{code}\.htm[^>]*>{code}</a></dd>", page):
        raise ValueError("校系代碼不符")
    items = re.findall(r"<dt>甄試日期</dt><dd>([^<]*)</dd>", page)
    if len(items) != 1:
        raise ValueError("無法辨別甄試日期欄")
    raw = html.unescape(items[0]).strip()
    return dict(school=row["school"], name=row["name"], dates=parse_dates(year, raw),
                fee=None, raw=raw, url=url_for(code))


class SameSite(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, req, fp, code, msg, headers, newurl):
        raise ValueError("來源重新導向，請核對來源後重試")


def fetch(url):
    req = urllib.request.Request(url, headers={"User-Agent": AGENT})
    with urllib.request.build_opener(SameSite).open(req, timeout=30) as response:
        return response.read(4 * 1024 * 1024).decode("utf-8")


def save(cache, name, records):
    stage = cache / f"{name}.json.tmp"
    stage.write_text(json.dumps(records, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    stage.replace(cache / f"{name}.json")
    print(f"{name}.json 共 {len(records)} 筆")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("cache", type=Path)
    parser.add_argument("--year", type=int, default=116)
    parser.add_argument("--schools", nargs="+", help="下載這些學校的缺頁，其餘只讀本機")
    parser.add_argument("--fetch", action="store_true")
    parser.add_argument("--excel", type=Path, help=EXCEL_SOURCE)
    parser.add_argument("--limits-pdf", type=Path, help=PDF_SOURCE)
    parser.add_argument("--exclusive-pdf", type=Path, help=PDF_SOURCE)
    args = parser.parse_args()
    args.cache.mkdir(exist_ok=True, parents=True)
    if args.excel or args.limits_pdf or args.exclusive_pdf:
        if args.year != 116 or not args.excel or args.fetch or args.schools:
            parser.error("Excel 與限制表請另外指定 116 年 --excel 原始檔，不與網頁下載混用")
        result = read_excel(args.excel)
        outputs = {"nk": result}
        if args.limits_pdf or args.exclusive_pdf:
            import pymupdf
            if args.limits_pdf:
                with pymupdf.open(args.limits_pdf) as doc:
                    outputs["limits"] = read_limits(doc, result)
            if args.exclusive_pdf:
                with pymupdf.open(args.exclusive_pdf) as doc:
                    outputs["exclusive"], outputs["special"] = read_exclusive(doc, result)
        for name, records in outputs.items():
            save(args.cache, name, records)
        return
    with (ROOT / f"data/placement/settings_{args.year}.csv").open(encoding="utf-8-sig", newline="") as f:
        rows = list(csv.DictReader(f))
    if any(int(row["year"]) != args.year for row in rows) or len({row["code"] for row in rows}) != len(rows):
        raise ValueError("設定年份不合或同碼有多組，請先核對")
    rules = urllib.robotparser.RobotFileParser()
    if args.fetch:
        rules.parse(fetch(HOST + "/robots.txt").splitlines())
    result = {}
    for row in rows:
        code = row["code"]
        url = url_for(code)
        path = args.cache / f"{code}.html"
        if not path.exists():
            if not args.fetch or args.schools and code[:3] not in args.schools:
                continue
            if not rules.can_fetch(AGENT, url):
                raise ValueError("來源的 robots.txt 不允許讀取，停止")
            time.sleep(max(1, rules.crawl_delay(AGENT) or 1))
            page = fetch(url)
            parse(page, row)
            path.write_text(page, encoding="utf-8")
        try:
            result[code] = parse(path.read_text(encoding="utf-8"), row)
        except ValueError as exc:
            print(f"{code} 略過，{exc}")
    save(args.cache, "uni", result)
    print(f"其中 {sum(bool(row['dates']) for row in result.values())} 筆有日期")


if __name__ == "__main__":
    main()
