# SPDX-License-Identifier: GPL-2.0-or-later
"""build/site/ on a web server of its own, for the tests that need the web site: the calculators in landscape are only there."""
import contextlib
import functools
import http.server
import threading
from pathlib import Path

SITE = Path(__file__).resolve().parents[2] / "build" / "site"


def file_of(model, folder=SITE):
    """The model's file on the site, whose name has the sum of its content; None if there is none."""
    found = [path for path in (folder / "models").glob(f"{model}-*.json")]
    if len(found) > 1:
        raise SystemExit(f"{folder} has more than one {model}: python3 build.py site")
    return found[0] if found else None


def mark(model):
    """What the address says for a model."""
    return "#" + {"10bii": "10biiplus", "17b": "17biiplus"}.get(model, model)


class Quiet(http.server.SimpleHTTPRequestHandler):
    extensions_map = {**http.server.SimpleHTTPRequestHandler.extensions_map, ".webmanifest": "application/manifest+json"}

    def log_message(self, *arguments):
        pass


def serve(folder):
    server = http.server.ThreadingHTTPServer(("127.0.0.1", 0), functools.partial(Quiet, directory=str(folder)))
    threading.Thread(target=server.serve_forever, daemon=True).start()
    return server


@contextlib.contextmanager
def site(*models):
    """The site's address while the block runs. The models must be in it."""
    missing = [model for model in models if not file_of(model)]
    if missing:
        raise SystemExit(f"build/site has no {', '.join(missing)}: python3 build.py site")
    server = serve(SITE)
    try:
        yield f"http://127.0.0.1:{server.server_port}/"
    finally:
        server.shutdown()
