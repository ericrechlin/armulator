# SPDX-License-Identifier: GPL-2.0-or-later
"""Run one model's build.py and keep what it gave lite.assemble(), for the site.

    python3 site/capture.py OUT.json MODEL/build.py [arguments of that build]

The model's Lite page is built exactly as usual; the site takes its parts from it, and the landscape faces,
which the Lite page does not have, from the model's own.
"""
import html
import json
import runpy
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "lite"))
import build as lite  # noqa: E402

PARTS = ("BUTTONS", "FIELDS", "DIALOGS", "STAGE", "STYLE")


def main():
    out, script = Path(sys.argv[1]), sys.argv[2]
    taken = []
    assemble = lite.assemble

    def keeping(**given):
        assemble(**given)
        page = lite.read(lite.OUT / f"{given.get('output') or given['name']}.html")
        payload, private = lite.payload_of(page), lite.private_text()
        if given["name"] == "17b":
            # The printer belongs only to the web site. Keep the standalone
            # page, its assets and its licenses exactly as assembled above.
            sys.path.insert(0, str(Path(__file__).resolve().parent))
            from printer import attach
            attach(lite, given, payload["files"], private)
        for path in lite.landscape(given["faces"]):
            if private.search(path.read_bytes()):
                sys.exit(f"Private text in {path.name}")
            payload["files"][f"faces/{path.name}"] = lite.pack(path.read_bytes())[1]
        taken.append({
            "title": given["title"], "namespace": given["namespace"],
            "parts": {name: given["parts"].get(name, "") for name in PARTS},
            "credits": given["parts"].get("HELP", "") + given["credits"],
            "notices": [html.escape(heading) for heading, _ in given["notices"]],
            "payload": payload,
        })

    lite.assemble = keeping
    sys.argv = [script, *sys.argv[3:]]
    runpy.run_path(script, run_name="__main__")
    if not taken:
        sys.exit(f"{script} built no page")
    out.write_text(json.dumps(taken[0], separators=(",", ":")), encoding="utf-8")


if __name__ == "__main__":
    main()
