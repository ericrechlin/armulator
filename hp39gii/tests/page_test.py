#!/usr/bin/env python3
"""Browser test of the single-file page with the user's own firmware.sb (skipped when it is absent).
usage: page_test.py PAGE.HTML FIRMWARE.SB OUTDIR   (Chromium and Firefox)"""
import sys, os, time
from playwright.sync_api import sync_playwright
page_html, fw, out = sys.argv[1:4]
os.makedirs(out, exist_ok=True)
def screen_hash(pg):
    return pg.evaluate("""() => { const d = document.getElementById('lcd').getContext('2d').getImageData(0,0,256,127).data; let h = 0; for (let i = 0; i < d.length; i += 4) h = (h * 31 + d[i]) | 0; return h; }""")
def dark_rows(pg):
    return pg.evaluate("""() => { const d = document.getElementById('lcd').getContext('2d').getImageData(0,0,256,127).data; let n = 0; for (let y = 0; y < 127; y++) { let c = 0; for (let x = 0; x < 256; x++) if (d[(y*256+x)*4+3] > 0 && d[(y*256+x)*4] < 90) c++; if (c > 200) n++; } return n; }""")
ok = True
with sync_playwright() as p:
    for name in ("chromium", "firefox"):
        br = getattr(p, name).launch()
        pg = br.new_page(viewport={"width": 480, "height": 900})
        errs = []
        pg.on("pageerror", lambda e: errs.append(str(e)))
        pg.on("console", lambda m: errs.append(m.text) if m.type == "error" else None)
        pg.goto("file://" + os.path.abspath(page_html))
        pg.set_input_files("#file", fw)
        t0 = time.time()
        while time.time() - t0 < 30 and dark_rows(pg) < 8:
            time.sleep(0.2)
        h0 = screen_hash(pg); boot_s = time.time() - t0
        pg.screenshot(path=f"{out}/{name}-language.png")
        pg.keyboard.press("Enter")                    # OK on the language list? (Enter = ENTER key)
        time.sleep(1.5)
        h1 = screen_hash(pg)
        pg.screenshot(path=f"{out}/{name}-after-enter.png")
        for k in "7", "8", "+", "9":
            pg.keyboard.press(k); time.sleep(0.15)
        time.sleep(1.0)
        pg.click('#keys button[data-code="16"]')    # first keypad key
        time.sleep(0.8)
        pg.screenshot(path=f"{out}/{name}-typed.png")
        h2 = screen_hash(pg)
        print(name, "boot %.1fs" % boot_s, "language screen" if h0 else "?", "changed after Enter:", h1 != h0, "changed after typing:", h2 != h1, "errors:", errs)
        if h1 == h0 or h2 == h1 or errs: ok = False
        br.close()

# remembered memory: type a calculation, wait for the autosave, reload, and the same screen must come back
with sync_playwright() as p:
    for name in ("chromium", "firefox"):
        br = getattr(p, name).launch()
        ctx = br.new_context(viewport={"width": 480, "height": 900})
        pg = ctx.new_page()
        errs = []
        pg.on("pageerror", lambda e: errs.append(str(e)))
        url = "file://" + os.path.abspath(page_html)
        pg.goto(url)
        pg.check("#remember")
        pg.set_input_files("#file", fw)
        t0 = time.time()
        while time.time() - t0 < 30 and dark_rows(pg) < 8:
            time.sleep(0.2)
        pg.keyboard.press("Enter"); time.sleep(1.5)
        for k in "7", "+", "8":
            pg.keyboard.press(k); time.sleep(0.2)
        pg.keyboard.press("Enter"); time.sleep(1.5)
        time.sleep(6)                                   # the page saves every 5 seconds
        h_before = screen_hash(pg)
        pg.reload()
        t0 = time.time()
        while time.time() - t0 < 30 and not pg.evaluate("() => !document.getElementById('calc').classList.contains('hide')"):
            time.sleep(0.2)
        time.sleep(0.5)
        h_after = screen_hash(pg)
        pg.screenshot(path=f"{out}/{name}-restored.png")
        same = h_before == h_after
        # Reset erases the memory
        pg.click("#reset"); time.sleep(3)
        pg.keyboard.press("Enter"); time.sleep(0.5)
        print(name, "memory restored after reload:", same, "errors:", errs)
        if not same or errs: ok = False
        br.close()
sys.exit(0 if ok else 1)
