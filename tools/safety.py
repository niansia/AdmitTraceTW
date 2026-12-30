"""建站時的最後一道檢查。

頁面上的字串都經過 esc()，正常情況不會有問題。這裡防的是漏網之魚：公開文章、簡章或題庫裡混進程式碼，
或改版時不小心用了行內程式、外部資源。只要出現一處就停止建置，不會發布出去。
"""
from __future__ import annotations

import csv
import json
import re
import stat
from html import unescape
from pathlib import Path

DATA_TYPES = {' type="application/ld+json"', ' type="application/json" id="dept-data"', ' type="application/json" id="iv-index"'}
APP = re.compile(r' type="module" src="/static/js/app\.js\?v=[0-9a-f]+"')
SCRIPT = re.compile(r"<script\b([^>]*)>(.*?)</script\b[^>]*>", re.S | re.I)
TAG = re.compile(r"<([a-zA-Z][\w:-]*)((?:\s+[^\s=>/\"']+(?:\s*=\s*(?:\"[^\"]*\"|'[^']*'|[^\s>\"']+))?)*)\s*/?>")
ATTR = re.compile(r"([^\s=>/\"']+)(?:\s*=\s*(?:\"([^\"]*)\"|'([^']*)'|([^\s>\"']+)))?")
BANNED = {"iframe", "frame", "object", "embed", "applet", "base", "form", "style", "portal"}
# 會自動載入的屬性只能指向本站。a 的 href 是使用者自己點的，可以連到外面。
LOADS = {"src", "srcset", "data", "poster", "background", "action", "formaction", "ping"}
SAFE_LINK = re.compile(r"(?:https?://[^\s/]|mailto:[\w.+-]+@|/(?!/)|[#?])")
RISKY = re.compile(r'"\s*(?:javascript|vbscript|data)\s*:', re.I)


class Unsafe(ValueError):
    pass


def site_origin(value: str) -> str:
    """正式網址只接受一個 HTTPS 網域。空字串沿用本機建置。"""
    if not value:
        return ""
    error = Unsafe("SITE_URL 請填 https:// 開頭的正式網域，不含帳號、路徑、連接埠或查詢參數")
    match = re.fullmatch(r"https://([^/]+)/?", value, flags=re.I | re.ASCII)
    if not match or any(c.isspace() or not c.isprintable() for c in value):
        raise error
    try:
        host = match[1].encode("idna").decode("ascii").lower()
    except UnicodeError:
        raise error from None
    labels = host.split(".")
    if (len(host) > 253 or len(labels) < 2 or labels[-1].isdigit()
            or not all(re.fullmatch(r"[a-z0-9](?:[a-z0-9-]{0,61}[a-z0-9])?", label) for label in labels)):
        raise error
    return "https://" + host


def public_assets(root: Path):
    """只複製網站用的直接子檔案，不走符號連結或 Windows 目錄接合點。"""
    kinds = {"css": {".css"}, "js": {".js"}, "img": {".svg", ".png", ".ico"}}

    def check_path(path):
        info = path.lstat()
        if stat.S_ISLNK(info.st_mode) or getattr(info, "st_file_attributes", 0) & stat.FILE_ATTRIBUTE_REPARSE_POINT:
            raise Unsafe("靜態資源不可使用連結或目錄接合點")
        return info.st_mode

    check_path(root)
    assets = []
    for folder in sorted(root.iterdir()):
        if folder.name not in kinds or not stat.S_ISDIR(check_path(folder)):
            raise Unsafe("site/static 只能放 css、js 和 img 資源目錄")
        for path in sorted(folder.iterdir()):
            if (not stat.S_ISREG(check_path(path)) or path.name.startswith(".")
                    or path.suffix not in kinds[folder.name]):
                raise Unsafe("靜態資源格式不符，請移出私人檔案或確認公開格式")
            assets.append(path)
    return assets


def check_script(name, attrs, code, theme):
    if attrs == "" and code == theme:
        return
    if APP.fullmatch(attrs) and not code:
        return
    if attrs in DATA_TYPES and "<" not in code:
        json.loads(code)
        return
    raise Unsafe(f"{name} 有不在名單上的程式：<script{attrs}>{code[:60]}")


def check_page(name, text, theme):
    for attrs, code in SCRIPT.findall(text):
        check_script(name, attrs, code, theme)
    rest = SCRIPT.sub("", text)
    if re.search(r"<\s*/?\s*script", rest, re.I):
        raise Unsafe(f"{name} 有沒關好的 <script>")
    tags = TAG.findall(rest)
    if len(tags) != len(re.findall(r"<[a-zA-Z]", rest)) or "<!--" in rest:
        raise Unsafe(f"{name} 有讀不懂的標籤，可能是內容沒有轉義")
    for tag, attrs in tags:
        if tag.lower() in BANNED:
            raise Unsafe(f"{name} 用了不允許的 <{tag}>")
        found = {k.lower(): unescape(a or b or c) for k, a, b, c in ATTR.findall(attrs)}
        for key, value in found.items():
            if key.startswith("on") or key in ("style", "http-equiv", "srcdoc"):
                raise Unsafe(f"{name} 的 <{tag}> 用了行內屬性 {key}")
            # 設定網域後，canonical 會是完整網址，瀏覽器不會去載入
            local = key in LOADS or (key == "href" and tag == "link" and found.get("rel") != "canonical")
            if local and not re.match(r"/(?!/)", value):
                raise Unsafe(f"{name} 的 <{tag} {key}> 載入了外部內容：{value[:80]}")
            if key == "href" and not SAFE_LINK.match(value):
                raise Unsafe(f"{name} 有可疑的連結：{value[:80]}")
        if found.get("target") == "_blank" and "noopener" not in found.get("rel", ""):
            raise Unsafe(f"{name} 開新分頁的連結少了 noopener")


def check(name, text, theme):
    if name.endswith(".html"):
        check_page(name, text, theme)
    elif name.endswith(".json") and RISKY.search(text):
        raise Unsafe(f"{name} 有會執行程式的連結")


class SheetWriter:
    """寫給 Excel 開的 CSV。以 =、+、-、@ 開頭的格子會被當成公式執行，所以不准寫出去。"""

    def __init__(self, out):
        self.writer = csv.writer(out)

    def writerow(self, row):
        for cell in row:
            if isinstance(cell, str) and cell[:1] in ("=", "+", "-", "@", "\t", "\r"):
                raise Unsafe(f"CSV 有會被當成公式的內容：{cell[:60]}")
        self.writer.writerow(row)
