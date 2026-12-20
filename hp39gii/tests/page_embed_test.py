#!/usr/bin/env python3
"""A page built with a firmware inside (make page EMBED_FIRMWARE=...): it starts on its own, remembers the calculator's
memory when asked, and "Load another firmware" still takes a file (Chromium and Firefox).
usage: page_embed_test.py PAGE.HTML FIRMWARE.SB"""
import sys, os, time
from playwright.sync_api import sync_playwright
page_html, fw = sys.argv[1:3]; ok = True

def screen(pg):
    return pg.evaluate("() => { const d = img.data; let h = 0, dark = 0; for (let i = 0; i < d.length; i += 4) { h = (h*31 + d[i]) | 0; if (d[i] < 100) dark++; } return [h, dark]; }")

with sync_playwright() as p:
    for name in ("chromium", "firefox"):
        br = getattr(p, name).launch(); pg = br.new_page(viewport={"width": 480, "height": 900}); errs = []
        pg.on("pageerror", lambda e: errs.append(str(e)))
        url = "file://" + os.path.abspath(page_html)
        def running():
            pg.wait_for_function("() => started", timeout=60000); time.sleep(3)
            return screen(pg)[1] > 100 and pg.evaluate("document.getElementById('loader').classList.contains('hide')")
        def key(c, w=0.6): pg.evaluate("press(%d)" % c); time.sleep(w)
        res = {}
        pg.goto(url); res["starts on its own"] = running()
        key(50, 1.5)
        pg.click("summary >> text=Keyboard")        # the help below the calculator
        pg.check("#keepmem"); time.sleep(1)
        before = screen(pg)[0]
        for c in (38, 0, 36, 16, 50): key(c)        # a value into A, so that the screen and memory differ
        typed = screen(pg)[0]; pg.evaluate("saveState()"); time.sleep(1.5)
        pg.reload(); res["remembered"] = running() and typed != before and screen(pg)[0] == typed and pg.is_checked("#keepmem")
        pg.click("#other"); pg.wait_for_selector("#file", state="attached"); time.sleep(2)
        res["chooser"] = pg.evaluate("() => !started && !document.getElementById('loader').classList.contains('hide')")
        pg.set_input_files("#file", fw); res["takes a file"] = running()
        pg.reload(); res["back again"] = running()
        pg.uncheck("#keepmem"); time.sleep(1); pg.reload(); res["forgotten"] = running() and not pg.is_checked("#keepmem")
        res["no errors"] = not errs
        print(name, res, errs); ok &= all(res.values()); br.close()
sys.exit(0 if ok else 1)
