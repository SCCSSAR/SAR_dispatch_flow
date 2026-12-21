"""Security floors for the web framework pins in requirements.txt.

starlette is a transitive dependency of fastapi. Left unpinned, the version that
ships is whatever pip resolves on build day, so a fixed release is never guaranteed.
"""
import re
from pathlib import Path

import pytest

_REQUIREMENTS = Path(__file__).with_name("requirements.txt").read_text()

_FLOORS = {
    "fastapi": (0, 163, 2),    # CVE-2026-155328
    "starlette": (1, 11, 2),   # CVE-2026-155725 (1.11.0), CVE-2026-155940 (1.11.1), CVE-2026-156195 (1.11.2)
}


@pytest.mark.parametrize("package,floor", _FLOORS.items())
def test_exact_pin_at_or_above_security_floor(package, floor):
    m = re.search(rf"^{package}==(\d+)\.(\d+)\.(\d+)$", _REQUIREMENTS, re.M)
    assert m, f"{package} must be pinned exactly in requirements.txt"
    assert tuple(map(int, m.groups())) >= floor
