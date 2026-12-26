#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-2.0-or-later
"""What a page shows while it is still loading, over a slow connection.

    python3 lite/tests/loading_test.py [chromium] [firefox] [--models 39gii,30b] [--site]

A web server in this script sends the pages of build/ (with --site, build/site/) at a set speed. The ring turns
until the calculator is there, a large download says how much of it has come, one that breaks off says so, and
where nothing may move the page says it in words.
"""
import argparse
import asyncio
import functools
import http.server
import re
import sys
import threading
import time
from pathlib import Path

from playwright.async_api import async_playwright

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "site/tests"))
from served import file_of, mark  # noqa: E402

PAGES = {"10bii": "10biiplus", "17b": "17biiplus"}
failed = []


def check(name, good, detail=""):
    print(f"{'ok  ' if good else 'FAIL'}  {name}{f' — {detail}' if detail and not good else ''}", flush=True)
    if not good:
        failed.append(name)


class Slow(http.server.SimpleHTTPRequestHandler):
    """The calculator's file in `seconds`, or only `part` of it; everything else at once."""
    seconds, part, slow, ends, pause = 0, 1, "", True, 0

    def log_message(self, *arguments):
        pass

    def end_headers(self):
        self.send_header("Cache-Control", "no-store")
        super().end_headers()

    def copyfile(self, source, output):
        data = source.read()
        if not self.path.endswith(self.slow):
            output.write(data)
            return
        steps = max(1, int(self.seconds * 20))
        size = len(data) // steps + 1
        try:
            for step in range(int(steps * self.part)):
                output.write(data[step * size:(step + 1) * size])
                output.flush()
                time.sleep(self.seconds / steps)
                if self.pause and step == int(steps * .9):     # the page has its own watcher by then
                    time.sleep(self.pause)
        except OSError:   # the page has gone
            pass
        while not self.ends:            # the connection stays, but nothing more comes
            time.sleep(.2)
        self.close_connection = True

    def send_error(self, *arguments, **more):
        self.close_connection = True
        super().send_error(*arguments, **more)

    def do_GET(self):
        if self.part == 0 and self.path.endswith(self.slow):
            self.send_error(404)
        else:
            super().do_GET()


LOOK = """(() => {
  const ring = document.getElementById("face-loading"), turning = ring?.querySelector("svg");
  const seen = element => !!element && getComputedStyle(element).visibility === "visible" && element.getClientRects().length > 0;
  const box = turning?.getBoundingClientRect(), text = document.getElementById("loading-text");
  const area = document.getElementById("stage-area").getBoundingClientRect();
  return { there: !!ring, seen: seen(turning), turn: turning && getComputedStyle(turning).transform, state: document.readyState,
    middle: box && [box.x + box.width / 2 - area.x - area.width / 2, box.y + box.height / 2 - area.y - area.height / 2],
    progress: document.getElementById("loading-progress")?.textContent ?? "", words: text && text.getBoundingClientRect().width > 20,
    face: seen(document.getElementById("face")), running: "running" in document.getElementById("stage").dataset,
    said: [...document.querySelectorAll("#status, #status-live, #failed-text")].map(line => line.textContent),
    delay: ring?.getAnimations()[0]?.effect.getTiming().delay };
})()"""


async def look(page):
    try:
        return await page.evaluate(LOOK)
    except Exception:   # nothing of it is there yet
        return None


