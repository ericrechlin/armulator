#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-2.0-or-later
"""Drive build/prime.html as a phone would: 390x844 and 844x390, pixel ratio 3,
touch only.

    python3 page/test_touch.py [chromium] [firefox] [--shots DIR] [--slow N]

Chromium gets real touch input through the DevTools protocol, so drags and two
fingers work, and it honours the viewport tag as a phone does. Playwright can
only tap in Firefox and has no phone mode there, so Firefox gets the taps alone.
--slow N throttles Chromium's CPU N times for the start time. With PRIME_COMPACT=1 in the
environment the page starts in its Compact view.
"""
import argparse
import asyncio
import math
import os
import random
import sys
import time
from pathlib import Path

from PIL import Image
from playwright.async_api import async_playwright

sys.dont_write_bytecode = True
from test_paste import KEYLOG  # noqa: E402
from test import BODY, ESC, FAILURES, PAGE, HOME, APPS, PLOT, XTTN, SHIFT, Calculator, check, same  # noqa: E402

PORTRAIT, LANDSCAPE = {"width": 390, "height": 844}, {"width": 844, "height": 390}
UP, LEFT, RIGHT, DOWN, VARS, ENTER, TWO, THREE, PLUS = 2, 7, 8, 12, 14, 30, 43, 44, 50


def memory_mb():
    """Proportional set size of everything this script started (the browser)."""
    children = {}
    for entry in Path("/proc").iterdir():
        if entry.name.isdigit():
            try:
                parent = int((entry / "stat").read_text().rsplit(")", 1)[1].split()[1])
            except OSError:
                continue
            children.setdefault(parent, []).append(int(entry.name))
    total, queue = 0, list(children.get(os.getpid(), []))
    while queue:
        process = queue.pop()
        queue += children.get(process, [])
        try:
            rollup = Path(f"/proc/{process}/smaps_rollup").read_text()
        except OSError:
            continue
        total += int(rollup.split("\nPss:")[1].split()[0])
    return total // 1024


class Phone(Calculator):
    """A calculator touched with fingers."""

    async def fingers(self, kind, *points):
        await self.cdp.send("Input.dispatchTouchEvent", {
            "type": kind, "touchPoints": [{"x": x, "y": y, "id": i} for i, (x, y) in enumerate(points)]})

    async def tap_at(self, x, y, wait=.5):
        if self.cdp:
            await self.fingers("touchStart", (x, y))
            await asyncio.sleep(.1)
            await self.fingers("touchEnd")
        else:
            await self.page.touchscreen.tap(x, y)
        await asyncio.sleep(wait)

    async def click(self, code, wait=.6):
        await self.tap_at(*await self.key_point(code), wait)

    async def touch(self, x, y, wait=2):
        await self.tap_at(*await self.point(x, y), wait)

    async def swipe(self, start, end, wait=2):
        """A finger drawn across the page, in page coordinates."""
        await self.fingers("touchStart", start)
        for i in range(1, 13):
            await self.fingers("touchMove", tuple(a + (b - a) * i / 12 for a, b in zip(start, end)))
            await asyncio.sleep(.05)
        await self.fingers("touchEnd")
        await asyncio.sleep(wait)

    async def drag(self, start, end, wait=2):
        await self.swipe(await self.point(*start), await self.point(*end), wait)

    async def view(self):
        return await self.js("""[visualViewport.scale, Math.round(scrollX + visualViewport.offsetLeft),
            Math.round(scrollY + visualViewport.offsetTop), innerWidth, innerHeight,
            document.documentElement.scrollWidth, document.documentElement.scrollHeight]""")

    async def sizes(self):
        return await self.js("""(() => {
            const box = face.getBoundingClientRect(), k = box.width / face.width;
            const keys = primeLite.keys().map(key => [key.code, key.w * k, key.h * k]);
            const smallest = keys.reduce((a, b) => Math.min(a[1], a[2]) <= Math.min(b[1], b[2]) ? a : b);
            return { face: [box.width, box.height].map(Math.round), pixels: [face.width, face.height],
                     screen: Math.round(lcd.getBoundingClientRect().width),
                     smallest: smallest.map(Math.round),
                     digit: keys.find(key => key[0] === 43).slice(1).map(Math.round) };
          })()""")


