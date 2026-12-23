#!/usr/bin/env python3
"""Check the Esri key that the staging map gives to every dispatcher's browser.

Usage: bin/check-map-key.py --project <GCP project ID> --env personal-dev|sccssar-dev

Asks Esri for a street tile as each of the app's addresses, as a stranger's
website, and with a made-up key. Exits 0 only when the key works for the app and
is refused elsewhere. Run it after every new key.

It also asks for a photo tile as each app address. That shows the photo service
is up, nothing more: it does not check the key properly (measured 2026-12-22),
so a photo is not proof that the key is valid.

Needs gcloud, signed in with access to the secret. The key is never printed:
errors are reported by type, because their text can contain the web address, and
the address contains the key.
"""
import argparse
import json
import shutil
import subprocess
import sys
import urllib.error
import urllib.request

# Every address the app answers at. Cloud Run gives a service two, and a key
# limited to one of them leaves half the team without the map.
REFERERS: dict[str, list[str]] = {
    "personal-dev": [
        "https://dispatch-console-970461953836.us-central1.run.app/",
        "https://dispatch-console-ihgusm4jga-uc.a.run.app/",
    ],
    # Add its second address when this env gets its own key:
    #   gcloud run services describe dispatch-console --region us-central1 \
    #     --format="value(metadata.annotations['run.googleapis.com/urls'])"
    "sccssar-dev": ["https://dispatch-console-1010784158087.us-central1.run.app/"],
}
STRANGER = "https://example.com/"
INVENTED_KEY = "made-up-key-that-esri-must-refuse"

# The same services as /map-config in backend/main.py. Downtown San Jose.
TILES = {
    "street": "https://static-map-tiles-api.arcgis.com/arcgis/rest/services/static-basemap-tiles-service"
              "/v1/open/osm-style/static/tile/15/12722/5287?token=",
    "photo": "https://ibasemaps-api.arcgis.com/arcgis/rest/services/World_Imagery/MapServer"
             "/tile/15/12722/5287?blankTile=false&token=",
}


def classify(status: int, content_type: str, body: bytes) -> str:
    """"ok", "refused" or "error". The photo service refuses a key with HTTP 200."""
    if status in (401, 403):
        return "refused"
    if status == 200 and content_type.startswith("image/") and body:
        return "ok"
    if status == 200 and "json" in content_type:
        try:
            code = json.loads(body)["error"]["code"]
        except (ValueError, KeyError, TypeError):
            return "error"
        return "refused" if code in (401, 403, 498, 499) else "error"
    return "error"


def fetch(url: str, referer: str) -> tuple[int, str, bytes]:
    request = urllib.request.Request(url, headers={"Referer": referer, "User-Agent": "check-map-key"})
    try:
        with urllib.request.urlopen(request, timeout=20) as r:
            return r.status, r.headers.get("Content-Type", ""), r.read()
    except urllib.error.HTTPError as e:
        return e.code, e.headers.get("Content-Type", ""), b""


def read_key(project: str) -> str:
    gcloud = shutil.which("gcloud") or "gcloud"
    try:
        done = subprocess.run(
            [gcloud, "secrets", "versions", "access", "latest", "--secret", "esri-tiles-api-key", "--project", project],
            capture_output=True, text=True, check=True, timeout=60)
    except (OSError, subprocess.SubprocessError):
        return ""
    return done.stdout.strip()


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Check the staging map's Esri key.")
    parser.add_argument("--project", required=True)
    parser.add_argument("--env", required=True, choices=sorted(REFERERS))
    args = parser.parse_args(argv)

    key = read_key(args.project)
    if not key:
        print("FAIL  could not read esri-tiles-api-key. Is gcloud signed in, and does the secret have a version?")
        return 1

    failed = False
    for tile, address in TILES.items():
        rows = [(url, url, key, "ok") for url in REFERERS[args.env]]
        if tile == "street":
            rows.append((STRANGER, STRANGER, key, "refused"))
            rows.append(("made-up key", REFERERS[args.env][0], INVENTED_KEY, "refused"))
        for label, referer, token, expected in rows:
            try:
                got = classify(*fetch(address + token, referer))
                shown = got
            except Exception as e:  # its text can hold the key
                got, shown = "error", f"error ({type(e).__name__})"
            good = got == expected
            failed = failed or not good
            print(f"{'ok  ' if good else 'FAIL'}  {tile:6}  {label:60} {shown}")
    print("The photo lines show the service is up; only the street lines test the key.")
    return 1 if failed else 0


if __name__ == "__main__":
    sys.exit(main())
