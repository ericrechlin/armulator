#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-2.0-or-later
"""The page is left in the very moment a key is let go: no key stays down, and the next keys work.

    python3 lite/tests/leave_test.py [chromium] [firefox] [--models 10bii,35s]

It uses the web site in build/site/, which must have the models with their firmware. The page is loaded again from
within the event that lets the key go, so the release is still waiting to reach the firmware, and is dropped. The
10bII+, 35s and 33s save their key matrix: it is read from the saved state, after every key of the calculator. The 30b
and 20b save only what their backup battery keeps: a number being typed is not in that, but the next keys must work.
"""
import argparse
import asyncio
import re
import sys
import tempfile
from pathlib import Path

from playwright.async_api import async_playwright

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "site/tests"))
from served import site  # noqa: E402
from site_test import FAILURES, MODELS, Calculator, built_models, check, prime, graphing39, english17, learn_five, shows  # noqa: E402

FOLDERS = {"10bii": "hp10bii", "35s": "hp35s", "33s": "hp33s", "30b": "hp30b", "20b": "hp30b", "17b": "hp17b",
           "300s": "hp300s", "300splus": "hp300s"}
MATRIX = {"10bii": (-105, -64), "35s": (67, 67 + 55), "33s": (67, 67 + 65)}   # where a saved state has the keys, one byte each
SIDE_BY_SIDE = 4
# 123 is typed, the page left with the 3; then the rest, which makes 5. Without the 3 it makes -106, and MISSING then 5.
REST = {"35s": ("Enter", "1", "1", "8", "-"), "33s": ("-", "1", "1", "8", "Enter"), "10bii": ("-", "1", "1", "8", "="),
        "39gii": ("-", "1", "1", "8", "Enter"), "prime": ("-", "1", "1", "8", "Enter"), "17b": ("-", "1", "1", "8", "=")}
MISSING = {"35s": ("1", "1", "1", "+"), "10bii": ("+", "1", "1", "1", "=")}
MISSING |= dict.fromkeys(("33s", "39gii", "prime"), ("+", "1", "1", "1", "Enter"))
MISSING["17b"] = MISSING["10bii"]
for model in ("300s", "300splus"):
    REST[model], MISSING[model] = REST["10bii"], MISSING["10bii"]


def constant(model, name):
    text = (ROOT / FOLDERS[model] / "page/keys.js").read_text(encoding="utf-8")
    found = re.search(rf"(?:const |, ){name} = (\w+)[;,]", text)[1]
    return int(found) if found.isdigit() else constant(model, found)


def off_key(model):
    # SHIFT AC switches off the 300s models. ON wakes them.
    return constant(model, "AC_KEY" if model in ("300s", "300splus") else "ON_KEY")


class Leaver(Calculator):
    async def leaving(self, event, action, then="location.reload()"):
        """Do `action`; the page does `then` from within the event that lets the key go."""
        await self.js(f"void (window.before = true, addEventListener('{event}', () => {{ {then}; }}, {{ once: true }}))")
        await action()

    async def back(self):
        if not await self.until("window.before === undefined", 40):
            raise RuntimeError("the page was not loaded again")
        await self.ready()

    async def leave_with(self, code):
        """The key under the mouse, and gone."""
        await self.leaving("pointerup", lambda: self.click(code))
        await self.back()

    async def click(self, code):
        # A shorter message after a tab closes can resize the face. Read the key
        # and the canvas it belongs to in the same frame, after layout.
        x, y = await self.js("""(async code => {
            await new Promise(requestAnimationFrame);
            await new Promise(requestAnimationFrame);
            const k = %s.keys().find(key => key.code === code), box = face.getBoundingClientRect();
            return [box.x + (k.x + k.w / 2) * box.width / face.width, box.y + (k.y + k.h / 2) * box.height / face.height];
        })(%d)""" % (self.hooks(), code))
        await self.page.mouse.click(x, y, delay=40)

    async def last_key(self, name):
        """Held long enough for the firmware to have read it, however busy the machine."""
        await self.page.keyboard.press(name, delay=300)

    async def last_digit(self, model, right):
        """After 12, and a 3 as the page was left: "there", "missing", or None for anything else."""
        await self.keys(*REST[model])
        if await shows(self, right, 5):
            return "there"
        await self.keys(*MISSING[model])
        return "missing" if await shows(self, right, 5) else None

    async def saved_file(self, action=None):
        async with self.page.expect_download() as coming:
            await (action or (lambda: self.js("document.getElementById('state-save').click()")))()
        self.file_name = (await coming.value).suggested_filename
        return Path(await (await coming.value).path()).read_bytes()

    async def down(self, model, data=None):
        """The keys that are down in the matrix, by place."""
        data = data or await self.saved_file()
        state = data[data.index(b"\n", data.index(b"\n") + 1) + 1:]
        return [place for place, value in enumerate(state[slice(*MATRIX[model])]) if value]


