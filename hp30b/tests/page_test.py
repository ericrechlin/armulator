#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-2.0-or-later
"""The 30b's page, in Chromium and Firefox.

    python3 hp30b/tests/page_test.py --rom HP30B.bin [--included build/30b.html] [--shots DIR]

Uses build/30b-nofw.html, which asks for the ROM. --included also checks that
the page carrying the ROM starts by itself.
"""
import argparse
import asyncio
import sys
import tempfile
from pathlib import Path

from playwright.async_api import async_playwright

ROOT = Path(__file__).resolve().parents[2]
failures = []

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
    print(f"{'ok  ' if good else 'FAIL'}  {name}" + (f" — {detail}" if detail else ""), flush=True)
    if not good:
        failures.append(name)


class Calculator:
    def __init__(self, page):
        self.page = page
        self.errors = []
        page.on("pageerror", lambda error: self.errors.append(str(error)))

    async def display(self):
        return await self.page.evaluate("globalThis.lite?.display() ?? null")

    async def until(self, expression):
        """The page's security policy does not allow Playwright's own waiting."""
        for _ in range(400):
            if await self.page.evaluate(expression):
                return
            await self.page.wait_for_timeout(50)
        raise AssertionError(f"never true: {expression}")

    async def settled(self):
        """Every key has reached the firmware, and it has finished with them."""
        await self.page.wait_for_timeout(100)
        await self.until("lite.waiting()")
        await self.page.wait_for_timeout(300)

    async def number(self):
        await self.settled()
        shown = await self.display()
        return shown and shown["number"]

    async def press(self, *keys):
        for key in keys:
            await self.page.keyboard.press(key)

    async def type(self, text):
        await self.page.keyboard.type(text, delay=5)

    async def off(self):
        await self.settled()
        await self.page.wait_for_timeout(700)   # a display dark for half a second
        return await self.page.evaluate("lite.off()")


