"""PR 自動審核：讀 PR 的說明和差異，由 github-actions 留一則留言。

    python tools/pr_review.py --pr 4 --dry-run    只印出留言，不送出

只透過 GitHub 的 API 讀文字，不取出、不執行 PR 裡的任何程式。留言只寫檔名、行號和種類，不重複可能是個資或金鑰的內容。
由 .github/workflows/pr-review.yml 以 main 上的版本執行。流程只給提交的識別碼，再由這裡找出是哪個 PR。
"""

from __future__ import annotations

import argparse
import json
import os
import re
import sys
import unicodedata
import urllib.request

from check_public import scan

MARK = "<!-- admittracetw-pr-review -->"
BOT = "github-actions[bot]"
MOST = 15  # 每一類最多列幾處
LONG = 2000  # 一行只比對前面這麼多字，免得有人用超長的一行拖垮檢查
AREAS = (
    ("自動化與權限", r"^\.github/(workflows/|dependabot|CODEOWNERS)|^AGENTS\.md$"),
    ("GitHub 表單", r"^\.github/"),
    ("說明文件", r"\.(md|txt)$|^docs/"),
    ("收件端與資料庫", r"^(functions|worker|migrations)/"),
    ("資料", r"^data/"),
    ("網站畫面", r"^site/|^tools/pages\.py$"),
    ("測試", r"^tests/"),
    ("工具", r"^tools/"),
)
# 改錯會影響安全、上線或已核對的資料，合併前要逐行看
CAREFUL = (
    (r"^\.github/(workflows/|dependabot|CODEOWNERS)|^AGENTS\.md$", "會影響自動檢查或權限"),
    (r"^(functions|worker|migrations)/.+(?<!\.md)$", "會處理網路上送來的資料"),
    (r"^tools/(safety|submission|check_\w+|pr_review|build)\.py$", "負責建站或安全檢查"),
    (r"^data/(official|ceec|placement|reports|mappings)/", "已核對過的資料"),
)
WEB = r"\.(js|mjs|html|css)$|^tools/pages\.py$"
RISKS = (
    (WEB, r"\.(inner|outer)HTML\b|insertAdjacentHTML|document\.write|\beval\(|new Function\(", "把文字當成網頁或程式執行"),
    (WEB, r"(?:\bfetch\(|\bimport\b[^\n]*|\bsrc\s*=|@import|\burl\()\s*[\"'(]*\s*(?:https?:)?//(?!admittracetw\.com)", "載入外部網站的內容"),
    (WEB, r"googletagmanager|google-analytics|\bgtag\(|adsbygoogle|doubleclick|connect\.facebook|cloudflareinsights", "廣告或追蹤程式"),
    (WEB, r"(?:local|session)Storage\.setItem|document\.cookie\s*=", "在使用者的裝置存資料，隱私說明要一起更新"),
    (r"\.py$", r"shell\s*=\s*True|\bos\.system\(|pickle\.loads?\(|verify\s*=\s*False", "容易被利用的寫法"),
    (r"^\.github/workflows/", r"\buses:\s*(?!\./)\S+@(?![0-9a-f]{40}\b)", "GitHub Actions 沒有固定版本"),
    (r"^\.github/workflows/", r"pull_request_target|workflow_run|\bsecrets\.|:\s*write\b|write-all", "用到寫入權限或金鑰"),
)
CODE = re.compile(r"^(site/static/js|functions|worker)/.+\.m?js$|^tools/.+\.py$")
SECTIONS = ("改了什麼，為什麼", "怎麼確認沒問題", "資料來源")


def code(text):
    """檔名是別人取的，去掉會改變留言排版的字元再放進程式碼樣式。"""
    clean = "".join(c for c in str(text) if c != "`" and unicodedata.category(c)[0] != "C")
    return f"`{clean[:120] or '（沒有名稱）'}`"


def added(patch):
    """差異裡新增的行：[(新檔案的行號, 內容)]。"""
    rows, line = [], 0
    for row in (patch or "").split("\n"):
        start = re.match(r"@@ -\d+(?:,\d+)? \+(\d+)", row)
        if start:
            line = int(start[1])
        elif row.startswith("+"):
            rows.append((line, row[1:]))
            line += 1
        elif not row.startswith(("-", "\\")):
            line += 1
    return rows


