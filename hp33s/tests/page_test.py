#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-2.0-or-later
"""The HP 33s's page.

    python3 hp33s/tests/page_test.py [--firmware FILE] [--shots DIR]

Needs build/33s-nofw.html (python3 build.py 33s --no-firmware). Looks at the computer keyboard's map and the page as it
is before it has the firmware; with --firmware (the 256 KB image, a memory file or A06.sml) it then loads it and
calculates, reads the glass and the Stack and registers panel, saves and restores, and switches off and on. What the
page shares with the 35s (speed, shadow, shift marks, annunciator places) hp35s/tests/page_test.py covers.
"""
import argparse
import asyncio
import importlib.util
import re
import sys
import tempfile
from pathlib import Path

from playwright.async_api import async_playwright

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "lite/tools"))
from drop import drop  # noqa: E402
_spec = importlib.util.spec_from_file_location("page35", ROOT / "hp35s/tests/page_test.py")
page35 = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(page35)
check, Calculator = page35.check, page35.Calculator
PAGE = ROOT / "build/33s-nofw.html"


# A line of the glass with its points and commas; a minus sign before the first cell shifts the cells by one.
LINE = """n => { const text = lite.text(n), marks = lite.marks(n), shift = lite.annunciators().includes(28 + n) ? 1 : 0;
    let line = text.slice(0, shift);
    for (let i = 0; i < 14; i++) line += (text[shift + i] ?? "") + ({ p: ".", c: "," }[marks[i]] ?? "");
    return line.trimEnd(); }"""


class Calculator33(Calculator):
    async def lines(self):
        await self.settled()
        return [await self.page.evaluate(LINE, n) for n in (0, 1)]


def table(path):
    lines = [line.split("\t") for line in path.read_text(encoding="utf-8").splitlines() if line and not line.startswith("#")]
    return [dict(zip(lines[0], line)) for line in lines[1:]]


def key_map():
    keys = (ROOT / "hp33s/page/keys.js").read_text(encoding="utf-8")
    matrix = re.search(r"const MATRIX = \[(.*?)\n\];", keys, re.S).group(1)
    places = [None if n else (int(a), int(b)) for a, b, n in re.findall(r"\[(\d+), (\d+)\]|\b(null)\b", matrix)]
    ours = table(ROOT / "hp33s/data/keys-33s.tsv")
    want = {int(k["code"]): (int(k["column"]), int(k["row"])) for k in ours}
    check("the page's matrix is the core's table, C alone on the core's own line",
          len(places) == 48 and places.count(None) == 1 and all(p is None and c == 39 or p == want[c] for c, p in enumerate(places)))
    face = (ROOT / "hp33s/faces/33s.face").read_text(encoding="utf-8")
    check("the face has those 48 keys", sorted(int(line.split()[1]) for line in face.splitlines() if line.startswith("key ")) == list(range(48)))
    glyphs = lambda text: re.findall(r'[(\[](\d+), "((?:\\.|[^"\\])*)"[)\]]', text)
    core = (ROOT / "hp35s/core/src/display.rs").read_text(encoding="utf-8")
    check("the page reads the firmware's glyphs as the core does", glyphs(keys) == glyphs(core) and len(glyphs(keys)) > 20)


async def without_firmware(engine, work):
    browser = await engine.launch()
    page = await browser.new_page(viewport={"width": 700, "height": 1100})
    errors = []
    page.on("pageerror", lambda error: errors.append(str(error)))
    await page.goto(PAGE.as_uri())
    await page.wait_for_selector("#loader", state="visible")
    check("the tab says what it is", await page.title() == "HP 33s", await page.title())
    text = await page.inner_text("#loader")
    check("the page asks for the 33s's firmware and names no other model", "HP 33s" in text and "35s" not in text, text)
    wrong = work / "wrong.bin"
    other = bytearray(0x40000)
    other[100:106] = b"35S-OK"
    other[0x3FFC:0x3FFE] = b"\x00\xc8"
    wrong.write_bytes(other)
    await page.set_input_files("#rom-file", wrong)
    await page.wait_for_timeout(300)
    said = await page.inner_text("#loader-status")
    check("the 35s's firmware is refused", "not an HP 33s" in said, said)
    keys = await page.evaluate("lite.keys()")
    check("the page has the face's 48 keys", sorted(k["code"] for k in keys) == list(range(48)), str(len(keys)))
    await page.click("#keyboard")
    check("Keyboard labels marks the keys", await page.locator(".mapped-key").count() > 36, str(await page.locator(".mapped-key").count()))
    labels = await page.locator(".mapped-key").all_inner_texts()
    check("and names the keys of ENG, MODES, SOLVE, DISPLAY and XEQ",
          all(any(name in label for label in labels) for name in ("Home", "PgUp", "End", "PgDn", "Ins")), str(labels))
    check("no page error", not errors, str(errors))
    await browser.close()


