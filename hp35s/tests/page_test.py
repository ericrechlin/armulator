#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-2.0-or-later
"""The HP 35s's page.

    python3 hp35s/tests/page_test.py [--firmware FILE] [--shots DIR]

Needs build/35s-nofw.html (python3 build.py 35s --no-firmware). Looks at the firmware reader, the face and the
computer keyboard's map, and the page in Chromium and Firefox as it is before it has the firmware. With --firmware
(the 256 KB image, a memory file or a 35s.sml) it then loads it and calculates, saves and restores, switches off and
on, and times the speed setting and the automatic switch-off on a clock the test moves.
"""
import argparse
import asyncio
import re
import sys
import tempfile
from pathlib import Path

from playwright.async_api import async_playwright

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "lite/tools"))
from drop import drop  # noqa: E402
sys.path.insert(0, str(ROOT / "hp35s/tools"))
import firmware  # noqa: E402
import gen_face_35s  # noqa: E402

failures = []


def check(name, good, detail=""):
    print(f"{'ok  ' if good else 'FAIL'}  {name}" + (f" — {detail}" if detail else ""), flush=True)
    if not good:
        failures.append(name)


def firmware_reader():
    rom = bytearray(firmware.ROM_BYTES)
    rom[100:106] = b"35S-OK"
    rom[0x3FFC:0x3FFE] = b"\x00\xc8"
    memory = bytes(0x3FC0) + bytes(rom)
    check("the 256 KB image is taken as it is", firmware.image(bytes(rom)) == bytes(rom))
    check("a simulator's memory file gives the image at its end", firmware.image(memory) == bytes(rom))
    for name, data in (("a file of another size", bytes(1000)), ("an image that is not the 35s's", bytes(firmware.ROM_BYTES)),
                       ("a compound file without the stream", firmware.OLE_SIGNATURE + bytes(600))):
        try:
            firmware.image(data)
            check(f"{name} is refused", False)
        except firmware.NotAnImage as error:
            check(f"{name} is refused", True, str(error))


def face_file():
    path = ROOT / "hp35s/faces/35s.face"
    text = path.read_text(encoding="utf-8")
    keys = [line.split() for line in text.splitlines() if line.startswith("key ")]
    check("the face has the 43 keys, numbered 0 to 42", sorted(int(k[1]) for k in keys) == list(range(43)))
    boxes = {int(k[1]): tuple(map(float, k[2:6])) for k in keys}
    touching = [(a, b) for a in boxes for b in boxes if a < b and
                boxes[a][0] < boxes[b][0] + boxes[b][2] and boxes[b][0] < boxes[a][0] + boxes[a][2] and
                boxes[a][1] < boxes[b][1] + boxes[b][3] and boxes[b][1] < boxes[a][1] + boxes[a][3]]
    # the four arrow keys are the petals of one round pad: their boxes meet at the corners
    touching = [(a, b) for a, b in touching if not (a >= 39 and b >= 39)]
    check("no two keys overlap (the arrow pad's petals aside)", not touching, str(touching[:3]))
    display = next(line.split() for line in text.splitlines() if line.startswith("display "))
    model = (ROOT / "hp35s/page/model.js").read_text(encoding="utf-8")
    width, height = (int(v) for v in re.search(r"WIDTH = (\d+) \* K, HEIGHT = (\d+) \* K", model).groups())
    ratio = float(display[3]) / float(display[4])
    check("the glass is the shape the page draws (the drawing's whole window, 388 by 132)", abs(ratio / (width / height) - 1) < .02, f"{ratio:.3f} against {width / height:.3f}")
    check("the face names no font but ours", set(re.findall(r'font \w+ "([^"]+)"', text)) <= {f"PrimeJost-{w}.ttf" for w in ("Regular", "Medium", "Bold")})
    check("hp35s/faces/35s.face is what tools/gen_face_35s.py writes", text == gen_face_35s.face())


def key_map():
    keys = (ROOT / "hp35s/page/keys.js").read_text(encoding="utf-8")
    matrix = re.search(r"const MATRIX = \[(.*?)\n\];", keys, re.S).group(1)
    pairs = re.findall(r"\[(\d+), (\d+)\]|\b(null)\b", matrix)
    places = [None if n else (int(a), int(b)) for a, b, n in pairs]
    check("the matrix lists 43 keys, C alone without a place", len(places) == 43 and places[34] is None and places.count(None) == 1, str(len(places)))
    check("no two keys share a place", len(set(p for p in places if p)) == 42)
    # the core's own table, column and row of each key, by its name
    table = {}
    for line in (ROOT / "hp35s/data/keys-35s.tsv").read_text(encoding="utf-8").splitlines():
        parts = line.split("\t")
        if len(parts) >= 3 and parts[0].isdigit() and parts[1].isdigit():
            table[(int(parts[0]), int(parts[1]))] = parts[2]
    check("every place is one the core's table has", all(p in table for p in places if p), str([p for p in places if p and p not in table]))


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

    async def type(self, *keys):
        for key in keys:
            await self.page.keyboard.press(key)
            await self.page.wait_for_timeout(30)
        await self.settled()

    async def lines(self):
        await self.settled()
        return [(await self.page.evaluate(f"lite.text({n})")) for n in (0, 1)]

    async def bottom(self):
        return (await self.lines())[1]


