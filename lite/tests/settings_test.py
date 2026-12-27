#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-2.0-or-later
"""A setting is still there when the page is loaded again right after it was changed.

    python3 lite/tests/settings_test.py [chromium] [firefox] [--models 35s,30b] [--site]

It drives the pages in build/, opened as files, or with --site the web site in build/site/. Every setting is changed and
the page loaded again in the same task, so that nothing done later could still store it. Chromium at times shows such a
page an empty localStorage, for as long as it is open, and more seldom an empty sessionStorage too. That comes by chance,
so it is also made here: with the mark EMPTY in its name, which outlasts loading, a page finds nothing in localStorage,
and with BOTH nothing in either.

Where the places a setting is kept in disagree, the newest counts: an old localStorage does not bring back what was
changed since, and what another tab changed later is there in this one when it is loaded again.
"""
import argparse
import asyncio
import functools
import http.server
import sys
import threading
from pathlib import Path

from playwright.async_api import Error, async_playwright

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "site/tests"))
from served import mark  # noqa: E402
PAGES = {"10bii": "10biiplus", "17b": "17biiplus"}
failed = []


def check(name, good, detail=""):
    print(f"{'ok  ' if good else 'FAIL'}  {name}{f' — {detail}' if detail and not good else ''}", flush=True)
    if not good:
        failed.append(name)


EMPTY = """(() => {
    const get = Storage.prototype.getItem;
    Storage.prototype.getItem = function (key) { return window.name === "BOTH" || window.name === "EMPTY" && this === localStorage ? null : get.call(this, key); };
})()"""
# What the page shows of its settings, not what is stored.
SHOWN = """() => {
    const $ = id => document.getElementById(id), all = {};
    all.theme = document.documentElement.dataset.theme ?? "auto";
    all.header = $("toolbar").hidden;
    all.zoom = $("zoom").value;
    if (!$("compact-button").hidden) all.compact = $("compact-button").getAttribute("aria-pressed");
    for (const id of ["speed", "grid", "overlay"]) if ($(id) && !$(id).closest("[hidden]")) all[id] = $(id).type === "checkbox" ? $(id).checked : $(id).value;
    return all;
}"""
CHANGE = """() => {
    const $ = id => document.getElementById(id);
    const tell = (e, ...types) => { for (const type of types) e.dispatchEvent(new Event(type, { bubbles: true })); };
    const collapsed = $("toolbar").hidden;
    if (collapsed) $("expand-header").click();   // the site has the zoom there
    $("theme").click();
    if (!$("compact-button").hidden) $("compact-button").click();
    for (const id of ["speed", "grid", "overlay", "zoom"]) {
        const e = $(id);
        if (!e || e.disabled || e.closest("[hidden]")) continue;   // the 20b has no overlay
        if (e.type === "checkbox") e.click();
        else if (e.tagName === "SELECT") {
            e.value = [...e.options].find(o => !o.selected && !o.disabled && !o.hidden).value;
            tell(e, "input", "change");
        } else {
            e.value = e.value === e.min ? e.max : e.min;
            tell(e, "input", "change");
        }
    }
    if (!collapsed) $("collapse-header").click();
}"""


async def settled(page):
    """Asked again and again from here: the page allows no eval, which waiting in it would need."""
    for _ in range(900):
        try:
            if await page.evaluate("window.before !== 1 && !!document.querySelector('#stage[data-running]')"):
                return
        except Error:
            pass   # between the two pages
        await asyncio.sleep(.1)
    raise TimeoutError("the calculator did not start")


async def speed_fits(page, name):
    await page.set_viewport_size({"width": 390, "height": 844})
    await page.click("#settings-link")
    await page.wait_for_selector("#speed-value")
    right, edge = await page.evaluate("""() => {
        const output = document.getElementById("speed-value"), range = document.createRange();
        range.selectNodeContents(output);
        return [Math.max(...Array.from(range.getClientRects(), r => r.right)),
                output.closest("dialog").getBoundingClientRect().right];
    }""")
    check(f"{name}: Speed fits in Settings on a phone", right <= edge, f"ends at {right}, edge {edge}")
    await page.keyboard.press("Escape")
    await page.set_viewport_size({"width": 1100, "height": 850})