async def open_page(browser, arguments, **options):
    page = await browser.new_page(viewport={"width": 700, "height": 1100}, **options)
    calc = Calculator33(page)
    await page.goto(PAGE.as_uri())
    await page.wait_for_selector("#loader", state="visible")
    await page.set_input_files("#rom-file", arguments.firmware)
    await page.wait_for_selector("#stage[data-running]", timeout=90000)
    await page.click("#face", position={"x": 2, "y": 2})
    return page, calc


# Dark pixels of the glass picture in a rectangle given in the drawing's pixels (the glass is 388 by 132 from 72, 116).
INK = """async ([x0, y0, x1, y1]) => {
    const image = new Image(); image.src = lite.screen(); await image.decode();
    const canvas = document.createElement("canvas"); canvas.width = image.width; canvas.height = image.height;
    const c = canvas.getContext("2d"); c.drawImage(image, 0, 0);
    const k = image.width / 388;
    const data = c.getImageData(Math.floor((x0 - 72) * k), Math.floor((y0 - 116) * k), Math.ceil((x1 - x0) * k), Math.ceil((y1 - y0) * k)).data;
    let dark = 0;
    for (let i = 0; i < data.length; i += 4) if (data[i] < 40) dark++;
    return dark;
}"""
SIGNS = ((81, 164, 90, 171), (81, 216, 90, 223))       # where each line's minus sign lies


