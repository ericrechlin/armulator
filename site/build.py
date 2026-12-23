#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-2.0-or-later
"""Build build/site/: one web page with every calculator, to be served over HTTP.

    python3 build.py site [--models 30b,35s,...] [--rom33s FILE] [--no-firmware]

Each calculator is built as its Lite page is (the same core, face, scripts and
firmware fetch) and packed into build/site/models/<model>.json, which the page
loads only when that calculator is chosen. The Prime needs HP's files first
(prime/tools/fetch-hp-files.py). The 33s's firmware is not fetched: with
--rom33s it is put in, else its page asks for the file.

--no-firmware builds the pages that ask for a firmware file instead (the Prime,
which has no such form, is then left out).
"""
import argparse
import json
import re
import shutil
import subprocess
import sys
from pathlib import Path

SITE = Path(__file__).resolve().parent
ROOT = SITE.parent
sys.path.insert(0, str(ROOT / "lite"))
import build as lite  # noqa: E402

# name in the address, group in the list, label when shut, label in the list,
# folder of its build.py and that build's arguments, and those that leave the firmware out
MODELS = [
    ("prime", "Graphing", "HP Prime", "HP Prime Graphing Calculator", "prime", [], None),
    ("39gii", "Graphing", "HP 39gII", "HP 39gII Graphing Calculator", "hp39gii", [], ["--no-firmware"]),
    ("35s", "Scientific", "HP 35s", "HP 35s Scientific Calculator", "hp35s", [], ["--no-firmware"]),
    ("33s", "Scientific", "HP 33s", "HP 33s Scientific Calculator", "hp35s", ["--model", "33s"], ["--no-firmware"]),
    ("30b", "Financial", "HP 30b", "HP 30b Business Professional", "hp30b", [], ["--no-rom"]),
    ("20b", "Financial", "HP 20b", "HP 20b Business Consultant", "hp30b", ["--model", "20b"], ["--no-rom"]),
    ("10bii", "Financial", "HP 10bII+", "HP 10bII+ Financial Calculator", "hp10bii", [], ["--no-rom"]),
]


def options(listed):
    """The model list, grouped."""
    groups = {}
    for model in listed:
        groups.setdefault(model["group"], []).append(f'<option value="{model["id"]}">{model["full"]}</option>')
    return "\n".join(f'<optgroup label="{group}">{"".join(found)}</optgroup>' for group, found in groups.items())


def icons():
    """The toolbar's drawings, as the Lite pages have them."""
    page = lite.read(ROOT / "lite/page.html")
    found = {}
    for name, body in re.findall(r'<button type="button" class="toolbar-button" id="([a-z-]+)"[^>]*>(.*?)</button>', page, re.S):
        found[name] = body.strip()
    return found


def styles():
    """The Lite pages' style sheet, without the model's own part."""
    page = lite.read(ROOT / "lite/page.html")
    return page[page.index("<style>") + 7:page.index("@STYLE@")]


def main():
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--models", help="only these, separated by commas")
    parser.add_argument("--no-firmware", action="store_true")
    parser.add_argument("--rom33s", type=Path, help="the 33s firmware, as hp35s/build.py takes it")
    arguments = parser.parse_args()
    wanted = arguments.models.split(",") if arguments.models else [model[0] for model in MODELS]
    unknown = set(wanted) - {model[0] for model in MODELS}
    if unknown:
        sys.exit(f"Unknown model: {', '.join(sorted(unknown))}")

    out = lite.OUT / "site"
    shutil.rmtree(out, ignore_errors=True)
    (out / "models").mkdir(parents=True)
    listed = []
    for name, group, short, full, folder, extra, without in MODELS:
        if name not in wanted or arguments.no_firmware and without is None:
            continue
        given = extra + (without if arguments.no_firmware else [])
        if name == "33s" and not arguments.no_firmware:
            given = extra + (["--firmware", str(arguments.rom33s.resolve())] if arguments.rom33s else without)
        lite.run(sys.executable, SITE / "capture.py", out / "models" / f"{name}.json", ROOT / folder / "build.py", *given)
        listed.append({"id": name, "group": group, "short": short, "full": full,
                       "size": (out / "models" / f"{name}.json").stat().st_size})

    drawings = icons()
    index = lite.read(SITE / "index.html")
    fields = {"STYLE": styles(), "SITESTYLE": lite.read(SITE / "site.css"), "MODELS": json.dumps(listed),
              "OPTIONS": options(listed), "LOADING": lite.read(ROOT / "lite/loading.html").rstrip("\n"),
              "NOTICEVIEWER": lite.read(ROOT / "lite/notices.js"), "KEPT": lite.read(ROOT / "lite/kept.js")}
    index = re.sub(r"@ICON:([a-z-]+)@", lambda match: drawings[match[1]], index)
    index = re.sub(r"@([A-Z]+)@", lambda match: fields[match[1]], index)
    script = lite.read(SITE / "site.js")
    private = lite.private_text()
    for label, text in (("index.html", index), ("site.js", script)):
        found = private.search(text.encode())
        if found:
            sys.exit(f"Private text in {label}: {found[0]!r}")
    (out / "index.html").write_text(index, encoding="utf-8")
    (out / "site.js").write_text(script, encoding="utf-8")
    shutil.copyfile(ROOT / "LICENSE", out / "LICENSE")

    print()
    for path in sorted(out.rglob("*")):
        if path.is_file():
            print(f"{path.relative_to(out).as_posix():28}{path.stat().st_size:12,}")


if __name__ == "__main__":
    main()
