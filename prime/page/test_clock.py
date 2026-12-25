#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-2.0-or-later
"""TICKS, TEVAL, WAIT and Time in a program against the clock the page runs the calculator by.

    python3 page/test_clock.py [chromium] [firefox]

The program paints the whole screen red when it starts to measure and green when
it stops, which gives the time that passed, and then its result as a row of
blocks, one to a bit.
"""
import asyncio
import sys
import tempfile
from pathlib import Path

from playwright.async_api import async_playwright

sys.dont_write_bytecode = True
from test import ESC, FAILURES, HOME, PAGE, check  # noqa: E402
from test_files import Files2, send_all, upload, utf16  # noqa: E402
from test_lastcalc import ENTER, attach, first_run  # noqa: E402

BITS = 20
FILL = "RECT_P(0,0,319,239,RGB({}));"
RED, GREEN = FILL.format("255,0,0"), FILL.format("0,255,0")
PROGRAM = f"""SHOWN(d)
BEGIN
  LOCAL i;
  d := ROUND(d, 0);
  RECT_P(0,0,319,239,RGB(0,0,0));
  FOR i FROM 0 TO {BITS - 1} DO
    IF d MOD 2 THEN RECT_P(i*16,100,i*16+15,139,RGB(255,255,255)); END;
    d := IP(d/2);
  END;
  RECT_P(0,200,319,239,RGB(0,0,255));
  WAIT(2);
END;
LOOP(n)
BEGIN
  LOCAL k, s := 0;
  {RED}
  FOR k FROM 1 TO n DO s := s + SIN(k); END;
  {GREEN}
  RETURN s;
END;
EXPORT CKA(n)
BEGIN
  LOCAL a, b;
  a := TICKS;
  {RED}
  WAIT(n);
  b := TICKS;
  {GREEN}
  WAIT(0.3);
  SHOWN(b - a);
END;
EXPORT CKB(n)
BEGIN
  LOCAL t := TEVAL(LOOP(n));
  WAIT(0.3);
  SHOWN(t * 1000 / 1_s);
END;
EXPORT CKC(n)
BEGIN
  LOCAL a, b;
  a := Time;
  {RED}
  WAIT(n);
  b := Time;
  {GREEN}
  WAIT(0.3);
  SHOWN(ROUND((HMS→(b) - HMS→(a)) * 3600, 0));
END;
EXPORT CKD(n)
BEGIN
  LOCAL a, b, m := 0, s := TICKS;
  a := HMS→(Time);
  {RED}
  WHILE TICKS - s < n * 1000 DO
    b := HMS→(Time);
    m := MAX(m, a - b);
    a := b;
  END;
  {GREEN}
  WAIT(0.3);
  SHOWN(ROUND(m * 3600000, 0));
END;
EXPORT CKE()
BEGIN
  LOCAL t;
  t := HMS→(Time);
  {GREEN}
  WAIT(0.3);
  SHOWN(ROUND(t * 3600, 0));
END;
"""
WATCH = """() => {
  const lcd = document.getElementById("lcd"), copy = document.createElement("canvas");
  copy.width = 320; copy.height = 240;
  const paint = copy.getContext("2d", { willReadFrequently: true });
  const name = ([r, g, b]) => r > 200 && g < 60 && b < 60 ? "red" : g > 200 && r < 60 && b < 60 ? "green" : b > 200 && r < 60 && g < 60 ? "shown" : "";
  globalThis.seen = {};
  setInterval(() => {
    paint.drawImage(lcd, 0, 0, 320, 240);
    const now = name(paint.getImageData(160, 220, 1, 1).data);
    if (!now || now in seen) return;
    seen[now] = Number(primeLite.machine().ex.prime_clock_ms());
    const day = new Date();
    seen[now + "At"] = day.getHours() * 3600 + day.getMinutes() * 60 + day.getSeconds();
    if (now === "shown") seen.value = Array.from({ length: %d }, (_, i) => paint.getImageData(i * 16 + 8, 120, 1, 1).data[0] > 128 ? 2 ** i : 0).reduce((a, b) => a + b);
  }, 5);
}""" % BITS


