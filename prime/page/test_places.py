#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-2.0-or-later
"""Check where the page takes a paste and where it does not.

    python3 page/test_places.py [chromium] [firefox] [--shots DIR]

In a list or a menu of the calculator a paste is refused before the first key: a line break in it would open what is
selected there, and the rest would be typed into that. Everywhere else a paste types what the calculator's own keys do.
"""
import argparse
import asyncio
import sys
import tempfile
from pathlib import Path

from playwright.async_api import async_playwright

sys.dont_write_bytecode = True
from test import BODY, ESC, FAILURES, HOME, PAGE, SHIFT, check, count, same  # noqa: E402
from test_files import PROGRAM, Files2, send_all, upload, utf16  # noqa: E402
from test_lastcalc import ENTER, attach, first_run  # noqa: E402

UP, DOWN, RIGHT, ONE, TWO = 2, 12, 8, 42, 43
SOFT = {f"soft {i + 1}": (26 + 53 * i, 230) for i in range(6)}
A_LIST = "The calculator shows a list, not a text field. Nothing was typed."
A_MENU = "The calculator shows a message or a menu. Close it first; nothing was typed."
A_CHOICE = "A choice is selected on the calculator, not a text field. Nothing was typed."
CATALOG, NOTES, MEMORY = [SHIFT, ONE], [SHIFT, 47], [SHIFT, 15]
SYMB, PLOT, VIEW, NUM, CAS, ALPHA = 1, 6, 9, 11, 10, 36

REFUSED = {
    "Program Catalog": (CATALOG, A_LIST), "its More menu": ([*CATALOG, "soft 3"], A_LIST),
    "Note Catalog, empty": (NOTES, A_LIST), "Application Library": ([0], A_LIST), "its Sort menu": ([0, "soft 3"], A_LIST),
    "Program Catalog, Shift on": ([*CATALOG, SHIFT], A_LIST), "Program Catalog, Alpha on": ([*CATALOG, ALPHA], A_LIST),
    "Program Catalog, Alpha locked": ([*CATALOG, ALPHA, ALPHA], A_LIST), "Program Catalog, Shift Alpha": ([*CATALOG, SHIFT, ALPHA], A_LIST),
    "Program Catalog, Alpha locked and Shift": ([*CATALOG, ALPHA, ALPHA, SHIFT], A_LIST), "Lists, Shift on": ([SHIFT, 32, SHIFT], A_LIST),
    "Program Catalog from CAS": ([CAS, *CATALOG], A_LIST), "Application Library from CAS": ([CAS, 0], A_LIST),
    "Lists": ([SHIFT, 32], A_LIST), "Matrices": ([SHIFT, 37], A_LIST), "Memory Manager": (MEMORY, A_LIST),
    "its programs": ([*MEMORY, DOWN, "soft 6"], A_LIST), "its variables": ([*MEMORY, *[DOWN] * 7, "soft 6"], A_LIST),
    "its backups": ([*MEMORY, *[DOWN] * 8, "soft 6"], A_LIST),
    "Toolbox": ([15], A_MENU), "Toolbox, Catlg": ([15, "soft 5"], A_MENU), "Vars": ([14], A_MENU), "Vars, App": ([14, "soft 3"], A_MENU),
    "Menu": ([13], A_MENU), "Units": ([SHIFT, 16], A_MENU), "View": ([VIEW], A_MENU),
    "Home Settings": ([SHIFT, HOME], A_CHOICE), "CAS Settings": ([SHIFT, 10], A_CHOICE), "Symbolic Setup": ([SHIFT, SYMB], A_CHOICE),
}
TAKEN = {
    "Home": [], "Home, an entry begun": [44, 50], "Home, history selected": [SHIFT, ESC, 44, ENTER, UP], "CAS": [10],
    "Home Settings, a number": [SHIFT, HOME, *[DOWN] * 4, RIGHT], "a new program's name": [*CATALOG, "soft 2"],
    "Home Settings, Calculator Name": [SHIFT, HOME, "soft 4", DOWN],
    "the program editor": [*CATALOG, ENTER], "a new note's name": [*NOTES, "soft 2"],
    "a list's cell": [SHIFT, 32, ENTER], "a matrix's cell": [SHIFT, 37, ENTER],
    "Symbolic view": [SYMB], "Plot view": [PLOT], "Numeric view": [NUM], "Plot Setup": [SHIFT, PLOT], "Num Setup": [SHIFT, NUM],
    "Spreadsheet": ['STARTAPP("Spreadsheet")', NUM], "Statistics 1Var": ['STARTAPP("Statistics 1Var")', NUM],
    "Inference": ['STARTAPP("Inference")', NUM], "Solve": ['STARTAPP("Solve")', SYMB], "Finance": ['STARTAPP("Finance")', NUM],
    "Linear Solver": ['STARTAPP("Linear Solver")', NUM], "Triangle Solver": ['STARTAPP("Triangle Solver")', NUM],
    "Geometry": ['STARTAPP("Geometry")', SYMB], "Graph 3D": ['STARTAPP("Graph 3D")', SYMB], "an input form": ["INPUT(A)"],
}
# For two seconds no key is on its way and the program does not rest, as it would once it had ended.
STILL_ASKING = """(async () => { const { ex } = primeLite.machine(), idle = ex.prime_idle_steps(), began = ex.prime_clock_ms();
  for (let i = 0; i < 20; i++) { if (ex.prime_queued_input()) return false; await new Promise(done => setTimeout(done, 100)); }
  return ex.prime_clock_ms() > began && ex.prime_idle_steps() === idle; })()"""
