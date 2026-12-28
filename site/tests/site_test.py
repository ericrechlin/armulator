#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-2.0-or-later
"""Drive build/site/ as a browser is served it, with real keys and clicks.

    python3 site/tests/site_test.py [chromium] [firefox] [--models 30b,35s] [--shots DIR]

Every model starts, calculates, and keeps its result over a reload and over a
switch to another model and back. Then the page around the calculators: panels,
keyboard map, reset, theme, zoom, the corner that resizes, Compact, the name of the folder and the model in the address.
"""
import argparse
import asyncio
import base64
import io
import json
import re
import shutil
import sys
import tempfile
import time
from pathlib import Path

from PIL import Image
from playwright.async_api import async_playwright

sys.path.insert(0, str(Path(__file__).resolve().parent))
from served import SITE, file_of, mark, serve  # noqa: E402
FAILURES = []
UNTESTED = []   # what this run left out


def check(name, good, detail=""):
    print(f"{'ok  ' if good else 'FAIL'}  {name}{f' — {detail}' if detail and not good else ''}", flush=True)
    if not good:
        FAILURES.append(name)


class Calculator:
    """One tab on the site."""

    def __init__(self, context, address):
        self.context, self.address, self.errors, self.fetched = context, address, [], []

    async def open(self, model=None):
        self.page = await self.context.new_page()
        self.page.on("pageerror", lambda error: self.errors.append(str(error)))
        self.page.on("console", lambda message: message.type == "error" and self.errors.append(message.text))
        self.page.on("request", lambda request: "/models/" in request.url and self.fetched.append(request.url.rsplit("/", 1)[1].partition("-")[0]))
        self.page.on("dialog", lambda dialog: asyncio.ensure_future(dialog.accept()))
        await self.page.goto(self.address + (mark(model) if model else ""))
        await self.ready()
        return self

    async def js(self, expression):
        return await self.page.evaluate(expression)

    async def until(self, expression, seconds=90):
        end = time.time() + seconds
        while time.time() < end:
            try:
                if await self.js(expression):
                    return True
            except Exception:  # the page is being replaced
                pass
            await asyncio.sleep(.1)
        return False

    async def loaded(self, model):
        """Until the page that was started anew with this model runs. (The address changes before the page goes.)"""
        await self.until(f"performance.getEntriesByType('resource').some(entry => entry.name.includes('/models/{model}-'))", 30)
        await self.ready()

    async def ready(self):
        if not await self.until("document.getElementById('stage')?.dataset.running !== undefined && "
                                "(globalThis.primeLite ?? globalThis.lite)?.booting() === false"):
            raise RuntimeError("the calculator did not start: " + await self.js("document.getElementById('status').textContent"))
        await asyncio.sleep(1)

    def hooks(self):
        return "(globalThis.primeLite ?? globalThis.lite)"

    async def keys(self, *names, wait=.3):
        await self.page.locator("#face").focus()
        for name in names:
            await self.page.keyboard.press(name)
            await asyncio.sleep(wait)
        await asyncio.sleep(1)

    async def screen(self):
        data = await self.js(f"{self.hooks()}.screen()")
        return Image.open(io.BytesIO(base64.b64decode(data.split(",")[1]))).convert("RGB")

    async def stored(self):
        """Wait until what was typed is in the browser's storage."""
        return await self.until(f"!{self.hooks()}.unsaved() && !!document.getElementById('stage').dataset.saved", 30)

    async def point(self, x, y):
        box = await self.page.locator("#lcd").bounding_box()
        size = await self.screen()
        return box["x"] + (x + .5) * box["width"] / size.width, box["y"] + (y + .5) * box["height"] / size.height

    async def drag(self, start, end):
        await self.page.mouse.move(*await self.point(*start))
        await self.page.mouse.down()
        for step in range(1, 13):
            await self.page.mouse.move(*await self.point(start[0] + (end[0] - start[0]) * step / 12, start[1] + (end[1] - start[1]) * step / 12))
            await asyncio.sleep(.05)
        await self.page.mouse.up()
        await asyncio.sleep(3)

    async def touch(self, x, y):
        await self.page.mouse.move(*await self.point(x, y))
        await self.page.mouse.down()
        await asyncio.sleep(.2)
        await self.page.mouse.up()
        await asyncio.sleep(2)

    async def key(self, code):
        key = next(k for k in await self.js(f"{self.hooks()}.keys()") if k["code"] == code)
        box = await self.page.locator("#face").bounding_box()
        width, height = await self.js("[face.width, face.height]")
        await self.page.mouse.click(box["x"] + (key["x"] + key["w"] / 2) * box["width"] / width,
                                    box["y"] + (key["y"] + key["h"] / 2) * box["height"] / height, delay=100)
        await asyncio.sleep(2)


# Each model: how to type 2 + 3, and how to tell that the glass shows the answer.

async def financial(calc):
    await calc.keys("2", "+", "3", "=")


async def english17(calc):
    await calc.keys("F2", "Delete")   # its first screen asks for the language


async def financial17(calc):
    await english17(calc)
    await financial(calc)


async def number_is_five(calc):
    return (await calc.js("lite.display()") or {}).get("number") == "5.00"


async def top_is_five(calc):
    return await calc.js("lite.text()") == "5.00"


async def learn_five(calc):
    # The ePS6800 programs draw their own glyphs. Use the bottom eight
    # rows of a single digit as the reference for an arithmetic result.
    await calc.keys("5", "=")
    calc.five = await calc.js("lite.lcd().slice(0, 96)")
    await calc.keys("Delete", "4", "=")
    model = await calc.js("document.getElementById('model').value")
    check(f"{model}: the LCD test distinguishes 4 from 5",
          any(calc.five) and any(await calc.js("lite.lcd().slice(0, 96)")) and not await dots_are_five(calc))
    await calc.keys("Delete")


async def natural(calc):
    await learn_five(calc)
    await financial(calc)


async def dots_are_five(calc):
    return any(calc.five) and await calc.js("lite.lcd().slice(0, 96)") == calc.five


async def scientific(calc):
    await calc.keys("2", "Enter", "3", "+")


async def line_is_five(calc):
    return (await calc.js("lite.text(1)") or "").replace(".", "").strip() == "50000"


async def algebraic(calc):   # the 33s starts in ALG mode
    await calc.keys("2", "+", "3", "Enter")


async def business(calc):
    await calc.keys("5", "=")
    calc.five = await calc.js("lite.display().cells")
    await calc.keys("Escape", "2", "+", "3", "=")


async def cells_are_five(calc):
    return await calc.js("lite.display().cells") == calc.five


def column(image, box):
    part = image.crop(box)
    return part.tobytes(), len(part.getcolors(10000)) > 1


async def graphing39(calc):
    await calc.keys("Enter", "Enter", "Enter", wait=2)  # language and welcome
    await calc.keys("Escape", "Escape", wait=1)
    await calc.keys("5", "Enter")
    calc.five = column(await calc.screen(), (230, 79, 256, 92))
    await calc.keys("2", "+", "3", "Enter")


async def history39(calc):
    return calc.five[1] and column(await calc.screen(), (230, 79, 256, 92))[0] == calc.five[0]


async def prime(calc):
    # The firmware's own first run: unlock, language, formats, time, welcome.
    await calc.drag((160, 120), (310, 120))
    for _ in range(4):
        await calc.touch(297, 233)
    await calc.key(5)  # Home
    await calc.keys("5", "Enter")
    calc.five = column(await calc.screen(), (220, 186, 320, 201))
    await calc.keys("2", "+", "3", "Enter")


async def history_prime(calc):
    return calc.five[1] and column(await calc.screen(), (220, 186, 320, 201))[0] == calc.five[0]


MODELS = {"prime": (prime, history_prime), "39gii": (graphing39, history39), "35s": (scientific, line_is_five),
          "300s": (natural, dots_are_five), "300splus": (natural, dots_are_five),
          "33s": (algebraic, line_is_five), "17b": (financial17, top_is_five),
          "30b": (financial, number_is_five), "20b": (financial, number_is_five), "10bii": (business, cells_are_five)}


def built_models():
    return [m for m in MODELS if m not in ("17b", "300s", "300splus") or file_of(m)]


def asks_for_firmware(model):
    """Whether it was built without its firmware: its page then waits for the file."""
    files = json.loads(file_of(model).read_text(encoding="utf-8"))["payload"]["files"]
    return not {"rom.bin", "firmware.sb", "firmware.elf"} & set(files)


async def shows(calc, right, seconds=15):
    end = time.time() + seconds
    while time.time() < end:
        if await right(calc):
            return True
        await asyncio.sleep(.3)
    return False


async def model_test(browser, address, model, other, shots, engine):
    context = await browser.new_context(viewport={"width": 1100, "height": 850})
    calc = await Calculator(context, address).open(model)
    enter, right = MODELS[model]
    check(f"{model}: starts, fetching only its own files", calc.fetched == [model], str(calc.fetched))
    await enter(calc)
    check(f"{model}: 2 + 3 is 5", await shows(calc, right))
    if shots:
        await calc.page.screenshot(path=str(shots / f"{engine}-{model}.png"))
    check(f"{model}: saves", await calc.stored())
    await calc.page.reload()
    await calc.ready()
    check(f"{model}: the result is there after a reload", await shows(calc, right))
    await calc.page.select_option("#model", other)
    check(f"{model}: switches to {other}", await calc.until(f"location.hash === '{mark(other)}'", 30))
    await calc.loaded(other)
    await calc.page.select_option("#model", model)
    await calc.loaded(model)
    check(f"{model}: the result is there after a switch and back", await shows(calc, right))
    check(f"{model}: no errors", not calc.errors, str(calc.errors[:3]))
    await context.close()


