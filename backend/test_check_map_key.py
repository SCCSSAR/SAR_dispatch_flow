"""test_check_map_key.py: bin/check-map-key.py, run for real with a fake network.

The script says whether the browser-visible Esri key works for the app and is
refused elsewhere. It must never print the key, and it must never call a failed
check a pass.
"""
import importlib.util
import urllib.error
from importlib.machinery import SourceFileLoader
from pathlib import Path

import pytest

_ROOT = Path(__file__).resolve().parent.parent
_loader = SourceFileLoader("check_map_key", str(_ROOT / "bin" / "check-map-key.py"))
m = importlib.util.module_from_spec(importlib.util.spec_from_loader("check_map_key", _loader))
_loader.exec_module(m)

OK = (200, "image/jpeg", b"\xff\xd8")
NO = (200, "application/json", b'{"error":{"code":498}}')
DENIED = (401, "application/json", b"{}")


def esri(changes=None):
    """Esri as measured 2026-12-22: only the street service checks the key."""
    def fetch(url, referer):
        street, key = "static-map-tiles" in url, url.split("token=")[1]
        where = ("street" if street else "photo", "bad" if key != "SECRET" else "app" if "run.app" in referer else "other")
        if changes and where in changes:
            result = changes[where]
            if isinstance(result, Exception):
                raise result
            return result
        return DENIED if street and where[1] != "app" else OK
    return fetch


def run(monkeypatch, changes=None, env="personal-dev", key="SECRET"):
    monkeypatch.setattr(m, "read_key", lambda project: key)
    monkeypatch.setattr(m, "fetch", esri(changes))
    return m.main(["--project", "p", "--env", env])


class TestClassify:
    def test_esri_refuses_with_a_200(self):
        assert m.classify(*NO) == "refused"
        assert m.classify(*OK) == "ok"
        assert m.classify(500, "text/html", b"") == "error"

    @pytest.mark.parametrize("status,kind,body,want", [
        (401, "application/json", b"{}", "refused"), (403, "text/html", b"", "refused"),
        (200, "image/png", b"\x89PNG", "ok"), (200, "image/jpeg", b"", "error"),
        (200, "text/html", b"<html>sign in to the hotel wifi", "error"),
        (200, "application/json", b'{"error":{"code":500}}', "error"), (200, "application/json", b"not json", "error"),
        (200, "application/json", b"[]", "error"), (404, "application/json", b"{}", "error"), (429, "", b"", "error")])
    def test_only_a_picture_is_ok_and_only_a_key_error_is_a_refusal(self, status, kind, body, want):
        assert m.classify(status, kind, body) == want


class TestRun:
    def test_both_cloud_run_addresses_are_checked(self):
        assert len([u for u in m.REFERERS["personal-dev"] if "run.app" in u]) == 2

    @pytest.mark.parametrize("env", ["personal-dev", "sccssar-dev"])
    def test_esri_as_it_behaves_today_passes(self, monkeypatch, capsys, env):
        assert run(monkeypatch, env=env) == 0
        out = capsys.readouterr().out
        assert all(u in out for u in m.REFERERS[env])
        assert "only the street lines test the key" in out

    def test_the_photo_is_never_used_as_proof_of_the_key(self, monkeypatch, capsys):
        """The photo service answers a made-up key with a picture. A photo line
        that claimed to test the key would pass for one that had expired."""
        assert run(monkeypatch) == 0
        photo = [l for l in capsys.readouterr().out.splitlines() if l.startswith(("ok", "FAIL")) and l.split()[1] == "photo"]
        assert len(photo) == len(m.REFERERS["personal-dev"]) and all("run.app" in l for l in photo)

    def test_an_expired_key_fails_although_the_photo_still_answers(self, monkeypatch, capsys):
        assert run(monkeypatch, {("street", "app"): DENIED}) == 1
        assert "FAIL  street" in capsys.readouterr().out

    @pytest.mark.parametrize("where,answer", [
        (("street", "app"), DENIED), (("photo", "app"), NO),          # the app's own map is broken
        (("street", "other"), OK),                                    # the address limit is gone
        (("street", "bad"), OK),                                      # the check itself proves nothing
        (("photo", "app"), (500, "", b"")), (("street", "app"), (503, "", b"")),
        (("street", "other"), urllib.error.URLError("down")), (("street", "bad"), TimeoutError())])
    def test_anything_else_fails(self, monkeypatch, capsys, where, answer):
        assert run(monkeypatch, {where: answer}) == 1
        assert "FAIL" in capsys.readouterr().out

    def test_no_key_is_a_failure_that_says_so(self, monkeypatch, capsys):
        assert run(monkeypatch, key="") == 1
        assert "could not read" in capsys.readouterr().out

    def test_the_key_is_never_printed(self, monkeypatch, capsys):
        leak = urllib.error.URLError("https://esri.example/tile?token=SECRET")
        assert run(monkeypatch, {(s, a): leak for s in ("street", "photo") for a in ("app", "other", "bad")}) == 1
        got = capsys.readouterr()
        assert "SECRET" not in got.out + got.err and "URLError" in got.out

    def test_a_failed_gcloud_call_prints_nothing_from_it(self, monkeypatch, capsys):
        def boom(*a, **k):
            raise m.subprocess.CalledProcessError(1, "gcloud", output="SECRET", stderr="SECRET")
        monkeypatch.setattr(m.subprocess, "run", boom)
        monkeypatch.setattr(m, "fetch", esri())
        assert m.main(["--project", "p", "--env", "personal-dev"]) == 1
        got = capsys.readouterr()
        assert "SECRET" not in got.out + got.err

    def test_it_asks_for_the_same_pictures_the_app_does(self):
        """A check against a different service would pass while the map is broken."""
        app = (_ROOT / "backend" / "main.py").read_text(encoding="utf-8")
        style = app.split('_MAP_STREET_STYLE = "')[1].split('"')[0]
        street = m.TILES["street"].split("?")[0].split("/v1/")
        assert street[0].split("/rest/")[0] in app and street[1].startswith(style + "/static/tile/")
        assert "/static-basemap-tiles-service" in app and street[0].endswith("/static-basemap-tiles-service")
        photo = m.TILES["photo"].split("/tile/")
        assert f'"{photo[0]}"' in app and "blankTile=false" in photo[1]