def section(body, title):
    """說明裡某一段的內容，不含範本的提示文字。沒有這一段時是 None。"""
    text = re.sub(r"<!--.*?(?:-->|\Z)", "", body.replace("\r\n", "\n"), flags=re.S)
    found = re.search(rf"^##[ \t]+{re.escape(title)}[ \t]*\n(.*?)(?=^##[ \t]|\Z)", text, re.M | re.S)
    return found and found[1].strip()


def listing(items):
    rows = [f"- {item}" for item in items[:MOST]]
    return rows + ([f"- 還有 {len(items) - MOST} 處，請看完整差異"] if len(items) > MOST else [])


def review(pr, files):
    """回傳（留言, 有沒有一定要先處理的問題）。"""
    stop, look, careful, unread, areas = [], [], [], [], {}
    for item in files:
        name, status = item["filename"], item.get("status")
        area = next((label for label, rule in AREAS if re.search(rule, name)), "其他")
        areas[area] = areas.get(area, 0) + 1
        before = item.get("previous_filename") or name
        why = next((why for rule, why in CAREFUL if re.search(rule, name) or re.search(rule, before)), None)
        if why:
            careful.append(f"{code(name)} {why}")
        if before.startswith("tests/") and (status == "removed" or not name.startswith("tests/")):
            look.append(f"{code(before)} 刪掉或移走了測試")
        if status == "removed":
            continue
        rows = added(item.get("patch"))
        if any(len(row) > LONG for _, row in rows):
            unread.append(f"{code(name)} 有太長的行，只看了前面")
            rows = [(line, row[:LONG]) for line, row in rows]
        text = "\n".join(row for _, row in rows)
        for at, kind in scan(name, text.encode("utf-8", "replace")):
            stop.append(f"{code(f'{name}:{rows[at - 1][0]}' if at else name)} {kind}")
        for rule, pattern, why in RISKS:
            if re.search(rule, name):
                hits = [line for line, row in rows if re.search(pattern, row)]
                if hits:
                    look.append(f"{code(f'{name}:{hits[0]}')} {why}" + (f"，共 {len(hits)} 行" if len(hits) > 1 else ""))
        if not item.get("patch") and (item.get("changes") or status != "renamed"):
            unread.append(code(name))
    names = [item["filename"] for item in files]
    notes = []
    if any(CODE.search(name) for name in names) and not any(name.startswith("tests/") for name in names):
        notes.append("改了程式，但沒有新增或修改測試。如果不需要，請在說明寫出原因")
    if (pr.get("user") or {}).get("type") != "Bot":
        body = pr.get("body") or ""
        empty = [title for title in SECTIONS if not section(body, title)
                 and (title != SECTIONS[2] or "資料" in areas)]
        if empty:
            notes.append("說明還沒填：" + "、".join(f"「{title}」" for title in empty))
        checks = section(body, "送出前確認")
        if not checks or re.search(r"^\s*[-*+]\s+\[ \]", checks, re.M):
            notes.append("「送出前確認」還沒全部勾選")
    files_total = pr.get("changed_files") or len(files)
    if files_total > len(files):
        unread.append(f"另外 {files_total - len(files)} 個檔案（超過 GitHub 一次能列出的數量）")

    def state(items, fine):
        return f"{len(items)} 處，見下方" if items else fine

    head = ("**有內容不能公開或疑似個資，請先處理。**" if stop else
            "**沒有一定要先處理的問題，有幾件事請看一下。**" if look or notes or unread else
            "**自動檢查沒有發現問題，等站長審核。**")
    out = [MARK, "## PR 自動審核", "", head, "", "| 檢查 | 結果 |", "| --- | --- |",
           f"| 個資、金鑰與不該公開的檔案 | {state(stop, '沒有發現')} |",
           f"| 有風險的寫法 | {state(look, '沒有發現')} |",
           f"| 說明與測試 | {state(notes, '完整')} |",
           f"| 改動範圍 | {'、'.join(f'{area} {n}' for area, n in areas.items()) or '沒有檔案'} |"]
    if stop:
        out += ["", "### 要先處理", "", *listing(stop), "",
                "推上來的內容已經公開，用新的提交蓋掉仍然查得到。金鑰請立刻作廢；個資請照 [SECURITY.md](https://github.com/niansia/AdmitTraceTW/security/policy) 私下告訴站長。誤判的話，在這裡說明就好。"]
    if look or notes:
        out += ["", "### 請看一下", "", *listing(look + notes)]
    if unread:
        out += ["", "### 沒有檢查到", "", *listing(unread), "", "圖片、二進位檔或差異太大的檔案，要請站長自己看。"]
    if careful:
        out += ["", "<details>", f"<summary>站長合併前要逐行看的檔案（{len(careful)}）</summary>", "", *listing(careful), "", "</details>"]
    sha = str((pr.get("head") or {}).get("sha") or "")
    out += ["", f"<sub>檢查的版本 {code(sha[:7])}，有新提交或測試跑完時會更新這則留言。這是依固定規則比對的結果，不是核准，也不能取代測試。</sub>"]
    return "\n".join(out), bool(stop)