FLOAT = """Object.defineProperty(window, 'documentPictureInPicture', {value: {requestWindow: async () => window.open()}})"""


async def float_page(page):
    async with page.expect_popup() as popup:
        await page.click("#on-top")
    child = await popup.value
    await child.set_viewport_size({"width": 390, "height": 690})
    await child.wait_for_selector("#face")
    return child


async def return_page(page):
    await page.get_by_role("button", name="Return calculator to this tab").click()
    await page.wait_for_selector("#face")


async def save_while_floating(page):
    # Hold the real list just before the cable gives it to the panel.
    await page.evaluate("""() => {
        const backup = Link.prototype.backup;
        Link.prototype.backup = async function () {
            Link.prototype.backup = backup;
            const files = await backup.call(this);
            await new Promise(resolve => { window.finishRead = resolve; document.body.dataset.listed = ""; });
            return files;
        };
    }""")
    await page.click("#save-link")
    await page.wait_for_selector("body[data-listed]", timeout=45000)
    child = await float_page(page)
    await page.evaluate("finishRead()")
    await child.wait_for_selector("#save-link:not([disabled])")
    await return_page(page)
    await page.check("#save-all-items")
    check("Save files finishes while put away and lists the files without Refresh",
          await page.is_visible("#save-list .save-row >> nth=0") and await page.is_enabled("#save-zip")
          and not await page.text_content("#save-status"))


async def paste_while_floating(page):
    model = await page.input_value("#model")
    if model == "prime":
        await page.set_viewport_size({"width": 800, "height": 850})
    if model == "39gii":
        await page.set_viewport_size({"width": 900, "height": 850})
        await page.select_option("#zoom", "fit")
        await page.click("#keys-button")
        await page.click("#settings-link")
        check("two panels beside the calculator before On top", await page.locator("#panels > aside").count() == 2)
    refused = """() => Object.defineProperty(navigator, 'clipboard', {configurable: true,
        value: {readText() { window.reads = (window.reads || 0) + 1; return Promise.reject(Error('refused')); }}})"""
    await page.evaluate(refused)
    child = await float_page(page)
    await child.evaluate(refused)
    await child.click("#paste")
    await child.fill("#paste-text", "12345 + 67890")
    if model == "prime":
        await child.click("#save-link")
        await child.wait_for_selector("#save-link:not([disabled])", timeout=45000)
        await child.check("#save-all-items")
        await child.wait_for_selector("#save-list .save-row >> nth=0")
    await return_page(page)
    check("a draft typed in On top comes back with its editor open",
          await page.is_visible("#paste-text") and await page.input_value("#paste-text") == "12345 + 67890")
    if model == "prime":
        check("the draft takes priority over Save files", await page.is_hidden("#save-dialog")
              and await page.evaluate("scroller.clientWidth >= 260"))
        if await page.is_hidden("#save-dialog"):
            await page.click("#save-link")
        check("Save files still has the list without another read",
              await page.is_visible("#save-list .save-row >> nth=0") and await page.is_enabled("#save-zip")
              and not await page.text_content("#save-status"))
        await page.click("aside[data-panel=save] .panel-title button")
    if model == "39gii":
        width = await page.evaluate("scroller.clientWidth")
        check("the returning draft leaves room for the calculator", width >= 260 and await page.is_visible("#face")
              and await page.is_visible("#settings") and await page.is_hidden("#keys-panel"), str(width))
        check("returning leaves the tab's saved panels alone",
              await page.evaluate("JSON.parse(localStorage.getItem('armulator:panels:39gii'))") == ["keys", "settings"])
    if not await page.is_visible("#paste-text"):
        await page.click("#paste")
    await page.fill("#paste-text", "99887 - 65432")
    child = await float_page(page)
    await child.evaluate(refused)
    await child.click("#paste")
    await child.wait_for_selector("#paste-text")
    check("Paste brings back the tab's draft without reading the clipboard",
          await child.input_value("#paste-text") == "99887 - 65432" and not await child.evaluate("window.reads"))
    # Even in a wider window the next panel can need the room.
    await child.set_viewport_size({"width": 800, "height": 690})
    await child.click("#settings-link")
    check("Settings puts Paste away", await child.is_hidden("#paste-text"))
    await return_page(page)
    check("the tab draft survives both moves", await page.input_value("#paste-text") == "99887 - 65432")
    await page.click('aside[data-panel=paste] .panel-title button')
    if model == "39gii":
        await page.click("#settings-link")
    if model in ("39gii", "prime"):
        await page.set_viewport_size({"width": 1100, "height": 850})


