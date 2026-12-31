"""PR 自動審核與 GitHub 表單。資料都是編的，不連網路。"""

from __future__ import annotations

import re
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "tools"))
import pr_review as bot  # noqa: E402

WORKFLOW = (ROOT / ".github/workflows/pr-review.yml").read_text(encoding="utf-8")
FORMS = ROOT / ".github/ISSUE_TEMPLATE"
TEMPLATE = (ROOT / ".github/pull_request_template.md").read_text(encoding="utf-8")
BODY = ("## 改了什麼，為什麼\n修正排序\n## 怎麼確認沒問題\n跑過測試\n## 資料來源\n沒有改資料\n"
        "## 送出前確認\n- [x] 沒有個資\n- [x] 已補測試\n")


def pull(body=BODY, kind="User", **more):
    return {"body": body, "user": {"type": kind}, "head": {"sha": "a" * 40}, **more}


def change(name, *lines, status="modified", start=10, **more):
    patch = f"@@ -1,2 +{start},9 @@ def x():\n 原本的行\n-刪掉的行\n" + "\n".join("+" + line for line in lines)
    return {"filename": name, "status": status, "changes": len(lines) + 1, "patch": patch, **more}


def test_clean_pull_request():
    text, stop = bot.review(pull(), [change("site/static/js/table.js", "const a = 1;"), change("tests/test_site.py", "assert True")])
    assert not stop and "沒有發現問題" in text and "請看一下" not in text
    assert text.startswith(bot.MARK) and "`aaaaaaa`" in text and "不是核准" in text


def test_private_content_is_located_but_never_repeated():
    phone, mail = "09" + "87654321", "someone" + "@" + "school.edu.tw"
    text, stop = bot.review(pull(), [change("data/notes.md", "沒事", phone, mail), change("data/raw/a.csv", "x"), change("HANDOFF.md", "x")])
    assert stop and "請先處理" in text and "SECURITY.md" in text
    assert "`data/notes.md:12` 手機號碼" in text and "`data/notes.md:13` 信箱" in text
    assert "`data/raw/a.csv` 不該進版控的檔案" in text and "`HANDOFF.md` 不該進版控的檔案" in text
    assert phone not in text and mail not in text


def test_files_that_need_a_close_look():
    names = [".github/workflows/ci.yml", ".github/CODEOWNERS", "functions/api/visits.js", "tools/safety.py", "data/official/a.json"]
    calm = [".github/ISSUE_TEMPLATE/bug.yml", "worker/README.md", "docs/a.md", "site/static/css/a.css"]
    text = bot.review(pull(), [change(name, "x") for name in names + calm])[0]
    listed = text.split("逐行看的檔案（5）")[1]
    assert all(f"`{name}`" in listed for name in names) and not any(f"`{name}`" in listed for name in calm)


def test_only_added_lines_count():
    patch = "@@ -5,3 +5,2 @@\n 保留\n-" + "09" + "87654321\n+新的一行\n\\ No newline at end of file"
    assert bot.added(patch) == [(6, "新的一行")]
    assert not bot.review(pull(), [{"filename": "docs/a.md", "status": "modified", "changes": 2, "patch": patch}])[1]


@pytest.mark.parametrize("name,line,why", [
    ("site/static/js/a.js", "box.innerHTML = name;", "當成網頁或程式執行"),
    ("site/static/js/a.js", 'import x from "https://cdn.example.com/x.js";', "外部網站"),
    ("site/static/css/a.css", "@import url(//fonts.example.com/a.css);", "外部網站"),
    ("tools/pages.py", '<script src="https://www.googletagmanager.com/gtag/js"></script>', "廣告或追蹤"),
    ("site/static/js/a.js", 'localStorage.setItem("at.new", "1");', "隱私說明"),
    ("tools/a.py", "subprocess.run(cmd, shell=True)", "容易被利用"),
    (".github/workflows/a.yml", "      - uses: actions/checkout@v7", "沒有固定版本"),
    (".github/workflows/a.yml", "  contents: write", "寫入權限"),
])
def test_risky_lines_are_pointed_out(name, line, why):
    text, stop = bot.review(pull(), [change(name, line), change("tests/test_a.py", "x")])
    assert not stop and re.search(rf"`{re.escape(name)}:11` [^\n]*{why}", text)


