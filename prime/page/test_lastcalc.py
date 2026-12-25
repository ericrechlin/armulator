#!/usr/bin/env python3
"""Check that the last calculation survives a reload or a closed tab soon after Enter.

    python3 page/test_lastcalc.py [chromium] [firefox] [--phone] [--delays 0.3,1,1.5] [--times 3]

The page promises the last calculation for 1 s after Enter. Shorter delays
are reported but do not fail the test.

Real keys are typed, Enter is pressed, and after the delay the tab is reloaded
or closed. The page that opens again must show what the old one showed.
"""
import argparse
import asyncio
import os
import shutil
import signal
import subprocess
import sys
import tempfile
import time
import time
from pathlib import Path

from playwright.async_api import async_playwright

sys.dont_write_bytecode = True
from test import BODY, ESC, FAILURES, HOME, ON, PAGE, Calculator, check, same  # noqa: E402

ENTER, ONE, TWO = 30, 42, 43
REPEATING = 2, 7, 8, 12, 19   # the arrows and Backspace


class Calc(Calculator):
    async def keys(self, *codes, wait=.6):
        for code, following in zip(codes, (*codes[1:], None)):
            # An arrow or Backspace pressed again about 0.4 s after its last press acts twice: HP's own code.
            await self.click(code, .6 if code == following and code in REPEATING else .25)
        await asyncio.sleep(wait)

    async def message(self):
        return await self.js("document.getElementById('status').textContent")

    async def lit(self, seconds=90):
        """Seconds until the screen is not black, or None."""
        start = time.time()
        while time.time() - start < seconds:
            if (await self.screen()).getextrema() != ((0, 0), (0, 0), (0, 0)):
                return time.time() - start
            await asyncio.sleep(.2)


async def attach(calc, file):
    calc.page = await calc.context.new_page()
    calc.page.on("pageerror", lambda e: calc.errors.append(str(e)))
    calc.page.on("console", lambda m: m.type == "error" and calc.errors.append(m.text))
    calc.page.on("dialog", lambda d: asyncio.ensure_future(d.accept()))
    await calc.page.goto(file if isinstance(file, str) else file.as_uri())
    await calc.ready()


async def first_run(calc):
    """Past the firmware's own first run: slide to unlock, then the questions."""
    await calc.drag((160, 120), (310, 120), 3)
    for _ in range(4):
        await calc.touch(297, 233)
    await calc.keys(HOME, wait=2)


async def wake(calc):
    """The calculator turns itself off when left alone for long: press On."""
    if await calc.js("(() => { try { return !!primeLite.machine().ex.prime_powered_off() } catch { return false } })()"):
        await calc.click(ON, .5)
        await asyncio.sleep(2)


async def trial(calc, file, delay, how):
    """Enter a calculation, wait, leave; the page that opens again shows it."""
    await wake(calc)
    await calc.keys(ESC, HOME, ESC, wait=.5)
    await calc.keys(ONE, TWO, wait=.2)
    await calc.click(ENTER, .25)
    pressed = await calc.js("performance.now()")
    await asyncio.sleep(delay)
    shown = await calc.screen()
    began = await calc.js("(() => { try { return primeLite.timing().map(t => Math.round(t[3])) } catch { return null } })()")
    if how == "reload":
        await calc.page.reload()
        await calc.ready()
    else:
        old = calc.page
        await old.close()
        await attach(calc, file)
    after = await calc.screen()
    ok = same(shown, after, BODY)
    if not ok:
        print(f"      lost: Enter at {pressed:.0f}; saves began at {began}", flush=True)
    return ok