async def chrome_test(browser, address, root, models, shots, engine):
    context = await browser.new_context(viewport={"width": 1100, "height": 850})
    calc = await Calculator(context, address).open("30b")
    page = calc.page
    check("the name at the top left is the folder's, and leads up",
          await calc.js("[home.hidden, home.textContent, home.getAttribute('href')]") == [False, "modern (test 7)", "../"], await calc.js("home.textContent"))
    check("there is no Appearance dialog", await page.locator("#appearance-button, #appearance").count() == 0)
    check("the title names the model, then the site", await page.title() == "HP 30b — Modern Emulators", await page.title())
    check("the repository's name is nowhere to be read", "armulator" not in (await calc.js("document.body.textContent")).lower())
    check("the list has the full names in groups",
          await calc.js("[...model.querySelectorAll('optgroup')].map(g => g.label)") ==
          [g for g, m in (("Graphing", ("prime", "39gii")), ("Scientific", ("35s", "33s", "300s", "300splus")), ("Financial", ("30b", "20b", "17b", "10bii"))) if set(m) & set(models)])
    check("no names on the keys while the keyboard panel is shut", await calc.js("labels.hidden"))
    for button in ("#memory-button", "#keys-button"):
        await page.click(button)
    await asyncio.sleep(1)
    check("names on the keys while it is open", await calc.js("!labels.hidden && labels.children.length > 10"))
    check("the checkbox names the keys", (await page.locator("label:has(#mappings)").inner_text()).strip() ==
          "Show keyboard mappings on the keys")
    check("two panels stand side by side",
          await calc.js("(() => { const [a, b] = [...panels.children].map(p => p.getBoundingClientRect()); return !!b && a.right <= b.left + 1; })()"))
    check("no panel scrolls sideways",
          await calc.js("[...panels.querySelectorAll('.panel-body')].every(b => b.scrollWidth <= b.clientWidth)"))
    check("the titles are on one line", await calc.js("[...panels.querySelectorAll('h2')].every(h => h.offsetHeight < 30)"))
    await page.uncheck("#mappings")
    check("the box takes the names off", await calc.js("labels.hidden"))
    await page.check("#mappings")
    await page.click("#program-button")
    await asyncio.sleep(1)
    check("the 30b has a program memory panel", "Program 0 is empty." in await page.inner_text("#program-body"))
    grip = await page.locator("aside[data-panel=program] .grip").bounding_box()
    before = await calc.js("document.querySelector('aside[data-panel=program]').offsetWidth")
    await page.mouse.move(grip["x"] + 2, grip["y"] + 200)
    await page.mouse.down()
    await page.mouse.move(grip["x"] - 40, grip["y"] + 200)
    await page.mouse.up()
    after = await calc.js("document.querySelector('aside[data-panel=program]').offsetWidth")
    check("a panel can be made wider", after >= before + 30, f"{before} -> {after}")
    opened = await calc.js("[...panels.children].map(p => p.dataset.panel)")
    await page.reload()
    await calc.ready()
    check("open panels and widths are remembered",
          await calc.js("[...panels.children].map(p => p.dataset.panel)") == opened and
          await calc.js("document.querySelector('aside[data-panel=program]').offsetWidth") == after,
          f"{opened} {await calc.js('[...panels.children].map(p => p.dataset.panel)')}")
    for name in await calc.js("[...panels.children].map(p => p.dataset.panel)"):
        await page.click(f"aside[data-panel={name}] .panel-title button")
    check("Close shuts a panel", await calc.js("panels.children.length === 0 && labels.hidden"))

    await page.click("#settings-link")
    said = await page.inner_text("aside[data-panel=settings]")
    check("LCD pixel borders are in Settings", "LCD pixel borders" in said and await page.is_visible("#grid"))
    check("LCD pixel borders come first without Speed", await calc.js("grid.parentElement.previousElementSibling === null"))
    check("checkboxes precede their text", await calc.js("""[...settings.querySelectorAll('label input[type=checkbox]')]
          .every(e => e === e.parentElement.firstChild)"""))
    check("buttons are in sentence case", all(text in said for text in ("Load another", "Save state as", "Open state")), said)
    check("the speed is shown", await calc.until("mips.textContent.includes('real time')", 10))
    check("a long message leaves the keys and Settings clear", await calc.js("""(() => {
        const line = document.getElementById('status'), old = line.textContent;
        line.textContent = 'The calculator could not be saved. '.repeat(24);
        const r = line.getBoundingClientRect();
        const bottom = document.getElementById('workspace').getBoundingClientRect().bottom;
        line.textContent = old;
        return r.height > 0 && r.right <= innerWidth && r.bottom <= innerHeight && r.top >= bottom;
    })()"""))
    await page.click("#settings-link")
    check("the settings button shuts its panel", await calc.js("panels.children.length === 0"))

    width = "stage.getBoundingClientRect().width"
    check("a 30b starts with Fit (Smart)", await calc.js("zoom.value") == "smart")
    smart = await calc.js(width)
    await page.select_option("#zoom", "fit")
    await asyncio.sleep(1)
    fit = await calc.js(width)
    check("Fit is at least as large", fit >= smart - 1, f"{smart} {fit}")
    await page.select_option("#zoom", "0.5")
    await asyncio.sleep(1)
    half = await calc.js(width)
    await page.select_option("#zoom", "2")
    await asyncio.sleep(1)
    double = await calc.js(width)
    check("zoom sizes the calculator", abs(double / half - 4) < .1 and half != fit, f"{fit} {half} {double}")
    await page.select_option("#zoom", "fit")
    await asyncio.sleep(1)
    check("and Fit goes back", abs(await calc.js(width) - fit) < 2)
    await page.select_option("#zoom", "1.25")
    await page.reload()
    await calc.ready()
    check("the size is remembered", await calc.js("zoom.value") == "1.25" and abs(await calc.js(width) / double - .625) < .02)
    check("saved 125% is labelled 5/4×", await calc.js("zoom.selectedOptions[0].textContent") == "5/4×")
    check("Zoom explains this face's 1×", re.search(r"1× is \d+ × \d+ CSS pixels", await calc.js("zoom.title")))
    await page.select_option("#zoom", "smart")
    await asyncio.sleep(1)
    check("and Fit (Smart) goes back", abs(await calc.js(width) - smart) < 1, f"{smart} {await calc.js(width)}")

    await financial(calc)
    await calc.stored()
    await page.click("#help-link")
    await page.locator("#about-link").press("Tab")
    check("Tab goes from About to the keypad", await page.locator("#face:focus").count() == 1)
    await page.keyboard.press("Escape", delay=120)
    await asyncio.sleep(.4)
    check("Escape closes Help without clearing 5", await number_is_five(calc) and
          await page.locator("#help-link:focus").count() == 1 and await page.is_hidden("#help-menu"))
    await page.click("#reset-button")
    check("a 30b has only the factory reset", await calc.js("resetdlg.open && restart.hidden && !reset.hidden"))
    await page.click("#reset")
    await calc.until("lite.booting() === false && lite.display()?.number !== '5.00'", 30)
    check("Factory reset clears it", not await number_is_five(calc) and not await calc.js("resetdlg.open"))

    await page.click("#theme")  # auto -> light
    await page.click("#theme")  # light -> dark
    next_one = "35s" if "35s" in models else models[0]
    await page.select_option("#model", next_one)
    await calc.loaded(next_one)
    check("the theme is the same on every model", await calc.js("document.documentElement.dataset.theme") == "dark")
    await page.click("#collapse-header")
    await page.reload()
    await calc.ready()
    check("the header stays collapsed", await calc.js("document.getElementById('toolbar').hidden"))
    await page.click("#expand-header")
    await page.locator("#help-link").press("Enter")
    await page.keyboard.press("Tab")
    check("Help starts with the model's manuals in new tabs", await calc.js("""document.activeElement.matches(
          '#help-manuals a[target=_blank][rel=noopener]') && document.activeElement.href.startsWith(
          'https://literature.hpcalc.org/items/')"""))
    await page.keyboard.press("Escape")
    check("Escape returns to Help", await calc.js("""document.activeElement.id === 'help-link' &&
          document.getElementById('help-menu').hidden"""))
    await page.click("#help-link")
    await page.click("#about-link")
    check("About distinguishes builds of the same version",
          re.search(r"Build [0-9]{8}\b", await page.locator("#about").inner_text()))
    check("About names the author", "Copyright (C) 2026 Eric Rechlin." in await calc.js("document.getElementById('about').innerText.replace(/\\s+/g, ' ')"))
    check("About names the owners of the trademarks", "HP, Hewlett-Packard and their logos are trademarks of HP Inc or Hewlett Packard Enterprise Company."
          in await calc.js("document.getElementById('about').innerText.replace(/\\s+/g, ' ')"))
    await page.click("#about details[data-notice] >> nth=0")
    check("About has the license texts", await calc.until("!!document.querySelector('#about pre')?.textContent.includes('GNU GENERAL PUBLIC LICENSE')", 10))
    check("no errors around the calculators", not calc.errors, str(calc.errors[:3]))
    await context.close()

    for model in ("35s", "33s"):
        if model not in models:
            continue
        context = await browser.new_context(viewport={"width": 1100, "height": 850})
        calc = await Calculator(context, address).open(model)
        await calc.page.click("#reset-button")
        note = "you can lose programs" if model == "39gii" else "Reset keeps"   # the 39gII keeps it only when ON/C stops it
        check(f"{model}: has a reset and says what it keeps", await calc.js(f"!restart.hidden && document.getElementById('reset-note').textContent.includes('{note}')"))
        await context.close()

    for model in ("prime", "39gii"):
        if model not in models:
            continue
        context = await browser.new_context(viewport={"width": 1100, "height": 850})
        await context.add_init_script(FLOAT)
        calc = await Calculator(context, address).open(model)
        page = calc.page
        portrait = await calc.js("stage.getBoundingClientRect().width / stage.getBoundingClientRect().height")
        await page.click("#rotate")
        await asyncio.sleep(1)
        check(f"{model}: Rotate shows the wide face",
              await calc.js("stage.getBoundingClientRect().width / stage.getBoundingClientRect().height") > portrait)
        await page.click("#rotate")
        check(f"{model}: starts with Fit", await calc.js("zoom.value") == "fit")
        await asyncio.sleep(1)
        plain = await calc.js("stage.getBoundingClientRect().width / stage.getBoundingClientRect().height")
        await page.click("#compact-button")
        await asyncio.sleep(1)
        check(f"{model}: Compact is a button in the toolbar", await calc.js("document.getElementById('compact-button').getAttribute('aria-pressed')") == "true"
              and abs(await calc.js("stage.getBoundingClientRect().width / stage.getBoundingClientRect().height") - plain) > .001)
        await page.click("#compact-button")
        await page.click("#settings-link")
        check(f"{model}: the speed is in MIPS", await calc.until("mips.textContent.includes('MIPS')", 10))
        await page.click("#settings-link")
        if model == "39gii":
            await graphing39(calc)  # past the first run's questions
        else:
            await prime(calc)
            await page.click("#load-link")
            await page.set_input_files("#load-input", {"name": "hello.txt", "mimeType": "text/plain",
                                                       "buffer": b"EXPORT HELLO()\nBEGIN\n  MSGBOX(1);\nEND;\n"})
            check("Load files is a panel, and reads a chosen file", await calc.until(
                "panels.querySelector('[data-panel=load]') && !document.getElementById('load-review').hidden", 20))
            await page.click("aside[data-panel=load] .panel-title button")
            await save_while_floating(page)
            check("Save files is a panel that reads the calculator", await calc.until(
                "panels.querySelector('[data-panel=save]') && !document.getElementById('save-zip').disabled || "
                "document.getElementById('save-empty')?.hidden === false", 40))
            await page.click("aside[data-panel=save] .panel-title button")
        await paste_while_floating(page)
        await page.click("#reset-button")
        check(f"{model}: has a reset that keeps the memory", await calc.js("!restart.hidden && !restart.disabled"))
        await page.click("#restart")
        await calc.until(f"{calc.hooks()}.booting()", 15)  # the new start has begun
        await calc.ready()
        # A browser that does not give the page the clipboard (refused here, so both browsers behave alike).
        await calc.js("void (navigator.clipboard.readText = () => Promise.reject(new Error('refused')))")
        before = (await calc.screen()).tobytes()
        await page.click("#paste")
        check(f"{model}: Paste then opens a panel to paste into",
              await calc.until("!!panels.querySelector('[data-panel=paste]')", 10))
        await page.fill("#paste-text", "1234")
        await page.click("#paste-type")
        end = time.time() + 60
        while time.time() < end and (await calc.screen()).tobytes() == before:
            await asyncio.sleep(.5)
        check(f"{model}: and types it into the calculator", (await calc.screen()).tobytes() != before and
              await calc.js("!panels.querySelector('[data-panel=paste]')"))
        check(f"{model}: no errors", not calc.errors, str(calc.errors[:3]))
        await context.close()

    context = await browser.new_context(viewport={"width": 390, "height": 760})
    calc = await Calculator(context, address).open("30b")
    check("a phone sees the whole calculator",
          await calc.js("(() => { const s = stage.getBoundingClientRect(); return s.bottom <= innerHeight + 1 && s.right <= innerWidth + 1; })()"))
    await calc.page.click("#keys-button")
    await asyncio.sleep(1)
    check("with a panel under it",
          await calc.js("panels.getBoundingClientRect().top >= stage.getBoundingClientRect().bottom - 1 && document.documentElement.scrollWidth <= innerWidth"))
    if shots:
        await calc.page.screenshot(path=str(shots / f"{engine}-phone.png"))
    await context.close()

    context = await browser.new_context(viewport={"width": 1100, "height": 850})
    calc = await Calculator(context, root).open("30b")
    check("no name at the server's root", await calc.js("home.hidden"))
    await context.close()


# ------------------------------------------------------------ faults found in use: --faults runs only these

# A browser that stores nothing for the page, and one whose storage is full.
NO_STORAGE = {
    "refused": """(() => { const no = () => { throw new DOMException('refused', 'SecurityError'); };
      Object.defineProperty(window, 'localStorage', { get: no, configurable: true }); IDBFactory.prototype.open = no; })()""",
    "full": "Storage.prototype.setItem = () => { throw new DOMException('full', 'QuotaExceededError'); };",
}


async def theme_without_storage(engine, address):
    for label, script in NO_STORAGE.items():
        browser = await engine.launch()   # its own: a page that hangs takes its browser with it
        try:
            context = await browser.new_context(viewport={"width": 1100, "height": 850})
            await context.add_init_script(script)
            calc = await Calculator(context, address).open("30b")
            seen = []
            for _ in range(3):
                await calc.page.click("#theme")
                seen.append(await calc.js("document.documentElement.dataset.theme ?? 'auto'"))
            check(f"storage {label}: the theme button goes round all three", seen == ["light", "dark", "auto"], str(seen))
        finally:
            try:
                await asyncio.wait_for(browser.close(), 20)
            except Exception:
                pass