# The 30b's and 20b's page does not give its core to the tests: it is caught as it is made.
KEEP_CORE = """for (const name of ["instantiate", "instantiateStreaming"]) {
  const real = WebAssembly[name];
  WebAssembly[name] = async (...given) => {
    const made = await real.apply(WebAssembly, given);
    window.core = (made.instance ?? made).exports ?? window.core;
    return made;
  };
}
WebAssembly.Instance = new Proxy(WebAssembly.Instance, { construct(real, given) {
  const made = new real(...given);
  window.core = made.exports;
  return made;
} });"""
# Whether the firmware itself writes on the glass; the page may show a display that it has kept.
WRITES = "!lite.off() && new Uint32Array(core.memory.buffer, core.core30b_display(), 28).subarray(1).some(word => word)"


async def new(browser, address, model):
    context = await browser.new_context(viewport={"width": 1100, "height": 850}, accept_downloads=True)
    if model in ("30b", "20b"):
        await context.add_init_script(KEEP_CORE)
    return await Leaver(context, address).open(model)


async def every_key(browser, address, model):
    calc = await new(browser, address, model)
    codes = [key["code"] for key in await calc.js("lite.keys()")]
    await calc.context.close()
    stuck = []

    async def some(codes):
        calc = await new(browser, address, model)
        for code in codes:
            await calc.leave_with(code)
            if found := await calc.down(model):
                stuck.append((code, found))
        await calc.context.close()
    await asyncio.gather(*[some(codes[n::SIDE_BY_SIDE]) for n in range(SIDE_BY_SIDE)])
    check(f"{model}: after each of the {len(codes)} keys no key is down", not stuck, f"{len(stuck)} are: {sorted(stuck)[:6]}")


async def prepare(calc, model):
    """Past the first questions; what 5 looks like, where that has to be seen."""
    if model == "prime":
        await prime(calc)
    elif model == "39gii":
        await graphing39(calc)
    elif model == "17b":
        await english17(calc)
    elif model in ("300s", "300splus"):
        await learn_five(calc)
    elif model == "10bii":
        await calc.keys("5", "=")
        calc.five = await calc.js("lite.display().cells")
    await calc.page.locator("#face").focus()


async def typed_digits(browser, address, model):
    calc = await new(browser, address, model)
    right = MODELS[model][1]
    await prepare(calc, model)
    if model in REST:
        await calc.keys("1", "2")
        await calc.stored()     # only the last key is to be too late
        await calc.leaving("keyup", lambda: calc.last_key("3"))
        await calc.back()
        found = await calc.last_digit(model, right)
        check(f"{model}: the digit typed last is there once or not at all, and the next keys work", found is not None)
        print(f"      {model}: the digit typed last: {found}", flush=True)
    else:
        await calc.leaving("keyup", lambda: calc.last_key("3"))
        await calc.back()
        await calc.keys("Escape", "2", "+", "3", "=")
        check(f"{model}: after a digit typed just before, the next keys work", await shows(calc, right))
    check(f"{model}: no errors", not calc.errors, str(calc.errors[:3]))
    await calc.context.close()


