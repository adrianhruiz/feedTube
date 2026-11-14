import threading
from http.server import BaseHTTPRequestHandler, HTTPServer

import pytest

from feedtube.notify import refresh_jellyfin


@pytest.fixture
def jellyfin():
    calls = []

    class Handler(BaseHTTPRequestHandler):
        status = 204

        def do_POST(self):
            calls.append((self.path, self.headers.get("Authorization")))
            self.send_response(Handler.status)
            self.end_headers()

        def log_message(self, *args):
            pass

    server = HTTPServer(("127.0.0.1", 0), Handler)
    threading.Thread(target=server.serve_forever, daemon=True).start()
    yield f"http://127.0.0.1:{server.server_port}/", calls, Handler
    server.shutdown()


def test_refresh_jellyfin_posts_library_refresh_with_token(jellyfin):
    url, calls, _ = jellyfin
    assert refresh_jellyfin(url, "secret") is None
    assert calls == [("/Library/Refresh", 'MediaBrowser Token="secret"')]


def test_refresh_jellyfin_reports_http_error(jellyfin):
    url, _, handler = jellyfin
    handler.status = 401
    assert "401" in refresh_jellyfin(url, "bad")


def test_refresh_jellyfin_reports_unreachable_server():
    assert refresh_jellyfin("http://127.0.0.1:9", "k") is not None


@pytest.fixture
def navidrome():
    import json
    from urllib.parse import parse_qs, urlparse

    calls = []

    class Handler(BaseHTTPRequestHandler):
        body = {"subsonic-response": {"status": "ok", "version": "1.16.1"}}

        def do_GET(self):
            parsed = urlparse(self.path)
            calls.append((parsed.path, {k: v[0] for k, v in parse_qs(parsed.query).items()}))
            data = json.dumps(Handler.body).encode()
            self.send_response(200)
            self.send_header("Content-Type", "application/json")
            self.end_headers()
            self.wfile.write(data)

        def log_message(self, *args):
            pass

    server = HTTPServer(("127.0.0.1", 0), Handler)
    threading.Thread(target=server.serve_forever, daemon=True).start()
    yield f"http://127.0.0.1:{server.server_port}/musica/", calls, Handler
    server.shutdown()


def test_refresh_navidrome_starts_scan_with_salted_token(navidrome):
    import hashlib

    from feedtube.notify import refresh_navidrome

    url, calls, _ = navidrome
    assert refresh_navidrome(url, "groveh", "s3cret") is None
    path, query = calls[0]
    assert path == "/musica/rest/startScan"
    assert (query["u"], query["c"], query["f"]) == ("groveh", "feedtube", "json")
    assert query["t"] == hashlib.md5(("s3cret" + query["s"]).encode()).hexdigest()
    assert "p" not in query and "s3cret" not in str(query)
    refresh_navidrome(url, "groveh", "s3cret")
    assert calls[1][1]["s"] != query["s"]  # fresh salt every request


def test_refresh_navidrome_reports_subsonic_error(navidrome):
    from feedtube.notify import refresh_navidrome

    url, _, handler = navidrome
    handler.body = {"subsonic-response": {"status": "failed", "error": {"code": 40, "message": "Wrong username or password"}}}
    assert refresh_navidrome(url, "groveh", "bad") == "Navidrome scan failed: Wrong username or password"


def test_refresh_navidrome_reports_unreachable_server():
    from feedtube.notify import refresh_navidrome

    assert refresh_navidrome("http://127.0.0.1:9", "u", "p").startswith("Navidrome scan failed:")
