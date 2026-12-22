#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-2.0-or-later
"""Check that a calculator saved by another build comes along: variables, history, programs and notes.

    python3 page/test_upgrade.py [chromium] [firefox] [--old10 PAGE] [--old11 PAGE] [--shots DIR]

The older builds are this page with their program (cores/) and build number in it, or
the published pages when given. The new build takes the old one's place as the same file.
"""
import argparse
import asyncio
import base64
import gzip
import os
import re
import signal
import sys
import tempfile
import time
from pathlib import Path

from playwright.async_api import async_playwright

sys.dont_write_bytecode = True
from test import BODY, FAILURES, HOME, ON, PAGE, SHIFT, check, same  # noqa: E402
from test_lastcalc import ENTER, attach, first_run, wake  # noqa: E402
from test_paste import ONE, ZERO, Paster  # noqa: E402

BUILDS = {"10": "55d9fe2a567d5e78a67b88d7", "11": "7f780dc0ee088836def8409a"}
CORES = Path(__file__).resolve().parents[1] / "cores"
BRINGING = "document.getElementById('status').textContent.includes('bringing the calculator along')"
BROUGHT = "Variables, history and the files on its drive were kept."
RECORD = """async ([action, name]) => {
    const db = await new Promise((done, failed) => {
        const open = indexedDB.open(`prime-lite:${location.pathname}`, 1); open.onsuccess = () => done(open.result); open.onerror = () => failed(open.error);
    });
    try {
        return await new Promise((done, failed) => {
            const change = db.transaction("state", "readwrite"), store = change.objectStore("state"), get = store.get("current"), all = store.getAllKeys();
            all.onsuccess = () => {
                const record = get.result;
                if (action === "without core") { delete record.core; store.put(record, "current"); }
                if (action === "broken core") store.put({ ...record, build: "another", core: new Uint8Array(4) }, "current");
            };
            change.oncomplete = () => done({ build: get.result?.build, saved: get.result?.saved, core: !!get.result?.core, names: all.result });
            change.onabort = () => failed(change.error);
        });
    } finally { db.close(); }
}"""
NO_ROOM = """const put = IDBObjectStore.prototype.put;
IDBObjectStore.prototype.put = function (value, name) {
    if (localStorage.noRoom) throw new DOMException("no room", "QuotaExceededError");
    return put.call(this, value, name);
};"""

# Closes the calculator, as far as the page can tell, at the moment the one that came along is put in, and
# notes what the page made of it. From then on the browser stores nothing: once that calculator has
# started the page may save it at any time, also while the tab closes, and that is a complete one.
CLOSE_AT_START = """addEventListener("DOMContentLoaded", () => {
    new MutationObserver((_, watch) => {
        const stage = document.getElementById("stage");
        if (!stage || !("running" in stage.dataset)) return;
        watch.disconnect();
        localStorage.noRoom = 1;
        dispatchEvent(new Event("pagehide"));
        window.closedAtStart = { booting: primeLite.booting(), saving: primeLite.unsaved() };
    }).observe(document, { subtree: true, attributes: true, attributeFilter: ["data-running"] });
});"""


def kill_pages(profile):
    """Kills the processes that show the pages of the browser with this profile, as a phone without room does."""
    commands, parents = {}, {}
    for entry in Path("/proc").iterdir():
        if entry.name.isdigit():
            try:
                commands[int(entry.name)] = (entry / "cmdline").read_bytes().decode("utf-8", "replace")
                parents[int(entry.name)] = int((entry / "stat").read_text().rsplit(")", 1)[1].split()[1])
            except OSError:
                pass

    def ours(process):
        while process in commands:
            if str(profile) in commands[process]:
                return True
            process = parents[process]
        return False
    killed = 0
    for process, command in commands.items():
        if ("--type=renderer" in command or "-contentproc" in command and command.rstrip("\0").endswith("tab")) and ours(process):
            os.kill(process, signal.SIGKILL)
            killed += 1
    return killed


