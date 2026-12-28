#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-2.0-or-later
"""Check keys held on the computer keyboard: they repeat as fast as the browser repeats.

    python3 page/test_held.py [chromium] [firefox] [--speed MIPS]

A long line is pasted into a new program; a key is held for 2 s the way a PC sends
it (a press, after 500 ms a repeat 30 times a second); the program is then read
from the drive. Every press the calculator got must act. For the arrows and
deletion keys, count and report the known extra repeat at most once per browser.
"""
import argparse
import asyncio
import os
import re
import sys
import tempfile
import time
from pathlib import Path

from playwright.async_api import async_playwright

sys.dont_write_bytecode = True
from test import ESC, FAILURES, HOME, PAGE, check  # noqa: E402
from test_lastcalc import attach, first_run  # noqa: E402
from test_paste import KEYLOG, ONE, WATCH, Paster, set_speed, text_of  # noqa: E402

PROGRAM = """EXPORT KEYT()
BEGIN
 LOCAL kt;
 kt:=TICKS;
 REPEAT
  WAIT(0.02);
 UNTIL TICKS-kt>8000;
END;"""
LINE = "".join(str(i % 10) for i in range(150))
DELAY, RATE, HELD = .5, 30, 2.0


def refused():
    """How often a container was refused CPU time, of how many periods, and for how long; None where that is not known."""
    try:
        counts = dict(line.split() for line in Path("/sys/fs/cgroup/cpu.stat").read_text().splitlines())
        return [int(counts[name]) for name in ("nr_throttled", "nr_periods", "throttled_usec")]
    except (OSError, KeyError, ValueError):
        return None


async def hold(calc, key, seconds=HELD, delay=DELAY):
    """Hold `key` as a PC keyboard does. Returns how many keydown events were sent. Without enough CPU time the
    calculator takes fewer of them: what was refused meanwhile is printed, so that a failure names its reason."""
    before = refused()
    await calc.page.locator("#face").focus()
    start = time.monotonic()
    await calc.page.keyboard.down(key)
    events = 1
    due = start + delay
    while due < start + seconds:
        await asyncio.sleep(max(0, due - time.monotonic()))
        await calc.page.keyboard.down(key)   # Playwright marks it as a repeat
        events += 1
        due += 1 / RATE
    await asyncio.sleep(max(0, start + seconds - time.monotonic()))
    await calc.page.keyboard.up(key)
    after, load = refused(), f"load of the machine {os.getloadavg()[0]:.0f} on {os.cpu_count()} processors"
    if before and after:
        times, periods, took = (b - a for a, b in zip(before, after))
        load = f"CPU time refused in {times} of {periods} periods, {took / 1000:.0f} ms in all; {load}"
    print(f"        while {key} was held: {load}", flush=True)
    return events


async def on_new_line(calc, name, key, line=LINE, **held):
    """LINE in a new program, hold `key`, type a mark; returns (events, presses, saved line)."""
    await calc.keys(HOME, ESC, HOME, wait=1)
    await calc.new_document(ONE, name)
    await calc.paste(line)
    await asyncio.sleep(1)
    if key in ("ArrowRight", "Delete"):   # start at the beginning of the line
        await calc.page.locator("#face").focus()
        await calc.page.keyboard.press("Home")
        await asyncio.sleep(1)
    await calc.js("window.__klog.length = 0")
    events = await hold(calc, key, **held)
    await asyncio.sleep(1.5)   # nothing may go on after the release
    log = await calc.js("window.__klog")
    await calc.page.keyboard.press("9" if key == "Backspace" else ".")
    await asyncio.sleep(.5)
    await calc.leave_and_save()
    drive = await calc.disk()
    data = next(d for path, d in drive.items() if path.lower().endswith(f"{name.lower()}.hpprgm"))
    text = text_of(data)
    # the line is what stands before EXPORT (Del takes it from the front, so do not search for its start)
    saved = re.search(r"[0-9.=+(),fgkm]*(?=EXPORT)", text)[0]
    downs = [e[1] for e in log if e[0] == "s" and e[2] and e[3]]   # key presses the calculator got
    return events, downs.count(downs[-1]) if downs else 0, saved


def keeps_up(acted, presses, events, speed, share=.8, *, editing=None):
    """At the usual speed the calculator takes at least `share` of the repeats.
    A key that needs Shift as well takes longer. Never allow a missing action."""
    if not 0 < presses <= events or presses < (1 if speed or RATE > 30 else share * events):
        return False
    if editing is not None and acted == presses + 1 and not editing:
        editing.append((presses, acted))
        print(f"      Known issue: one extra editing action ({presses} presses, {acted} actions)", flush=True)
        return True
    return acted == presses


SHIFTED = .4


