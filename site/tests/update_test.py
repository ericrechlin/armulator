#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-2.0-or-later
"""A new version of the site at the address of an old one: a browser that still has files of the old one runs the whole old
version or the whole new one, never some of each, and the calculator that was in use is there.

    python3 site/tests/update_test.py [chromium] [firefox] [--models 33s,30b] [--before ZIP] [--after ZIP] [--portal]

--before and --after are two packed sites (lite/pack.py --site). Without them the old one is build/site/, and the new one the
same with one calculator changed: of that only the page and the changed file may be fetched again.

The server sends no more about keeping a file than its date, as a plain Apache does; browsers then keep a file for about a
tenth of its age without asking. The files are as old as the ZIP says, as unzip leaves them. --portal: scripts are kept for a
week, too. The new version is put over the old one (its files stay), and in a second round in its place (they are gone).
"""
import argparse
import asyncio
import functools
import hashlib
import http.server
import json
import os
import re
import shutil
import struct
import sys
import tempfile
import threading
import time
import zipfile
from pathlib import Path

from playwright.async_api import async_playwright

ROOT = Path(__file__).resolve().parents[2]
sys.path[:0] = [str(Path(__file__).resolve().parent), str(ROOT / "prime/page")]
from served import SITE, mark  # noqa: E402

HOOKS = "(globalThis.primeLite ?? globalThis.lite)"
FAILED = []


def check(name, good, detail=""):
    print(f"{'ok  ' if good else 'FAIL'}  {name}{f' — {detail}' if detail and not good else ''}", flush=True)
    if not good:
        FAILED.append(name)


class Server(http.server.SimpleHTTPRequestHandler):
    """The files of `folder`. log: what was asked for and the answer's number."""
    folder, portal, keep, forget, log = None, False, "", "", []

    def translate_path(self, path):
        return str(Path(self.folder) / path.partition("?")[0].lstrip("/"))

    def log_message(self, *arguments):
        pass

    def log_request(self, code="-", size="-"):
        self.log.append((self.path.partition("?")[0], int(code)))

    def send_head(self):
        self.asked = self.path.partition("?")[0]
        return super().send_head()

    def end_headers(self):
        if self.keep == self.asked:       # as a browser does that thinks the page is still good
            self.send_header("Cache-Control", "max-age=3600")
        elif self.forget and self.asked.startswith(self.forget):
            self.send_header("Cache-Control", "no-store")
        elif self.portal and self.asked.endswith(".js"):
            self.send_header("Cache-Control", "max-age=604800, public")
        super().end_headers()


def unpacked(archive, folder):
    """The ZIP's files with their dates, as unzip writes them."""
    with zipfile.ZipFile(archive) as opened:
        opened.extractall(folder)
        for entry in opened.infolist():
            _, _, _, changed = struct.unpack("<HHBi", entry.extra[:9])
            os.utime(folder / entry.filename, (changed, changed))


def line_of(index):
    return re.search(r"const SITE_MODELS = (.*);</script>", index)[1]


class Version:
    """What one version of the site is made of."""

    def __init__(self, name, folder):
        self.name, self.folder = name, folder
        index = (folder / "index.html").read_text(encoding="utf-8")
        self.line = line_of(index)
        self.script = re.search(r'<script src="([^"]+)"', index)[1]
        self.models = {model["id"]: model.get("file", f"models/{model['id']}.json") for model in json.loads(self.line)}
        self.sums = {name: hashlib.sha256((folder / name).read_bytes()).hexdigest() for name in (self.script, *self.models.values())}