THE_TIME = (75, 152, 140, 175)   # hours and minutes in Home Settings, page 2
# Writes the key it gets, green if it is the 1 (key 42), red if it is any other.
KEYS = """EXPORT AKEYS()
BEGIN
  LOCAL k, n := 0;
  RECT_P();
  REPEAT
    k := GETKEY;
    IF k > 0 THEN n := n + 1; TEXTOUT_P("KEY " + k, 20, 10 + n * 18, 0, IFTE(k == 42, RGB(0, 160, 0), RGB(255, 0, 0))); END;
  UNTIL k == 4 OR n > 9;
END;
"""
WAITS = """EXPORT BKEYS()
BEGIN
  RETURN WAIT(0);
END;
"""


def one_right_key(screen):
    """The program has written one key, the right one: a green line, nothing red, and no second line."""
    green, red = (lambda p: p[1] > p[0] + 80), (lambda p: p[0] > p[1] + 80)
    body, below = screen.convert("RGB").crop(BODY), screen.convert("RGB").crop((0, 48, 320, 218))
    return count(body, green) > 20 and not count(body, red) and not count(below, lambda p: p != (255, 255, 255))


async def session(playwright, name, shots):
    async def part(which):
        with tempfile.TemporaryDirectory() as work:
            file = Path(work) / "prime.html"
            file.write_bytes(PAGE.read_bytes())
            calc = Files2(name, None)
            calc.context = await getattr(playwright, name).launch_persistent_context(
                str(Path(work) / "profile"), viewport={"width": 900, "height": 950}, offline=True)
            await attach(calc, file)
            await first_run(calc)

            async def paste(text):
                await calc.js("() => { document.getElementById('status').textContent = ''; }")
                await calc.js(f"primeLite.paste({text!r})")
                return await calc.message()

            async def go(steps):
                await calc.keys(ESC, ESC, HOME, ESC, ESC, wait=.5)
                for step in steps:
                    if step in SOFT:
                        await calc.touch(*SOFT[step], .8)
                    elif isinstance(step, str):
                        await paste(step)
                        await calc.keys(ENTER, wait=2)
                    else:
                        await calc.keys(step, wait=.3)
                await asyncio.sleep(.8)

            async def refused(what, words):
                before = await calc.screen()
                said = await paste("12\n34\n56")
                await asyncio.sleep(.5)
                after = await calc.screen()
                if shots:
                    after.save(shots / f"{name}-{what}.png")
                check(f"{name}: {what}: a paste is refused, and nothing is typed or opened", said == words and same(before, after, BODY), said)

            async def looks(wanted, without=None):
                """The screen is as wanted, apart from the part `without`; the cursor blinks, so for two seconds."""
                def seen(screen):
                    screen = screen.copy()
                    if without:
                        screen.paste(0, without)
                    return screen

                for _ in range(10):
                    if same(seen(wanted), seen(await calc.screen()), BODY):
                        return True
                    await asyncio.sleep(.2)
                return False

            if which == "refused":
                await send_all(calc, upload("HELLO.hpprgm", utf16(PROGRAM)))
                for what, (steps, words) in REFUSED.items():
                    await go(steps)
                    await refused(what, words)
                await go([*NOTES, "soft 2"])
                await paste("N1")
                await calc.keys(ENTER, ENTER, wait=1)
                before = await calc.screen()
                await calc.keys(ONE, TWO, wait=.6)
                by_keys = await calc.screen()
                await calc.keys(19, 19, wait=.6)
                said = await paste("12")
                check(f"{name}: a note's text takes a paste", said == "Typed 2 characters." and await looks(by_keys) and not same(before, by_keys, BODY), said)
                await go(NOTES)
                await refused("Note Catalog with a note", A_LIST)
                for view, what in ((-7, "Program Catalog"), (-4, "Application Library"), (-6, "Lists")):
                    await go([f"STARTVIEW({view})"])
                    opened = await calc.screen()
                    await go([])
                    said = await paste(f"STARTVIEW({view})\n34\n56")
                    check(f"{name}: a paste stops when a line of it opens the {what}", said.startswith("Stopped after") and
                          said.endswith("The calculator shows a list, not a text field.") and same(opened, await calc.screen(), BODY), said)
                # The dark theme.
                await go([])
                light = await calc.screen()
                await go(["Theme:={2,5}"])
                await go([])
                dark = await calc.screen()
                bright, dim = (sum(shades) / len(shades) for shades in (picture.convert("L").crop((0, 20, 300, 100)).tobytes() for picture in (light, dark)))
                check(f"{name}: the theme is dark", bright > 150 and dim < 80, f"{bright:.0f} {dim:.0f}")
                for what, steps in (("Program Catalog", CATALOG), ("Program Catalog, Shift on", [*CATALOG, SHIFT]), ("Lists", [SHIFT, 32])):
                    await go(steps)
                    await refused(f"dark theme, {what}", A_LIST)
                await go([])
                said = await paste("7*6")
                check(f"{name}: dark theme, Home takes a paste", said == "Typed 3 characters.", said)
                await go(["Theme:={1,5}"])
                # The calculator that is stored, and one from a file.
                await go(CATALOG)
                await calc.saved()
                await calc.page.reload()
                await calc.ready()
                await refused("Program Catalog of the calculator stored in the browser", A_LIST)
                await calc.page.locator("#settings-link").click()
                async with calc.page.expect_download() as waiting:
                    await calc.page.locator("#state-save").click()
                state = Path(await (await waiting.value).path()).read_bytes()
                await calc.close_dialogs()
                await go([])
                await calc.page.locator("#settings-link").click()
                await calc.page.locator("#state-file").set_input_files({"name": "x.primestate", "mimeType": "application/octet-stream", "buffer": state})
                await asyncio.sleep(3)
                await refused("Program Catalog of a calculator from a file", A_LIST)
                await go([])
                said = await paste("7*6")
                check(f"{name}: and its Home takes a paste", said == "Typed 3 characters.", said)
            else:
                for what, steps in TAKEN.items():
                    await go(steps)
                    before = await calc.screen()
                    await calc.keys(ONE, TWO, wait=.6)
                    by_keys = await calc.screen()
                    if what == "the program editor":   # what the keys typed stays there
                        await calc.keys(19, 19, wait=.6)
                    else:
                        await go(steps)
                    said = await paste("12")
                    # This page shows the time, which can change between the two pictures.
                    good = await looks(by_keys, THE_TIME if what == "Home Settings, Calculator Name" else None)
                    if shots:
                        (await calc.screen()).save(shots / f"{name}-{what}.png")
                    check(f"{name}: {what}: a paste types what the keys do", said == "Typed 2 characters." and good and not same(before, by_keys, BODY), said)
                # A program that reads the keys itself, started from the catalog: its keys are not the catalog's.
                for what, source in (("that has cleared the screen", KEYS), ("under the hourglass", WAITS)):
                    program = source.split()[1][:5]
                    await send_all(calc, upload(f"{program}.hpprgm", utf16(source.replace("\n", "\r\n"))))
                    await go(CATALOG)
                    for _ in range(5):   # to a program: only one has Run as its last soft key
                        listed = await calc.screen()
                        if max(listed.convert("L").crop((272, 229, 312, 238)).tobytes()) > 180:
                            break
                        await calc.keys(DOWN, wait=.6)
                    await calc.touch(*SOFT["soft 6"], 1.5)
                    before = await calc.screen()
                    # HP's GETKEY looks whether a key waits and, if none does, throws away all that waits. A key that comes
                    # between the two is lost: about 1 key in 43 is lost (15 of 640 measured on our page), taken out by HP's own
                    # code. So in this one row the key is sent up to three times: all three are lost about once in 78,000 runs,
                    # if the tries are independent, unless something else is wrong.
                    # Lost is only a key that is nowhere on its way any more while the program still asks for one; a wrong or
                    # a second key fails at once.
                    tries = 3 if source == KEYS else 1
                    for attempt in range(1, tries + 1):
                        said = await paste("1")
                        await asyncio.sleep(.8)
                        after = await calc.screen()
                        if tries == 1 or said != "Typed 1 characters." or not same(before, after, BODY):
                            break
                        asking = await calc.js(STILL_ASKING)
                        after = await calc.screen()
                        if not asking or not same(before, after, BODY):
                            break
                        print(f"      {name}: a program {what}: try {attempt} of 3, the key was lost", flush=True)
                    if shots:
                        for when, picture in (("listed", listed), ("started", before), ("pasted", after)):
                            picture.save(shots / f"{name}-{program}-{when}.png")
                    check(f"{name}: a program {what} that reads the keys gets them", said == "Typed 1 characters." and not same(before, after, BODY)
                          and (tries == 1 or one_right_key(after)), said if tries == 1 else f"{said} Try {attempt} of 3.")
                    await calc.keys(ESC, ESC, wait=.5)
                    # Deleted, so that the next one is the only program.
                    await go(CATALOG)
                    for _ in range(5):
                        if max((await calc.screen()).convert("L").crop((272, 229, 312, 238)).tobytes()) > 180:
                            break
                        await calc.keys(DOWN, wait=.6)
                    await calc.keys(19, wait=.8)
                    await calc.keys(ENTER, wait=.8)
            check(f"{name}: no page errors ({which})", not calc.errors, "; ".join(calc.errors[:3]))
            await calc.context.close()

    await asyncio.gather(part("refused"), part("taken"))


async def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("browsers", nargs="*", default=["chromium", "firefox"])
    parser.add_argument("--shots", type=Path)
    arguments = parser.parse_args()
    if arguments.shots:
        arguments.shots.mkdir(parents=True, exist_ok=True)
    async with async_playwright() as playwright:
        for name in arguments.browsers:
            await session(playwright, name, arguments.shots)
    print("all passed" if not FAILURES else f"FAILED: {FAILURES}")
    sys.exit(1 if FAILURES else 0)


if __name__ == "__main__":
    asyncio.run(main())
