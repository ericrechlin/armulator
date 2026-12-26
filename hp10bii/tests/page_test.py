#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-2.0-or-later
"""The HP 10bII+'s page.

    python3 hp10bii/tests/page_test.py [--rom 10b.bin] [--shots DIR]

Needs build/10biiplus-nofw.html (python3 build.py 10bii --no-rom). Looks at the fetch of the firmware (with a
made-up download, no network), the face, the computer keyboard's map, and the page in Chromium and Firefox
as it is before it has the firmware. With --rom it then loads the firmware and calculates: sums, the loan
payment, held keys, and the stack and registers.
"""
import argparse
import asyncio
import hashlib
import io
import json
import math
import re
import sys
import tempfile
import zipfile
from pathlib import Path

from playwright.async_api import async_playwright

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "lite/tools"))
from drop import drop  # noqa: E402
sys.path.insert(0, str(ROOT / "hp30b/tools"))
sys.path.insert(0, str(ROOT / "hp10bii/tools"))
sys.path.insert(0, str(ROOT / "lite"))
import fetch  # noqa: E402
import fetch_rom  # noqa: E402
import gen_face_10b  # noqa: E402
from joined import Shape  # noqa: E402

failures = []


def check(name, good, detail=""):
    print(f"{'ok  ' if good else 'FAIL'}  {name}" + (f" — {detail}" if detail else ""), flush=True)
    if not good:
        failures.append(name)


def firmware_fetch():
    page, url, archive_sha, name, rom_sha = fetch_rom.ROMS["10b"]
    check("the firmware comes from hpcalc.org's page 9880", page.endswith("/details/9880") and url.startswith("https://www.hpcalc.org/"), url)
    check("it is the A7A7 version", "A7A7" in url and "A7A7" in name, url)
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
        # the download moved to /historical/ on hpcalc.org: it is tried there when the first place fails
        asked = []
        def moved(where, expected):
            asked.append(where)
            if "/historical/" not in where:
                raise fetch.Refused("the download failed: HTTP Error 404")
            return fetch.checked(archive_bytes, expected, where)
        fetch_rom.cached = moved
        check("a moved download is taken from /historical/", fetch_rom.rom("10b") == image and asked[-1] == url.replace("/other/pc/", "/historical/"), str(asked))
    finally:
        fetch_rom.ROMS["10b"], fetch_rom.cached = original, cached
    check("the image has the size the page asks for", len(image) == 112 * 1024)


def glass_data():
    text = (ROOT / "hp10bii/page/glass.js").read_text(encoding="utf-8")
    check("the glass data is outlines only: no picture in it", "data:" not in text and "base64" not in text.lower() and len(text) < 100_000, str(len(text)))
    data = json.loads(text[text.index("= {") + 2:text.rindex(";")])
    check("it has 12 digit cells of nine pieces, the sign and the indicators",
          len(data["cells"]) == 12 and all(len(c) == 9 for c in data["cells"]) and data["sign"] and len(data["words"]) >= 27, str(len(data["words"])))
    check("every path is closed outlines of lines", all(re.fullmatch(r"(M[-0-9. ]+(L[-0-9. ]+)+Z)+", item["d"]) for cell in data["cells"] for item in cell.values()))


def face_file():
    for name, rpn, layout in (("10b", False, "tall"), ("10b-rpn", True, "tall"), ("10b-wide", False, "wide"), ("10b-rpn-wide", True, "wide")):
        text = (ROOT / f"hp10bii/faces/{name}.face").read_text(encoding="utf-8")
        check(f"hp10bii/faces/{name}.face is what tools/gen_face_10b.py writes", text == gen_face_10b.face(rpn, layout))
        one_face(name, text)
        case_corners(name, text)
    for layout in ("tall", "wide"):
        exchange_sign(layout)
        rpn_face(layout)


def one_face(name, text):
    keys = [line.split() for line in text.splitlines() if line.startswith("key ")]
    check(f"{name}: the face has the 40 keys, numbered 0 to 39", sorted(int(k[1]) for k in keys) == list(range(40)))
    boxes = {int(k[1]): tuple(map(float, k[2:6])) for k in keys}
    touching = [(a, b) for a in boxes for b in boxes if a < b and
                boxes[a][0] < boxes[b][0] + boxes[b][2] and boxes[b][0] < boxes[a][0] + boxes[a][2] and
                boxes[a][1] < boxes[b][1] + boxes[b][3] and boxes[b][1] < boxes[a][1] + boxes[a][3]]
    check(f"{name}: no two keys overlap", not touching, str(touching[:3]))
    display = next(line.split() for line in text.splitlines() if line.startswith("display "))
    model = (ROOT / "hp10bii/page/model.js").read_text(encoding="utf-8")
    width, height = map(int, re.search(r"WIDTH = (\d+), HEIGHT = (\d+)", model).groups())
    ratio = float(display[3]) / float(display[4])
    check(f"{name}: the glass is the shape the page draws", abs(ratio / (width / height) - 1) < .05, f"{ratio:.2f} against {width / height:.2f}")
    check(f"{name}: the face names no font but ours", set(re.findall(r'font \w+ "([^"]+)"', text)) <= {f"PrimeJost-{w}.ttf" for w in ("Regular", "Medium", "Bold")})
    check("each key has its legend drawn (rest and pressed)", all(text.count(f"when key {n} ") > 2 for n in range(40)))
    near = [item for item in labels_beside(text) if item[0] < 3.5]     # 1.75 of the photograph's pixels
    check(f"{name}: every label is free of the keys", not near, str(near[:4]))
    sign_centred(text)


