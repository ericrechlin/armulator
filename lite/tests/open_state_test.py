#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-2.0-or-later
"""Open State asks before it replaces the calculator on the page, as a state file dropped on the page does.

    python3 lite/tests/open_state_test.py [chromium] [firefox] [--models 35s,30b] [--site]

It drives the pages in build/, opened as files, or with --site the web site in build/site/. A calculator is saved to a
file and goes on; then the file is opened. A no (Cancel, or Esc) leaves the calculator as it is, also in the browser's
storage; so does a damaged file, which is refused without a question. A yes opens it. A calculator that nothing was done
with yet has nothing to lose and is replaced without a question; one that was loaded again is not such a one. The files
of the 17bII+, 300s and 300s+ have a sum over all of them: any changed bit is refused, in the browser's storage as well.
"""
import argparse
import asyncio
import base64
import json
import sys
from pathlib import Path

from PIL import ImageChops
from playwright.async_api import async_playwright

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "site/tests"))
from served import mark, site  # noqa: E402
from site_test import FAILURES, Calculator, check, english17, graphing39, prime  # noqa: E402

PAGES = {"10bii": "10biiplus", "17b": "17biiplus"}
EQUALS = ("10bii", "30b", "20b", "17b", "300s", "300splus")   # the others have Enter
LOADING = "document.getElementById('load-dialog').dataset.state"
PROGRAM = b"EXPORT ONE()\r\nBEGIN\r\n  RETURN 1;\r\nEND;\r\n"
QUESTION = "Open this saved calculator? It replaces the one on this page."
SUMMED = ("17b", "300s", "300splus")
# Opens the file once for each changed bit: every bit of the two lines before the memory, and one in 2000 places in it.
FLIPS = """async text => {
    const bytes = Uint8Array.from(atob(text), c => c.charCodeAt(0)), input = document.getElementById("state-file");
    const said = document.getElementById("settings-status"), ask = window.confirm, taken = [];
    const body = bytes.indexOf(10, bytes.indexOf(10) + 1) + 1, step = Math.max(1, Math.floor((bytes.length - body) / 2000));
    const bits = [];
    for (let at = 0; at < body; at++) for (let bit = 0; bit < 8; bit++) bits.push([at, bit]);
    for (let at = body, n = 0; at < bytes.length; at += step) bits.push([at, n++ % 8]);
    let asked = 0;
    window.confirm = () => { asked++; return false; };
    for (const [at, bit] of bits) {
        const changed = bytes.slice(), files = new DataTransfer();
        changed[at] ^= 1 << bit;
        files.items.add(new File([changed], "x.state"));
        said.textContent = "";
        const before = asked;
        input.files = files.files;
        input.dispatchEvent(new Event("change"));
        const end = performance.now() + 5000;
        while (asked === before && !said.textContent.includes("could not be opened") && performance.now() < end)
            await new Promise(done => setTimeout(done));
        if (!said.textContent.includes("could not be opened")) taken.push([at, bit, said.textContent]);
    }
    window.confirm = ask;
    said.textContent = "";
    return [bits.length, taken.length, taken.slice(0, 5)];
}"""
# The calculator in the browser's storage: with `flip` one bit of its memory is changed. Its time and all its bytes.
STORAGE = """async flip => {
    const wait = request => new Promise((done, failed) => { request.onsuccess = () => done(request.result); request.onerror = () => failed(request.error); });
    const names = (await indexedDB.databases()).map(d => d.name).filter(name => /^(17b|300s|300splus)-lite:/.test(name));
    if (names.length !== 1) throw new Error("databases " + names);
    const db = await wait(indexedDB.open(names[0])), record = await wait(db.transaction("state").objectStore("state").get("current"));
    if (flip) {
        record.state[record.state.length >> 1] ^= 1;
        await wait(db.transaction("state", "readwrite").objectStore("state").put(record, "current"));
    }
    db.close();
    return [record.saved, record.sum, Array.from(record.state).join()].join();
}"""
PUBLIC = {"10bii": "0a45e8a1d9e5efdaadd74500", "35s": "dafd8fd2fac657e0224cbeb2",
          "33s": "b9ccd39f77cea01ea54c4f18", "39gii": "3070b15d1f55a363334380ec"}