# What the page is made of: its list of models, and the sums of the script and of the model's file as the browser has them.
MADE_OF = """async id => {
  const line = [...document.scripts].map(script => script.textContent.match(/const SITE_MODELS = (.*);/)?.[1]).find(Boolean);
  const script = document.querySelector("script[src]").getAttribute("src");
  const file = JSON.parse(line).find(model => model.id === id).file ?? `models/${id}.json`;
  const sum = async address => [...new Uint8Array(await crypto.subtle.digest("SHA-256",
    await (await fetch(address, { cache: "force-cache" })).arrayBuffer()))].map(byte => byte.toString(16).padStart(2, "0")).join("");
  return { line, script: await sum(script), model: await sum(file) };
}"""
# The screen without the Prime's top line, which has the time.
SCREEN = """top => {
  const lcd = document.getElementById("lcd"), copy = document.createElement("canvas");
  [copy.width, copy.height] = [lcd.width, lcd.height];
  const pen = copy.getContext("2d");
  pen.drawImage(lcd, 0, 0);
  const above = Math.ceil(lcd.height * top);
  return pen.getImageData(0, above, lcd.width, lcd.height - above).data.reduce((sum, value) => Math.imul(sum ^ value, 16777619) >>> 0, 2166136261);
}"""


class Tab:
    def __init__(self, engine, context, address, model):
        self.engine, self.context, self.address, self.model = engine, context, address, model

    async def open(self):
        self.page = await self.context.new_page()
        await self.page.goto(self.address + mark(self.model))
        return self

    async def until(self, expression, seconds=90):
        end = time.time() + seconds
        while time.time() < end:
            try:
                if await self.page.evaluate(expression):
                    return True
            except Exception:   # the page is being replaced
                pass
            await asyncio.sleep(.1)
        return False

    async def runs(self):
        good = await self.until(f"document.getElementById('stage')?.dataset.running !== undefined && {HOOKS}?.booting() === false")
        await asyncio.sleep(1)
        return good

    async def said(self):
        return await self.page.evaluate("document.getElementById('failed').hidden ? '' : document.getElementById('failed-text').textContent")

    async def screen(self, want=None):
        now = None
        for _ in range(40):
            last, now = now, await self.page.evaluate(SCREEN, 20 / 240 if self.model == "prime" else 0)
            if now == (last if want is None else want):
                break
            await asyncio.sleep(.25)
        return now

    async def use(self, name):
        """Something to find again."""
        if self.model == "prime":
            import test_files
            import test_lastcalc
            await self.page.evaluate("void (globalThis.primeLite ??= globalThis.lite)")
            hand = test_files.Files2(self.engine, None)
            hand.context, hand.page = self.context, self.page
            await test_lastcalc.first_run(hand)
            empty = await self.screen()
            await self.page.evaluate("void primeLite.paste('1234/8')")
            await asyncio.sleep(3)
            await hand.keys(test_lastcalc.ENTER, wait=1.5)
        else:
            await asyncio.sleep(4)
            await self.page.locator("#face").focus()
            empty = await self.screen()
            await self.page.keyboard.type("12.5", delay=150)
            await self.page.keyboard.press("Enter", delay=150)
            await self.page.keyboard.type("7", delay=150)
        await asyncio.sleep(1.5)
        shown = await self.screen()
        check(f"{name}: the keys changed the display", shown != empty, (empty, shown))
        saved = await self.until(f"!{HOOKS}.unsaved() && !!document.getElementById('stage').dataset.saved", 30)
        check(f"{name}: the work was saved", saved)
        return shown

    async def version(self, versions):
        """The name of the version that all of the page is from, or what it is a mix of."""
        made = await self.page.evaluate(MADE_OF, self.model)
        parts = {"page": [one.name for one in versions if one.line == made["line"]],
                 "script": [one.name for one in versions if made["script"] == one.sums[one.script]],
                 "model": [one.name for one in versions if made["model"] == one.sums[one.models[self.model]]]}
        whole = [one.name for one in versions if all(one.name in names for names in parts.values())]
        return whole[0] if whole else f"a mix: {parts}"