def case_corners(name, text):
    """The case is a rounded block at the top and the outline from there down: no step where they meet, and nothing
    that lies on the case sticks out at its round corners."""
    lines = text.splitlines()
    shell = None
    for colour in ("#303032", "#414144"):
        at = next(i for i, line in enumerate(lines) if line.startswith("rect ") and line.endswith("fill " + colour))
        x, y, w, h = map(float, lines[at].split()[1:5])
        r = float(lines[at].split()[6])
        shell = shell or (x, y, w, r)
        path = next(line.split() for line in lines[at:] if line.startswith("path " + colour))
        start = float(path[4])
        # what the block's own corners leave open there: above the outline's start (lower corners), below it (upper ones)
        deep = [r - math.sqrt(r * r - min(r, max(0, d)) ** 2) for d in (start - (y + h - r), y + r - start)]
        check(f"{name}: the case's outline has no step at the top corners ({colour})", max(deep) < .1, str(deep))
    x, y, w, r = shell
    out = []
    for line in lines:
        if line.startswith("rect ") and "texture grain" in line:
            gx, gy, gw = map(float, line.split()[1:4])
            if gy < y + r:
                edge = x + r - math.sqrt(r * r - (y + r - gy) ** 2)
                if gx < edge - .01 or gx + gw > 2 * x + w - edge + .01:
                    out.append((gx, gy, round(edge, 2)))
    check(f"{name}: the case's grain stays inside its corners", not out, str(out[:2]))


def rpn_face(layout):
    text, rpn = gen_face_10b.face(False, layout), gen_face_10b.face(True, layout)
    def own(t, keys):
        """the lines that are not the printing of these keys (a long path goes on "path+" lines of its own)"""
        out, skipping = [], False
        for l in t.splitlines():
            if not l.startswith("path+"):
                skipping = any(l.startswith(f"when key {k} ") for k in keys)
            if not skipping:
                out.append(l)
        return out
    check(f"{layout}: the RPN face differs from the other only in the printing of keys " + str(sorted(gen_face_10b.RPN_KEYS)),
          own(rpn, gen_face_10b.RPN_KEYS)[3:] == own(text, gen_face_10b.RPN_KEYS)[3:] and
          all(any(l.startswith(f"when key {k} ") and l not in text.splitlines() for l in rpn.splitlines()) for k in gen_face_10b.RPN_KEYS))


def exchange_sign(layout):
    """Between x and y stands the sign of the Voyagers' faces, two wedges one over the other, on the key at rest and pressed."""
    lines, found = gen_face_10b.face(True, layout).splitlines(), set()
    for line in lines:
        words = line.split()
        if words[:2] == ["when", "key"] and words[2] == "10" and words[4] == "path":
            numbers = [float(w) for w in words[6:] if not w.isalpha()]
            across, down = max(numbers[::2]) - min(numbers[::2]), max(numbers[1::2]) - min(numbers[1::2])
            if words.count("M") == 2 and words.count("L") == 9 and 1.4 < down / across < 1.7:
                found.add(words[3])
    check(f"{layout}: x and y are exchanged with the Voyagers' sign", found == {"0", "1"}, str(found))


def labels_beside(text):
    """How far each label on the panel is from the key nearest to it, in the face's units (0: the key covers a part of
    it): [(distance, key, how the label is drawn, its box)]. A label's box is its ink's: of a text the letters' outlines."""
    from fontTools.pens.boundsPen import BoundsPen
    from fontTools.ttLib import TTFont
    fonts = {}

    def ink(size, x, y, align, weight, value):
        if weight not in fonts:
            font = TTFont(ROOT / f"hp30b/faces/PrimeJost-{weight.capitalize()}.ttf")
            fonts[weight] = font, font.getGlyphSet(), font.getBestCmap()
        font, glyphs, cmap = fonts[weight]

        def bounds(letter):
            pen = BoundsPen(glyphs)
            glyphs[cmap[ord(letter)]].draw(pen)
            return pen.bounds
        scale = size / font["head"].unitsPerEm
        width = sum(font["hmtx"][cmap[ord(letter)]][0] for letter in value) * scale
        inks = [bounds(letter) for letter in value if letter != " "]
        baseline, left = y + bounds("H")[3] * scale / 2, x - width / 2 if align == "center" else x
        return left, baseline - max(b[3] for b in inks) * scale, left + width, baseline - min(b[1] for b in inks) * scale

    keys, labels = {}, []
    for line in re.sub(r"\npath\+", "", text).splitlines():
        words = line.split()
        if line.startswith("key "):
            x, y, w, h = map(float, words[2:6])     # the drawn edge is a little inside it, and lower at the bottom
            keys[int(words[1])] = x + 1.6, y + 1.6, x + w - 1.6, y + h + .8
        elif words and words[0] != "when" and (gen_face_10b.LABEL in words or gen_face_10b.BOX_BLUE in words):
            if words[0] == "text":
                value = line.split('"')[1]
                weight = words[6] if words[6] in ("medium", "bold") else "regular"
                box = ink(float(words[3]), float(words[1]), float(words[2]), words[5], weight, value)
            elif words[0] == "path":
                points = [float(word) for word in words[2:] if not word.isalpha()]
                value, box = "a path", (min(points[::2]), min(points[1::2]), max(points[::2]), max(points[1::2]))
            else:
                a, b, c, d = map(float, words[1:5])
                half = float(words[5]) / 2 if words[0] == "line" else 0
                value = f"a {words[0]}"
                box = (a, b, a + c, b + d) if words[0] == "rect" else (a - c, b - d, a + c, b + d) if words[0] == "ellipse" else \
                    (min(a, c) - half, min(b, d) - half, max(a, c) + half, max(b, d) + half)
            labels.append((value, box))
    out = []
    for value, (x0, y0, x1, y1) in labels:
        apart = {code: max(kx0 - x1, x0 - kx1, ky0 - y1, y0 - ky1, 0) for code, (kx0, ky0, kx1, ky1) in keys.items()}
        key = min(apart, key=apart.get)
        out.append((apart[key], key, value, tuple(round(v, 1) for v in (x0, y0, x1, y1))))
    return sorted(out)


