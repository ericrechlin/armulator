#!/usr/bin/env python3
"""Paste the long program many times with every key send and read logged.

    python3 page/test_paste_stray.py [chromium] [firefox] [--runs 30] [--busy 4] [--out DIR]

Looks for a stray character in a pasted program. Each run is read back from the
calculator's drive and compared byte for byte. Every key sent to the firmware, and
every moment the firmware read a packet from its queue, is logged (the exports of the
module are wrapped before the page starts). A run that differs is written to DIR as
JSON with the log, and the keys sent are compared with the keys Paste planned.
"""
import argparse
import asyncio
import itertools
import json
import subprocess
import sys
import tempfile
import time
from pathlib import Path

from playwright.async_api import async_playwright

sys.dont_write_bytecode = True
from test import PAGE, check, FAILURES  # noqa: E402
from test_lastcalc import attach, first_run  # noqa: E402
from test_paste import KEYLOG, ONE, Paster, text_of  # noqa: E402

HERE = Path(__file__).resolve().parent

def names():
    for length in (2, 3):
        for letters in itertools.product("ABC", repeat=length):
            yield "".join(letters)


def planned(program):
    out = subprocess.run(["node", str(HERE / "plan_keys.mjs"), str(HERE / "test_paste_program.txt"), "--editor"],
                         capture_output=True, text=True, check=True).stdout
    return [k for k in json.loads(out)["ops"] if isinstance(k, int)]


async def session(playwright, browser, program, runs, busy, out):
    print(f"== {browser}", flush=True)
    expected = planned(program)
    wanted = program.replace("\r\n", "\n").rstrip("\n")
    bad = 0
    with tempfile.TemporaryDirectory() as work:
        file = Path(work) / "prime.html"
        file.write_bytes(PAGE.read_bytes())
        calc = Paster(browser, None)
        options = {"permissions": ["clipboard-read", "clipboard-write"]} if browser == "chromium" else {}
        calc.context = await getattr(playwright, browser).launch_persistent_context(
            str(Path(work) / "profile"), viewport={"width": 900, "height": 950}, offline=True, **options)
        await calc.context.add_init_script(KEYLOG)
        await attach(calc, file)
        await first_run(calc)
        burners = [subprocess.Popen([sys.executable, "-c", "while True: pass"]) for _ in range(busy)]
        try:
            for run, title in zip(range(runs), names()):
                await calc.js("window.__klog.length = 0")
                await calc.new_document(ONE, title)
                await calc.js("window.__klog.length = 0")
                started = time.time()
                message = await calc.paste(program)
                took = time.time() - started
                log = await calc.js("window.__klog")
                await calc.leave_and_save()
                drive = await calc.disk()
                found = [d for path, d in drive.items() if path.lower().endswith(f"{title.lower()}.hpprgm")]
                stored = text_of(found[0]).replace("\r\n", "\n").replace("\r", "\n") if found else ""
                at = stored.find(wanted.split("\n")[0])
                exact = bool(found) and at >= 0 and stored[at:at + len(wanted)] == wanted
                downs = [e[1] for e in log if e[0] == "s" and e[2] and e[3]]
                refused = sum(1 for e in log if e[0] == "s" and not e[3])
                print(f"  run {run + 1:2} {title}: {'exact' if exact else 'DIFFERENT'} in {took:.0f} s, "
                      f"{len(downs)} keys sent ({len(expected)} planned), {refused} refused", flush=True)
                if not exact:
                    bad += 1
                    first = next((i for i, (a, b) in enumerate(zip(wanted, stored[at:])) if a != b), None)
                    mismatch = next((i for i, (a, b) in enumerate(zip(downs, expected)) if a != b), None)
                    report = {"browser": browser, "run": run + 1, "name": title, "message": message,
                              "first_difference": first,
                              "wanted_around": wanted[max(0, (first or 0) - 40):(first or 0) + 40],
                              "stored_around": stored[at + max(0, (first or 0) - 40):at + (first or 0) + 40],
                              "keys_sent": len(downs), "keys_planned": len(expected),
                              "first_key_that_differs_from_plan": mismatch, "log": log}
                    (out / f"{browser}-run{run + 1}.json").write_text(json.dumps(report))
                    print(f"      first difference at character {first}: wanted {report['wanted_around']!r} "
                          f"stored {report['stored_around']!r}; keys differ from plan at {mismatch}", flush=True)
        finally:
            for burner in burners:
                burner.kill()
                burner.wait()
        check(f"{browser}: {runs} runs, every program read back byte for byte", bad == 0, f"{bad} differ")
        check(f"{browser}: no page errors", not calc.errors, "; ".join(calc.errors[:3]))
        await calc.context.close()


async def main():
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("browsers", nargs="*", default=["chromium", "firefox"])
    parser.add_argument("--runs", type=int, default=30)
    parser.add_argument("--busy", type=int, default=4)
    parser.add_argument("--out", type=Path, required=True)
    arguments = parser.parse_args()
    program = (HERE / "test_paste_program.txt").read_text(encoding="utf-8")
    async with async_playwright() as playwright:
        for browser in arguments.browsers:
            await session(playwright, browser, program, arguments.runs, arguments.busy, arguments.out)
    if FAILURES:
        sys.exit(1)
    print("all passed")


if __name__ == "__main__":
    asyncio.run(main())