def older(build, core):
    """This page as another build, with that build's program."""
    page = PAGE.read_text(encoding="utf-8")
    packed = base64.b64encode(gzip.compress(core)).decode()
    page, cores = re.subn(r'"core\.wasm":\s*"[^"]*"', f'"core.wasm":"{packed}"', page)
    page, builds = re.subn(r'\{"build":\s*"[0-9a-f]+"', f'{{"build":"{build}"', page)
    assert (cores, builds) == (1, 1)
    return page.encode()


class Case:
    def __init__(self, playwright, browser, label, shots):
        self.playwright, self.browser, self.label, self.shots = playwright, browser, label, shots

    async def __aenter__(self):
        self.work = tempfile.TemporaryDirectory()
        self.file = Path(self.work.name) / "prime.html"
        self.calc = Paster(self.browser, None)
        options = {"permissions": ["clipboard-read", "clipboard-write"]} if self.browser == "chromium" else {}
        self.calc.context = await getattr(self.playwright, self.browser).launch_persistent_context(
            str(Path(self.work.name) / "profile"), viewport={"width": 900, "height": 950}, offline=True, **options)
        await self.calc.context.add_init_script(NO_ROOM)
        return self

    async def __aexit__(self, *_):
        self.check("no page errors", not self.calc.errors, "; ".join(self.calc.errors[:3]))
        await self.calc.context.close()
        self.work.cleanup()

    def check(self, what, ok, detail=""):
        check(f"{self.browser}, {self.label}: {what}", ok, detail)

    async def shot(self, name):
        if self.shots:
            await self.calc.page.screenshot(path=str(self.shots / f"{self.browser}-{self.label.replace(' ', '-')}-{name}.png"))

    async def open(self, page):
        self.file.write_bytes(page)
        await attach(self.calc, self.file)
        return await self.calc.message()

    async def type(self, text):
        """As keys, straight from the page: a browser may keep the clipboard from it."""
        await self.calc.js("() => { document.getElementById('status').textContent = ''; }")
        await self.calc.js(f"void primeLite.paste({text!r})")
        self.check("the text is typed", await self.calc.until("document.getElementById('status').textContent.startsWith('Typed')", 120), text)

    async def fill(self):
        """A program, a note, a variable and two lines of history."""
        calc = self.calc
        await first_run(calc)
        await calc.new_document(ONE, "AB")
        await self.type("// kept program\n")
        await calc.new_document(ZERO, "BC")
        await self.type("kept note")
        await calc.keys(HOME, wait=1)
        await self.type("B:=4711\n12+34\n")
        await calc.keys(HOME, wait=1)
        self.home = await calc.screen()
        await self.shot("old")
        await calc.saved()

    async def holds(self):
        """All of it is there."""
        calc = self.calc
        await wake(calc)
        await calc.keys(HOME, wait=1)
        await self.shot("new")
        self.check("the history is there", same(self.home, await calc.screen(), BODY))
        await self.type("B-4711\n")
        zero = await calc.screen()
        await self.type("0\n")
        await self.shot("variable")
        self.check("the variable is there", same(zero, await calc.screen(), (230, 186, 320, 212)))
        found = {path.rsplit("\\", 1)[-1].lower(): data for path, data in (await calc.disk()).items()}
        self.check("the program is there", any("kept program" in data.decode("utf-16-le", "replace") + data[1:].decode("utf-16-le", "replace")
                                               for data in found.values()), str([n for n in found if n.startswith("ab")]))
        self.check("the note is there", any("kept note" in data.decode("utf-16-le", "replace") + data[1:].decode("utf-16-le", "replace")
                                            for data in found.values()), str([n for n in found if n.startswith("bc")]))


