#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-2.0-or-later
"""The 30b's and the 20b's page, in Chromium and Firefox.

    python3 hp30b/tests/page_test.py --rom HP30B.bin [--model 20b] [--included build/30b.html] [--shots DIR]

Uses build/30b-nofw.html (20b-nofw.html), which asks for the ROM. --included also checks that
the page carrying the ROM starts by itself.
"""
import argparse
import asyncio
import json
import re
import sys
import tempfile
from pathlib import Path

from playwright.async_api import TimeoutError as PlaywrightTimeout, async_playwright

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "lite/tools"))
from drop import drop  # noqa: E402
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


# What the core is to report (core/src/memory.rs), made up.
REPORT = "\n".join(("stack\tX\t4.567", "stack\tY\t2.00", "state\tMode\tRPN", "register\t0\t12.00",
                    "financial\tI/YR\t<b>7</b>", "program\t0\tINPUT", "program\t0\t+", "program\t3\tRCL 0"))


async def panels(page, calc, arguments, engine):
    text = lambda: page.inner_text("#memory-panel")
    programmable = arguments.model == "30b"
    check("the panel starts shut", not await page.is_visible("#memory-panel"))
    check("Program memory is offered only on the 30b", await page.is_visible("#program-button") == programmable)
    width = (await page.locator("#face").bounding_box())["width"]
    # 42 into N, then look at the panel: the calculator's own numbers.
    await calc.press("Escape", "Escape")
    await calc.type("42")
    await calc.press("n")
    await calc.settled()
    await page.click("#memory-button")
    await page.wait_for_timeout(600)   # the face is laid out again beside the panel
    row = lambda name: page.locator(f'#memory-panel tr:has(th:text-is("{name}")) td').first.inner_text()
    shown = await text()
    check("Stack and registers shows the calculator's own numbers: N is 42",
          await row("N") == "42" and await row("P/YR") == "12" and await row("Last result") is not None
          and all(word in shown for word in ("State", "Mode", "Memory registers", "Financial")), shown.replace("\n", " | "))
    await page.evaluate("lite.memory('')")
    check("an empty report says it cannot be read", "cannot be read here yet" in await text(), await text())
    await page.evaluate("lite.memory(null)")
    panel, face = await page.locator("#memory-panel").bounding_box(), await page.locator("#face").bounding_box()
    check("the panel is beside the calculator, not over it", panel["x"] >= face["x"] + face["width"], f"{panel} {face} {width}")

    await page.evaluate("text => lite.memory(text)", REPORT)
    shown = await text()
    check("it lists stack, state, registers and financial registers",
          all(word in shown for word in ("Stack", "4.567", "State", "RPN", "Memory registers", "Financial", "<b>7</b>"))
          and "RCL 0" not in shown, shown.replace("\n", " | "))
    if arguments.shots:
        await page.screenshot(path=arguments.shots / f"{arguments.model}-memory-{engine}.png")

    if programmable:
        await page.click("#program-button")
        steps = await page.locator("#memory-panel li").all_inner_texts()
        check("Program memory lists program 0", steps == ["INPUT", "+"], str(steps))
        await page.select_option("#program", "3")
        steps = await page.locator("#memory-panel li").all_inner_texts()
        check("and the one picked from the list", steps == ["RCL 0"], str(steps))
        if arguments.shots:
            await page.screenshot(path=arguments.shots / f"30b-program-{engine}.png")
        await page.select_option("#program", "9")
        check("an empty program says so", "Program 9 is empty." in await text())
        # The list, once the keyboard has moved to it, is worked with the keyboard.
        await page.select_option("#program", "0")
        shown = await calc.display()
        await page.keyboard.press("Shift")
        await page.focus("#program")
        await page.keyboard.press("ArrowDown")
        await page.wait_for_timeout(200)
        check("an arrow key on the list picks the next program and presses no calculator key",
              await page.input_value("#program") == "1" and await calc.display() == shown,
              f'{await page.input_value("#program")} {await calc.display()}')

    # A narrow screen: the panel goes underneath.
    await page.set_viewport_size({"width": 390, "height": 780})
    await page.wait_for_timeout(300)
    panel, face = await page.locator("#memory-panel").bounding_box(), await page.locator("#face").bounding_box()
    check("on a narrow screen it is under the calculator",
          panel["y"] >= face["y"] + face["height"] - 1 and panel["width"] > 380, f"{panel} {face}")
    if arguments.shots:
        await page.screenshot(path=arguments.shots / f"{arguments.model}-narrow-{engine}.png")
    await page.set_viewport_size({"width": 700, "height": 900})

    await page.click("#memory-close")
    check("Close shuts the panel", not await page.is_visible("#memory-panel"))
    await calc.press("Escape", "Escape")
    await calc.type("8")
    check("and typing goes to the calculator again", await calc.number() == "8", str(await calc.number()))
    await page.evaluate("lite.memory(null)")

    if programmable:
        # A program typed on the keyboard: PRGM, INPUT to edit, 12 + 3. =, sqrt, and RCL with Shift held (Stop).
        async def tap(*keys):
            for key in keys:
                await page.keyboard.press(key)
                await calc.settled()
        await tap("Tab", ")", " ")
        await calc.type("12")
        await calc.settled()
        await tap("+")
        await calc.type("3.")
        await calc.settled()
        await tap("Enter", "Tab", "*")
        await page.keyboard.down("Tab")
        await page.wait_for_timeout(900)
        await page.keyboard.press("l")
        await page.wait_for_timeout(500)
        await page.keyboard.up("Tab")
        await calc.settled()
        await tap("Tab", ")")
        await page.click("#program-button")
        await page.select_option("#program", "0")
        try:
            await calc.until("document.querySelectorAll('#memory-panel li').length >= 8")
        except AssertionError:
            pass   # the check below says what was there
        steps = await page.locator("#memory-panel li").all_inner_texts()
        check("Program memory lists the program that was typed", steps == ["1", "2", "+", "3", ".", "=", "sqrt", "Stop"], str(steps))
        await page.select_option("#program", "1")
        await page.wait_for_timeout(500)
        check("and the next one is empty", "Program 1 is empty." in await text(), await text())
        await page.select_option("#program", "0")
        await page.wait_for_timeout(500)
        check("the list can be gone back to", len(await page.locator("#memory-panel li").all_inner_texts()) == 8)
        await page.click("#memory-close")
        await page.wait_for_timeout(600)   # the face is laid out at its full width again