async def fixed_zoom_margin(page, where):
    viewport = page.viewport_size
    await page.select_option("#zoom", "0.5")
    await page.click("#collapse-header")
    await asyncio.sleep(.3)
    size = await page.locator("#face").bounding_box()
    await page.set_viewport_size({axis: round(size[axis]) + 2 for axis in ("width", "height")})
    await asyncio.sleep(.3)
    check(f"a margin alone cannot give the calculator a scrollbar in {where}", await page.evaluate("""before => {
      const s = document.getElementById("scroller"), r = document.getElementById("face").getBoundingClientRect();
      return s.clientWidth === s.scrollWidth && s.clientHeight === s.scrollHeight &&
        Math.abs(r.width - before.width) < 1 && Math.abs(r.height - before.height) < 1;
    }""", size))
    await page.click("#expand-header")
    await page.set_viewport_size(viewport)


async def on_top(engine, address):
    """Exercise the move with a same-origin window even in headless browsers."""
    browser = await engine.launch()
    for available in (False, True):
        context = await browser.new_context()
        api = "{requestWindow: async () => window.open()}" if available else "undefined"
        await context.add_init_script("Object.defineProperty(window, 'documentPictureInPicture', {value:" + api + "})")
        calc = await Calculator(context, address).open("35s")
        page = calc.page
        button = page.get_by_role("button", name="On top", exact=True)
        check("On top follows browser support", await button.is_visible() == available)
        if available:
            check("On top has a tooltip", await button.get_attribute("title") == "On top")
            await fixed_zoom_margin(page, "the tab")
            await page.select_option("#zoom", "fit")
            await page.click("#settings-link")
            await page.wait_for_selector("#panels [data-panel=settings]")
            await calc.js("() => { window.firstFace = document.getElementById('face'); window.firstCalc = lite; }")
            async with page.expect_popup() as popup:
                await button.click()
            child = await popup.value
            await child.set_viewport_size({"width": 390, "height": 690})
            await child.wait_for_selector("#face")
            check("On top starts without the tab's settings", not await child.is_visible("#settings"))
            await child.click("#keys-button")
            await child.wait_for_selector("#keys-panel")
            check("the keyboard list scrolls over the calculator and the window does not scroll",
                  await child.evaluate("""() => {
                    const panel = document.getElementById("keys-panel").closest("aside");
                    const list = panel.querySelector(".panel-body"), scroller = document.getElementById("scroller");
                    list.scrollTop = 200;
                    return list.scrollTop > 0 && panel.getBoundingClientRect().top < scroller.getBoundingClientRect().bottom &&
                      scroller.scrollHeight === scroller.clientHeight && document.scrollingElement.scrollHeight === innerHeight;
                  }"""))
            await child.click('[data-panel="keys"] .panel-title button')
            await child.select_option("#zoom", "2")
            check("an enlarged calculator scrolls in On top", await child.evaluate("""() => {
              const s = document.getElementById("scroller");
              s.scrollTo(100, 100);
              return s.scrollTop > 0 && s.scrollLeft > 0;
            }"""))
            await fixed_zoom_margin(child, "On top")
            await child.select_option("#zoom", "fit")
            await child.focus("#face")
            await child.keyboard.down("7")
            check("only the small window has a keypad and its keys work",
                  await calc.js("!document.getElementById('face') && lite.held().length === 1"))
            await child.keyboard.up("7")
            await child.click("#keys-button")
            await child.click("#help-link")
            await child.keyboard.press("Escape")
            check("Escape closes Help first", await child.is_hidden("#help-menu") and await child.is_visible("#keys-panel"))
            await child.focus("#face")
            await child.keyboard.press("Escape")
            check("Escape from the keypad closes the panel", await child.is_hidden("#keys-panel") and
                  await child.evaluate("document.activeElement.id === 'face'"))
            await child.click("#keys-button")
            await child.click("#reset-button")
            await page.get_by_role("button", name="Return calculator to this tab").click()
            await page.wait_for_selector("#resetdlg:modal")
            check("the tab gets its own panels back", await calc.js(
                """document.getElementById("settings").open && !document.getElementById("keys-panel").getClientRects().length"""))
            check("the same calculator and open dialog return",
                  await calc.js("lite === firstCalc && !lite.held().length && firstFace === document.getElementById('face')"))
            check("no errors while moving the calculator", not calc.errors, str(calc.errors))
        await context.close()
    await browser.close()


async def leaving_the_keypad(engine, address):
    browser = await engine.launch()
    context = await browser.new_context(viewport={"width": 1100, "height": 850})
    for model in ("30b", "35s"):
        calc = await Calculator(context, address).open(model)
        page = calc.page
        outline = "getComputedStyle(document.getElementById('face')).outlineStyle"
        await page.locator("#help-link").press("Tab")
        check(f"{model}: Tab shows the keypad outline", await calc.js(outline) == "solid")
        await page.locator("#help-link").focus()
        await page.locator("#face").focus()
        check(f"{model}: script focus leaves the keypad clear", await calc.js(outline) == "none")
        await page.keyboard.press("Control+Shift+ArrowLeft")
        where = "document.activeElement.id || document.activeElement.tagName"
        first = await calc.js(where)
        check(f"{model}: Ctrl+Shift+Left leaves the keypad for the toolbar",
              await calc.js("!!document.activeElement.closest('#toolbar')"), first)
        await page.keyboard.press("Tab")
        second = await calc.js(where)
        check(f"{model}: and Tab goes on from there", second != first and await calc.js("!!document.activeElement.closest('#toolbar')"), f"{first} -> {second}")
        await page.close()
    await browser.close()


async def lists_clicked_with_the_mouse(engine, address):
    """A click opens a list and it stays: nothing takes the focus, and what is typed then is the calculator's."""
    browser = await engine.launch()
    context = await browser.new_context(viewport={"width": 1100, "height": 850})
    calc = await Calculator(context, address).open("30b")
    page = calc.page
    box = await page.locator(".model-box").bounding_box()
    triangle = {"x": box["width"] - 14, "y": box["height"] / 2}
    await page.click(".model-box", position=triangle)
    await asyncio.sleep(.5)
    check("model list: a click on its triangle reaches it", await calc.js("document.activeElement.id") == "model",
          await calc.js("document.activeElement.id || document.activeElement.tagName"))
    await page.keyboard.press("Escape")
    for name in ("model", "zoom"):
        await calc.js("document.activeElement.blur()")
        value = await calc.js(f"document.getElementById('{name}').value")
        await page.click(f"#{name}")
        await asyncio.sleep(.5)
        check(f"{name} list: a click leaves the focus on it", await calc.js(f"document.activeElement.id === '{name}'"),
              await calc.js("document.activeElement.id"))
        await page.keyboard.press("Escape")   # shuts the open list
        await page.keyboard.press("Escape")   # reaches the page: it goes to the calculator
        await asyncio.sleep(.3)
        for key in ("2", "+", "3", "="):   # not calc.keys, which gives the calculator the focus itself
            await page.keyboard.press(key)
            await asyncio.sleep(.3)
        check(f"{name} list: typing after it goes to the calculator", await shows(calc, number_is_five))
        check(f"{name} list: and leaves the choice alone", await calc.js(f"document.getElementById('{name}').value") == value
              and await calc.js("location.hash") == mark("30b"))
    await browser.close()


async def model_list_by_keyboard(engine, address):
    browser = await engine.launch()
    context = await browser.new_context(viewport={"width": 1100, "height": 850})
    calc = await Calculator(context, address).open("30b")
    page = calc.page
    here, short = "location.hash", "document.getElementById('model-short').textContent"
    # Two that follow each other in the list, whichever models are built; both must start.
    listed = await calc.js("[...document.getElementById('model').options].map(o => o.value)")
    pairs = [(above, model) for above, model in zip(listed, listed[1:]) if model in ("30b", "20b") and not asks_for_firmware(above)]
    if not pairs:
        raise RuntimeError(f"no model above the 30b or 20b that starts: {listed}")
    above, model = pairs[0]
    if model != "30b":
        await page.select_option("#model", model)
        await calc.loaded(model)
    name = await calc.js(short)
    await page.focus("#model")
    await page.keyboard.press("ArrowUp")
    await asyncio.sleep(2)
    check("model list: an arrow key picks a name and loads nothing",
          await calc.js(here) == mark(model) and await calc.js(short) != name, f"{await calc.js(here)} {await calc.js(short)}")
    await page.keyboard.press("Escape")
    check("model list: Escape goes back", await calc.js("document.getElementById('model').value") == model)
    await page.keyboard.press("ArrowUp")
    await page.keyboard.press("Enter")
    check("model list: Enter loads it", await calc.until(f"location.hash === '{mark(above)}'", 20))
    await calc.loaded(above)
    await page.focus("#model")
    await page.keyboard.press("ArrowDown")
    await page.keyboard.press("Tab")
    check("model list: so does leaving the list", await calc.until(f"location.hash === '{mark(model)}'", 20))
    await calc.loaded(model)
    # Where an arrow key opens the list, the page sees the key go down but not come up.
    await calc.js("document.getElementById('model').dispatchEvent(new KeyboardEvent('keydown', {key: 'ArrowDown', bubbles: true}))")
    await asyncio.sleep(.3)
    await page.select_option("#model", "35s")
    check("model list: a choice in a list an arrow key opened loads at once", await calc.until("location.hash === '#35s'", 20))
    await browser.close()


