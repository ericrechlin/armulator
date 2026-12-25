# SPDX-License-Identifier: GPL-2.0-or-later
"""Get a file a build needs and the repository must not hold: from the cache, or one
download. Only the expected SHA-256 is accepted. Nothing downloaded is run."""
import hashlib
import os
import urllib.request
from pathlib import Path

LIMIT = 200 << 20   # bytes; no download here is near it
CACHE = Path(os.environ.get("XDG_CACHE_HOME") or Path.home() / ".cache") / "armulator"


class Refused(Exception):
    pass


def checked(data, expected, what):
    found = hashlib.sha256(data).hexdigest()
    if found != expected:
        raise Refused(f"{what} is not the expected file: its SHA-256 is {found}, not {expected}")
    return data


def cached(url, expected):
    """The file at url: the cached copy of it, or one download."""
    copy = CACHE / url.rsplit("/", 1)[1]
    if copy.is_file() and hashlib.sha256(copy.read_bytes()).hexdigest() == expected:
        return copy.read_bytes()
    print(f"downloading {url}", flush=True)
    try:
        request = urllib.request.Request(url, headers={"User-Agent": "armulator-build"})
        with urllib.request.urlopen(request, timeout=300) as response:
            data = response.read(LIMIT + 1)
    except OSError as error:
        raise Refused(f"the download failed: {error}") from error
    if len(data) > LIMIT:
        raise Refused(f"the download is larger than {LIMIT >> 20} MB: {url}")
    checked(data, expected, url)
    CACHE.mkdir(parents=True, exist_ok=True)
    part = copy.with_suffix(".part")
    part.write_bytes(data)
    part.replace(copy)
    return data