class Asked(Calculator):
    """Answers the page's questions with `answer` and keeps them."""

    async def open(self, model=None):
        self.answer, self.asked = True, []

        async def reply(dialog):
            self.asked.append(dialog.message)
            await (dialog.accept() if self.answer else dialog.dismiss())
        self.page = await self.context.new_page()
        self.page.on("pageerror", lambda error: self.errors.append(str(error)))
        self.page.on("dialog", lambda dialog: asyncio.ensure_future(reply(dialog)))
        await self.page.goto(self.address + (mark(model) if model else ""))
        await self.ready()
        return self

    async def again(self):
        await self.js("void (window.before = true, setTimeout(() => location.reload()))")
        if not await self.until("window.before === undefined", 40):
            raise RuntimeError("the page was not loaded again")
        await self.ready()

    async def state(self):
        async with self.page.expect_download() as coming:
            await self.js("document.getElementById('state-save').click()")
        return Path(await (await coming.value).path()).read_bytes()

    async def open_state(self, data, answer):
        """By Settings; returns the questions, and what Settings says if it is still open."""
        self.answer, self.asked = answer, []
        await self.js("document.getElementById('settings-link').click()")
        await self.page.set_input_files("#state-file", {"name": "x.state", "mimeType": "application/octet-stream", "buffer": data})
        for _ in range(150):   # until it is opened, refused or left
            await asyncio.sleep(.2)
            said = await self.js("document.getElementById('settings').open ? document.getElementById('settings-status').textContent : null")
            if said != "Opening…" and (said or said is None or self.asked):
                break
        await asyncio.sleep(1)
        said = await self.js("document.getElementById('settings').open ? document.getElementById('settings-status').textContent : null")
        await self.js("document.getElementById('settings').close()")
        await asyncio.sleep(1)
        return self.asked, said


def apart(one, other):
    """How many points of two pictures differ. A cursor or a clock are some of them."""
    return sum(1 for point in ImageChops.difference(one, other).convert("L").getdata() if point > 40)


async def looks(calc, want, other):
    """Whether the glass shows `want` and not `other`."""
    for _ in range(10):
        now = await calc.screen()
        if apart(now, want) * 2 < apart(now, other):
            return True
        await asyncio.sleep(.5)
    return False


