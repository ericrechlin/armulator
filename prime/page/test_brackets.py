#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-2.0-or-later
"""Check that brackets typed on the computer keyboard, and pasted text, give the result the text means.

    python3 page/test_brackets.py [chromium] [firefox] [--only textbook] [--full] [--shots DIR]

The calculator closes a bracket as soon as it is opened, and with Textbook entry what follows / ^ or √ stays in
the fraction, power or root. Results are compared with the number typed alone, on the calculator's screen.
With --full, before a release, in every place that takes text and not only in three of them.
"""
import argparse
import asyncio
import sys
import tempfile
from pathlib import Path

from playwright.async_api import async_playwright

sys.dont_write_bytecode = True
from test import CAS, ESC, FAILURES, HOME, PAGE, SHIFT, check, red_file, same  # noqa: E402
from test_lastcalc import ENTER, attach, first_run  # noqa: E402
from test_paste import ONE, ZERO, Paster, text_of  # noqa: E402

SIN, RIGHT, LEFT = 21, 8, 7
SYMB, NUM = 1, 11
RESULT = (200, 184, 320, 201)
# Text and the number it means; whole numbers, which look the same in Home and in CAS. In a list, a number
# is a key of the calculator.
TYPED = [("(1+2)*3", 9), ("((1+2)*3)*2", 18), ("(1+1/2)*4", 6), ("(1/2^2)*8", 2), ("(1/(2+3))*10", 2), ("(2^2)*3", 12),
         ("1+2)", 3), (["(1+1/2", RIGHT, "+1)*4"], 10), (["(", SHIFT, 26, "4)*3"], 6), (["(12", "ArrowLeft", "3", "ArrowRight", ")*3"], 396),
         ([SIN, "0)+5"], 5), (["(12+4", ("held", LEFT), "2*", RIGHT, "3)+"], 22)]   # held: to the start of the line
PASTED = [("(1+2)*3", 9), ("(1+1/2)*4", 6), ("4/2+3", 5), ("1+12/3/4", 2), ("√(4)+1", 3), ("√4+1", 3), ("(√4+1)*3", 9),
          ("-2^2+1", -3), ("2^-1*4", 2), ("2^3^2", 512), ("2*(3+4)/7+1", 3), ("1/2^2*8", 2), ("4 / 2 + 3", 5), (" ( 1 + 2 ) * 3 ", 9), ("((1+1/2)*4)*2", 12)]
# Pasted, or typed on the keyboard, into the formulas and cells of apps, one under the other. Then their values in Home.
FORMULAS = [("pasted", "1/2+3", "3.5"), ("pasted", "2^3+1", "9"), ("pasted", "(1/2+3)*2", "7"), ("pasted", "-5", "0-5"), ("pasted", "4 / 2 + 3", "5"),
            ("typed", "(1+2)*3", "9")]
FEW = [2, 3, 4, 5]
APPS = {"Function": (SYMB, "F{}(0)"), "Spreadsheet": (NUM, "A{}"), "Statistics 1Var": (NUM, "D1({})")}
MORE = {"Statistics 2Var": (NUM, "C1({})"), "Lists": (32, "L1({})"), "Matrices": (37, "M1(1,{})")}
# These cannot be read in Home: they must look as when the same is entered with the calculator's own keys.
LOOKS = {"Advanced Graphing": 6, "Solve": 6, "Sequence": 2}
BY_KEYS = [["1/2", RIGHT, "+3"], ["2^3", RIGHT, "+1"], ["(1/2", RIGHT, "+3", RIGHT, "*2"], [27, "5"], ["4/2", RIGHT, "+3"], ["(1+2", RIGHT, "*3"]]
NOTE = ["1/2+3", "2^3 - 1", "-5", "4 / 2 + 3 (a)", "{√4; (b)}"]
NOT_ALGEBRAIC = (3, 10, 22)   # the calculator refuses a ) too many there, and an arrow leaves the bracket and not the fraction
LINES = ["(1+2)*3", "((1+2)*3)*2", "(1/2)*3", "{(1+2)*3,4}", "[1,2]", "1+2)", '("1(2)")*3']


