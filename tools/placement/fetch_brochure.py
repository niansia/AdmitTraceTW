"""由 University TW 取得當年「申請入學」各校系的名額、檢定與倍率。

    python tools/placement/fetch_brochure.py 116

甄選會網站的 robots.txt 不允許程式讀取，所以改用整理簡章的第三方網站 University TW
（https://university-tw.ldkrsi.men/caac/ ）。每次執行都先確認對方 robots.txt 仍允許；一校一頁，
一秒最多一頁，已存過的不重抓。原始網頁放 data/raw/university_tw/<年>/（不進 git）。

第三方整理可能有誤，仍以正式簡章為準。核對方式見 brochure.py。
"""
from __future__ import annotations

import re
import sys
import time
import urllib.request
import urllib.robotparser
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
RAW = ROOT / "data/raw/university_tw"
SITE = "https://university-tw.ldkrsi.men"
AGENT = "brochure-reader/1.0"


def get(url):
    req = urllib.request.Request(url, headers={"User-Agent": AGENT})
    with urllib.request.urlopen(req, timeout=30) as r:
        return r.read(4 * 1024 * 1024).decode("utf-8")


def allowed():
    rules = urllib.robotparser.RobotFileParser()
    rules.parse(get(f"{SITE}/robots.txt").splitlines())
    return lambda path: rules.can_fetch(AGENT, SITE + path)


def main(year):
    ok = allowed()
    if not ok("/caac/"):
        sys.exit("對方 robots.txt 已不允許讀取，停止")
    index = get(f"{SITE}/caac/")
    if f"{year}年個人申請" not in index:
        sys.exit(f"網站目前不是 {year} 年資料，停止")
    # 只取一般大學（三碼數字）；j 開頭是科技校院，不走這個管道
    codes = sorted(set(re.findall(r'href=["\']?(?:/caac/)?(\d{3})/', index)))
    if len(codes) < 50:
        sys.exit(f"只找到 {len(codes)} 校，首頁格式可能改了，停止")
    folder = RAW / str(year)
    folder.mkdir(parents=True, exist_ok=True)
    new = size = 0
    for code in codes:
        path = folder / f"{code}.html"
        if not path.exists():
            time.sleep(1)
            page = get(f"{SITE}/caac/{code}/")
            if f"{year}年" not in page or "deps-table" not in page:
                sys.exit(f"{code} 的頁面格式和預期不同，停止")
            path.write_text(page, encoding="utf-8", newline="\n")
            new += 1
        size += path.stat().st_size
    print(f"{year} 年 {len(codes)} 校，新抓 {new} 頁，共 {size / 1048576:.1f} MB")


if __name__ == "__main__":
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(encoding="utf-8")
    main(int(sys.argv[1]))