async def held_off(page, calc, arguments):
    """Switched off with ON/CE held down for half a second (longer than the firmware's key repeat), then let go.
    On a page of its own, with nothing remembered: the 20b stays awake while it sees ON held, so it must be told of the
    release even though the screen is dark by then."""
    if not arguments.included:
        return
    context = await page.context.browser.new_context(viewport=page.viewport_size)
    page = await context.new_page()
    await page.goto(arguments.included.resolve().as_uri())
    await page.wait_for_selector("#stage[data-running]")

    async def becomes(expression, tries=50):
        for _ in range(tries):
            if await page.evaluate(expression):
                return True
            await page.wait_for_timeout(100)
        return False
    await becomes("lite.waiting()", 100)
    await page.focus("#face")
    await page.keyboard.press("Tab")
    await page.wait_for_timeout(400)
    await page.keyboard.down("Escape")
    await page.wait_for_timeout(500)
    await page.keyboard.up("Escape")
    check("Shift, then a held ON switches off", await becomes("lite.off()"))
    await page.wait_for_timeout(1500)
    await page.keyboard.press("Escape")
    check("and a quick ON switches it on again", await becomes("!lite.off()"))
    calc = Calculator(page)     # of this page
    shown = await calc.number()
    check("with its number on the glass", bool(shown), repr(shown))
    await page.keyboard.press("5")
    check("and the next key goes on", await calc.number() == "5" and not await calc.off(), repr(await calc.number()))
    await context.close()


async def two_keys(page, calc, arguments, engine):
    """PMT and ON/CE held together, as the self-test needs: from the keyboard, and with the mouse."""
    PMT, ON = 3, 36
    held = lambda: page.evaluate("lite.held().sort((a, b) => a - b)")
    await page.click("#face", position={"x": 2, "y": 2})   # typing goes to the calculator
    await page.keyboard.down("m")
    await page.keyboard.down("Escape")
    check("two keys of the keyboard are down together", await held() == [PMT, ON], str(await held()))
    await page.keyboard.up("Escape")
    check("one let go leaves the other", await held() == [PMT], str(await held()))
    await page.keyboard.up("m")
    check("and none is down at the end", await held() == [], str(await held()))
    await calc.settled()

    keys = {key["code"]: key for key in await page.evaluate("lite.keys()")}
    box = await page.locator("#face").bounding_box()
    scale = box["width"] / await page.evaluate("document.getElementById('face').width")
    at = lambda code: (box["x"] + (keys[code]["x"] + keys[code]["w"] / 2) * scale,
                       box["y"] + (keys[code]["y"] + keys[code]["h"] / 2) * scale)
    await page.mouse.click(*at(PMT), button="right")
    check("a right click holds a key", await held() == [PMT], str(await held()))
    await page.mouse.click(*at(ON), button="right")
    check("and a second one is held with it", await held() == [PMT, ON], str(await held()))
    if arguments.shots:
        await page.screenshot(path=arguments.shots / f"{arguments.model}-two-keys-{engine}.png")
    await page.mouse.click(*at(ON), button="right")
    check("a right click on a held key lets it go", await held() == [PMT], str(await held()))
    await page.mouse.click(*at(PMT), delay=80)
    check("so does an ordinary click", await held() == [], str(await held()))
    await calc.settled()
    check("no page error from the keys held", not calc.errors, str(calc.errors))