async def zoom_trap(calc):
    """Zoomed in until the calculator fills the view, there is still a way out."""
    async def scale():
        return (await calc.view())[0]

    async def pinch(x, y, apart):
        """Two fingers either side of (x, y), from apart[0] to apart[1] pixels from it."""
        start, end = apart
        await calc.fingers("touchStart", (x - start, y))
        await calc.fingers("touchStart", (x - start, y), (x + start, y))
        for i in range(1, 16):
            d = start + (end - start) * i / 15
            await calc.fingers("touchMove", (x - d, y), (x + d, y))
            await asyncio.sleep(.03)
        await calc.fingers("touchEnd")
        await asyncio.sleep(1)

    async def scroll(x, y, dy):   # a quick flick: the page goes on by itself after it
        await calc.fingers("touchStart", (x, y))
        for i in range(1, 9):
            await calc.fingers("touchMove", (x, y + dy * i / 8))
            await asyncio.sleep(.016)
        await calc.fingers("touchEnd")
        await asyncio.sleep(2)

    async def zoom_out():
        for _ in range(3):
            await pinch(190, 420, (150, 20))

    IN = (30, 150)

    await calc.click(HOME, 2)

    async def reached():
        """The key presses and screen touches the calculator got since the last call."""
        return await calc.js("window.__klog.splice(0).filter(e => e[0] === 's' && e[2] || e[0] === 't').map(e => e.slice(0, 4))")

    async def untouched(label):
        await asyncio.sleep(.5)
        got = await reached()
        check(f"{label}: nothing reached the calculator", not got and await calc.js("!primeLite.held().length"), str(got[:4]))

    await reached()
    # As reported: zoom in beside the calculator, then scroll until it fills the view.
    await pinch(195, 800, IN)
    zoomed = await scale()
    check("a pinch beside the calculator zooms in", zoomed > 2, str(zoomed))
    for _ in range(3):
        await scroll(150, 300, 200)
    await untouched("scrolling with momentum while zoomed")
    await calc.shot("zoomed-over-calculator")
    at = await calc.view()
    await scroll(150, 500, -180)
    moved = await calc.view()
    check("zoomed: one finger scrolls over the calculator", moved[1:3] != at[1:3], f"{at[1:3]} -> {moved[1:3]}")
    await untouched("that scroll")
    await zoom_out()
    check("zoomed: two fingers over the calculator zoom out again", abs(await scale() - 1) < .02, str(await scale()))
    await untouched("pinching out")

    x, y = await calc.key_point(TWO)   # near the middle, so it stays in view
    await pinch(x, y, IN)
    check("a pinch on the keys zooms in", await scale() > 2, str(await scale()))
    await untouched("pinching in on a key")
    # A tap while zoomed still presses the key under the finger.
    # touches are given from the corner of the zoomed view
    left, top = await calc.js("[visualViewport.offsetLeft, visualViewport.offsetTop]")
    await calc.fingers("touchStart", (x - left, y - top))
    await asyncio.sleep(.08)
    await calc.fingers("touchEnd")
    await asyncio.sleep(1)
    got = await reached()
    check("zoomed: a tap presses the key, once", len(got) == 1 and got[0][0] == "s", str(got))
    await zoom_out()
    await calc.click(ESC, 1)
    await reached()
    await zoom_out()
    x, y = await calc.point(160, 120)
    await pinch(x, y, IN)
    check("a pinch on the screen zooms in", await scale() > 2, str(await scale()))
    await zoom_out()
    check("and out again", abs(await scale() - 1) < .02, str(await scale()))
    await untouched("pinching on the screen")
    await calc.tap_at(*await calc.key_point(TWO), 1)
    got = await reached()
    check("after all those gestures, a tap still presses the key, once", len(got) == 1 and got[0][0] == "s", str(got))
    await calc.click(ESC, 1)
    await quick_swipe(calc, reached)
    await zoom_while_waiting(calc, untouched)
    await pinches(calc, reached)