async def address_names_the_model(engine, address):
    """The model after the #: written by the page and by hand, and with the browser's Back and Forward."""
    browser = await engine.launch()
    context = await browser.new_context(viewport={"width": 1100, "height": 850})
    calc = await Calculator(context, address).open("30b")
    page = calc.page
    shown = "[location.hash, document.getElementById('model').value, document.getElementById('model-short').textContent, document.title.split(' — ')[0]]"
    async def shows_model(name, model, short):
        await calc.loaded(model)
        now = await calc.js(shown)
        check(f"address: {name}", now == [mark(model), model, short, short], str(now))
    await shows_model("the 30b's is #30b", "30b", "HP 30b")
    await financial(calc)
    await page.select_option("#model", "10bii")     # at once: what was typed last must be stored first
    await shows_model("a choice in the list changes it, and the 10bII+'s is #10biiplus", "10bii", "HP 10bII+")
    await page.evaluate("history.back()")
    await shows_model("Back goes to the 30b", "30b", "HP 30b")
    check("address: with what was typed before", await shows(calc, number_is_five))
    await page.evaluate("history.forward()")
    await shows_model("Forward to the 10bII+", "10bii", "HP 10bII+")
    await page.evaluate("void (location.hash = '#20B')")
    await shows_model("a model written there by hand is loaded, in capitals too", "20b", "HP 20b")
    await page.evaluate("history.back()")
    await shows_model("and Back goes on from there", "10bii", "HP 10bII+")
    await page.evaluate("void (location.hash = '')")
    await asyncio.sleep(1.5)
    check("address: without a model it stays, and is named again", await calc.js(shown) == ["#10biiplus", "10bii", "HP 10bII+", "HP 10bII+"], str(await calc.js(shown)))
    await page.evaluate("void (location.hash = '#99z')")
    await shows_model("one there is not gives the 35s", "35s", "HP 35s")
    check("address: no errors", not calc.errors, str(calc.errors[:3]))
    await page.close()
    calc = await Calculator(context, address).open()
    check("address: none has the model used last", await calc.js("location.hash") == "#35s", await calc.js("location.hash"))
    await calc.page.close()
    calc = await Calculator(context, address + "?model=30b").open()
    check("address: a model after a ? is not read", await calc.js("document.getElementById('model').value") == "35s")
    await calc.page.close()
    calc = await Calculator(context, address + "index.html").open("20b")
    check("address: index.html goes, the model stays", await calc.js("location.href") == address + "#20b", await calc.js("location.href"))
    await browser.close()


async def panel_on_a_small_phone_on_its_side(engine, address):
    browser = await engine.launch()
    context = await browser.new_context(viewport={"width": 568, "height": 320}, has_touch=True)
    calc = await Calculator(context, address).open("30b")
    page = calc.page
    face = "(() => { const r = document.getElementById('stage').getBoundingClientRect(); return [Math.round(r.width), Math.round(r.height)]; })()"
    # Compare sizes with the same space available, without the greeting or the small-label warning.
    await calc.js("document.getElementById('status').click()")
    await asyncio.sleep(.3)
    before = await calc.js(face)
    await page.click("#settings-link")
    await page.click("#keys-button")
    await asyncio.sleep(1)
    check("568x320: the label warning leaves the calculator and panels clear", await calc.js("""(() => {
        const box = document.getElementById("status").getBoundingClientRect();
        return box.height > 0 && box.bottom <= innerHeight && box.top >= workspace.getBoundingClientRect().bottom;
    })()"""))
    await calc.js("document.getElementById('status').click()")
    await asyncio.sleep(.3)
    after = await calc.js(face)
    check("568x320: the calculator still fits beside Settings", after == before and
          await calc.js("scroller.getBoundingClientRect().right <= panels.getBoundingClientRect().left + 1"),
          f"{before} -> {after}")
    close = "aside[data-panel=keys] .panel-title button"
    box = await page.locator(close).bounding_box()
    check("568x320: its Close is in sight", bool(box) and box["y"] >= 0 and box["y"] + box["height"] <= 320 and box["x"] + box["width"] <= 568, str(box))
    await page.click(close)
    await page.click("aside[data-panel=settings] .panel-title button")
    check("568x320: and Close gives the calculator back", await calc.js("document.getElementById('panels').children.length") == 0)
    await browser.close()

async def toolbar_on_a_phone(engine, address):
    """With the fingers' larger buttons too, nothing of the toolbar is outside the window."""
    browser = await engine.launch()
    for width in (390, 360, 320):
        options = {"viewport": {"width": width, "height": 720}, "has_touch": True}
        context = await browser.new_context(**options, **({"is_mobile": True} if engine.name == "chromium" else {}))
        for model in ("prime", "39gii", "30b", "300s", "300splus", "17b"):
            if not file_of(model) or asks_for_firmware(model):
                continue
            calc = await Calculator(context, address).open(model)
            out = await calc.js("""[...document.getElementById('toolbar').querySelectorAll("button, select, a")].map(e => [e.id, e.getBoundingClientRect()])
                .filter(([, r]) => r.width && (r.left < 0 || r.right > innerWidth)).map(([id]) => id)""")
            check(f"{width} wide, {model}: the whole toolbar is in the window", not out, str(out))
            shared = ["collapse-header", "home", "model", "rotate", "compact-button", "zoom",
                      "memory-button", "program-button", "paste", "load-link", "save-link", "printer",
                      "theme", "keys-button", "reset-button", "on-top", "settings-link", "help-link"]
            ids = await calc.js("""[...document.querySelectorAll('header button, header a, header select')]
                .filter(e => e.offsetWidth).map(e => e.id)""")
            check(f"{model}: shared toolbar controls follow the same order",
                  [i for i in shared if i in ids] == [i for i in ids if i in shared] and
                  ids[-2:] == ["settings-link", "help-link"], str(ids))
            lines = await calc.js("""["home", "model-short", "rotate", "compact-button"].map(id => document.getElementById(id).getBoundingClientRect())
                .filter(r => r.width).map(r => Math.round((r.top + r.bottom) / 2))""")
            check(f"{width} wide, {model}: name, model, Rotate and Compact are on one line", max(lines) - min(lines) <= 2, str(lines))
            await calc.page.close()
        await context.close()
    await browser.close()


async def speed_text_fits_the_panel(engine, address):
    browser = await engine.launch()
    context = await browser.new_context(viewport={"width": 1024, "height": 768})
    calc = await Calculator(context, address).open("35s")
    await calc.page.click("#settings-link")
    check("LCD pixel borders follow Speed", await calc.js("speed.closest('label').nextElementSibling === grid.parentElement"))
    await asyncio.sleep(1)
    out = await calc.js("""(() => { const panel = document.querySelector('aside[data-panel=settings]'),
        body = panel.querySelector('.panel-body'), text = document.getElementById('speed-value'),
        range = document.createRange(); range.selectNodeContents(text);
        const right = Math.max(...[...range.getClientRects()].map(r => r.right));
        return [Math.round(right - panel.getBoundingClientRect().right), body.scrollWidth - body.clientWidth]; })()""")
    check("the speed is written inside the Settings panel", out[0] <= 0 and out[1] <= 0, f"past the edge by {out[0]}, scrolls by {out[1]}")
    await calc.page.set_viewport_size({"width": 640, "height": 360})
    await calc.page.wait_for_timeout(200)
    face = await calc.page.locator("#scroller").bounding_box()
    panel = await calc.page.locator("aside[data-panel=settings]").bounding_box()
    check("Settings leaves room to press keys in landscape", face["width"] > 0 and
          face["x"] + face["width"] <= panel["x"] + 1, f"{face} {panel}")
    await browser.close()

async def model_file_cannot_be_loaded(engine, address):
    browser = await engine.launch()
    context = await browser.new_context(viewport={"width": 1100, "height": 850})
    await context.route("**/models/30b-*.json", lambda route: route.abort())
    calc = Calculator(context, address)
    calc.page = page = await context.new_page()
    await page.goto(address + mark("30b"))
    await asyncio.sleep(3)
    said = await calc.js("document.getElementById('status-live').textContent")
    check("no model file: says what failed, to screen readers too", "30b" in said and "could not be loaded" in said, repr(said))
    check("no model file: offers Try again", await page.locator("#retry").is_visible() if await page.locator("#retry").count() else False)
    check("no model file: the buttons with nothing to work on are off",
          await calc.js("['reset-button', 'settings-link', 'keys-button', 'zoom'].every(id => document.getElementById(id).disabled)"))
    await page.click("#help-link")
    await page.click("#about-link")
    check("no model file: About opens", await calc.js("document.getElementById('about').open"))
    await page.click("#about button >> text=Close")
    check("no model file: the model list is usable", await page.locator("#model").is_enabled())
    await page.click("#theme")
    await page.click("#theme")
    check("no model file: the theme button works", await calc.js("document.documentElement.dataset.theme") == "dark"
          and await calc.js("document.getElementById('theme').title") == "Theme: Dark")
    await context.unroute("**/models/30b-*.json")
    if await page.locator("#retry").count():
        await page.click("#retry")
        check("no model file: Try again starts it", await calc.until("globalThis.lite && lite.booting() === false", 60))
        check("no model file: and the theme chosen there stays", await calc.js("document.documentElement.dataset.theme") == "dark")
    await browser.close()