async def session(playwright, browser, modes, shots, full=False):
    async def one(mode):
        with tempfile.TemporaryDirectory() as work:
            file = Path(work) / "prime.html"
            file.write_bytes(PAGE.read_bytes())
            calc = Paster(browser, None)
            calc.context = await getattr(playwright, browser).launch_persistent_context(
                str(Path(work) / "profile"), viewport={"width": 900, "height": 950}, offline=True)
            await attach(calc, file)
            await first_run(calc)

            async def write(parts, delay):
                await calc.page.locator("#face").focus()
                for part in [parts] if isinstance(parts, str) else parts:
                    if isinstance(part, int):
                        await calc.click(part, .4)
                    elif isinstance(part, tuple):
                        await calc.page.mouse.move(*await calc.key_point(part[1]))
                        await calc.page.mouse.down()
                        await asyncio.sleep(3)
                        await calc.page.mouse.up()
                        await asyncio.sleep(.5)
                    elif part.startswith("Arrow"):
                        await calc.page.keyboard.press(part)
                        await asyncio.sleep(.4)
                    else:
                        await calc.page.keyboard.type(part, delay=delay)
                await calc.until("!primeLite.typing?.()", 20)

            async def paste(text):
                await calc.js("() => { document.getElementById('status').textContent = ''; }")
                await calc.js(f"void primeLite.paste({text!r})")
                if not await calc.until("document.getElementById('status').textContent.startsWith('Typed')", 60):
                    check(f"{browser}, {mode}: pasting {text!r} ends within a minute", False, await calc.js("document.getElementById('status').textContent"))

            async def result(enter):
                """The screen with the result; the entry is empty before and after."""
                await calc.keys(ESC, ESC, wait=.4)
                await calc.click(SHIFT, .2)
                await calc.click(ESC, .8)
                await enter
                await asyncio.sleep(.5)
                entry = await calc.screen()
                await calc.click(ENTER, 1)
                return entry, await calc.screen()

            if mode == "apps":
                formulas = FORMULAS if full else [FORMULAS[i] for i in FEW]
                known = {}
                async def value(text):
                    await calc.keys(HOME, ESC, ESC, wait=.5)
                    return (await result(paste(text)))[1]

                async def number(text):
                    if text not in known:
                        known[text] = await value(text)
                    return known[text]
                async def start(app, view):
                    await calc.keys(HOME, ESC, ESC, wait=.5)
                    await paste(f'STARTAPP("{app}")')
                    await calc.click(ENTER, 3)
                    await calc.click(view, 1.5)
                for app, (view, name) in {**APPS, **(MORE if full else {})}.items():
                    if app in ("Lists", "Matrices"):
                        await calc.keys(HOME, SHIFT, view, wait=1.5)
                        await calc.click(ENTER, 2)
                    else:
                        await start(app, view)
                    for how, text, _ in formulas:
                        await (paste(text) if how == "pasted" else write(text, 150))
                        await calc.click(ENTER, 1)
                    if shots:
                        (await calc.screen()).save(shots / f"{browser}-{app.split()[0]}.png")
                    for at, (how, text, meant) in enumerate(formulas, 1):
                        check(f"{browser}, {app}: {how}, {text} is {meant}", same(await value(name.format(at)), await number(meant), RESULT))
                # Not into a list to choose from, nor on top of a message.
                async def refuses(what, words):
                    before = await calc.screen()
                    await calc.js("void primeLite.paste('12')")
                    await asyncio.sleep(2)
                    said = await calc.message()
                    check(f"{browser}: {what} refuses a paste", words in said and same(before, await calc.screen(), (0, 22, 320, 240)), said)
                await calc.keys(HOME, ESC, ESC, wait=.5)
                await paste("1+*2")
                await calc.click(ENTER, 1)
                await refuses("an error message", "Close it first; nothing was typed.")
                await calc.keys(ESC, ESC, ESC, wait=.5)
                await calc.js("void primeLite.paste('1+*2\\n34')")
                await asyncio.sleep(3)
                said = await calc.message()
                check(f"{browser}: a paste of several lines stops at an error", said.startswith("Stopped") and "Close it first" in said, said)
                await calc.keys(ESC, ESC, ESC, wait=.5)
                await paste('STARTAPP("Sequence")')
                await calc.click(ENTER, 3)
                await calc.click(SYMB, 1.5)
                await calc.keys(12, 12, wait=.6)
                # The frame round the third field, Option1: the paste is only tried when the arrows have led there.
                picture = (await calc.screen()).convert("RGB")
                if all(picture.getpixel((x, y)) == (0, 0, 0) for y in (73, 96) for x in range(75, 165)):
                    await refuses("a field with a choice", "A choice is selected on the calculator, not a text field. Nothing was typed.")
                else:
                    check(f"{browser}: the test did not reach the field with a choice", False)
                for app, count in LOOKS.items() if full else ():
                    seen = []
                    for by_keys in (True, False):
                        await start(app, SYMB)
                        await calc.click(SHIFT, .3)
                        await calc.click(ESC, 1.5)      # clears all of it, after a question
                        await calc.click(ENTER, 1.5)
                        for keys, (how, text, _) in list(zip(BY_KEYS, FORMULAS))[:count]:
                            await (write(keys, 150) if by_keys else paste(text) if how == "pasted" else write(text, 150))
                            await calc.click(ENTER, 1)
                        seen.append(await calc.screen())
                        if shots:
                            seen[-1].save(shots / f"{browser}-{app.split()[0]}-{'keys' if by_keys else 'text'}.png")
                    check(f"{browser}, {app}: looks as with the calculator's own keys", same(*seen, (0, 22, 320, 226)))
                for how, text, meant in FORMULAS if full else ():
                    async def in_template():
                        await calc.click(16, 1.2)
                        await calc.click(ENTER, 1)      # the first one, a fraction
                        await (paste(text) if how == "pasted" else write(text, 150))
                        await calc.click(12, .5)
                        await write("1", 150)
                    shown = (await result(in_template()))[1]
                    check(f"{browser}, a template: {how}, {text} is {meant}", same(shown, await number(meant), RESULT))
            elif mode == "note":
                await calc.new_document(ZERO, "AB")
                await paste("\n".join(NOTE) + "\n")
                await write("(1+2)*3 [1] {2}", 150)
                if shots:
                    (await calc.screen()).save(shots / f"{browser}-note.png")
                await calc.leave_and_save()
                text = next((data.decode("utf-16-le", "replace") for name, data in (await calc.disk()).items() if name.lower().endswith(".hpnote")), "")
                got = text.split("\0")[0].replace("\r", "").split("\n")
                check(f"{browser}, note: what is pasted and typed is there as it was", [line.strip("\ufeff") for line in got][:len(NOTE) + 1] == NOTE + ["(1+2)*3 [1] {2}"], repr(got))
            elif mode == "program":
                await calc.new_document(ONE, "AB")
                for delay in (150, 0):
                    for line in LINES:
                        await write(line, delay)
                        await calc.page.keyboard.press("Enter")
                        await asyncio.sleep(.5)
                if shots:
                    (await calc.screen()).save(shots / f"{browser}-program.png")
                await calc.leave_and_save()
                text = next((text_of(data) for name, data in (await calc.disk()).items() if name.lower().endswith("ab.hpprgm")), "")
                got = [line.strip() for line in text[text.find(LINES[0]):].replace("\r", "").split("\n")]
                wanted = [line for _ in range(2) for line in LINES]
                check(f"{browser}, program editor: lines typed slowly and fast are as they were typed", got[:len(wanted)] == wanted, repr(got[:20]))
            else:
                if mode == "algebraic":
                    await calc.click(SHIFT, .3)
                    await calc.click(HOME, 2)
                    for x, y in ((210, 108), (210, 108), (190, 132)):
                        await calc.touch(x, y, 1.5)
                await calc.keys(CAS if mode == "cas" else HOME, wait=1)
                numbers = {}
                for number in sorted({n for _, n in TYPED + PASTED}):
                    _, numbers[number] = await result(write(str(number) if number >= 0 else f"0-{-number}", 150))
                for how, cases in (("typed", TYPED), ("typed fast", TYPED[:6]), ("pasted", PASTED)):
                    for text, number in cases:
                        if mode == "algebraic" and how == "typed" and number in NOT_ALGEBRAIC:
                            continue
                        entry, shown = await result(paste(text) if how == "pasted" else write(text, 0 if how == "typed fast" else 150))
                        ok = same(numbers[number], shown, RESULT)
                        check(f"{browser}, {mode}: {how}, {text} is {number}", ok)
                        if not ok:
                            file = red_file(f"{browser}-{mode}-{how}-{cases.index((text, number))}")
                            entry.save(f"{file}-entry.png")
                            shown.save(f"{file}-result.png")
            check(f"{browser}, {mode}: no page errors", not calc.errors, "; ".join(calc.errors[:3]))
            await calc.context.close()

    room = asyncio.Semaphore(2)

    async def one_of(mode):
        async with room:
            await one(mode)
    for outcome in await asyncio.gather(*[one_of(mode) for mode in modes], return_exceptions=True):
        if isinstance(outcome, BaseException):
            check(f"{browser}: the test runs to its end", False, repr(outcome)[:400])


async def main():
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("browsers", nargs="*", default=["chromium", "firefox"])
    parser.add_argument("--only", action="append", choices=("textbook", "cas", "algebraic", "program", "apps", "note"))
    parser.add_argument("--full", action="store_true", help="every place that takes text")
    parser.add_argument("--shots", type=Path)
    arguments = parser.parse_args()
    if arguments.shots:
        arguments.shots.mkdir(parents=True, exist_ok=True)
    async with async_playwright() as playwright:
        for name in arguments.browsers:
            print(f"== {name}", flush=True)
            await session(playwright, name, arguments.only or ("textbook", "cas", "algebraic", "program", "apps", "note"), arguments.shots, arguments.full)
    if FAILURES:
        print(f"{len(FAILURES)} failed")
        sys.exit(1)
    print("all passed")


if __name__ == "__main__":
    asyncio.run(main())
