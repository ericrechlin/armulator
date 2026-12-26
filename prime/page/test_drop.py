#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-2.0-or-later
"""Check dropping files on the page: on the open Load files dialog, and never opened by the browser.

    python3 page/test_drop.py [chromium] [firefox] [--shots DIR]

Chromium also gets drags of real files from disk, as from a file manager (through the
browser's own input protocol); Firefox gets the same events with files made in the page.
"""
import argparse
import asyncio
import sys
import tempfile
from pathlib import Path

from playwright.async_api import async_playwright

sys.dont_write_bytecode = True
from test import FAILURES, PAGE, check  # noqa: E402
from test_files import Files2, utf16  # noqa: E402
from test_lastcalc import attach, first_run  # noqa: E402

DROP = """([files, selector, types]) => {
  const target = document.querySelector(selector), transfer = new DataTransfer();
  for (const [name, bytes] of Object.entries(files)) transfer.items.add(new File([new Uint8Array(bytes)], name));
  if (types) transfer.setData(types, 'https://example.invalid/');
  const out = [];
  for (const type of types === 'over' ? ['dragenter', 'dragover'] : ['dragenter', 'dragover', 'drop']) {
    const event = new DragEvent(type, { dataTransfer: transfer, bubbles: true, cancelable: true });
    target.dispatchEvent(event);
    out.push(event.defaultPrevented);
  }
  return out;
}"""


def program(name, value=1):
    return utf16(f"EXPORT {name}F()\r\nBEGIN\r\n  RETURN {value};\r\nEND;\r\n")


async def drop(calc, names, selector):
    files = {f"{name}.hpprgm": list(program(name)) for name in names}
    return await calc.page.evaluate(DROP, [files, selector, None])


async def real_drag(calc, path, selector):
    """A drag of a file from disk onto the middle of `selector`, through the browser."""
    box = await calc.page.locator(selector).bounding_box()
    session = await calc.context.new_cdp_session(calc.page)
    data = {"items": [], "files": [str(path)], "dragOperationsMask": 1}
    for kind in ("dragEnter", "dragOver", "drop"):
        await session.send("Input.dispatchDragEvent",
                           {"type": kind, "x": box["x"] + box["width"] / 2, "y": box["y"] + box["height"] / 2, "data": data})
        await asyncio.sleep(.2)
    await session.detach()


