"""取得校系介紹要用的「對照與連結」，不取文章內容。

    python tools/intro/fetch.py collego     # 學類與校系對照 → data/intro/collego.csv
    python tools/intro/fetch.py ioh         # 學長姐講座連結 → data/intro/ioh.csv

- ColleGo!：內容有著作權，只記錄「哪個系屬於哪個學類」和頁面代號，介紹文字一律自己寫。
- IOH：只記錄學校、科系與講座連結，不記講者姓名、標題與照片。
- 每次先確認 robots.txt 允許，每秒最多一頁，網頁本身不存檔。
- Threads、Reddit、PTT 的 robots.txt 不允許程式讀取，Dcard 會擋下程式。不要替它們寫爬蟲。
"""
from __future__ import annotations

import csv
import html
import re
import sys
import time
import urllib.error
import urllib.parse
import urllib.request
import urllib.robotparser
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
OUT = ROOT / "data/intro"
AGENT = "brochure-reader/1.0"


class Site:
    def __init__(self, base):
        self.base = base
        self.rules = urllib.robotparser.RobotFileParser()
        self.rules.parse(self._read("/robots.txt").splitlines())

    def _read(self, path):
        url = urllib.parse.quote(self.base + path, safe=":/?&=%")
        with urllib.request.urlopen(urllib.request.Request(url, headers={"User-Agent": AGENT}), timeout=40) as r:
            return r.read(4 * 1024 * 1024).decode("utf-8", "replace")

    def get(self, path):
        if not self.rules.can_fetch(AGENT, self.base + path):
            sys.exit(f"robots.txt 不允許 {path}，停止")
        time.sleep(1)
        return self._read(path)


def clean(s):
    return re.sub(r"\s+", " ", html.unescape(re.sub(r"<[^>]+>", " ", s))).strip()


def write(name, fields, rows):
    OUT.mkdir(parents=True, exist_ok=True)
    with open(OUT / name, "w", encoding="utf-8-sig", newline="") as f:
        w = csv.writer(f, lineterminator="\n")
        w.writerow(fields)
        w.writerows(rows)
    print(f"{name}：{len(rows)} 列")


def schools():
    with open(ROOT / "data/placement/settings_116.csv", encoding="utf-8-sig", newline="") as f:
        return sorted({(r["school_code"], r["school"]) for r in csv.DictReader(f)})


def collego():
    site = Site("https://collego.edu.tw")
    index = site.get("/Highschool/MajorList")
    majors = sorted({int(i) for i in re.findall(r"current_major_id=(\d+)", index)})
    if len(majors) < 80:
        sys.exit(f"只找到 {len(majors)} 個學類，頁面格式可能改了")
    rows = []
    for i in majors:
        page = site.get(f"/Highschool/MajorIntro?current_major_id={i}")
        name = clean(re.search(r"<title>(.*?)</title>", page, re.S)[1]).split("-")[-1]
        found = {}
        for m in re.finditer(r'<a[^>]+dept_id=(\d{6})[^>]*>(.*?)</a>', page, re.S):
            text = clean(m[2])
            if len(text) > len(found.get(m[1], "")):
                found[m[1]] = text
        rows += [(i, name, k, v) for k, v in sorted(found.items())]
        print(i, name, len(found), flush=True)
    write("collego.csv", ("major_id", "major", "dept_id", "text"), rows)


def ioh():
    site = Site("https://ioh.tw")
    old = [("013", "國立交通大學"), ("013", "國立陽明大學"), ("100", "國立嘉義大學")]
    rows = set()
    for code, name in schools() + old:
        page, last = 1, 1
        while page <= last:
            try:
                t = site.get(f"/schools/{name}?page={page}")
            except urllib.error.HTTPError as e:
                print(code, name, e.code, flush=True)
                break
            last = max([last] + [int(p) for p in re.findall(r"/schools/[^\"?]+\?page=(\d+)", t)])
            for block in re.split(r'(?=<div class="block-index-list-explore d-flex">)', t)[1:]:
                talk = re.search(r'href="(/talks/[^"?#]+)"', block)
                dept = re.search(r'href="/departments/[^"]+">([^<]+)<', block)
                degree = re.search(r'class="tag identity"[^>]*>([^<]+)<', block)
                if talk and dept:
                    rows.add((code, name, clean(dept[1]), clean(degree[1]) if degree else "", site.base + talk[1]))
            page += 1
        print(code, name, last, len(rows), flush=True)
    write("ioh.csv", ("school_code", "school", "department", "degree", "url"), sorted(rows))


if __name__ == "__main__":
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(encoding="utf-8")
    {"collego": collego, "ioh": ioh}[sys.argv[1]]()
