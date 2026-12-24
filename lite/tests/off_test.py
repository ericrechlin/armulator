#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-2.0-or-later
"""A calculator that was switched off says so when it is loaded: from the browser's storage, and from a file.

    python3 lite/tests/off_test.py [chromium] [firefox] [--models 10bii,35s]

It uses the web site in build/site/, which must have the models with their firmware. What the page says when the
calculator is switched off must be there after loading as well, and must stay. The 39gII is on again whenever it is
loaded, as off is not in what it saves: then nothing may say that it is off.
"""
import argparse
import asyncio
import re
import sys
import tempfile

from playwright.async_api import async_playwright

import leave_test
from leave_test import MODELS, FAILURES, Leaver, check, constant, prepare, site

FOLDERS = leave_test.FOLDERS | {"39gii": "hp39gii", "prime": "prime"}
LOADED_ON = ("39gii",)
SAID = "document.getElementById('status').textContent"


async def is_off(calc):
    return await calc.js("(h => h.off ? h.off() : !!h.machine().ex.prime_powered_off())(globalThis.primeLite ?? globalThis.lite)")


async def until_off(calc, off, seconds=15):
    for _ in range(seconds * 5):
        if await is_off(calc) == off:
            return True
        await asyncio.sleep(.2)
    return False


def right(model, line, said):
    return "is off" not in said if model in LOADED_ON else line in said


async def says(calc, model, how, line):
    """Longer than a passing message stays (five seconds)."""
    await asyncio.sleep(6)
    off, said = await is_off(calc), await calc.js(SAID)
    wanted = "on, and nothing says" if model in LOADED_ON else "off, and the page says"
    check(f"{model}: {how}: it is {wanted} that it is off", off == (model not in LOADED_ON) and right(model, line, said),
          f"off {off}, said {said!r}")


async def switch_off(calc, model):
    await calc.click(constant(model, "SHIFT_KEY"))
    await asyncio.sleep(1)
    await calc.click(constant(model, "ON_KEY"))


async def off_and_loaded(browser, address, model):
    context = await browser.new_context(viewport={"width": 1100, "height": 850}, accept_downloads=True)
    calc = await Leaver(context, address).open(model)
    await prepare(calc, model)
    on = constant(model, "ON_KEY")
    await switch_off(calc, model)
    check(f"{model}: Shift and ON switch it off", await until_off(calc, True))
    await asyncio.sleep(1)
    line = await calc.js(SAID)
    check(f"{model}: the page says that it is off", re.fullmatch(r"The calculator is off\. Press \S+\.", line), repr(line))
    line = line or "The calculator is off."
    data = await calc.saved_file()
    await calc.stored()
    await calc.page.reload()
    await calc.ready()
    await says(calc, model, "loaded by the browser", line)
    other = await Leaver(context, address).open(model)      # it finds the calculator in use, and must say both
    said = await other.js(SAID)
    check(f"{model}: in a second tab it says that too", right(model, line, said) and "already open in another tab" in said, repr(said))
    await calc.page.close()
    await other.until(f"{SAID}.includes('The other tab was closed')", 20)
    said = await other.js(SAID)
    check(f"{model}: and when that tab goes on with the calculator", right(model, line, said) and "The other tab was closed" in said, repr(said))
    if model not in LOADED_ON:
        await other.click(on)
    check(f"{model}: ON switches it on", await until_off(other, False))
    await asyncio.sleep(1)
    said = await other.js(SAID)
    check(f"{model}: and then the line is gone", "is off" not in said, repr(said))
    with tempfile.NamedTemporaryFile(suffix=".state") as file:
        file.write(data)
        file.flush()
        await other.page.set_input_files("#state-file", file.name)
        await says(other, model, "opened from a file", line)
    check(f"{model}: no errors", not calc.errors + other.errors, str((calc.errors + other.errors)[:3]))
    await context.close()


PHONES = ((360, 640), (390, 844), (640, 360))


