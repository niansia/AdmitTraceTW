"""本機核對工作台：只給自己的頁面用，不能被其他網頁借用，也不能讀到原圖以外的檔案。"""
import http.client
import json
import sys
import threading
from http.server import ThreadingHTTPServer
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "tools/official"))
review_server = pytest.importorskip("review_server")


@pytest.fixture
def ask(tmp_path, monkeypatch):
    folder = tmp_path / "official_raw/115"
    folder.mkdir(parents=True)
    (folder / "範例.png").write_bytes(b"image")
    (folder / "notes.txt").write_text("private", encoding="utf-8")
    (tmp_path / "secret.png").write_bytes(b"private")
    (tmp_path / "official_raw/secret.png").write_bytes(b"private")
    monkeypatch.setattr(review_server, "DATA", tmp_path)
    saved = []
    monkeypatch.setattr(review_server.OC, "save", lambda year, entries: (saved.append(entries), (1, []))[1])
    server = ThreadingHTTPServer(("127.0.0.1", 0), review_server.Handler)
    threading.Thread(target=server.serve_forever, daemon=True).start()
    host = f"127.0.0.1:{server.server_port}"

    def call(path, body=None, **headers):
        link = http.client.HTTPConnection("127.0.0.1", server.server_port, timeout=5)
        given = {"Host": host} | {k.replace("_", "-"): v.replace("HERE", host) for k, v in headers.items()}
        link.request("POST" if body is not None else "GET", path, None if body is None else json.dumps(body), given)
        answer = link.getresponse()
        text = answer.read()
        link.close()
        return answer.status, text

    yield call, saved
    server.shutdown()
    server.server_close()


def test_only_listed_images_are_served(ask):
    call, _ = ask
    assert call("/raw/115/%E7%AF%84%E4%BE%8B.png") == (200, b"image")
    for path in ("/raw/../secret.png", "/raw/./secret.png", "/raw/115/../secret.png", "/raw/115/..%2Fsecret.png", "/raw/115/..%5Csecret.png",
                 "/raw/115/notes.txt", "/raw/..\\/secret.png", "/raw/115\\..\\../secret.png", "/raw/C:/secret.png", "/raw/%2e%2e/secret.png"):
        status, text = call(path)
        assert status == 404 and b"private" not in text, path


def test_other_sites_cannot_read_or_write(ask):
    call, saved = ask
    body, good = {"year": 115, "entries": [1]}, {"Origin": "http://HERE", "Content_Type": "application/json"}
    assert call("/raw/115/%E7%AF%84%E4%BE%8B.png", Host="evil.example.test")[0] == 403
    for headers in ({}, good | {"Origin": "https://evil.example.test"}, good | {"Origin": "null"},
                    good | {"Content_Type": "text/plain"}, good | {"Host": "evil.example.test"}):
        assert call("/api/order/save", body, **headers)[0] == 403, headers
    assert not saved
    assert call("/api/order/save", body, **good)[0] == 200 and saved == [[1]]
