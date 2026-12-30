"""下載大考中心「各科」與「2 至 4 科組合」級分人數累計表（111 至 115 學年度，共 10 個 xls）。

原檔放在 data/official_raw/ceec/（不進 git，不重新散布）；整理後的數字由 ceec.py 寫到 data/ceec/。
單檔超過 20 MB 會停下來，不會默默下載。
"""
from __future__ import annotations

import sys
import urllib.parse
import urllib.request
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
RAW = ROOT / "data/official_raw/ceec"
LIMIT = 20 * 1024 * 1024
POOL = "https://www.ceec.edu.tw/files/file_pool/1/"
INDEX = "https://www.ceec.edu.tw/xmdoc?xsmsid=0J018604485538810196"

FILES = {
    (111, "single"): "0M132343526033318514/22_各科級分人數分布表111.xls",
    (111, "combo"): "0M132343526668286531/23_2至4科不同科目組合級分人數分布表(合併)111.xls",
    (112, "single"): "0N117365954441151287/各科級分人數分布表.xls",
    (112, "combo"): "0N117365942728424215/2至4科不同科目組合級分人數分布表.xls",
    (113, "single"): "0O116531680534315264/22_各科級分人數百分比累計表113.xls",
    (113, "combo"): "0O116531680178283282/23_2至4科不同科目組合級分人數百分比累計表113.xls",
    (114, "single"): "0P108608685688557674/22_各科級分人數百分比累計表114.xls",
    (114, "combo"): "0P108608686222436601/23_2至4科不同科目組合級分人數百分比累計表114.xls",
    (115, "single"): "0Q110276782500703930/22_各科級分人數百分比累計表115.xls",
    (115, "combo"): "0Q110276783144672957/23_2至4科不同科目組合級分人數百分比累計表115.xls",
}


def url(key):
    return POOL + urllib.parse.quote(FILES[key], safe="/")


def path(key):
    return RAW / f"{key[0]}_{key[1]}.xls"


def main():
    RAW.mkdir(parents=True, exist_ok=True)
    for key in FILES:
        if path(key).exists():
            print("已有", path(key).name)
            continue
        with urllib.request.urlopen(url(key), timeout=60) as r:
            size = int(r.headers.get("Content-Length") or 0)
            if size > LIMIT:
                sys.exit(f"{path(key).name} 有 {size / 1048576:.1f} MB，超過 20 MB，先停下來確認")
            data = r.read(LIMIT + 1)
        if len(data) > LIMIT or data[:4] != b"\xd0\xcf\x11\xe0":
            sys.exit(f"{path(key).name} 不是預期的 xls 檔")
        path(key).write_bytes(data)
        print("下載", path(key).name, f"{len(data) / 1024:.0f} KB")


if __name__ == "__main__":
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(encoding="utf-8")
    main()