async def with_firmware(engine, arguments, work):
    browser = await engine.launch()
    page, calc = await open_page(browser, arguments)
    errors = calc.errors
    shot = lambda name: page.screenshot(path=arguments.shots / f"33s-{name}-{engine.name}.png") if arguments.shots else asyncio.sleep(0)
    check("the firmware starts and shows 0", await calc.until("lite.waiting()") and await calc.bottom() == "0.0000", str(await calc.lines()))
    check("in algebraic mode, as a new 33s", 2 in await page.evaluate("lite.annunciators()"))
    await calc.type("7", "+", "8", "Enter")
    check("7 + 8 ENTER gives 15", await calc.lines() == ["7+8=", "15.0000"], str(await calc.lines()))
    # RPN is the left shift and the x root key (H)
    await calc.type("Escape", "Backquote", "h")
    check("left shift, H chooses RPN", 3 in await page.evaluate("lite.annunciators()"), str(await page.evaluate("lite.annunciators()")))
    await calc.type("3", "Enter", "4", "+")
    check("3 ENTER 4 + gives 7", await calc.bottom() == "7.0000", str(await calc.lines()))
    await shot("sum")
    none = [await page.evaluate(INK, list(box)) for box in SIGNS]
    await calc.type("o", "Enter")
    check("+/- (O) makes it -7, on both lines after ENTER", await calc.lines() == ["-7.0000", "-7.0000"], str(await calc.lines()))
    signs = [await page.evaluate(INK, list(box)) for box in SIGNS]
    check("each line's minus sign is drawn left of it", none == [0, 0] and min(signs) > 20, f"{none} then {signs}")
    await shot("negative")
    # Stack and registers
    await page.click("#memory-button")
    await page.wait_for_timeout(700)
    panel = await page.inner_text("#memory-panel")
    rows = dict(line.split("\t") for line in panel.split("Variables")[0].splitlines() if "\t" in line)
    check("Stack and registers: X is -7, RPN, degrees, decimal, FIX 4",
          (rows.get("X"), rows.get("Mode"), rows.get("Angle"), rows.get("Base"), rows.get("Display")) == ("-7", "RPN", "Degrees", "DEC", "FIX 4"), str(rows))
    check("the variables A to Z and i", all(f"\n{name}\t" in panel for name in [*"ABCDEFGHIJKLMNOPQRSTUVWXYZ", "i"]))
    await shot("memory")
    await page.click("#memory-close")
    await calc.until("document.activeElement.id === 'face'")
    # the glass lies in the face's opening
    boxes = await page.evaluate("""() => ["face", "lcd"].map(id => { const r = document.getElementById(id).getBoundingClientRect(); return [r.x, r.y, r.width, r.height]; })""")
    face = (ROOT / "hp33s/faces/33s.face").read_text(encoding="utf-8")
    size = [float(v) for v in re.search(r"^size (\S+) (\S+)", face, re.M).groups()]
    opening = [float(v) for v in re.search(r"^display (\S+) (\S+) (\S+) (\S+)", face, re.M).groups()]
    scale = boxes[0][2] / size[0]
    want = [boxes[0][0] + opening[0] * scale, boxes[0][1] + opening[1] * scale, opening[2] * scale, opening[3] * scale]
    check("the glass lies in the face's opening", all(abs(a - b) < .05 * boxes[1][3] + 2 for a, b in zip(boxes[1], want)),
          f"{[round(v, 1) for v in boxes[1]]} against {[round(v, 1) for v in want]}")
    # the computer keyboard
    held = lambda: page.evaluate("lite.held().sort((a, b) => a - b)")
    await page.keyboard.down("Tab"); await page.keyboard.down("Backquote")
    check("Tab is the right shift and backtick the left", await held() == [29, 34], str(await held()))
    await shot("pressed")
    await page.keyboard.up("Tab"); await page.keyboard.up("Backquote")
    await calc.type("Tab", "Backquote")
    await calc.type("Escape")
    for name, code in (("s", 27), ("r", 26), ("z", 40), ("a", 4), ("Backspace", 23), ("Delete", 39), ("ArrowUp", 44), ("\\", 7), ("[", 15), ("]", 14), (";", 8),
                       ("Home", 0), ("PageUp", 1), ("End", 2), ("PageDown", 3), ("Insert", 19)):
        await page.keyboard.down(name)
        await page.wait_for_timeout(150)
        pressed = await held()
        await page.keyboard.up(name)
        await calc.settled()
        check(f"{name} presses the key {code}", pressed == [code], str(pressed))
        await calc.type("Escape", "Escape")
    await calc.type("5", "!")
    check("! is left shift 1/x: 5! = 120", await calc.bottom() == "120.0000", str(await calc.lines()))
    await calc.type("Escape", "1", "2", "3", "Backspace")
    check("backspace takes back a digit", await calc.bottom() == "12_", str(await calc.lines()))
    # program mode (left shift, R/S): a held arrow goes on stepping, the firmware's own repeat
    await calc.type("Escape", "Backquote", " ", "Backquote", "+", "f", "f", "f", "f", "f")
    seen = []
    await page.keyboard.down("ArrowUp")
    for _ in range(30):
        await page.wait_for_timeout(100)
        line = await page.evaluate(LINE, 1)
        if not seen or seen[-1] != line:
            seen.append(line)
    await page.keyboard.up("ArrowUp")
    check("a held arrow repeats", len(seen) > 5, str(seen))
    # an ordinary press steps once, at the highest speed too
    set_speed = """index => { const slider = document.getElementById("speed"); slider.value = index ?? slider.max;
        slider.dispatchEvent(new Event("input", { bubbles: true })); }"""
    real = await page.evaluate("document.getElementById('speed').value")
    for ms in (90, 150):
        before = await calc.lines()
        await page.keyboard.press("ArrowUp", delay=40)
        one = await calc.lines()
        await page.keyboard.press("ArrowDown", delay=40)
        check("up and down comes back", await calc.lines() == before != one, f"{before} {one}")
        await page.evaluate(set_speed, None)
        await page.keyboard.press("ArrowUp", delay=ms)
        there = await calc.lines()
        await page.evaluate(set_speed, real)
        await page.keyboard.press("ArrowDown", delay=40)
        check(f"at 16 times the speed an arrow of {ms} ms steps once", there == one, f"{there}, not {one}")
    await calc.type("Escape")
    # kept between visits, and in a state file
    await calc.type("Escape", "4", "2")
    await calc.until("!lite.unsaved()")
    await page.reload()
    await page.wait_for_selector("#stage[data-running]", timeout=90000)
    await page.click("#face", position={"x": 2, "y": 2})
    check("a reload keeps what was typed", (await calc.bottom() or "").startswith("42"), str(await calc.lines()))
    await page.click("#settings-link")
    async with page.expect_download() as download:
        await page.click("#state-save")
    saved = work / "saved.33sstate"
    await (await download.value).save_as(saved)
    check("the state file has its header", saved.read_bytes().startswith(b"HP33SSTATE1\n"))
    await page.keyboard.press("Escape")
    await calc.until("document.activeElement.id === 'face'")
    await calc.type("Backspace", "9")
    await page.click("#settings-link")
    page.once("dialog", lambda dialog: asyncio.ensure_future(dialog.accept()))   # it asks before it replaces the calculator
    await page.set_input_files("#state-file", saved)
    await page.wait_for_selector("#settings", state="hidden")
    await calc.until("document.activeElement.id === 'face'")
    check("a saved state opens", (await calc.bottom() or "").startswith("42"), str(await calc.lines()))
    # The same file dropped on the page: opened after a yes.
    await calc.type("Backspace", "9")
    before = (await calc.bottom() or "").rstrip("_")   # the cursor blinks
    asked = await drop(page, saved, False)
    check("a dropped state file asks first, and a no changes nothing", len(asked) == 1 and "replaces" in asked[0]
          and (await calc.bottom() or "").rstrip("_") == before, f"{asked} {before} {await calc.bottom()}")
    asked = await drop(page, saved, True)
    check("after a yes it opens", len(asked) == 1 and (await calc.bottom() or "").startswith("42"), f"{asked} {await calc.bottom()} {await page.inner_text('#status')}")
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
    # A program that never ends: PRGM, LBL G, GTO G, leave PRGM, XEQ G. G, because F is taken: the part above that holds
    # an arrow leaves a program F, with the program pointer wherever the arrow's repeats stopped. A second LBL F is
    # refused, and GTO F then lands before or inside the old F, by chance.
    await calc.type("Escape", "Backquote", " ", "Backquote", "+", "g", "Backquote", "Insert", "g")
    entered = await calc.lines()   # the line before and the one just stored
    await calc.type("Backquote", " ")
    await calc.type("Escape")
    await page.keyboard.press("Insert")
    asked_for = await calc.until("lite.text(1).startsWith('XEQ')")   # the calculator asks which program
    await page.keyboard.press("g")
    started = asked_for and await calc.until("lite.text(1).startsWith('RUN')")
    async def typed():   # what a digit does: nothing while a program runs
        await page.keyboard.press("5")
        await page.wait_for_timeout(1500)
        return str(await page.evaluate("lite.text(1)"))
    running = await typed()
    await reset()
    stopped = await typed()
    check("Reset stops a program that never ends", entered[0].endswith("LBL G") and entered[1].endswith("GTO G") and started and not running.startswith("5") and stopped.startswith("5")
          and (await recall() or "").startswith("6"), f"stored {entered}, asked {asked_for}, started {started}, {running!r} then {stopped!r}, A {await calc.lines()}")
    await calc.type("Escape", "4", "2", "]", "a")
    await reset()
    await page.reload()
    await page.wait_for_selector("#stage[data-running]", timeout=90000)
    await page.click("#face", position={"x": 2, "y": 2})
    await calc.settled()
    check("a reload straight after Reset keeps what was stored", (await recall() or "").startswith("42"), str(await calc.lines()))
    page.remove_listener("dialog", accept)
    await calc.type("Escape", "4", "2")
    # OFF is a shift then C; only C wakes it, with the entry kept
    await page.keyboard.press("Backquote")
    await page.keyboard.press("Escape")
    check("a shift, C switches it off", await calc.until("lite.off()", 200))
    check("the glass is dark and the page says so",
          await page.evaluate("lite.dots().join('').indexOf('1')") == -1 and "off" in await page.inner_text("#status"))
    await page.wait_for_timeout(500)
    await shot("off")
    await page.keyboard.press("5")
    await page.wait_for_timeout(300)
    check("another key leaves it off", await page.evaluate("lite.off()"))
    await calc.until("!lite.unsaved()")
    await page.reload()
    await page.wait_for_selector("#stage[data-running]", timeout=90000)
    await page.click("#face", position={"x": 2, "y": 2})
    check("a reload leaves it off", await calc.until("lite.off()", 200))
    await page.keyboard.press("Escape")
    check("C switches it on again", await calc.until("!lite.off()", 200))
    check("with what it held", (await calc.bottom() or "").startswith("42"), str(await calc.lines()))
    check("no page error", not errors, str(errors))
    if arguments.shots:
        page, calc = await open_page(browser, arguments, color_scheme="dark")
        await calc.until("lite.waiting()")
        await shot("dark")
    await browser.close()


async def main(arguments):
    key_map()
    with tempfile.TemporaryDirectory() as folder:
        work = Path(folder)
        async with async_playwright() as playwright:
            for engine in (getattr(playwright, name) for name in arguments.browsers or ("chromium", "firefox")):
                print(f"--- {engine.name}")
                await without_firmware(engine, work)
                if arguments.firmware:
                    await with_firmware(engine, arguments, work)
    if not page35.failures and not arguments.firmware:
        print("\nNOT TESTED: everything that needs the firmware (--firmware)")
        sys.exit(77)
    print(f"\nFAILED: {', '.join(page35.failures)}" if page35.failures else "\nAll page checks passed.")
    sys.exit(1 if page35.failures else 0)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("browsers", nargs="*", help="chromium, firefox (default: both)")
    parser.add_argument("--firmware", type=Path)
    parser.add_argument("--shots", type=Path)
    given = parser.parse_args()
    if given.firmware:
        given.firmware = given.firmware.resolve()
    if given.shots:
        given.shots.mkdir(parents=True, exist_ok=True)
    asyncio.run(main(given))
