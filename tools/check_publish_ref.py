"""發布前離線核對 Git 提交與整段歷史。只讀取，不修改分支，也不推送。"""

import argparse
import re
import subprocess
import sys
from pathlib import Path

import check_public

ROOT = Path(__file__).resolve().parents[1]
# GitHub 版本從去除私人工作檔的獨立歷史開始。本機資料整理分支不屬於這條歷史。
PUBLIC_ROOT = "5d2f9559e1188798a960a3c1790ca2c99a31c157"


def git(*args):
    return subprocess.run(["git", "--no-replace-objects", *args], cwd=ROOT, check=True,
                          stdout=subprocess.PIPE, stderr=subprocess.PIPE).stdout


def commit(ref):
    return git("rev-parse", "--verify", "--end-of-options", ref + "^{commit}").decode().strip()


def check_ancestry(ref, base):
    if git("rev-parse", "--is-shallow-repository").strip() != b"false":
        raise ValueError("缺完整 Git 歷史，無法確認發布範圍")
    head, upstream = commit(ref), commit(base)
    roots = git("rev-list", "--max-parents=0", head).decode().splitlines()
    if roots != [PUBLIC_ROOT]:
        raise ValueError("提交包含非公開歷史。請只移入核可檔案到發布分支，勿合併本機資料分支")
    if git("merge-base", head, upstream).decode().strip() != upstream:
        raise ValueError("候選提交未包含最新的 GitHub 基底，請先核對遠端差異")
    return head


def check_paths(head):
    # 相同內容可能在不同提交改過檔名。逐一核對每個曾出現的路徑，含合併及刪除。
    names = git("log", "--root", "-m", "--no-renames", "--name-only", "--format=", "-z", head, "--")
    for item in set(names.split(b"\0")):
        name = item.decode("utf-8", errors="replace").casefold()
        if (check_public.FORBIDDEN.search(name) or check_public.LOCAL.search(name)
                or name == "handoff.md" or re.search(r"(^|/)(output|dist|\.claude)/", name)
                or name.endswith((".xlsx", ".xls", ".sqlite", ".db", ".p12", ".pfx"))):
            raise ValueError("歷史包含本機工作檔、私人資料路徑或原始工作簿，請先核對發布分支")


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("ref", nargs="?", default="HEAD", help="候選分支或完整提交 SHA")
    args = parser.parse_args(argv)
    try:
        head = check_ancestry(args.ref, "refs/remotes/github/main")
        check_paths(head)
        result = check_public.main(["--history", head])
    except (ValueError, subprocess.CalledProcessError) as exc:
        print(str(exc) if isinstance(exc, ValueError) else "無法讀取完整提交或 github/main，請先更新本機遠端紀錄", file=sys.stderr)
        return 1
    if result == 0:
        print(f"通過發布歷史檢查 {head}。範圍僅含這個提交與其歷史，不含未提交變更。")
    return result


if __name__ == "__main__":
    raise SystemExit(main())