async def chord(browser, arguments, how):
    """Switched off, PMT held, ON/CE pressed and let go, then PMT let go: the test menu scrolls "Tst Screen".
    `how` is "keyboard" or "mouse" (right click holds PMT)."""
    PMT, ON = 3, 36
    page = await browser.new_page(viewport={"width": 700, "height": 900})
    calc = Calculator(page)
    await page.goto(arguments.included.resolve().as_uri())
    await page.wait_for_selector("#stage[data-running]")
    await calc.settled()
    await page.click("#face", position={"x": 2, "y": 2})
    await calc.press("Tab")
    await calc.settled()
    await calc.press("Escape")
    check(f"switched off for the test menu ({how})", await calc.off())
    keys = {key["code"]: key for key in await page.evaluate("lite.keys()")}
    box = await page.locator("#face").bounding_box()
    scale = box["width"] / await page.evaluate("document.getElementById('face').width")
    at = lambda code: (box["x"] + (keys[code]["x"] + keys[code]["w"] / 2) * scale,
                       box["y"] + (keys[code]["y"] + keys[code]["h"] / 2) * scale)
    if how == "keyboard":
        await page.keyboard.down("m")
        await page.wait_for_timeout(500)
        await page.keyboard.down("Escape")
        await page.wait_for_timeout(700)
        await page.keyboard.up("Escape")
        await page.wait_for_timeout(400)
        await page.keyboard.up("m")
    else:
        await page.mouse.click(*at(PMT), button="right")
        await page.wait_for_timeout(500)
        await page.mouse.click(*at(ON), delay=700)
        await page.wait_for_timeout(400)
        await page.mouse.click(*at(PMT), button="right")
    check("PMT and ON/CE do not leave a key down", await page.evaluate("lite.held()") == [])
    async def dots():
        shown = await calc.display()
        return shown and sum(bin(word).count("1") for word in shown["dots"])
    lit = False
    for _ in range(100):
        if not await calc.off() and (await dots() or 0) > 10:
            lit = True
            break
        await page.wait_for_timeout(100)
    check(f"the test menu's message is on the glass ({how})", lit, str(await calc.display()))
    before = (await calc.display())["dots"]
    await page.wait_for_timeout(1500)
    check("and it scrolls", (await calc.display())["dots"] != before)
    check("with no number shown", (await calc.display())["number"] == "", str((await calc.display())["number"]))
    if arguments.shots:
        await page.screenshot(path=arguments.shots / f"{arguments.model}-test-menu-{how}.png")
    await calc.press("Escape")
    check(f"ON/CE leaves the test menu ({how})", bool(await calc.number()) and not await calc.off(), str(await calc.number()))
    await calc.press("5")
    check(f"and the next key goes on ({how})", await calc.number() == "5" and not await calc.off(), str(await calc.number()))
    check("no page error from the chord", not calc.errors, str(calc.errors))
    await page.close()


async def overlay(page, calc, arguments, engine):
    """The stick-on programming-key labels: a choice on the 30b only, off at first."""
    face = "document.getElementById('face').toDataURL()"
    await page.click("#settings-link")
    # The word in front of the ROM buttons is no button: a click on it opens no file chooser.
    row = await page.evaluate("(() => { const r = document.getElementById('rom-load').parentElement.parentElement.getBoundingClientRect();"
                              " return [r.left + 12, r.top + r.height / 2]; })()")
    opened = True
    try:
        async with page.expect_file_chooser(timeout=1500):
            await page.mouse.click(*row)
    except PlaywrightTimeout:
        opened = False
    check("a click on the word ROM in Settings opens no file chooser", not opened)
    if arguments.model != "30b":
        check("no programming overlay to offer", not await page.is_visible("#overlay"))
        await page.keyboard.press("Escape")
        return
    check("the programming overlay is off at first", not await page.is_checked("#overlay"))
    plain = await page.evaluate(face)
    await page.check("#overlay")
    await page.keyboard.press("Escape")
    labelled = await page.evaluate(face)
    check("ticking it draws the labels", labelled != plain)
    if arguments.shots:
        await page.screenshot(path=arguments.shots / f"30b-overlay-{engine}.png")
    await calc.until("!lite.unsaved()")
    await page.reload()
    await page.wait_for_selector("#stage[data-running]")
    check("and the choice is kept", await page.is_checked("#overlay") and await page.evaluate(face) == labelled)
    await page.click("#settings-link")
    await page.uncheck("#overlay")
    await page.keyboard.press("Escape")
    check("unticking takes them off", await page.evaluate(face) == plain)


CHANGED = "This calculator was changed in another tab. Reload the page to go on with it."
STORED = """new Promise(done => { const open = indexedDB.open(NAME, 1);
    open.onsuccess = () => { const get = open.result.transaction("state").objectStore("state").get("current");
        get.onsuccess = () => { open.result.close(); done(get.result?.saved ?? 0); }; }; })"""