async def session(playwright, name, speed):
    print(f"== {name}" + (f" at {speed} MIPS" if speed else ""), flush=True)
    extras = []
    with tempfile.TemporaryDirectory() as work:
        file = Path(work) / "prime.html"
        file.write_bytes(PAGE.read_bytes())
        calc = Paster(name, None)
        options = {"permissions": ["clipboard-read", "clipboard-write"]} if name == "chromium" else {}
        calc.context = await getattr(playwright, name).launch_persistent_context(
            str(Path(work) / "profile"), viewport={"width": 900, "height": 950}, offline=True, **options)
        await calc.context.add_init_script(KEYLOG)
        await attach(calc, file)
        await first_run(calc)
        await calc.js(WATCH)
        if speed:
            await set_speed(calc, speed)

        events, sent, line = await on_new_line(calc, "AA", "Backspace")
        gone = len(LINE) + 1 - len(line)   # the mark typed afterwards is in it
        check(f"Backspace held {HELD:.0f} s: {gone} characters deleted for {events} keydowns and {sent} presses ({gone / HELD:.0f}/s)",
              keeps_up(gone, sent, events, speed, editing=extras), f"left {len(line) - 1}")
        check("and nothing else changed", line == LINE[:len(LINE) - gone] + "9", line[-40:])

        events, sent, line = await on_new_line(calc, "AB", "ArrowLeft")
        moved = len(line) - line.find(".") - 1 if "." in line else -1
        check(f"Left held: {moved} places for {events} keydowns and {sent} presses", keeps_up(moved, sent, events, speed, editing=extras), line[-70:])
        check("and nothing else changed", line.replace(".", "", 1) == LINE, line[-40:])

        events, sent, line = await on_new_line(calc, "AC", "Delete")
        gone = len(LINE) + 1 - len(line)
        check(f"Del held: {gone} characters deleted for {events} keydowns and {sent} presses",
              keeps_up(gone, sent, events, speed, SHIFTED, editing=extras), str(gone))
        check("and nothing else changed", line == "." + LINE[gone:], line)

        events, sent, line = await on_new_line(calc, "BA", "ArrowRight")
        moved = line.find(".")
        check(f"Right held: {moved} places for {events} keydowns and {sent} presses, nothing else changed",
              keeps_up(moved, sent, events, speed, editing=extras) and line.replace(".", "", 1) == LINE, line)

        events, sent, line = await on_new_line(calc, "BB", "7")
        added = len(line) - len(LINE) - 1
        check(f"7 held: {added} typed for {events} keydowns and {sent} presses", keeps_up(added, sent, events, speed), str(added))
        check("and nothing else changed", line == LINE + "7" * added + ".", line[-70:])

        events, sent, line = await on_new_line(calc, "BC", "=")   # a key with Shift
        added = len(line) - len(LINE) - 1
        check(f"= held: {added} typed for {events} keydowns and {sent} presses", keeps_up(added, sent, events, speed, SHIFTED), str(added))
        check("and nothing else changed", line == LINE + "=" * added + ".", line[-70:])

        # Brackets just typed: the editing keys that went wrong in Paste came right after those.
        start = LINE + "+f(g())+k(m(),7)"
        events, sent, line = await on_new_line(calc, "CA", "Backspace", start)
        gone = len(start) + 1 - len(line)
        check(f"Backspace held over brackets: {gone} deleted for {sent} presses",
              keeps_up(gone, sent, events, speed, editing=extras) and line == start[:len(start) - gone] + "9", line[-60:])
        # A computer with a long repeat delay: the calculator must not repeat by itself.
        events, sent, line = await on_new_line(calc, "CB", "Backspace", seconds=.9, delay=1)
        gone = len(LINE) + 1 - len(line)
        check(f"Backspace held 0.9 s before the computer repeats: {gone} deleted", events == 1 and gone == 1, line[-40:])
        # Home, where the line cannot be read back: count what the calculator got.
        await calc.keys(HOME, ESC, HOME, wait=1)
        await calc.paste(LINE)
        await asyncio.sleep(1)
        await calc.js("window.__klog.length = 0")
        events = await hold(calc, "Backspace")
        await asyncio.sleep(.5)
        sent = sum(1 for e in await calc.js("window.__klog") if e[0] == "s" and e[2])
        check(f"Backspace held in Home: {sent} presses for {events} keydowns",
              .5 * events <= sent <= events, str(sent))

        # A running program reads the keys itself: there a held key is one press, however
        # often the computer repeats it. This one draws nothing, so Home stays on screen.
        await calc.keys(HOME, ESC, HOME, wait=1)
        await calc.new_document(ONE, "CC")
        await calc.paste(PROGRAM)
        await asyncio.sleep(1)
        await calc.leave_and_save()
        await calc.paste("KEYT")
        await calc.page.locator("#face").focus()
        await calc.page.keyboard.press("Enter")
        await asyncio.sleep(1.5)
        await calc.js("window.__klog.length = 0")
        events = await hold(calc, "ArrowRight", seconds=3)
        await asyncio.sleep(.5)
        sent = [e[2] for e in await calc.js("window.__klog") if e[0] == "s"]
        check(f"Right held 3 s while a program runs: one press and one release for {events} keydowns",
              sent == [1, 0], str(sent[:12]))
        check("no page errors", not calc.errors, "; ".join(calc.errors[:3]))
        await calc.context.close()


async def main():
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("browsers", nargs="*", default=["chromium", "firefox"])
    parser.add_argument("--speed", type=int)
    parser.add_argument("--rate", type=int, default=RATE, help="repeats a second")
    arguments = parser.parse_args()
    globals()["RATE"] = arguments.rate
    async with async_playwright() as playwright:
        for name in arguments.browsers:
            await session(playwright, name, arguments.speed)
    if FAILURES:
        print(f"{len(FAILURES)} failed")
        sys.exit(1)
    print("all passed")


if __name__ == "__main__":
    asyncio.run(main())