async def a_repeating_key(browser, address, model):
    """Backspace would go on for as long as the firmware takes it for held."""
    calc = await new(browser, address, model)
    await prepare(calc, model)
    await calc.keys("8", "Enter")
    await calc.keys("5", "7")
    await calc.stored()
    await calc.leaving("keyup", lambda: calc.page.keyboard.press("Backspace", delay=60))
    await calc.back()
    await asyncio.sleep(3)
    await calc.keys("Enter")
    found = "one digit taken back" if await shows(calc, MODELS[model][1], 5) else None
    if not found:       # 57 is there: too late, nothing taken back
        await calc.keys("-", "5", "2", "Enter")
        found = "nothing taken back" if await shows(calc, MODELS[model][1], 5) else None
    check(f"{model}: Backspace pressed just before takes back one digit or none, not more", found is not None)
    print(f"      {model}: Backspace: {found}", flush=True)
    await calc.context.close()


async def report(calc):
    """What the 30b's or 20b's memory holds: the mode, the last result, the registers."""
    return await calc.js("""(() => { const at = core.core30b_memory();
      return new TextDecoder().decode(new Uint8Array(core.memory.buffer, at, core.core30b_memory_len())); })()""")


async def press(calc, *codes):
    for code in codes:
        await calc.click(code)
        await asyncio.sleep(.4)


async def still_on(calc, model, before):
    """It came back on, as the ON that was to switch it off came too late: it must be what it shows, with nothing lost."""
    await calc.click(constant(model, "SHIFT_KEY"))
    await asyncio.sleep(1.5)
    check(f"{model}: it shows that it is on, and the next key does not make it dark", not await calc.js("lite.off()"))
    # what the firmware writes, not the display that the page has kept
    check(f"{model}: and the firmware writes on the glass", await calc.js(WRITES))
    now = await report(calc)
    check(f"{model}: and memory and mode are kept", now == before, f"{before!r} -> {now!r}")
    await calc.click(constant(model, "ON_KEY"))     # off, if the shift was not saved; else it only clears
    await asyncio.sleep(2)


async def stored_number(calc, model):
    await press(calc, 11, 31)    # RCL 1
    await asyncio.sleep(1)
    shown = (await calc.js("lite.display()") or {}).get("number")
    check(f"{model}: and the number stored, with its four decimals", shown == "42.0000", str(shown))


async def the_on_key(browser, address, model):
    """Leave the page on the last key of a power operation."""
    calc = await new(browser, address, model)
    await prepare(calc, model)
    shift, on = constant(model, "SHIFT_KEY"), constant(model, "ON_KEY")
    financial = model in ("30b", "20b")
    if financial:      # 42 in register 1; Mode: four decimals, and five items down Algebraic
        await press(calc, 25, 32, shift, 11, 31, shift, 13, 25, 12, *[24, 12] * 5, on, on)
        await asyncio.sleep(1)
        check(f"{model}: Algebraic is set", "Algebraic" in await report(calc))
        await stored_number(calc, model)
    for name, off in (("on a calculator that is on", False), ("to switch it off", True), ("to wake it", False)):
        before = await report(calc) if financial else None
        if off:
            await calc.click(shift)
            await asyncio.sleep(1)
        last = off_key(model) if off else on
        await calc.leave_with(last)
        await asyncio.sleep(2)
        if model in MATRIX:
            found = await calc.down(model)
            check(f"{model}: key {last} {name}: no key is down after loading", not found, str(found))
        # The last press itself may have come too late to be read: then it does the same when it is pressed again.
        done = await calc.js("lite.off()") == off
        print(f"      {model}: key {last} {name}: {'done' if done else 'too late, once more'}", flush=True)
        if off and not done and financial:
            await still_on(calc, model, before)
        for _ in range(1 if financial else 3):
            if await calc.js("lite.off()") == off:
                break
            if off:
                await calc.click(shift)
                await asyncio.sleep(1)
            await calc.click(last)
            await asyncio.sleep(3)
        check(f"{model}: key {last} {name}: it can be {'off' if off else 'on'}", await calc.js("lite.off()") == off)
    if financial:
        await press(calc, on)
        await stored_number(calc, model)
        await press(calc, shift, 13, 32, 12, on)      # two decimals again
    await calc.keys("Escape", *(("2", "Enter", "3", "+") if model == "35s" else ("2", "+", "3", "Enter" if model == "33s" else "=")))
    check(f"{model}: ON as the last key: the calculator goes on", await shows(calc, MODELS[model][1]))
    await calc.context.close()