async def updated(engine, browser, address, before, after, model, folders):
    """In use with the old version, then the new one is there."""
    for how, folder in folders.items():
        name = f"{engine} {model}, {how}"
        context = await browser.new_context(viewport={"width": 900, "height": 950})
        Server.folder, Server.keep, Server.forget = before.folder, "", ""
        tab = await Tab(engine, context, address, model).open()
        if not await tab.runs():
            check(f"{name}: the old version starts", False, await tab.said())
            await context.close()
            continue
        shown = await tab.use(name)
        check(f"{name}: the whole old version runs", await tab.version([before]) == before.name)
        await tab.page.close()

        Server.folder = folder
        Server.log.clear()
        tab = await Tab(engine, context, address, model).open()
        for step in ("a new visit", "Reload", "the tab closed and opened"):
            if step == "Reload":
                await tab.page.reload()
            elif step != "a new visit":
                await tab.page.close()
                Server.log.clear()
                tab = await Tab(engine, context, address, model).open()
            good = await tab.runs()
            got = await tab.version([before, after]) if good else await tab.said()
            wanted = [after.name] if step != "a new visit" else [before.name, after.name]
            check(f"{name}, {step}: one whole version{'' if len(wanted) > 1 else ', the new one'}", got in wanted, got)
            check(f"{name}, {step}: the work is there", good and await tab.screen(shown) == shown)
            print(f"      {step}: {got}; from the server: {Server.log}", flush=True)
        files = [path for path, code in Server.log if code == 200 and path != "/"]
        check(f"{name}: the last visit fetched no file again", not files, files)
        await context.close()


async def old_page(engine, browser, address, before, after, model, other, folders, script_too):
    """The browser still takes the old page for good, and lacks a file of it: the model's, or the script."""
    for how, folder in folders.items():
        name = f"{engine} {model}, {how}, the old page without its {'script' if script_too else 'model'}"
        context = await browser.new_context(viewport={"width": 900, "height": 950})
        Server.folder, Server.keep, Server.forget = before.folder, "/", f"/{before.script}" if script_too else ""
        tab = await Tab(engine, context, address, model).open()
        if not await tab.runs():
            check(f"{name}: the old version starts", False, await tab.said())
            await context.close()
            continue
        shown = await tab.use(name)
        await tab.page.close()

        Server.folder, Server.keep, Server.forget = folder, "", ""
        Server.log.clear()
        opened = model if script_too else other
        tab = await Tab(engine, context, address, opened).open()
        # Replacing the folder leaves unchanged files under their old names.
        file = before.script if script_too else before.models[opened]
        present = (folder / file).is_file()
        if present:
            same = hashlib.sha256((folder / file).read_bytes()).hexdigest() == before.sums[file]
            check(f"{name}: the old name still means the same file", same, file)
            good = await tab.runs()
            check(f"{name}: the server supplied the file", (f"/{file}", 200) in Server.log, Server.log)
            got = await tab.version([before, after]) if good else await tab.said()
            check(f"{name}: the whole old version runs", got == before.name, got)
        else:
            await tab.until("!document.getElementById('failed').hidden", 60)
            check(f"{name}: the server reported the missing file", (f"/{file}", 404) in Server.log, Server.log)
            said = await tab.said()
            check(f"{name}: it says so in words", "could not be loaded" in said and await tab.page.locator("#retry").is_visible(), said)
            print(f"      said: {said}", flush=True)
        check(f"{name}: the page itself did not come from the server", "/" not in [path for path, _ in Server.log], Server.log)
        print(f"      old page: {Server.log}", flush=True)
        if not present:
            Server.log.clear()
            await tab.page.click("#retry", no_wait_after=True)
            await asyncio.sleep(1)
            good = await tab.runs()
            print(f"      Try again: {Server.log}", flush=True)
            check(f"{name}: Try again fetches the page from the server", ("/", 200) in Server.log, Server.log)
            check(f"{name}: and the whole new version runs", good and await tab.version([before, after]) == after.name, await tab.said())
        await tab.page.close()
        tab = await Tab(engine, context, address, model).open()
        good = await tab.runs()
        check(f"{name}: the saved calculator is there", good and await tab.screen(shown) == shown, await tab.said())
        await context.close()