async def page_without_firmware(engine, arguments, work):
    browser = await engine.launch()
    page = await browser.new_page(viewport={"width": 700, "height": 1100})
    errors = []
    page.on("pageerror", lambda error: errors.append(str(error)))
    await page.goto((ROOT / "build/35s-nofw.html").as_uri())
    await page.wait_for_selector("#loader", state="visible")
    check("the tab says what it is", await page.title() == "HP 35s", await page.title())
    text = await page.inner_text("#loader")
    check("the page asks for the 35s firmware", "35s" in text and "262" not in text or "35s" in text, text)
    own = [text, (ROOT / "hp35s/build.py").read_text(encoding="utf-8"), (ROOT / "hp35s/page/model.html").read_text(encoding="utf-8")]
    check("and says nothing of permission", not any("permission" in t.lower() for t in own))
    wrong = work / "wrong.bin"
    wrong.write_bytes(bytes(1000))
    await page.set_input_files("#rom-file", wrong)
    await page.wait_for_timeout(300)
    said = await page.inner_text("#loader-status")
    check("a file of the wrong size is refused", "262,144" in said, said)
    wrong.write_bytes(bytes(0x40000))
    await page.set_input_files("#rom-file", wrong)
    await page.wait_for_timeout(300)
    check("an image of the right size that is not the 35s's is refused", "not an HP 35s" in await page.inner_text("#loader-status"),
          await page.inner_text("#loader-status"))
    keys = await page.evaluate("lite.keys()")
    check("the page has the face's 43 keys", sorted(k["code"] for k in keys) == list(range(43)), str(len(keys)))
    box = await page.locator("#face").bounding_box()
    check("the face is in the window and tall", box["height"] > box["width"] * 1.6, str(box))
    await page.click("#keyboard")
    check("Keyboard labels marks the keys", await page.locator(".mapped-key").count() > 36, str(await page.locator(".mapped-key").count()))
    icons = await page.evaluate("""() => Promise.all([...document.querySelectorAll("link[rel=icon]")].map(link => new Promise(done => {
        const image = new Image(); image.onload = () => done(image.width); image.onerror = () => done(0); image.src = link.href; })))""")
    check("the page sets its icon: 16, 32 and 64 px", icons == [16, 32, 64], str(icons))
    check("no page error", not errors, str(errors))
    await browser.close()


async def open_page(engine, arguments, clock=False):
    browser = await engine.launch()
    page = await browser.new_page(viewport={"width": 700, "height": 1100})
    if clock:
        await page.clock.install()
    calc = Calculator(page)
    await page.goto((ROOT / "build/35s-nofw.html").as_uri())
    await page.wait_for_selector("#loader", state="visible")
    await page.set_input_files("#rom-file", arguments.firmware)
    await page.wait_for_selector("#stage[data-running]", timeout=90000)
    return browser, page, calc