async def phones(browser, address, model, engine, shots):
    """The line lies at the bottom left, where On is on many: a tap there, also on the line, switches the calculator on."""
    shift, on = constant(model, "SHIFT_KEY"), constant(model, "ON_KEY")
    for width, height in PHONES:
        context = await browser.new_context(viewport={"width": width, "height": height}, has_touch=True, device_scale_factor=2)
        calc = await Leaver(context, address).open(model)
        await prepare(calc, model)
        for face in ("normal", "Compact") + (("Compact, turned", "turned") if width > height else ()):
            compact, turned = "Compact" in face, "turned" in face
            for button, wanted in (("compact-button", compact), ("rotate", turned)):
                await calc.js(f"(b => {{ if ((b.getAttribute('aria-pressed') === 'true') !== {str(wanted).lower()}) b.click(); }})"
                              f"(document.getElementById('{button}'))")
            await asyncio.sleep(1)
            place = f"{model} {width} x {height} {face}"

            async def spot(code):
                """The key on the screen, and where to tap it: in the middle of what the line covers, if it covers it."""
                return await calc.js("""(code => { const key = %s.keys().find(k => k.code === code), r = face.getBoundingClientRect();
                  const x = r.left + key.x * r.width / face.width, y = r.top + key.y * r.height / face.height;
                  const w = key.w * r.width / face.width, h = key.h * r.height / face.height;
                  const b = document.getElementById("status").getBoundingClientRect();
                  const left = Math.max(x, b.left), right = Math.min(x + w, b.right), top = Math.max(y, b.top), bottom = Math.min(y + h, b.bottom);
                  const covered = right > left && bottom > top ? Math.round(100 * (right - left) * (bottom - top) / (w * h)) : 0;
                  return covered ? [(left + right) / 2, (top + bottom) / 2, covered] : [x + w / 2, y + h / 2, 0]; })(%d)""" % (calc.hooks(), code))

            for code in (shift, on):
                x, y, _ = await spot(code)
                await calc.page.touchscreen.tap(x, y)
                await asyncio.sleep(1)
            check(f"{place}: switched off by touch", await until_off(calc, True))
            await asyncio.sleep(1)
            x, y, covered = await spot(on)
            seen = 0 <= x < width and 0 <= y < height
            if shots:
                await calc.page.screenshot(path=f"{shots}/{engine}-{place.replace(' ', '-').replace(',', '')}.png")
            await calc.page.touchscreen.tap(x, y)
            check(f"{place}: one tap on the key switches it on, {covered}% of it under the line", seen and await until_off(calc, False, 6),
                  f"at {x:.0f}, {y:.0f}")
            if await is_off(calc):
                await calc.page.touchscreen.tap(x, y)
                print(f"      {place}: a second tap: {'on' if await until_off(calc, False, 6) else 'still off'}", flush=True)
            await asyncio.sleep(1)
        check(f"{model} {width} x {height}: no errors", not calc.errors, str(calc.errors[:3]))
        await context.close()


# Notes every frame in which the line and the calculator do not agree, and everything that was said. (In a reset the
# calculator is off for a moment, and the page says that it is resetting.)
WATCH = f"""void (() => {{ window.wrong = []; window.lines = new Set(); let now = 0;
  const look = () => {{ const off = !!primeLite.machine().ex.prime_powered_off(), said = {SAID};
    lines.add(said); now = said.includes("is off") === off || said.startsWith("Resetting") ? 0 : now + 1; if (now > 2) wrong.push([off, said]);
    requestAnimationFrame(look); }}; look(); }})()"""