async def slow_page(browser, address, name, large):
    context = await browser.new_context(viewport={"width": 900, "height": 700})
    page = await context.new_page()
    errors = []
    page.on("pageerror", lambda error: errors.append(str(error)))
    Slow.seconds, Slow.part = 5, 1
    seen = []
    await page.goto(address, wait_until="commit")
    end = time.monotonic() + 90
    while time.monotonic() < end:
        now = await look(page)
        if now:
            seen.append(now)
            if now["running"]:
                break
        await asyncio.sleep(.1)
    await asyncio.sleep(.5)
    last = await look(page)
    waiting = [now for now in seen if now["seen"]]
    check(f"{name}: a ring shows while it is loading", len(waiting) > 20, f"{len(waiting)} of {len(seen)} looks")
    if not waiting:
        return
    check(f"{name}: it turns", len({now["turn"] for now in waiting}) > len(waiting) / 2)
    check(f"{name}: in the middle of the room for the calculator", max(abs(side) for side in waiting[-1]["middle"]) < 30, str(waiting[-1]["middle"]))
    delay = next(now["delay"] for now in seen if now["there"])   # the first looks can come before the ring's part of the page
    check(f"{name}: not in the first moment", delay == 300, str(delay))
    check(f"{name}: never over the calculator", not any(now["seen"] and now["face"] for now in seen))
    check(f"{name}: and the calculator comes in its place", last["face"] and last["running"] and not last["seen"], str(last))
    parts = [re.fullmatch(r"(\d+\.\d) of (\d+(?:\.\d)?) MB", now["progress"]) for now in waiting if now["progress"]]
    if large:
        done = [float(part[1]) for part in parts if part]
        check(f"{name}: how much has come is under it", parts and all(parts) and len(set(done)) > 8 and done == sorted(done)
              and abs(done[-1] - float(parts[-1][2])) <= .5, str([now["progress"] for now in waiting][::6]))
    else:
        check(f"{name}: a small one gives no numbers", not parts)
    check(f"{name}: without messages and errors", not set(last["said"]) - {"", "Starting the calculator…"} and not errors, f"{last['said']} {errors}")
    await context.close()


async def broken_off(browser, address, name, site):
    context = await browser.new_context(viewport={"width": 900, "height": 700})
    page = await context.new_page()
    Slow.seconds, Slow.part = 1, .5
    try:
        await page.goto(address, wait_until="commit")
    except Exception:
        pass
    end, now = time.monotonic() + 40, None
    while time.monotonic() < end:
        now = await look(page)
        if now and any(now["said"]):
            break
        await asyncio.sleep(.2)
    said = ("could not be loaded",) if site else ("did not load completely", "has stopped")   # which one is up to the browser
    check(f"{name}: a download that breaks off is said, and the ring goes",
          now and any(text in line for text in said for line in now["said"]) and not now["seen"], str(now))
    Slow.seconds, Slow.part = 0, 1
    if site:
        await page.click("#retry")
    else:
        await page.reload()
    for _ in range(300):
        now = await look(page)
        if now and now["running"]:
            break
        await asyncio.sleep(.1)
    check(f"{name}: and it can be loaded again", now and now["running"], str(now))
    await context.close()


async def site_fails(browser, address, model):
    """The site's own files, and a model's file whose connection stays open: each fault is said, and Try again helps."""
    async def one(what, slow, part, ends, text):
        context = await browser.new_context(viewport={"width": 900, "height": 700})
        page = await context.new_page()
        Slow.seconds, Slow.part, Slow.slow, Slow.ends = .5, part, slow, ends
        try:
            await page.goto(address, wait_until="commit")
        except Exception:
            pass
        end, now = time.monotonic() + 40, None
        while time.monotonic() < end:
            now = await look(page)
            if now and any(now["said"]):
                break
            await asyncio.sleep(.2)
        check(f"{what}: it is said, and the ring goes", now and any(one in line for one in text for line in now["said"]) and not now["seen"], str(now))
        Slow.seconds, Slow.part, Slow.ends = 0, 1, True
        await page.click("#retry", no_wait_after=True)
        for _ in range(300):
            now = await look(page)
            if now and now["running"]:
                break
            await asyncio.sleep(.1)
        check(f"{what}: and Try again brings the calculator", now and now["running"] and not set(now["said"]) - {"", "Starting the calculator…"}, str(now))
        await context.close()
    # The page is cut behind its own watcher: before that there is nothing to say it.
    script = f"/{next((ROOT / 'build/site').glob('site-*.js')).name}"
    await one("the site's script is missing", script, 0, True, [f"{script[1:]} could not be loaded"])
    await one("the site's script breaks off", script, .5, True, ["did not load completely", f"{script[1:]} could not be loaded"])   # which one is up to the browser
    await one("the site's page breaks off", "/", .9, True, ["did not load completely"])
    await one(f"{model}'s file is missing", f"models/{file_of(model).name}", 0, True, ["answered 404"])
    await one(f"{model}'s download stands still", f"models/{file_of(model).name}", .5, False, ["has stopped"])