async def with_firmware(engine, arguments, work):
    browser, page, calc = await open_page(engine, arguments)
    await page.click("#face", position={"x": 2, "y": 2})
    check("a new calculator shows MEMORY CLEAR", await calc.until("lite.waiting()") and await calc.lines() == ["", "MEMORY CLEAR"], str(await calc.lines()))
    await page.wait_for_timeout(2000)
    check("and waits there for a key", await calc.lines() == ["", "MEMORY CLEAR"], str(await calc.lines()))
    await page.reload()
    await page.wait_for_selector("#stage[data-running]", timeout=90000)
    check("also when it is loaded again", await calc.until("lite.waiting()") and await calc.lines() == ["", "MEMORY CLEAR"], str(await calc.lines()))
    await page.locator("#face").focus()
    await calc.type("Escape")
    check("C then shows 0", (await calc.bottom() or "").replace(" ", "").startswith("0"), str(await calc.lines()))
    await calc.type("3", "Enter", "4", "+")
    check("3 ENTER 4 + gives 7", (await calc.bottom() or "").replace(" ", "").startswith("7"), str(await calc.lines()))
    if arguments.shots:
        await page.screenshot(path=arguments.shots / f"35s-sum-{engine.name}.png")
    # Stack and registers: the numbers entered are in the stack; the settings, variables and flags are listed
    await page.click("#memory-button")
    await page.wait_for_timeout(700)
    panel = await page.inner_text("#memory-panel")
    check("Stack and registers lists the stack, state, variables, statistics and flags",
          all(word in panel for word in ("Stack", "Last x", "State", "Mode", "Angle", "Base", "Variables", "Statistics", "Σx²", "Flags")), panel[:300])
    section, rows = "", {}
    for line in panel.splitlines():           # a heading, then its rows; the variables' X and T are not the stack's
        if "\t" in line:
            rows.setdefault(section + "/" + line.split("\t")[0], line.split("\t")[1])
        elif line.strip():
            section = line.strip()
    rows.update({k.split("/")[1]: v for k, v in rows.items() if k.split("/")[0] in ("Stack", "State")})
    check("X is the 7 that 3 ENTER 4 + made, and Last x the 4", (rows.get("X"), rows.get("Last x")) == ("7", "4"), str({k: rows.get(k) for k in ("X", "Y", "Z", "T", "Last x")}))
    check("RPN, degrees, decimal", (rows.get("Mode"), rows.get("Angle"), rows.get("Base")) == ("RPN", "Degrees", "DEC"), str((rows.get("Mode"), rows.get("Angle"), rows.get("Base"))))
    check("and the display format is shown (FIX 4 at the start)", rows.get("Display") == "FIX 4", str(rows.get("Display")))
    check("26 variables A to Z", all(f"Variables/{letter}" in rows for letter in "ABCDEFGHIJKLMNOPQRSTUVWXYZ"))
    if arguments.shots:
        await page.screenshot(path=arguments.shots / f"35s-memory-{engine.name}.png")
    await page.click("#memory-close")
    await calc.until("document.activeElement.id === 'face'")
    # the annunciators and the radix point the core reports are drawn: RPN above the first line, a point after the 7
    lit = await page.evaluate("lite.annunciators()")
    check("the core reports the RPN annunciator (3) lit", 3 in lit, str(lit))
    check("and the point after the 7 (lower line, cell 0)", "1,0" in await page.evaluate("lite.radix()"), str(await page.evaluate("lite.radix()")))
    async def ink(x0, y0, x1, y1):
        """Dark pixels of the glass picture in a rectangle given in the dimension drawing's pixels (the glass is 388 by 132 from 72, 116)."""
        return await page.evaluate("""async ([x0, y0, x1, y1]) => {
            const image = new Image(); image.src = lite.screen(); await image.decode();
            const canvas = document.createElement("canvas"); canvas.width = image.width; canvas.height = image.height;
            const c = canvas.getContext("2d"); c.drawImage(image, 0, 0);
            const k = image.width / 388;
            const data = c.getImageData(Math.floor((x0 - 72) * k), Math.floor((y0 - 116) * k), Math.ceil((x1 - x0) * k), Math.ceil((y1 - y0) * k)).data;
            let dark = 0;
            for (let i = 0; i < data.length; i += 4) if (data[i] < 40) dark++;
            return dark;
        }""", [x0, y0, x1, y1])
    check("RPN is drawn in the strip above the first line", await ink(150, 123, 171, 137) > 40, str(await ink(150, 123, 171, 137)))
    check("and the point is drawn at the bottom right of the 7", await ink(108, 231, 113, 238) > 20, str(await ink(108, 231, 113, 238)))
    check("with nothing else in the gap above it", await ink(108, 206, 114, 226) == 0, str(await ink(108, 206, 114, 226)))
    await page.evaluate("lite.glass('0'.repeat(980), [])")
    await page.wait_for_timeout(100)
    check("without them the strip and the point are empty", await ink(72, 116, 460, 143) == 0 and await ink(108, 231, 113, 238) == 0)
    # every annunciator the core names, alone: ink in its own place and nowhere else of the strip and the rows between the lines
    places = {0: (75, 123, 95, 136), 1: (101, 123, 121, 136), 2: (125, 123, 147, 137), 3: (149, 123, 172, 137), 4: (174, 123, 198, 140),
              5: (201, 123, 209, 137), 6: (209, 123, 231, 137), 7: (232, 123, 239, 137), 8: (240, 123, 247, 137), 9: (248, 123, 255, 137),
              10: (256, 123, 263, 137), 11: (264, 123, 271, 137), 12: (273, 123, 294, 137), 13: (296, 123, 327, 137), 14: (330, 123, 352, 137),
              15: (353, 123, 376, 137), 16: (379, 123, 399, 137), 17: (399, 123, 422, 140), 18: (422, 123, 437, 136), 19: (439, 123, 455, 136),
              20: (75, 145, 90, 157), 21: (76, 188, 86, 196), 22: (444, 188, 454, 196), 23: (445, 146, 452, 156), 24: (445, 146, 452, 156),
              25: (445, 163, 452, 173), 26: (445, 163, 452, 173)}
    empty = "'0'.repeat(980)"
    whole = (0, 0, 84, 4)
    pictures = {}
    for n, (x0, y0, x1, y1) in places.items():
        await page.evaluate(f"lite.glass({empty}, [{n}])")
        await page.wait_for_timeout(60)
        inside = await ink(x0, y0, x1, y1)
        everything = await ink(72, 116, 460, 246)
        check(f"annunciator {n} draws in its own place and only there", inside > 8 and everything == inside, f"{inside} of {everything}")
        pictures[n] = await page.evaluate("lite.screen()")
    # the words as a photograph of the calculator has them: broad letters about 11.5 high, and G against RAD, reading GRAD
    async def shape(lit):
        """the lit words' ink: its left, width and height, and the widest clear gap inside it (all in the picture's units)"""
        await page.evaluate(f"lite.glass({empty}, {lit})")
        await page.wait_for_timeout(60)
        return await page.evaluate("""async () => {
            const image = new Image(); image.src = lite.screen(); await image.decode();
            const canvas = document.createElement("canvas"); canvas.width = image.width; canvas.height = image.height;
            const c = canvas.getContext("2d"); c.drawImage(image, 0, 0);
            const k = image.width / 388, w = image.width, h = Math.round(21 * k);
            const data = c.getImageData(0, Math.round(5 * k), w, h).data;
            const columns = [], rows = [];
            for (let y = 0; y < h; y++) for (let x = 0; x < w; x++) if (data[(y * w + x) * 4] < 90) { columns[x] = 1; rows[y] = 1; }
            const xs = Object.keys(columns).map(Number), ys = Object.keys(rows).map(Number);
            let gap = 0;
            for (let i = 1; i < xs.length; i++) gap = Math.max(gap, xs[i] - xs[i - 1] - 1);
            return { left: 72 + xs[0] / k, width: (xs[xs.length - 1] - xs[0] + 1) / k, height: (Math.max(...ys) - Math.min(...ys) + 1) / k, gap: gap / k };
        }""")
    grad, rad, g = await shape([5, 6]), await shape([6]), await shape([5])
    check("G stands directly beside RAD: with both lit they read GRAD", grad["gap"] <= 2.2 and grad["width"] < rad["width"] + g["width"] + 2.5,
          f"widest gap {grad['gap']:.1f}, {grad['width']:.1f} wide against {g['width']:.1f} and {rad['width']:.1f}")
    check("the annunciators' capitals are about 11.5 high, not tall and narrow", 10.5 <= rad["height"] <= 12.5 and rad["width"] >= 18.5,
          f"RAD {rad['width']:.1f} by {rad['height']:.1f}")
    # the shift marks are the 32SII's: a dark box with a light arrow, the right one the left one's mirror image
    async def box_pixels(n, x0):
        await page.evaluate(f"lite.glass({empty}, [{n}])")
        await page.wait_for_timeout(60)
        return await page.evaluate("""async ([x0]) => {
            const image = new Image(); image.src = lite.screen(); await image.decode();
            const canvas = document.createElement("canvas"); canvas.width = image.width; canvas.height = image.height;
            const c = canvas.getContext("2d"); c.drawImage(image, 0, 0);
            const k = image.width / 388, w = Math.round(20 * k), h = Math.round(13 * k);
            const data = c.getImageData(Math.round((x0 - 72) * k), Math.round((123 - 116) * k), w, h).data;
            const rows = [];
            for (let y = 0; y < h; y++) rows.push(Array.from({ length: w }, (_, x) => data[(y * w + x) * 4] < 40 ? 1 : 0));
            return rows;
        }""", [x0])
    left, right = await box_pixels(0, 75), await box_pixels(1, 101)
    flat = lambda rows: [v for row in rows for v in row]
    dark = sum(flat(left)) / len(flat(left))
    check("the left shift is a dark box with the arrow cut out of it", .5 < dark < .85, f"{dark:.2f} dark")
    mirrored = [row[::-1] for row in left]
    differ = sum(a != b for a, b in zip(flat(mirrored), flat(right))) / len(flat(right))
    check("and the right shift is its mirror image", differ < .04, f"{differ:.3f} differ")
    if arguments.shots:
        await page.evaluate(f"lite.glass({empty}, [0, 1])")
        await page.wait_for_timeout(100)
        await page.screenshot(path=arguments.shots / f"35s-shifts-{engine.name}.png", clip={"x": 60, "y": 150, "width": 300, "height": 60})
    # the frame's shadow on the glass, as in the photograph: deep along the top edge, gone by about a fifth of the height,
    # and a lighter one at the left; the empty glass is shown so that only the paper is looked at
    await page.evaluate(f"lite.glass({empty}, [])")
    await page.wait_for_timeout(100)
    light = await page.evaluate("""async () => {
        const image = new Image(); image.src = lite.screen(); await image.decode();
        const canvas = document.createElement("canvas"); canvas.width = image.width; canvas.height = image.height;
        const c = canvas.getContext("2d"); c.drawImage(image, 0, 0);
        const at = (fx, fy) => c.getImageData(Math.round(fx * (image.width - 1)), Math.round(fy * (image.height - 1)), 1, 1).data[0];
        return { top: at(.5, .004), faded: at(.5, .25), nearly: at(.5, .14), middle: at(.5, .5), left: at(.004, .5), inside: at(.12, .5) };
    }""")
    check("the glass is shadowed along its top edge (about .57 of the paper's light)", .5 < light["top"] / light["middle"] < .64, str(light))
    check("the shadow is gone by 14 % of the height (half as far as it was)", light["nearly"] / light["middle"] > .97 and light["faded"] / light["middle"] > .97, str(light))
    check("and a lighter one lies along the left edge", .68 < light["left"] / light["inside"] < .82, str(light))
    # Eric: empty glass above the annunciator row, a quarter of the row's height at least, about half
    await page.evaluate("lite.glass('0'.repeat(980), [...Array(30).keys()], [], [])")
    await page.wait_for_timeout(100)
    check("with every annunciator lit, the 7 units above the row (more than a quarter of its 13) are empty", await ink(72, 116, 460, 122) == 0 and await ink(72, 123, 460, 137) > 500,
          f"{await ink(72, 116, 460, 122)} above, {await ink(72, 123, 460, 137)} in the row")
    # LCD ink only darkens: with everything lit, no pixel of the picture is lighter than the same pixel of the empty glass
    await page.evaluate("lite.glass('0'.repeat(980), [], [], [])")
    await page.wait_for_timeout(100)
    pale = await page.evaluate("""async () => {
        const read = async () => { const image = new Image(); image.src = lite.screen(); await image.decode();
            const canvas = document.createElement("canvas"); canvas.width = image.width; canvas.height = image.height;
            const c = canvas.getContext("2d"); c.drawImage(image, 0, 0); return c.getImageData(0, 0, image.width, image.height).data; };
        const empty = await read();
        lite.glass('1'.repeat(980), [...Array(30).keys()], [...Array(28).keys()], [...Array(28).keys()]);
        await new Promise(r => setTimeout(r, 100));
        const full = await read();
        let lighter = 0;
        for (let i = 0; i < empty.length; i += 4) if (full[i] > empty[i] + 1 || full[i + 1] > empty[i + 1] + 1) lighter++;
        return lighter;
    }""")
    check("with every dot and annunciator lit, no pixel is lighter than the empty glass", pale == 0, f"{pale} lighter pixels")
    # the four corners of the glass are rounded alike
    radii = await page.evaluate("""() => { const s = getComputedStyle(document.getElementById('lcd')), w = document.getElementById('lcd').getBoundingClientRect().width;
        return { r: [s.borderTopLeftRadius, s.borderTopRightRadius, s.borderBottomRightRadius, s.borderBottomLeftRadius].map(parseFloat), w }; }""")
    check("the glass has the same rounded corner on all four sides, 6 of 388 units", len(set(radii["r"])) == 1 and abs(radii["r"][0] - 6 * radii["w"] / 388) < .5, str(radii))
    check("and the ones that are different things look different", len({pictures[n] for n in (0, 1, 2, 3, 4, 5, 6, 12, 13, 14, 15, 16, 17, 18, 19, 20, 21, 22, 23, 25)}) == 20)
    await page.evaluate("lite.glass('1'.repeat(980), [...Array(30).keys()], [...Array(28).keys()], [...Array(28).keys()])")
    await page.wait_for_timeout(100)
    if arguments.shots:
        await page.screenshot(path=arguments.shots / f"35s-annunciators-{engine.name}.png", clip={"x": 60, "y": 150, "width": 560, "height": 190})
    await page.evaluate("lite.glass(null, [])")
    await calc.settled()
    dots = await page.evaluate("lite.dots()")
    check("the glass has 14 rows of 70 dots", len(dots) == 14 and all(len(r) == 70 for r in dots), str([len(r) for r in dots][:3]))
    check("and the dots of the seven are lit", sum(r.count("1") for r in dots) > 5)
    await calc.type("Backspace")
    await calc.type("1", "2")
    check("keys typed on the keyboard enter digits", (await calc.bottom() or "").startswith("12"), str(await calc.lines()))
    # the glass: all dots and all annunciators, then the real glass back
    await page.evaluate("lite.glass('1'.repeat(980), [...Array(30).keys()], [...Array(28).keys()], [...Array(28).keys()])")
    await page.wait_for_timeout(200)
    if arguments.shots:
        await page.screenshot(path=arguments.shots / f"35s-glass-all-{engine.name}.png", clip={"x": 20, "y": 80, "width": 660, "height": 200})
    await page.evaluate("lite.glass(null, [])")
    await calc.settled()
    check("the real glass comes back", (await calc.bottom() or "").startswith("12"), str(await calc.lines()))
    # the calculator is kept between visits, and a state file keeps it too
    await calc.until("!lite.unsaved()")
    await page.reload()
    await page.wait_for_selector("#stage[data-running]", timeout=90000)
    await page.click("#face", position={"x": 2, "y": 2})
    await calc.settled()
    check("a reload keeps what was typed", (await calc.bottom() or "").startswith("12"), str(await calc.lines()))
    await page.click("#settings-link")
    async with page.expect_download() as download:
        await page.click("#state-save")
    saved = work / "saved.35sstate"
    await (await download.value).save_as(saved)
    check("the state file has its header", saved.read_bytes().startswith(b"HP35SSTATE1\n"))
    await page.keyboard.press("Escape")
    await calc.until("document.activeElement.id === 'face'")
    await calc.type("Backspace", "Backspace", "9")
    check("typing goes on", (await calc.bottom() or "").startswith("9"), str(await calc.lines()))
    await page.click("#settings-link")
    page.once("dialog", lambda dialog: asyncio.ensure_future(dialog.accept()))   # it asks before it replaces the calculator
    await page.set_input_files("#state-file", saved)
    await page.wait_for_selector("#settings", state="hidden")
    await calc.until("document.activeElement.id === 'face'")
    await calc.settled()
    check("a saved state opens", (await calc.bottom() or "").startswith("12"), str(await calc.lines()))
    # The same file dropped on the page: opened after a yes.
    await calc.type("Backspace", "9")
    before = (await calc.bottom() or "").rstrip("_")   # the cursor blinks
    asked = await drop(page, saved, False)
    check("a dropped state file asks first, and a no changes nothing", len(asked) == 1 and "replaces" in asked[0]
          and (await calc.bottom() or "").rstrip("_") == before, f"{asked} {before} {await calc.bottom()}")
    asked = await drop(page, saved, True)
    check("after a yes it opens", len(asked) == 1 and (await calc.bottom() or "").startswith("12"), f"{asked} {await calc.bottom()} {await page.inner_text('#status')}")
    # the letters press the key that carries them in blue (S is the 8 key, R the 7 key, Z the 3 key), Tab the right shift, backtick the left
    await calc.type("s", "r", "z")
    check("the letters S R Z press the keys 8 7 3", (await calc.bottom() or "").rstrip("_").endswith("873"), str(await calc.lines()))
    held35 = lambda: page.evaluate("lite.held().sort((a, b) => a - b)")
    await page.keyboard.down("Tab"); await page.keyboard.down("Backquote")
    check("Tab is the right (blue) shift and backtick the left (yellow)", await held35() == [24, 29], str(await held35()))
    await page.keyboard.up("Tab"); await page.keyboard.up("Backquote")
    await calc.type("Backspace", "Backspace", "Backspace")
    # OFF is yellow then C; C wakes it, with the entry kept
    await page.keyboard.press("Backquote")
    await page.keyboard.press("Escape")
    check("yellow, C switches it off", await calc.until("lite.off()", 200))
    check("the glass is dark", await page.evaluate("lite.dots().join('').indexOf('1')") == -1)
    off_light = await page.evaluate("""async () => {
        const image = new Image(); image.src = lite.screen(); await image.decode();
        const canvas = document.createElement("canvas"); canvas.width = image.width; canvas.height = image.height;
        const c = canvas.getContext("2d"); c.drawImage(image, 0, 0);
        const at = (fx, fy) => c.getImageData(Math.round(fx * (image.width - 1)), Math.round(fy * (image.height - 1)), 1, 1).data[0];
        return { top: at(.5, .004), middle: at(.5, .5), left: at(.004, .5), inside: at(.12, .5) };
    }""")
    check("with the calculator off the frame's shadow still lies on the glass", .5 < off_light["top"] / off_light["middle"] < .64 and .68 < off_light["left"] / off_light["inside"] < .82, str(off_light))
    check("and the page says so", "off" in await page.inner_text("#status"), await page.inner_text("#status"))
    await calc.until("!lite.unsaved()")
    await page.reload()
    await page.wait_for_selector("#stage[data-running]", timeout=90000)
    await page.click("#face", position={"x": 2, "y": 2})
    check("a reload leaves it off", await calc.until("lite.off()", 200))
    await page.keyboard.press("Escape")
    check("C switches it on again", await calc.until("!lite.off()", 200))
    await calc.settled()
    check("with what it held", (await calc.bottom() or "").startswith("12"), str(await calc.lines()))
    # the symbols: ; is Sigma+, [ is RCL, \\ is 1/x, and the pairs press a shift and then the key
    await page.evaluate("window.seen = []; setInterval(() => { const h = JSON.stringify(lite.held()); if (h !== '[]' && seen[seen.length - 1] !== h) seen.push(h); }, 5)")
    async def after(*keys):
        await page.keyboard.press("Escape")
        await calc.settled()
        await calc.type(*keys)
        return (await calc.bottom() or "").rstrip("_ ")
    got = await after("[")
    check("[ is RCL", got == "RCL", got)
    got = await after("]")
    check("] is blue shift RCL, which is STO", got == "STO", got)
    got = await after("1", ",")
    check("the comma key is yellow shift 0, a comma", got.endswith(",") , got)
    got = await after("3", "!")
    check("! is blue shift Sigma+, the factorial: 3! = 6", got.startswith("6"), got)
    await page.keyboard.press("Escape")
    got = await after("3", ";")
    check("; is Sigma+: one entry in the statistics", got.startswith("1"), got)
    await page.keyboard.press("Escape")
    await calc.settled()
    for char, key in (("=", 15), ("\\", 13)):
        await page.keyboard.down(char)
        await page.wait_for_timeout(200)
        pressed = await page.evaluate("lite.held()")
        await page.keyboard.up(char)
        check(f"{char} ends on the key {key}", pressed == [key], str(pressed))
    await calc.type("Escape")
    # keys clicked on the face
    keys = {key["code"]: key for key in await page.evaluate("lite.keys()")}
    box = await page.locator("#face").bounding_box()
    scale = box["width"] / await page.evaluate("document.getElementById('face').width")
    at = lambda code: (box["x"] + (keys[code]["x"] + keys[code]["w"] / 2) * scale,
                       box["y"] + (keys[code]["y"] + keys[code]["h"] / 2) * scale)
    await calc.type("Escape")
    for code in (20, 14, 21, 38):           # 7 ENTER 8 +: the face's own codes, with the mouse
        await page.mouse.click(*at(code), delay=150)
        await page.wait_for_timeout(250)
    await calc.settled()
    check("keys clicked on the face calculate", (await calc.bottom() or "").replace(" ", "").startswith("150000"), str(await calc.lines()))
    held = lambda: page.evaluate("lite.held().sort((a, b) => a - b)")
    await page.mouse.click(*at(25), button="right")
    check("a right click holds a key", await held() == [25], str(await held()))
    await page.mouse.click(*at(25), button="right")
    check("and another lets it go", await held() == [], str(await held()))
    # complex numbers: 3 i 4 ENTER is 3+4i; stored in A, inverted (Last x keeps it), then shown in polar form
    await calc.type("Escape", "3", "g", "4", "Enter", "]", "a")
    await page.click("#memory-button") if await page.locator("#memory-panel").is_hidden() else None
    async def rows():
        await page.wait_for_timeout(700)
        section, found = "", {}
        for line in (await page.inner_text("#memory-panel")).splitlines():
            if "\t" in line:
                found.setdefault(section + "/" + line.split("\t")[0], line.split("\t")[1])
            elif line.strip():
                section = line.strip()
        return found
    found = await rows()
    check("a complex number shows in the stack as the calculator shows it", found.get("Stack/X") == "3+4i", str({k: v for k, v in found.items() if k.startswith("Stack")}))
    check("and in the variable it was stored in", found.get("Variables/A") == "3+4i", str(found.get("Variables/A")))
    check("the setting says rectangular", found.get("State/Complex") == "Rectangular", str(found.get("State/Complex")))
    await calc.type("\\")
    found = await rows()
    check("1/x of it is 0.12-0.16i and Last x keeps 3+4i", (found.get("Stack/X"), found.get("Stack/Last x")) == ("0.12-0.16i", "3+4i"), str((found.get("Stack/X"), found.get("Stack/Last x"))))
    await calc.type("Backquote", "ArrowLeft", "ArrowDown", "ArrowDown", "ArrowDown", "ArrowDown", "ArrowRight", "Enter")
    found = await rows()
    check("in polar form the values read radius, an angle sign and the angle", found.get("State/Complex") == "Polar" and "\u2220" in (found.get("Stack/X") or "") and "\u2220" in (found.get("Variables/A") or ""), str((found.get("State/Complex"), found.get("Stack/X"), found.get("Variables/A"))))
    # Reset, in Settings, loses nothing that was stored: the stack, the variables and the programs
    asked = []
    async def accept(dialog):
        asked.append(dialog.message)
        await dialog.accept()
    page.on("dialog", accept)

    async def reset():
        await page.click("#settings-link")
        await page.click("#restart")
        await page.wait_for_timeout(300)
        await calc.until("!document.getElementById('restart').disabled && !lite.booting()", 600)
        if await page.locator("#settings").is_visible():
            await page.keyboard.press("Escape")
        await calc.until("document.activeElement.id === 'face'")
        await calc.settled()

    async def recall():
        await calc.type("Escape", "[", "a")
        return await calc.bottom()

    await calc.type("Escape", "7", "Enter", "8", "]", "a")
    before = await calc.lines()
    await reset()
    check("Reset asks, saying that what is stored is kept", len(asked) == 1 and "is kept" in asked[0], str(asked))
    check("Reset at once keeps X and the stack", await calc.lines() == before, str((before, await calc.lines())))
    check("and the variable (A is 8)", (await recall() or "").startswith("8"), str(await calc.lines()))
    await calc.type("Escape", "6", "]", "a")
    await page.wait_for_timeout(2500)
    before = await calc.lines()
    await reset()
    check("Reset a while after storing keeps it too", await calc.lines() == before and (await recall() or "").startswith("6"),
          str((before, await calc.lines())))
    # a program that never ends: PRGM, LBL A, GTO A001, leave PRGM, XEQ A
    await calc.type("Escape", "Tab", "a", "Tab", "c", "a", "b", "a", "0", "0", "1", "Tab", "a")
    await calc.type("c", "a")
    await page.keyboard.press("Enter")
    await page.wait_for_timeout(2000)
    async def typed():   # what a digit does: nothing while a program runs
        await page.keyboard.press("5")
        await page.wait_for_timeout(1500)
        return str(await page.evaluate("lite.text(1)"))
    running = await typed()
    await reset()
    stopped = await typed()
    check("Reset stops a program that never ends", not running.startswith("5") and stopped.startswith("5")
          and (await recall() or "").startswith("6"), f"{running!r} then {stopped!r}, A {await calc.lines()}")
    await calc.type("Escape", "4", "2", "]", "a")
    await reset()
    await page.reload()
    await page.wait_for_selector("#stage[data-running]", timeout=90000)
    await page.click("#face", position={"x": 2, "y": 2})
    await calc.settled()
    check("a reload straight after Reset keeps what was stored", (await recall() or "").startswith("42"), str(await calc.lines()))
    page.remove_listener("dialog", accept)
    check("no page error with the firmware", not calc.errors, str(calc.errors))
    await browser.close()