async def zoom_while_waiting(calc, untouched):
    """The browser may zoom without cancelling a finger, and the page stays under it as it does."""
    await calc.fingers("touchStart", await calc.key_point(TWO))
    await calc.cdp.send("Emulation.setPageScaleFactor", {"pageScaleFactor": 1.3})
    await untouched("a zoom that starts just after a finger lands on a key")
    await calc.fingers("touchEnd")
    await calc.cdp.send("Emulation.setPageScaleFactor", {"pageScaleFactor": 1})
    await untouched("and lifting it afterwards")


async def quick_swipe(calc, reached):
    """A swipe on the screen that is over before the press would be: all of it arrives."""
    await reached()
    await calc.fingers("touchStart", await calc.point(60, 120))
    for x in (100, 160, 220):
        await calc.fingers("touchMove", await calc.point(x, 120))
        await asyncio.sleep(.02)
    await calc.fingers("touchEnd")
    await asyncio.sleep(1)
    got = [(e[3], e[1]) for e in await reached() if e[0] == "t"]   # (phase, x)
    check("a quick swipe on the screen: it begins, moves to the far end and ends",
          [p for p, _ in got[:1] + got[-1:]] == [0, 2] and max((x for p, x in got if p == 1), default=0) >= 200, str(got))


async def pinches(calc, reached, count=60):
    """Two fingers as people put them down, starting on keys: nothing may be typed.

    A finger alone on a key for 180 ms presses it. On a busy machine the second finger can go out that late, whatever
    was planned: such a pinch is not one of these. It is not judged, and another one is made in its place."""
    random.seed(9)
    points = [await calc.key_point(k["code"]) for k in await calc.js("primeLite.keys()")]
    typed, late, judged = [], [], 0
    for n in range(2 * count):
        if judged == count:
            break
        a, b = random.sample(points, 2)
        while math.dist(a, b) < 60:
            b = random.choice(points)
        later = random.uniform(0, .15)   # the second finger lands this much after the first
        speed = random.uniform(150, 800)  # of each finger, CSS pixels a second
        early = random.random() < .5      # the first finger is already moving by then
        apart = math.dist(a, b)
        way = ((b[0] - a[0]) / apart, (b[1] - a[1]) / apart)
        if apart > 150 and random.random() < .5:
            way = (-way[0], -way[1])      # pinch in; otherwise spread
        def at(point, sign, seconds):
            far = min(speed * max(0, seconds), 100) * sign
            return (min(389, max(1, point[0] - way[0] * far)), min(843, max(1, point[1] - way[1] * far)))
        lead = later if early else 0
        start = time.monotonic()
        await calc.fingers("touchStart", at(a, 1, 0))
        while (spent := time.monotonic() - start) < later:
            if early:
                await calc.fingers("touchMove", at(a, 1, spent))
            await asyncio.sleep(min(.016, later - spent))
        went = time.monotonic() - start   # when the second finger really goes out
        await calc.fingers("touchStart", at(a, 1, lead), at(b, -1, 0))
        for i in range(1, 16):
            await asyncio.sleep(.016)
            await calc.fingers("touchMove", at(a, 1, lead + .016 * i), at(b, -1, .016 * i))
        await calc.fingers("touchEnd")
        await asyncio.sleep(.5)
        got = await reached()
        held = await calc.js("!!primeLite.held().length")
        if went > .16:
            late.append(round(went * 1000))
        else:
            judged += 1
            if got or held:
                typed.append((n, round(later * 1000), round(went * 1000), round(speed), early, got[:2]))
        await calc.cdp.send("Emulation.setPageScaleFactor", {"pageScaleFactor": 1})
        await asyncio.sleep(.2)
    if late:
        print(f"      {len(late)} more pinches not judged, their second finger went out late: after {sorted(late)} ms", flush=True)
    check(f"the machine is fast enough for {count} pinches", judged == count, f"only {judged} kept their time")
    check(f"{count} pinches starting on keys, second finger 0 to 150 ms later: nothing typed",
          not typed, f"{len(typed)} typed: {typed[:5]}")


