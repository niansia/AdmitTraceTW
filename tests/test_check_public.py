"""公開前的檢查。假金鑰在執行時才拼起來，這個檔案本身也要通過檢查。"""

import subprocess
import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "tools"))
import check_public as public  # noqa: E402

CASES = {
    "私鑰": "-----BEGIN PRIVATE " + "KEY-----",
    "GitHub 金鑰": "ghp" + "_" + "a1B2" * 9,
    "Turnstile 密鑰": "0x4" + "AAAAAAAb" * 4,
    "Cloudflare 金鑰": "CLOUDFLARE_API_TOKEN" + '="' + "x1Y2" * 10 + '"',
    "雲端或 AI 服務金鑰": "sk-" + "ant-api03-" + "x1Y2" * 8,
    "登入憑證": "__Host-at-admin" + "=" + "ab" * 32,
    "管理員邀請": "/admin/#invite" + "=" + "x1Y2z" * 8 + "abc",
    "收件端的鹽": "RATE_SALT" + "=" + "1f" * 32,
    "信箱": "someone" + "@school.edu.tw",
    "身分證字號": "B" + "123456780",
    "學號": "b" + "12345678",
    "手機號碼": "0987" + "-654-321",
}


@pytest.mark.parametrize("kind", CASES)
def test_each_kind_is_found_and_never_printed(kind):
    assert CASES.keys() == public.KINDS.keys()
    files = [("notes.md", f"第一行\n值是 {CASES[kind]} 。\n".encode())]
    report = public.check(files)
    assert report == [f"notes.md:2  {kind}"]
    assert CASES[kind] not in "".join(report)


def test_public_values_and_synthetic_ones_pass():
    text = "0x4AAAAAAADnPIDROrmt1Wwj 1x00000000000000000000AA niansia930202@gmail.com a@b.example.test A123456789 0912345678 " + "0" * 64
    assert public.check([("a.md", text.encode())]) == []


@pytest.mark.parametrize("name", ["data/raw/115.xlsx", "data/review/a.csv", "data/reports/judge/114.csv", "worker/.dev.vars", ".env.local", "demo.sqlite3-wal", "worker/x.pem", "HANDOFF.md"])
def test_forbidden_files(name):
    assert public.check([(name, b"")]) == [f"{name}  不該進版控的檔案"]


def test_photos_must_not_keep_camera_details():
    assert public.check([("a.jpg", b"\xff\xd8\xff\xe1\x00\x20Exif\0\0GPS")]) == ["a.jpg  照片裡的拍攝資訊"]
    assert public.check([("a.png", b"\x89PNG....IDAT")]) == []


def test_history_finds_what_was_deleted_later(tmp_path, monkeypatch, capsys):
    monkeypatch.setattr(public, "ROOT", tmp_path)
    monkeypatch.setattr(public, "WORDS", tmp_path / "words.txt")
    monkeypatch.delenv("CI", raising=False)
    (tmp_path / "words.txt").write_text("祕密代號\n", encoding="utf-8")

    def git(*args):
        subprocess.run(["git", "-c", "user.name=a", "-c", "user.email=a@example.test", "-c", "commit.gpgsign=false", *args], cwd=tmp_path, check=True, capture_output=True)

    git("init", "-q", "-b", "work")
    (tmp_path / ".gitignore").write_text("words.txt\n", encoding="utf-8")
    (tmp_path / "a.txt").write_text(CASES["GitHub 金鑰"] + "\n祕密代號\n", encoding="utf-8")
    git("add", ".")
    git("commit", "-qm", "加入")
    (tmp_path / "a.txt").write_text("乾淨了\n", encoding="utf-8")
    git("commit", "-qam", "刪掉")
    assert public.main([]) == 0
    assert public.main(["--history", "work"]) == 1
    text = capsys.readouterr().out
    assert "a.txt:1  GitHub 金鑰" in text and "a.txt:2  你列的私人字詞" in text and CASES["GitHub 金鑰"] not in text
    # 寫進提交者信箱也找得到
    subprocess.run(["git", "-c", "user.name=a", "-c", "user.email=" + CASES["信箱"], "-c", "commit.gpgsign=false", "commit", "-q", "--allow-empty", "-m", "x"], cwd=tmp_path, check=True, capture_output=True)
    assert public.main(["--history", "work"]) == 1 and "提交紀錄  信箱" in capsys.readouterr().out


def test_this_repository_is_clean():
    if not (public.ROOT / ".git").exists():
        pytest.skip("不是 git 工作目錄")
    assert public.check(public.working()) == []