# The calculator's own time, half a second a step, until it is off or 20 minutes are over; the page runs in between.
# The computer's clock goes along: the page sets the calculator by it, and a clock set back keeps the calculator awake.
LEFT_ALONE = """(async () => { const { ex } = primeLite.machine(), from = ex.prime_clock_ms();
  const Clock = Date, began = Clock.now();
  let now = began;
  window.Date = class extends Clock { constructor(...given) { given.length ? super(...given) : super(now); } static now() { return now; } };
  while (!ex.prime_powered_off() && ex.prime_clock_ms() - from < 1200000n) {
    const until = ex.prime_clock_ms() + 500n;
    while (!ex.prime_powered_off() && ex.prime_clock_ms() < until) ex.prime_run_fast(200000);
    now = began + Number(ex.prime_clock_ms() - from);
    await new Promise(requestAnimationFrame);
  }
  const stopped = Clock.now();
  window.Date = class extends Clock { constructor(...given) { given.length ? super(...given) : super(now + Clock.now() - stopped); }
    static now() { return now + Clock.now() - stopped; } };
  return Number(ex.prime_clock_ms() - from) / 60000; })()"""


async def prime_by_itself(browser, address, engine, shots):
    """Off after some minutes without a key; on every face; and Reset, which switches it off for a moment, is silent."""
    line = "The calculator is off. Press On."
    context = await browser.new_context(viewport={"width": 1100, "height": 850})
    calc = await Leaver(context, address).open("prime")
    await prepare(calc, "prime")
    await calc.js(WATCH)
    minutes = await calc.js(LEFT_ALONE)
    await asyncio.sleep(6)
    check("prime: left alone it switches itself off, and says so", await is_off(calc) and await calc.js(SAID) == line,
          f"{minutes:.1f} minutes, {await calc.js(SAID)!r}")
    print(f"      prime: off after {minutes:.1f} minutes", flush=True)
    for face, button in (("portrait", None), ("compact", "#compact-button"), ("landscape compact", "#rotate"), ("landscape", "#compact-button")):
        if button:
            await calc.page.click(button)
            await asyncio.sleep(1)
        place = await calc.js("(r => r.width > 0 && r.left >= 0 && r.top >= 0 && r.right <= innerWidth && r.bottom <= innerHeight)"
                              "(document.getElementById('status').getBoundingClientRect())")
        check(f"prime: {face}: the line is there, whole", place and await calc.js(SAID) == line)
        if shots:
            await calc.page.screenshot(path=f"{shots}/{engine}-prime-off-{face.replace(' ', '-')}.png")
    await calc.click(constant("prime", "ON_KEY"))
    check("prime: On brings it back", await until_off(calc, False))
    await asyncio.sleep(2)
    await calc.js("lines.clear()")
    await calc.page.click("#reset-button")
    await calc.page.click("#restart")
    await calc.until("primeLite.booting()", 30)
    await calc.ready()
    said = await calc.js("[...lines]")
    check("prime: Reset does not say that it is off", not any("is off" in text for text in said) and len(said) > 1, str(said))
    wrong = await calc.js("wrong")
    check("prime: the line is there when it is off and at no other time", not wrong, f"{len(wrong)} frames: {wrong[:4]}")
    check("prime: no errors there", not calc.errors, str(calc.errors[:3]))
    await context.close()


async def main():
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("engines", nargs="*", default=["chromium", "firefox"])
    parser.add_argument("--models", default=",".join(MODELS))
    parser.add_argument("--shots", help="a folder for pictures")
    arguments = parser.parse_args()
    models = arguments.models.split(",")

    async def one(browser, address, model, engine):
        try:
            await off_and_loaded(browser, address, model)
            await phones(browser, address, model, engine, arguments.shots)
            if model == "prime":
                await prime_by_itself(browser, address, engine, arguments.shots)
        except Exception as error:
            check(f"{model}: ran to its end", False, repr(error)[:400])

    leave_test.FOLDERS.update(FOLDERS)
    with site(*models) as address:
        async with async_playwright() as playwright:
            for engine in arguments.engines:
                print(f"== {engine}", flush=True)
                browser = await getattr(playwright, engine).launch()
                for at in range(0, len(models), 3):
                    await asyncio.gather(*[one(browser, address, model, engine) for model in models[at:at + 3]])
                await browser.close()
    print(f"\n{len(FAILURES)} failed" if FAILURES else "\nall passed")
    sys.exit(bool(FAILURES))


if __name__ == "__main__":
    asyncio.run(main())
