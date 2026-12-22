#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-2.0-or-later
"""Check Load files and Save files: files into the running calculator and out of it.

    python3 page/test_files.py [chromium] [firefox] [--shots DIR]

Real firmware, offline, from file://. Files are chosen and dropped as a person
would, and what lands is read back from the calculator's own drive.
"""
import argparse
import asyncio
import io
import sys
import tempfile
import time
import zipfile
from pathlib import Path

from playwright.async_api import async_playwright

sys.dont_write_bytecode = True
from test import FAILURES, PAGE, check, same  # noqa: E402
from test_brackets import RESULT  # noqa: E402
from test_lastcalc import attach, first_run  # noqa: E402
from test_paste import Paster, text_of  # noqa: E402

PROGRAM = "EXPORT HELLO()\r\nBEGIN\r\n  RETURN 42;\r\nEND;\r\n"
SHIFT, ONE, ON, ENTER, ESC, HOME = 41, 42, 46, 30, 4, 5


def utf16(text, mark=True):
    return (b"\xff\xfe" if mark else b"") + text.encode("utf-16-le")


def container(name, text):
    """A program in the calculator's own file format, to the layout seen in files from the web."""
    body = text.encode("utf-16-le")
    chunk = bytes([0x85, 0, 0x80, 0, 0, 0, 0, 0]) + (len(body) + 6).to_bytes(4, "little") + bytes([0x9b, 0, 0xc0, 0]) + body + b"\0\0"
    field = bytes([0x0b, 2, 0x40, 0]) + name.encode("utf-16-le").ljust(64, b"\0")
    return bytes([0x7c, 0x61, 0x8a, 0xb2, 0xfe, 0xff, 0xff, 0xff, 0, 0, 0, 0]) + field + bytes(40) + chunk + bytes(24)


def upload(name, data):
    return {"name": name, "mimeType": "application/octet-stream", "buffer": data}


class Files(Paster):
    async def text(self, selector):
        return await self.js(f"document.querySelector({selector!r}).innerText")

    async def state(self):
        return await self.js("document.getElementById('load-dialog').dataset.state ?? ''")

    async def choose(self, *files):
        await self.page.evaluate("document.getElementById('load-dialog').open || document.getElementById('load-link').click()")
        await self.page.locator("#load-input").set_input_files(list(files))

    async def wait_state(self, state, seconds=240):
        end = time.time() + seconds
        while time.time() < end:
            if await self.state() == state:
                return True
            await asyncio.sleep(.3)
        return False

    async def drive_names(self):
        return {path.rsplit("\\", 1)[-1].lower(): data for path, data in (await self.disk()).items()}

    async def close_dialogs(self):
        await self.js("document.querySelectorAll('dialog[open]').forEach(d => d.close())")
        await asyncio.sleep(.3)


def in_drive(data, text):
    """The drive keeps a program in its own container with the text inside, as UTF-16."""
    return text.encode("utf-16-le") in data


class Files2(Files):
    async def listing(self):
        await self.page.locator("#save-link").click()
        await self.until("document.querySelectorAll('#save-list .save-row').length > 0", 120)
        text = await self.text("#save-list")
        await self.close_dialogs()
        return text

    async def drop(self, files):
        """Drop `files` ({name: bytes}) on the calculator the way the browser does."""
        await self.page.evaluate("""files => {
            const area = document.getElementById('stage-area');
            const transfer = new DataTransfer();
            for (const [name, bytes] of Object.entries(files)) transfer.items.add(new File([new Uint8Array(bytes)], name));
            for (const type of ['dragenter', 'dragover', 'drop'])
                area.dispatchEvent(new DragEvent(type, { dataTransfer: transfer, bubbles: true, cancelable: true }));
        }""", {name: list(data) for name, data in files.items()})

    async def powered_off(self):
        return await self.js("!!primeLite.machine().ex.prime_powered_off()")

    async def message(self):
        return await self.js("document.getElementById('status').textContent")


async def send_all(calc, *files, expect="stored"):
    await calc.choose(*files)
    await calc.wait_state("review", 30)
    if await calc.state() == "review":
        for box in await calc.page.locator("#load-rows input[type=checkbox]").all():
            if not await box.is_checked():
                await box.check()
        await calc.page.locator("#load-send").click()
    await calc.wait_state("done")
    result = await calc.text("#load-result")
    await calc.close_dialogs()
    return result