async def goes_on(browser, address, name, slow):
    """The page's own download stands still for longer than it is patient, and then goes on."""
    context = await browser.new_context(viewport={"width": 900, "height": 700})
    page = await context.new_page()
    Slow.seconds, Slow.part, Slow.slow, Slow.pause = 1, 1, slow, 24
    await page.goto(address, wait_until="commit")
    seen, end = [], time.monotonic() + 90
    while time.monotonic() < end:
        now = await look(page)
        if now:
            seen.append(now)
            if now["running"]:
                break
        await asyncio.sleep(.2)
    Slow.seconds, Slow.pause = 0, 0
    told = [now for now in seen if any("stopped" in line or "completely" in line for line in now["said"])]
    check(f"{name}: a download that stands still is said", told and not told[-1]["seen"], str(seen[-1:]))
    last = seen[-1] if seen else {"running": False, "said": []}
    check(f"{name}: and when it goes on the message goes and the calculator comes",
          last["running"] and not set(last["said"]) - {"", "Starting the calculator…"}, str(last))
    await context.close()


async def without_motion(browser, address, name):
    context = await browser.new_context(viewport={"width": 900, "height": 700}, reduced_motion="reduce")
    page = await context.new_page()
    Slow.seconds, Slow.part = 3, 1
    await page.goto(address, wait_until="commit")
    await asyncio.sleep(1.5)
    first = await look(page)
    await asyncio.sleep(.3)
    second = await look(page)
    check(f"{name}: where nothing may move it stands still, with the word", first and second and first["seen"] and first["words"]
          and first["turn"] == second["turn"] == "none", f"{first} {second}")
    await context.close()


async def main():
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("engines", nargs="*", default=["chromium", "firefox"])
    parser.add_argument("--models", default="39gii,30b")
    parser.add_argument("--site", action="store_true")
    arguments = parser.parse_args()
    folder = ROOT / "build" / ("site" if arguments.site else "")
    server = http.server.ThreadingHTTPServer(("127.0.0.1", 0), functools.partial(Slow, directory=str(folder)))
    threading.Thread(target=server.serve_forever, daemon=True).start()
    async with async_playwright() as playwright:
        for engine in arguments.engines:
            print(f"== {engine}", flush=True)
            browser = await getattr(playwright, engine).launch()
            for model in arguments.models.split(","):
                Slow.slow = f"models/{file_of(model).name}" if arguments.site else f"{PAGES.get(model, model)}.html"
                size = (folder / Slow.slow).stat().st_size
                address = f"http://127.0.0.1:{server.server_port}/" + (mark(model) if arguments.site else Slow.slow)
                name = f"{model}{' on the site' if arguments.site else ''}"
                try:
                    await slow_page(browser, address, name, size >= 4e6)
                    await broken_off(browser, address, name, arguments.site)
                    await without_motion(browser, address, name)
                    if size < 4e6:
                        await goes_on(browser, address, name, "/" if arguments.site else Slow.slow)
                except Exception as error:
                    check(f"{name}: ran", False, repr(error)[:400])
            if arguments.site:
                try:
                    await site_fails(browser, f"http://127.0.0.1:{server.server_port}/" + mark(model), model)
                except Exception as error:
                    check("the site's faults: ran", False, repr(error)[:400])
            await browser.close()
    server.shutdown()
    print(f"\n{len(failed)} failed" if failed else "\nall passed")
    raise SystemExit(bool(failed))


if __name__ == "__main__":
    asyncio.run(main())