def sign_centred(text):
    """The + of the Σ+ key and the − of its orange Σ− sit on the middle of the Σ's height: found in the face's own
    lines (the Σ's outline, and the sign's bars), in white and in orange."""
    lines = [l.split() for l in text.replace("\npath+", "").splitlines() if l.startswith("when key 13 0 ")]
    for name, colour in (("white + on the Σ", gen_face_10b.WHITE), ("orange − on the Σ", gen_face_10b.ORANGE)):
        sigma = next((l for l in lines if l[4] == "path" and l[5] == colour), None)
        check(f"the Σ of the {name} is one outline", sigma)
        if not sigma:
            continue
        bars = [tuple(map(float, l[5:9])) for l in lines if l[4] == "rect" and l[-1] == colour]
        _, top, _, bottom = Shape("", sigma[4:]).bounds()
        sign = [b for b in bars if b[1] > top - 5 and b[1] + b[3] < bottom + 5]
        if sign:
            sign_top, sign_bottom = min(b[1] for b in sign), max(b[1] + b[3] for b in sign)
        else:       # a sign set in the font: its ink's top and bottom from the font's outline, on the capitals' middle
            from fontTools.pens.boundsPen import BoundsPen
            from fontTools.ttLib import TTFont
            texts = [l for l in lines if l[4] == "text" and l[8] == colour and l[-1] in ('"+"', '"\u2212"')]
            check(f"the {name} is drawn", bool(texts))
            if not texts:
                continue
            font = TTFont(ROOT / "hp30b/faces/PrimeJost-Medium.ttf")
            pen = BoundsPen(font.getGlyphSet())
            font.getGlyphSet()[font.getBestCmap()[ord(texts[0][-1].strip('"'))]].draw(pen)
            y, size = float(texts[0][6]), float(texts[0][7])
            unit = font["head"].unitsPerEm
            baseline = y + .35 * size
            sign_top, sign_bottom = baseline - pen.bounds[3] / unit * size, baseline - pen.bounds[1] / unit * size
        check(f"the {name} is centred on its height", abs((top + bottom) / 2 - (sign_top + sign_bottom) / 2) < .5,
              f"sigma {top:.1f}-{bottom:.1f}, sign {sign_top:.1f}-{sign_bottom:.1f}")


def keyboard_map():
    source = (ROOT / "hp10bii/page/keys.js").read_text(encoding="utf-8")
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
    await page.goto((ROOT / "build/10biiplus-nofw.html").as_uri())
    await page.wait_for_selector("#loader", state="visible")
    check("the tab says what it is", await page.title() == "HP 10bII+", await page.title())
    text = await page.inner_text("#loader")
    check("the page asks for the 10bII+ firmware's size", "114,688" in text and "10bII+" in text, text)
    own = [text, (ROOT / "hp10bii/build.py").read_text(encoding="utf-8"), (ROOT / "hp10bii/page/model.html").read_text(encoding="utf-8")]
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


DIGITS = {0x77: "0", 0x24: "1", 0x5D: "2", 0x6D: "3", 0x2E: "4", 0x6B: "5", 0x7B: "6", 0x25: "7", 0x7F: "8", 0x6F: "9",
          0x08: "-", 0x40: "_", 0x00: " ", 0x58: "c", 0x18: "r", 0x5B: "E", 0x38: "n", 0x53: "C", 0x3A: "h", 0x1A: "k", 0x70: "u"}   # "_": the cursor after what is being typed, which blinks


async def glass(page):
    """What the glass shows as text: the sign, the characters with their points and commas."""
    shown = await page.evaluate("lite.display()")
    if not shown:
        return None
    cells = shown["cells"]
    text = "-" if cells[0] & 8 else ""
    for mask in cells[1:]:
        text += DIGITS.get(mask & 0x7F, "?") + ("," if mask & 0x100 else "." if mask & 0x80 else "")
    return text.strip()


class Calculator:
    def __init__(self, page):
        self.page, self.errors = page, []
        page.on("pageerror", lambda error: self.errors.append(str(error)))

    async def until(self, expression, tries=300):
        """The page's security policy does not allow Playwright's own waiting."""
        for _ in range(tries):
            if await self.page.evaluate(expression):
                return True
            await self.page.wait_for_timeout(50)
        return False

    async def settled(self):
        await self.page.wait_for_timeout(150)
        await self.until("lite.waiting()")

    async def type(self, text):
        for character in text:
            await self.page.keyboard.press(character)
            await self.page.wait_for_timeout(30)
        await self.settled()

    async def text(self):
        await self.settled()
        text = await glass(self.page)
        return text and text.rstrip("_")


