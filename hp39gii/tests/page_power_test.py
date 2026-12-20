#!/usr/bin/env python3
"""OFF (SHIFT, then ON/C) blanks the screen and stops the calculator; only ON/C wakes it, to the same screen and variables (Chromium and Firefox).
usage: page_power_test.py PAGE.HTML FIRMWARE.SB"""
import sys, os, time
from playwright.sync_api import sync_playwright
page_html, fw = sys.argv[1:3]; ok = True
def screen(pg):
    return pg.evaluate("""() => { const p = core.core39_frame(); const px = new Uint8Array(core.memory.buffer, p, 256*127); let h = 0; for (let i = 0; i < px.length; i++) h = (h*31 + px[i]) | 0; return h; }""")
def shown(pg):    # what the page draws on the LCD canvas (the blank screen is not in the core)
    return pg.evaluate("() => { const d = img.data; let h = 0; for (let i = 0; i < d.length; i += 4) h = (h*31 + d[i]) | 0; return h; }")
def key(pg, c, wait=0.4):
    pg.evaluate("press(%d)" % c); time.sleep(wait)
with sync_playwright() as p:
    for name in ("chromium", "firefox"):
        br = getattr(p, name).launch(); pg = br.new_page(viewport={"width": 480, "height": 900}); errs = []
        pg.on("pageerror", lambda e: errs.append(str(e)))
        pg.goto("file://" + os.path.abspath(page_html)); pg.set_input_files("#file", fw); time.sleep(2.5)
        key(pg, 50, 1.5)
        for c in (38, 0, 36, 16, 50): key(pg, c, 0.5)                 # 5 STO> A ENTER
        time.sleep(1); before = screen(pg); shown_before = shown(pg); t0 = pg.evaluate("core.core39_ticks()")
        key(pg, 41); key(pg, 46, 1.0)                                  # OFF
        t1 = pg.evaluate("core.core39_ticks()"); time.sleep(1.5); t2 = pg.evaluate("core.core39_ticks()")
        blank = shown(pg) != shown_before and pg.evaluate("off")
        key(pg, 42, 0.5); still_off = pg.evaluate("off")              # another key does not wake it
        key(pg, 46, 1.0); on = not pg.evaluate("off")                  # ON/C does
        time.sleep(1); after = screen(pg); back = shown(pg) == shown_before
        # ten idle minutes switch it off as well (the page's timer, moved forward)
        pg.evaluate("clearTimeout(idleT); idleT = setTimeout(powerOff, 300)"); time.sleep(1.0); idle_off = pg.evaluate("off")
        key(pg, 46, 1.0); idle_on = not pg.evaluate("off"); back2 = shown(pg) == shown_before
        print(name, "off:", blank, "| clock stopped:", t2 == t1, "| other key keeps it off:", still_off, "| ON/C wakes:", on,
              "| same screen back:", after == before and back, "| idle off and on again:", idle_off and idle_on and back2, "| errors:", errs)
        if not (blank and t2 == t1 and still_off and on and after == before and back and idle_off and idle_on and back2) or errs: ok = False
        br.close()
sys.exit(0 if ok else 1)
