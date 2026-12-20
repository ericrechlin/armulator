#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-2.0-or-later
"""The HP 10bII+'s page, as far as it goes without a core that runs the firmware.

    python3 hp30b/tests/page_test_10b.py [--shots DIR]

Needs build/10b-nofw.html (python3 build.py 10bii --no-rom). Looks at the fetch of the firmware (with a
made-up download, no network), the face, the computer keyboard's map, and the page in Chromium and Firefox
as it is before it has a ROM. The calculation tests come with the core.
"""
import argparse
import asyncio
import hashlib
import io
import re
import sys
import tempfile
import zipfile
from pathlib import Path

from playwright.async_api import async_playwright

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "hp30b/tools"))
sys.path.insert(0, str(ROOT / "lite"))
import fetch  # noqa: E402
import fetch_rom  # noqa: E402
import gen_face_10b  # noqa: E402

failures = []


def check(name, good, detail=""):
    print(f"{'ok  ' if good else 'FAIL'}  {name}" + (f" — {detail}" if detail else ""), flush=True)
    if not good:
        failures.append(name)


def firmware_fetch():
    page, url, archive_sha, name, rom_sha = fetch_rom.ROMS["10b"]
    check("the firmware comes from hpcalc.org's page 9880", page.endswith("/details/9880") and url.startswith("https://www.hpcalc.org/"), url)
    check("and both hashes are pinned", all(re.fullmatch("[0-9a-f]{64}", h) for h in (archive_sha, rom_sha)))
    image = bytes(range(256)) * 448                      # 114,688 bytes: made up
    buffer = io.BytesIO()
    with zipfile.ZipFile(buffer, "w") as archive:
        archive.writestr(name, image)
        archive.writestr("manual.pdf", b"%PDF")
    archive_bytes = buffer.getvalue()
    original, cached = fetch_rom.ROMS["10b"], fetch_rom.cached
    try:
        fetch_rom.cached = lambda url, expected: fetch.checked(archive_bytes, expected, url)
        try:
            fetch_rom.rom("10b")
            check("another download is refused", False)
        except fetch.Refused:
            check("another download is refused", True)
        fetch_rom.ROMS["10b"] = (page, url, hashlib.sha256(archive_bytes).hexdigest(), name, "0" * 64)
        try:
            fetch_rom.rom("10b")
            check("an image that is not the pinned one is refused", False)
        except fetch.Refused:
            check("an image that is not the pinned one is refused", True)
        fetch_rom.ROMS["10b"] = (page, url, hashlib.sha256(archive_bytes).hexdigest(), name, hashlib.sha256(image).hexdigest())
        check("the pinned one is taken out of the archive", fetch_rom.rom("10b") == image)
    finally:
        fetch_rom.ROMS["10b"], fetch_rom.cached = original, cached
    check("the image has the size the page asks for", len(image) == 112 * 1024)


def face_file():
    path = ROOT / "hp30b/faces/10b.face"
    text = path.read_text(encoding="utf-8")
    check("faces/10b.face is what tools/gen_face_10b.py writes", text == gen_face_10b.face())
    keys = [line.split() for line in text.splitlines() if line.startswith("key ")]
    check("the face has the 40 keys, numbered 0 to 39", sorted(int(k[1]) for k in keys) == list(range(40)))
    boxes = {int(k[1]): tuple(map(float, k[2:6])) for k in keys}
    touching = [(a, b) for a in boxes for b in boxes if a < b and
                boxes[a][0] < boxes[b][0] + boxes[b][2] and boxes[b][0] < boxes[a][0] + boxes[a][2] and
                boxes[a][1] < boxes[b][1] + boxes[b][3] and boxes[b][1] < boxes[a][1] + boxes[a][3]]
    check("no two keys overlap", not touching, str(touching[:3]))
    display = next(line.split() for line in text.splitlines() if line.startswith("display "))
    model = (ROOT / "hp30b/page/model.js").read_text(encoding="utf-8")
    width, height = map(int, re.search(r"TEN \? (\d+) : \d+, HEIGHT = TEN \? (\d+)", model).groups())
    ratio = float(display[3]) / float(display[4])
    check("the glass is the shape the page draws", abs(ratio / (width / height) - 1) < .05, f"{ratio:.2f} against {width / height:.2f}")
    check("the face names no font but ours", set(re.findall(r'font \w+ "([^"]+)"', text)) <= {f"PrimeJost-{w}.ttf" for w in ("Regular", "Medium", "Bold")})
    check("each key has its legend drawn (rest and pressed)", all(text.count(f"when key {n} ") > 2 for n in range(40)))


