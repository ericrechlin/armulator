#!/usr/bin/env python3
"""The annunciators on the face follow the firmware: SHIFT lights the left arrow, ALPHA A..Z, SHIFT ALPHA a..z; the battery is full; all dark while off.
usage: page_ann_test.py PAGE.HTML FIRMWARE.SB"""
import sys, os, time
from playwright.sync_api import sync_playwright
page_html, fw = sys.argv[1:3]; ok = True
with sync_playwright() as p:
    for name in ("chromium", "firefox"):
        br = getattr(p, name).launch(); pg = br.new_page(viewport={"width": 480, "height": 900}); errs = []
        pg.on("pageerror", lambda e: errs.append(str(e)))
        pg.goto("file://" + os.path.abspath(page_html)); pg.set_input_files("#file", fw); time.sleep(2.5)
        def key(c, w=0.5): pg.evaluate("press(%d)" % c); time.sleep(w)
        def lit(want=None, mask=0xF):
            for _ in range(40):                                  # the calculator answers within a few frames; wait for the expected value
                v = pg.evaluate("annunciators") & mask
                if want is None or v == want: break
                time.sleep(0.1)
            return v
        key(50, 1.5); res = [("home", lit(), 0)]
        bat = pg.evaluate("annunciators") & 0x7C0
        key(41, 0.1); res.append(("SHIFT", lit(1), 1)); key(41, 0.1); res.append(("SHIFT off", lit(0), 0))
        key(36, 0.1); res.append(("ALPHA", lit(4), 4)); key(36, 0.3); key(36, 0.1); res.append(("ALPHA off", lit(0), 0))
        key(41, 0.3); key(36, 0.1); res.append(("SHIFT ALPHA", lit(8, 8), 8))
        on = pg.evaluate("document.querySelectorAll('#ann g.on').length")
        key(36); key(41); key(46, 1.0); dark = pg.evaluate("annunciators") == 0 and pg.evaluate("off")
        good = all(a == b for _, a, b in res) and bat == 0x7C0 and on > 0 and dark and not errs
        print(name, res, "battery full:", bat == 0x7C0, "shapes lit:", on, "dark when off:", dark, "errors:", errs); ok &= good
        br.close()
sys.exit(0 if ok else 1)