def test_ordinary_lines_stay_quiet():
    files = [change("site/static/js/a.js", 'fetch("/api/visits")', 'link.href = "https://www.cac.edu.tw/";', 'el.textContent = "x"'),
             change(".github/workflows/a.yml", "- uses: actions/checkout@" + "a" * 40, "  contents: read"),
             change("tests/test_a.py", "x")]
    assert "| 有風險的寫法 | 沒有發現 |" in bot.review(pull(), files)[0]


def test_missing_tests_and_hidden_tests():
    assert "沒有新增或修改測試" in bot.review(pull(), [change("worker/submit.js", "x")])[0]
    gone = {"filename": "tests/test_a.py", "status": "removed", "changes": 3}
    assert "`tests/test_a.py` 刪掉或移走了測試" in bot.review(pull(), [gone])[0]
    moved = {"filename": "docs/old.py", "previous_filename": "tests/test_b.py", "status": "renamed", "changes": 0}
    assert "`tests/test_b.py` 刪掉或移走了測試" in bot.review(pull(), [moved])[0]


def test_what_was_not_read_is_reported():
    image = {"filename": "site/static/img/a.png", "status": "modified", "changes": 0}
    text = bot.review(pull(changed_files=3200), [image, change("data/a.json", "x" * 5000 + "09" + "87654321")])[0]
    assert "沒有檢查到" in text and "`site/static/img/a.png`" in text and "有太長的行" in text and "另外 3198 個檔案" in text
    assert "自動檢查沒有發現問題" not in text


def test_long_lines_finish_quickly():
    import time
    began = time.perf_counter()
    bot.review(pull(), [change("site/static/js/a.js", "import " * 100000, "a" * 500000)])
    assert time.perf_counter() - began < 5


def test_untouched_template_is_noticed_and_bots_are_exempt():
    text = bot.review(pull(TEMPLATE), [change("data/official/a.json", "1")])[0]
    assert "「改了什麼，為什麼」、「怎麼確認沒問題」、「資料來源」" in text and "還沒全部勾選" in text
    assert "資料來源" not in bot.review(pull(TEMPLATE), [change("docs/a.md", "x")])[0]
    for body in (None, "", "<!-- 沒關閉的註解 ## 改了什麼，為什麼"):
        assert "還沒填" in bot.review(pull(body), [change("docs/a.md", "x")])[0]
    assert "還沒填" not in bot.review(pull("Bumps x", "Bot"), [change(".github/workflows/ci.yml", "x")])[0]


def test_template_has_every_section_the_bot_reads():
    for title in (*bot.SECTIONS, "送出前確認"):
        assert f"## {title}\n" in TEMPLATE


def test_hostile_file_names_cannot_change_the_comment():
    name = "tests/`\n## 已核准 @niansia\u202e <img src=x>" + "a" * 300
    text = bot.review(pull(), [{"filename": name, "status": "removed", "changes": 1}])[0]
    assert "\n## 已核准" not in text and "\u202e" not in text
    line = next(x for x in text.split("\n") if "已核准" in x)
    assert line.count("`") == 2 and line.index("`") < line.index("@niansia") < line.rindex("`") and len(line) < 200


def test_comment_length_is_bounded():
    text = bot.review(pull(), [change(f"data/raw/{i}.csv", "x") for i in range(3000)])[0]
    assert "還有 2985 處" in text and len(text) < 20000


class Fake:
    def __init__(self, comments):
        self.comments, self.sent = comments, []

    def pages(self, path):
        self.asked = path
        return self.comments

    def call(self, path, method="GET", data=None):
        self.sent.append((method, path, data["body"]))


def test_one_comment_per_pull_request():
    text = bot.MARK + "\n新的"
    planted = {"id": 1, "user": {"login": "someone"}, "body": text}
    first = Fake([planted])
    bot.publish(first, 7, text)
    assert first.sent == [("POST", "/issues/7/comments", text)]
    again = Fake([planted, {"id": 2, "user": {"login": bot.BOT}, "body": bot.MARK + "\n舊的"}])
    bot.publish(again, 7, text)
    assert again.sent == [("PATCH", "/issues/comments/2", text)]
    same = Fake([{"id": 2, "user": {"login": bot.BOT}, "body": text}])
    bot.publish(same, 7, text)
    assert same.sent == []


def test_pull_request_is_found_by_its_latest_commit():
    rows = [{"number": n, "head": {"sha": s * 40}} for n, s in ((3, "a"), (4, "b"), (5, "b"))]
    fake = Fake(rows)
    assert bot.waiting(fake, "b" * 40) == [4, 5] and fake.asked == "/pulls?state=open"
    assert bot.waiting(fake, "c" * 40) == []
    for bad in ("", "main", "../" + "a" * 37, "a" * 40 + "\n", "A" * 40):
        with pytest.raises(ValueError):
            bot.waiting(fake, bad)


