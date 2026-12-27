#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-2.0-or-later
"""Two tabs with the same calculator where the browser has no locks: none writes over what the other stored.

    python3 lite/tests/tabs_test.py [chromium] [firefox] [--models 35s,30b]

Over plain http from a name that is not this computer's own, a page has no navigator.locks. The pages in build/ are
served here under such a name, which only the test's browsers know.
"""
import argparse
import asyncio
import base64
import functools
import gzip
import http.server
import sys
import threading
from pathlib import Path

from playwright.async_api import async_playwright

ROOT = Path(__file__).resolve().parents[2]
PAGES = {"10bii": "10biiplus", "17b": "17biiplus"}
NAME = "calculators.test"
KNOWN = {"chromium": {"args": [f"--host-resolver-rules=MAP {NAME} 127.0.0.1"]},
         "firefox": {"firefox_user_prefs": {"network.dns.localDomains": NAME}}}
PRIME_SHIFT = 41
HOOKS = "(globalThis.primeLite ?? globalThis.lite)"
STORED = """async () => {
    const { name } = (await indexedDB.databases()).find(one => one.name.endsWith(location.pathname));
    return await new Promise(done => {
        const open = indexedDB.open(name, 1);
        open.onsuccess = () => {
            const get = open.result.transaction("state").objectStore("state").get("current");
            get.onsuccess = () => { done(get.result?.saved ?? null); open.result.close(); };
        };
    });
}"""
failed = []


def check(name, good, detail=""):
    print(f"{'ok  ' if good else 'FAIL'}  {name}{f' — {detail}' if detail and not good else ''}", flush=True)
    if not good:
        failed.append(name)


class Tab:
    async def open(self, context, address):
        self.page = await context.new_page()
        self.page.on("dialog", lambda dialog: asyncio.ensure_future(dialog.accept()))
        await self.page.goto(address)
        return await self.ready()

    async def ready(self):
        # Asked from here: the pages' security policy does not let Playwright's own waiting evaluate text.
        for _ in range(600):
            if await self.page.evaluate(f"'running' in document.getElementById('stage').dataset && {HOOKS}?.booting() === false"):
                return self
            await asyncio.sleep(.2)
        raise TimeoutError("the calculator did not start")

    async def type(self, text):
        await self.page.bring_to_front()
        await self.page.locator("#face").focus()
        await self.page.keyboard.type(text, delay=120)

    async def saved(self, before):
        """The time of what is stored, once this tab has stored something newer than `before`; None if that does not come."""
        for _ in range(100):
            if not await self.page.evaluate(f"{HOOKS}.unsaved()"):
                now = await self.page.evaluate(STORED)
                if now != before and now == await self.own():
                    return now
            await asyncio.sleep(.2)
        return None

    async def own(self):
        """The time of what this tab stored or opened last."""
        return await self.page.evaluate("Number(document.getElementById('stage').dataset.saved || 0)")

    async def says(self):
        return await self.page.inner_text("#status")


async def whose(first, second):
    """Which tab stored what is there. The second one may store again at any time, so it is asked before and after."""
    before, stored, after = await second.own(), await first.page.evaluate(STORED), await second.own()
    return "the second" if stored in (before, after) else "the first" if stored == await first.own() else f"neither: {stored}"