async def a_file(browser, address, model):
    """Saved to a file while the release is waiting, and opened."""
    calc = await new(browser, address, model)
    await prepare(calc, model)
    await calc.keys("1", "2")
    data = await calc.saved_file(lambda: calc.leaving("keyup", lambda: calc.last_key("3"), "document.getElementById('state-save').click()"))
    check(f"{model}: the file has a name", "undefined" not in calc.file_name, calc.file_name)
    check(f"{model}: a state can be saved to a file while a key is down", len(await calc.down(model, data)) > 0)
    await asyncio.sleep(1)
    await calc.keys("Escape")
    with tempfile.NamedTemporaryFile(suffix=".state") as file:
        file.write(data)
        file.flush()
        await calc.page.set_input_files("#state-file", file.name)
        await asyncio.sleep(3)
    check(f"{model}: opened from the file, no key is down", not await calc.down(model), str(await calc.down(model)))
    await calc.keys(*REST[model])
    check(f"{model}: and its digits are there", await shows(calc, MODELS[model][1]))
    await calc.context.close()


# Digits and Backspaces; whenever a frame ends with the glass lit and empty, the calculator is saved.
SAVED_WHILE_EMPTY = """async () => {
  const saved = [], make = URL.createObjectURL, wait = ms => new Promise(done => setTimeout(done, ms));
  URL.createObjectURL = blob => { saved.push(blob); return make.call(URL, blob); };
  const words = () => new Uint32Array(core.memory.buffer, core.core30b_display(), 31);
  for (let n = 0; n < 160 && saved.length < 5; n++) {
    const before = saved.length;
    lite.press(n % 2 ? BACKSPACE : 26);
    for (const end = performance.now() + 350; performance.now() < end; await new Promise(requestAnimationFrame))
      if (saved.length === before && words()[0] && words().subarray(1).every(word => !word)) {
        document.getElementById("state-save").click();
        await wait(50);
      }
  }
  URL.createObjectURL = make;
  return Promise.all(saved.map(async blob => JSON.parse((await blob.text()).split("\\n")[1]).screen?.slice(1).some(word => word) ?? null));
}"""


async def an_empty_glass(browser, address, model):
    """Saved in the moment after a key when the glass is lit and not written yet: it does not come back empty."""
    calc = await new(browser, address, model)
    await calc.keys("1", "2", "3")
    found = await calc.js(SAVED_WHILE_EMPTY.replace("BACKSPACE", str(constant(model, "BACKSPACE_KEY"))))
    print(f"      {model}: saved {len(found)} times while the glass was empty", flush=True)
    check(f"{model}: saved while the glass is empty for a moment, something is on it", bool(found) and all(found), str(found))
    await calc.context.close()


async def main():
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("engines", nargs="*", default=["chromium", "firefox"])
    parser.add_argument("--models", default=",".join(built_models()))
    arguments = parser.parse_args()
    models = arguments.models.split(",")
    with site(*models) as address:
        async with async_playwright() as playwright:
            for engine in arguments.engines:
                print(f"== {engine}", flush=True)
                browser = await getattr(playwright, engine).launch()
                for model in models:
                    tests = [typed_digits]
                    if model in MATRIX:
                        tests += [a_file, every_key]
                    if model == "30b":
                        tests.append(an_empty_glass)
                    tests.append(the_on_key if model in FOLDERS else a_repeating_key)
                    for test in tests:
                        try:
                            await test(browser, address, model)
                        except Exception as error:
                            check(f"{model}: {test.__name__} ran", False, repr(error)[:400])
                await browser.close()
    print(f"\n{len(FAILURES)} failed" if FAILURES else "\nall passed")
    sys.exit(bool(FAILURES))


if __name__ == "__main__":
    asyncio.run(main())