async def one(browser, address, model, on_site):
    name, end = model + (" on the site" if on_site else ""), "=" if model in EQUALS else "Enter"
    chosen = model if on_site else None
    contexts = []

    async def fresh():
        contexts.append(await browser.new_context(viewport={"width": 1100, "height": 850}, accept_downloads=True))
        return await Asked(contexts[-1], address).open(chosen)
    try:
        calc = await fresh()
        if model == "prime":
            await prime(calc)
        elif model == "39gii":
            await graphing39(calc)
        elif model == "17b":
            await english17(calc)
        await calc.keys("1", "2", end)
        await calc.stored()
        kept, data = await calc.screen(), await calc.state()
        await calc.keys("3", "4", "5", end)
        await calc.stored()
        work = await calc.screen()
        check(f"{name}: the two calculators can be told apart", apart(kept, work) > 20, str(apart(kept, work)))
        asked, said = await calc.open_state(data[:len(data) * 2 // 3], True)
        check(f"{name}: a damaged file is refused without a question", not asked and "could not be opened" in (said or ""), f"{asked} {said!r}")
        check(f"{name}: and changes nothing", await looks(calc, work, kept))
        if model == "prime":
            for header in (b"{", b"null"):
                asked, said = await calc.open_state(b"PRIMESTATE1\n" + header + b"\n", True)
                check(f"{name}: a broken header has a plain explanation",
                      not asked and said == "The state could not be opened: The state file is damaged.", repr(said))
            check(f"{name}: the calculator stays after a broken header", await looks(calc, work, kept))
        if model in PUBLIC:
            # Exercise the build and firmware checks independently of the core's state reader.
            magic, header, body = data.split(b"\n", 2)

            def marked(**fields):
                return b"\n".join((magic, json.dumps(json.loads(header) | fields).encode(), body))

            wrong = PUBLIC["33s" if model == "35s" else "35s"]
            asked, said = await calc.open_state(marked(build=wrong), True)
            check(f"{name}: another model's 1.0 mark is refused", not asked and "another version" in (said or ""))
            old = PUBLIC[model]
            asked, said = await calc.open_state(marked(build=old, rom="other", firmware="other"), True)
            check(f"{name}: the 1.0 mark still requires the same firmware", not asked and "another firmware" in (said or ""))
            asked, said = await calc.open_state(marked(build=old), False)
            check(f"{name}: this calculator's own 1.0 mark reaches confirmation", asked == [QUESTION] and said == "")
        asked, said = await calc.open_state(data, False)
        check(f"{name}: Open State asks, once", asked == [QUESTION], str(asked))
        check(f"{name}: after a no Settings is still there and says nothing", said == "", repr(said))
        check(f"{name}: and the calculator stays", await looks(calc, work, kept))
        await asyncio.sleep(2)   # a save would have come by now
        await calc.again()
        check(f"{name}: also when it is loaded again", await looks(calc, work, kept))
        asked, said = await calc.open_state(data, False)
        check(f"{name}: it asks for a calculator that was only loaded, too", asked == [QUESTION], str(asked))
        check(f"{name}: and that one stays as well", await looks(calc, work, kept))
        asked, said = await calc.open_state(data, True)
        check(f"{name}: after a yes the file opens", asked == [QUESTION] and said is None and await looks(calc, kept, work), f"{asked} {said!r}")
        await calc.stored()
        await calc.again()
        check(f"{name}: and is the stored calculator now", await looks(calc, kept, work))
        new = await fresh()
        asked, said = await new.open_state(data, False)
        check(f"{name}: a new calculator that nothing was done with is replaced without a question",
              not asked and said is None and await looks(new, kept, work), f"{asked} {said!r}")
        await new.keys("3", "4", "5", end)
        asked, said = await new.open_state(data, False)
        check(f"{name}: and the one that came is asked for again", asked == [QUESTION], str(asked))
        if model in SUMMED:
            tried, taken, which = await new.js(f"({FLIPS})({json.dumps(base64.b64encode(data).decode())})")
            check(f"{name}: a file with one changed bit is refused, wherever it is", tried > 2000 and not taken, f"{taken} of {tried} opened: {which}")
            await calc.stored()
            damaged = await calc.js(f"({STORAGE})(true)")
            await calc.again()
            said = await calc.js("document.getElementById('status').textContent")
            check(f"{name}: a stored calculator with one changed bit is not opened", "could not be opened" in said and "kept" in said, said)
            await calc.keys("6", "7", "8", end)
            await asyncio.sleep(4)
            check(f"{name}: and is not saved over", await calc.js(f"({STORAGE})(false)") == damaged)
            await calc.again()
            check(f"{name}: nor after another reload", await calc.js(f"({STORAGE})(false)") == damaged)
        if model == "10bii":
            # The old processor stops getting frames after Open State. Its reset returns after ten seconds.
            new.answer = True
            await new.js("""() => {
              const speed = document.getElementById("speed");
              speed.value = 0; speed.oninput();
              document.getElementById("restart").click();
            }""")
            asked, said = await new.open_state(data, True)
            check(f"{name}: Open State during a slow reset", asked == [QUESTION] and said is None and
                  await new.js("document.getElementById('restart').disabled") and await looks(new, kept, work))
            await new.js("() => { const speed = document.getElementById('speed'); speed.value = 3; speed.oninput(); }")
            await new.keys("7", "8", end)
            await new.stored()
            entered = await new.screen()
            finished = await new.until("!document.getElementById('restart').disabled", 25)
            await asyncio.sleep(3)
            check(f"{name}: finishing reset leaves the new entry alone", finished and apart(entered, kept) > 20
                  and await looks(new, entered, kept))
            await new.again()
            check(f"{name}: and the entry survives a reload", await looks(new, entered, kept))
            await new.keys("c", *"123456")
            await new.until("lite.waiting()")
            digits = await new.js("lite.display().cells")
            await new.keys("c")
            await new.js("() => { const speed = document.getElementById('speed'); speed.value = 0; speed.oninput(); }")
            await new.page.keyboard.type("123456", delay=100)
            await asyncio.sleep(2.5)
            pending = await new.state()
            check(f"{name}: saved with keystrokes still waiting", await new.stored() and
                  await new.js("lite.speed().mhz === .5 && !lite.waiting()") and await new.js("lite.display().cells") != digits)
            await new.again()
            check(f"{name}: all six digits after reload", await new.until("lite.waiting()", 20)
                  and await new.js("lite.display().cells") == digits)
            asked, said = await new.open_state(pending, True)
            check(f"{name}: all six digits from the state file", asked == [QUESTION] and said is None
                  and await new.until("lite.waiting()", 20) and await new.js("lite.display().cells") == digits)
        if model == "prime":   # what comes onto its drive counts, too, as the first thing done with a new one
            loaded = await fresh()
            await loaded.js("document.getElementById('load-link').click()")
            await loaded.page.set_input_files("#load-input", {"name": "ONE.txt", "mimeType": "text/plain", "buffer": PROGRAM})
            await loaded.until(f"{LOADING} === 'review'", 60)
            await loaded.js("document.getElementById('load-send').click()")
            done = await loaded.until(f"{LOADING} === 'done'", 240)
            await loaded.js("document.getElementById('load-dialog').close()")
            asked, said = await loaded.open_state(data, False)
            check(f"{name}: a new calculator that a program was loaded to is asked for", done and asked == [QUESTION], f"{done} {asked} {said!r}")
            if on_site:
                # The file list and Settings can be open side by side. Only the second calculator has ONE.
                with_one = await loaded.state()
                other = {"name": "ONE.txt", "mimeType": "text/plain", "buffer": PROGRAM.replace(b"RETURN 1", b"RETURN 2")}
                await calc.page.set_input_files("#load-input", other)
                ready = await calc.until(f"{LOADING} === 'review' && !document.getElementById('load-send').disabled", 60)
                asked, said = await calc.open_state(with_one, True)
                check(f"{name}: changing calculators discards the pending file review", ready and asked == [QUESTION] and said is None
                      and await calc.js("!document.getElementById('load-dialog').open && document.getElementById('load-send').disabled"))
                await calc.page.set_input_files("#load-input", other)
                conflict = await calc.until(f"{LOADING} === 'review' && document.getElementById('load-rows').textContent.includes('already on')", 60)
                check(f"{name}: ONE on the second calculator needs permission to replace it",
                      conflict and await calc.js("!document.getElementById('load-0-include').checked && document.getElementById('load-send').disabled"))
                await calc.js("document.getElementById('load-dialog').close()")
                await loaded.js("document.getElementById('save-link').click()")
                listed = await loaded.until("document.getElementById('save-list').textContent.includes('ONE')", 90)
                await loaded.js("document.getElementById('save-dialog').close()")
                asked, said = await loaded.open_state(data, True)
                reading = await loaded.js("""() => {
                  const get = id => document.getElementById(id);
                  get("save-link").click();
                  get("save-all-items").click();
                  return [(globalThis.primeLite ?? globalThis.lite).files().busy(), get("save-zip").disabled,
                          get("save-list").childElementCount];
                }""")
                check(f"{name}: no download from the last calculator while reading the next one",
                      listed and asked == [QUESTION] and said is None and reading == [True, True, 0], str(reading))
                check(f"{name}: the new list has no ONE", await loaded.until(f"!{loaded.hooks()}.files().busy()", 90)
                      and not await loaded.js("document.getElementById('save-status').textContent")
                      and not await loaded.js("document.getElementById('save-list').textContent.includes('ONE')"))
                # While the same calculator's review stays open, put ONE on its drive through the link.
                await new.page.set_input_files("#load-input", other)
                ready = await new.until(f"{LOADING} === 'review' && !document.getElementById('load-send').disabled", 60)
                await new.page.evaluate("""async bytes => {
                    window.beforeWrite = primeLite.machine().ex.prime_disk_version();
                    await primeLite.files().session(link => link.sendFile({
                        type: 6, name: 'ONE', data: new Uint8Array(bytes)
                    }), {write: true});
                }""", list(b"\xff\xfe" + PROGRAM.decode().encode("utf-16-le")))
                changed = await new.until("primeLite.machine().ex.prime_disk_version() !== window.beforeWrite", 30)
                await asyncio.sleep(2)
                await new.js("document.getElementById('load-send').click()")
                await new.until(f"{LOADING} !== 'busy'", 90)
                check(f"{name}: Send checks the changed drive and asks before replacing ONE",
                      ready and changed and await new.js(f"{LOADING} === 'review' && document.getElementById('load-rows').textContent.includes('already on')"
                                                        " && !document.getElementById('load-0-include').checked && document.getElementById('load-send').disabled"))
                program = await new.js("""async () => {
                    const files = await primeLite.files().session(link => link.backup());
                    const one = files.find(f => f.type === 6 && f.name === 'ONE');
                    return one ? new TextDecoder("utf-16le").decode(one.data) : "";
                }""")
                check(f"{name}: ONE still returns 1", "RETURN 1;" in program, program[:200])
        check(f"{name}: no errors", not calc.errors + new.errors, str((calc.errors + new.errors)[:3]))
    except Exception as error:
        check(f"{name}: ran", False, repr(error)[:400])
    finally:
        for context in contexts:
            await context.close()


async def main():
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("engines", nargs="*", default=["chromium", "firefox"])
    parser.add_argument("--models", default="prime,39gii,35s,33s,30b,20b,10bii")
    parser.add_argument("--site", action="store_true")
    arguments = parser.parse_args()
    models = arguments.models.split(",")

    async def run(address):
        async with async_playwright() as playwright:
            for engine in arguments.engines:
                print(f"== {engine}", flush=True)
                browser = await getattr(playwright, engine).launch()
                for model in models:
                    await one(browser, address or (ROOT / "build" / f"{PAGES.get(model, model)}.html").as_uri(), model, bool(address))
                await browser.close()
    if arguments.site:
        with site(*models) as address:
            await run(address)
    else:
        await run(None)
    print(f"\n{len(FAILURES)} failed" if FAILURES else "\nall passed")
    raise SystemExit(bool(FAILURES))


if __name__ == "__main__":
    asyncio.run(main())