async def other_tab(page, arguments):
    """A second tab goes on with the calculator when the first has gone, and not before."""
    context = await page.context.browser.new_context(viewport=page.viewport_size)

    async def tab():
        new = Calculator(await context.new_page())
        await new.page.goto(page.url)
        return new

    async def said(calc, words, seconds):
        """Whether the page says so within that time."""
        for _ in range(int(seconds * 5)):
            if words in await calc.page.inner_text("#status"):
                return True
            await calc.page.wait_for_timeout(200)
        return False

    async def stored(calc):
        names = await calc.page.evaluate("indexedDB.databases().then(all => all.map(one => one.name))")
        path = await calc.page.evaluate("location.pathname")
        name = next(name for name in names if name.endswith(path))
        return await calc.page.evaluate(STORED.replace("NAME", repr(name)))

    first = await tab()
    await first.page.wait_for_selector("#loader", state="visible")   # before that the page does not wait for the file
    await first.page.set_input_files("#rom-file", arguments.rom)
    await first.page.wait_for_selector("#stage[data-running]")
    await first.number()
    await first.type("12")
    await first.until("!lite.unsaved()")
    second = await tab()
    await second.page.wait_for_selector("#stage[data-running]")
    alone = await said(second, "another tab", 5)

    # The first one is loaded again, and then goes on for a while.
    await first.page.reload()
    await first.page.wait_for_selector("#stage[data-running]")
    await first.type("3")
    await first.until("!lite.unsaved()")
    newest = await first.number()
    await second.page.wait_for_timeout(8000)
    check("a tab that is loaded again keeps its calculator; the second one still does not save",
          alone and "another tab" in await second.page.inner_text("#status")
          and "another tab" not in await first.page.inner_text("#status"),
          f"{await first.page.inner_text('#status')!r} {await second.page.inner_text('#status')!r}")

    # It is closed: the second one has what was stored last, not what it started with, and saves.
    await first.page.close()
    over = await said(second, "goes on with its calculator", 20)
    check("when the first tab is closed, the second goes on with its newest calculator", over and await second.number() == newest,
          f"{newest} -> {await second.number()} {await second.page.inner_text('#status')!r}")
    before = await stored(second)
    await second.type("4")
    await second.until("!lite.unsaved()")
    newest = await second.number()
    check("and saves", await stored(second) > before, f"{before} -> {await stored(second)}")

    # A tab with something typed in it is asked. No: it stays as it is, stores nothing and is in nobody's way.
    third, asked = await tab(), []
    await third.page.wait_for_selector("#stage[data-running]")

    async def refuse(dialog):
        asked.append(dialog.message)
        await dialog.dismiss()
    third.page.on("dialog", refuse)
    await third.type("99")
    typed, before = await third.number(), await stored(second)
    await third.page.bring_to_front()
    await second.page.close()
    for _ in range(100):
        if asked:
            break
        await third.page.wait_for_timeout(200)
    await third.type("5")
    await third.page.wait_for_timeout(3000)
    check("a tab that was used is asked first, and a no leaves it and what is stored alone",
          len(asked) == 1 and (await third.number()).replace(".", "") == typed.replace(".", "") + "5" and await stored(third) == before,
          f"{asked} {typed} -> {await third.number()}, {before} -> {await stored(third)}")
    fifth = await tab()
    await fifth.page.wait_for_selector("#stage[data-running]")
    check("a tab opened after that has the stored calculator and saves",
          await fifth.number() == newest and "another tab" not in await fifth.page.inner_text("#status"),
          f"{newest} -> {await fifth.number()} {await fifth.page.inner_text('#status')!r}")

    # Yes: the stored calculator is there, not what was typed.
    sixth = await tab()
    await sixth.page.wait_for_selector("#stage[data-running]")
    asked.clear()

    async def accept(dialog):
        asked.append(dialog.message)
        await dialog.accept()
    sixth.page.on("dialog", accept)
    await sixth.type("77")
    await fifth.type("6")
    await fifth.until("!lite.unsaved()")
    newest = await fifth.number()
    await sixth.page.bring_to_front()
    await fifth.page.close()
    over = await said(sixth, "goes on with its calculator", 20)
    check("after a yes it goes on with the stored calculator", over and len(asked) == 1 and await sixth.number() == newest,
          f"{asked} {newest} -> {await sixth.number()}")
    # The first tab went on with another ROM, which this one does not have: its calculator is left alone.
    seventh = await tab()
    await seventh.page.wait_for_selector("#stage[data-running]")
    other = bytearray(Path(arguments.rom).read_bytes())
    empty = max(re.finditer(rb"(?s)(.)\1{31,}", bytes(other)), key=lambda run: len(run.group()))   # nothing is there
    other[(empty.start() + empty.end()) // 2] ^= 1
    async with sixth.page.expect_navigation():
        await sixth.page.set_input_files("#rom-file", {"name": "other.bin", "mimeType": "application/octet-stream", "buffer": bytes(other)})
    await sixth.page.wait_for_selector("#stage[data-running]")
    await sixth.number()
    await sixth.page.wait_for_timeout(2000)
    await sixth.type("456")
    await sixth.until("!lite.unsaved()")
    newest = await sixth.number()
    async def left_alone(calc, what):
        """The page says that it cannot go on, runs on with its own calculator and stores nothing."""
        before = await stored(calc)
        over = await said(calc, CHANGED, 20)
        await calc.type("77")
        await calc.page.wait_for_timeout(1000)
        await calc.page.evaluate("document.querySelector('#status').textContent = ''")
        back = await said(calc, CHANGED, 5)
        await calc.type("7")
        await calc.page.wait_for_timeout(3000)
        check(f"{what}: the second tab says so, runs on and stores nothing", over and back and (await calc.number()).endswith("777")
              and await stored(calc) == before, f"{over} {back} {await calc.number()} {before} -> {await stored(calc)}")
        return before
    await sixth.page.close()
    before = await left_alone(seventh, "after another ROM in the first tab")
    await seventh.page.reload()
    await seventh.page.wait_for_selector("#stage[data-running]")
    kept = await stored(seventh)
    got = await seventh.number()
    await seventh.type("8")
    await seventh.until("!lite.unsaved()")
    check("loaded again, it has that calculator and saves", kept == before and "456" in newest and got == newest
          and await stored(seventh) > before, f"{newest} -> {got} {before} {kept} -> {await stored(seventh)}")
    # The same with a calculator of another version of the page.
    eighth = await tab()
    await eighth.page.wait_for_selector("#stage[data-running]")
    names = await seventh.page.evaluate("indexedDB.databases().then(all => all.map(one => one.name))")
    path = await seventh.page.evaluate("location.pathname")
    name = next(name for name in names if name.endswith(path))
    await seventh.page.evaluate("""name => new Promise(done => { const open = indexedDB.open(name, 1); open.onsuccess = () => {
        const store = open.result.transaction("state", "readwrite").objectStore("state"), get = store.get("current");
        get.onsuccess = () => { store.put({...get.result, format: 99}, "current").onsuccess = () => { open.result.close(); done(); }; }; }; })""", name)
    await seventh.page.close()
    await left_alone(eighth, "after another version of the page in the first tab")
    check("no page error in the tabs", not any(c.errors for c in (first, second, third, fifth, sixth, seventh, eighth)))
    await context.close()


# A page loaded with #fail in its address cannot open the stored calculator.
FAILS = """if (location.hash === "#fail") {
    const made = WebAssembly.instantiate;
    WebAssembly.instantiate = async (...all) => {
        const result = await made.apply(WebAssembly, all), { exports } = result;
        return exports?.core30b_load ? { exports: { ...exports, core30b_load: () => 1 } } : result;   // not the engine that draws the face
    };
}"""


async def not_opened(page, arguments):
    """A stored calculator that does not open is kept until a new one is started on purpose."""
    context = await page.context.browser.new_context(viewport=page.viewport_size)
    await context.add_init_script(FAILS)

    async def tab():
        new = Calculator(await context.new_page())
        new.page.on("dialog", lambda dialog: asyncio.ensure_future(dialog.accept()))
        await new.page.goto(page.url)
        return new

    async def stored(calc):
        names = await calc.page.evaluate("indexedDB.databases().then(all => all.map(one => one.name))")
        path = await calc.page.evaluate("location.pathname")
        whole = STORED.replace("get.result?.saved ?? 0", "JSON.stringify([get.result.saved, Array.from(get.result.state)])")
        return await calc.page.evaluate(whole.replace("NAME", repr(next(name for name in names if name.endswith(path)))))

    async def again(calc, fail=False):
        await calc.page.evaluate("mark => { location.hash = mark; }", "fail" if fail else "")
        await calc.page.reload()
        await calc.page.wait_for_selector("#stage[data-running]")
        await calc.number()

    async def said(calc):
        for _ in range(50):
            text = await calc.page.inner_text("#status")
            if text:
                return text
            await calc.page.wait_for_timeout(100)
        return ""

    failed = "The saved calculator could not be opened. It is kept, and this one is not saved."
    first = await tab()
    await first.page.wait_for_selector("#loader", state="visible")
    await first.page.set_input_files("#rom-file", arguments.rom)
    await first.page.wait_for_selector("#stage[data-running]")
    await first.number()
    await first.type("456")
    await first.until("!lite.unsaved()")
    before = await stored(first)
    await again(first, fail=True)
    text = await said(first)
    await first.type("78")
    await first.page.evaluate("document.querySelector('#status').textContent = ''")
    back = await said(first)
    await first.page.evaluate("dispatchEvent(new Event('pagehide'))")
    await first.page.wait_for_timeout(3000)
    check("a calculator that does not open is kept, and the page says so", text.startswith(failed) and back == text
          and await first.number() == "78" and await stored(first) == before, f"{text!r} {back!r} {await first.number()}")
    await again(first)
    check("loaded again, it is back", await first.number() == "456" and not await first.page.inner_text("#status"),
          f"{await first.number()} {await first.page.inner_text('#status')!r}")

    # The same when a second tab goes on with it.
    second = await tab()
    await second.page.wait_for_selector("#stage[data-running]")
    before = await stored(first)
    await second.page.evaluate("""() => { const made = WebAssembly.instantiate;
        WebAssembly.instantiate = async (...all) => { const { exports } = await made.apply(WebAssembly, all);
            return { exports: { ...exports, core30b_load: () => 1 } }; }; }""")
    await first.page.close()
    for _ in range(200):
        text = await second.page.inner_text("#status")
        if text.startswith(failed):
            break
        await second.page.wait_for_timeout(100)
    await second.type("9")
    await second.page.wait_for_timeout(3000)
    check("a second tab that cannot open it keeps it too", text.startswith(failed) and await stored(second) == before, repr(text))

    await again(second, fail=True)
    await said(second)
    kept = await stored(second)
    await second.page.click("#settings-link")
    # Let the dialog's queued close event run while New Calculator still waits for deletion.
    await second.page.evaluate("""() => {
        document.getElementById("settings").addEventListener("close", () => { window.closedSettings = true; }, { once: true });
        const remove = IDBObjectStore.prototype.delete;
        IDBObjectStore.prototype.delete = function (key) {
            IDBObjectStore.prototype.delete = remove;
            const request = remove.call(this, key), tx = this.transaction;
            queueMicrotask(() => {
                const done = tx.oncomplete;
                tx.oncomplete = () => { window.finishDelete = done; };
            });
            return request;
        };
    }""")
    # The stored one goes out as a file, then the page asks, and only a yes starts the new one: what is typed before is not on it.
    async with second.page.expect_event("dialog"):
        async with second.page.expect_download() as download:
            await second.page.click("#reset")
    file = Path(await (await download.value).path()).read_bytes()
    check("New Calculator makes the one that does not open a file first", list(file.split(b"\n", 2)[2]) == json.loads(kept)[1], f"{len(file)} bytes")
    await second.until("window.closedSettings && !!window.finishDelete")
    await second.page.evaluate("finishDelete()")
    await second.until("!document.querySelector('#status').textContent")
    await second.number()
    focus = await second.page.evaluate("document.activeElement.id")
    check("after New Calculator the keypad has focus", focus == "face", repr(focus))
    await second.type("12")
    await second.until("!lite.unsaved()")
    number = await second.number()
    saved = await second.page.evaluate("Number(document.getElementById('stage').dataset.saved || 0)")
    check("the new calculator shows 12 and saves it before reload",
          number == "12" and saved > json.loads(kept)[0] and json.loads(await stored(second))[0] == saved, f"{number} {saved}")
    text = await second.page.inner_text("#status")
    await again(second)
    check("only New Calculator puts another in its place, and that one is saved", not text and await second.number() == "12",
          f"{text!r} {await second.number()}")
    check("no page error when it does not open", not first.errors and not second.errors, str(first.errors + second.errors))
    await context.close()


async def other_rom(page, arguments):
    """Another ROM was chosen in a second tab: the first one, loaded again, asks before its calculator goes."""
    context = await page.context.browser.new_context(viewport=page.viewport_size)
    asked, answer, keep = [], [True], [False]   # keep: no to the question about the saved calculator

    async def reply(dialog):
        asked.append(dialog.message)
        yes = answer[0] and not (keep[0] and "belongs to another" in dialog.message)
        await (dialog.accept() if yes else dialog.dismiss())

    async def tab():
        new = Calculator(await context.new_page())
        new.page.on("dialog", reply)
        await new.page.goto(page.url)
        return new

    async def again(calc, yes):
        asked.clear()
        answer[0] = yes
        await calc.page.reload()
        await calc.page.wait_for_selector("#stage[data-running]")
        await calc.number()

    async def stored(calc):
        names = await calc.page.evaluate("indexedDB.databases().then(all => all.map(one => one.name))")
        path = await calc.page.evaluate("location.pathname")
        return await calc.page.evaluate(STORED.replace("NAME", repr(next(name for name in names if name.endswith(path)))))

    async def choose(calc, rom):
        """Another ROM on the page, and yes to the question; how many questions there were."""
        asked.clear()
        answer[0] = True
        async with calc.page.expect_navigation():
            await calc.page.set_input_files("#rom-file", {"name": "rom.bin", "mimeType": "application/octet-stream", "buffer": rom})
        await calc.page.wait_for_selector("#stage[data-running]")
        await calc.number()
        await calc.page.wait_for_timeout(1500)
        return len(asked)

    rom = Path(arguments.rom).read_bytes()
    empty = max(re.finditer(rb"(?s)(.)\1{31,}", rom), key=lambda run: len(run.group()))   # nothing is there
    other = bytearray(rom)
    other[(empty.start() + empty.end()) // 2] ^= 1
    first = await tab()
    await first.page.wait_for_selector("#loader", state="visible")
    await first.page.set_input_files("#rom-file", arguments.rom)
    await first.page.wait_for_selector("#stage[data-running]")
    await first.number()
    await first.type("456")
    await first.until("!lite.unsaved()")
    second = await tab()
    await second.page.wait_for_selector("#stage[data-running]")
    once = await choose(second, bytes(other))
    await second.page.close()
    before = await stored(first)

    await again(first, False)
    said = await first.page.inner_text("#status")
    await first.page.wait_for_timeout(1000)
    said = said or await first.page.inner_text("#status")
    await first.type("7")
    await first.page.wait_for_timeout(3000)
    check("a calculator of another ROM is not replaced without a question", len(asked) == 1 and "belongs to another ROM" in asked[0], str(asked))
    check("a no keeps it, and the page says that the new one is not saved", "is not saved" in said and await stored(first) == before,
          f"{said!r} {before} -> {await stored(first)}")
    third = bytearray(other)
    third[(empty.start() + empty.end()) // 2 + 1] ^= 1
    keep[0] = True
    count = await choose(first, bytes(third))
    keep[0] = False
    await first.type("7")
    await first.page.wait_for_timeout(3000)
    check("a third ROM after that asks about it again, and a no keeps it", count == 2 and "belongs to another ROM" in asked[1]
          and await stored(first) == before, f"{asked} {before} -> {await stored(first)}")
    count = await choose(first, rom)
    check("with its own ROM again it is there, after one question", count == 1 and await first.number() == "456", f"{count} {await first.number()}")
    await first.page.click("#settings-link")
    async with first.page.expect_download() as download:
        await first.page.click("#state-save")
    state = Path(await (await download.value).path()).read_bytes()
    count = await choose(first, bytes(other))
    fresh = await first.number()
    await first.type("8")
    await first.until("!lite.unsaved()")
    check("one who chooses another ROM is asked once, and the new calculator is saved", (once, count, fresh) == (1, 1, "0.00")
          and await stored(first) > before, f"{once} {count} {fresh} {await first.page.inner_text('#status')!r}")
    async def refused(what, data, words):
        await first.page.click("#settings-link")
        await first.page.set_input_files("#state-file", {"name": "x", "mimeType": "application/octet-stream", "buffer": data})
        await first.until("document.querySelector('#settings-status').textContent.includes('could not be opened')")
        said = await first.page.inner_text("#settings-status")
        await first.page.keyboard.press("Escape")
        check(what, said == f"The state could not be opened: {words}" and await first.number() == "8", f"{said!r} {await first.number()}")
    build = (await first.page.evaluate("lite.build")).encode()
    await refused("a state file of another ROM is refused as that", state, "it belongs to another ROM")
    await refused("and one of another version as that", state.replace(build, b"0" * len(build), 1), "it was saved by another version of this page")
    await again(first, True)
    check("no question after that", not asked and await first.number() == "8", f"{asked} {await first.number()}")
    check("no page error with another ROM", not first.errors and not second.errors)
    await context.close()


async def run(engine, arguments, work):
    browser = await engine.launch()
    context = await browser.new_context(viewport={"width": 700, "height": 900}, accept_downloads=True)
    page = await context.new_page()
    calc = Calculator(page)
    await page.goto((ROOT / f"build/{arguments.model}-nofw.html").as_uri())
    await page.wait_for_selector("#loader", state="visible")
    # With the keyboard alone: Tab goes over the toolbar and the calculator to the button, and Enter presses it.
    for _ in range(30):
        if await page.evaluate("document.activeElement.id") == "rom-choose":
            break
        await page.keyboard.press("Tab")
    # Chromium, driven by a test, now and then does not count a key as the user's doing and opens no file chooser, on a
    # page of nothing but a button too: then the mouse is asked. (Firefox opens no second one while the first is open.)
    choosers = []
    def heard(chooser):
        choosers.append(chooser)
    page.on("filechooser", heard)
    reached = await page.evaluate("""() => { window.pressed = false;
        document.getElementById("rom-choose").addEventListener("click", event => { window.pressed = event.isTrusted; }, { once: true });
        return document.activeElement.id; }""")
    await page.keyboard.press("Enter")
    await page.wait_for_timeout(1500)
    pressed = await page.evaluate("window.pressed")
    check("the keyboard alone reaches the button that chooses the ROM, and Enter presses it",
          reached == "rom-choose" and pressed, f"focus on {reached!r}, pressed {pressed}")
    if not choosers:
        await page.click("#rom-choose")
        for _ in range(50):
            if choosers:
                break
            await page.wait_for_timeout(200)
    check("and the button opens the file chooser", bool(choosers))
    page.remove_listener("filechooser", heard)
    wrong = work / "wrong.bin"
    wrong.write_bytes(bytes(1000))
    await page.set_input_files("#rom-file", wrong)
    await page.wait_for_timeout(300)
    said = await page.inner_text("#loader-status")
    check("a file of the wrong size is refused", "131,072" in said, said)
    early = work / "early.state"
    early.write_bytes(b"HP30BSTATE1\n{}\nxx")
    await drop(page, early, True)
    said = await page.inner_text("#loader-status")
    check("a state file dropped before there is a ROM says what is missing", "Choose the ROM first" in said, said)
    await page.set_input_files("#rom-file", arguments.rom)
    await page.wait_for_selector("#stage[data-running]")
    check("the calculator starts from the chosen ROM", await calc.number() == "0.00", await calc.number())
    check("there is no Reset button, so nothing to ask", await page.evaluate("document.getElementById('restart').hidden"))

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
    # At the largest size there is, where a pressed key moves by more than a pixel.
    await page.click("#settings-link")
    await page.select_option("#zoom", "fit")
    await page.click("#settings button >> text=Close")
    await page.wait_for_timeout(500)
    keys = {key["code"]: key for key in await page.evaluate("lite.keys()")}
    box = await page.locator("#face").bounding_box()
    scale = box["width"] / await page.evaluate("document.getElementById('face').width")
    check("the face has its 37 keys", len(keys) == 37, str(len(keys)))
    for code in (27, 28, 19, 39):   # 6 × 7 =
        key = keys[code]
        await page.mouse.click(box["x"] + (key["x"] + key["w"] / 2) * scale,
                               box["y"] + (key["y"] + key["h"] / 2) * scale, delay=80)
    check("keys clicked on the face calculate", await calc.number() == "42.00", await calc.number())

    # A pressed key slides up and its front grows, as on the Voyagers: a column down the key's left, at rest and held.
    key = keys[19]
    column = """(k) => { const c = document.getElementById('face'), x = c.getContext('2d');
        const px = Math.round(k.x + k.w * .22), top = Math.round(k.y - k.h * .3), n = Math.round(k.h * 1.6);
        const d = x.getImageData(px, top, 1, n).data, out = [];
        for (let i = 0; i < n; i++) out.push([d[4 * i], d[4 * i + 1], d[4 * i + 2]]);
        return {top, rows: out}; }"""
    at_rest = await page.evaluate(column, key)
    await page.mouse.move(box["x"] + (key["x"] + key["w"] / 2) * scale, box["y"] + (key["y"] + key["h"] / 2) * scale)
    await page.mouse.down()
    await page.wait_for_timeout(300)
    held = await page.evaluate(column, key)
    if arguments.shots:
        await page.screenshot(path=arguments.shots / f"{arguments.model}-key-held-{engine.name}.png")
    await page.mouse.up()
    await calc.settled()

    def front(column):
        """how many rows, up from the key's foot, have the front's colour"""
        rows, at = column["rows"], column["top"]
        foot = int(key["y"] + key["h"] - 3 - at)
        base = rows[foot]
        count = 0
        for i in range(foot, 0, -1):
            if max(abs(rows[i][c] - base[c]) for c in range(3)) > 10:
                break
            count += 1
        return count

    def cap_top(column):
        """the first row, going up from the key's middle, whose colour is not the cap's"""
        rows, at = column["rows"], column["top"]
        middle = int(key["y"] + key["h"] * .3 - at)
        base = rows[middle]
        for i in range(middle, 0, -1):
            if max(abs(rows[i][c] - base[c]) for c in range(3)) > 14:
                return at + i
        return at
    rise = cap_top(at_rest) - cap_top(held)
    check("a held key's cap moves up", rise >= 2, f"{rise} px")
    check("and its front grows", front(held) >= front(at_rest) + 2, f"{front(at_rest)} then {front(held)} rows")

    await calc.press("Escape")
    await calc.type("12")
    await calc.press("m")   # PMT
    await calc.settled()
    shown = await calc.display()
    check("the message line shows the stored payment", shown["number"] == "12.00" and any(shown["dots"]), str(shown))
    if arguments.shots:
        await page.screenshot(path=arguments.shots / f"{arguments.model}-{engine.name}.png")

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
    saved = work / f"saved.{arguments.model}state"
    await (await download.value).save_as(saved)
    await page.keyboard.press("Escape")
    await calc.settled()
    await calc.press("Escape")
    await calc.type("9")
    await calc.settled()
    await page.click("#settings-link")
    page.once("dialog", lambda dialog: asyncio.ensure_future(dialog.accept()))   # it asks before it replaces the calculator
    await page.set_input_files("#state-file", saved)
    await page.wait_for_selector("#settings", state="hidden")
    await calc.until("document.activeElement.id === 'face'")   # typing goes to the calculator again
    await calc.type("7")
    check("a saved state opens", await calc.number() == "4.567", await calc.number())
    # The same file dropped on the page: opened after a yes.
    await calc.type("8")
    before = await calc.number()
    asked = await drop(page, saved, False)
    check("a dropped state file asks first, and a no changes nothing", len(asked) == 1 and "replaces" in asked[0]
          and await calc.number() == before, f"{asked} {before} {await calc.number()}")
    asked = await drop(page, saved, True)
    check("after a yes it opens", len(asked) == 1 and await calc.number() == "456", f"{asked} {await calc.number()} {await page.inner_text('#status')}")
    foreign = work / "other.35sstate"
    foreign.write_bytes(b"HP35SSTATE1\n{}\nxx")
    asked = await drop(page, foreign, True)
    said = await page.inner_text("#status")
    check("one of another calculator is refused without a question", not asked and "not a saved state of this calculator" in said, f"{asked} {said}")
    await page.click("#status")
    await calc.type("7")

    # A browser that refuses to store: said, and tried again half a minute later, not ten times a second.
    await page.evaluate("""() => { window.__put = IDBObjectStore.prototype.put; window.__puts = 0;
        IDBObjectStore.prototype.put = function () { window.__puts++; throw new DOMException("no room", "QuotaExceededError"); }; }""")
    await calc.type("1")
    await page.wait_for_timeout(4000)
    puts, said = await page.evaluate("[window.__puts, document.getElementById('status').textContent]")
    check("a save the browser refuses is reported, and not tried again many times a second",
          "could not be saved" in said and 1 <= puts <= 2, f"{puts} tries in 4 s; {said!r}")
    await page.evaluate("() => { IDBObjectStore.prototype.put = window.__put; dispatchEvent(new Event('pagehide')); }")
    await calc.until("!lite.unsaved()")
    said = await page.inner_text("#status")
    check("when the browser stores again, the page says Saved", said == "Saved.", said)
    await calc.press("Escape")

    # A second tab of the same calculator does not save; New Calculator there must not erase what the first one saved.
    await calc.type("4711")
    await calc.until("!lite.unsaved()")
    kept = await calc.number()
    second = await context.new_page()
    asked = []
    async def accept(dialog):
        asked.append(dialog.message)
        await dialog.accept()
    second.on("dialog", accept)
    await second.goto(page.url)
    await second.wait_for_selector("#stage[data-running]")
    said = await second.inner_text("#status")
    check("a second tab says it does not save", "another tab" in said, said)
    other = Calculator(second)
    await second.click("#settings-link")
    await second.click("#reset")
    await second.wait_for_timeout(2000)
    check("New Calculator there starts over in that tab", await other.number() == "0.00", await other.number())
    check("and asks without saying that what is stored is erased",
          len(asked) == 1 and "Erase" not in asked[0] and "not erased" in asked[0], str(asked))
    await second.close()
    await page.reload()
    await page.wait_for_selector("#stage[data-running]")
    check("the first tab's saved calculator is still there", await calc.number() == kept, f"{kept} -> {await calc.number()}")
    await calc.press("Escape")

    await other_tab(page, arguments)
    await other_rom(page, arguments)
    await not_opened(page, arguments)

    await panels(page, calc, arguments, engine.name)

    await overlay(page, calc, arguments, engine.name)

    await two_keys(page, calc, arguments, engine.name)

    await held_off(page, calc, arguments)

    await page.click("#keyboard")
    check("Keyboard labels marks the keys", await page.locator(".mapped-key").count() > 30)
    check("no page error", not calc.errors, str(calc.errors))

    if arguments.included:
        for how in ("keyboard", "mouse"):
            await chord(browser, arguments, how)
        second = await browser.new_page(viewport={"width": 700, "height": 900})
        other = Calculator(second)
        await second.goto(arguments.included.resolve().as_uri())
        await second.wait_for_selector("#stage[data-running]")
        check("the page with the ROM starts by itself", await other.number() == "0.00", await other.number())
        check("no page error with the included ROM", not other.errors, str(other.errors))
    old = await browser.new_page()
    await old.add_init_script("delete globalThis.DecompressionStream")
    await old.goto((ROOT / f"build/{arguments.model}-nofw.html").as_uri())
    await old.wait_for_timeout(500)
    said = [await old.text_content("#status"), await old.text_content("#status-live")]
    check("a browser that cannot unpack the page says so, in the part a screen reader reads out too",
          "unpack" in said[0] and said[1] == said[0], str(said))
    await browser.close()


async def main():
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("browsers", nargs="*", help="chromium, firefox (default: both)")
    parser.add_argument("--rom", type=Path, required=True)
    parser.add_argument("--model", choices=("30b", "20b"), default="30b")
    parser.add_argument("--included", type=Path)
    parser.add_argument("--shots", type=Path)
    arguments = parser.parse_args()
    async with async_playwright() as playwright:
        for engine in (getattr(playwright, name) for name in arguments.browsers or ("chromium", "firefox")):
            print(f"== {engine.name}", flush=True)
            with tempfile.TemporaryDirectory() as work:
                await run(engine, arguments, Path(work))
    if not arguments.included:
        print("NOT TESTED: the page with the ROM in it (--included)")
        if not failures:
            sys.exit(77)
    print(f"{len(failures)} failed" if failures else "all passed")
    sys.exit(1 if failures else 0)


asyncio.run(main())