async def session(playwright, browser, pages, shots, only):
    new = PAGE.read_bytes()

    async def published(number):
        async with Case(playwright, browser, f"test {number}", shots) as case:
            await case.open(pages[number])
            await case.fill()
            if number == "11":   # this one is switched off before it is saved
                await case.calc.click(SHIFT)
                await case.calc.click(ON, 3)
                case.check("it is off", await case.calc.js("!!primeLite.machine().ex.prime_powered_off()"))
                await case.calc.saved()
            await case.calc.js(f"({RECORD})(['without core'])")
            await case.calc.page.close()
            # This build's program may still be that of build 11; then one with another program takes its place.
            build = re.search(rb'\{"build":\s*"([0-9a-f]+)"', new)[1].decode()
            target = older("f" * 24, (CORES / "build-10.wasm").read_bytes()) if build == BUILDS[number] else new
            began = time.monotonic()
            said = await case.open(target)
            print(f"      {browser}, test {number}: {time.monotonic() - began - 1:.1f} s from opening the page to the calculator", flush=True)
            case.check("the page says that it came along", BROUGHT in said, repr(said))
            await case.holds()
            await case.calc.keys(HOME, wait=1)
            await case.calc.saved()
            before = await case.calc.screen()
            now = await case.calc.js(f"({RECORD})([''])")
            case.check("it is saved by this build, with its program", now["build"] == await case.calc.js("primeLite.build") and now["core"]
                       and now["names"] == ["current"], str(now))
            await case.calc.page.close()
            said = await case.open(target)
            case.check("and goes on at the next visit", not said and same(before, await case.calc.screen(), BODY), repr(said))

    async def changed_core():
        """A build that nobody knows: the program is taken from the saved calculator, and from a state file."""
        async with Case(playwright, browser, "another build", shots) as case:
            calc = case.calc
            await case.open(older("0123456789abcdef01234567", (CORES / "build-10.wasm").read_bytes()))
            await case.fill()
            await calc.page.locator("#settings-link").click()
            async with calc.page.expect_download() as download:
                await calc.page.locator("#state-save").click()
            state = Path(case.work.name) / "old.primestate"
            await (await download.value).save_as(state)
            await calc.page.close()

            # The tab is closed while the page brings it along, and again before the new one has started.
            async def visit(expression):
                calc.page = await calc.context.new_page()
                await calc.page.add_init_script(CLOSE_AT_START)
                await calc.page.goto(case.file.as_uri())
                return await calc.until(expression, 60)
            async def left(moment, seen):
                now = await calc.js(f"({RECORD})([''])")
                await calc.page.close(run_before_unload=False)
                case.check(f"a tab closed {moment} leaves the old one stored", seen and now["build"] == "0123456789abcdef01234567", str(now))
            case.file.write_bytes(new)
            for _ in range(2):   # more often than a page that is killed tries again
                await left("while it is brought along", await visit(BRINGING))
            seen = await visit("!!window.closedAtStart")
            closed = await calc.js("window.closedAtStart")
            case.check("closing does not save it before it has started", closed == {"booting": True, "saving": False}, str(closed))
            await left("before the new one has started", seen)

            # The browser stores nothing: the old one stays as it was, and comes along at the next visit.
            await calc.context.add_init_script("if (!localStorage.once) { localStorage.once = 1; localStorage.noRoom = 1; }")
            said = await case.open(new)
            await wake(calc)
            await calc.keys(HOME, wait=5)
            said = await calc.message()
            now = await calc.js(f"({RECORD})([''])")
            case.check("with no room the old one stays stored, and the page says so",
                       now["build"] == "0123456789abcdef01234567" and "could not be saved" in said, f"{now} {said!r}")
            await calc.js("delete localStorage.noRoom")
            await calc.page.close(run_before_unload=False)
            await calc.context.add_init_script("delete localStorage.noRoom")
            said = await case.open(new)
            case.check("the page says that it came along", BROUGHT in said, repr(said))
            await case.holds()

            await calc.page.set_input_files("#state-file", state)
            case.check("its state file opens too", await calc.until(f"document.getElementById('status').textContent.includes({BROUGHT!r})", 120),
                       await calc.js("document.getElementById('settings-status').textContent"))
            await case.holds()

    async def exam_settings(calc):
        """Home Settings, page 3: Exam Mode."""
        await calc.keys(HOME, wait=1)
        await calc.click(SHIFT)
        await calc.click(HOME, 2)
        for _ in range(2):
            await calc.touch(200, 228, 1.5)

    async def password():
        """A password set for an exam mode that is not on comes along like the other settings."""
        async with Case(playwright, browser, "a password", shots) as case:
            calc = case.calc
            await case.open(pages["10"])
            await first_run(calc)
            async def custom():
                await exam_settings(calc)
                await calc.touch(80, 228, 1.5)
                await calc.touch(180, 54, 1.5)
                return await calc.screen()
            field = (125, 103, 312, 121)
            empty = await custom()
            await calc.touch(220, 112, 1)
            await calc.keys(ONE, ONE, ENTER, wait=1)
            await calc.keys(HOME, wait=1)
            was = await custom()
            await case.shot("old")
            case.check("the password is set", not same(empty, was, field) and same(empty, was, (0, 22, 320, 100)))
            await calc.keys(HOME, wait=1)
            await calc.saved()
            await calc.page.close()
            said = await case.open(new)
            case.check("the page says that it came along", BROUGHT in said, repr(said))
            await wake(calc)
            now = await custom()
            await case.shot("new")
            case.check("the password is there, with the other settings of the exam mode", same(was, now, field) and same(was, now, BODY))

    async def exam():
        """In exam mode the calculator does not switch off, so what it hides is not on its drive: it is put aside."""
        async with Case(playwright, browser, "exam mode", shots) as case:
            calc = case.calc
            await case.open(pages["10"])
            await first_run(calc)
            await case.type("B:=4711\n")
            await exam_settings(calc)
            await calc.touch(293, 228, 3)
            await calc.drag((50, 193), (300, 193), 4)
            await calc.keys(HOME, wait=1)
            await case.shot("old")
            red, green, blue = (await calc.screen()).getpixel((60, 8))
            case.check("the exam mode is on", red > 200 and blue < 90, str((red, green, blue)))
            await calc.saved()
            was = await calc.js(f"({RECORD})([''])")
            await calc.page.close()
            said = await case.open(new)
            now = await calc.js(f"({RECORD})([''])")
            await case.shot("new")
            case.check("it is put aside, and the page says so", f"earlier:{was['saved']}" in now["names"]
                       and "Save Earlier Calculator" in said and "only in the version" in said and "build 10" in said, f"{now} {said!r}")
            await calc.page.locator("#settings-link").click()
            async with calc.page.expect_download() as download:
                await calc.page.locator("#state-earlier").click()
            state = Path(case.work.name) / "exam.primestate"
            await (await download.value).save_as(state)
            await calc.page.set_input_files("#state-file", state)
            refused = await calc.until("document.getElementById('settings-status').textContent.includes('could not be opened')", 120)
            said = await calc.js("document.getElementById('settings-status').textContent")
            case.check("this page does not open its file, and says which one does", refused and "build 10" in said, repr(said))
            await calc.page.close()
            await case.open(pages["10"])
            await calc.page.set_input_files("#state-file", state)
            await asyncio.sleep(5)
            await case.shot("file-in-old")
            red, green, blue = (await calc.screen()).getpixel((60, 8))
            case.check("the page that saved it does, still in exam mode", red > 200 and blue < 90, str((red, green, blue)))

    async def broken():
        """One whose program does not run: its files come along, and it is put aside."""
        async with Case(playwright, browser, "a broken one", shots) as case:
            await case.open(pages["11"])
            await case.fill()
            was = await case.calc.js(f"({RECORD})(['broken core'])")
            await case.calc.page.close()
            said = await case.open(new)
            now = await case.calc.js(f"({RECORD})([''])")
            case.check("it is put aside, and the page says so", f"earlier:{was['saved']}" in now["names"] and "files on its drive were kept" in said
                       and "Save Earlier Calculator" in said, f"{now} {said!r}")
            await case.calc.saved()
            now = await case.calc.js(f"({RECORD})([''])")
            case.check("and stays when the new one is saved", len(now["names"]) == 2, str(now))
            case.calc.errors = [e for e in case.calc.errors if "input data is corrupted" not in e]   # Firefox tells of the broken program

    async def killed():
        """A page that is killed while it brings the calculator along, as when a phone has no room for it."""
        async with Case(playwright, browser, "a killed page", shots) as case:
            calc = case.calc
            await case.open(older("0123456789abcdef01234567", (CORES / "build-10.wasm").read_bytes()))
            await case.fill()
            was = await calc.js(f"({RECORD})([''])")
            await calc.page.close()
            for time_ in ("first", "second"):
                case.file.write_bytes(new)
                page = await calc.context.new_page()
                await page.goto(case.file.as_uri())
                calc.page = page
                bringing = await calc.until(BRINGING, 60)
                gone = kill_pages(Path(case.work.name) / "profile")
                await asyncio.sleep(1)
                case.file.write_bytes(b"<!DOCTYPE html><title>x</title>")
                calc.page = await calc.context.new_page()
                await calc.page.goto(case.file.as_uri())
                now = await calc.js(f"({RECORD})([''])")
                case.check(f"killed the {time_} time while it brings the calculator along, the old one is still stored",
                           bringing and gone and now == was, f"{gone} killed, {was} -> {now}")
                await calc.page.close()
            # Not again at every visit: it is put aside, whole.
            said = await case.open(new)
            now = await calc.js(f"({RECORD})([''])")
            case.check("after the second time it is put aside, and the page says so", f"earlier:{was['saved']}" in now["names"]
                       and "files on its drive were kept" in said and "Save Earlier Calculator" in said and "only in the version" not in said,
                       f"{now} {said!r}")
            await calc.page.locator("#settings-link").click()
            async with calc.page.expect_download() as download:
                await calc.page.locator("#state-earlier").click()
            state = Path(case.work.name) / "earlier.primestate"
            await (await download.value).save_as(state)
            await calc.page.set_input_files("#state-file", state)
            case.check("its file opens", await calc.until(f"document.getElementById('status').textContent.includes({BROUGHT!r})", 120),
                       await calc.js("document.getElementById('settings-status').textContent"))
            await case.holds()

    cases = {"10": lambda: published("10"), "11": lambda: published("11"), "core": changed_core, "broken": broken,
             "password": password, "exam": exam, "killed": killed}
    # Each has a browser of its own, with up to two calculators in it.
    room = asyncio.Semaphore(2)

    async def one(run):
        async with room:
            await run()
    results = await asyncio.gather(*[one(run) for name, run in cases.items() if name in (only or cases)], return_exceptions=True)
    for result in results:
        if isinstance(result, BaseException):
            check(f"{browser}: the test runs to its end", False, repr(result)[:400])


async def main():
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("browsers", nargs="*", default=["chromium", "firefox"])
    parser.add_argument("--old10", type=Path, help="the published page of build 10")
    parser.add_argument("--old11", type=Path, help="the published page of build 11")
    parser.add_argument("--only", action="append", help="10, 11, core, broken, password, exam or killed (default: all)")
    parser.add_argument("--shots", type=Path)
    arguments = parser.parse_args()
    if arguments.shots:
        arguments.shots.mkdir(parents=True, exist_ok=True)
    given = {"10": arguments.old10, "11": arguments.old11}
    pages = {n: given[n].read_bytes() if given[n] else older(BUILDS[n], (CORES / f"test-{n}.wasm").read_bytes()) for n in BUILDS}
    async with async_playwright() as playwright:
        for name in arguments.browsers:
            print(f"== {name}", flush=True)
            await session(playwright, name, pages, arguments.shots, arguments.only)
    if FAILURES:
        print(f"{len(FAILURES)} failed")
        sys.exit(1)
    print("all passed")


if __name__ == "__main__":
    asyncio.run(main())