async def with_firmware(engine, arguments, work):
    browser = await engine.launch()
    page = await browser.new_page(viewport={"width": 700, "height": 1100})
    calc = Calculator(page)
    await page.goto((ROOT / "build/10biiplus-nofw.html").as_uri())
    await page.wait_for_selector("#loader", state="visible")
    await page.set_input_files("#rom-file", arguments.rom)
    await page.wait_for_selector("#stage[data-running]", timeout=60000)
    await page.click("#face", position={"x": 2, "y": 2})
    check("the firmware starts and shows 0.00", await calc.until("lite.waiting()") and await calc.text() == "0.00", str(await calc.text()))
    await calc.type("2+3=")
    check("2 + 3 = 5.00", await calc.text() == "5.00", str(await calc.text()))
    await calc.type("c6*7=")
    check("6 × 7 = 42.00", await calc.text() == "42.00", str(await calc.text()))
    await calc.type("c12+30=")
    check("12 + 30 = 42.00", await calc.text() == "42.00", str(await calc.text()))
    await calc.type("c1234567.5+1=")
    check("fast typing loses no key", await calc.text() == "1,234,568.50", str(await calc.text()))
    # the loan: 360 payments at 6 % a year on 100,000
    await calc.type("c360n6i100000p")
    await calc.type("m")
    check("N 360, I/YR 6, PV 100000: PMT is -599.55", await calc.text() == "-599.55", str(await calc.text()))
    if arguments.shots:
        await page.screenshot(path=arguments.shots / f"10b-payment-{engine.name}.png")
    # stack and registers
    await page.click("#memory-button")
    await page.wait_for_timeout(600)
    panel = await page.inner_text("#memory-panel")
    check("Stack and registers shows the payment", "PMT" in panel and "-599.55" in panel and "360" in panel, panel[:300])
    check("and the memory registers", "Memory registers" in panel or "register" in panel.lower(), panel[:300])
    check("the settings", all(word in panel for word in ("Settings", "Payments", "End", "Angle", "Date format", "Days", "Coupons")), panel[:600])
    check("the statistics, empty", "Statistics" in panel and "Σx²" in panel and "Σxy" in panel, panel[:900])
    check("and no cash flows yet", "Cash flows" not in panel)
    # a cash flow, and two points of statistics, each seen in the panel while it stays open
    await page.keyboard.press("Delete")
    await calc.until("document.activeElement.id === 'face'")
    await calc.type("1000j")
    await calc.type("5h7h")
    await page.wait_for_timeout(500)
    panel = await page.inner_text("#memory-panel")
    check("a cash flow shows as CF0", "Cash flows" in panel and re.search(r"CF0\s+1000", panel), panel[-300:])
    rows = dict(line.split("\t")[:2] for line in panel.splitlines() if "\t" in line)
    check("two points make n = 2 and Σx = 12", rows.get("n") == "2" and rows.get("Σx") == "12", str([(k, v) for k, v in rows.items() if k in ("n", "Σx")]))
    if arguments.shots:
        await page.screenshot(path=arguments.shots / f"10b-memory-all-{engine.name}.png")
    if arguments.shots:
        await page.screenshot(path=arguments.shots / f"10b-memory-{engine.name}.png")
    await page.click("#memory-close")
    # every indicator of the glass, each by itself and then all together
    names = [line.split("\t") for line in (ROOT / "hp10bii/data/indicators.tsv").read_text(encoding="utf-8").splitlines()
             if line and not line.startswith("#")][1:]
    keys = [f"{com},{bit}" for com, bit, *_ in names]
    check("there are 25 indicators on the glass", len(keys) == 25, str(len(keys)))
    keys.append("battery")   # the page can draw it; no bit of the core lights it
    cells = [0, 0x77] + [0] * 11
    await page.evaluate("cells => lite.glass(cells, [])", cells)
    blank = await page.evaluate("lite.screen()")
    drawn = {}
    for key in keys:
        await page.evaluate("([cells, key]) => lite.glass(cells, [key])", [cells, key])
        drawn[key] = await page.evaluate("lite.screen()")
    check("each indicator draws something", all(shown != blank for shown in drawn.values()), str([k for k, v in drawn.items() if v == blank]))
    check("and no two draw the same", len(set(drawn.values())) == len(keys), str(len(set(drawn.values()))))
    await page.evaluate("([cells, keys]) => lite.glass(cells, keys)", [[0x08] + [0x7F | 0x180] * 12, keys])
    if arguments.shots:
        await page.screenshot(path=arguments.shots / f"10b-glass-{engine.name}.png", clip={"x": 40, "y": 100, "width": 620, "height": 190})
    await page.evaluate("lite.glass(null, [])")
    await calc.settled()
    # the shapes: each digit lights exactly the bars its segments say (a letter drawn as another is what this catches)
    segments = {"0": "abcdef", "1": "bc", "2": "abdeg", "3": "abcdg", "4": "bcfg", "5": "acdfg", "6": "acdefg", "7": "abc", "8": "abcdefg",
                "9": "abcdfg", "A": "abcefg", "r": "eg", "P": "abefg", "n": "ceg", "L": "def", "E": "adefg"}
    bit = {"a": 0, "f": 1, "b": 2, "g": 3, "e": 4, "c": 5, "d": 6}
    cells = [0] + [sum(1 << bit[s] for s in segments[k]) for k in segments][:12]
    await page.evaluate("cells => lite.glass(cells, [])", cells)
    await page.wait_for_timeout(300)
    glass_url = await page.evaluate("lite.screen()")
    lit = await page.evaluate("""async url => {
        const image = new Image(); image.src = url; await image.decode();
        const canvas = document.createElement("canvas"); canvas.width = image.width; canvas.height = image.height;
        const c = canvas.getContext("2d"); c.drawImage(image, 0, 0);
        // the traced outlines say where inside each segment to look (GLASS, in the picture's pixels); the page puts the picture
        // at one scale in the middle of the glass
        const fit = Math.min(canvas.width / 1368, canvas.height / 357);
        const at = ([x, y]) => [(canvas.width - 1368 * fit) / 2 + (x - 24) * fit, (canvas.height - 357 * fit) / 2 + (y - 7) * fit];
        const out = [];
        for (let n = 0; n < 11; n++) {
          out.push("abcdefg".split("").filter(name => {
            const [x, y] = at(GLASS.cells[n][name].at);
            return c.getImageData(Math.round(x), Math.round(y), 1, 1).data[0] < 90;     // dark: the ink
          }).join(""));
        }
        return out;
    }""", glass_url)
    wanted = ["".join(sorted(segments[k])) for k in list(segments)[:11]]
    check("each letter and digit is drawn with its own bars", lit == wanted, str([(k, a, b) for k, a, b in zip(list(segments), lit, wanted) if a != b]))
    # the commas: 1,234,567,890 has a comma bit (and its point) in the cells after the 1, 4 and 7
    await calc.type("c1234567890")
    cells = (await page.evaluate("lite.display()"))["cells"]
    commas = [n for n, mask in enumerate(cells) if mask & 0x180 == 0x180]
    check("1,234,567,890 has three commas, after the 1, 4 and 7", commas == [1, 4, 7], str(commas))
    if arguments.shots:
        await page.screenshot(path=arguments.shots / f"10b-commas-{engine.name}.png", clip={"x": 40, "y": 100, "width": 620, "height": 190})
    await calc.type("c")
    # the calculator is kept between visits, and a state file keeps it too
    await calc.type("c")
    await calc.type("77")
    await calc.until("!lite.unsaved()")
    await page.reload()
    await page.wait_for_selector("#stage[data-running]", timeout=60000)
    await page.click("#face", position={"x": 2, "y": 2})
    await calc.settled()
    check("a reload keeps what was typed", await calc.text() == "77", str(await calc.text()))

    await page.click("#settings-link")
    async with page.expect_download() as download:
        await page.click("#state-save")
    saved = work / "saved.10bstate"
    await (await download.value).save_as(saved)
    named = (await download.value).suggested_filename
    check("the state's file has the calculator's name and the date", re.fullmatch(r"hp-10biiplus-\d{4}-\d\d-\d\d\.10bstate", named), named)
    offered = await page.get_attribute("#state-file", "accept")
    check("Open State offers these files and those of version 1.0, which ended in .undefined", offered == ".10bstate,.undefined", offered)
    await page.keyboard.press("Escape")
    await calc.until("document.activeElement.id === 'face'")
    await calc.type("c9")
    check("typing goes on", await calc.text() == "9", str(await calc.text()))
    await page.click("#settings-link")
    page.once("dialog", lambda dialog: asyncio.ensure_future(dialog.accept()))   # it asks before it replaces the calculator
    await page.set_input_files("#state-file", saved)
    await page.wait_for_selector("#settings", state="hidden")
    await calc.until("document.activeElement.id === 'face'")
    check("a saved state opens", await calc.text() == "77", str(await calc.text()))
    # The same file dropped on the page: opened after a yes.
    await calc.type("c9")
    before = await calc.text()
    asked = await drop(page, saved, False)
    check("a dropped state file asks first, and a no changes nothing", len(asked) == 1 and "replaces" in asked[0]
          and await calc.text() == before, f"{asked} {before} {await calc.text()}")
    asked = await drop(page, saved, True)
    check("after a yes it opens", len(asked) == 1 and await calc.text() == "77", f"{asked} {await calc.text()} {await page.inner_text('#status')}")
    await other_version(calc, page, work, saved)
    # OFF is orange, then ON (Delete): the glass goes dark, and ON brings it back
    await page.keyboard.press("Tab")
    await page.keyboard.press("Escape")
    check("orange ON switches it off", await calc.until("lite.off()", 200))
    check("the glass is dark", await glass(page) == "", str(await glass(page)))
    check("and the page says so", "off" in await page.inner_text("#status"), await page.inner_text("#status"))
    await calc.until("!lite.unsaved()")
    await page.reload()
    await page.wait_for_selector("#stage[data-running]", timeout=60000)
    await page.click("#face", position={"x": 2, "y": 2})
    check("a reload leaves it off", await calc.until("lite.off()", 200))
    await page.keyboard.press("Escape")
    check("ON switches it on again", await calc.until("!lite.off()", 200))
    check("with what it held", await calc.text() == "77", str(await calc.text()))
    # ON held until after the glass is dark: its release must not get lost
    for held in (600, 1500):
        await calc.type("c77")
        await page.keyboard.press("Tab")
        await page.keyboard.press("Escape", delay=held)
        off = await calc.until("lite.off()", 200)
        await page.wait_for_timeout(1000)
        await page.keyboard.press("Escape")
        on = await calc.until("!lite.off()", 50)
        check(f"switched off with ON held for {held} ms, one ON switches it on", off and on, f"off {off}, on {on}")
        check("still with what it held", await calc.text() == "77", str(await calc.text()))
        await calc.type("c9")
        check("and the next keys go on", await calc.text() == "9", str(await calc.text()))
    await calc.type("c77")
    # keys held at once, from the keyboard and with the right mouse button
    held = lambda: page.evaluate("lite.held().sort((a, b) => a - b)")
    await page.keyboard.down("Tab")
    await page.keyboard.down("Delete")
    check("two keys of the keyboard are down together", await held() == [25, 30], str(await held()))
    await page.keyboard.up("Delete")
    await page.keyboard.up("Tab")
    check("and none at the end", await held() == [], str(await held()))
    await page.keyboard.down("Backquote")
    await page.keyboard.down("Tab")
    check("backtick is the blue shift and Tab the orange one", await held() == [20, 25], str(await held()))
    await page.keyboard.up("Tab")
    await page.keyboard.up("Backquote")
    await page.keyboard.down("Delete")
    check("Delete is the C key", await held() == [30], str(await held()))
    await page.keyboard.up("Delete")
    keys = {key["code"]: key for key in await page.evaluate("lite.keys()")}
    box = await page.locator("#face").bounding_box()
    scale = box["width"] / await page.evaluate("document.getElementById('face').width")
    at = lambda code: (box["x"] + (keys[code]["x"] + keys[code]["w"] / 2) * scale,
                       box["y"] + (keys[code]["y"] + keys[code]["h"] / 2) * scale)
    await calc.type("c")
    for code in (21, 39, 22, 38):     # 7 + 8 =  with the mouse
        await page.mouse.click(*at(code), delay=100)
        await page.wait_for_timeout(150)
    check("keys clicked on the face calculate", await calc.text() == "15.00", str(await calc.text()))
    await page.mouse.click(*at(25), button="right")
    check("a right click holds a key", await held() == [25], str(await held()))
    await page.mouse.click(*at(25), button="right")
    check("and another lets it go", await held() == [], str(await held()))
    # the self-test: hold ON, press PMT, release both ("1 ScrEEn"); + twice and = show the version; C twice leaves
    PMT, ON = 3, 35
    for how in ("keyboard", "mouse"):
        await calc.type("c")
        if how == "keyboard":
            await page.keyboard.down("o")
            await page.wait_for_timeout(300)
            await page.keyboard.press("m", delay=250)
            await page.wait_for_timeout(300)
            await page.keyboard.up("o")
        else:
            await page.mouse.click(*at(ON), button="right")
            await page.wait_for_timeout(300)
            await page.mouse.click(*at(PMT), delay=250)
            await page.wait_for_timeout(300)
            check("ON is held with the right mouse button", await held() == [ON], str(await held()))
            await page.mouse.click(*at(ON), button="right")
        await calc.until("lite.waiting()")
        for _ in range(60):
            if (await glass(page) or "").endswith("5crEEn"):
                break
            await page.wait_for_timeout(100)
        check(f"ON held and PMT pressed opens the self-test ({how})", await glass(page) == "1 5crEEn", str(await glass(page)))
        if arguments.shots:
            await page.screenshot(path=arguments.shots / f"10b-selftest-{how}-{engine.name}.png")
        await calc.type("++")
        check(f"+ twice reaches the checksum ({how})", (await glass(page) or "").startswith("3 Ch"), str(await glass(page)))
        await calc.type("=")
        check(f"= shows the firmware version ({how})", await glass(page) == "167.167", str(await glass(page)))
        await calc.type("cc")
        check(f"C twice leaves it ({how})", await calc.text() in ("0.00", "0"), str(await calc.text()))
    # RPN mode (blue shift, ON, until the face changes) takes the face with the RPN legends; the next mode brings the first back
    async def next_mode():
        await page.mouse.click(*at(20), delay=100)
        await page.wait_for_timeout(300)
        await page.mouse.click(*at(35), delay=100)
        await calc.settled()
        await page.wait_for_timeout(700)
        return await page.evaluate("lite.face()")
    seen = [await page.evaluate("lite.face()")]
    check("it starts with the legends of Chain and Algebraic", seen[0] == "10b", str(seen))
    for _ in range(4):
        seen.append(await next_mode())
        if seen[-1] == "10b-rpn":
            break
    check("the blue shift and ON bring in RPN and its legends", seen[-1] == "10b-rpn", str(seen))
    if arguments.shots:
        await page.screenshot(path=arguments.shots / f"10b-rpn-{engine.name}.png")
    for _ in range(4):
        if seen[-1] != "10b-rpn":
            break
        seen.append(await next_mode())
    check("the next mode brings the first legends back", seen[-1] == "10b", str(seen))
    icons = await page.evaluate("""() => Promise.all([...document.querySelectorAll("link[rel=icon]")].map(link => new Promise(done => {
        const image = new Image(); image.onload = () => done(image.width); image.onerror = () => done(0); image.src = link.href; })))""")
    check("the page sets its icon: 16, 32 and 64 px", icons == [16, 32, 64], str(icons))
    check("no page error with the firmware", not calc.errors, str(calc.errors))
    # Reset, in Settings, loses nothing that was stored
    await page.keyboard.press("Escape")
    await calc.type("c360n")
    async def registers():
        await page.click("#memory-button")
        await page.wait_for_timeout(600)
        rows = dict(line.split("\t")[:2] for line in (await page.inner_text("#memory-panel")).splitlines() if "\t" in line)
        await page.click("#memory-close")
        return rows
    asked = []
    async def accept(dialog):
        asked.append(dialog.message)
        await dialog.accept()
    page.on("dialog", accept)
    async def reset():
        await page.click("#settings-link")
        await page.click("#restart")
        await page.wait_for_timeout(300)
        await calc.until("!document.getElementById('restart').disabled && lite.waiting()", 600)
        if await page.locator("#settings").is_visible():
            await page.keyboard.press("Escape")
        await page.wait_for_timeout(1500)
    stored = await registers()
    shown = await calc.text()
    await reset()
    check("Reset asks, saying that what is stored is kept", len(asked) == 1 and "is kept" in asked[0], str(asked))
    check("Reset at once keeps the memory and the display", stored.get("N") == "360" and await registers() == stored and await calc.text() == shown,
          str((shown, await calc.text(), await registers())))
    await calc.type("c24i")
    await page.wait_for_timeout(2500)
    stored = await registers()
    await reset()
    check("Reset a while after storing keeps it too", stored.get("I/YR") == "24" and await registers() == stored, str(await registers()))
    await calc.type("c5000p")
    stored = await registers()
    await reset()
    await page.reload()
    await page.wait_for_selector("#stage[data-running]", timeout=60000)
    await calc.until("lite.waiting()")
    check("a reload straight after Reset keeps what was stored", stored.get("PV") == "5000" and await registers() == stored, str((stored, await registers())))
    await browser.close()