# The computer's clock from here on: noon, and at every other look half a second behind. The page looks four times a
# second, so the calculator is set back across a full second again and again; by its own few ms that is rare. `jump` moves it.
UNSTEADY = """() => {
  const Real = Date, start = Real.now(), noon = new Real(start).setHours(12, 0, 0, 0);
  let looks = 0;
  globalThis.jump = 0;
  globalThis.Date = class extends Real {
    constructor(...given) { given.length ? super(...given) : super(noon + Real.now() - start + jump - (looks++ % 2 ? 500 : 0)); }
  };
}"""


async def session(playwright, name):
    with tempfile.TemporaryDirectory() as work:
        file = Path(work) / "prime.html"
        file.write_bytes(PAGE.read_bytes())
        calc = Files2(name, None)
        browser = await getattr(playwright, name).launch()
        calc.context = await browser.new_context(viewport={"width": 900, "height": 950})
        await attach(calc, file)
        await first_run(calc)
        await send_all(calc, upload("CKA.hpprgm", utf16(PROGRAM.replace("\n", "\r\n"))))
        await calc.keys(ESC, ESC, HOME, ESC, ESC, wait=.5)
        await calc.js(WATCH)

        async def measure(entry):
            """What the program shows and how long it measured, both in ms (Time: in s)."""
            await calc.js(f"primeLite.paste({entry!r})")
            await calc.message()
            await asyncio.sleep(.3)
            await calc.js("() => { globalThis.seen = {}; }")
            await calc.keys(ENTER, wait=0)
            if not await calc.until("'value' in seen", 60):
                raise RuntimeError(f"{entry} showed no result: {await calc.js('seen')}")
            seen = await calc.js("seen")
            await asyncio.sleep(3)
            return seen["value"], seen["green"] - seen["red"] if "red" in seen else seen["greenAt"]

        shown, passed = await measure("CKA(10)")
        check(f"{name}: TICKS around WAIT(10) counts 10000", abs(shown - 10000) <= 30 and abs(passed - 10000) <= 60, f"{shown}, {passed} ms passed")
        shown, passed = await measure("CKB(30000)")
        check(f"{name}: TEVAL is the time that passed", passed > 500 and abs(shown - passed) <= 60, f"{shown}, {passed} ms passed")
        shown, passed = await measure("CKC(10)")
        check(f"{name}: Time runs with it", shown in (9, 10, 11), f"{shown} s, {passed} ms passed")
        # The page sets the calculator's clock again and again: a small correction must not turn Time back, and a new
        # time must show, also an earlier one.
        await calc.js(UNSTEADY)
        shown, passed = await measure("CKD(12)")
        check(f"{name}: Time does not jump back", shown == 0 and passed > 11000, f"by {shown} ms at most in {passed} ms")
        await calc.js("() => { setTimeout(() => { jump = -600000; }, 5000); }")
        shown, passed = await measure("CKD(12)")
        check(f"{name}: Time follows a computer set back by ten minutes", abs(shown - 600000) <= 1000, f"by {shown} ms in {passed} ms")
        # After all of this, pauses included, it is still the computer's time, give or take the second that the clock may be off.
        shown, now = await measure("CKE")     # by its name alone: in Home the calculator answers CKE() with a Syntax Error
        check(f"{name}: Time is the computer's", abs(shown - now) <= 2, f"{shown}, the computer {now} s after midnight")
        check(f"{name}: no page errors", not calc.errors, str(calc.errors[:3]))
        await browser.close()


async def main():
    async with async_playwright() as playwright:
        for name in [a for a in sys.argv[1:] if not a.startswith("-")] or ["chromium", "firefox"]:
            await session(playwright, name)
    print("all passed" if not FAILURES else f"{len(FAILURES)} FAILED")
    sys.exit(bool(FAILURES))


asyncio.run(main())