async def one(browser, address, name, times):
    context = await browser.new_context(viewport={"width": 1100, "height": 850})
    try:
        await context.add_init_script(EMPTY)
        page = await context.new_page()
        await page.goto(address)
        await settled(page)
        check(f"{name}: checkboxes precede their text", await page.evaluate("""() =>
            [...document.querySelectorAll('#settings label input[type=checkbox]')].every(
                e => e.parentElement.firstChild === e)"""))
        if name in ("35s", "33s", "10bii"):
            await speed_fits(page, name)
        for empty in ("EMPTY", "BOTH", ""):
            lost = []
            for _ in range(1 if empty else times):
                old = await page.evaluate(SHOWN)
                chosen = await page.evaluate(f"""() => {{ ({CHANGE})(); const shown = ({SHOWN})(); window.before = 1;
                    window.name = '{empty}';
                    setTimeout(() => location.reload()); return shown; }}""")
                if empty:
                    check(f"{name}: every setting was changed", all(chosen[key] != old[key] for key in old), f"{old} {chosen}")
                await settled(page)
                after = await page.evaluate(SHOWN)
                lost += [f"{key}: {chosen[key]} became {after.get(key)}" for key in chosen if chosen[key] != after.get(key)]
            check(f"{name}: no setting is lost by loading it again" + {"EMPTY": " with localStorage empty", "BOTH": " with both storages empty", "": ""}[empty], not lost, "; ".join(lost))
        # localStorage as it was before the last change
        start = await page.evaluate("Object.entries(localStorage)")
        await page.evaluate("document.getElementById('theme').click()")
        await asyncio.sleep(.01)
        chosen = await page.evaluate("""start => { for (const [key, value] of start) localStorage.setItem(key, value); window.before = 1;
            setTimeout(() => location.reload()); return document.documentElement.dataset.theme ?? "auto"; }""", start)
        await settled(page)
        after = (await page.evaluate(SHOWN))["theme"]
        check(f"{name}: an older localStorage does not bring an old setting back", after == chosen, f"{chosen} became {after}")
        # the same page in another tab, changed there last
        other = await context.new_page()
        await other.goto(address)
        await settled(other)
        await page.evaluate("document.getElementById('theme').click()")
        await asyncio.sleep(.3)
        chosen = await other.evaluate("""() => { const e = document.getElementById("theme"); e.click(); const root = document.documentElement;
            if ((root.dataset.theme ?? "auto") === "%s") e.click(); return root.dataset.theme ?? "auto"; }""" % (await page.evaluate(SHOWN))["theme"])
        await asyncio.sleep(.5)
        for empty in ("", "EMPTY"):
            await page.evaluate(f"() => {{ window.before = 1; window.name = '{empty}'; setTimeout(() => location.reload()); }}")
            await settled(page)
            after = (await page.evaluate(SHOWN))["theme"]
            check(f"{name}: what another tab changed later counts" + (" with localStorage empty" if empty else ""), after == chosen, f"{chosen} became {after}")
        # The other tab chooses dark, this one auto, the other auto too: of the last the browser tells only the time.
        choose = "want => { do document.getElementById('theme').click(); while ((document.documentElement.dataset.theme ?? 'auto') !== want); }"
        for tab, want in ((other, "dark"), (page, "auto"), (other, "auto")):
            await tab.evaluate(choose, want)
            await asyncio.sleep(.5)
        await page.evaluate("() => { window.before = 1; window.name = 'EMPTY'; setTimeout(() => location.reload()); }")
        await settled(page)
        after = (await page.evaluate(SHOWN))["theme"]
        check(f"{name}: the same choice in both tabs counts with localStorage empty", after == "auto", f"auto became {after}")
    except Exception as error:
        check(f"{name}: ran", False, repr(error)[:400])
    finally:
        await context.close()


class Quiet(http.server.SimpleHTTPRequestHandler):
    def log_message(self, *arguments):
        pass


async def main():
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("engines", nargs="*", default=["chromium", "firefox"])
    parser.add_argument("--models", default="prime,39gii,35s,33s,30b,20b,10bii")
    parser.add_argument("--site", action="store_true")
    parser.add_argument("--times", type=int, default=3)
    arguments = parser.parse_args()
    build = ROOT / "build"
    server = http.server.ThreadingHTTPServer(("127.0.0.1", 0), functools.partial(Quiet, directory=str(build / "site")))
    threading.Thread(target=server.serve_forever, daemon=True).start()
    async with async_playwright() as playwright:
        for engine in arguments.engines:
            print(f"== {engine}", flush=True)
            browser = await getattr(playwright, engine).launch()
            for model in arguments.models.split(","):
                address = (f"http://127.0.0.1:{server.server_port}/{mark(model)}" if arguments.site
                           else (build / f"{PAGES.get(model, model)}.html").as_uri())
                await one(browser, address, model + (" on the site" if arguments.site else ""), arguments.times)
            await browser.close()
    server.shutdown()
    print(f"\n{len(failed)} failed" if failed else "\nall passed")
    raise SystemExit(bool(failed))


if __name__ == "__main__":
    asyncio.run(main())
