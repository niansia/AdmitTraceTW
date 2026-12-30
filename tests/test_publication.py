"""驗證正式網址、公開靜態檔與 GitHub 發布前置條件，不需連線。"""
import re
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "tools"))
import build
import safety


def test_cloudflare_keeps_contact_links_without_decoding_script(tmp_path):
    email = build.pages.CONTACT
    footer = f'<a href="mailto:{email}">{email}</a>'
    button = (f'<a class="btn btn-ink" href="mailto:{email}?subject=AdmitTraceTW%20%E5%8B%98%E8%AA%A4">'
              '寫信給 Niansia</a>')
    links = [footer, button, f'<p>{email}</p>']
    html = '\n'.join(links + ['<p>ordinary@example.test</p>'])
    page = tmp_path / "index.html"
    build.write(page, html)
    result = page.read_text(encoding="utf-8")
    assert result.count("<!--email_off-->") == len(links)
    for link in links:
        assert f"<!--email_off-->{link}<!--/email_off-->" in result
    assert result.replace("<!--email_off-->", "").replace("<!--/email_off-->", "") == html
    contact = tmp_path / "security.txt"
    build.write(contact, f"Contact: mailto:{email}\n")
    assert contact.read_text(encoding="utf-8") == f"Contact: mailto:{email}\n"
    with pytest.raises(safety.Unsafe):
        build.write(page, f"<!--email_off-->{footer}<!--/email_off-->")


def test_site_origin():
    assert safety.site_origin("") == ""
    assert safety.site_origin("https://WWW.Example.tw/") == "https://www.example.tw"
    assert safety.site_origin("https://範例.tw") == "https://xn--fsqy19h.tw"


@pytest.mark.parametrize("value", [
    "http://example.tw", "https://example.tw:444", "https://example.tw/results",
    "https://example.tw?lang=zh", "https://example.tw#home", "https://name@example.tw",
    " https://example.tw", "https://example.tw\n", "https://example..tw", "https://-name.tw",
])
def test_only_https_domain_is_used_for_publication(value):
    with pytest.raises(safety.Unsafe, match="SITE_URL"):
        safety.site_origin(value)


@pytest.mark.parametrize("suffix", ["1AA", "2AB", "1BB", "2BB", "3FF"])
def test_turnstile_test_keys_are_local_only(monkeypatch, suffix):
    key = suffix[0] + "x" + "0" * 20 + suffix[1:]
    monkeypatch.setenv("SUBMIT_SITEKEY", key)
    assert build.submit_key() == key
    with pytest.raises(ValueError, match="SUBMIT_SITEKEY"):
        build.submit_key("https://example.tw")


def test_public_key_and_worker_setting_are_separate(monkeypatch):
    sample = "public-widget-example-01"
    monkeypatch.setenv("SUBMIT_SITEKEY", sample)
    assert build.submit_key("https://example.tw") == sample
    monkeypatch.setenv("TURNSTILE_SECRET", sample)
    with pytest.raises(ValueError, match="SUBMIT_SITEKEY") as err:
        build.submit_key("https://example.tw")
    assert sample not in str(err.value)
    monkeypatch.setenv("SUBMIT_SITEKEY", "x" * 35)
    with pytest.raises(ValueError, match="SUBMIT_SITEKEY"):
        build.submit_key()


@pytest.mark.parametrize("extra", ["img/notes.xlsx", "js/.backup.js", "css/draft.txt", "private.csv"])
def test_only_approved_asset_types_are_copied(tmp_path, monkeypatch, extra):
    src = tmp_path / "site/static"
    for name in ("img", "css", "js"):
        (src / name).mkdir(parents=True)
    good = src / "js/app.js"
    good.write_bytes(b"test")
    monkeypatch.setattr(build, "SITE", src.parent)
    monkeypatch.setattr(build, "DIST", tmp_path / "out")
    (src / extra).write_bytes(b"draft")
    with pytest.raises(safety.Unsafe):
        build.copy_static()
    assert not build.DIST.exists()
    (src / extra).unlink()
    build.copy_static()
    assert (build.DIST / "static/js/app.js").read_bytes() == good.read_bytes()


def test_private_report_options_in_every_form():
    folder = ROOT / ".github/ISSUE_TEMPLATE"
    policy = "https://github.com/niansia/AdmitTraceTW/security/policy"
    assert (ROOT / "SECURITY.md").is_file()
    for form in folder.glob("*.yml"):
        text = form.read_text(encoding="utf-8")
        assert policy in text and "私下" in text, form.name
    assert "SECURITY.md" in (ROOT / ".github/pull_request_template.md").read_text(encoding="utf-8")


def test_pr_ci_keeps_the_read_only_profile():
    workflow = (ROOT / ".github/workflows/ci.yml").read_text(encoding="utf-8")
    assert re.search(r"^on:\n  pull_request:$", workflow, re.M)
    assert "pull_request_target" not in workflow and "workflow_run:" not in workflow
    assert re.findall(r"^[ \t]*permissions:.*\n((?:[ \t]+[^\n]+\n)+)", workflow, re.M) == ["  contents: read\n"]
    assert "persist-credentials: false" in workflow
    assert "check_public.py" in workflow
    uses = re.findall(r"^\s*- uses: (\S+)", workflow, re.M)
    assert uses and all(re.fullmatch(r"actions/(?:checkout|setup-python|setup-node)@[a-f0-9]{40}", u)
                        for u in uses)
    assert "secrets." not in workflow and "id-token:" not in workflow
    assert "wrangler deploy" not in workflow and "self-hosted" not in workflow
    assert (ROOT / ".github/CODEOWNERS").read_text(encoding="utf-8").strip() == "* @niansia"


def test_release_branch_has_only_the_public_history(monkeypatch):
    import check_publish_ref as release

    head, upstream = "1" * 40, "2" * 40
    roots = [release.PUBLIC_ROOT]
    values = {"rev-parse": "false", "merge-base": upstream}
    monkeypatch.setattr(release, "commit", lambda ref: ref)
    monkeypatch.setattr(release, "git", lambda op, *args: (
        "\n".join(roots) if op == "rev-list" else values[op]).encode())
    assert release.check_ancestry(head, upstream) == head
    roots.append("3" * 40)
    with pytest.raises(ValueError, match="非公開歷史"):
        release.check_ancestry(head, upstream)
    roots.pop()
    values["merge-base"] = "4" * 40
    with pytest.raises(ValueError, match="基底"):
        release.check_ancestry(head, upstream)
    values["rev-parse"] = "true"
    with pytest.raises(ValueError, match="完整 Git"):
        release.check_ancestry(head, upstream)


@pytest.mark.parametrize("name", ["HANDOFF.md", "data/review/demo.csv", "data/reports/judge/115.csv",
                                  "output/draft.txt", "data/raw/demo.csv", "old/notes.xlsx"])
def test_release_history_includes_retired_file_names(name, monkeypatch):
    import check_publish_ref as release

    paths = b"README.md\0site/static/js/app.js\0"
    monkeypatch.setattr(release, "git", lambda *args: paths)
    release.check_paths("1" * 40)
    paths += name.encode() + b"\0"
    with pytest.raises(ValueError, match="歷史包含"):
        release.check_paths("1" * 40)