async def keys_beside_the_corner(engine, address):
    """On a phone on its side the last key is close to the corner that resizes the calculator: a finger on it is a key."""
    browser = await engine.launch()
    keys = """(() => {
        const face = document.getElementById("face"), at = face.getBoundingClientRect(), s = at.width / face.width, taken = [];
        const corner = (x, y) => document.elementFromPoint(x, y)?.id === "face-resize";
        for (const key of HOOKS.keys()) for (let n = 0; n < 100; n++)
          if (corner(at.left + (key.x + key.w * (n % 10 + .5) / 10) * s, at.top + (key.y + key.h * (Math.floor(n / 10) + .5) / 10) * s)) { taken.push(key.code); break; }
        const end = document.getElementById("face-resize").getBoundingClientRect();
        let reach = 0;
        // It may stand out of the window by a part of a pixel, where nothing is found.
        const right = Math.min(end.right, innerWidth) - 1, bottom = Math.min(end.bottom, innerHeight) - 1;
        while (reach < 60 && corner(right - reach, bottom - reach)) reach++;
        return [taken, reach]; })()"""
    for model in ("35s", "10bii", "30b"):
        for width, height in ((640, 360), (740, 360), (844, 390), (390, 844)):
            context = await browser.new_context(viewport={"width": width, "height": height}, has_touch=True,
                                                **({"is_mobile": True} if engine.name == "chromium" else {}))
            calc = await Calculator(context, address).open(model)
            taken, reach = await calc.js(keys.replace("HOOKS", calc.hooks()))
            check(f"{width}x{height}: {model}: the resize corner is on no key", not taken, f"on the keys {taken}")
            check(f"{width}x{height}: {model}: and there is still a corner to hold", reach >= 10, f"{reach} px")
            await context.close()
    await browser.close()


async def opened_from_disk(engine, address):
    """Chromium lets such a page neither change its address nor read the models; Firefox does both."""
    browser = await engine.launch()
    for name in ("", "#30b"):
        calc = Calculator(await browser.new_context(viewport={"width": 1100, "height": 850}), address)
        calc.page = page = await calc.context.new_page()
        await page.goto((SITE / "index.html").as_uri() + name)
        there = await calc.until("'running' in document.getElementById('stage').dataset || !document.getElementById('failed').hidden", 60)
        said = await calc.js("document.getElementById('status-live').textContent")
        runs = await calc.js("'running' in document.getElementById('stage').dataset")
        check(f"from disk{name and ', ' + name}: runs, or in Chromium says that it needs a server and how to start one", there and (
            runs or engine.name == "chromium" and "opened from disk" in said and "http.server" in said and await page.locator("#failed-text").is_visible()
            and not await page.locator("#face-loading").is_visible()), repr(said))
    await browser.close()


async def tapping_a_key(engine, address):
    if engine.name != "chromium":
        return
    browser = await engine.launch()
    context = await browser.new_context(viewport={"width": 390, "height": 844}, has_touch=True, is_mobile=True)
    calc = await Calculator(context, address).open("35s")
    page = calc.page
    x, y = await calc.js("""(() => {
        const k = lite.keys().find(k => k.code === 30), r = face.getBoundingClientRect();
        return [r.left + (k.x + k.w / 2) * r.width / face.width, r.top + (k.y + k.h / 2) * r.height / face.height];
    })()""")
    await calc.js("() => { window.pulses = []; navigator.vibrate = ms => pulses.push(ms); }")
    # The first finger moves a little on 1. This can leave the hand cursor on the whole canvas.
    devtools = await context.new_cdp_session(page)
    for kind, points in (("touchStart", [{"x": x, "y": y}]), ("touchMove", [{"x": x + 4, "y": y}]), ("touchEnd", [])):
        await devtools.send("Input.dispatchTouchEvent", {"type": kind, "touchPoints": points})
    await page.touchscreen.tap(x, y)
    colors = await calc.js("[face, lcd].map(canvas => getComputedStyle(canvas).webkitTapHighlightColor)")
    check("the next tap cannot light up the whole face or display", colors == ["rgba(0, 0, 0, 0)"] * 2, str(colors))
    await page.mouse.click(x, y)
    await page.keyboard.press("1")
    await page.touchscreen.tap(x, 125)  # above the display
    await devtools.send("Input.dispatchTouchEvent", {"type": "touchStart", "touchPoints": [{"x": x, "y": y}]})
    await devtools.send("Input.dispatchTouchEvent", {"type": "touchCancel", "touchPoints": []})
    pulses = await calc.js("pulses")
    check("one short vibration per touch key, none for mouse, typing, gaps or canceled touches", pulses == [8, 8], str(pulses))
    await browser.close()