STORE = """async ([mode, action, name, value]) => {
    const opened = await new Promise((done, failed) => {
        const request = indexedDB.open(`10b-lite:${location.pathname}`); request.onsuccess = () => done(request.result); request.onerror = () => failed(request.error);
    });
    try {
        return await new Promise((done, failed) => {
            const change = opened.transaction("state", mode), store = change.objectStore("state");
            const request = action === "change" ? store.get(name) : store[action](...(name === null ? [] : [name]));
            if (action === "change") request.onsuccess = () => store.put({ ...request.result, ...value }, name);
            change.oncomplete = () => done(action === "get" ? request.result && [request.result.build, request.result.saved, Array.from(request.result.state)] : request.result);
            change.onabort = () => failed(change.error);
        });
    } finally { opened.close(); }
}"""


async def other_version(calc, page, work, saved):
    """A calculator of another version of the page is not opened, stored or as a file, and the page says so."""
    async def reload():
        await page.reload()
        await page.wait_for_selector("#stage[data-running]", timeout=60000)
        await calc.until("lite.waiting()")
        await page.click("#face", position={"x": 2, "y": 2})
        await page.wait_for_timeout(1000)
    await calc.type("c")
    await calc.type("88")
    mark, line, state = saved.read_bytes().split(b"\n", 2)
    build = (await page.evaluate("lite.build")).encode()
    other = work / "other.10bstate"
    other.write_bytes(b"\n".join((mark, line.replace(build, b"0" * len(build)), state)))
    await page.click("#settings-link")
    await page.set_input_files("#state-file", other)
    await calc.until("document.getElementById('settings-status').textContent.includes('another version')")
    said = await page.inner_text("#settings-status")
    check("a state file of another version is refused", "saved by another version of this page" in said, repr(said))
    await page.keyboard.press("Escape")
    check("and the calculator on the page stays as it was", await calc.text() == "88", str(await calc.text()))
    await calc.until("!lite.unsaved()")
    await page.evaluate(STORE, ["readwrite", "change", "current", {"build": "0" * len(build)}])
    await reload()
    said = await page.inner_text("#status")
    check("a stored calculator of another version is not opened, and the page says so",
          await calc.text() != "88" and "saved by another version of this page. It is kept, and this one is not saved." in said,
          f"{await calc.text()} {said!r}")
    before = await page.evaluate(STORE, ["readonly", "get", "current", None])
    await calc.type("c5")
    await page.wait_for_timeout(3000)
    await reload()
    check("typing and a reload store nothing over it", await page.evaluate(STORE, ["readonly", "get", "current", None]) == before
          and before[0] == "0" * len(build))
    asked = []
    for yes in (False, True):
        page.once("dialog", lambda dialog: (asked.append(dialog.message), asyncio.ensure_future(dialog.accept() if yes else dialog.dismiss())))
        await page.click("#settings-link")
        async with page.expect_download() as download:
            await page.click("#reset")
        file = Path(await (await download.value).path()).read_bytes()
        check("New Calculator makes it a file first", file.split(b"\n", 1)[0] == mark and b"0" * len(build) in file.split(b"\n", 2)[1], repr(file[:120]))
        await page.wait_for_timeout(1500)
        if not yes:
            check("and says the file's name", (await download.value).suggested_filename in asked[0] and "undefined" not in asked[0], asked[0])
            check("Cancel keeps it here, too", "Cancel keeps it" in asked[0]
                  and await page.evaluate(STORE, ["readonly", "get", "current", None]) == before, str(asked))
            await page.keyboard.press("Escape")     # the settings are still open
    await calc.until("lite.waiting()")
    await calc.type("c5")
    await calc.until("!lite.unsaved()")
    await reload()
    check("the new one is saved and opens again", await calc.text() == "5"
          and "another version" not in await page.inner_text("#status"), str(await calc.text()))
    kept = await page.evaluate(STORE, ["readonly", "getAllKeys", None, None])
    check("nothing is kept beside it", set(kept) <= {"current", "rom"}, str(kept))     # rom: the chosen firmware
    await page.evaluate(STORE, ["readwrite", "change", "current", {"state": {}}])
    await reload()
    said = await page.inner_text("#status")
    before = await page.evaluate(STORE, ["readonly", "get", "current", None])
    await calc.type("c")
    await calc.type("77")
    await page.wait_for_timeout(3000)
    check("a damaged one is not opened either: the page says so and stores nothing over it",
          "could not be opened. It is kept, and this one is not saved." in said
          and await page.evaluate(STORE, ["readonly", "get", "current", None]) == before, repr(said))
    page.once("dialog", lambda dialog: asyncio.ensure_future(dialog.accept()))
    await page.click("#settings-link")
    await page.click("#reset")
    await page.wait_for_selector("#settings", state="hidden")     # the file first, then the question
    await calc.until("lite.waiting()")
    await calc.type("c")
    await calc.type("77")
    await calc.until("!lite.unsaved() && !lite.readOnly?.()")