async def session(playwright, name, shots, slow):
    print(f"== {name}", flush=True)
    calc = Phone(name, shots)
    chromium = name == "chromium"
    browser = await getattr(playwright, name).launch()
    options = dict(viewport=PORTRAIT, device_scale_factor=3, has_touch=True, offline=True)
    if chromium:
        options["is_mobile"] = True
    context = await browser.new_context(**options)
    await context.add_init_script(KEYLOG)   # what reaches the calculator
    if os.environ.get("PRIME_COMPACT"):
        # the same run in the Compact view: the page is told it was chosen before
        await context.add_init_script("""(() => { const get = Storage.prototype.getItem;
          Storage.prototype.getItem = function (key) { return /:compact$/.test(key) ? "1" : get.call(this, key); }; })()""")

    calc.page = await context.new_page()
    calc.page.on("console", lambda m: m.type == "error" and calc.errors.append(m.text))
    calc.page.on("pageerror", lambda e: calc.errors.append(str(e)))
    calc.cdp = await context.new_cdp_session(calc.page) if chromium else None
    if calc.cdp and slow > 1:
        await calc.cdp.send("Emulation.setCPUThrottlingRate", {"rate": slow})
    await asyncio.sleep(1)
    empty = memory_mb()
    started = time.time()
    await calc.page.goto(PAGE.as_uri())
    await calc.ready()
    print(f"      start: {time.time() - started - 1:.1f} s to the first screen"
          f"{f' with the CPU {slow}x slower' if chromium and slow > 1 else ''}", flush=True)
    if calc.cdp and slow > 1:
        await calc.cdp.send("Emulation.setCPUThrottlingRate", {"rate": 1})
    await calc.js("""window.kinds = new Set();
        addEventListener('pointerdown', e => kinds.add(e.pointerType), true)""")

    async def layout(label, expected):
        sizes, view = await calc.sizes(), await calc.view()
        print(f"      {label}: {sizes}", flush=True)
        check(f"{label}: nothing to scroll, not zoomed", view[:3] == [1, 0, 0] and
              view[5] <= expected["width"] and view[6] <= expected["height"], str(view))
        await calc.shot(label)

    await layout("portrait", PORTRAIT)

    if chromium:
        await calc.drag((160, 120), (310, 120), 3)  # the firmware's slide to unlock
        for _ in range(4):
            await calc.touch(297, 233)
    else:
        # No drag to unlock with: take a calculator that is past it, by mouse.
        await Calculator.drag(calc, (160, 120), (310, 120), 3)
        for _ in range(4):
            await calc.touch(297, 233)
    await calc.click(HOME, 2)
    home = await calc.screen()

    for code in (TWO, PLUS, THREE, ENTER):
        await calc.click(code)
    await asyncio.sleep(1)
    sum_shown = await calc.screen()
    check("keys typed by tapping", not same(home, sum_shown, BODY))
    check("the page saw touches", "touch" in await calc.js("[...kinds]"), str(await calc.js("[...kinds]")))
    await calc.shot("sum")

    # The round button: four directions.
    await calc.click(APPS, 2)
    moved = []
    for code in (RIGHT, DOWN, LEFT, UP):
        before = await calc.screen()
        await calc.click(code, 1)
        moved.append(not same(before, await calc.screen(), BODY))
    check("the round button moves the selection all four ways", all(moved), str(moved))
    await calc.shot("apps")

    # Function app, F1(X) = X^2, plot, drag.
    await calc.touch(40, 60, 3)
    await calc.click(XTTN)
    for code in (20, TWO, ENTER, PLOT):  # x^y, 2, Enter, Plot
        await calc.click(code, 1)
    await asyncio.sleep(3)
    plot = await calc.screen()
    await calc.shot("plot")
    if chromium:
        await calc.drag((160, 120), (90, 170), 4)
        check("dragging on the screen moves the plot", not same(plot, await calc.screen(), BODY))
        await calc.shot("plot-dragged")
        # A second finger on the screen is ignored, and leaves the first working.
        before = await calc.screen()
        one, two = await calc.point(100, 100), await calc.point(220, 140)
        await calc.fingers("touchStart", one)
        await calc.fingers("touchStart", one, two)
        for i in range(1, 9):
            await calc.fingers("touchMove", (one[0] + 6 * i, one[1]), (two[0] - 6 * i, two[1]))
            await asyncio.sleep(.05)
        await calc.fingers("touchEnd")
        await asyncio.sleep(3)
        check("two fingers on the screen: no zoom, no stuck touch",
              (await calc.view())[0] == 1 and await calc.js("!primeLite.held().length"))
        await calc.shot("two-fingers")
    await calc.click(HOME, 2)

    if chromium:
        # Two keys at once, a finger held, and a finger that slides off its key.
        shift, vars_ = await calc.key_point(SHIFT), await calc.key_point(VARS)
        await calc.fingers("touchStart", shift)
        await calc.fingers("touchStart", shift, vars_)
        await asyncio.sleep(.5)
        held = await calc.held()
        await calc.shot("two-keys")
        await calc.fingers("touchEnd")
        await asyncio.sleep(2)
        check("two keys held together, then both released",
              sorted(held) == [VARS, SHIFT] and not await calc.held(), str(held))
        # Shift and Vars opened the character table; Esc closes it.
        table = await calc.screen()
        await calc.click(ESC, 2)
        check("Esc closes the character table", not same(table, await calc.screen(), BODY))
        await calc.click(HOME, 2)
        start = await calc.key_point(TWO)
        await calc.swipe(start, (start[0], start[1] - 300), 1)
        check("sliding off a key releases it", not await calc.held())

        # Gestures a browser would answer by zooming or scrolling.
        for _ in range(4):
            await calc.tap_at(*await calc.key_point(TWO), .08)
        check("fast double taps do not zoom", (await calc.view())[0] == 1, str(await calc.view()))
        top = await calc.key_point(ENTER)
        await calc.swipe(top, (top[0], top[1] - 350), 1)
        await calc.swipe((8, 700), (8, 200), 1)  # beside the calculator
        check("swipes do not scroll the page", (await calc.view())[1:3] == [0, 0], str(await calc.view()))
        start = await calc.key_point(TWO)
        await calc.fingers("touchStart", start)
        await asyncio.sleep(1.5)
        await calc.fingers("touchEnd")
        await asyncio.sleep(1)
        check("a long press selects nothing and opens no menu",
              await calc.js("!String(getSelection()) && !primeLite.held().length"))
        await calc.click(HOME, 2)

    await calc.click(ESC, 1)  # whatever the gestures typed
    if chromium:
        await zoom_trap(calc)
    await calc.click(HOME, 2)
    await calc.shot("before-rotating")

    # Turn the phone: the face stays upright.
    await calc.page.set_viewport_size(LANDSCAPE)
    await asyncio.sleep(1.5)
    await layout("landscape window, portrait face", LANDSCAPE)
    if chromium:  # the only one with a phone mode, so the only coarse pointer
        buttons = await calc.js("""[...document.querySelectorAll('header button')]
            .map(b => [b.offsetWidth, b.offsetHeight])""")
        header = await calc.js("document.querySelector('header').offsetHeight")
        check("toolbar buttons are at least 40 px for a finger",
              all(min(size) >= 40 for size in buttons), f"{buttons}, header {header} px")
    before = await calc.screen()
    for code in (TWO, PLUS, THREE, ENTER):
        await calc.click(code)
    await asyncio.sleep(1)
    check("keys typed by tapping, landscape window", not same(before, await calc.screen(), BODY))
    await calc.page.set_viewport_size(PORTRAIT)
    await asyncio.sleep(1.5)
    await layout("portrait window again", PORTRAIT)

    wasm = await calc.js("primeLite.machine().ex.memory.buffer.byteLength")
    print(f"      memory: calculator {wasm // 1048576} MB; browser and its processes "
          f"{memory_mb()} MB, {empty} MB with an empty page (PSS)", flush=True)
    check("no page errors", not calc.errors, "; ".join(calc.errors[:3]))
    await browser.close()


async def main():
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("browsers", nargs="*", default=["chromium", "firefox"])
    parser.add_argument("--shots", type=Path)
    parser.add_argument("--slow", type=int, default=1)
    arguments = parser.parse_args()
    if arguments.shots:
        arguments.shots.mkdir(parents=True, exist_ok=True)
    async with async_playwright() as playwright:
        for name in arguments.browsers or ["chromium", "firefox"]:
            try:
                await session(playwright, name, arguments.shots, arguments.slow)
            except Exception as error:
                check(f"{name} session ran to the end", False, repr(error)[:600])
    print(f"{len(FAILURES)} failed" if FAILURES else "all passed")
    sys.exit(bool(FAILURES))


if __name__ == "__main__":
    asyncio.run(main())