async def dragging_an_enlarged_calculator(engine, address):
    if engine.name != "chromium":   # only Chromium takes real touches from a test
        return
    browser = await engine.launch()

    async def start(model, view):
        context = await browser.new_context(viewport=view, has_touch=True, is_mobile=True)
        calc = await Calculator(context, address).open(model)
        devtools = await context.new_cdp_session(calc.page)

        async def swipe(*starts, by=(0, -150)):
            def at(step):
                return [{"x": x + by[0] * step / 10, "y": y + by[1] * step / 10, "id": i} for i, (x, y) in enumerate(starts)]
            await devtools.send("Input.dispatchTouchEvent", {"type": "touchStart", "touchPoints": at(0)})
            for step in range(1, 11):
                await devtools.send("Input.dispatchTouchEvent", {"type": "touchMove", "touchPoints": at(step)})
                await asyncio.sleep(.02)
            await devtools.send("Input.dispatchTouchEvent", {"type": "touchEnd", "touchPoints": []})
            await asyncio.sleep(1)

        async def moved(*starts, by=(0, -150)):
            left, top = await calc.js("[scroller.scrollLeft, scroller.scrollTop]")
            await swipe(*starts, by=by)
            out = await calc.js(f"[scroller.scrollLeft - {left}, scroller.scrollTop - {top}]")
            await calc.js(f"scroller.scrollTo({left}, {top})")
            return out

        return context, calc, swipe, moved

    # Points of the face that are on the glass: on a key, and between the keys.
    spots = """(() => { const b = face.getBoundingClientRect(), keys = lite.keys(), on = [], off = [],
          digits = [..."123456789"].map(d => PC_CODES["Digit" + d] ?? PC_CHARS[d]);
        for (let y = 200; y < innerHeight - 10; y += 4) for (let x = 20; x < innerWidth - 20; x += 4) {
          if (document.elementFromPoint(x, y) !== face) continue;
          const fx = (x - b.left) * face.width / b.width, fy = (y - b.top) * face.height / b.height;
          const key = keys.find(k => fx > k.x + k.w * .3 && fx < k.x + k.w * .7 && fy > k.y + k.h * .3 && fy < k.y + k.h * .7);
          if (key) { if (digits.includes(key.code)) on.push([x, y, key.code]); }
          else if (!keys.some(k => fx >= k.x - 3 && fx < k.x + k.w + 3 && fy >= k.y - 3 && fy < k.y + k.h + 3)) off.push([x, y]);
        }
        return { on, off }; })()"""
    context, calc, swipe, moved = await start("35s", {"width": 390, "height": 844})
    await calc.page.select_option("#zoom", "0.5")
    await asyncio.sleep(1)
    await calc.js("scroller.scrollTo(100, 500)")
    found = await calc.js(spots)
    check("drag: the face has keys and gaps in sight", found["on"] and found["off"], f"{len(found['on'])} on, {len(found['off'])} off")
    gap, key = found["off"][len(found["off"]) // 2], found["on"][len(found["on"]) // 2]
    out = await moved(gap[:2])
    check("drag: one finger between the keys moves the calculator", out[1] > 100, str(out))
    before = await calc.js("lite.text(1)")
    out = await moved(key[:2])
    check("drag: a finger on a key does not, also when it slides", out == [0, 0], str(out))
    check("drag: and it is a key press", await calc.until(f"lite.text(1) !== {before!r}", 10) if before else True)
    await asyncio.sleep(1)
    before = await calc.js("lite.text(1)")
    other = next(p for p in found["on"] if p[2] != key[2])
    out = await moved(key[:2], other[:2])
    await asyncio.sleep(1)
    check("drag: two fingers move it, as far as they go", 100 < out[1] < 200, str(out))
    after = await calc.js("lite.text(1)")   # without the cursor, which blinks
    check("drag: and type nothing", after.rstrip("_") == before.rstrip("_"), f"{before!r} {after!r}")
    await swipe((150, 600), (240, 600), by=(0, 0))
    devtools = await context.new_cdp_session(calc.page)
    for step in range(11):
        await devtools.send("Input.dispatchTouchEvent", {"type": "touchStart" if not step else "touchMove",
                            "touchPoints": [{"x": 170 - 12 * step, "y": 600, "id": 0}, {"x": 220 + 12 * step, "y": 600, "id": 1}]})
        await asyncio.sleep(.03)
    await devtools.send("Input.dispatchTouchEvent", {"type": "touchEnd", "touchPoints": []})
    await asyncio.sleep(1)
    check("drag: two fingers apart still zoom the page", await calc.js("visualViewport.scale") > 1.5, str(await calc.js("visualViewport.scale")))
    await context.close()

    context, calc, swipe, moved = await start("35s", {"width": 844, "height": 390})
    await calc.page.select_option("#zoom", "0.5")
    await asyncio.sleep(1)
    await calc.js("scroller.scrollTo(0, 0)")
    await swipe((60, 300))
    out = await calc.js("scroller.scrollTop")
    check("drag: one finger beside the calculator moves it", 100 < out < 200, str(out))
    await context.close()

    if file_of("prime"):   # the one touch screen
        context, calc, swipe, moved = await start("prime", {"width": 390, "height": 844})
        await calc.page.select_option("#zoom", "0.5")
        await asyncio.sleep(1)
        await calc.js("scroller.scrollTo(100, 0)")
        screen = await calc.page.locator("#lcd").bounding_box()
        point = (min(screen["x"] + screen["width"], 390) / 2 + max(screen["x"], 0) / 2, screen["y"] + screen["height"] * .6)
        out = await moved(point, by=(0, -80))
        check("drag: a finger on the Prime's screen is the Prime's", out == [0, 0], str(out))
    await browser.close()

async def a_drag_of_the_corner_ends(engine, address):
    """However it ends, the calculator stays at the size last shown, moves without a button do nothing, and the next drag
    begins where the corner is."""
    browser = await engine.launch()
    context = await browser.new_context(viewport={"width": 1000, "height": 900})
    calc = await Calculator(context, address).open("30b")
    page, corner = calc.page, calc.page.locator("#face-resize")
    # A browser that does not tell of the end, for the ways that need one.
    await calc.js("""(() => { window.deaf = false;
        for (const type of ["pointerup", "pointercancel", "lostpointercapture"])
          addEventListener(type, event => { if (deaf) event.stopImmediatePropagation(); }, true); })()""")

    async def width():
        await asyncio.sleep(.3)
        return await calc.js("stage.getBoundingClientRect().width")

    async def drag(x, y, up=True):
        await corner.scroll_into_view_if_needed()
        box = await corner.bounding_box()
        at = box["x"] + 9, box["y"] + 9
        await page.mouse.move(*at)
        await page.mouse.down()
        for step in range(1, 6):
            await page.mouse.move(at[0] + x * step / 5, at[1] + y * step / 5)
        if up:
            await page.mouse.up()
        return await width()

    async def home():
        await corner.focus()
        await page.keyboard.press("Home")
        return await width()

    async def ends(name, end, deaf=False):
        """drag, end it in this way, move about, and drag again"""
        start = await home()
        await calc.js(f"void (deaf = {str(deaf).lower()})")
        shown = await drag(-60, -160, up=False)
        check(f"corner, {name}: the drag resizes", shown < start - 40, f"{start} {shown}")
        await end()
        await page.mouse.move(300, 300)
        await page.mouse.move(120, 200)
        after = await width()
        check(f"corner, {name}: the size stays", abs(after - shown) <= 1, f"{shown} {after}")
        kept = await calc.js("Number(localStorage.getItem(Object.keys(localStorage).find(key => key.endsWith(':zoom')))) === Number(zoom.value)")
        check(f"corner, {name}: and is stored", kept)
        await calc.js("void (deaf = false)")
        await page.mouse.up()
        again = await drag(30, 80)
        check(f"corner, {name}: the next drag begins there", 20 < again - after < 60, f"{after} {again}")

    # Two drags with Home between, and one let go beside the window: Firefox does not always tell of the end here.
    start = await width()
    await drag(-150, -200)
    check("corner: Home after a drag fits it", abs(await home() - start) <= 1)
    second = await drag(60, 60)
    check("corner: a second drag begins where the corner is", 20 < second - start < 90, f"{start} {second}")
    await home()
    beside = await drag(400, 0)
    await page.mouse.move(300, 300)
    await page.mouse.move(120, 200)
    after = await width()
    check("corner: let go beside the window, it is not resized any more", after >= start - 1 and abs(after - beside) <= 1, f"{start} {beside} {after}")

    await ends("let go", page.mouse.up)
    await ends("let go unnoticed", page.mouse.up, deaf=True)
    await calc.js("""void document.getElementById("face-resize").addEventListener("pointerdown", event => window.pointer = event.pointerId)""")
    await ends("the pointer lost", lambda: calc.js("void document.getElementById('face-resize').releasePointerCapture(pointer)"))
    await ends("another window in front", lambda: calc.js("void dispatchEvent(new Event('blur'))"))
    before = await calc.js("lite.display()")
    await ends("Esc", lambda: page.keyboard.press("Escape"))
    check("corner, Esc: is no key of the calculator then", await calc.js("lite.display()") == before, str(await calc.js("lite.display()")))
    size = await width()
    await page.reload()
    await calc.ready()
    check("corner: the last size is there after a reload", abs(await width() - size) <= 1, f"{size} {await width()}")
    check("corner: the drags ended without errors", not calc.errors, str(calc.errors))
    await context.close()

    if engine.name == "chromium":   # only Chromium takes real touches from a test
        context = await browser.new_context(viewport={"width": 390, "height": 844}, has_touch=True, is_mobile=True)
        calc = await Calculator(context, address).open("35s")
        page, corner = calc.page, calc.page.locator("#face-resize")
        devtools = await context.new_cdp_session(page)
        for kind in ("touchCancel", "touchEnd"):
            box, start = await corner.bounding_box(), await width()
            x, y = box["x"] + 9, box["y"] + 9
            for step in range(8):
                await devtools.send("Input.dispatchTouchEvent", {"type": "touchMove" if step else "touchStart",
                                    "touchPoints": [{"x": x - 3 * step, "y": y - 10 * step, "id": 0}]})
                await asyncio.sleep(.02)
            shown = await width()
            await devtools.send("Input.dispatchTouchEvent", {"type": kind, "touchPoints": []})
            after = await width()
            check(f"corner, {kind}: the size stays", shown < start - 15 and abs(after - shown) <= 1, f"{start} {shown} {after}")
        await context.close()
    await browser.close()


async def the_corner_resizes_the_calculator(engine, address):
    browser = await engine.launch()
    context = await browser.new_context(viewport={"width": 1100, "height": 850})
    calc = await Calculator(context, address).open("30b")
    page = calc.page
    corner = page.locator("#face-resize")

    async def size():
        """Of the calculator, and whether the picture of it has that size too."""
        await asyncio.sleep(.6)
        width, height, across, down = await calc.js("""(() => { const box = stage.getBoundingClientRect();
            return [box.width, box.height, face.width / devicePixelRatio, face.height / devicePixelRatio]; })()""")
        check("corner: the picture has the size of the calculator", abs(width - across) <= 1 and abs(height - down) <= 1,
              f"{width} x {height}, picture {across} x {down}")
        return width, height

    async def pull(x, y, ctrl=False):   # inside the window: beyond it, Firefox gives a test's mouse no place
        await corner.scroll_into_view_if_needed()
        box = await corner.bounding_box()
        at = box["x"] + 9, box["y"] + 9
        await page.mouse.move(*at)
        await page.mouse.down()
        if ctrl:
            await page.keyboard.down("Control")
        for step in range(1, 6):
            await page.mouse.move(at[0] + x * step / 5, at[1] + y * step / 5)
        await page.mouse.up()
        if ctrl:
            await page.keyboard.up("Control")
        return await size()

    def near(one, other, by=2):
        return abs(one[0] - other[0]) <= by and abs(one[1] - other[1]) <= by

    chosen = "[zoom.value, zoom.selectedOptions[0].textContent, [...zoom.options].filter(o => 'dragged' in o.dataset).length]"
    start = await size()
    seen = await corner.bounding_box()
    room = await page.locator("#scroller").bounding_box()
    check("corner: all of it is to be seen", seen["x"] + seen["width"] <= room["x"] + room["width"] and
          seen["y"] + seen["height"] <= room["y"] + room["height"], f"{seen} {room}")
    small = await pull(-20, -200)
    value, name, extra = await calc.js(chosen)
    check("corner: dragged inward the calculator is smaller, in its own shape",
          abs(start[1] - small[1] - 200) <= 2 and abs(small[0] / small[1] - start[0] / start[1]) < .005, f"{start} {small}")
    sizes = await calc.js("[...zoom.options].slice(2).map(o => Number(o.value))")
    check("corner: the list names the size, between its neighbors", name == value + "×" and sizes == sorted(sizes), f"{value} {name} {sizes}")
    check("corner: nothing was typed by it", (await calc.js("lite.display()")).get("number") == "0.00", str(await calc.js("lite.display()")))
    await calc.keys("4")
    check("corner: and typing goes to the calculator still", (await calc.js("lite.display()")).get("number") == "4", str(await calc.js("lite.display()")))
    await calc.stored()
    await page.reload()
    await calc.ready()
    check("corner: the size is remembered", near(await size(), small) and (await calc.js(chosen))[:2] == [value, name], str(await calc.js(chosen)))
    large = await pull(300, 100)
    check("corner: dragged outward it is larger than the window, which scrolls", large[1] > 1000 and await calc.js("scroller.scrollHeight > scroller.clientHeight"), str(large))
    await calc.js("scroller.scrollTo(9999, 9999)")
    await corner.dblclick()
    check("corner: a double click fits it to the window", near(await size(), start) and await calc.js(chosen) == ["smart", "Fit (Smart)", 0],
          f"{start} {await calc.js(chosen)}")

    wide = await pull(150, -100, ctrl=True)
    check("corner: with Ctrl it takes any shape", near(wide, (start[0] + 150, start[1] - 100)), f"{start} {wide}")
    fits = await calc.js("""(() => { const b = lcd.getBoundingClientRect(), f = stage.getBoundingClientRect(); return b.width > 50 && b.left > f.left
        && b.right < f.right && lite.keys().every(k => k.x >= 0 && k.y >= 0 && k.x + k.w <= face.width && k.y + k.h <= face.height); })()""")
    check("corner: with its screen and all keys inside", fits)
    await page.reload()
    await calc.ready()
    check("corner: the shape is remembered", near(await size(), wide), str(await size()))
    turned = await pull(200, -350, ctrl=True)
    check("corner: drawn wider than high, it turns to landscape", await calc.js("stage.dataset.orientation") == "landscape" and
          near(turned, (wide[0] + 200, wide[1] - 350)), f"{wide} {turned}")
    await page.click("#rotate")
    upright = await size()
    check("corner: turned back with Rotate it has its own shape", abs(upright[0] / upright[1] - start[0] / start[1]) < .005 and
          await calc.js("stage.dataset.stretch") is None, str(upright))
    await pull(80, -80, ctrl=True)
    await page.select_option("#zoom", "0.5")
    half = await size()
    check("corner: so it has with a size from the list", abs(half[0] / half[1] - start[0] / start[1]) < .005 and
          (await calc.js(chosen))[2] == 0, f"{half} {await calc.js(chosen)}")

    await calc.js("document.getElementById('face-resize').focus()")
    before = await calc.js("document.getElementById('face-resize').getAttribute('aria-valuenow')")
    await page.keyboard.press("ArrowUp")
    await page.keyboard.press("ArrowRight")
    up = await size()
    await page.keyboard.press("ArrowLeft")
    down = await size()
    said = await calc.js("['aria-valuenow', 'aria-valuetext'].map(name => document.getElementById('face-resize').getAttribute(name))")
    check("corner: the arrow keys resize it by a twentieth", before == "0.50" and abs(up[0] / half[0] - 1.2) < .01 and abs(down[0] / half[0] - 1.1) < .01
          and said == ["0.55", "0.55×"], f"{before} {half} {up} {down} {said}")
    await page.keyboard.press("Home")
    check("corner: Home fits it, and the corner keeps the focus", near(await size(), start) and await calc.js("document.activeElement.id") == "face-resize"
          and "fit to window" in await calc.js("document.getElementById('face-resize').getAttribute('aria-valuetext')"), str(await size()))
    check("corner: these typed nothing", (await calc.js("lite.display()")).get("number") == "4", str(await calc.js("lite.display()")))

    await page.select_option("#zoom", "0.5")
    await size()
    await pull(-400, -760)
    least = await pull(-200, -300)
    check("corner: there is a smallest size, a tenth", near(least, (half[0] / 5, half[1] / 5)), f"{half} {least}")
    thin = await pull(-300, -300, ctrl=True)
    check("corner: also with Ctrl", thin[0] >= 60 and thin[1] >= 60, str(thin))
    await calc.js("document.getElementById('face-resize').focus()")
    await page.keyboard.press("Home")
    for _ in range(125):
        await page.keyboard.press("ArrowUp")
    most = await size()
    check("corner: and a largest", 8180 < max(most) <= 8192, f"{most} {await calc.js(chosen)}")
    check("corner: without errors", not calc.errors, str(calc.errors))
    await context.close()

    if engine.name == "chromium":   # only Chromium takes real touches from a test
        context = await browser.new_context(viewport={"width": 390, "height": 844}, has_touch=True, is_mobile=True)
        calc = await Calculator(context, address).open("35s")
        page, corner = calc.page, calc.page.locator("#face-resize")
        start, before = await size(), await calc.js("lite.text(1)")
        box, devtools = await corner.bounding_box(), await context.new_cdp_session(page)
        x, y = box["x"] - 8, box["y"] - 8   # beside the sign, where a finger still has it
        for step in range(11):
            await devtools.send("Input.dispatchTouchEvent", {"type": "touchMove" if step else "touchStart",
                                "touchPoints": [{"x": x - 6 * step, "y": y - 20 * step, "id": 0}]})
            await asyncio.sleep(.02)
        await devtools.send("Input.dispatchTouchEvent", {"type": "touchEnd", "touchPoints": []})
        small = await size()
        check("corner: a finger resizes it", abs(start[1] - small[1] - 200) <= 3, f"{start} {small}")
        check("corner: and presses no key", await calc.js("lite.text(1)") == before)
        await context.close()
    await browser.close()


async def message_names_a_button_that_is_there(engine, address):
    """The message for a calculator that does not open says how to start a new one: with buttons of this page."""
    browser = await engine.launch()
    context = await browser.new_context(viewport={"width": 1100, "height": 950})
    await context.add_init_script("""if (sessionStorage.getItem("fail")) {
        const made = WebAssembly.instantiate;
        WebAssembly.instantiate = async (...all) => {
            const result = await made.apply(WebAssembly, all), { exports } = result;
            return exports?.core30b_load ? { exports: { ...exports, core30b_load: () => 1 } } : result;
        };
    }""")
    calc = await Calculator(context, address).open("30b")
    await financial(calc)
    await calc.stored()
    await calc.js("sessionStorage.setItem('fail', '1')")
    await calc.page.reload()
    await calc.ready()
    await calc.until("document.getElementById('status').textContent !== ''", 10)
    said, live = await calc.js("['status', 'status-live'].map(line => document.getElementById(line).textContent)")
    named = re.search(r"start a new one with (.+), under (.+) in the toolbar\.", said)
    check("message: a calculator that does not open names a button of this page", "could not be opened" in said and named, said)
    check("message: it is read out the same", live == said, live)
    if named:
        await calc.page.locator("#toolbar").get_by_role("button", name=named[2], exact=True).click(timeout=5000)
        await calc.page.locator("dialog[open]").get_by_role("button", name=named[1], exact=True).click(timeout=5000)
        await calc.until("lite.booting() === false && document.getElementById('status').textContent === ''", 30)
        await calc.keys("7")
        await calc.stored()
        await calc.js("sessionStorage.removeItem('fail')")
        await calc.page.reload()
        await calc.ready()
        check("message: and that button starts a new one, which is saved", await calc.js("lite.display()?.number") == "7",
              str(await calc.js("lite.display()?.number")))
    # What the pages say elsewhere, with their buttons' names.
    async def rewritten(line, text):
        await calc.js(f"void (document.getElementById('{line}').textContent = {json.dumps(text)})")
        await asyncio.sleep(.2)
        said = await calc.js(f"document.getElementById('{line}').textContent")
        check(f"message: no name of a button that only the pages have, in {line}",
              said and not any(name in said for name in ("Reset calculator", "New Calculator", "State As")), said)
    for text in ("Use Reset calculator in Settings; your files are kept.", "reload the page to go back to it, or use Reset calculator in Settings.",
                 "Use Save State As in Settings to keep your work."):
        await rewritten("status", text)
    await calc.page.close()
    if file_of("prime"):
        calc = await Calculator(context, address).open("prime")
        for line in ("load-refused", "save-status"):
            await rewritten(line, "The calculator is not running. Use Reset calculator in Settings.")
    await browser.close()


async def fault_tests(engine, address, only, there):
    for test, needed in FAULTS.items():
        if only and test.__name__ not in only:
            continue
        lacking = [model for model in needed if model not in there]
        if lacking:
            UNTESTED.append(f"{test.__name__} (needs the {' and the '.join(lacking)})")
            continue
        try:
            await test(engine, address)
        except Exception as error:
            check(f"{test.__name__}: ran", False, repr(error)[:400])


# Each with the models it works on.
FAULTS = {on_top: ("35s",), theme_without_storage: ("30b",), leaving_the_keypad: ("30b", "35s"), lists_clicked_with_the_mouse: ("30b",),
          model_list_by_keyboard: ("20b", "30b", "35s"), address_names_the_model: ("10bii", "20b", "30b", "35s"), panel_on_a_small_phone_on_its_side: ("30b",),
          toolbar_on_a_phone: ("30b", "39gii", "prime"), speed_text_fits_the_panel: ("35s",), model_file_cannot_be_loaded: ("30b",),
          opened_from_disk: ("30b", "35s"), keys_beside_the_corner: ("10bii", "30b", "35s"),
          tapping_a_key: ("35s",), dragging_an_enlarged_calculator: ("35s", "prime"), the_corner_resizes_the_calculator: ("30b", "35s"),
          a_drag_of_the_corner_ends: ("30b", "35s"),
          message_names_a_button_that_is_there: ("30b", "prime")}


async def main():
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("engines", nargs="*", default=["chromium", "firefox"])
    parser.add_argument("--models", help="these must be there with their firmware; without it, all that have theirs")
    parser.add_argument("--shots", type=Path)
    parser.add_argument("--faults", nargs="*", metavar="NAME", help="only the tests of faults found in use (all, or those named)")
    arguments = parser.parse_args()
    listed = [path.stem.partition("-")[0] for path in (SITE / "models").glob("*.json")]
    models = arguments.models.split(",") if arguments.models else built_models()
    missing = set(models) - set(listed)
    if missing:
        raise SystemExit(f"build/site has no {', '.join(sorted(missing))}: python3 build.py site")
    skipped = [model for model in listed if asks_for_firmware(model)]
    if arguments.models and set(models) & set(skipped):
        raise SystemExit(f"build/site has no firmware for {', '.join(sorted(set(models) & set(skipped)))}")
    models = [model for model in models if model not in skipped]
    # Those named with --models are all there; without it, every model of the site was meant.
    if skipped and not arguments.models:
        UNTESTED.append(f"{', '.join(sorted(skipped))}, built without firmware")
    there = set(listed) - set(skipped)
    if not models:
        raise SystemExit("no model to test")
    if arguments.shots:
        arguments.shots.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory() as work:
        shutil.copytree(SITE, Path(work) / "under" / "modern (test 7)")
        under, root = serve(Path(work) / "under"), serve(SITE)
        address = f"http://127.0.0.1:{under.server_port}/modern%20(test%207)/"
        async with async_playwright() as playwright:
            for engine in arguments.engines:
                print(f"== {engine}", flush=True)
                await fault_tests(getattr(playwright, engine), address, arguments.faults, there)
                if arguments.faults is not None:
                    continue
                browser = await getattr(playwright, engine).launch()
                for index, model in enumerate(models):
                    other = models[(index + 1) % len(models)] if len(models) > 1 else model
                    try:
                        await model_test(browser, address, model, other, arguments.shots, engine)
                    except Exception as error:
                        check(f"{model}: ran", False, repr(error)[:300])
                if "30b" in models:
                    try:
                        await chrome_test(browser, address, f"http://127.0.0.1:{root.server_port}/", models, arguments.shots, engine)
                    except Exception as error:
                        check("the page around the calculators ran", False, repr(error)[:400])
                elif "30b" not in there:
                    UNTESTED.append("the page around the calculators (needs the 30b)")
                await browser.close()
        under.shutdown()
        root.shutdown()
    print(f"\n{len(FAILURES)} failed" if FAILURES else "\nall passed")
    if UNTESTED:
        print(f"NOT TESTED: {'; '.join(dict.fromkeys(UNTESTED))}")
    raise SystemExit(1 if FAILURES else 77 if UNTESTED else 0)


if __name__ == "__main__":
    asyncio.run(main())