async def speed_and_auto_off(engine, arguments):
    """The speed slider, and the five minutes before the calculator switches itself off, on a clock the test moves."""
    browser = await engine.launch()
    page = await browser.new_page(viewport={"width": 700, "height": 1100})
    errors = []
    page.on("pageerror", lambda error: errors.append(str(error)))
    await page.clock.install()
    await page.goto((ROOT / "build/10biiplus-nofw.html").as_uri())
    await page.wait_for_selector("#loader", state="visible")
    await page.set_input_files("#rom-file", arguments.rom)
    await page.wait_for_selector("#stage[data-running]", timeout=60000)
    await page.clock.run_for(4000)
    ev = page.evaluate
    shown = lambda: ev("document.getElementById('speed-value').textContent")
    check("the speed starts at the real calculator's 4 MHz", await ev("lite.speed()") == {"mhz": 4, "factor": 1}, str(await ev("lite.speed()")))
    check("and says so", "real calculator" in await shown(), await shown())

    async def rate():
        before = await ev("lite.time()")
        await page.clock.run_for(2000)
        return (await ev("lite.time()") - before) / 2
    real = await rate()
    check("at the real speed one second of the calculator takes a second", abs(real - 1) < .05, f"{real:.3f}")

    async def slide(*keys):
        await page.click("#settings-link")
        await page.focus("#speed")
        for key in keys:
            await page.keyboard.press(key)
        await page.keyboard.press("Escape")
        await page.clock.run_for(100)
    await slide("ArrowRight", "ArrowRight")
    fast = await rate()
    check("the slider two steps up runs four times as many instructions a second", abs(fast - 4) < .2 and (await ev("lite.speed()"))["mhz"] == 16, f"{fast:.3f} {await ev('lite.speed()')}")
    check("with its value shown", "16 MHz" in await shown(), await shown())
    await slide("ArrowLeft", "ArrowLeft", "ArrowLeft", "ArrowLeft")
    slow = await rate()
    check("two steps below the real speed it runs a quarter as many", abs(slow - .25) < .02 and (await ev("lite.speed()"))["mhz"] == 1, f"{slow:.3f}")
    # an ordinary press acts once at the highest speed too
    await slide(*["ArrowRight"] * 6)
    check("the highest speed is 16 times the real one", (await ev("lite.speed()"))["factor"] == 16, str(await ev("lite.speed()")))
    await page.click("#face", position={"x": 2, "y": 2})
    for ms in (40, 90, 150, 300):
        await page.keyboard.press("c")
        await page.clock.run_for(300)
        for digit in "12345678":
            await page.keyboard.press(digit)
            await page.clock.run_for(60)
        await page.clock.run_for(300)
        before = await glass(page)
        await page.keyboard.down("Backspace")
        await page.clock.run_for(ms)
        await page.keyboard.up("Backspace")
        await page.clock.run_for(500)
        after = await glass(page)
        check(f"there a backspace of {ms} ms takes back one digit", [re.sub(r"\D", "", text or "") for text in (before, after)] == ["12345678", "1234567"], f"{before} then {after}")
    await slide(*["ArrowLeft"] * 4)
    check("back at the real speed", abs(await rate() - 1) < .05)

    async def idle_until_off():
        """Seconds on the wall from a key press until the glass goes dark."""
        await page.click("#face", position={"x": 2, "y": 2})
        await page.keyboard.press("c")
        await page.clock.run_for(1500)
        await page.keyboard.press("5")
        await page.clock.run_for(1000)
        shown_now = await glass(page)
        waited = 0
        while waited < 400 and not await ev("lite.off()"):
            await page.clock.run_for(1000)
            waited += 1
        return shown_now, waited + 1
    typed, at_real = await idle_until_off()
    check("it shows what was typed, then switches itself off after about five minutes (User's Guide: five; the firmware's count is a little short)", typed and typed.startswith("5") and 288 <= at_real + 1 <= 306,
          f"{typed}: {at_real} s")
    await page.keyboard.press("Escape")
    await page.clock.run_for(2000)
    check("ON wakes it", not await ev("lite.off()"))
    await slide("ArrowRight", "ArrowRight")
    typed, at_fast = await idle_until_off()
    check("at 16 MHz the same five minutes pass four times as fast", (288 <= (at_real + 1) <= 306) and abs((at_fast + 1) * 4 - (at_real + 1)) < 12, f"{at_real + 1} s at 4 MHz, {at_fast + 1} s at 16 MHz")
    # the setting is kept
    await page.reload()
    await page.wait_for_selector("#stage[data-running]", timeout=60000)
    check("the speed is kept with the settings", (await ev("lite.speed()"))["mhz"] == 16 and "16 MHz" in await shown(), str(await ev("lite.speed()")))
    check("no page error at any speed or while it is off", not errors, str(errors))
    await browser.close()


async def main():
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("browsers", nargs="*", help="chromium, firefox (default: both)")
    parser.add_argument("--rom", type=Path, help="the firmware image, for the calculation tests")
    parser.add_argument("--shots", type=Path)
    arguments = parser.parse_args()
    firmware_fetch()
    face_file()
    glass_data()
    keyboard_map()
    async with async_playwright() as playwright:
        for engine in (getattr(playwright, name) for name in arguments.browsers or ("chromium", "firefox")):
            print(f"== {engine.name}", flush=True)
            with tempfile.TemporaryDirectory() as work:
                await page_without_rom(engine, arguments, Path(work))
                if arguments.rom:
                    await with_firmware(engine, arguments, Path(work))
                    await speed_and_auto_off(engine, arguments)
    if not failures and not arguments.rom:
        print("NOT TESTED: everything that needs the firmware (--rom)")
        sys.exit(77)
    print(f"{len(failures)} failed" if failures else "all passed")
    sys.exit(1 if failures else 0)


asyncio.run(main())