class GitHub:
    def __init__(self, repo, token=""):
        if not re.fullmatch(r"[\w.-]+/[\w.-]+", repo):
            raise ValueError("倉庫名稱格式不對")
        self.base, self.token = f"https://api.github.com/repos/{repo}", token

    def call(self, path, method="GET", data=None):
        headers = {"Accept": "application/vnd.github+json", "User-Agent": "pr-review", "X-GitHub-Api-Version": "2022-11-28"}
        if self.token:
            headers["Authorization"] = f"Bearer {self.token}"
        body = None if data is None else json.dumps(data).encode()
        with urllib.request.urlopen(urllib.request.Request(self.base + path, body, headers, method=method), timeout=30) as reply:
            return json.load(reply)

    def pages(self, path, most=30):
        rows = []
        for page in range(1, most + 1):
            part = self.call(f"{path}{'&' if '?' in path else '?'}per_page=100&page={page}")
            rows += part
            if len(part) < 100:
                break
        return rows


def waiting(github, sha):
    """最新版本是這個提交、還沒關閉的 PR。已有更新的提交時找不到，留給新的那次處理。"""
    if not re.fullmatch(r"[0-9a-f]{40}", sha):
        raise ValueError("提交的識別碼格式不對")
    return [pr["number"] for pr in github.pages("/pulls?state=open") if pr["head"]["sha"] == sha][:5]


def publish(github, number, text):
    """每個 PR 只留一則。別人貼上同樣的記號也不會被當成自己的留言。"""
    mine = next((c for c in github.pages(f"/issues/{number}/comments")
                 if (c.get("user") or {}).get("login") == BOT and (c.get("body") or "").startswith(MARK)), None)
    if mine is None:
        github.call(f"/issues/{number}/comments", "POST", {"body": text})
    elif mine["body"] != text:
        github.call(f"/issues/comments/{int(mine['id'])}", "PATCH", {"body": text})


def main(argv=None):
    parser = argparse.ArgumentParser(description="PR 自動審核")
    parser.add_argument("--pr", type=int, help="PR 的編號")
    parser.add_argument("--sha", default=os.environ.get("HEAD_SHA", ""), help="改用最新提交的識別碼找 PR")
    parser.add_argument("--repo", default=os.environ.get("GITHUB_REPOSITORY") or "niansia/AdmitTraceTW")
    parser.add_argument("--dry-run", action="store_true", help="只印出留言")
    args = parser.parse_args(argv)
    if not args.pr and not args.sha:
        parser.error("請用 --pr 指定編號")
    github = GitHub(args.repo, os.environ.get("GITHUB_TOKEN", ""))
    numbers = [args.pr] if args.pr else waiting(github, args.sha)
    for number in numbers:
        text, stop = review(github.call(f"/pulls/{number}"), github.pages(f"/pulls/{number}/files"))
        if args.dry_run:
            print(text)
            continue
        publish(github, number, text)
        print(f"PR {number} 的留言已更新" + ("，有內容要先處理" if stop else ""))
    if not numbers:
        print("這個版本沒有開著的 PR，不必留言")
    return 0


if __name__ == "__main__":
    sys.exit(main())
