#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-2.0-or-later
"""Browser tests of build/39gii.html, with your own firmware.sb (Chromium and Firefox).

    python3 hp39gii/tests/page_test.py [chromium] [firefox] --firmware firmware.sb [--page PAGE] [--shots DIR]

PAGE is a page built without a firmware (by default build/39gii-nofw.html, from
build.py 39gii --no-firmware). Without
--firmware only what needs none is tested. --included PAGE also tests a page
built with the firmware inside.
"""
import argparse
import asyncio
import hashlib
import json
import sys
import tempfile
import time
from pathlib import Path

from playwright.async_api import async_playwright

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "site/tests"))
from served import mark, site  # noqa: E402
sys.path.insert(0, str(ROOT / "lite/tools"))
from drop import drop  # noqa: E402
ON, SHIFT, ALPHA, ENTER, UP, RIGHT, LEFT, DOWN = 46, 41, 36, 50, 9, 10, 14, 15
failures = []
untested = []   # what this run left out


def check(what, good, detail=""):
    print(f"{'ok   ' if good else 'FAIL '} {what}" + (f" — {detail}" if detail else ""), flush=True)
    if not good:
        failures.append(what)


def without_icon(pixels):
    """The screen but for the icon that blinks in the middle of a new calculator's
    first screen (the core draws it)."""
    return [value for i, value in enumerate(pixels) if not (110 <= i % 256 < 146 and 46 <= i // 256 < 82)]


# every row of keys has one baseline for its black legends and one for its blue and orange ones, measured in the
# painted pixels under each word's first letter (the face file says where that is)
LOWEST = """(marks) => {
  const c = document.getElementById('face'), g = c.getContext('2d'), s = c.width / marks.width;
  const is = [(r, g_, b) => r < 80 && g_ < 80 && b < 80, (r, g_, b) => b > r + 45, (r, g_, b) => r > b + 55];
  return marks.list.map(([code, color, x0, x1, top, base]) => {
    const x = Math.round(x0 * s), y = Math.round((top - 10) * s), w = Math.max(1, Math.round((x1 - x0) * s)), h = Math.round((base + 13) * s) - y;
    const d = g.getImageData(x, y, w, h).data;
    for (let row = h - 1; row >= 0; --row)
      for (let i = 0; i < w; ++i) { const k = 4 * (row * w + i); if (is[color](d[k], d[k + 1], d[k + 2])) return [(y + row + 1) / s, lite.keys().find((k) => k.code === code).y]; }
    return null;
  });
}"""
# where the black ink of an operator sign is, top and bottom: around the middle of the capitals, not on their line
SIGN = """(marks) => {
  const c = document.getElementById('face'), g = c.getContext('2d'), s = c.width / marks.width;
  return marks.list.map(([code, x0, x1, middle]) => {
    const x = Math.round(x0 * s), y = Math.round((middle - 28) * s), w = Math.max(1, Math.round((x1 - x0) * s)), h = Math.round(56 * s);
    const d = g.getImageData(x, y, w, h).data, rows = [];
    for (let row = 0; row < h; ++row)
      for (let i = 0; i < w; ++i) { const k = 4 * (row * w + i); if (d[k] < 80 && d[k + 1] < 80 && d[k + 2] < 80) { rows.push((y + row + .5) / s); break; } }
    return [(rows[0] + rows[rows.length - 1]) / 2, lite.keys().find((k) => k.code === code).y];
  });
}"""


async def baselines(calc, face):
    """What is wrong with the rows of legends on the face now painted, or nothing."""
    lines = (ROOT / "hp39gii/faces" / face).read_text(encoding="utf-8").split("\n")
    width = next(float(line.split()[1]) for line in lines if line.startswith("size "))
    marks = [line.split(" ", 9)[2:] for line in lines if line.startswith("# legend ")]
    got = await calc.js(LOWEST, {"width": width, "list": [[int(m[0]), int(m[2]), *map(float, m[3:7])] for m in marks]})
    rows = {}
    for m, at in zip(marks, got):
        if at is None:
            return f"no ink for {m[7]} on key {m[0]}"
        rows.setdefault((at[1], int(m[0]) < 16, m[1]), []).append((at[0], m[7]))
    # design units: rounded letters reach a little below the line
    bad = [f"{line}: " + ", ".join(f"{word} {y:.1f}" for y, word in row) for (_, _, line), row in rows.items()
           if max(row)[0] - min(row)[0] > 3.5]
    signs = [line.split(" ", 7)[2:] for line in lines if line.startswith("# sign ")]
    where = await calc.js(SIGN, {"width": width, "list": [[int(m[0]), *map(float, m[1:4])] for m in signs]})
    checked = 0
    for m, (center, row) in zip(signs, where):
        line = [y for y, _ in rows.get((row, int(m[0]) < 16, "black"), [])]
        if line:
            checked += 1
            if not center < min(line) - 8:
                bad.append(f"sign {m[5]} sits low: {center:.1f}, line {min(line):.1f}")
    if len(marks) < 60 or checked < 4:
        bad.append(f"only {len(marks)} legends and {checked} signs checked")
    return "; ".join(bad)


async def painted(shown, face, width):
    """The screen's place on the face and the rows of legends; `width` is the face's, in its own units."""
    # The LCD has the size of the screen as the face measured it (not of the engine's
    # smaller box of whole dots), and one canvas pixel for each of the window's.
    lcd = await shown.js("""() => { const l = document.querySelector('#lcd'), r = l.getBoundingClientRect();
        const f = document.querySelector('#face').getBoundingClientRect();
        return [r.width / f.width, l.width, r.width * devicePixelRatio, l.height, r.height * devicePixelRatio]; }""")
    check(f"{face}: the LCD fills its place on the face", abs(lcd[0] / (902.2 / width) - 1) < .01, str(lcd))
    check(f"{face}: the LCD is not resampled by the browser",
          abs(lcd[1] - lcd[2]) < 1.5 and abs(lcd[3] - lcd[4]) < 1.5, str(lcd))
    wrong = await baselines(shown, face)
    check(f"{face}: each row of legends on one line", not wrong, wrong)


async def landscape(browser, address):
    """The landscape face, which only the web site has."""
    async with await browser.new_context(viewport={"width": 1100, "height": 1300}, device_scale_factor=2) as context:
        shown = await Page(context, address).open()
        await shown.running()
        await shown.page.click("#rotate")
        await shown.wait(1)
        size = await shown.js("() => [document.querySelector('#face').width, document.querySelector('#face').height]")
        check("Rotate shows the landscape face", size[0] > size[1], str(size))
        await painted(shown, "39gii-wide.face", 2343)
        check("no page error in landscape", not shown.errors, str(shown.errors[:3]))


class Page:
    def __init__(self, context, page_path):
        self.context, self.path, self.errors = context, page_path, []

    async def open(self):
        self.page = await self.context.new_page()
        self.page.on("pageerror", lambda error: self.errors.append(str(error)))
        self.page.on("console", lambda m: self.errors.append(m.text) if m.type == "error" else None)
        self.accept = lambda dialog: asyncio.ensure_future(dialog.accept())
        self.page.on("dialog", self.accept)
        await self.page.goto(self.path if isinstance(self.path, str) else self.path.resolve().as_uri())
        await self.page.wait_for_function("() => window.lite")
        return self

    async def js(self, expression, argument=None):
        # The browser sets no limit of its own: a page that hangs would hold the test for ever.
        try:
            return await asyncio.wait_for(self.page.evaluate(expression, argument), 240)
        except asyncio.TimeoutError:
            raise RuntimeError(f"no answer from the page in 240 s: {expression[:120]} {str(argument)[:60]}") from None

    async def wait(self, seconds):
        await self.page.wait_for_timeout(seconds * 1000)

    async def running(self):
        await self.page.wait_for_function(
            "() => document.querySelector('#stage').dataset.running !== undefined && !lite.booting()", timeout=90000)
        await self.wait(.5)

    async def start(self, firmware):
        await self.page.set_input_files("#firmware-file", str(firmware))
        await self.running()

    async def reload(self):
        await self.page.reload()
        await self.page.wait_for_function("() => window.lite")
        await self.running()

    async def screen(self):
        return await self.js("() => lite.pixels()")

    async def press(self, *codes, wait=.35):
        for code in codes:
            await self.js("code => lite.press(code)", code)
            await self.wait(wait)

    async def spot(self, code):
        """Where a key is on the window: the middle of its box."""
        return await self.js("""code => {
            const face = document.querySelector('#face'), r = face.getBoundingClientRect();
            const k = lite.keys().find(k => k.code === code);
            return [r.left + (k.x + k.w / 2) * r.width / face.width, r.top + (k.y + k.h / 2) * r.height / face.height];
        }""", code)

    async def click(self, code, wait=.35, hold=60):
        await self.page.mouse.click(*await self.spot(code), delay=hold)
        await self.wait(wait)

    async def settle(self):
        """A new calculator shows an icon over the language list until a key is
        pressed, and that press goes with it (the core does this): press one."""
        await self.press(DOWN, wait=1)

    async def shows(self, expected, tries=30):
        """Whether the screen comes to be the expected one: a cursor blinks, and an
        icon blinks over the middle of the first screen."""
        for _ in range(tries):
            if without_icon(await self.screen()) == without_icon(expected):
                return True
            await self.wait(.07)
        return False

    async def leaves(self, was):
        """Whether the screen comes to be another one: on a busy computer a key can take a second or two."""
        for _ in range(100):
            if without_icon(await self.screen()) != without_icon(was):
                return True
            await self.wait(.07)
        return False

    async def saved(self):
        await self.wait(.2)
        await self.page.wait_for_function("() => !lite.unsaved()", timeout=15000)


async def without_firmware(browser, page_path, work, shots=None):
    async with await browser.new_context(viewport={"width": 480, "height": 900}) as context:
        calc = await Page(context, page_path).open()
        await calc.page.wait_for_selector("#loader", state="visible")
        check("asks for a firmware", "firmware.sb" in await calc.page.inner_text("#loader"))
        await calc.page.wait_for_selector("#stage[data-ready]")
        icons = await calc.js(ICONS)
        check("the page sets its icon at load: 16, 32 and 64 px pictures with something drawn",
              [i["width"] for i in icons] == [16, 32, 64] and all(i["png"] and i["drawn"] > i["width"] and i["colors"] > 2 for i in icons), str(icons))
        async with await browser.new_context(viewport={"width": 1100, "height": 1300}, device_scale_factor=2) as large:
            shown = await Page(large, page_path).open()
            await shown.page.wait_for_selector("#stage[data-ready]")
            # Compact takes out part of the space between the screen and the F1-F6 keys
            gap = """() => { const f = document.querySelector('#face'), r = f.getBoundingClientRect();
                const l = document.querySelector('#lcd').getBoundingClientRect(), k = lite.keys().find(k => k.code === 0);
                return (r.top + k.y * r.width / f.width - l.bottom) / (k.h * r.width / f.width); }   // in key heights"""
            before = await shown.js(gap)
            await shown.page.click("#compact-button")
            await shown.wait(.5)
            after = await shown.js(gap)
            check("Compact takes part of the space between the screen and F1-F6 out", 0 < after < .75 * before, f"{before:.3f} -> {after:.3f}")
            check("but leaves some of it", after > .3 * before, f"{before:.3f} -> {after:.3f}")
            if shots:
                await shown.page.screenshot(path=shots / "39gii-compact.png")
            await shown.page.click("#compact-button")
            await shown.wait(.5)
            await painted(shown, "39gii.face", 1218)
        junk = work / "junk.sb"
        junk.write_bytes(b"not a firmware" * 100)
        await calc.page.set_input_files("#firmware-file", str(junk))
        await calc.wait(1)
        message = await calc.page.inner_text("#loader-status")
        check("refuses a file that is not a firmware", "not a firmware" in message, message)
        codes = [int(line.split("\t")[0]) for line in
                 (ROOT / "hp39gii/data/keys.tsv").read_text().splitlines() if line[:1].isdigit()]
        boxes = await calc.js("() => lite.keys()")
        check("has every key of data/keys.tsv once", sorted(k["code"] for k in boxes) == codes)
        wrong = await calc.js("""() => lite.keys().filter(k => {
            const x = k.x + k.w / 2, y = k.y + k.h / 2;
            const hits = lite.keys().filter(o => x >= o.x && y >= o.y && x < o.x + o.w && y < o.y + o.h);
            const away = o => Math.hypot((x - o.x - o.w / 2) / o.w, (y - o.y - o.h / 2) / o.h);
            return hits.sort((a, b) => away(a) - away(b))[0].code !== k.code;
        }).map(k => k.code)""")
        check("the middle of every key is that key's", not wrong, str(wrong))
        check("no page error", not calc.errors, str(calc.errors))


async def pad(browser, page_path, firmware):
    """The language list: the cursor pad moves the highlight, by mouse on the face. Each press must move it. That Up
    undoes Down is only so for short presses: a key held for 0.4 s repeats, and a busy computer can take that long
    to let the mouse go. Then that part is tried again."""
    for _ in range(6):
        async with await browser.new_context(viewport={"width": 480, "height": 900}) as context:
            calc = await Page(context, page_path).open()
            await calc.page.wait_for_selector("#loader", state="visible")
            await calc.start(firmware)
            await calc.settle()
            first = await calc.screen()
            await calc.js("""() => {
                let down;
                window.held = 0;
                addEventListener("pointerdown", () => { down = performance.now(); }, true);
                addEventListener("pointerup", () => { held = Math.max(held, performance.now() - down); }, true);
            }""")
            await calc.click(DOWN, hold=0)
            down = await calc.leaves(first)
            await calc.wait(1)   # a repeat is over
            below = await calc.screen()
            await calc.click(UP, hold=0)
            up = await calc.leaves(below)
            back = await calc.shows(first, 100)
            held = await calc.js("() => held")
        if not (down and up) or back or held < 350:
            break
    check("the pad's Down and Up move the highlight", down and up and back,
          f"Down {down}, Up {up}, back {back}, held {held:.0f} ms at most")


async def with_firmware(browser, page_path, firmware, work, shots, name):
    async with await browser.new_context(viewport={"width": 480, "height": 900}, accept_downloads=True) as context:
        calc = await Page(context, page_path).open()
        await calc.page.wait_for_selector("#loader", state="visible")
        # Dropped on the page, as from a file manager.
        transfer = await calc.page.evaluate_handle("""data => {
            const transfer = new DataTransfer();
            transfer.items.add(new File([Uint8Array.from(atob(data), c => c.charCodeAt(0))], 'firmware.sb'));
            return transfer;
        }""", __import__("base64").b64encode(firmware.read_bytes()).decode())
        for kind in ("dragover", "drop"):
            await calc.page.dispatch_event("body", kind, {"dataTransfer": transfer})
        await calc.running()
        fresh = await calc.screen()
        await calc.settle()
        first = await calc.screen()
        check("a dropped firmware starts the calculator", sum(1 for v in first if v) > 1000)

        await calc.press(ENTER, wait=1.5)

        # The gray title bar is one solid gray.
        await calc.press(12, wait=1.5)
        row = await calc.js("""async () => {
            const image = new Image();
            image.src = lite.screen();
            await image.decode();
            const canvas = document.createElement('canvas');
            canvas.width = image.width; canvas.height = image.height;
            const paint = canvas.getContext('2d');
            paint.drawImage(image, 0, 0);
            const d = paint.getImageData(0, 4, 60, 1).data;
            return Array.from({ length: 60 }, (_, x) => d[4 * x] + ',' + d[4 * x + 1] + ',' + d[4 * x + 2]);
        }""")
        check("the title bar is solid gray", len(set(row)) == 1 and row[0] != "255,255,255", str(sorted(set(row))))
        await calc.press(11, wait=1)

        for key in ("7", "+", "8", "Enter"):
            await calc.page.keyboard.press(key)
            await calc.wait(.3)
        await calc.wait(1)
        typed = await calc.screen()
        for code in (32, 45, 33, ENTER):
            await calc.click(code)
        await calc.wait(1)
        both = await calc.screen()
        check("computer keys and clicks both type", typed != first and both != typed)
        if shots:
            await calc.page.screenshot(path=str(shots / f"{name}-typed.png"))

        await calc.saved()
        await calc.reload()
        check("saves by itself and comes back after a reload", await calc.shows(both))

        # Annunciators: SHIFT the left arrow (bit 0), ALPHA A..Z (bit 2).
        async def lit(want):
            for _ in range(40):
                value = await calc.js("() => lite.annunciators()") & 15
                if value == want:
                    break
                await calc.wait(.1)
            return value
        await calc.press(SHIFT, wait=.1)
        shift = await lit(1)
        await calc.press(SHIFT, wait=.1)
        await lit(0)
        await calc.press(ALPHA, wait=.1)
        alpha = await lit(4)
        shown = await calc.js("() => document.querySelectorAll('#ann g.on').length")
        await calc.press(ALPHA, wait=.3)
        await calc.press(ALPHA, wait=.3)
        check("annunciators follow SHIFT and ALPHA", shift == 1 and alpha == 4 and shown > 0 and await lit(0) == 0,
              f"{shift} {alpha} {shown}")

        # The battery is full after boot: the outline and four segments are lit and the segments fill the body of the outline.
        battery = await calc.js("""() => {
          const on = (n) => document.querySelector(`#ann g[data-ann="${n}"]`).classList.contains('on');
          const box = (n) => document.querySelector(`#ann g[data-ann="${n}"] path`).getBBox();
          const outline = box(6), first = box(7), last = box(9);
          const segments = [7, 8, 9].map(n => document.querySelector(`#ann g[data-ann="${n}"] path`).getAttribute('d')
                                  .match(/M/g).length).reduce((a, b) => a + b);
          return { lit: [6, 7, 8, 9].every(on), mask: lite.annunciators() & 0x3C0, segments,
                   right: (outline.x + 67) - (last.x + last.width), left: first.x - (outline.x + 8) };
        }""")
        check("the battery shows full: outline and four segments filling its body", battery["lit"] and battery["mask"] == 0x3C0
              and battery["segments"] == 4
              and 0 <= battery["right"] <= 6 and 0 <= battery["left"] <= 6, str(battery))

        # Contrast: Ctrl and - on the computer.
        glass = "() => getComputedStyle(document.querySelector('#glass')).backgroundColor"
        light = await calc.js(glass)
        await calc.page.keyboard.press("Control+-")
        await calc.page.keyboard.press("Control+-")
        await calc.wait(.3)
        check("Ctrl and - change the contrast", await calc.js("() => lite.contrast()") == 2
              and await calc.js(glass) != light)
        await calc.reload()
        check("the contrast is kept", await calc.js("() => lite.contrast()") == 2)

        # OFF and ON.
        before = await calc.screen()
        image = await calc.js("() => lite.screen()")
        await calc.press(SHIFT)
        await calc.press(ON, wait=1)
        ticks = await calc.js("() => lite.ticks()")
        await calc.wait(1)
        check("SHIFT ON/C switches off and stops the clock",
              await calc.js("() => lite.off()") and await calc.js("() => lite.ticks()") == ticks
              and await calc.js("() => lite.screen()") != image and await calc.js("() => lite.annunciators()") == 0)
        await calc.press(42)
        check("another key leaves it off", await calc.js("() => lite.off()"))
        await calc.click(ON, 1)
        check("ON/C brings the same screen back", not await calc.js("() => lite.off()") and await calc.shows(before))
        await calc.js("() => lite.idle()")
        await calc.wait(.3)
        off = await calc.js("() => lite.off()")
        await calc.press(ON, wait=1)
        check("idle off, and ON/C again", off and not await calc.js("() => lite.off()"))


        # State files.
        await calc.page.click("#settings-link")
        async with calc.page.expect_download() as download:
            await calc.page.click("#state-save")
        state = work / "state.39giistate"
        await (await download.value).save_as(str(state))
        await calc.page.click("#settings button:has-text('Close')")
        kept = await calc.screen()
        await calc.press(32, 33, wait=.5)
        await calc.page.click("#settings-link")
        await calc.page.set_input_files("#state-file", str(state))
        await calc.wait(1.5)
        check("Save State As and Open State", await calc.shows(kept))
        # The same file dropped on the page: opened after a yes.
        await calc.press(32, 33, wait=.5)
        before = await calc.screen()
        calc.page.remove_listener("dialog", calc.accept)   # here the answer is given by drop
        asked = await drop(calc.page, state, False)
        check("a dropped state file asks first, and a no changes nothing", len(asked) == 1 and "replaces" in asked[0]
              and await calc.shows(before), str(asked))
        asked = await drop(calc.page, state, True)
        calc.page.on("dialog", calc.accept)
        check("after a yes it opens", len(asked) == 1 and await calc.shows(kept), f"{asked} {await calc.page.inner_text('#status')}")

        await calc.page.click("#settings-link")
        await calc.page.click("#reset")
        await calc.wait(1)
        await calc.running()
        check("New Calculator starts over and keeps the firmware",
              not await calc.page.is_visible("#loader")
              and await calc.shows(fresh))
        await calc.settle()
        # A held arrow repeats, and nothing goes on after it is let go.
        await calc.page.mouse.move(*await calc.spot(DOWN))
        await calc.page.mouse.down()
        await calc.wait(1.2)
        await calc.page.mouse.up()
        await calc.wait(.8)
        held = await calc.screen()
        await calc.wait(.8)
        stopped = await calc.shows(held)
        await calc.click(UP, .8)
        check("a held arrow repeats and stops", stopped and without_icon(held) != without_icon(first) and without_icon(await calc.screen()) != without_icon(first))
        # A held key rises; a held arrow moves the pad's button its way; both come back.
        picture = """code => {
            const k = lite.keys().find(k => k.code === code), c = document.querySelector('#face');
            // the middle of the cap, where only the legend is dark
            const d = c.getContext('2d').getImageData(k.x + k.w * .4, k.y + k.h * .22, k.w * .2, k.h * .56);
            let top = 0;
            while (top < d.height && !Array.from({ length: d.width }, (_, x) => 4 * (top * d.width + x))
                   .some(i => d.data[i] < 60 && d.data[i + 1] < 60 && d.data[i + 2] < 60)) top++;
            return [top, c.toDataURL()];
        }"""
        for code, what in ((32, "a held key rises"), (RIGHT, "the pad leans while an arrow is held")):
            at_rest = await calc.js(picture, code)
            await calc.page.mouse.move(*await calc.spot(code))
            await calc.page.mouse.down()
            await calc.wait(.3)
            down = await calc.js(picture, code)
            await calc.page.mouse.up()
            await calc.wait(.5)
            back = await calc.js(picture, code)
            good = down[1] != at_rest[1] and back[1] == at_rest[1] and (code != 32 or down[0] < at_rest[0])
            check(what, good, f"top of the ink {at_rest[0]} -> {down[0]}")
        await calc.page.mouse.move(0, 0)

        check("no page error", not calc.errors, str(calc.errors))


async def included(browser, page_path):
    async with await browser.new_context(viewport={"width": 390, "height": 760}) as context:
        calc = await Page(context, page_path).open()
        await calc.running()
        check("a page with the firmware inside starts by itself", not await calc.page.is_visible("#loader"))
        check("no page error", not calc.errors, str(calc.errors))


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

# the bottom line of Home's history, the half where a result is shown
RESULT = "() => lite.pixels().slice(78 * 256, 93 * 256).filter((_, i) => i % 256 >= 96)"

PROGRAM = """LOCAL I,acc:=0;
FOR I FROM 1 TO 100 DO
  acc:=acc+I;
END;
IF acc≥5000 AND acc≠7 THEN
  acc:=acc*1;
END;
RETURN acc;"""


async def speed(browser, page_path, firmware):
    """The speed setting, by the calculator's ticks and by the clock: check.py runs this part with nothing beside it."""
    async with await browser.new_context(viewport={"width": 900, "height": 1100}) as context:
        calc = await Page(context, page_path).open()
        await calc.start(firmware)
        await calc.settle()
        await calc.press(ENTER, wait=1.5)
        await calc.press(ON, wait=1)

        # A long loop keeps the processor busy: what it gets in a tick is the setting.
        async def choose(value):
            await calc.js("v => { const s = document.querySelector('#speed'); s.value = v; s.onchange(); }", value)
            await calc.wait(1)

        now = "() => [lite.executed(), lite.ticks(), performance.now()]"

        async def measure():
            first = await calc.js(now)
            await calc.wait(3)
            last = await calc.js(now)
            done, ticks, ms = (b - a for a, b in zip(first, last))
            return done / ticks / 10000, done / ms / 1000

        await calc.js("text => lite.paste(text)", "FOR K FROM 1 TO 100000000 DO END;\n")
        await calc.wait(2)
        rates = {}
        for value in ("25", "50", "200"):
            await choose(value)
            per_tick, per_second = await measure()
            rates[value] = per_second
            check(f"at {value} MIPS a tick has that many instructions", abs(per_tick / int(value) - 1) < .1, f"{per_tick:.1f}")
        # By the clock: never faster than set. A busy or slow computer can fall short of a
        # setting, so reaching it is only asked of one that has speed to spare.
        check("at 25 MIPS no more than 25 million instructions a second", rates["25"] < 25 * 1.15, str(rates))
        if rates["200"] > 35:
            check("and close to that many", rates["25"] > 25 * .8, str(rates))
        else:
            untested.append(f"the speed by the clock, on a computer this busy {rates}")
        await choose("auto")
        mips = await calc.js("() => lite.mips()")
        check("Automatic is no faster than the calculator's 80 MHz", 10 <= mips <= 80, str(mips))
        await choose("80")
        busy = "() => lite.calc().core.core39_busy()"
        at_work = await calc.js(busy)
        x, y = await calc.spot(ON)
        await calc.page.mouse.move(x, y)
        await calc.page.mouse.down()
        await calc.wait(.1)
        await calc.page.mouse.up()
        await calc.wait(3)
        check("ON stops a running program", at_work == 1 and await calc.js(busy) == 0)
        await calc.page.reload()
        await calc.page.wait_for_function("() => window.lite")
        await calc.running()
        check("the speed setting is kept", await calc.js("() => [document.querySelector('#speed').value, lite.mips()]") == ["80", 80])
        check("no page error in the speed test", not calc.errors, str(calc.errors))


async def pasting(browser, page_path, firmware, shots, engine):
    async with await browser.new_context(viewport={"width": 900, "height": 1100}) as context:
        calc = await Page(context, page_path).open()
        await calc.start(firmware)
        await calc.settle()
        await calc.press(ENTER, wait=1.5)
        await calc.press(ON, wait=1)

        async def paste(text, wait=1.5):
            await calc.js("text => lite.paste(text)", text)
            await calc.wait(wait)

        async def result(text):
            await paste(text + "\n", 2)
            return await calc.js(RESULT)

        # A new program EF, the cursor on the empty line between BEGIN and END.
        await calc.press(SHIFT, 42, 1, ALPHA, ALPHA, 21, 22, ENTER, ENTER, DOWN, DOWN)
        await paste(PROGRAM)
        status = await calc.page.inner_text("#status")
        check("paste says what it typed", status.startswith("Typed "), status)
        await calc.press(11, wait=1.5)
        ran = await result("EF()")
        check("a pasted program with a loop runs", ran == await result("5050"))
        check("and the comparison can tell results apart", ran != await result("5051"))
        # To the calculator a small e is Euler's number: the exponent of a pasted number is not one.
        for text, plain in (("1e-5", ".00001"), ("-1e-5", "-.00001"), ("1.5e-12", ".0000000000015"), ("2e3", "2000"), ("1e+5", "100000"),
                            ("123456789012e-10", "12.3456789012"), ("3-1e-5", "2.99999"), ("2*e-e-e", "0")):
            check(f"{text} pasted is {plain}", await result(text) == await result(plain))

        # Characters from the key faces and from the character table, small and capital letters:
        # the command line must look as it did when it was checked by eye (the firmware is pinned).
        async def command_line():
            seen = None
            for _ in range(8):  # both halves of the cursor's blink
                row = await calc.js("() => lite.pixels().slice(97 * 256, 114 * 256)")
                seen = row if seen is None else [max(pair) for pair in zip(seen, row)]
                await calc.wait(.2)
            return hashlib.sha256(bytes(seen)).hexdigest()[:16]

        for name, text, expected in (("characters of every kind", "#$%&'<>?@\\_`|~é ![]{}^π", "3a9a78a42d939d81"),
                                     ("small and capital letters", "aB cdEFg HIJ klm \"x\";:=,", "8da2fa48387e10e7")):
            await paste(text)
            seen = await command_line()
            check(f"{name} arrive as they are", seen == expected, seen)
            if shots:
                await calc.page.screenshot(path=shots / f"paste-{name.split()[0]}-{engine}.png")
            await calc.press(ON, wait=1)

        # Ctrl+V with the clipboard filled the way a person fills it.
        await calc.js("""() => { const box = document.createElement('textarea'); box.id = 'copy-from';
            box.value = '12*12\\n'; document.body.append(box); box.select(); }""")
        await calc.page.keyboard.press("Control+c")
        await calc.js("() => { document.querySelector('#copy-from').remove(); document.querySelector('#face').focus(); }")
        await calc.page.keyboard.press("Control+v")
        await calc.wait(3)
        pasted = await calc.js(RESULT)
        check("Ctrl+V types the clipboard", pasted == await result("144"))

        # The minus key takes Ans in an empty entry; the text does not mean that. (The calculator reads -2^2 as (-2)^2.)
        async def number(text):
            await paste(text + "\n", 2)
            return await calc.js(RESULT)
        numbers = {meant: await number(meant) for meant in ("0-5", "5", "0-3", "3", "2")}
        check("the numbers can be told apart", len({str(seen) for seen in numbers.values()}) == len(numbers))
        for before, text, meant in (("", "-5", "0-5"), ("", "-2^2+1", "5"), ("", "-(2^2)+1", "0-3"), ("", " -5", "0-5"),
                                    ("7", "-5", "2"), ("", "8\n-5", "0-5")):
            await number("7")
            if before:
                await calc.press(32)
            check(f"{text!r} pasted after {before or 'nothing'} is {meant}", await number(text) == numbers[meant])
        await calc.press(SHIFT, 42, 1, ALPHA, ALPHA, 21, 23, ENTER, ENTER, DOWN, DOWN)
        await paste("RETURN 9\n-4;")
        await calc.press(11, wait=1.5)
        check("a minus that starts a line of a program stays a minus", await result("EG()") == await result("5"))

        # As a program file from the web comes: a byte order mark, CRLF, the arrow people write for STO,
        # the minus sign.
        await paste("\ufeff7►A\r\n", 2)
        got = await result("A−2")
        check("► stores and − subtracts", got == await result("5") and got != await result("6"))
        await paste("τυηει39ǤΣΩαω")
        seen = await command_line()
        check("Greek and other letters come from the character table", seen == "784ca22e9a435a80", seen)
        if shots:
            await calc.page.screenshot(path=shots / f"paste-greek-{engine}.png")
        status = await calc.page.inner_text("#status")
        check("and none is left out", "could not" not in status.lower(), status)
        await calc.press(ON, wait=1)

        await paste("7€∫7", 2)
        status = await calc.page.inner_text("#status")
        check("says what has no way in", "€" in status and "∫" in status, status)
        await calc.press(ON, wait=1)

        await calc.js("() => { lite.paste('1+'.repeat(400)); }")
        await calc.wait(.5)
        await calc.page.keyboard.press("Escape")
        await calc.wait(1)
        status = await calc.page.inner_text("#status")
        check("Esc stops a paste", status.startswith("Stopped after"), status)
        await calc.press(ON, wait=1)

        # Reset calculator right after storing something: nothing is stuck, so nothing is lost.
        await paste("B:=42\n", 2)
        await calc.page.click("#settings-link")
        await calc.page.click("#restart")   # the page accepts the question
        await calc.wait(3)
        await calc.running()
        kept = await result("B+1")
        check("Reset calculator at once keeps what was just stored", kept == await result("43") and kept != await result("1"))
        await calc.press(ON, wait=1)

        async def reset():
            await calc.page.click("#settings-link")
            await calc.page.click("#restart")
            await calc.wait(5)
            await calc.running()

        await paste("C:=43\n", 3)
        await calc.wait(3)
        await reset()
        check("Reset calculator a while after storing keeps it", await result("C") == await result("43"))
        await calc.press(ON, wait=1)
        await paste("C:=44\n", 2)
        await reset()
        await calc.page.reload()
        await calc.running()
        await calc.settle()
        check("a reload straight after Reset keeps what was stored", await result("C") == await result("44"))
        await calc.press(ON, wait=1)

        # Reset calculator after a program that never ends: the calculator is offered it, and keeps what was stored (A is 7).
        await paste("D:=9;WHILE 1 DO END;\n", 2)
        came = False
        for _ in range(120):
            if await calc.js("() => !document.querySelector('#reset-now').hidden"):
                came = True
                break
            await calc.wait(.5)
        check("a calculator lost in WHILE 1 DO END offers Reset calculator", came)
        began = await calc.js("() => Date.now()")
        await calc.press(32)      # a key it does not read does not make it a frozen one
        await calc.wait(3)
        await calc.saved()
        kept = await calc.js("""() => Number(document.querySelector('#stage').dataset.saved)""")
        check("and is saved while it runs", kept > began and "not being saved" not in await calc.page.inner_text("#status"), f"{kept - began} ms")
        if shots:
            await calc.page.screenshot(path=shots / f"reset-offered-{engine}.png")
        await calc.page.click("#reset-now")   # the page accepts the question
        await calc.wait(3)
        await calc.running()
        check("and after it the offer is gone", await calc.js("() => document.querySelector('#reset-now').hidden"))
        await calc.press(ON, wait=1)
        kept = await result("A−2")
        check("Reset calculator keeps what was stored", kept == await result("5") and kept != await result("6"))
        check("and what the program stored before it was lost", await result("D+1") == await result("10"))
        await calc.press(ON, wait=1)

        # The same on a computer that is busy with something else: the calculator gets no time in the first 6 s of the reset.
        await paste("D:=19;WHILE 1 DO END;\n", 2)
        for _ in range(120):
            if await calc.js("() => !document.querySelector('#reset-now').hidden"):
                break
            await calc.wait(.5)
        await calc.js("""() => { const slow = lite.calc(), frame = slow.frame.bind(slow), end = performance.now() + 6000;
            window.held = 0;
            slow.frame = () => { if (performance.now() >= end) return frame(); window.held++; return false; }; }""")

        async def reset_ended():
            for _ in range(240):
                if await calc.js("() => !document.querySelector('#restart').disabled"):
                    break
                await calc.wait(.25)
            await calc.running()
            await calc.settle()

        async def d_is_19():
            got, want, other = await result("D+1"), await result("20"), await result("21")
            await calc.press(ON, wait=1)
            return got == want and got != other

        await calc.page.click("#reset-now")
        await reset_ended()
        held = await calc.js("() => window.held")
        check("Reset on a busy computer keeps what the program stored", held > 20 and await d_is_19(),
              f"{held} frames without time, {await calc.page.inner_text('#status')!r}")
        await calc.js("() => lite.idle()")
        off = await calc.js("() => lite.off()")
        await calc.page.click("#settings-link")
        await calc.page.click("#restart")
        await reset_ended()
        check("Reset of a calculator that is off ends, and keeps what was stored", off and await d_is_19(),
              f"off {off}, {await calc.page.inner_text('#status')!r}")

        await calc.page.reload()
        await calc.page.wait_for_function("() => window.lite")
        await calc.running()

        # A paste alone, with no key pressed on this page since it was loaded, is saved as typing is.
        before = await calc.js(RESULT)
        pasted = await result("4321")
        await calc.wait(2.5)
        await calc.reload()
        check("what was pasted with no key pressed before it is still there after a reload",
              pasted != before and await calc.js(RESULT) == pasted)

        # A paste still typing when the calculator is replaced stops: it was meant for the one that went.
        await calc.js("() => { lite.paste('1+'.repeat(5000)); }")
        await calc.wait(.5)
        typing = await calc.js("() => document.querySelector('#paste').getAttribute('aria-pressed')")
        await calc.page.click("#settings-link")
        await calc.page.click("#reset")   # New Calculator; the page accepts the question
        await calc.wait(1.5)
        after = await calc.js("() => document.querySelector('#paste').getAttribute('aria-pressed')")
        check("New Calculator stops a paste that is still typing", typing == "true" and after == "false", f"{typing} then {after}")
        await calc.running()
        check("no page error", not calc.errors, str(calc.errors))
        # A calculator that stops while something else runs it (a paste does) is reported like one that stops in a frame.
        await calc.js("() => { lite.calc().alive = false; }")
        await calc.wait(.5)
        status = await calc.page.inner_text("#status")
        check("a calculator that stopped outside a frame is reported", "stopped with an error" in status, status)


HELD_PROGRAM = """LOCAL c:=0;
WHILE ISKEYDOWN(9)==0 DO
END;
WHILE ISKEYDOWN(9) DO
  c:=c+1;
END;
RETURN c;"""


# The picture of the highlighted line only: the firmware does not write the title again while a key is held, and it
# can leave another line half drawn.
HIGHLIGHT = """() => {
  const p = lite.pixels(), dark = Math.max(...p);
  let h = 1;
  for (let y = 16; y < 104; y++) if (p[y * 256 + 200] === dark) for (let x = 0; x < 150; x++) h = Math.imul(h ^ p[y * 256 + x], 16777619);
  return h;
}"""


async def places(browser, page_path, firmware, engine, shots):
    """A paste is refused where the calculator shows a list or a menu, and types what the keys do everywhere else."""
    home = [ON, ON, 11, ON]
    listed = "The calculator shows a list, not a text field. Nothing was typed."
    menu = "The calculator shows a message or a menu. Close it first; nothing was typed."
    program, notes, apps, memory = [SHIFT, 42], [SHIFT, 47], [12], [SHIFT, 31]
    refused = {
        "Program Catalog": (program, listed), "Program Catalog, Other": ([*program, 2], listed), "Note Catalog, empty": (notes, listed),
        "Application Library": (apps, listed), "Lists": ([SHIFT, 32], listed), "Matrices": ([SHIFT, 37], listed),
        "Memory Manager": (memory, listed), "its programs": ([*memory, DOWN, 5], listed),
        "Program Catalog, Shift on": ([*program, SHIFT], listed), "Program Catalog, Alpha on": ([*program, ALPHA], listed),
        "Program Catalog, Alpha locked": ([*program, ALPHA, ALPHA], listed), "Program Catalog, Alpha locked and Shift": ([*program, ALPHA, ALPHA, SHIFT], listed),
        "Lists, Shift on": ([SHIFT, 32, SHIFT], listed), "Lists, Alpha locked": ([SHIFT, 32, ALPHA, ALPHA], listed),
        "Vars": ([16], menu), "Vars, App": ([16, 1], menu), "Math": ([17], menu), "Math, Units": ([17, 1], menu),
        "Math, Catalog": ([17, 3], menu), "program commands": ([SHIFT, 17], menu), "Views": ([13], menu),
        "Characters": ([SHIFT, 16], menu), "a choice opened": ([SHIFT, 11, 1], menu), "Sort over the applications": ([*apps, 2], menu),
        "the editor's templates": ([*program, ENTER, 5], menu),
    }
    taken = {
        "Home": [], "Home, an entry begun": [44, 45], "Home, history selected": [UP], "Symbolic view": [6], "Numeric view": [8],
        "Plot Setup": [SHIFT, 7], "Num Setup": [SHIFT, 8], "a list's cell": [SHIFT, 32, ENTER], "a matrix's cell": [SHIFT, 37, ENTER],
        "a new program's name": [*program, 1], "a new note's name": [*notes, 1],
        "the program editor": [*program, ENTER],
        "a statistics column": [8], "a field of Inference": [8],  # with the application started before
    }
    # The keys from the language the list offers first.
    for language, choose, everything in (("English", [UP], True), ("Français", [DOWN], False), ("中文", [DOWN] * 4, False)):
        async with await browser.new_context(viewport={"width": 900, "height": 1100}) as context:
            calc = await Page(context, page_path).open()
            await calc.start(firmware)
            await calc.settle()

            async def go(keys):
                """These keys, each once the calculator has dealt with the one before; faster than its clock."""
                await calc.js("""keys => { const { core } = lite.calc(); for (const key of keys) {
                    core.core39_key(key); core.core39_run_ticks(40); } }""", keys)

            async def screen():
                """The picture without the cursor's blink."""
                return await calc.js("""() => { const { core } = lite.calc(); let seen = lite.pixels();
                    for (let i = 0; i < 12; i++) { core.core39_run_ticks(10); const now = lite.pixels(); seen = seen.map((v, at) => Math.max(v, now[at])); }
                    return seen; }""")

            async def paste(text):
                await calc.js("text => lite.paste(text)", text)
                await go([])
                return await calc.page.inner_text("#status")

            async def shot(name):
                if shots:
                    await calc.page.screenshot(path=shots / f"place-{language}-{name}-{engine}.png")

            async def refuses(name, message, text="12\n34\n56"):
                before = await screen()
                status = await paste(text)
                same = await screen() == before
                check(f"{language}, {name}: a paste is refused and changes nothing",
                      status == message and same, status)
                await shot(name)

            await go([*choose, 5])
            await calc.js("() => lite.calc().core.core39_run_ticks(700)")
            for name, (keys, message) in refused.items():
                await go([*home, *keys])
                await refuses(name, message)
            await go([*home, *[44, ENTER] * 8])  # a history that looks the same after one more
            for name, keys in taken.items():
                if not everything and name not in ("Home", "Symbolic view", "a new program's name", "a list's cell", "the program editor"):
                    continue
                if name in ("a statistics column", "a field of Inference"):
                    await go([*home, *apps, DOWN, DOWN, ENTER])
                await go([*home, *keys])
                before = await screen()
                await go([42, 43])
                by_keys = await screen()
                if name == "the program editor":  # what is typed stays there
                    await go([20, 20])
                else:
                    await go([*home, *keys])
                status = await paste("12")
                check(f"{language}, {name}: a paste types what the keys do",
                      status.startswith("Typed 2 ") and by_keys != before and await screen() == by_keys, status)
                await shot(name)
                if name == "the program editor":
                    await go([20, 20])

            # A line of the paste that opens a list ends it, and one that opens a choice.
            for view, name in ((-7, "Program Catalog"), (-6, "Lists"), (-4, "Application Library")):
                await go(home)
                await paste(f"STARTVIEW({view})\n")
                opened = await screen()
                await go(home)
                status = await paste(f"STARTVIEW({view})\n34\n56")
                same = await screen() == opened
                check(f"{language}: a line that opens the {name} stops the paste",
                      status.startswith("The calculator shows a list, not a text field. Stopped after") and same, f"{status} same {same}")
                await shot(f"opened{view}")
                await refuses(f"{name} opened by a paste", listed)
            async def write(letter, lines):
                await go([*home, *program, 1, ALPHA, ALPHA, 21, letter, ENTER, ENTER, DOWN, DOWN])
                await paste(lines)
                await go(home)
            await write(22, 'CHOOSE(A,"T","U","V");')
            await go(home)
            status = await paste("EF()\n34\n56")
            check(f"{language}: a line that opens a choice stops the paste", status.startswith("The calculator shows a message or a menu. Close it first. Stopped after"), status)
            await shot("stopped")
            await go(home)
            if everything:
                await write(23, 'INPUT(B,"T","L","H",1);')
                await go(home)
                await paste("EG()\n")
                await go([42, 43])
                by_keys = await screen()
                await go([ON, ON, ON, 11, ON])
                await paste("EG()\n12")
                check("an input form takes the rest of a paste", await screen() == by_keys)
                await shot("input")
                # A program started from the catalog that reads the keys itself gets them.
                await write(24, "LOCAL K;\nK:=-1;\nWHILE K<0 DO K:=GETKEY; END;\nC:=K;")
                await go([*home, *program, 2])
                await refuses("Program Catalog, Other, over a program", listed)
                await go([*home, *program, 5])
                status = await paste("7")
                await go(home)
                await paste("C\n")
                await shot("keys")
                got = await calc.js(RESULT)
                await paste("32\n")
                check("a program started from the catalog that reads the keys gets a paste", status.startswith("Typed 1 ") and await calc.js(RESULT) == got, status)
                await go([ON, ON, *notes, 1, ALPHA, 21, ENTER, ENTER, 42])
                await go([*home, *notes])
                await refuses("Note Catalog with a note", listed)
                await go([*home, *notes, 2])
                await refuses("Note Catalog, Other", listed)

            # The same calculator from the browser's store.
            await go([*home, *program])
            await calc.wait(3)
            await calc.reload()
            await go([*home, *program])
            await refuses("Program Catalog after the page was opened again", listed)
            check(f"no page error ({language}, {engine})", not calc.errors, str(calc.errors))


async def held_arrow(browser, page_path, firmware, engine):
    """The firmware repeats a held arrow: after half a second, then five times a second. Nothing else may repeat it too.
    The steps through the seven languages are counted; the time is the calculator's own."""
    async def fresh(context):
        calc = await Page(context, page_path).open()
        await calc.start(firmware)
        await calc.settle()
        return calc
    rows = []
    async with await browser.new_context(viewport={"width": 480, "height": 900}) as context:
        calc = await fresh(context)
        for _ in range(7):
            rows.append(await calc.js(HIGHLIGHT))
            await calc.press(DOWN, wait=.8)
        check("the seven languages can be told apart", len(set(rows)) == 7 and await calc.js(HIGHLIGHT) == rows[0])
    # The core lets a key count as held for 10 ticks more, so the repeats at 50 and 70 ticks are in, the one at 90 is not.
    for name in ("mouse", "computer keyboard"):
        for what, least, most, meant in (("a short press is one step", 0, 35, 1), ("held for 0.7 s is three steps, as the firmware repeats", 64, 78, 3)):
            for _ in range(8):
                async with await browser.new_context(viewport={"width": 480, "height": 900}) as context:
                    calc = await fresh(context)
                    if name == "mouse":
                        await calc.page.mouse.move(*await calc.spot(DOWN))
                    start = await calc.js("() => lite.ticks()")
                    await (calc.page.mouse.down() if name == "mouse" else calc.page.keyboard.down("ArrowDown"))
                    await calc.page.wait_for_function("end => lite.ticks() >= end", arg=start + least)
                    await (calc.page.mouse.up() if name == "mouse" else calc.page.keyboard.up("ArrowDown"))
                    held = await calc.js("() => lite.ticks()") - start
                    await calc.wait(1)
                    seen, errors = await calc.js(HIGHLIGHT), calc.errors
                if held <= most:   # else a busy computer let go late: again
                    break
            steps = rows.index(seen) if seen in rows else None
            check(f"{name}: {what}", steps == meant and held <= most and not errors, f"held {held} ticks: {steps} steps {errors or ''} ({engine})")


async def held_keys(browser, page_path, firmware, engine):
    """A program that polls ISKEYDOWN(9) (Up) sees the key for as long as it is held, whether it is held on the computer's
    keyboard (with its repeats) or with the mouse, and stops seeing it on release. Tunnel moves this way."""
    async with await browser.new_context(viewport={"width": 900, "height": 1100}) as context:
        calc = await Page(context, page_path).open()
        await calc.start(firmware)
        await calc.settle()
        await calc.press(ENTER, wait=1.5)
        await calc.press(ON, wait=1)
        await calc.press(SHIFT, 42, 1, ALPHA, ALPHA, 27, 19, ENTER, ENTER, DOWN, DOWN)
        await calc.js("text => lite.paste(text)", HELD_PROGRAM)
        await calc.wait(2)
        await calc.press(11, wait=1.5)
        busy = "() => lite.calc().core.core39_busy()"
        ticks = "() => lite.ticks()"

        async def start():
            await calc.js("text => lite.paste(text)", "KD()\n")
            for _ in range(60):  # typed, entered, compiled: then it spins, waiting for the key
                await calc.wait(.25)
                if await calc.js(busy):
                    break
            await calc.wait(.5)
            return await calc.js(busy)

        async def watch(name, down, up, more=()):
            check(f"{name}: the program waits for the key", await start() == 1)
            first = await calc.js(ticks)
            await down()
            for extra in more:
                await extra()
            for _ in range(5):
                await calc.wait(.3)
                for extra in more:
                    await extra()
            seen = await calc.js(ticks) - first
            check(f"{name}: held for 1.5 s, still seen", await calc.js(busy) == 1 and seen >= 100, f"{seen} ticks")
            await up()
            await calc.wait(1.2)
            check(f"{name}: stops being seen on release", await calc.js(busy) == 0)
            await calc.press(ON, wait=.5)

        keyboard = calc.page.keyboard
        await watch("computer keyboard", lambda: keyboard.down("ArrowUp"), lambda: keyboard.up("ArrowUp"),
                    more=(lambda: keyboard.down("ArrowUp"),))   # the computer's own repeat: another down while down
        mouse = calc.page.mouse
        x, y = await calc.spot(UP)

        async def press():
            await mouse.move(x, y)
            await mouse.down()
        await watch("mouse", press, lambda: mouse.up())
        check(f"no page error ({engine})", not calc.errors, str(calc.errors))


# About 15 seconds of work. (Not without anything between DO and END: such a loop does not end.)
LONG = "FOR Z FROM 1 TO 200000 DO 2+3; END;\n"


async def typed_ahead(browser, page_path, firmware, engine):
    """What is typed while the calculator works out something long is all there when it is done, in its order."""
    async with await browser.new_context(viewport={"width": 480, "height": 900}) as context:
        calc = await Page(context, page_path).open()
        await calc.start(firmware)
        await calc.settle()
        await calc.press(ENTER, wait=1.5)
        await calc.press(ON, wait=1)
        busy, keyboard = "() => lite.calc().core.core39_busy()", calc.page.keyboard
        # Each line goes on with the result of the one before, so a lost, doubled or misplaced key shows in the last ones.
        keys = "11223\n+44556\n*2\n+99001\n/7\n+12321\n*3\n-45654\n+78987\n*2\n-13579\n"

        async def type_all(delay):
            for name in keys:
                await keyboard.press("Enter" if name == "\n" else name, delay=delay)

        await type_all(120)
        await calc.wait(2)
        want = await calc.screen()
        await calc.press(ON, wait=.5)
        await calc.js("text => lite.paste(text)", LONG)
        for _ in range(60):
            await calc.wait(.25)
            if await calc.js(busy):
                break
        began = time.time()
        await type_all(20)
        waiting = await calc.js("() => [lite.calc().core.core39_busy(), lite.calc().core.core39_queued() + lite.calc().pending.length]")
        check(f"{len(keys)} keys typed during a long calculation wait ({engine})", waiting == [1, len(keys)] and len(keys) > 50, str(waiting))
        for _ in range(240):
            await calc.wait(.5)
            if not await calc.js("() => lite.calc().core.core39_busy() || lite.calc().core.core39_queued() + lite.calc().pending.length"):
                break
        else:
            raise RuntimeError("the calculation did not end")
        await calc.wait(2)
        print(f"      the calculation took {time.time() - began:.0f} s", flush=True)
        check(f"and are all there after it, in their order ({engine})", await calc.screen() == want)

        entry = "() => lite.pixels().slice(95 * 256, 111 * 256)"     # the line being typed
        idle = "() => !lite.calc().core.core39_running() && !lite.calc().core.core39_queued() && !lite.calc().pending.length"

        async def typed(text, delay):
            for name in text:
                await keyboard.press(name, delay=delay)

        async def matches(wanted):
            # The cursor blinks. Compare the whole entry with the same blink phase.
            for _ in range(12):
                if await calc.js(entry) == wanted:
                    return True
                await calc.wait(.15)
            return False

        async def slowly(text):
            await calc.press(ON, wait=.5)
            await typed(text, 120)
            await calc.wait(1)
            shown = await calc.js(entry)
            await calc.press(ON, wait=.5)
            return shown

        async def calculating():
            await calc.js("text => lite.paste(text)", LONG)
            for _ in range(60):
                await calc.wait(.25)
                if await calc.js(busy):
                    return

        async def until_idle():
            for _ in range(240):
                await calc.wait(.5)
                if await calc.js(idle):
                    break
            else:
                raise RuntimeError("the calculation did not end")
            await calc.wait(1)

        digits = "11223344556677889900"
        want, cleared = await slowly(digits), await slowly("42")
        # The core stores sixteen keys. Four more wait in the page when each save is made.
        await calculating()
        await typed(digits, 20)
        async with calc.page.expect_download() as download:
            await calc.js("() => document.getElementById('state-save').click()")
        state = await (await download.value).path()
        await calc.saved()
        check(f"both saves made with four keys still in the page ({engine})",
              await calc.js("() => lite.calc().pending.length") == 4)
        await calc.reload()
        await until_idle()
        check(f"reload keeps all twenty keys in order ({engine})", await matches(want))
        # The resumed program finished without any further input. Reloading must not start it again.
        await calc.saved()
        await calc.reload()
        check(f"the next reload opens the finished entry ({engine})", await calc.js(idle) and await matches(want))
        await calc.press(ON, wait=.5)
        await calc.page.set_input_files("#state-file", str(state))
        await calc.wait(1)
        await until_idle()
        check(f"the state file keeps all twenty keys in order ({engine})", await matches(want))
        await calc.press(ON, wait=.5)
        await calculating()
        await typed(digits, 20)
        await calc.press(SHIFT, ON, wait=.1)
        off = await calc.js("() => lite.off()")
        await calc.wait(1)
        await calc.press(ON, wait=.5)
        await until_idle()
        check(f"switched off with 20 keys waiting, and on again: they are there, and Shift is not lit ({engine})",
              off and await matches(want) and not await calc.js("() => lite.annunciators() & 1"), f"off {off}")
        await calc.press(ON, wait=.5)
        await calculating()
        await typed(digits, 20)
        await calc.press(ON, wait=.1)
        await typed("42", 20)
        await until_idle()
        now = await calc.js(entry)
        check(f"ON/C after 20 waiting keys clears them, in its turn ({engine})", await matches(cleared), "all are there" if now == want else "something else")
        await calc.press(ON, wait=.5)
        # Let the planner finish, then stop long before all the keys are typed.
        status = await calc.js("""async () => {
            const paste = lite.paste("A".repeat(150000));
            const stop = setTimeout(() => document.getElementById("paste").click(), 200);
            try { await paste; return document.getElementById("status").textContent; }
            catch (error) { return String(error); }
            finally { clearTimeout(stop); }
        }""")
        check(f"a paste of 150,000 letters starts and can be stopped ({engine})", status.startswith("Stopped after"), status)

        ones = "1" * 16
        followed = await slowly(ones + "5")
        await calculating()
        await typed(ones, 20)
        check(f"the core alone holds sixteen keys before Paste ({engine})",
              await calc.js("() => lite.calc().core.core39_queued() === 16 && !lite.calc().pending.length"))
        await calc.js("() => lite.paste('5')")
        await until_idle()
        check(f"Paste follows the sixteen keys with one 5 ({engine})", await matches(followed))
        await calc.press(ON, wait=.5)
        await calculating()
        await typed(ones, 20)
        await calc.press(SHIFT, wait=.1)
        check(f"Shift waits behind sixteen keys ({engine})", await calc.js("() => lite.calc().pending.length") == 1)
        await calc.js("() => lite.paste('5')")
        await until_idle()
        check(f"Paste clears the waiting Shift before typing 5 ({engine})", await matches(followed))
        await calc.press(ON, wait=.5)
        check(f"ON/C after Paste does not switch off ({engine})", not await calc.js("() => lite.off()"))
        check(f"no page error while typing ahead ({engine})", not calc.errors, str(calc.errors))


async def frozen(browser, page_path, firmware, engine):
    """A calculator that has frozen is not saved over the stored one."""
    async with await browser.new_context(viewport={"width": 480, "height": 900}) as context:
        calc = await Page(context, page_path).open()
        await calc.start(firmware)
        await calc.settle()
        await calc.press(ENTER, wait=1.5)
        await calc.press(32, 45, 33, ENTER)
        await calc.wait(1)
        # A calculator that has frozen is never saved over the stored one. The state of the running one, with the
        # processor sent to empty memory and its interrupts off, is what the hang in the thread switch looked like.
        stored = """() => new Promise((done, failed) => {
            const request = indexedDB.open(`39gii-lite:${location.pathname}`); request.onerror = () => failed(request.error);
            request.onsuccess = () => { const db = request.result, get = db.transaction('state').objectStore('state').get('current');
                get.onsuccess = () => { db.close(); let sum = 0; for (const byte of get.result.state) sum = (Math.imul(sum, 31) + byte) | 0;
                    done([get.result.saved, get.result.state.length, sum]); }; }; })"""
        await calc.saved()
        good, working = await calc.js(stored), await calc.screen()
        freeze = """() => { const { core } = lite.calc(), at = core.core39_save(), n = core.core39_saved_len();
            const state = new Uint8Array(core.memory.buffer, at, n).slice(), view = new DataView(state.buffer);
            view.setUint32(68, 0, true); view.setUint32(72, 0, true);          // stack pointer and return address
            view.setUint32(76, 0x100, true); view.setUint32(80, 0xD3, true);   // pc and status
            const to = core.core39_input(n); new Uint8Array(core.memory.buffer, to, n).set(state);
            return core.core39_load(); }"""
        check("the page test can freeze the calculator", await calc.js(freeze) == 0)
        frozen = await calc.screen()
        await calc.press(32, wait=1)
        await calc.wait(4)
        check("a frozen calculator does not take a key", await calc.screen() == frozen and await calc.js("() => lite.calc().core.core39_sound()") == 0)
        await calc.js("() => { dispatchEvent(new Event('pagehide')); }")
        await calc.wait(1)
        check("and is not saved over the stored one", await calc.js(stored) == good and await calc.js("() => lite.unsaved()"))
        check("Reset calculator is offered", await calc.js("() => !document.querySelector('#reset-now').hidden"))
        check("the page says so", "not being saved" in await calc.page.inner_text("#status"), await calc.page.inner_text("#status"))
        check("and leaving the page is not held up", await calc.js("() => dispatchEvent(new Event('beforeunload', { cancelable: true }))"))
        # This one came in with core39_load, so there is no earlier point. Before it starts with empty memory the page makes
        # the stored calculator a file and asks a second time.
        files = []
        calc.page.on("download", lambda download: files.append(download))
        calc.page.remove_listener("dialog", calc.accept)

        async def reset(*answers):
            """The questions asked, each answered as given, and the seconds it took. It first holds ON for the
            calculator, which takes some ten seconds of its time when nothing answers."""
            asked, left = [], list(answers)

            def reply(dialog):
                asked.append(dialog.message)
                asyncio.ensure_future(dialog.accept() if left and left.pop(0) else dialog.dismiss())
            calc.page.on("dialog", reply)
            files.clear()
            began = await calc.js("() => performance.now()")
            await calc.page.click("#reset-now")
            await calc.page.wait_for_function("() => document.querySelector('#restart').disabled", timeout=5000)
            await calc.page.wait_for_function("() => !document.querySelector('#restart').disabled", timeout=60000)
            calc.page.remove_listener("dialog", reply)
            return asked, (await calc.js("() => performance.now()") - began) / 1000

        async def unchanged():
            await calc.wait(2.5)
            return (await calc.js("() => lite.calc() === window.stuck") and await calc.screen() == frozen
                    and await calc.js(stored) == good and "not being saved" in await calc.page.inner_text("#status"))
        await calc.js("() => { window.stuck = lite.calc(); }")
        asked, took = await reset(True, False)
        check("Reset says what can be lost, and asks again before it empties the memory", len(asked) == 2
              and "is lost" in asked[0] and "asks again" in asked[0] and "sent to your downloads as" in asked[1], str(asked))
        check("a no then leaves the calculator and the stored one", await unchanged() and len(files) == 1, f"{len(files)} files")
        await calc.js("""() => { const store = IDBObjectStore.prototype; window.get = store.get;
            store.get = () => { throw new Error('refused by the test'); }; }""")
        before = len(calc.errors)
        asked, took = await reset(True, False)
        await calc.js("() => { IDBObjectStore.prototype.get = window.get; }")
        check("a stored calculator that cannot be read is said, and asked about", len(asked) == 2
              and "could not be made a file" in asked[1] and not files, f"{asked} {len(files)} files")
        check("and a no leaves both there, too", await unchanged())
        told = calc.errors[before:]   # Firefox gives only "Error"
        check("the browser's console has the error", len(told) == 1 and "Error" in told[0], str(calc.errors))
        del calc.errors[before:]
        asked, took = await reset(True, True)
        calc.page.on("dialog", calc.accept)
        check("after two yes it goes on, with the file made", len(asked) == 2 and len(files) == 1, f"{asked} {len(files)} files")
        await calc.running()
        check("Reset calculator brings it back to life", await calc.js("() => lite.calc().core.core39_sound()") == 1
              and "not being saved" not in await calc.page.inner_text("#status"), f"{took:.1f} s, {await calc.page.inner_text('#status')!r}")
        said = await calc.page.inner_text("#status")
        check("and the page says that the memory is empty", "started with empty memory" in said, said)
        await calc.press(32, wait=1)
        await calc.saved()
        reset = await calc.js(stored)
        check("and then it is saved as usual", reset != good, str(reset))
        with tempfile.TemporaryDirectory() as folder:
            file = Path(folder) / files[0].suggested_filename
            await files[0].save_as(file)
            await calc.page.set_input_files("#state-file", str(file))
            await calc.wait(3)
            check("the file has the calculator as it was stored", await calc.shows(working), await calc.page.inner_text("#status"))
        await calc.press(32, wait=1)
        check("and it works", not await calc.shows(working) and await calc.js("() => lite.calc().core.core39_sound()") == 1)
        await calc.press(ON, wait=.3)
        await calc.press(45, wait=1)
        await calc.saved()
        good, before = await calc.js(stored), await calc.screen()
        await calc.js(freeze)
        await calc.press(32, wait=1)
        await calc.wait(2)
        await calc.reload()
        check("the stored calculator comes back at a reload", await calc.shows(before))
        await calc.press(32, wait=1)
        check("and takes keys", not await calc.shows(before))
        await calc.saved()
        check("and is saved again", await calc.js(stored) != good)
        check(f"no page error when it froze ({engine})", not calc.errors, str(calc.errors))


async def main():
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("browsers", nargs="*")
    parser.add_argument("--firmware", type=Path)
    parser.add_argument("--page", type=Path, default=ROOT / "build/39gii-nofw.html")
    parser.add_argument("--included", type=Path)
    parser.add_argument("--shots", type=Path)
    parser.add_argument("--speed", choices=("only", "without"), help="only the test of the speed setting, or all but that")
    parser.add_argument("--site", action="store_true", help="only the landscape face, on the web site in build/site")
    arguments = parser.parse_args()
    if arguments.site:
        with site("39gii") as address:
            async with async_playwright() as playwright:
                for name in arguments.browsers or ["chromium", "firefox"]:
                    print(f"== {name}", flush=True)
                    browser = await getattr(playwright, name).launch()
                    await landscape(browser, address + mark("39gii"))
                    await browser.close()
        print(f"{len(failures)} failed" if failures else "all passed")
        raise SystemExit(1 if failures else 0)
    if arguments.shots:
        arguments.shots.mkdir(parents=True, exist_ok=True)
    async with async_playwright() as playwright:
        for name in arguments.browsers or ["chromium", "firefox"]:
            print(f"== {name}", flush=True)
            browser = await getattr(playwright, name).launch()
            with tempfile.TemporaryDirectory() as work:
                if arguments.firmware and arguments.speed != "without":
                    await speed(browser, arguments.page, arguments.firmware)
                if arguments.speed == "only":
                    await browser.close()
                    continue
                await without_firmware(browser, arguments.page, Path(work), arguments.shots)
                if arguments.firmware:
                    await pad(browser, arguments.page, arguments.firmware)
                    await with_firmware(browser, arguments.page, arguments.firmware, Path(work), arguments.shots, name)
                    await pasting(browser, arguments.page, arguments.firmware, arguments.shots, name)
                    await places(browser, arguments.page, arguments.firmware, name, arguments.shots)
                    await held_arrow(browser, arguments.page, arguments.firmware, name)
                    await held_keys(browser, arguments.page, arguments.firmware, name)
                    await typed_ahead(browser, arguments.page, arguments.firmware, name)
                    await frozen(browser, arguments.page, arguments.firmware, name)
                if arguments.included:
                    await included(browser, arguments.included)
            await browser.close()
    if not arguments.firmware:
        untested.append("everything that needs a firmware (--firmware)")
    if not arguments.included and arguments.speed != "only":
        untested.append("the page with the firmware in it (--included)")
    if untested:
        print(f"NOT TESTED: {'; '.join(untested)}")
        if not failures:
            raise SystemExit(77)
    print(f"{len(failures)} failed" if failures else "all passed")
    raise SystemExit(1 if failures else 0)


if __name__ == "__main__":
    asyncio.run(main())