async def factory_reset(tab):
    """A failed deletion and a retry while the page is being hidden."""
    page = tab.page
    # The cursor blinks. Compare both lines without it.
    lines = "[0, 1].map(i => (lite.text(i) || '').replaceAll('_', '').trim())"
    stored, screen = await page.evaluate(STORED), await page.evaluate(lines)
    # Hold the store's answer until a key has been pressed on the departing calculator.
    await asyncio.wait_for(page.evaluate("""() => new Promise(waiting => {
        const remove = IDBObjectStore.prototype.delete;
        IDBObjectStore.prototype.delete = function(key) {
            const request = remove.call(this, key);
            const tx = this.transaction;
            queueMicrotask(() => {
                const abort = tx.onabort;
                tx.onabort = () => { window.finish = abort; waiting(); };
            });
            this.transaction.abort();
            return request;
        };
        window.resetting = document.getElementById('reset').onclick()
            .finally(() => { IDBObjectStore.prototype.delete = remove; });
    })"""), 10)
    assert await page.evaluate("document.getElementById('reset').disabled")
    await page.keyboard.press("7")
    await asyncio.sleep(.4)
    check("35s: a key during Factory reset is ignored",
          await page.evaluate(lines) == screen and not await page.evaluate("lite.unsaved()"))
    await page.evaluate("finish(), resetting")
    after, own, current = await page.evaluate(lines), await tab.own(), await page.evaluate(STORED)
    check("35s: a failed Factory reset leaves the calculator and says so",
          "could not be erased" in await tab.says() and after == screen and any(screen)
          and stored is not None and stored == own == current, f"{screen} -> {after}, {stored} {own} {current}, {await tab.says()}")
    await tab.type("7")
    check("35s: input works again after the failed reset", await page.evaluate("lite.unsaved()"))
    hidden = await page.evaluate("""async () => {
        let hidden = false;
        const remove = IDBObjectStore.prototype.delete;
        IDBObjectStore.prototype.delete = function(key) {
            const request = remove.call(this, key);
            hidden = lite.unsaved();
            dispatchEvent(new Event("pagehide"));
            return request;
        };
        lite.press(30);   // 1
        try { await document.getElementById('reset').onclick(); }
        finally { IDBObjectStore.prototype.delete = remove; }
        return hidden;
    }""")
    await tab.ready()
    await asyncio.sleep(2)
    own, current = await tab.own(), await page.evaluate(STORED)
    check("35s: hiding the page during a retry cannot save the old calculator again",
          hidden and current is None and not own, f"hidden during delete {hidden}, page {own}, stored {current}")


async def firmware_change(browser, address):
    """Stay on a 35s after switching firmware, do more work and reload."""
    async with await browser.new_context() as context:
        tab = Tab()
        page = tab.page = await context.new_page()
        asked, stayed = [], asyncio.Event()

        async def answer(dialog):
            asked.append(dialog.message)
            if dialog.type == "beforeunload":
                await dialog.dismiss()
                stayed.set()
            elif "belongs to another firmware" in dialog.message:
                await dialog.dismiss()
            else:
                await dialog.accept()

        page.on("dialog", answer)
        await page.goto(address)
        await tab.ready()
        await tab.type("12")
        assert await tab.saved(None)
        # Give the running calculator a distinct firmware identity.
        packed = await page.evaluate("JSON.parse(document.getElementById('payload').textContent).files['rom.bin']")
        other = bytearray(gzip.decompress(base64.b64decode(packed)))
        other[-1] ^= 1
        async with page.expect_event("load"):
            await page.set_input_files("#rom-file", {"name": "other.bin", "mimeType": "application/octet-stream", "buffer": bytes(other)})
        await tab.ready()
        check("35s: the agreed firmware change asks only once", len(asked) == 1, str(asked))
        await tab.type("34")
        assert await tab.saved(None)
        # Hold the deletion of that firmware until the first new key is down.
        await asyncio.wait_for(page.evaluate("""() => new Promise(waiting => {
            const remove = IDBObjectStore.prototype.delete;
            IDBObjectStore.prototype.delete = function(key) {
                const tx = this.transaction, request = remove.call(this, key);
                IDBObjectStore.prototype.delete = remove;
                queueMicrotask(() => {
                    const done = tx.oncomplete;
                    tx.oncomplete = () => { window.finish = done; waiting(); };
                });
                return request;
            };
            document.getElementById('rom-included').click();
        })"""), 10)
        await page.locator("#face").focus()
        await page.keyboard.press("7")
        await page.evaluate("finish()")
        await asyncio.wait_for(stayed.wait(), 10)
        check("35s: Stay cancels permission to replace the calculator",
              await page.evaluate("!Object.keys(sessionStorage).some(k => k.endsWith(':startOver'))"))
        before = await tab.own()
        await tab.type("8")
        saved = await tab.saved(before)
        asked.clear()
        await page.reload()
        await tab.ready()
        await tab.type("9")
        await asyncio.sleep(2)
        check("35s: the later reload asks again and Cancel keeps the later work",
              len(asked) == 1 and "belongs to another firmware" in asked[0] and saved and saved == await page.evaluate(STORED), str(asked))


