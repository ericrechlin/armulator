#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-2.0-or-later
"""Build build/site/: one web page with every calculator, to be served over HTTP.

    python3 build.py site [--models 30b,35s,...] [--rom33s FILE] [--rom17b FILE]
                          [--rom300s FILE] [--rom300splus FILE] [--no-firmware]

Each calculator is built as its Lite page is (the same core, face, scripts and
firmware fetch) and packed into build/site/models/<model>-<sum>.json, which the
page loads only when that calculator is chosen. The sum of a file's bytes is in
its name, as in site-<sum>.js: a page that a browser kept from an earlier
version never gets a file of this one, nor this page one of the earlier. The Prime needs HP's files first
(prime/tools/fetch-hp-files.py). --rom33s and the like take your copy of that
firmware instead of fetching it.

--no-firmware builds only the pages that can ask for a firmware file.
"""
import argparse
import hashlib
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
import pack  # noqa: E402

# name in the address, group in the list, label when shut, label in the list,
# folder of its build.py and that build's arguments, and those that leave the firmware out
MODELS = [
    ("prime", "Graphing", "HP Prime", "HP Prime Graphing Calculator", "prime", [], None),
    ("39gii", "Graphing", "HP 39gII", "HP 39gII Graphing Calculator", "hp39gii", [], ["--no-firmware"]),
    ("35s", "Scientific", "HP 35s", "HP 35s Scientific Calculator", "hp35s", [], ["--no-firmware"]),
    ("33s", "Scientific", "HP 33s", "HP 33s Scientific Calculator", "hp35s", ["--model", "33s"], ["--no-firmware"]),
    ("300s", "Scientific", "HP 300s", "HP SmartCalc 300s Scientific Calculator", "hp300s", [], None),
    ("300splus", "Scientific", "HP 300s+", "HP 300s+ Scientific Calculator", "hp300s", ["--model", "300splus"], None),
    ("30b", "Financial", "HP 30b", "HP 30b Business Professional", "hp30b", [], ["--no-rom"]),
    ("20b", "Financial", "HP 20b", "HP 20b Business Consultant", "hp30b", ["--model", "20b"], ["--no-rom"]),
    ("17b", "Financial", "HP 17bII+", "HP 17bII+ Financial Calculator", "hp17b", [], None),
    ("10bii", "Financial", "HP 10bII+", "HP 10bII+ Financial Calculator", "hp10bii", [], ["--no-rom"]),
]


def named(path):
    """Give the file the name with its sum."""
    return path.rename(path.with_stem(f"{path.stem}-{hashlib.sha256(path.read_bytes()).hexdigest()[:pack.DIGITS]}"))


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
    for name, title in pack.ROMS.items():
        parser.add_argument("--rom" + name, type=Path, help=f"your copy of the {title} firmware")
    arguments = parser.parse_args()
    roms = {m: getattr(arguments, "rom" + m) for m in pack.ROMS}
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
        if name == "33s" and arguments.rom33s and not arguments.no_firmware:
            given = extra + ["--firmware", str(arguments.rom33s.resolve())]
        if roms.get(name):
            given = extra + ["--rom", str(roms[name].resolve())]
        lite.run(sys.executable, SITE / "capture.py", out / "models" / f"{name}.json", ROOT / folder / "build.py", *given)
        file = named(out / "models" / f"{name}.json")
        listed.append({"id": name, "group": group, "short": short, "full": full,
                       "file": f"models/{file.name}", "size": file.stat().st_size})

    drawings = icons()
    (out / "site.js").write_text(lite.read(SITE / "site.js"), encoding="utf-8")
    script = named(out / "site.js")
    install = pack.install_files()
    for filename, data in install.values():
        (out / filename).write_bytes(data)
    index = lite.read(SITE / "index.html")
    fields = {"STYLE": styles(), "SITESTYLE": lite.read(SITE / "site.css"), "MODELS": json.dumps(listed),
              "OPTIONS": options(listed), "LOADING": lite.read(ROOT / "lite/loading.html").rstrip("\n"),
              "NOTICEVIEWER": lite.read(ROOT / "lite/notices.js"), "KEPT": lite.read(ROOT / "lite/kept.js"),
              "MANIFEST": install["app.webmanifest"][0], "APPLE": install["apple-touch-icon.png"][0],
              "SCRIPT": script.name, "VERSION": pack.VERSION, "BUILD": lite.BUILD_ID}
    index = re.sub(r"@ICON:([a-z-]+)@", lambda match: drawings[match[1]], index)
    index = re.sub(r"@([A-Z]+)@", lambda match: fields[match[1]], index)
    private = lite.private_text()
    for label, text in (("index.html", index), ("site.js", lite.read(script))):
        found = private.search(text.encode())
        if found:
            sys.exit(f"Private text in {label}: {found[0]!r}")
    (out / "index.html").write_text(index, encoding="utf-8")
    # Keep the calculator licenses in each page. The printer belongs to the site alone.
    libcxx = lite.emcc().parent / "system/lib/libcxx/LICENSE.TXT"
    (out / "LICENSE").write_bytes(b"\n\n".join([
        (ROOT / "LICENSE").read_bytes(), (ROOT / "hp10bii/NOTICE").read_bytes(),
        b"HP 82240B printer", (SITE / "printer/NOTICE").read_bytes(), b"libc++", libcxx.read_bytes()]))

    print()
    for path in sorted(out.rglob("*")):
        if path.is_file():
            print(f"{path.relative_to(out).as_posix():28}{path.stat().st_size:12,}")


if __name__ == "__main__":
    main()
