#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-2.0-or-later
"""The round button on build/prime.html: a press anywhere on the disc counts for the nearest of its
four arrows, the whole button leans towards the pressed arrow and comes back, and two arrows held at
once draw the one pressed last.

    python3 page/test_dpad.py [chromium] [firefox] [--shots DIR]

Mouse in both browsers, fingers (real touch events) in Chromium, the computer keyboard in both.
"""
import argparse
import asyncio
import math
import sys
from pathlib import Path

from playwright.async_api import async_playwright

sys.dont_write_bytecode = True
from test import FAILURES, HOME, Calculator, check  # noqa: E402

UP, RIGHT, DOWN, LEFT = 2, 8, 12, 7
ARROWS = ((UP, 0), (RIGHT, 90), (DOWN, 180), (LEFT, 270))


def expected(angle):
    return min(ARROWS, key=lambda a: abs((angle - a[1] + 180) % 360 - 180))[0]


class Pad(Calculator):
    touch_events = None

    async def geometry(self):
        keys = {k["code"]: k for k in await self.js("primeLite.keys()")}
        up, right = keys[UP], keys[RIGHT]
        box = await self.page.locator("#face").bounding_box()
        width, height = await self.js("[face.width, face.height]")
        sx, sy = box["width"] / width, box["height"] / height
        self.unit = up["w"] / 210 * sx                  # one unit of the button's drawing, in page pixels
        self.middle = (box["x"] + (up["x"] + up["w"] / 2) * sx, box["y"] + (right["y"] + right["h"] / 2) * sy)

    def at(self, radius, angle):
        a = math.radians(angle)
        return (self.middle[0] + radius * self.unit * math.sin(a), self.middle[1] - radius * self.unit * math.cos(a))

    async def hold(self, x, y):
        if self.touch_events:
            await self.touch_events("touchStart", (x, y))
        else:
            await self.page.mouse.move(x, y)
            await self.page.mouse.down()
        await asyncio.sleep(.4 if self.touch_events else .12)   # a finger presses a moment after it lands

    async def let_go(self):
        if self.touch_events:
            await self.touch_events("touchEnd")
        else:
            await self.page.mouse.up()
        await asyncio.sleep(.12)

    async def face_picture(self):
        """The button and its surroundings; the screen above it changes by itself."""
        r = 150 * self.unit
        return await self.page.screenshot(clip={"x": self.middle[0] - r, "y": self.middle[1] - r,
                                                "width": 2 * r, "height": 2 * r})


async def run(playwright, name, shots, touch):
    how = "touch" if touch else "mouse"
    print(f"== {name}, {how}", flush=True)
    calc = Pad(name, shots)
    browser = await getattr(playwright, name).launch()
    options = dict(viewport={"width": 900, "height": 950}, offline=True)
    if touch:
        options = dict(viewport={"width": 390, "height": 844}, device_scale_factor=3, has_touch=True,
                       is_mobile=True, offline=True)
    context = await browser.new_context(**options)
    await calc.open(context)
    if touch:
        cdp = await context.new_cdp_session(calc.page)

        async def events(kind, *points):
            await cdp.send("Input.dispatchTouchEvent", {
                "type": kind, "touchPoints": [{"x": x, "y": y, "id": (p[2] if len(p) > 2 else i)}
                                for i, p in enumerate(points) for x, y in [p[:2]]]})
        calc.touch_events = events
    await calc.geometry()
    rest = await calc.face_picture()

    wrong = []
    for radius in (30, 90, 122):
        for angle in range(0, 360, 10):
            if radius * math.sin(math.radians(min(abs((angle - d + 180) % 360 - 180)
                                                  for d in (45, 135, 225, 315)))) < 6:
                continue                       # within a few units of the border between two arrows
            await calc.hold(*calc.at(radius, angle))
            got = await calc.held()
            await calc.let_go()
            if got != [expected(angle)]:
                wrong.append((radius, angle, got))
    check(f"{how}: a press anywhere on the button counts for the nearest arrow", not wrong, str(wrong[:5]))
    await calc.hold(*calc.at(0, 0))
    check(f"{how}: the very middle presses an arrow too", len(await calc.held()) == 1)
    await calc.let_go()
    await calc.hold(*calc.at(170, 45))
    check(f"{how}: a press beside the button, in the corner of the square, presses nothing",
          await calc.held() == [])
    await calc.let_go()
    check(f"{how}: everything is released and the face is as it was", await calc.held() == [] and
          await calc.face_picture() == rest)

    pictures = {}
    for code, angle in ARROWS:
        await calc.hold(*calc.at(60, angle))
        pictures[code] = await calc.face_picture()
        if shots:
            (shots / f"dpad-{name}-{how}-{code}.png").write_bytes(pictures[code])
        await calc.let_go()
        check(f"{how}: arrow {code} pressed draws the button leaned", pictures[code] != rest)
        check(f"{how}: arrow {code} released puts the button back", await calc.face_picture() == rest)
    check(f"{how}: the four arrows look different", len(set(pictures.values())) == 4)

    # two held: the one pressed last is drawn; releasing it shows the other
    await calc.hold(*calc.at(60, 0))
    if touch:
        await calc.touch_events("touchStart", calc.at(60, 0), calc.at(60, 90))
    else:
        await calc.page.keyboard.down("ArrowRight")
    await asyncio.sleep(.45)
    both = await calc.face_picture()
    check(f"{how}: up and right held together", sorted(await calc.held()) == [UP, RIGHT])
    check(f"{how}: with both held the last pressed is drawn", both == pictures[RIGHT])
    if touch:
        await calc.touch_events("touchEnd", (*calc.at(60, 90), 1))    # the second finger lifts, the first stays
    else:
        await calc.page.keyboard.up("ArrowRight")
    await asyncio.sleep(.2)
    check(f"{how}: release the last and the first shows", await calc.held() == [UP] and
          await calc.face_picture() == pictures[UP])
    await calc.let_go()
    check(f"{how}: both released", await calc.held() == [] and await calc.face_picture() == rest)

    # the keyboard
    for key, code in (("ArrowUp", UP), ("ArrowRight", RIGHT), ("ArrowDown", DOWN), ("ArrowLeft", LEFT)):
        await calc.page.keyboard.down(key)
        await asyncio.sleep(.15)
        ok = await calc.face_picture() == pictures[code]
        await calc.page.keyboard.up(key)
        await asyncio.sleep(.15)
        check(f"{how}: {key} leans the button and releasing puts it back", ok and await calc.face_picture() == rest)
    check(f"{how}: no page errors", not calc.errors, "; ".join(calc.errors[:3]))
    await browser.close()


async def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("browsers", nargs="*", default=["chromium", "firefox"])
    ap.add_argument("--shots", type=Path)
    args = ap.parse_args()
    if args.shots:
        args.shots.mkdir(parents=True, exist_ok=True)
    async with async_playwright() as p:
        for name in args.browsers:
            await run(p, name, args.shots, False)
        if "chromium" in args.browsers:
            await run(p, "chromium", args.shots, True)
    print("all passed" if not FAILURES else f"{len(FAILURES)} failed")
    sys.exit(1 if FAILURES else 0)


asyncio.run(main())