async def speed_and_auto_off(engine, arguments):
    """The speed slider, and the minutes before the calculator switches itself off, on a clock the test moves."""
    browser, page, calc = await open_page(engine, arguments, clock=True)
    await page.clock.run_for(4000)
    ev = page.evaluate
    shown = lambda: ev("document.getElementById('speed-value').textContent")
    check("the speed starts at the real calculator's clock", (await ev("lite.speed()"))["factor"] == 1, str(await ev("lite.speed()")))
    check("and says so", "real calculator" in await shown(), await shown())

    async def rate():
        before = await ev("lite.time()")
        await page.clock.run_for(2000)
        return (await ev("lite.time()") - before) / 2
    real = await rate()
    check("at the real speed one second of the calculator takes a second", abs(real - 1) < .08, f"{real:.3f}")
    # a held backspace at the real speed: it deletes one character at once, repeats after about half a second, then a few a second
    await page.click("#face", position={"x": 2, "y": 2})
    for digit in "123456789012":
        await page.keyboard.press(digit)
        await page.clock.run_for(150)
    await page.clock.run_for(1000)
    async def count():
        return sum(c.isdigit() for c in await ev("lite.text(1)"))
    start = await count()
    await page.keyboard.down("Backspace")
    gone = []
    for ms in range(0, 1000, 100):
        await page.clock.run_for(100)
        gone.append(start - await count())
    await page.keyboard.up("Backspace")
    await page.clock.run_for(500)
    check("holding backspace for a second at the real speed deletes 3 to 6 characters (one at once, nothing more for about 0.4 s, then the firmware's repeat)", 3 <= gone[-1] <= 6 and gone[1] == 1 and gone[0] == 1, str(gone))
    await page.keyboard.press("Escape")
    await page.clock.run_for(1000)

    async def slide(*keys):
        await page.click("#settings-link")
        await page.focus("#speed")
        for key in keys:
            await page.keyboard.press(key)
        await page.keyboard.press("Escape")
        await page.clock.run_for(100)
    await slide("ArrowRight", "ArrowRight")
    fast = await rate()
    check("the slider two steps up runs four times as many instructions a second", abs(fast - 4) < .2 and (await ev("lite.speed()"))["factor"] == 4, f"{fast:.3f} {await ev('lite.speed()')}")
    check("with its value shown", f"{(await ev('lite.speed()'))['mhz']:g} MHz" in await shown(), await shown())
    await slide("ArrowLeft", "ArrowLeft", "ArrowLeft", "ArrowLeft")
    slow = await rate()
    check("two steps below the real speed it runs a quarter as many", abs(slow - .25) < .02 and (await ev("lite.speed()"))["factor"] == .25, f"{slow:.3f}")
    # still at a quarter of the speed, typing is prompt: four digits typed 40 ms apart show within 200 ms of the last
    await page.click("#face", position={"x": 2, "y": 2})
    await page.keyboard.press("Backspace")
    await page.clock.run_for(3000)
    for digit in "1234":
        await page.keyboard.press(digit)
        await page.clock.run_for(40)
    shown_at = None
    for ms in range(0, 4000, 50):
        if (await ev("lite.text(1)")).replace(",", "").replace("_", "").strip().endswith("1234"):
            shown_at = ms
            break
        await page.clock.run_for(50)
    check("at a quarter of the speed four digits typed 40 ms apart all show within 200 ms of the last key (a held, spaced key made it 800 ms)", shown_at is not None and shown_at <= 200, f"{shown_at} ms, {await ev('lite.text(1)')}")
    await slide("ArrowRight", "ArrowRight")
    check("back at the real speed", abs(await rate() - 1) < .05)
    # at 16 times the speed, ten minutes take 40 s
    await slide("ArrowRight", "ArrowRight", "ArrowRight", "ArrowRight")
    check("at the top the factor is 16", (await ev("lite.speed()"))["factor"] == 16, str(await ev("lite.speed()")))
    await page.click("#face", position={"x": 2, "y": 2})
    # an ordinary press acts once there too, and a held key repeats as at the real speed
    for ms, least, most in ((40, 1, 1), (90, 1, 1), (150, 1, 1), (250, 1, 1), (1000, 3, 6)):
        await page.keyboard.press("Escape")
        await page.clock.run_for(500)
        for digit in "123456789012":
            await page.keyboard.press(digit)
            await page.clock.run_for(40)
        await page.clock.run_for(300)
        start = await count()
        await page.keyboard.down("Backspace")
        await page.clock.run_for(ms)
        await page.keyboard.up("Backspace")
        await page.clock.run_for(500)
        taken = start - await count()
        check(f"at 16 times the speed a backspace of {ms} ms takes back " + (f"{least} to {most} digits" if most > 1 else "one digit"), start == 12 and least <= taken <= most, f"{taken} of {start}")
    await page.keyboard.press("Escape")
    await page.clock.run_for(500)
    await page.keyboard.press("5")
    await page.clock.run_for(1500)
    waited = 0
    while waited < 200 and not await ev("lite.off()"):
        await page.clock.run_for(1000)
        waited += 1
    check("it switches itself off after about ten minutes of the calculator's time (at 16 times: 38 to 44 s)", 34 <= waited + 2 <= 46, f"{waited + 2} s")
    await page.keyboard.press("Escape")
    await page.clock.run_for(3000)
    check("C wakes it", not await ev("lite.off()"))
    await page.reload()
    await page.wait_for_selector("#stage[data-running]", timeout=90000)
    check("the speed is kept with the settings", (await ev("lite.speed()"))["factor"] == 16, str(await ev("lite.speed()")))
    await browser.close()