async def session(playwright, name, shots):
    print(f"== {name}", flush=True)
    with tempfile.TemporaryDirectory() as work:
        file = Path(work) / "prime.html"
        file.write_bytes(PAGE.read_bytes())
        calc = Files2(name, shots)
        profile = str(Path(work) / "profile")
        calc.context = await getattr(playwright, name).launch_persistent_context(
            profile, viewport={"width": 900, "height": 950}, offline=True, accept_downloads=True,
            **({"permissions": ["clipboard-read", "clipboard-write"]} if name == "chromium" else {}))
        await attach(calc, file)
        await first_run(calc)

        # 1. Several kinds at once, through the chooser.
        note = "A note\r\nwith two lines\r\n"
        await calc.choose(
            upload("HELLO.hpprgm", utf16(PROGRAM)),
            upload("Notes.hpnote", utf16(note)),
            upload("tool.txt", "EXPORT TOOLX()\nBEGIN\n  RETURN 7;\nEND;\n".encode()),
        )
        check("a .txt is shown before it is sent, with its name", await calc.wait_state("review", 120)
              and "TOOLX" in await calc.js("document.getElementById('load-rows').innerHTML"))
        await calc.shot("review")
        await calc.page.locator("#load-send").click()
        ok = await calc.wait_state("done")
        result = await calc.text("#load-result")
        await calc.shot("result")
        check("three files are reported stored", ok and "3 stored" in result, result.replace("\n", " | "))
        await calc.close_dialogs()
        await calc.saved()
        drive = await calc.drive_names()
        check("they are on the calculator's drive", {"hello.hpprgm", "notes.hpnote", "toolx.hpprgm"} <= set(drive))
        check("the program's text is in its file on the drive", in_drive(drive.get("hello.hpprgm", b""), "RETURN 42;"))
        check("the text file's program has CR LF line ends", in_drive(drive.get("toolx.hpprgm", b""), "RETURN 7;\r\nEND;"))

        # 2. Sending a program that is there asks first.
        await calc.choose(upload("HELLO.hpprgm", utf16(PROGRAM.replace("42", "43"))))
        check("a program that is already there asks first", await calc.wait_state("review", 120)
              and "already on the calculator" in await calc.text("#load-rows") and await calc.js("document.getElementById('load-send').disabled"))
        await calc.page.locator("#load-rows input[type=checkbox]").first.check()
        await calc.page.locator("#load-send").click()
        await calc.wait_state("done")
        result = await calc.text("#load-result")
        check("and replaces it when allowed", "replacing" in result, result.replace("\n", " | "))
        await calc.close_dialogs()
        await calc.saved()
        check("the drive has the new text", in_drive((await calc.drive_names())["hello.hpprgm"], "RETURN 43;"))

        # 3. Two programs that export one name: said before, and the list says what is there.
        await calc.choose(upload("CLASH.hpprgm", utf16("EXPORT HELLO()\r\nBEGIN\r\n  RETURN 1;\r\nEND;\r\n")))
        await calc.wait_state("review", 120)
        clash = await calc.text("#load-rows")
        check("a clash of exported names is announced before sending", "HELLO already exports HELLO" in clash, clash.replace("\n", " | "))
        await calc.page.locator("#load-send").click()
        await calc.wait_state("done")
        result = await calc.text("#load-result")
        check("and the result says what the calculator's list shows", "CLASH: stored" in result or "CLASH: not stored" in result, result.replace("\n", " | "))
        await calc.close_dialogs()

        # 4. Files out.
        listing = await calc.listing()
        await calc.page.locator("#save-link").click()
        await calc.until("document.querySelectorAll('#save-list .save-row').length > 0", 120)
        await calc.shot("save")
        check("Save files lists programs and notes", all(n in listing for n in ("HELLO", "Notes", "TOOLX")), listing.replace("\n", " | ")[:200])
        async with calc.page.expect_download() as info:
            await calc.page.locator("#save-list .save-row", has_text="HELLO").get_by_role("button", name="as .hpprgm").first.click()
        saved = Path(await (await info.value).path()).read_bytes()
        check("a program is saved in the calculator's own file format, as the web has them", saved[:4] == bytes([0x7c, 0x61, 0x8a, 0xb2]) and "RETURN 43;".encode("utf-16-le") in saved, saved[:8].hex())
        async with calc.page.expect_download() as info:
            await calc.page.locator("#save-list .save-row", has_text="HELLO").get_by_role("button", name="as text").first.click()
        text = Path(await (await info.value).path()).read_bytes()
        check("and as UTF-8 text without the end mark", text.decode("utf-8") == PROGRAM.replace("42", "43") and b"\x00" not in text, repr(text[-20:]))
        async with calc.page.expect_download() as info:
            await calc.page.locator("#save-zip").click()
        archive = zipfile.ZipFile(io.BytesIO(Path(await (await info.value).path()).read_bytes()))
        names = archive.namelist()
        check("Save all makes one ZIP", "HELLO.hpprgm" in names and "Notes.hpnote" in names and "text/HELLO.txt" in names, ", ".join(names))
        await calc.close_dialogs()

        # 5. What was loaded is saved like any other change: it survives a reload.
        await calc.saved()
        await calc.page.reload()
        await calc.ready()
        listing = await calc.listing()
        check("after a reload the loaded files are still there", all(n in listing for n in ("HELLO", "Notes", "TOOLX")))

        # 5b. A program in the calculator's own file format, as found on the web, is read and stored.
        result = await send_all(calc, upload("WEBPRG.hpprgm", container("WEBPRG", "EXPORT WEBPRG()\nBEGIN\n  RETURN 9;\nEND;\n")))
        await calc.saved()
        check("a program in the calculator's own file format is stored with its text",
              "WEBPRG: stored" in result and in_drive((await calc.drive_names()).get("webprg.hpprgm", b""), "RETURN 9;"), result.replace("\n", " | "))

        # 5c. The page does not freeze while a big program is read, sent and listed: no stretch of
        # over 250 ms in which the page did not get to run its timer.
        await calc.js("""(() => { window.gaps = []; let last = performance.now();
            window.gapTimer = setInterval(() => { const now = performance.now(); window.gaps.push(now - last); last = now; }, 20); })()""")
        big = "EXPORT BIGONE()\nBEGIN\n" + "".join(f"  LOCAL v{n}:={n}*2+1; // filler line {n}\n" for n in range(4000)) + "END;\n"
        result = await send_all(calc, upload("BIGONE.hpprgm", big.encode()))
        await calc.page.locator("#save-link").click()
        await calc.until("document.querySelectorAll('#save-list .save-row').length > 0", 240)
        async with calc.page.expect_download():
            await calc.page.locator("#save-zip").click()
        await calc.close_dialogs()
        worst = await calc.js("(() => { clearInterval(window.gapTimer); return Math.round(Math.max(...window.gaps)); })()")
        check("a program of %d KB is sent and the page never stops for 250 ms" % (len(big) // 1024), "BIGONE: stored" in result and worst < 250 + 20, f"{worst} ms longest gap; {result!r}"[:200])

        # 6. A drop on the calculator: a ZIP with two programs and a file that is none.
        buffer = io.BytesIO()
        with zipfile.ZipFile(buffer, "w", zipfile.ZIP_DEFLATED) as z:
            z.writestr("pack/ONE.hpprgm", utf16("EXPORT ONEF()\r\nBEGIN\r\n  RETURN 1;\r\nEND;\r\n"))
            z.writestr("pack/TWO.hpprgm", utf16("EXPORT TWOF()\r\nBEGIN\r\n  RETURN 2;\r\nEND;\r\n"))
            z.writestr("pack/readme.html", "<p>hi</p>")
        await calc.drop({"pack.zip": buffer.getvalue()})
        await calc.wait_state("review", 120)
        review = await calc.text("#load-dialog")
        check("a drop of a ZIP shows its programs and what was left out", "ONE" in review and "TWO" in review and "readme.html" in review, review.replace("\n", " | ")[:300])
        await calc.page.locator("#load-send").click()
        await calc.wait_state("done")
        result = await calc.text("#load-result")
        check("and stores them", "2 stored" in result, result.replace("\n", " | "))
        await calc.close_dialogs()

        # 6b. An app: the calculator's own Function app is saved as its folder, and put back under
        # another name; it is kept and the Save list shows it.
        await calc.page.locator("#save-link").click()
        await calc.until("document.querySelectorAll('#save-list .save-row').length > 0", 120)
        await calc.page.locator("#save-all-items").check()
        async with calc.page.expect_download() as info:
            await calc.page.locator("#save-list .save-row", has_text="&Function").get_by_role("button").first.click()
        appzip = zipfile.ZipFile(io.BytesIO(Path(await (await info.value).path()).read_bytes()))
        check("an app is saved as its folder in a ZIP", any(n.endswith(".hpappdir/&Function.hpapp") for n in appzip.namelist()), ", ".join(appzip.namelist()))
        await calc.close_dialogs()
        hpapp = next(appzip.read(n) for n in appzip.namelist() if n.endswith(".hpapp"))
        packed = io.BytesIO()
        with zipfile.ZipFile(packed, "w") as z:
            z.writestr("FUNCB.hpappdir/FUNCB.hpapp", hpapp)
        result = await send_all(calc, upload("FUNCB.zip", packed.getvalue()))
        await calc.saved()
        check("an app of the kind other people make is kept", "FUNCB: stored" in result and "FUNCB" in await calc.listing(), result.replace("\n", " | "))

        # 6c. Whole app folders: every file in the folder goes along (code, pictures, variables), and
        # the folder is found again on the calculator's drive. Files in a subfolder cannot go.
        packed = io.BytesIO()
        with zipfile.ZipFile(packed, "w") as z:
            z.writestr("outer/FUNCC.hpappdir/FUNCC.hpapp", hpapp)
            z.writestr("outer/FUNCC.hpappdir/hello.py", "print('hi')\n")
            z.writestr("outer/FUNCC.hpappdir/icon.png", bytes(range(256)) * 20)
            z.writestr("outer/FUNCC.hpappdir/FUNCC.hpappvars", b"\x01\x02\x03\x04")
            z.writestr("outer/FUNCC.hpappdir/sub/deep.txt", "lost")
        inner = io.BytesIO()
        with zipfile.ZipFile(inner, "w") as z:
            z.writestr("FUNCD.hpappdir/FUNCD.hpapp", hpapp)
            z.writestr("FUNCD.hpappdir/lib.py", "x = 1\n")
        with zipfile.ZipFile(packed, "a") as z:
            z.writestr("nested/inner.zip", inner.getvalue())
        await calc.choose(upload("folders.zip", packed.getvalue()))
        await calc.wait_state("review", 60)
        review = await calc.text("#load-dialog")
        check("an app folder with extra files says what goes along and what cannot", "FUNCC" in review and "3 more files" in review and "deep.txt" in review and "FUNCD" in review, review.replace("\n", " | ")[:400])
        await calc.page.locator("#load-send").click()
        await calc.wait_state("done", 120)
        result = await calc.text("#load-result")
        await calc.close_dialogs()
        await calc.saved()
        names = list(await calc.disk())
        has = lambda folder, name: any(p.lower().endswith(f"{folder}.hpappdir\\{name}".lower()) for p in names)
        check("both apps are stored, the one inside a ZIP in a ZIP too", "2 stored" in result, result.replace("\n", " | "))
        check("the app's own code, picture and variables are in its folder on the drive", has("FUNCC", "hello.py") and has("FUNCC", "icon.png") and has("FUNCC", "FUNCC.hpappvars") and has("FUNCD", "lib.py"), ", ".join(sorted(n for n in names if "FUNC" in n))[:300])
        check("a file in a subfolder of the app folder is not there", not any(n.lower().endswith("deep.txt") for n in names))

        # 6d. The folder button: a real app folder on disk (made here, in a temporary folder).
        with tempfile.TemporaryDirectory() as tmp:
            folder = Path(tmp) / "FUNCE.hpappdir"
            folder.mkdir()
            (folder / "FUNCE.hpapp").write_bytes(hpapp)
            (folder / "game.py").write_text("print(1)\n")
            (folder / "pic.png").write_bytes(bytes(range(200)))
            await calc.page.evaluate("document.getElementById('load-dialog').open || document.getElementById('load-link').click()")
            await calc.page.locator("#load-folder").set_input_files(str(folder))
            await calc.wait_state("review", 60)
            review = await calc.text("#load-dialog")
            check("a folder chosen with the folder button shows the app and its files", "FUNCE" in review and "2 more files" in review, review.replace("\n", " | ")[:300])
            await calc.page.locator("#load-send").click()
            await calc.wait_state("done", 120)
            result = await calc.text("#load-result")
            await calc.close_dialogs()
            await calc.saved()
            names = list(await calc.disk())
            check("and stores it with its files", "FUNCE: stored" in result and any(n.lower().endswith("funce.hpappdir\\game.py") for n in names), result.replace("\n", " | "))

        # 7. Calculator off: it is woken, and the file is stored.
        await calc.click(SHIFT, .3)
        await calc.click(ON, 3)
        off = await calc.powered_off()
        result = await send_all(calc, upload("WOKEN.hpprgm", utf16("EXPORT WOKENF()\r\nBEGIN\r\n  RETURN 5;\r\nEND;\r\n")))
        check("a calculator that was off is woken and takes the file", off and "WOKEN: stored" in result and not await calc.powered_off(), f"was off: {off}; {result!r}"[:200])

        # 8. A program that runs, a menu that is open.
        await send_all(calc, upload("AASPIN.hpprgm", utf16("EXPORT AASPIN()\r\nBEGIN\r\n  WHILE 1 DO\r\n  END;\r\nEND;\r\n")))
        await calc.keys(SHIFT, ONE, wait=2)
        await calc.touch(293, 228, 3)
        await calc.shot("spinning")
        started = time.time()
        result = await send_all(calc, upload("WHILERUN.hpprgm", utf16("EXPORT WHILERUNF()\r\nBEGIN\r\n  RETURN 3;\r\nEND;\r\n")))
        check("a file goes in while a program runs, or the page says so; it never hangs",
              ("WHILERUN: stored" in result or "busy" in result or "did not" in result) and time.time() - started < 200, f"{time.time() - started:.0f} s: {result!r}"[:300])
        await calc.click(ON, 1)
        await calc.keys(0, wait=2)  # Apps
        result = await send_all(calc, upload("MENUPRG.hpprgm", utf16("EXPORT MENUF()\r\nBEGIN\r\n  RETURN 4;\r\nEND;\r\n")))
        check("a file goes in while the Apps menu is open", "MENUPRG: stored" in result, result.replace("\n", " | ")[:200])
        await calc.keys(ESC, HOME, wait=1)

        # 8b. The reset button: with the endless program running again, Reset calculator asks,
        # restarts, and the program is still on the drive.
        await calc.keys(SHIFT, ONE, wait=2)
        await calc.touch(293, 228, 3)
        asked = []
        calc.page.on("dialog", lambda dialog: asked.append(dialog.message))
        await calc.page.locator("#settings-link").click()
        await calc.page.evaluate("() => { window.beforeReset = primeLite.machine(); }")
        await calc.page.locator("#restart").click()
        # Reset switches the calculator off first: wait for the new one, not a fixed time.
        for _ in range(120):
            if await calc.page.evaluate("() => primeLite.machine() !== window.beforeReset"):
                break
            await asyncio.sleep(.5)
        await calc.ready()
        await calc.shot("after-reset")
        check("Reset asks first", len(asked) == 1 and "Reset" in asked[0], str(asked))
        listing = await calc.listing()
        check("after Reset the programs are still there", "AASPIN" in listing and "HELLO" in listing, listing.replace("\n", " | ")[:200])

        # 9. During a paste. Every message is kept as the page shows it: "Typed" can be replaced at once by "Loaded".
        async def kept_in_a():
            """The screen with the value of A alone."""
            await calc.keys(ESC, ESC, SHIFT, ESC, wait=.5)
            await calc.js("() => { document.getElementById('status').textContent = ''; }")
            await calc.paste("A")
            await calc.keys(ENTER, wait=1.5)
            return await calc.screen()

        await calc.js("""(() => { const seen = window.said = []; new MutationObserver(changes => {
            for (const change of changes) for (const node of change.addedNodes) seen.push(node.textContent);
        }).observe(document.getElementById('status'), { childList: true }); })()""")
        await calc.keys(HOME, ESC, ESC, wait=1)   # after Reset it is in the program list, which takes no text
        await calc.page.evaluate("text => navigator.clipboard.writeText(text)", "A:=" + "+".join(str(n) for n in range(1, 120)))
        await calc.page.locator("#face").focus()
        await calc.page.keyboard.press("Control+V")
        await asyncio.sleep(1)
        result = await send_all(calc, upload("INPASTE.hpprgm", utf16("EXPORT INPASTEF()\r\nBEGIN\r\n  RETURN 6;\r\nEND;\r\n")))
        await calc.until("said.some(text => /^(Typed|Stopped)/.test(text))", 120)
        said = await calc.js("said.filter(text => !text.startsWith('Typing'))")
        check("a file goes in during a paste and the paste finishes",
              "INPASTE: stored" in result and any(text.startswith("Typed") for text in said), f"{result!r} {said}"[:240])
        await calc.keys(ENTER, wait=2)
        pasted = await kept_in_a()
        screens = []
        for value in (sum(range(1, 120)), sum(range(1, 120)) - 1):
            await calc.js("() => { document.getElementById('status').textContent = ''; }")
            await calc.paste(f"A:={value}")
            await calc.keys(ENTER, wait=1.5)
            screens.append(await kept_in_a())
        check("and all of it arrived: its sum is right", same(pasted, screens[0], RESULT) and not same(pasted, screens[1], RESULT))

        # Keyboard, light and dark, phone.
        await calc.page.locator("#face").focus()
        reached = None
        for _ in range(40):
            await calc.page.keyboard.press("Shift+Tab")  # Tab alone is the calculator's Shift key
            reached = await calc.js("document.activeElement.id")
            if reached == "load-link":
                break
        check("Load files can be reached with the Tab key", reached == "load-link")
        # The browser's own chooser window is not always reported to the test by Firefox,
        # so what is checked is that Enter reaches the chooser's input.
        await calc.js("(() => { window.asked = 0; document.getElementById('load-input').addEventListener('click', () => window.asked++, true); })()")
        await calc.page.keyboard.press("Enter")
        await asyncio.sleep(.5)
        check("Enter on the Load files button asks the browser for files", await calc.js("window.asked") == 1)
        await calc.page.locator("#save-link").focus()
        await calc.page.keyboard.press("Enter")
        await calc.until("document.querySelectorAll('#save-list .save-row').length > 0", 120)
        await calc.page.keyboard.press("Tab")
        check("the Save files rows are reached with Tab", await calc.js("document.getElementById('save-dialog').contains(document.activeElement)"))
        for scheme in ("dark", "light"):
            await calc.page.emulate_media(color_scheme=scheme)
            await asyncio.sleep(.3)
            await calc.shot(f"save-{scheme}")
        await calc.page.set_viewport_size({"width": 390, "height": 760})
        await asyncio.sleep(.5)
        await calc.shot("save-phone")
        fits = await calc.js("(() => { const r = document.querySelector('#save-dialog').getBoundingClientRect(); return r.left >= 0 && r.right <= innerWidth && r.bottom <= innerHeight + 1; })()")
        check("on a phone the dialog fits the screen", fits)
        await calc.close_dialogs()
        await calc.page.set_viewport_size({"width": 900, "height": 950})

        # 10. A second tab only reads.
        second = await calc.context.new_page()
        second.on("pageerror", lambda e: calc.errors.append(str(e)))
        await second.goto(file.as_uri())
        await asyncio.sleep(15)
        await second.evaluate("() => document.getElementById('load-link').click()")
        await second.locator("#load-input").set_input_files([upload("TAB.hpprgm", utf16("EXPORT TABF()\r\nBEGIN\r\nEND;\r\n"))])
        dialog = "() => document.getElementById('load-dialog').innerText"
        until = time.time() + 240
        while time.time() < until and "another tab" not in await second.evaluate(dialog):
            await asyncio.sleep(1)
        text = await second.evaluate(dialog)
        check("a second tab says it cannot load files, because they would not be saved", "another tab" in text, text.replace("\n", " | ")[:300])
        await second.close()

        check("no page errors", not calc.errors, "; ".join(calc.errors[:3]))
        await calc.context.close()


async def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("browsers", nargs="*", default=["chromium"])
    parser.add_argument("--shots")
    arguments = parser.parse_args()
    shots = Path(arguments.shots) if arguments.shots else None
    if shots:
        shots.mkdir(parents=True, exist_ok=True)
    async with async_playwright() as playwright:
        for name in arguments.browsers:
            await session(playwright, name, shots)
    print("all passed" if not FAILURES else f"FAILED: {FAILURES}")
    sys.exit(1 if FAILURES else 0)


if __name__ == "__main__":
    asyncio.run(main())