async def one_file(engine, browser, address, before, after, model, changed, folder):
    """Only one calculator is new: nothing else is fetched again."""
    context = await browser.new_context(viewport={"width": 900, "height": 950})
    Server.folder, Server.keep, Server.forget = before.folder, "", ""
    for one in (model, changed):
        tab = await Tab(engine, context, address, one).open()
        await tab.runs()
        await tab.page.close()
    Server.folder = folder
    Server.log.clear()
    for one in (model, changed):
        tab = await Tab(engine, context, address, one).open()
        await tab.runs()
        await tab.page.reload()
        good = await tab.runs()
        check(f"{engine}, only the {changed} is new, {one}: the whole new version", good and await tab.version([after]) == after.name, await tab.said())
        await tab.page.close()
    files = sorted({path for path, code in Server.log if code == 200 and path != "/"})
    check(f"{engine}, only the {changed} is new: nothing else is fetched again", files == [f"/{after.models[changed]}"], files)
    await context.close()


def changed_copy(site, folder, model):
    """The site with one calculator changed."""
    shutil.copytree(site, folder)
    index = (folder / "index.html").read_text(encoding="utf-8")
    file = next(entry["file"] for entry in json.loads(line_of(index)) if entry["id"] == model)
    data = (folder / file).read_bytes() + b"\n"
    name = re.sub(r"-[0-9a-f]+\.json$", f"-{hashlib.sha256(data).hexdigest()[:16]}.json", file)
    (folder / file).unlink()
    (folder / name).write_bytes(data)
    (folder / "index.html").write_text(index.replace(file, name), encoding="utf-8")


async def main():
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("engines", nargs="*", default=["chromium", "firefox"])
    parser.add_argument("--models", default="33s,30b", help="at least two")
    parser.add_argument("--before", type=Path)
    parser.add_argument("--after", type=Path)
    parser.add_argument("--portal", action="store_true")
    arguments = parser.parse_args()
    models = arguments.models.split(",")
    if len(models) < 2 or bool(arguments.before) != bool(arguments.after):
        parser.error("two models at least, and --before only with --after")
    server = http.server.ThreadingHTTPServer(("127.0.0.1", 0), functools.partial(Server))
    threading.Thread(target=server.serve_forever, daemon=True).start()
    address, Server.portal = f"http://127.0.0.1:{server.server_port}/", arguments.portal
    with tempfile.TemporaryDirectory() as work:
        old, new, over = Path(work) / "old", Path(work) / "new", Path(work) / "over"
        if arguments.before:
            unpacked(arguments.before, old)
            unpacked(arguments.after, new)
        else:
            shutil.copytree(SITE, old)
            changed_copy(SITE, new, models[0])
            for folder, age in ((old, 10 * 86400), (new, 3600)):
                for path in folder.rglob("*.*"):
                    os.utime(path, (time.time() - age,) * 2)
        shutil.copytree(old, over)
        shutil.copytree(new, over, dirs_exist_ok=True)
        before, after = Version("the old version", old), Version("the new version", new)
        folders = {"over the old one": over, "in its place": new}
        async with async_playwright() as playwright:
            for engine in arguments.engines:
                browser = await getattr(playwright, engine).launch()
                for number, model in enumerate(models):
                    other = models[(number + 1) % len(models)]
                    for test in (functools.partial(updated, engine, browser, address, before, after, model, folders),
                                 *(functools.partial(old_page, engine, browser, address, before, after, model, other, folders, script) for script in (False, True))):
                        try:
                            await test()
                        except Exception as error:
                            check(f"{engine} {model}: ran to its end", False, repr(error)[:400])
                if not arguments.before:
                    await one_file(engine, browser, address, before, after, models[1], models[0], over)
                await browser.close()
    server.shutdown()
    print(f"\n{len(FAILED)} failed" if FAILED else "\nall passed")
    sys.exit(bool(FAILED))


if __name__ == "__main__":
    asyncio.run(main())
