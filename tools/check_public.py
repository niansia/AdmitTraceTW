"""推上 GitHub 或公開倉庫之前，檢查有沒有不該出現的東西。

    python tools/check_public.py                          檢查 git 會收進去的檔案，CI 也跑這個
    python tools/check_public.py --history github-release  連同整段歷史，刪掉的舊檔案也算

找金鑰、信箱、電話、身分證字號、不該進版控的資料夾，以及照片裡的拍攝資訊。只印出位置和種類，不印內容，貼給別人看也安全。
自己的學號等字詞寫進 data/review/private-words.txt，一行一個。那個檔案不進版控，也請不要貼到別處。
"""

from __future__ import annotations

import argparse
import os
import re
import subprocess
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
WORDS = ROOT / "data/review/private-words.txt"
FORBIDDEN = re.compile(
    r"^data/(raw|review|clean|official_raw|official/proof|reports/(judge|verify|over))/|(^|/)\.(env|dev\.vars|wrangler|claude)\b"
    r"|(^|/)node_modules/|\.(pem|key|p12|pfx|jks)$|\.sqlite3|(^|/)id_(rsa|ed25519|ecdsa)")
# 本機 main 有、但不推出去的檔案。在本機檢查時略過，出現在 GitHub 或要推的歷史裡就算問題。
LOCAL = re.compile(r"^(HANDOFF\.md$|output/|\.claude/launch\.json$|data/reports/(judge|verify|over)/115\.csv$)")
KINDS = {
    "私鑰": rb"-----BEGIN [A-Z ]*PRIVATE KEY-----",
    "GitHub 金鑰": rb"\b(gh[pousr]_[A-Za-z0-9]{30,}|github_pat_[A-Za-z0-9_]{30,})",
    # 網站金鑰是公開的，只有 24 個字。密鑰有 35 個字。
    "Turnstile 密鑰": rb"\b0x4[A-Za-z0-9_-]{30,}",
    "Cloudflare 金鑰": rb"\b(cf(ut|at|k)_[A-Za-z0-9]{30,}|(?i:cloudflare|cf)_(?i:api_)?(?i:token|key)\s*[:=]\s*[\"']?[A-Za-z0-9_-]{30,})",
    "雲端或 AI 服務金鑰": rb"\b(AKIA[0-9A-Z]{16}|AIza[A-Za-z0-9_-]{35}|sk-[A-Za-z0-9_-]{24,}|xox[abprs]-[A-Za-z0-9-]{10,})",
    "登入憑證": rb"\beyJ[A-Za-z0-9_-]{10,}\.eyJ[A-Za-z0-9_-]{10,}\.[A-Za-z0-9_-]{10,}|__Host-at-admin=[0-9a-f]{64,96}",
    "管理員邀請": rb"#invite=[A-Za-z0-9_-]{43}(?![A-Za-z0-9_-])",
    "收件端的鹽": rb"RATE_SALT[\"']?\s*[:=]\s*[\"']?[0-9a-fA-F]{64}",
    "信箱": rb"[A-Za-z0-9][A-Za-z0-9._%+-]*@[A-Za-z0-9-]+(\.[A-Za-z0-9-]+)*\.[A-Za-z]{2,}",
    "身分證字號": rb"(?<![A-Za-z0-9])[A-Z][1289]\d{8}(?![A-Za-z0-9])",
    "學號": rb"(?<![A-Za-z0-9_#])[A-Za-z]\d{8}(?![A-Za-z0-9_])",
    "手機號碼": rb"(?<![A-Za-z0-9.])09\d{2}-?\d{3}-?\d{3}(?![A-Za-z0-9])",
}
PATTERNS = {kind: re.compile(pattern) for kind, pattern in KINDS.items()}
# 對外的聯絡信箱、GitHub 代發的信箱，以及測試用的保留網域
MAIL = re.compile(rb"^(niansia930202@gmail\.com|noreply@(github|anthropic)\.com|support@github\.com|.+@users\.noreply\.github\.com|.+@([a-z0-9-]+\.)*example(\.(com|org|net|tw|test))?|.+\.(test|invalid|example))$", re.I)
# 測試裡一看就知道是假的號碼
FAKE = {b"A123456789", b"0912345678", b"0912-345-678"}
IMAGES = (".jpg", ".jpeg", ".png", ".webp", ".heic")


def scan(name, data, words=()):
    """一個檔案裡的問題：[(行號, 種類)]。行號 0 是整個檔案。"""
    found = [(0, "不該進版控的檔案")] if FORBIDDEN.search(name) or LOCAL.search(name) else []
    if name.lower().endswith(IMAGES):
        return found + ([(0, "照片裡的拍攝資訊")] if b"Exif\0\0" in data[:65536] or b"eXIf" in data else [])
    for kind, pattern in PATTERNS.items():
        for match in pattern.finditer(data):
            text = match[0]
            if text in FAKE or kind == "信箱" and MAIL.match(text) or b"0" * 20 in text or b"A" * 20 in text:
                continue
            found.append((data.count(b"\n", 0, match.start()) + 1, kind))
    low = data.lower()
    for word in words:
        at = low.find(word)
        if at >= 0 or word in name.lower().encode():
            found.append((low.count(b"\n", 0, max(at, 0)) + 1, "你列的私人字詞"))
    return found


def git(*args, stdin=None):
    return subprocess.run(["git", *args], cwd=ROOT, input=stdin, stdout=subprocess.PIPE, check=True).stdout


def working():
    for name in git("ls-files", "-coz", "--exclude-standard").decode().split("\0"):
        if name and (os.environ.get("CI") or not LOCAL.search(name)) and (ROOT / name).is_file():
            yield name, (ROOT / name).read_bytes()


def history(ref):
    """這段歷史裡出現過的每個檔案版本，各讀一次。"""
    names = dict(line.split(" ", 1) for line in git("rev-list", "--objects", ref, "--").decode().splitlines() if " " in line and line.split(" ", 1)[1])
    out, at = git("cat-file", "--batch", stdin="\n".join(names).encode()), 0
    for name in names.values():
        end = out.index(b"\n", at)
        kind, size = out[at:end].split()[1:]
        if kind == b"blob":
            yield name, out[end + 1:end + 1 + int(size)]
        at = end + int(size) + 2


def check(files, words=()):
    problems = [f"{name}{f':{line}' if line else ''}  {kind}" for name, data in files for line, kind in scan(name, data, words)]
    return sorted(set(problems))


def main(argv=None):
    parser = argparse.ArgumentParser(description="公開前的檢查")
    parser.add_argument("--history", metavar="分支", help="改查這個分支的整段歷史")
    args = parser.parse_args(argv)
    words = [line.strip().lower().encode() for line in WORDS.read_text(encoding="utf-8").splitlines() if len(line.strip()) > 3] if WORDS.exists() else []
    problems = check(history(args.history) if args.history else working(), words)
    if args.history:
        text = git("log", "--format=%H%n%an %ae%n%cn %ce%n%B", args.history, "--")
        problems += [f"提交紀錄  {kind}" for kind in sorted({kind for _, kind in scan("", text, words)})]
    print("\n".join(problems) or "沒有找到不該公開的內容")
    if not words:
        print("只比對了常見的格式。自己的學號、本名等字詞寫進 data/review/private-words.txt，再跑一次會更準。")
    return 1 if problems else 0


if __name__ == "__main__":
    raise SystemExit(main())
