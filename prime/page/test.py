#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-2.0-or-later
"""Drive build/prime.html from file:// with real mouse and keyboard events.

    python3 page/test.py [chromium] [firefox] [--shots DIR]

Needs Playwright for Python and Pillow. The page is loaded offline. Results are
read from the calculator's own screen: an answer is right when its line looks
exactly like the line for the expected answer typed in.
"""
import argparse
import asyncio
import base64
import datetime
import io
import math
import re
import sys
import time
import weakref
from pathlib import Path

from PIL import Image, ImageChops
from playwright.async_api import async_playwright

PAGE = Path(__file__).resolve().parents[2] / "build" / "prime.html"
# Calculator keys, by the numbers of keys.tsv.
APPS, HOME, ESC, PLOT, CAS, XTTN, SHIFT, ON = 0, 5, 4, 6, 10, 17, 41, 46
FAILURES = []
RED = PAGE.parent / "red"      # for every check that failed: a picture of the page, taken as soon as the test waits again
CALCULATORS = weakref.WeakSet()
KEEPING = set()

# The page's icons, each loaded and looked at: its size, and how much of it is drawn.
ICONS = """() => Promise.all([...document.querySelectorAll("link[rel=icon]")].map(link => new Promise(done => {
        const image = new Image();
        image.onload = () => {
          const c = document.createElement("canvas"), x = c.getContext("2d");
          c.width = c.height = image.width; x.drawImage(image, 0, 0);
          const pixels = x.getImageData(0, 0, c.width, c.height).data;
          done({ size: link.sizes.value, width: image.width, bytes: link.href.length,
                 png: link.href.startsWith("data:image/png;base64,"),
                 drawn: pixels.filter((_, i) => i % 4 === 3 && pixels[i] > 0).length,
                 colors: new Set(Array.from(pixels.filter((_, i) => i % 4 < 3 && pixels[i - i % 4 + 3] > 0)).map(v => v >> 5)).size });
        };
        image.onerror = () => done({ size: link.sizes.value, width: 0, png: false, drawn: 0, colors: 0 });
        image.src = link.href;
      })))"""


def check(name, good, detail=""):
    print(f"{'ok  ' if good else 'FAIL'}  {name}{f' — {detail}' if detail else ''}", flush=True)
    if not good:
        FAILURES.append(name)
        for calc in list(CALCULATORS):
            try:
                KEEPING.add(asyncio.ensure_future(calc.keep_red(name)))
            except RuntimeError:   # not in a browser's test
                pass


def red_file(name):
    RED.mkdir(parents=True, exist_ok=True)
    return RED / f"{Path(sys.argv[0]).stem}-{len(FAILURES)}-{re.sub(r'[^A-Za-z0-9]+', '-', name)[:60]}"