async def typing_speed(engine, arguments):
    """Typing is not held back, and a held backspace repeats (the firmware repeats it), on a clock the test moves."""
    browser, page, calc = await open_page(engine, arguments, clock=True)
    ev = page.evaluate
    # an installed clock still runs with the wall's, so that how long the machine takes to draw would count as the
    # calculator's time: stop it, and only run_for moves it
    await page.clock.pause_at(await ev("Date.now()") + 1000)
    await page.clock.run_for(4000)
    await page.click("#face", position={"x": 2, "y": 2})
    await page.clock.run_for(3000)
    digits = lambda: ev("(lite.text(1) || '').replace(/[^0-9]/g, '').length")
    before = await ev("lite.time()")
    for i in range(12):
        await page.keyboard.press("6" if i % 2 == 0 else "9")
        await page.clock.run_for(100)       # ten keys a second
    await page.clock.run_for(300)
    shown = await digits()
    check("twelve digits typed ten to the second are all there 0.3 s after the last", shown == 12, f"{shown} digits, {await ev('lite.time()') - before:.2f} s")
    # a held backspace, watched every 20 ms for 4 s: when each of the twelve digits goes, in the calculator's seconds
    started, gone, left, line = await ev("lite.time()"), [], 12, ""
    await page.keyboard.down("Backspace")
    for _ in range(200):
        await page.clock.run_for(20)
        line = (await ev("lite.text(1)") or "").replace(" ", "")
        now = 0 if line.startswith("0") else await digits()      # the last one leaves 0.0000
        gone += [round(await ev("lite.time()") - started, 2)] * (left - now)
        left = now
        if not now:
            break
    await page.keyboard.up("Backspace")
    await page.clock.run_for(300)
    check("a held backspace deletes one at once", len(gone) > 0 and gone[0] <= .15, str(gone))
    check("repeats after about half a second", len(gone) > 1 and .35 <= gone[1] <= .65, str(gone))
    steps = [b - a for a, b in zip(gone[1:], gone[2:])]
    check("and then 5 to 8 a second", len(steps) > 0 and 5 <= len(steps) / sum(steps) <= 8 and max(steps) <= .25 and min(steps) >= .1, str(gone))
    check("twelve digits are wiped within 4 s", len(gone) == 12 and gone[-1] <= 4 and line.startswith("0"), f"{gone}, then {line!r}")
    await browser.close()