async def session(playwright, name, shots):
    print(f"== {name}", flush=True)
    with tempfile.TemporaryDirectory() as work:
        file = Path(work) / "prime.html"
        file.write_bytes(PAGE.read_bytes())
        calc = Files2(name, shots)
        calc.context = await getattr(playwright, name).launch_persistent_context(
            str(Path(work) / "profile"), viewport={"width": 900, "height": 950}, offline=True, accept_downloads=True)
        await attach(calc, file)
        await first_run(calc)
        here = calc.page.url

        async def review():
            return await calc.text("#load-dialog")

        async def result():
            """Send what waits for a look (as the list says it should), and read the outcome."""
            end = asyncio.get_running_loop().time() + 120
            while await calc.state() not in ("review", "done") and asyncio.get_running_loop().time() < end:
                await asyncio.sleep(.3)
            if await calc.state() == "review":
                await calc.page.locator("#load-send").click()
            await calc.wait_state("done", 120)
            return await calc.text("#load-result")

        # The open dialog, before anything was loaded; and what shows while something is over it.
        await calc.js("document.getElementById('load-dialog').showModal()")
        await calc.page.evaluate(DROP, [{"a.txt": [65]}, "#load-pick", "over"])
        mark = await calc.js("""(() => { const d = document.getElementById('load-dialog');
            return [d.dataset.drop === '', getComputedStyle(d, '::after').content]; })()""")
        check("something held over the dialog: its drop area shows", mark[0] and "Drop files" in mark[1], str(mark))
        await calc.shot("over-dialog")
        await asyncio.sleep(1)
        check("and goes when the drag does", await calc.js("document.getElementById('load-dialog').dataset.drop === undefined"))
        await drop(calc, ["ONE"], "#load-pick")
        check("a drop on the open dialog loads", "1 stored" in await result())

        # Again, right after a load.
        await drop(calc, ["TWO"], "#load-result")
        await asyncio.sleep(1)
        text = await result()
        check("a drop right after a load is loaded too", "1 stored" in text and "TWO" in text, text.replace("\n", " | "))

        # While a list waits to be sent, new files join it: what was ticked or renamed stays.
        await drop(calc, ["ONE", "NEW"], "#load-result")   # ONE is there already: the list waits
        await calc.wait_state("review", 60)
        await calc.page.locator("#load-rows input[type=checkbox]").first.check()
        box = calc.page.locator("#load-rows input[type=text]").nth(1)
        await box.fill("RENAMED")
        await box.press("Tab")
        await drop(calc, ["MORE"], "#load-rows")
        await asyncio.sleep(1)
        await calc.wait_state("review", 60)
        rows = await calc.page.locator("#load-rows .load-row").count()
        names = await calc.js("[...document.querySelectorAll('#load-rows input[type=text]')].map(i => i.value)")
        ticked = await calc.js("[...document.querySelectorAll('#load-rows input[type=checkbox]')].map(i => i.checked)")
        check("a drop on the waiting list joins it", rows == 3 and names == ["ONE", "RENAMED", "MORE"] and ticked == [True, True, True],
              f"{names} {ticked}")

        # While it is sending, more is refused, and said.
        await calc.page.locator("#load-send").click()
        await drop(calc, ["LATE"], "#load-status")
        refused = await calc.js("(() => { const e = document.getElementById('load-refused'); return e.hidden ? '' : e.textContent; })()")
        check("a drop while sending is refused in words", "Nothing was taken" in refused, refused)
        text = await result()
        check("and the files being sent arrive", "3 stored" in text and "LATE" not in text, text.replace("\n", " | "))
        await calc.close_dialogs()
        await calc.saved()
        stored = {p.rsplit("\\", 1)[-1].lower() for p in await calc.disk()}
        check("all on the drive", {"one.hpprgm", "two.hpprgm", "renamed.hpprgm", "more.hpprgm"} <= stored and "late.hpprgm" not in stored)

        # Both replacements were approved. Only TWO changes while another drop is prepared.
        await drop(calc, ["ONE", "TWO"], "#stage-area")
        await calc.wait_state("review", 60)
        for index in (0, 1):
            await calc.page.locator(f"#load-{index}-include").check()
        await calc.page.evaluate("""async bytes => {
            await primeLite.files().session(link => link.sendFile({
                type: 6, name: 'TWO', data: new Uint8Array(bytes)
            }), {write: true});
        }""", list(program("TWO", 2)))
        await asyncio.sleep(2)
        await drop(calc, ["THREE"], "#load-rows")
        await calc.wait_state("review", 60)
        ticked = await calc.js("[...document.querySelectorAll('#load-rows input[type=checkbox]')].map(i => i.checked)")
        two = (await calc.drive_names()).get("two.hpprgm", b"")
        check("a further drop asks again for just the changed file",
              utf16("RETURN 2;", mark=False) in two and ticked == [True, False, True], str(ticked))
        # A different incoming ONE with the same path also needs permission.
        await calc.page.evaluate(DROP, [{"ONE.hpprgm": list(program("ONE", 3))}, "#load-rows", None])
        await calc.wait_state("review", 60)
        ticked = await calc.js("[...document.querySelectorAll('#load-rows input[type=checkbox]')].map(i => i.checked)")
        check("a changed incoming program needs a new tick", ticked == [False, False, True], str(ticked))
        await calc.close_dialogs()

        # The calculator itself still takes a drop.
        await drop(calc, ["FACE"], "#stage-area")
        check("a drop on the calculator still loads", "1 stored" in await result())
        await calc.close_dialogs()

        # Files dropped and the dialog closed before they were read: nothing is sent.
        await calc.page.evaluate(f"args => {{ ({DROP})(args); document.getElementById('load-dialog').close(); }}",
                                 [{"GONE.hpprgm": list(program("GONE"))}, "#stage-area", None])
        await asyncio.sleep(15)
        stored = {p.rsplit("\\", 1)[-1].lower() for p in await calc.disk()}
        check("files dropped and the dialog closed at once are not sent",
              "gone.hpprgm" not in stored and not await calc.js("document.getElementById('load-dialog').open"), str(sorted(stored)))

        await calc.js("(() => { document.getElementById('save-link').click(); document.getElementById('save-dialog').close(); })()")
        await asyncio.sleep(3)
        check("Save files closed while it connects ends its transfer, and Load files is offered again",
              not await calc.js("primeLite.files().busy()") and not await calc.js("document.getElementById('load-link').disabled"))
        await drop(calc, ["AFTER"], "#stage-area")
        check("and the next load goes in", "1 stored" in await result())
        await calc.close_dialogs()
        await drop(calc, ["HALFWAY"], "#stage-area")
        connects = await calc.until("primeLite.files().busy()", 20)
        await calc.js("document.getElementById('load-dialog').close()")
        await asyncio.sleep(3)
        check("Load files closed while it connects ends its transfer", connects and not await calc.js("primeLite.files().busy()"))

        # The browser sends a dialog's close event after it has closed: here late, when the next transfer runs already.
        await calc.js("""(() => { window.lateClose = event => { if (!event.isTrusted) return; event.stopImmediatePropagation();
            setTimeout(() => event.target.dispatchEvent(new Event('close')), 500); }; addEventListener('close', lateClose, true); })()""")
        close = "document.getElementById('{}-dialog').close();"
        save = "document.getElementById('save-link').click();"

        async def saved_after(what, script):
            await calc.js(f"(() => {{ {script} }})()")
            await asyncio.sleep(1)
            await calc.until("!primeLite.files().busy()", 60)
            said, rows = await calc.text("#save-status"), await calc.page.locator("#save-list .save-row").count()
            check(what, not said and rows > 0, f"{said!r} {rows}")

        await drop(calc, ["SOON"], "#stage-area")
        await result()
        await saved_after("Save files right after Load files was closed is not stopped", close.format("load") + save)
        await saved_after("nor is Save files closed and opened again", close.format("save") + save)
        await calc.close_dialogs()
        await asyncio.sleep(1)
        await drop(calc, ["FIRST"], "#stage-area")
        await result()
        await calc.js(f"(() => {{ {close.format('load')} }})()")
        await drop(calc, ["SECOND"], "#stage-area")
        said = await result()
        check("nor are files dropped right after Load files was closed", "1 stored" in said, repr(said))
        await calc.close_dialogs()
        await asyncio.sleep(1)
        await calc.js("removeEventListener('close', lateClose, true)")

        for selector in ("header", "body", "#stage-area", "#face"):
            stopped = await calc.page.evaluate(DROP, [{}, selector, "text/uri-list"])
            check(f"a link dropped on {selector} is not followed", all(stopped), str(stopped))
        for dialog in ("settings", "save-dialog", "about"):
            await calc.js(f"document.getElementById('{dialog}').showModal()")
            stopped = await calc.page.evaluate(DROP, [{"x.hpprgm": [65]}, f"#{dialog} h2", None])
            check(f"a file dropped on the {dialog} window is neither opened nor loaded",
                  all(stopped) and not await calc.js("document.getElementById('load-dialog').open"), str(stopped))
            await calc.close_dialogs()
        if name == "chromium":
            path = Path(work) / "REAL.hpprgm"
            path.write_bytes(program("REAL"))
            other = Path(work) / "page.html"
            other.write_text("<p>the browser opened the dropped file</p>")
            await real_drag(calc, other, "header")
            await asyncio.sleep(2)
            check("a real file dragged onto the toolbar does not replace the page", calc.page.url == here, calc.page.url)
            await real_drag(calc, path, "#stage-area")
            check("a real file dragged onto the calculator loads", "1 stored" in await result())
            await real_drag(calc, path, "#load-result")
            await calc.wait_state("review", 60)
            check("a real file dragged onto the open dialog is taken", "REAL" in await review())
            check("and the page is still the page", calc.page.url == here, calc.page.url)
            await calc.close_dialogs()
            for target, names in (("#stage-area", ("INFOLD", "DEEP")), ("#load-dialog", ("INTWO", "DEEPTWO"))):
                folder = Path(work) / names[0].lower()   # new names: nothing to replace
                (folder / "sub").mkdir(parents=True)
                (folder / f"{names[0]}.hpprgm").write_bytes(program(names[0]))
                (folder / "sub" / f"{names[1]}.hpprgm").write_bytes(program(names[1]))
                if target == "#load-dialog":
                    await calc.js("document.getElementById('load-dialog').showModal()")
                await real_drag(calc, folder, target)
                text = await result()
                stored = all(f"{name}: stored" in text for name in names)
                check(f"a real folder dragged onto {target} is loaded, subfolders too", stored, text.replace("\n", " | ")[:300])
                await calc.close_dialogs()
        check("no page errors", not calc.errors, "; ".join(calc.errors[:3]))
        await calc.context.close()


async def main():
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("browsers", nargs="*", default=["chromium", "firefox"])
    parser.add_argument("--shots", type=Path)
    arguments = parser.parse_args()
    if arguments.shots:
        arguments.shots.mkdir(parents=True, exist_ok=True)
    async with async_playwright() as playwright:
        for name in arguments.browsers:
            await session(playwright, name, arguments.shots)
    if FAILURES:
        print(f"{len(FAILURES)} failed")
        sys.exit(1)
    print("all passed")


if __name__ == "__main__":
    asyncio.run(main())