class Calculator:
    def __init__(self, browser, shots):
        self.browser, self.shots, self.errors, self.count = browser, shots, [], 0
        self.page = None
        CALCULATORS.add(self)

    async def keep_red(self, name):
        """What the page showed when the check `name` failed, and the last things it said, with their times in ms."""
        file = red_file(name)
        try:
            said = await self.js("JSON.stringify([Math.round(performance.now()), document.getElementById('status').textContent, (window.__said || []).slice(-8)])")
            print(f"      after FAILED {name}: the page's time, its line, what it said before: {said}", flush=True)
            await self.page.screenshot(path=f"{file}-{id(self) % 997}.png")
        except Exception as error:   # it may be closed already
            print(f"      after FAILED {name}: no picture, {str(error)[:80]!r}", flush=True)

    async def open(self, context, address=None):
        self.page = await context.new_page()
        self.page.on("console", lambda m: m.type == "error" and self.errors.append(m.text))
        self.page.on("pageerror", lambda e: self.errors.append(str(e)))
        self.answer, self.asked = True, []
        async def answered(dialog):
            self.asked.append(dialog.message)
            # answer False: "no" to restarting a calculator that did not switch off, and to replacing a stored one
            # that does not open; "yes" to everything else
            refuse = not self.answer and ("could not be switched off" in dialog.message or "Cancel keeps it here" in dialog.message)
            await (dialog.dismiss() if refuse else dialog.accept())
        self.page.on("dialog", lambda d: asyncio.ensure_future(answered(d)))
        started = time.time()
        await self.page.goto(address or PAGE.as_uri())
        await self.ready()
        return time.time() - started

    async def js(self, expression):
        return await self.page.evaluate(expression)

    async def until(self, expression, seconds=40):
        end = time.time() + seconds
        while time.time() < end:
            if await self.js(expression):
                return True
            await asyncio.sleep(.1)
        return False

    async def ready(self):
        if not await self.until("'running' in document.getElementById('stage').dataset && !primeLite.booting()"):
            raise RuntimeError("the calculator did not start: " +
                               await self.js("document.getElementById('status').textContent"))
        await self.js("""() => { if (window.__said) return; window.__said = []; const line = document.getElementById('status');
            new MutationObserver(() => { if (window.__said.push([Math.round(performance.now()), line.textContent]) > 200) window.__said.splice(0, 100); })
              .observe(line, { childList: true, characterData: true, subtree: true }); }""")
        await asyncio.sleep(1)

    async def saved(self):
        await asyncio.sleep(1.2)
        return await self.until("!primeLite.unsaved() && !!document.getElementById('stage').dataset.saved", 20)

    async def screen(self):
        data = await self.js("primeLite.screen()")
        return Image.open(io.BytesIO(base64.b64decode(data.split(",")[1]))).convert("RGB")

    async def shot(self, label):
        if self.shots:
            self.count += 1
            await self.page.screenshot(path=str(self.shots / f"{self.browser}-{self.count:02d}-{label}.png"))

    async def key_point(self, code):
        key = next(k for k in await self.js("primeLite.keys()") if k["code"] == code)
        box = await self.page.locator("#face").bounding_box()
        width, height = await self.js("[face.width, face.height]")
        return (box["x"] + (key["x"] + key["w"] / 2) * box["width"] / width,
                box["y"] + (key["y"] + key["h"] / 2) * box["height"] / height)

    async def click(self, code, wait=.5):
        await self.page.mouse.move(*await self.key_point(code))
        await self.page.mouse.down()
        await asyncio.sleep(.1)
        await self.page.mouse.up()
        await asyncio.sleep(wait)

    async def type(self, text, wait=.6):
        for character in text:
            await self.page.keyboard.press(character)
            await asyncio.sleep(.15)
        await asyncio.sleep(wait)

    async def press(self, key, wait=.6):
        await self.page.keyboard.press(key)
        await asyncio.sleep(wait)

    async def point(self, x, y):
        box = await self.page.locator("#lcd").bounding_box()
        return box["x"] + (x + .5) * box["width"] / 320, box["y"] + (y + .5) * box["height"] / 240

    async def touch(self, x, y, wait=2):
        await self.page.mouse.move(*await self.point(x, y))
        await self.page.mouse.down()
        await asyncio.sleep(.2)
        await self.page.mouse.up()
        await asyncio.sleep(wait)

    async def drag(self, start, end, wait=2):
        await self.page.mouse.move(*await self.point(*start))
        await self.page.mouse.down()
        for i in range(1, 13):
            await self.page.mouse.move(*await self.point(start[0] + (end[0] - start[0]) * i / 12,
                                                         start[1] + (end[1] - start[1]) * i / 12))
            await asyncio.sleep(.05)
        await self.page.mouse.up()
        await asyncio.sleep(wait)

    async def looks(self, image, box=None, seconds=2):
        """True once the screen matches `image`; the cursor blinks."""
        end = time.time() + seconds
        while time.time() < end:
            if same(await self.screen(), image, box):
                return True
            await asyncio.sleep(.07)
        return False

    async def held(self):
        return await self.js("primeLite.held()")


def same(a, b, box=None):
    if box:
        a, b = a.crop(box), b.crop(box)
    return ImageChops.difference(a, b).getbbox() is None


def count(image, test):
    return sum(1 for pixel in (image.get_flattened_data() if hasattr(image, 'get_flattened_data') else image.getdata()) if test(pixel))


BODY = (0, 22, 320, 218)     # without the title bar's clock and the soft keys
COMMAND = (0, 196, 320, 218)  # the entry line
LAST_ANSWER = (0, 190, 320, 212)  # the line above the empty entry line, after Enter