async def separators(engine, arguments):
    """The points and commas: the firmware starts with a radix point and digit grouping (1,234,567.8900), and DISPLAY 5 to 8
    chooses the point or the comma and grouping on or off."""
    browser, page, calc = await open_page(engine, arguments)
    await page.click("#face", position={"x": 2, "y": 2})
    await calc.until("lite.waiting()")
    async def ink(x0, y0, x1, y1):
        return await page.evaluate("""async ([x0, y0, x1, y1]) => {
            const image = new Image(); image.src = lite.screen(); await image.decode();
            const canvas = document.createElement("canvas"); canvas.width = image.width; canvas.height = image.height;
            const c = canvas.getContext("2d"); c.drawImage(image, 0, 0);
            const k = image.width / 388;
            const data = c.getImageData(Math.floor((x0 - 72) * k), Math.floor((y0 - 116) * k), Math.ceil((x1 - x0) * k), Math.ceil((y1 - y0) * k)).data;
            let dark = 0;
            for (let i = 0; i < data.length; i += 4) if (data[i] < 40) dark++;
            return dark;
        }""", [x0, y0, x1, y1])
    async def number():
        await calc.type("Escape")
        await calc.type(*"1234567.89", "Enter")
        await page.wait_for_timeout(400)
        await calc.settled()
    async def display(item):
        await calc.type("Backquote", "ArrowLeft", item)
    await number()
    check("a plain 1234567.89 starts as 1,234,567.8900: two commas and a point", await page.evaluate("lite.marks(1)") == "c..c..p.......", str(await page.evaluate("lite.marks(1)")))
    cases = [("5", "7", "1,234,567.8900", "c..c..p......."), ("6", "7", "1.234.567,8900", "p..p..c......."),
             ("5", "8", "1234567.8900", "......p......."), ("6", "8", "1234567,8900", "......c.......")]
    for radix, grouping, text, marks in cases:
        await display(radix)
        await display(grouping)
        await number()
        got = await page.evaluate("[lite.text(1), lite.marks(1)]")
        check(f"DISPLAY {radix} {grouping} shows {text}", got[1] == marks and got[0].replace(".", "").replace(",", "") == text.replace(".", "").replace(",", ""), str(got))
        # the glass: a tail under each comma's point (line 2's points are at x = cell * 24.9 + 110, y about 234.5) and none under a point
        for cell, mark in enumerate(marks):
            if mark == ".":
                continue
            x = 91 + 24.9 * cell + 19
            tail = await ink(x - 3, 237.8, x + .9, 241)
            check(f"  cell {cell} is drawn as a {'comma (a tail below the point)' if mark == 'c' else 'point (no tail)'}",
                  (tail > 4) if mark == "c" else (tail == 0), f"{tail} dark in the tail's place")
        if arguments.shots and (radix, grouping) in (("5", "7"), ("6", "7")):
            await page.screenshot(path=arguments.shots / f"35s-commas-{radix}{grouping}-{engine.name}.png", clip={"x": 60, "y": 150, "width": 560, "height": 190})
    await browser.close()


async def main():
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("browsers", nargs="*", help="chromium, firefox (default: both)")
    parser.add_argument("--firmware", type=Path, help="the firmware, for the calculation tests")
    parser.add_argument("--shots", type=Path)
    arguments = parser.parse_args()
    firmware_reader()
    face_file()
    key_map()
    async with async_playwright() as playwright:
        for engine in (getattr(playwright, name) for name in arguments.browsers or ("chromium", "firefox")):
            print(f"== {engine.name}", flush=True)
            with tempfile.TemporaryDirectory() as work:
                await page_without_firmware(engine, arguments, Path(work))
                if arguments.firmware:
                    await with_firmware(engine, arguments, Path(work))
                    await separators(engine, arguments)
                    await speed_and_auto_off(engine, arguments)
                    await typing_speed(engine, arguments)
    if not failures and not arguments.firmware:
        print("NOT TESTED: everything that needs the firmware (--firmware)")
        sys.exit(77)
    print(f"{len(failures)} failed" if failures else "all passed")
    sys.exit(1 if failures else 0)


if __name__ == "__main__":      # hp33s/tests/page_test.py imports the helpers above
    asyncio.run(main())
