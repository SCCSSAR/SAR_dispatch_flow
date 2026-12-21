"""One guarded GET for the monthly recap scripts: https only, named hosts only, no redirects.

Redirects are refused because urllib re-sends the Authorization header to the new host.
"""

from __future__ import annotations

import urllib.parse
import urllib.request
from collections.abc import Collection


class HostNotAllowed(RuntimeError):
    """Not a ValueError: render() treats ValueError as "this incident has no map"."""


class _NoRedirect(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, *args, **kwargs):
        return None


_OPENER = urllib.request.build_opener(_NoRedirect)


def open_https(url: str, headers: dict, hosts: Collection[str]) -> bytes:
    parts = urllib.parse.urlsplit(url)
    if parts.scheme != "https" or parts.hostname not in hosts:
        raise HostNotAllowed("refused: not https to an allowed host")
    with _OPENER.open(urllib.request.Request(url, headers=headers), timeout=30) as r:
        return r.read()