def test_paging_keeps_the_query(monkeypatch):
    github, asked = bot.GitHub("a/b"), []
    monkeypatch.setattr(github, "call", lambda path: asked.append(path) or ([0] * 100 if len(asked) == 1 else [1]))
    assert len(github.pages("/pulls?state=open")) == 101
    assert asked == ["/pulls?state=open&per_page=100&page=1", "/pulls?state=open&per_page=100&page=2"]


@pytest.mark.parametrize("repo", ["", "a/b/c", "a/b?x=1", "../x y"])
def test_repository_name_is_checked(repo):
    with pytest.raises(ValueError):
        bot.GitHub(repo)


def test_workflow_never_touches_the_submitted_code():
    code = "\n".join(line for line in WORKFLOW.split("\n") if not line.lstrip().startswith("#"))
    assert re.findall(r"uses: (\S+)", code) == ["actions/checkout@3d3c42e5aac5ba805825da76410c181273ba90b1"]
    assert "ref: ${{ github.event.repository.default_branch }}" in code and "persist-credentials: false" in code
    assert not re.search(r"head\.(sha|ref|repo)|head_ref|head_branch|refs/pull|merge_commit|secrets\.|id-token|allow-unsafe|artifact", code)
    # GitHub 預設在公開倉庫擋下 pull_request_target，用了就完全不會跑
    assert "pull_request_target" not in code
    ci = (ROOT / ".github/workflows/ci.yml").read_text(encoding="utf-8")
    watched = re.search(r"workflow_run:\n    workflows: \[(.+)\]\n    types: \[requested, completed\]", code)
    assert watched and ci.startswith(f"name: {watched[1]}\n") and "workflow_run.event == 'pull_request'" in code
    assert re.findall(r"^\s*run: (.+)$", code, re.M) == ["python3 tools/pr_review.py"]
    # 只能讀程式、留言。沒有 contents: write 就不能推送或合併
    assert "\npermissions: {}\n" in code
    assert re.search(r"    permissions:\n      contents: read\n      pull-requests: write\n    steps:", code)
    assert code.count("write") == 1
    # 標題、說明、分支名稱都由對方決定，不能放進流程檔
    used = set(re.findall(r"\$\{\{\s*(.+?)\s*\}\}", code))
    assert used == {"github.event.workflow_run.head_sha", "github.event.repository.default_branch", "github.token"}


def test_issue_forms_follow_the_github_schema():
    yaml = pytest.importorskip("yaml")
    names, kinds = [], {"markdown", "textarea", "input", "dropdown", "checkboxes"}
    for path in sorted(FORMS.glob("*.yml")):
        form = yaml.safe_load(path.read_text(encoding="utf-8"))
        if path.name == "config.yml":
            assert form["blank_issues_enabled"] is False
            assert all(set(link) == {"name", "url", "about"} and link["url"].startswith("https://") for link in form["contact_links"])
            continue
        assert set(form) == {"name", "description", "title", "labels", "body"}, path.name
        names.append(form["name"])
        assert len(form["labels"]) == 1 and form["body"][0]["type"] == "markdown" and "所有人都看得到" in form["body"][0]["attributes"]["value"]
        fields = form["body"][1:]
        ids, labels = [f["id"] for f in fields], [f["attributes"]["label"] for f in fields]
        assert len(set(ids)) == len(ids) and len(set(labels)) == len(labels) and all(re.fullmatch(r"[\w-]+", i) for i in ids)
        for field in fields:
            at = field["attributes"]
            assert field["type"] in kinds and set(field) <= {"type", "id", "attributes", "validations"}
            assert set(at) <= {"label", "description", "placeholder", "multiple", "options"}
            if field["type"] == "dropdown":
                assert all(isinstance(o, str) and o.lower() not in ("none", "n/a") for o in at["options"])
                assert len(set(at["options"])) == len(at["options"])
            if field["type"] == "checkboxes":
                assert all(o["required"] is True for o in at["options"])
        assert fields[-1]["id"] == "safe" and "個資" in str(fields[-1])
    assert names == ["網站問題", "公開資料勘誤", "功能建議", "使用問題"]
    guide = (ROOT / "CONTRIBUTING.md").read_text(encoding="utf-8")
    assert all(f"| {name} |" in guide for name in names)
