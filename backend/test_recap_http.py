"""The recap scripts may only reach their own vendor hosts, over https, with no redirects."""
import threading
import urllib.error
import urllib.request
from http.server import BaseHTTPRequestHandler, HTTPServer
from pathlib import Path

import pytest

import monthly_recap as mr
import recap_http
import recap_map as rm


@pytest.mark.parametrize("url", [
    "http://caltopo.com/x",
    "file:///etc/hosts",
    "https://metadata.google.internal/x",
    "https://caltopo.com.evil.example/x",
    "https://caltopo.com@evil.example/x",
])
def test_other_hosts_and_schemes_refused_before_any_request(url, monkeypatch):
    monkeypatch.setattr(recap_http._OPENER, "open", lambda *a, **k: pytest.fail("request sent"))
    with pytest.raises(recap_http.HostNotAllowed):
        recap_http.open_https(url, {}, {"caltopo.com"})


def test_both_callers_refuse_a_foreign_host(monkeypatch):
    monkeypatch.setattr(recap_http._OPENER, "open", lambda *a, **k: pytest.fail("request sent"))
    with pytest.raises(recap_http.HostNotAllowed):
        mr._urlopen_json("https://evil.example/x")
    with pytest.raises(recap_http.HostNotAllowed):
        rm._urllib_open("https://evil.example/x", {})


def test_vendor_hosts_are_allowed():
    assert mr._allowed_hosts() == {"api.team-manager.us.d4h.com", "caltopo.com"}
    assert rm.TILE_HOSTS == {"tile.openstreetmap.org"}


def test_redirect_is_refused_so_the_bearer_token_never_leaves():
    """urllib re-sends Authorization to the redirect target by default."""
    seen = []

    class Handler(BaseHTTPRequestHandler):
        def do_GET(self):
            seen.append(self.path)
            self.send_response(302 if self.path == "/start" else 200)
            if self.path == "/start":
                self.send_header("Location", "/stolen")
            self.end_headers()

        def log_message(self, *a):
            pass

    srv = HTTPServer(("127.0.0.1", 0), Handler)
    threading.Thread(target=srv.serve_forever, daemon=True).start()
    try:
        req = urllib.request.Request(f"http://127.0.0.1:{srv.server_port}/start")
        with pytest.raises(urllib.error.HTTPError) as e:
            recap_http._OPENER.open(req, timeout=5)
        assert e.value.code == 302
        assert seen == ["/start"]
    finally:
        srv.shutdown()
        srv.server_close()


def test_no_direct_urlopen_left_in_the_recap_scripts():
    for name in ("monthly_recap.py", "recap_map.py"):
        assert "urlopen(" not in Path(__file__).with_name(name).read_text()