def keyboard_map():
    source = (ROOT / "hp30b/page/keys-10b.js").read_text(encoding="utf-8")
    pc = {}
    for table in ("PC_CODES", "PC_CHARS"):
        body = re.search(table + r" = \{(.*?)\n\};", source, re.S).group(1)
        for quoted, bare, value in re.findall(r'(?:"([^"]+)"|\b(\w+)):\s*(\w+)', body):
            pc[quoted or bare] = value
    constants = dict(re.findall(r"const (\w+) = (\d+);", source))
    codes = {int(constants.get(v, v)) for v in pc.values()}
    check("every key of the face can be typed", codes == set(range(40)), str(sorted(set(range(40)) - codes)))
    check("ON is key 35, the shifts 20 and 25", (constants["ON_KEY"], constants["BLUE_SHIFT_KEY"], constants["SHIFT_KEY"]) == ("35", "20", "25"))
    typed = {name: int(constants.get(v, v)) for name, v in pc.items()}
    check("the digits and the four operations are where they are on the keys",
          [typed[c] for c in "7894561230"] == [21, 22, 23, 26, 27, 28, 31, 32, 33, 36] and
          (typed["/"], typed["*"], typed["-"], typed["+"], typed["="], typed["."]) == (24, 29, 34, 39, 38, 37))
    check("n i p m f are the top row, as on the 30b", [typed[c] for c in "nipmf"] == [0, 1, 2, 3, 4])


async def page_without_rom(engine, arguments, work):
    browser = await engine.launch()
    page = await browser.new_page(viewport={"width": 700, "height": 1100})
    errors = []
    page.on("pageerror", lambda error: errors.append(str(error)))
    await page.goto((ROOT / "build/10b-nofw.html").as_uri())
    await page.wait_for_selector("#loader", state="visible")
    check("the tab says what it is", await page.title() == "HP 10bII+", await page.title())
    text = await page.inner_text("#loader")
    check("the page asks for the 10bII+ firmware's size", "114,688" in text and "10bII+" in text, text)
    own = [text, (ROOT / "hp30b/build.py").read_text(encoding="utf-8"), (ROOT / "hp30b/page/model.html").read_text(encoding="utf-8")]
    check("and says nothing of permission", not any("permission" in t.lower() for t in own))
    wrong = work / "wrong.bin"
    wrong.write_bytes(bytes(1000))
    await page.set_input_files("#rom-file", wrong)
    await page.wait_for_timeout(300)
    said = await page.inner_text("#loader-status")
    check("a file of the wrong size is refused", "114,688" in said, said)
    # the other calculators' size is not this one's
    wrong.write_bytes(bytes(128 * 1024))
    await page.set_input_files("#rom-file", wrong)
    await page.wait_for_timeout(300)
    check("so is a 30b's", "114,688" in await page.inner_text("#loader-status"))
    keys = await page.evaluate("lite.keys()")
    check("the page has the face's 40 keys", sorted(k["code"] for k in keys) == list(range(40)), str(len(keys)))
    box = await page.locator("#face").bounding_box()
    check("the face is in the window and tall", box["height"] > box["width"] * 1.6, str(box))
    await page.click("#keyboard")
    check("Keyboard labels marks the keys", await page.locator(".mapped-key").count() > 36, str(await page.locator(".mapped-key").count()))
    if arguments.shots:
        await page.screenshot(path=arguments.shots / f"10b-labels-{engine.name}.png")
    icons = await page.evaluate("""() => Promise.all([...document.querySelectorAll("link[rel=icon]")].map(link => new Promise(done => {
        const image = new Image(); image.onload = () => done(image.width); image.onerror = () => done(0); image.src = link.href; })))""")
    check("the page sets its icon: 16, 32 and 64 px", icons == [16, 32, 64], str(icons))
    check("no page error", not errors, str(errors))
    await browser.close()


async def main():
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--shots", type=Path)
    arguments = parser.parse_args()
    firmware_fetch()
    face_file()
    keyboard_map()
    async with async_playwright() as playwright:
        for engine in (playwright.chromium, playwright.firefox):
            print(f"== {engine.name}", flush=True)
            with tempfile.TemporaryDirectory() as work:
                await page_without_rom(engine, arguments, Path(work))
    print(f"{len(failures)} failed" if failures else "all passed")
    sys.exit(1 if failures else 0)


asyncio.run(main())