async def one(browser, address, name):
    context = await browser.new_context(viewport={"width": 900, "height": 950}, accept_downloads=True)
    try:
        first = await Tab().open(context, address)
        check(f"{name}: the browser gives this page no locks", await first.page.evaluate("!navigator.locks"))
        prime = None
        if name == "prime":
            # A new Prime switches itself off, and is saved for it, half a minute after its last key until its first questions are answered.
            sys.path.insert(0, str(ROOT / "prime/page"))
            from test_lastcalc import ON, Calc, first_run
            prime = Calc("", None)
            prime.page = first.page
            await first_run(prime)
        await first.type("111")
        a = await first.saved(None)
        check(f"{name}: one tab saves", a is not None)
        await first.type("1")
        await first.page.reload()
        await first.ready()
        a = await first.page.evaluate(STORED)
        await first.type("1")
        a = await first.saved(a)
        check(f"{name}: and goes on saving when it is loaded again", a is not None and "another tab" not in await first.says(), await first.says())
        async with first.page.expect_download() as download:
            await first.page.evaluate("document.getElementById('state-save').click()")
        await first.page.set_input_files("#state-file", await (await download.value).path())
        opened = await first.saved(a)
        await first.type("1")
        a = await first.saved(opened)
        check(f"{name}: and after opening a state file", opened is not None and a is not None and "another tab" not in await first.says(),
              f"{opened} {a} {await first.says()}")
        stale = await Tab().open(context, address) if name == "35s" else None
        second = await Tab().open(context, address)
        await second.type("222")
        b = await second.saved(a)
        check(f"{name}: a second tab goes on with it and saves", b is not None and "another tab" not in await second.says(), await second.says())
        if stale:
            await stale.page.bring_to_front()
            await stale.page.evaluate("document.getElementById('reset').click()")
            for _ in range(40):
                if "another tab" in await stale.says() or not await stale.own():
                    break
                await asyncio.sleep(.1)
            check(f"{name}: Factory reset in an idle tab leaves the newer save alone",
                  "changed in another tab" in await stale.says() and await whose(stale, second) == "the second", await stale.says())
            await stale.page.close()
        await first.type("3")
        await asyncio.sleep(5)
        writer = await whose(first, second)
        check(f"{name}: the first one does not write over that", writer == "the second", writer)
        check(f"{name}: and says so", "changed in another tab" in await first.says(), await first.says())
        await first.page.evaluate("dispatchEvent(new Event('pagehide'))")
        await asyncio.sleep(2)
        writer = await whose(first, second)
        check(f"{name}: not when it is left either", writer == "the second", writer)
        if prime:
            # "The calculator is off" takes the place of that message; it is there again once the calculator is on.
            async def off():
                return await first.page.evaluate("!!primeLite.machine().ex.prime_powered_off()")
            await first.page.bring_to_front()
            await prime.keys(PRIME_SHIFT, ON, wait=4)
            switched = await off(), await first.says()
            await prime.keys(ON, wait=4)
            writer = await whose(first, second)
            check(f"{name}: switched off and on again it still says so, and has stored nothing", switched[0] and "is off" in switched[1]
                  and not await off() and "changed in another tab" in await first.says() and writer == "the second",
                  f"{switched} {await off()} {await first.says()} {writer}")
        await second.type("2")
        c = await second.saved(b)
        check(f"{name}: the second one goes on saving", c is not None and "another tab" not in await second.says(), await second.says())
        await first.page.reload()
        await first.ready()
        await first.type("4")
        check(f"{name}: loaded again, the first one goes on with what is stored, and saves", await first.saved(c) is not None
              and "another tab" not in await first.says(), await first.says())
        if name == "35s":
            await factory_reset(first)
            await firmware_change(browser, address)
    except Exception as error:
        check(f"{name}: ran", False, repr(error)[:400])
    finally:
        await context.close()