async def killed_while_saving(playwright, name, work, page):
    """The browser dies at every point of a save: what was stored before must still resume."""
    print(f"-- {name}: the browser is killed during saves", flush=True)
    file, profile = work / f"{name}-kill.html", work / f"{name}-kill-profile"
    shutil.copy(page, file)
    bad = []
    for i, delay in enumerate([.35, .42, .5, .58, .66, .8, 1.0, 1.3]):
        calc = Calc(name, None)
        calc.context = await getattr(playwright, name).launch_persistent_context(
            str(profile), viewport={"width": 900, "height": 950}, offline=True)
        await attach(calc, file)
        if i == 0:
            await first_run(calc)
            await calc.saved()
        await wake(calc)
        await calc.keys(ESC, HOME, ESC, wait=.5)
        await calc.keys(ONE, TWO, wait=.2)
        await calc.click(ENTER, .25)
        await asyncio.sleep(delay)
        found = subprocess.run(["pgrep", "-f", str(profile)], capture_output=True, text=True).stdout.split()
        for pid in found:  # every process of this browser, the main one first
            try: os.kill(int(pid), signal.SIGKILL)
            except ProcessLookupError: pass
        await asyncio.sleep(1)
        calc = Calc(name, None)
        calc.context = await getattr(playwright, name).launch_persistent_context(
            str(profile), viewport={"width": 900, "height": 950}, offline=True)
        await attach(calc, file)
        message = await calc.message()
        print(f"      after {delay} s: off={await calc.js('primeLite.machine().ex.prime_powered_off()')} "
              f"clock={await calc.js('String(primeLite.machine().ex.prime_clock_ms())')}", flush=True)
        lit = await calc.lit(30)
        if lit is None or message:
            bad.append((delay, message, lit, calc.errors[:2]))
        await calc.context.close()
    check("a killed browser never leaves a record that cannot be resumed", not bad, str(bad))


async def smooth(calc):
    """Chromium reports tasks that block the page: typing slowly, each key is followed by a save."""
    await calc.js("""window.__long = []; new PerformanceObserver(list => {
        for (const e of list.getEntries()) window.__long.push(Math.round(e.duration));
      }).observe({entryTypes: ['longtask']})""")
    for _ in range(8):
        await calc.keys(ONE, TWO, wait=.6)
    longest = await calc.js("Math.max(0, ...window.__long)")
    print(f"      longest task while typing: {longest} ms ({await calc.js('window.__long.length')} over 50 ms)", flush=True)
    check("typing stays smooth: no task over 200 ms", longest < 200, f"{longest} ms")


PROMISED = 1.0  # seconds after Enter that the last calculation is kept; shorter times are only reported


async def session(playwright, name, delays, times, phone, work, page, extra):
    print(f"== {name}{' (phone)' if phone else ''}", flush=True)
    calc = Calc(name, None)
    file = work / f"{name}.html"
    shutil.copy(page, file)
    kind = getattr(playwright, name)
    options = dict(viewport={"width": 390, "height": 844}, device_scale_factor=3, has_touch=True,
                   is_mobile=True) if phone and name == "chromium" else {}
    if phone and name == "firefox":
        options = dict(viewport={"width": 390, "height": 844}, device_scale_factor=3, has_touch=True)
    calc.context = await kind.launch_persistent_context(
        str(work / f"{name}-profile"), offline=True, accept_downloads=True,
        **({"viewport": {"width": 900, "height": 950}} if not phone else options))
    await attach(calc, file)
    await first_run(calc)
    await calc.saved()
    for delay in delays:
        for how in ("reload", "close"):
            kept = [await trial(calc, file, delay, how) for _ in range(times)]
            if delay >= PROMISED:
                check(f"kept {delay} s after Enter, {how}", all(kept), f"{sum(kept)} of {times}")
            else:  # shorter than we promise: only reported
                print(f"info  {delay} s after Enter, {how}: kept {sum(kept)} of {times} (not promised)")
    if name == "chromium" and extra:
        await smooth(calc)
    check("no page errors", not calc.errors, "; ".join(calc.errors[:3]))
    await calc.context.close()
    if not phone and extra:
        await killed_while_saving(playwright, name, work, page)


async def main():
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("browsers", nargs="*", default=["chromium", "firefox"])
    parser.add_argument("--phone", action="store_true")
    parser.add_argument("--delays", default="0.3,1,1.5")
    parser.add_argument("--times", type=int, default=3)
    parser.add_argument("--page", type=Path, default=PAGE, help="the file to try (default: build/prime.html)")
    parser.add_argument("--trials-only", action="store_true", help="for pages without the page's test hooks")
    arguments = parser.parse_args()
    async with async_playwright() as playwright:
        for name in arguments.browsers:
            with tempfile.TemporaryDirectory() as work:
                await session(playwright, name, [float(d) for d in arguments.delays.split(",")],
                              arguments.times, arguments.phone, Path(work), arguments.page,
                              not arguments.trials_only)
    if FAILURES:
        print(f"{len(FAILURES)} failed")
        sys.exit(1)
    print("all passed")


if __name__ == "__main__":
    asyncio.run(main())