async def answer(calc, entry, expected, label, height=14):
    """`entry` gives the result `expected`: compare the result's column."""
    start = await calc.screen()
    await calc.type(entry)
    await calc.press("Enter", 1.5)
    got = await calc.screen()
    await calc.shot(label)
    await calc.type(expected)
    await calc.press("Enter", 1.5)
    want = await calc.screen()
    if calc.shots:
        got.save(calc.shots / f"{calc.browser}-{calc.count}-got.png")
        want.save(calc.shots / f"{calc.browser}-{calc.count}-want.png")
    # History grows upwards from the entry line; the newest line is lowest.
    column = (220, 200 - height, 320, 201)
    blank = Image.new("RGB", got.size, got.getpixel((300, 100)))
    # A screen that does not react to the keys must not pass.
    check(label, same(got, want, column) and not same(got, blank, column) and not same(start, got, BODY))


async def session(playwright, name, shots):
    print(f"== {name}", flush=True)
    calc = Calculator(name, shots)
    browser = await getattr(playwright, name).launch()
    context = await browser.new_context(viewport={"width": 900, "height": 950}, offline=True,
                                        accept_downloads=True)
    seconds = await calc.open(context)
    check("starts offline from file://", True, f"{seconds:.1f} s to the first screen")
    icons = await calc.js(f"({ICONS})()")
    check("the page sets its icon at load: 16, 32 and 64 px pictures with something drawn",
          [i["width"] for i in icons] == [16, 32, 64] and all(i["png"] and i["drawn"] > i["width"] and i["colors"] > 2 for i in icons), str(icons))
    await calc.shot("first")

    # The firmware's own first run: unlock, language, formats, time, welcome.
    await calc.drag((160, 120), (310, 120), 3)
    await calc.touch(297, 233)
    await calc.touch(297, 233)
    await calc.shot("setup-time")
    await calc.touch(297, 233)
    await calc.touch(297, 233)
    await calc.click(HOME, 2)
    await calc.shot("home")

    await answer(calc, "2+2", "4", "2+2 is 4 (computer keys)")
    await calc.press("Escape")
    await calc.click(CAS, 2)
    # CAS keeps the fraction; Home would answer 2.5.
    await answer(calc, "10/4", "5/2", "CAS gives 10/4 as 5/2", height=28)
    await calc.shot("cas")
    await calc.click(HOME, 2)

    # Reset keeps what is stored, as its question says. (The page accepts the question.)
    async def paste(text, wait=4):
        await calc.js(f"void primeLite.paste({text!r})")
        await asyncio.sleep(wait)

    started = []   # the calculator's own clock at the end of each start, in seconds

    async def reset():
        await calc.js("void (window.beforeReset = primeLite.machine())")
        await calc.page.locator("#settings-link").click()
        await calc.page.locator("#restart").click()
        started.append(await calc.page.evaluate("""async () => {
            const wait = ms => new Promise(resume => setTimeout(resume, ms));
            for (let i = 0; i < 60000 && primeLite.machine() === window.beforeReset; i++) await wait(5);
            while (primeLite.booting()) await wait(5);
            return Number(primeLite.machine().ex.prime_clock_ms()) / 1000;
        }"""))
        await calc.ready()
        await asyncio.sleep(3)
        await calc.shot("reset")

    async def holds(value, what):
        """A+1 shows what `value` shows."""
        before = await calc.screen()
        await paste("A+1\n")
        got = await calc.screen()
        await paste(f"{value}\n")
        await calc.shot(f"holds-{value}")
        check(what, same(got, await calc.screen(), (220, 186, 320, 201)) and not same(before, got, BODY))

    async def typed(text):
        """Paste, and wait until the calculator has taken all of it: a slow computer takes longer."""
        await calc.js("() => { document.getElementById('status').textContent = ''; }")
        await calc.js(f"void primeLite.paste({text!r})")
        for _ in range(600):
            if (await calc.js("document.getElementById('status').textContent")).startswith("Typed"):
                return
            await asyncio.sleep(.2)
        check("the paste finishes", False, text)

    # A calculator that falls far behind the clock: only one in a thousand of the page's slices of time runs.
    async def slow():
        await calc.js("""() => { const m = primeLite.machine(), ex = m.ex; let n = 0;
            m.ex = { ...ex, prime_run_fast: steps => ++n % 1000 ? 0 : ex.prime_run_fast(steps) }; }""")
        behind = await calc.js("""async () => { const m = primeLite.machine(), from = m.ex.prime_clock_ms(), at = performance.now();
            await new Promise(r => setTimeout(r, 2000));
            return Number(m.ex.prime_clock_ms() - from) / (performance.now() - at); }""")
        check("the slowed calculator really falls behind the clock", behind < .05, f"{behind:.4f} of its time")

    for value in (12, 22, 32):
        await typed(f"A:={value}\n")
        await slow()
        await reset()
        await holds(value + 1, f"Reset of a slow calculator, right after storing, keeps it ({value})")

    # One that never switches off is not restarted unless the user says so.
    await typed("A:=82\n")
    await calc.js("""() => { const m = primeLite.machine(), ex = m.ex; window.kept = m; window.real = ex;
        m.ex = { ...ex, prime_powered_off: () => 0 }; }""")
    calc.answer, asked = False, len(calc.asked)
    await calc.page.locator("#settings-link").click()
    await calc.page.locator("#restart").click()
    for _ in range(600):
        if (await calc.js("document.getElementById('status').textContent")) == "The calculator was not reset.":
            break
        await asyncio.sleep(.5)
    check("a calculator that does not switch off is not restarted, and the page says so",
          await calc.js("primeLite.machine() === window.kept && document.getElementById('status').textContent === 'The calculator was not reset.'"))
    check("after asking, with what would be lost", len(calc.asked) == asked + 2 and "are lost" in calc.asked[-1], str(calc.asked[asked:]))
    calc.answer = True
    await calc.js("() => { window.kept.ex = window.real; }")
    if await calc.js("!!window.kept.ex.prime_powered_off()"):
        await calc.click(ON, 3)
    await holds(83, "and it still has what was stored")

    await paste("A:=42\n")
    await reset()
    await holds(43, "Reset at once keeps the variable")
    await paste("A:=52\n")
    await asyncio.sleep(8)
    await reset()
    await holds(53, "Reset a while after storing keeps it")
    await paste("A:=62\n")
    await paste("WHILE 1 DO END;\n", 6)
    await reset()
    await calc.shot("after-reset-running")
    await holds(63, "Reset while a program runs keeps the variable")
    check("a start takes seconds of the calculator's time, not minutes (it switches itself off after some)", max(started) < 20, str(started))
    await paste("A:=72\n")
    await reset()
    await calc.page.reload()
    await calc.ready()
    await asyncio.sleep(2)
    await holds(73, "a reload straight after Reset keeps the variable")
    await calc.click(APPS, 2)
    await calc.touch(40, 60, 3)
    await calc.click(XTTN)
    await calc.type("^2")
    await calc.press("Enter", 1.5)
    await calc.click(PLOT, 4)
    plot = await calc.screen()
    await calc.shot("plot")
    blue = lambda p: p[2] > 180 and p[0] < 90 and p[1] < 90
    check("the plot of X^2 is drawn", count(plot.crop((0, 0, 320, 218)), blue) > 100,
          f"{count(plot.crop((0, 0, 320, 218)), blue)} pixels of the curve")
    await calc.drag((160, 120), (90, 160), 4)
    dragged = await calc.screen()
    await calc.shot("plot-dragged")
    check("dragging on the screen moves the plot", not same(plot, dragged, BODY))

    # Computer keys: Tab, backtick, F-keys, Delete.
    await calc.click(HOME, 2)
    await calc.press("Escape")
    await calc.type("123")
    await calc.press("ArrowLeft")
    await calc.press("Delete", 1)
    deleted = await calc.screen()
    await calc.press("Escape")
    await calc.type("12")
    check("Delete is [Shift][Backspace]", await calc.looks(deleted, COMMAND))
    await calc.shot("delete")
    # Home, End, PgUp and PgDn are [Shift] and an arrow; the Home key no longer
    # presses the Home button (F2 still does).
    async def setup():
        await calc.press("Escape")
        await calc.type("123")
    for navkey, arrow in (("Home", 7), ("End", 8), ("PageUp", 2), ("PageDown", 12)):
        await setup()
        if navkey == "End":
            await calc.press("Home")
        await calc.press(navkey, 1)
        await calc.type("9", .3)
        await calc.press("Enter", 1.5)  # the answer does not blink
        by_key = await calc.screen()
        await setup()
        if navkey == "End":
            await calc.click(SHIFT, .3)
            await calc.click(7, .5)
        await calc.click(SHIFT, .3)
        await calc.click(arrow, 1)
        await calc.type("9", .3)
        await calc.click(30, 1.5)
        check(f"{navkey} is [Shift][{ {7: 'Left', 8: 'Right', 2: 'Up', 12: 'Down'}[arrow] }]",
              same(by_key, await calc.screen(), LAST_ANSWER))
    # Their answers fill the history, which later touches would select: clear it ([Shift][Esc]).
    await calc.click(SHIFT, .3)
    await calc.click(ESC, 1.5)
    await calc.click(HOME, 2)
    home_view = await calc.screen()
    await calc.click(APPS, 3)
    await calc.press("Home", 2)
    above = (0, 22, 320, 150)  # not the entry line, whose cursor blinks
    check("the Home key no longer presses the [Home] button", not same(home_view, await calc.screen(), above))
    await calc.press("F2", 2)
    check("F2 still does", same(home_view, await calc.screen(), above))
    await calc.press("Escape")
    await calc.press("Escape")
    before = await calc.screen()
    await calc.press("Tab")
    shifted = await calc.screen()
    check("Tab is Shift", not same(before, shifted, (0, 0, 60, 20)))
    check("Tab leaves the focus on the calculator", await calc.js("document.activeElement.id") == "face")
    await calc.press("Tab")
    await calc.press("Backquote")
    alpha = await calc.screen()
    check("backtick is Alpha", not same(before, alpha, (0, 0, 60, 20)))
    for _ in range(3):
        await calc.press("Backquote", .3)
    await calc.press("Escape")
    check("F1 to F10 are all taken by the page", await calc.js("""(() => {
        for (let n = 1; n <= 10; n++) {
          const event = new KeyboardEvent('keydown', {code: 'F' + n, key: 'F' + n, cancelable: true, bubbles: true});
          document.body.dispatchEvent(event);
          document.body.dispatchEvent(new KeyboardEvent('keyup', {code: 'F' + n, key: 'F' + n, bubbles: true}));
          if (!event.defaultPrevented) return false;
        }
        return true;
      })()"""))
    await asyncio.sleep(2)
    await calc.click(HOME, 2)
    await calc.press("F1", 3)
    library = await calc.screen()
    await calc.shot("f1-apps")
    await calc.click(HOME, 2)
    await calc.click(APPS, 3)
    check("F1 is the Apps key", same(library, await calc.screen(), BODY))
    await calc.click(HOME, 2)

    # Nothing may stay down.
    await calc.page.keyboard.down("Tab")
    await calc.page.keyboard.down("a")
    held = await calc.held()
    await calc.js("dispatchEvent(new Event('blur'))")
    check("keys are released when the window loses focus", held and not await calc.held(), f"held {held}")
    await calc.shot("after-blur")
    await calc.page.keyboard.up("a")
    await calc.page.keyboard.up("Tab")
    await calc.page.keyboard.down("Shift")
    await calc.page.keyboard.down("+")
    await calc.page.keyboard.up("Shift")
    await calc.page.keyboard.up("+")
    check("releasing Shift first leaves no key down", not await calc.held())
    # Shift and Vars opened the character table.
    await calc.press("Escape", 1.5)
    await calc.click(HOME, 2)
    # A key typed while that table is still opening must not hang it.
    stuck = []
    for delay in (0, .1, .2):
        await calc.press("Escape")
        empty = await calc.screen()
        await calc.page.keyboard.press("Tab")
        await calc.page.keyboard.press("a")
        await asyncio.sleep(delay)
        await calc.page.keyboard.press("+")
        await asyncio.sleep(3)
        table = await calc.screen()
        await calc.shot("characters")
        await calc.press("Escape", 2)
        await calc.click(HOME, 2)
        await calc.type("7", 1.5)
        await calc.shot("characters-left")
        if same(empty, table, BODY) or same(table, await calc.screen(), BODY):
            stuck.append(delay)
            await calc.click(CAS, 2)
            await calc.click(HOME, 2)
    check("a key typed while the character table opens does not hang it", not stuck, f"stuck after {stuck} s" if stuck else "")
    await calc.press("Escape")
    # Touch lands on the right pixel at several sizes. (In landscape, which only the web site has: test_compact.py --site.)
    wrong, late = [], []
    for width, height in ((900, 950), (1280, 620), (390, 800), (700, 500)):
        await calc.page.set_viewport_size({"width": width, "height": height})
        await asyncio.sleep(.6)
        # Firefox reports the mouse in whole CSS pixels, so there a press may be off
        # by what one CSS pixel covers: aim that far inside the edges and allow it.
        screen = await calc.page.locator("#lcd").bounding_box()
        inset = slack = math.ceil(320 / screen["width"]) if name == "firefox" else 0
        for target in ((inset, inset), (319 - inset, inset), (inset, 239 - inset),
                       (319 - inset, 239 - inset), (100, 57)):
            await calc.js("document.getElementById('lcd').dataset.touch = ''")
            await calc.page.mouse.move(*await calc.point(*target))
            await calc.page.mouse.down()
            # the page takes the touch a moment after the mouse goes down
            began = time.monotonic()
            got = await calc.js("document.getElementById('lcd').dataset.touch")
            while not got and time.monotonic() - began < 5:
                await asyncio.sleep(.02)
                got = await calc.js("document.getElementById('lcd').dataset.touch")
            late.append(time.monotonic() - began)
            await calc.page.mouse.up()
            if not got or max(abs(int(a) - b) for a, b in zip(got.split(","), target)) > slack:
                wrong.append((width, height, target, got))
        fits = await calc.js("""(() => { const s = stage.getBoundingClientRect(),
            a = document.getElementById('stage-area').getBoundingClientRect();
            return s.left >= a.left - 1 && s.right <= a.right + 1 && s.top >= a.top - 1 && s.bottom <= a.bottom + 1; })()""")
        if not fits:
            wrong.append((width, height, "face outside the window"))
        await calc.shot(f"portrait-{width}x{height}")
    check("touch reaches the right pixel", not wrong, str(wrong[:4]) if wrong else f"slowest {max(late) * 1000:.0f} ms to arrive")
    await calc.page.set_viewport_size({"width": 900, "height": 950})
    await asyncio.sleep(1)
    # The corner touches press soft keys and menus: back to an empty entry line.
    await calc.press("Escape")
    await calc.click(HOME, 2)
    await calc.press("Escape")
    await answer(calc, "6*7", "42", "6*7 is 42")
    await calc.click(HOME)
    await calc.type("9*9")
    check("state is stored", await calc.saved())
    before = await calc.screen()
    await calc.shot("before-reload")

    started = time.time()
    await calc.page.reload()
    await calc.ready()
    resumed_as_left = await calc.looks(before, BODY)
    after = await calc.screen()
    await calc.shot("after-reload")
    check("a reload resumes where it was, entry line included", resumed_as_left,
          f"{time.time() - started:.1f} s")
    await calc.press("Enter", 1.5)
    resumed = await calc.screen()
    await calc.shot("resumed")
    check("the resumed calculator runs", not same(after, resumed, BODY))

    # Shift and On turn it off; only On brings it back.
    await calc.press("Escape")
    on = await calc.screen()
    dark = Image.new("RGB", on.size)
    await calc.click(SHIFT)
    await calc.click(ON, 2)
    check("Shift and On turn the screen off", same(await calc.screen(), dark))
    await calc.press("5", 1)
    await calc.touch(160, 120, 1)
    check("other keys and touch leave it off", same(await calc.screen(), dark))
    await calc.press("F12", 2)
    await calc.shot("on-again")
    check("On turns it on again", same(on, await calc.screen(), BODY))

    # State files.
    await calc.page.locator("#settings-link").click()
    async with calc.page.expect_download() as waiting:
        await calc.page.locator("#state-save").click()
    download = await waiting.value
    state = Path(await download.path()).read_bytes()
    check("Save State As writes a state file", state.startswith(b"PRIMESTATE1\n"), f"{len(state):,} bytes")
    await calc.page.locator("#settings button", has_text="Close").click()
    await calc.press("Escape")
    await calc.type("5+5")
    await calc.press("Enter", 1.5)
    changed_since = await calc.screen()
    await calc.page.locator("#settings-link").click()
    await calc.page.locator("#state-file").set_input_files(
        {"name": "x.primestate", "mimeType": "application/octet-stream", "buffer": state})
    await asyncio.sleep(3)
    back = await calc.looks(resumed, BODY)
    opened = await calc.screen()
    check("Open State brings it back", back and not same(changed_since, opened, BODY))
    check("no page errors", not calc.errors, "; ".join(calc.errors[:3]))

    # A second tab of the same file must not write over the first.
    second = Calculator(name, shots)
    await second.open(context)
    message = await second.js("document.getElementById('status').textContent")
    check("a second tab says it does not save", "another tab" in message, message)
    await second.page.close()

    # One that cannot be read this time is kept, and is back when the page is loaded again.
    STORED = """new Promise(done => {
        const open = indexedDB.open(`prime-lite:${location.pathname}`, 1);
        open.onsuccess = () => {
          const get = open.result.transaction("state").objectStore("state").get("current");
          get.onsuccess = () => { done([get.result.saved, get.result.pages.size]); open.result.close(); };
        };
      })"""
    await calc.saved()
    shown, kept = await calc.screen(), await calc.js(STORED)
    await calc.page.add_init_script("""{
        const once = (object, name, error, when = () => true) => {
            const real = object[name];
            object[name] = function (...given) {
                if (!when(...given)) return real.apply(this, given);
                object[name] = real;
                throw error;
            };
        };
        if (location.hash === "#memory") once(Blob.prototype, "arrayBuffer", new RangeError("Array buffer allocation failed"));
        if (location.hash === "#file") once(Blob.prototype, "arrayBuffer", new DOMException("The file could not be read.", "NotReadableError"));
        if (location.hash === "#store")
            once(IDBObjectStore.prototype, "get", new DOMException("Internal error.", "UnknownError"), key => key === "current");
    }""")
    for hash, what, says in (("memory", "for lack of memory", "could not be opened. It is kept, and this one is not saved."),
                             ("file", "because its file does not answer", "could not be opened. It is kept, and this one is not saved."),
                             ("store", "because the browser's storage does not answer", "This browser is not letting this page store data")):
        await calc.js(f"void (location.hash = '{hash}')")
        await calc.page.reload()
        await calc.ready()
        message = await calc.js("document.getElementById('status').textContent")
        await calc.touch(160, 120, 1)
        await calc.js("void dispatchEvent(new Event('pagehide'))")
        await asyncio.sleep(3)
        check(f"a session that cannot be read this time {what} is kept, and the page says so",
              says in message and await calc.js(STORED) == kept, repr(message))
        await calc.js("void (location.hash = '')")
        await calc.page.reload()
        await calc.ready()
        check("loaded again, it is back", await calc.looks(shown, BODY), await calc.js("document.getElementById('status').textContent"))
        await calc.saved()
        kept = await calc.js(STORED)

    # A calculator saved by another version of the page is not opened, and stays until New Calculator.
    # A damaged one restarts with the files on its drive.
    async def reload_with(change):
        await calc.saved()
        await calc.js("""new Promise((done, failed) => {
            const open = indexedDB.open(`prime-lite:${location.pathname}`, 1);
            open.onsuccess = () => {
              const change = open.result.transaction("state", "readwrite"), store = change.objectStore("state");
              const get = store.get("current");
              get.onsuccess = () => store.put({ ...get.result, ...%s }, "current");
              change.oncomplete = () => { open.result.close(); done(); };
              change.onabort = () => failed(change.error);
            };
          })""" % change)
        await calc.page.reload()
        await calc.ready()
        return await calc.js("document.getElementById('status').textContent")

    message = await reload_with('{ pages: new Blob(["damaged"]) }')
    check("a damaged session is not continued: the calculator restarts and says that its files were kept",
          "was damaged" in message and "files on its drive were kept" in message and "history since it last wrote its drive are gone" in message,
          repr(message))
    # The stored one stays, byte for byte, until New Calculator has made it a file and the user has said yes.
    WHOLE = """new Promise(done => {
        const text = bytes => Array.from(bytes, b => b.toString(16).padStart(2, "0")).join("");
        const open = indexedDB.open(`prime-lite:${location.pathname}`, 1);
        open.onsuccess = () => {
          const get = open.result.transaction("state").objectStore("state").get("current");
          get.onsuccess = async () => {
            const { indexes, disk, pages, ...rest } = get.result;
            open.result.close();
            done([JSON.stringify(rest), text(new Uint8Array(indexes.buffer, indexes.byteOffset, indexes.byteLength)) + text(disk) + text(new Uint8Array(await pages.arrayBuffer()))]);
          };
        };
      })"""
    kept = await calc.js(WHOLE)
    await calc.touch(160, 120, 3)
    await calc.js("void dispatchEvent(new Event('pagehide'))")
    await asyncio.sleep(3)
    check("the damaged one is not written over", await calc.js(WHOLE) == kept)
    async def new_calculator(yes):
        calc.answer = yes
        await calc.page.locator("#settings-link").click()
        async with calc.page.expect_download() as download:
            await calc.page.locator("#reset").click()
        await asyncio.sleep(1.5)
        calc.answer = True
        return Path(await (await download.value).path()).read_bytes()
    file = await new_calculator(False)
    check("New Calculator makes it a file, equal to what is stored", file.split(b"\n", 2)[2].hex() == kept[1], f"{len(file)} {len(kept[1]) // 2}")
    await calc.page.keyboard.press("Escape")
    # Work, no answer, the page is closed: as long as nothing is chosen the page says that this is not saved.
    await calc.touch(160, 120, 1)
    await calc.page.locator("#status").click()
    await calc.touch(160, 120, 3)
    message = await calc.js("document.getElementById('status').textContent")
    check("while there is no answer the page goes on saying that this one is not saved", "This one is not saved until" in message, repr(message))
    check("after Cancel it is as it was", "Save this one in its place? Cancel keeps it" in calc.asked[-1] and await calc.js(WHOLE) == kept, calc.asked[-1])
    address = calc.page.url
    await calc.page.goto("about:blank")
    await calc.page.goto(address)
    await calc.ready()
    message = await calc.js("document.getElementById('status').textContent")
    check("closed and opened again too, and the page says so again", "was damaged" in message and "This one is not saved until" in message and await calc.js(WHOLE) == kept, repr(message))
    drive = await calc.js("primeLite.machine().saveDisk().length")
    file = await new_calculator(True)
    check("with a yes this one, with its files, takes its place", file.split(b"\n", 2)[2].hex() == kept[1] and await calc.saved()
          and (await calc.js(WHOLE))[0] != kept[0] and drive > 18, f"{drive}")
    await calc.page.reload()
    await calc.ready()
    message = await calc.js("document.getElementById('status').textContent")
    check("and opens again", "damaged" not in message and await calc.js("primeLite.machine().saveDisk().length") > 18, repr(message))
    message = await reload_with('{ pages: new Blob(["damaged"]), disk: new Uint8Array(40) }')
    kept = await calc.js(STORED)
    await calc.touch(160, 120, 3)
    check("with files that cannot be read either it is kept, and the page says so",
          "could not be opened. It is kept, and this one is not saved." in message and await calc.js(STORED) == kept, repr(message))
    await calc.page.locator("#settings-link").click()
    await calc.page.locator("#reset").click()
    await calc.ready()
    await calc.touch(160, 120, 1)
    check("only New Calculator puts another in its place", await calc.saved() and await calc.js(STORED) != kept)
    message = await reload_with('{ build: "another" }')
    await calc.shot("other-version")
    await calc.touch(160, 120, 1)
    check("another version's session is not opened: a new calculator, and the page says why",
          "saved by another version of this page. It is kept, and this one is not saved." in message
          and not same(before, await calc.screen(), BODY), repr(message))
    kept = await calc.js(STORED)
    await calc.page.locator("#settings-link").click()
    async with calc.page.expect_download() as download:
        await calc.page.locator("#reset").click()
    file = Path(await (await download.value).path()).read_bytes()
    check("New Calculator makes it a file first", file.startswith(b"PRIMESTATE1\n") and b'"build":"another"' in file[:400], repr(file[:120]))
    await asyncio.sleep(1)
    await calc.ready()
    await calc.touch(160, 120, 1)
    stored = None
    for _ in range(30):
        stored = await calc.js("""new Promise(done => {
            const open = indexedDB.open(`prime-lite:${location.pathname}`, 1);
            open.onsuccess = () => {
              const get = open.result.transaction("state").objectStore("state").get("current");
              get.onsuccess = () => { done(get.result?.build); open.result.close(); };
            };
          })""")
        if stored == await calc.js("primeLite.build"):
            break
        await asyncio.sleep(1)
    check("and then a new one is in its place", await calc.js(STORED) != kept and stored == await calc.js("primeLite.build"), str(stored))

    # New Calculator starts over.
    await calc.page.locator("#settings-link").click()
    await calc.page.locator("#reset").click()
    await calc.ready()
    fresh = await calc.screen()
    await calc.shot("new")
    check("New Calculator starts over", not same(before, fresh, BODY))
    await browser.close()


async def main():
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("browsers", nargs="*", default=["chromium", "firefox"])
    parser.add_argument("--shots", type=Path)
    arguments = parser.parse_args()
    if arguments.shots:
        arguments.shots.mkdir(parents=True, exist_ok=True)
    async with async_playwright() as playwright:
        for name in arguments.browsers or ["chromium", "firefox"]:
            try:
                await session(playwright, name, arguments.shots)
            except Exception as error:
                check(f"{name} session ran to the end", False, repr(error)[:600])
    print(f"{len(FAILURES)} failed" if FAILURES else "all passed")
    sys.exit(bool(FAILURES))


if __name__ == "__main__":
    asyncio.run(main())