async def switch_model(browser, address):
    """A tab must not lose its work when the last save before a model change is refused."""
    async with await browser.new_context(accept_downloads=True) as context:
        first = await Tab().open(context, address)
        check("site without locks", await first.page.evaluate("!navigator.locks"))
        await first.page.evaluate("lite.press(15)")  # dismiss the icon, then accept the language
        await asyncio.sleep(1)
        await first.page.evaluate("lite.press(50)")
        await asyncio.sleep(2)
        await first.page.evaluate("lite.press(46)")
        start = await first.saved(None)
        second = await Tab().open(context, address)
        await first.type("111")
        saved = await first.saved(start)
        check("the first tab saved 111", saved is not None)
        entry = "lite.pixels().slice(95 * 256, 111 * 256)"
        a = await first.page.evaluate(entry)
        page = second.page
        await page.evaluate("""() => {
            window.questions = [];
            window.confirm = text => { questions.push(text); return false; };
        }""")
        await second.type("222")
        await page.select_option("#model", "35s")
        for _ in range(65):
            await asyncio.sleep(.1)
            if await page.evaluate("!window.questions || questions.length"):
                break
        stayed = await page.evaluate("""location.hash === '#39gii' && document.getElementById('model').value === '39gii'
            && document.getElementById('model-short').textContent === 'HP 39gII' && window.questions?.length === 1""")
        check("the switch asks before losing 222 and Cancel stays on the 39gII", stayed, page.url)
        if not stayed:
            return
        b = await page.evaluate(entry)
        check("the entries are different", a != b)
        async with page.expect_download() as download:
            await page.evaluate("document.getElementById('state-save').click()")
        await page.evaluate("() => { window.confirm = () => true; }")
        async with page.expect_event("load"):
            await page.select_option("#model", "35s")
        await second.ready()
        check("the next switch works after agreeing", page.url.endswith("#35s"))

        async def shows(p, pixels):
            for _ in range(20):  # both phases of the cursor
                if await p.evaluate(entry) == pixels:
                    return True
                await asyncio.sleep(.15)
            return False

        await first.page.reload()
        await first.ready()
        check("111 is still stored", saved == await first.own() and await shows(first.page, a))
        async with await browser.new_context() as fresh:
            copy = await Tab().open(fresh, address)
            await copy.page.set_input_files("#state-file", await (await download.value).path())
            check("the downloaded file opens with 222", await shows(copy.page, b))


class Quiet(http.server.SimpleHTTPRequestHandler):
    def log_message(self, *arguments):
        pass


async def main():
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("engines", nargs="*", default=["chromium", "firefox"])
    parser.add_argument("--site", action="store_true", help="switch models while saving the 39gII")
    parser.add_argument("--models", default="prime,39gii,35s,33s,30b,20b,10bii")
    arguments = parser.parse_args()
    server = http.server.ThreadingHTTPServer(("127.0.0.1", 0), functools.partial(Quiet, directory=str(ROOT / "build")))
    threading.Thread(target=server.serve_forever, daemon=True).start()
    async with async_playwright() as playwright:
        for engine in arguments.engines:
            print(f"== {engine}", flush=True)
            browser = await getattr(playwright, engine).launch(**KNOWN.get(engine, {}))
            if arguments.site:
                await switch_model(browser, f"http://{NAME}:{server.server_port}/site/#39gii")
            else:
                for model in arguments.models.split(","):
                    await one(browser, f"http://{NAME}:{server.server_port}/{PAGES.get(model, model)}.html", model)
            await browser.close()
    server.shutdown()
    print(f"\n{len(failed)} failed" if failed else "\nall passed")
    raise SystemExit(bool(failed))


if __name__ == "__main__":
    asyncio.run(main())