async def run(engine, arguments, work):
    browser = await engine.launch()
    context = await browser.new_context(viewport={"width": 700, "height": 900}, accept_downloads=True)
    page = await context.new_page()
    calc = Calculator(page)
    await page.goto((ROOT / "build/30b-nofw.html").as_uri())
    await page.wait_for_selector("#loader", state="visible")
    wrong = work / "wrong.bin"
    wrong.write_bytes(bytes(1000))
    await page.set_input_files("#rom-file", wrong)
    await page.wait_for_timeout(300)
    said = await page.inner_text("#loader-status")
    check("a file of the wrong size is refused", "131,072" in said, said)
    await page.set_input_files("#rom-file", arguments.rom)
    await page.wait_for_selector("#stage[data-running]")
    check("the calculator starts from the chosen ROM", await calc.number() == "0.00", await calc.number())

    icons = await page.evaluate(ICONS)
    check("the page sets its icon at load: 16, 32 and 64 px pictures with something drawn",
          [i["width"] for i in icons] == [16, 32, 64] and all(i["png"] and i["drawn"] > i["width"] and i["colors"] > 2 for i in icons), str(icons))

    await calc.type("12+30=")
    check("adds", await calc.number() == "42.00", await calc.number())
    await calc.type("1234567.5+1=")
    check("fast typing loses no key", await calc.number() == "1.234.568.50", await calc.number())
    await calc.press("Escape")
    await calc.type("7711")
    check("a key twice in a row counts twice", await calc.number() == "7.711", await calc.number())

    await calc.press("Escape")
    await page.keyboard.down("5")
    await page.wait_for_timeout(300)
    await page.keyboard.up("5")
    check("a key held briefly enters one digit", (await calc.number()).rstrip("_") == "5", await calc.number())

    # Shift then ( opens the mode menu; the arrow keys walk it, and repeat when held.
    await calc.press("Escape", "Tab", "(")
    await calc.settled()
    menu = await calc.display()
    await calc.press("ArrowDown")
    await calc.settled()
    after = await calc.display()
    check("a tap of an arrow moves one item of the mode menu", any(menu["dots"]) and after["dots"] != menu["dots"],
          f'{menu["dots"][:4]} then {after["dots"][:4]}')
    await calc.press("ArrowUp")
    await calc.settled()
    check("and the other arrow moves back", (await calc.display())["dots"] == menu["dots"])

    # With the mouse, on the face's own keys (codes: column * 6 + row).
    await calc.press("Escape")
    await calc.settled()
    keys = {key["code"]: key for key in await page.evaluate("lite.keys()")}
    box = await page.locator("#face").bounding_box()
    scale = box["width"] / await page.evaluate("document.getElementById('face').width")
    check("the face has its 37 keys", len(keys) == 37, str(len(keys)))
    for code in (27, 28, 19, 39):   # 6 × 7 =
        key = keys[code]
        await page.mouse.click(box["x"] + (key["x"] + key["w"] / 2) * scale,
                               box["y"] + (key["y"] + key["h"] / 2) * scale, delay=80)
    check("keys clicked on the face calculate", await calc.number() == "42.00", await calc.number())

    await calc.press("Escape")
    await calc.type("12")
    await calc.press("m")   # PMT
    await calc.settled()
    shown = await calc.display()
    check("the message line shows the stored payment", shown["number"] == "12.00" and any(shown["dots"]), str(shown))
    if arguments.shots:
        await page.screenshot(path=arguments.shots / f"30b-{engine.name}.png")

    await calc.press("Escape", "Escape")
    await calc.type("77")
    typing = await calc.number()   # with the cursor, "77_"
    await calc.until("!lite.unsaved()")
    await page.reload()
    await page.wait_for_selector("#stage[data-running]")
    check("a reload keeps what was being typed", typing.startswith("77") and await calc.number() == typing,
          f"{typing} then {await calc.number()}")
    await calc.type("1")
    check("and typing goes on", await calc.number() == "771", await calc.number())

    await calc.press("Escape", "Tab")
    await calc.settled()
    check("Shift shows its arrow", (await calc.display())["lit"] & 1 << 4, str(await calc.display()))
    await calc.press("Escape")
    check("Shift then ON switches off", await calc.off())
    said = await page.inner_text("#status")
    check("and the page says so", "off" in said, said)
    await calc.until("!lite.unsaved()")
    await page.reload()
    await page.wait_for_selector("#stage[data-running]")
    check("a reload leaves it off", await calc.off())
    await calc.press("Escape")
    check("ON switches it on again", not await calc.off() and await calc.number() is not None)

    await calc.press("Escape", "Escape")
    await calc.type("456")
    check("typing right after ON arrives", await calc.number() == "456", str(await calc.number()))
    await page.click("#settings-link")
    async with page.expect_download() as download:
        await page.click("#state-save")
    saved = work / "saved.30bstate"
    await (await download.value).save_as(saved)
    await page.keyboard.press("Escape")
    await calc.settled()
    await calc.press("Escape")
    await calc.type("9")
    await calc.settled()
    await page.click("#settings-link")
    await page.set_input_files("#state-file", saved)
    await page.wait_for_selector("#settings", state="hidden")
    await calc.until("document.activeElement.id === 'face'")   # typing goes to the calculator again
    await calc.type("7")
    check("a saved state opens", await calc.number() == "4.567", await calc.number())

    await page.click("#keyboard")
    check("Keyboard labels marks the keys", await page.locator(".mapped-key").count() > 30)
    check("no page error", not calc.errors, str(calc.errors))

    if arguments.included:
        second = await browser.new_page(viewport={"width": 700, "height": 900})
        other = Calculator(second)
        await second.goto(arguments.included.resolve().as_uri())
        await second.wait_for_selector("#stage[data-running]")
        check("the page with the ROM starts by itself", await other.number() == "0.00", await other.number())
        check("no page error with the included ROM", not other.errors, str(other.errors))
    await browser.close()


async def main():
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--rom", type=Path, required=True)
    parser.add_argument("--included", type=Path)
    parser.add_argument("--shots", type=Path)
    arguments = parser.parse_args()
    async with async_playwright() as playwright:
        for engine in (playwright.chromium, playwright.firefox):
            print(f"== {engine.name}", flush=True)
            with tempfile.TemporaryDirectory() as work:
                await run(engine, arguments, Path(work))
    print(f"{len(failures)} failed" if failures else "all passed")
    sys.exit(1 if failures else 0)


asyncio.run(main())
