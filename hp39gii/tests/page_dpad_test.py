#!/usr/bin/env python3
"""The four zones of the cursor button send Up, Down, Left, Right, and a key held down keeps one press (Chromium and Firefox).
usage: page_dpad_test.py PAGE.HTML FIRMWARE.SB"""
import sys, os, time
from playwright.sync_api import sync_playwright
page_html, fw = sys.argv[1:3]
ok = True
with sync_playwright() as p:
    for name in ("chromium", "firefox"):
        br = getattr(p, name).launch()
        pg = br.new_page(viewport={"width": 480, "height": 900}); errs = []
        pg.on("pageerror", lambda e: errs.append(str(e)))
        pg.goto("file://" + os.path.abspath(page_html)); pg.set_input_files("#file", fw); time.sleep(2.5)
        pg.keyboard.press("Enter"); time.sleep(1.5)
        pg.evaluate("() => { window.__k = []; const o = press; press = (c) => { window.__k.push(c); o(c); }; }")
        box = pg.locator("#dpad").bounding_box(); w, h = box["width"], box["height"]
        for z, (fx, fy) in {"u": (.5, .16), "d": (.5, .84), "l": (.16, .5), "r": (.84, .5)}.items():
            pg.click("#dpad .z." + z, position={"x": w * fx, "y": h * fy}); time.sleep(0.2)
        got = pg.evaluate("window.__k"); want = [9, 15, 14, 10]
        pg.evaluate("window.__k = []")
        pg.click('#keys button[data-code="42"]'); time.sleep(0.2)          # a key press sends the code once
        got2 = pg.evaluate("window.__k")
        pg.evaluate("window.__k = []")                                     # holding an arrow repeats, holding a digit does not
        pg.hover('#keys button[data-code="42"]'); pg.mouse.down(); time.sleep(1.2); pg.mouse.up()
        held1 = pg.evaluate("window.__k.length"); pg.evaluate("window.__k = []")
        pg.hover('#dpad .z.d', position={"x": w * .5, "y": h * .84}); pg.mouse.down(); time.sleep(1.2); pg.mouse.up()
        heldd = pg.evaluate("window.__k.length"); time.sleep(0.4); after = pg.evaluate("window.__k.length")
        print(name, "held 1 key:", held1, "presses; held Down:", heldd, "presses; none after release:", after == heldd)
        if held1 != 1 or heldd < 5 or after != heldd: ok = False
        pg.evaluate("window.__k = []")                                     # ON/C alone sends one press; held with + it changes the contrast and sends nothing
        pg.click('#keys button[data-code="46"]'); time.sleep(0.2); onc = pg.evaluate("window.__k.slice()"); pg.evaluate("window.__k = []")
        c0 = pg.evaluate("contrast"); bg0 = pg.evaluate("getComputedStyle(document.getElementById('lcd')).backgroundColor")
        pg.hover('#keys button[data-code="46"]'); pg.mouse.down()
        pg.dispatch_event('#keys button[data-code="45"]', "pointerdown"); pg.dispatch_event('#keys button[data-code="45"]', "pointerup")
        pg.dispatch_event('#keys button[data-code="45"]', "pointerdown"); pg.dispatch_event('#keys button[data-code="45"]', "pointerup")
        pg.dispatch_event('#keys button[data-code="46"]', "pointerup"); pg.mouse.up(); time.sleep(0.2)
        c1 = pg.evaluate("contrast"); bg1 = pg.evaluate("getComputedStyle(document.getElementById('lcd')).backgroundColor"); sent = pg.evaluate("window.__k")
        print(name, "ON/C alone:", onc, "| ON/C held with + twice: contrast", c0, "->", c1, "screen color changed:", bg0 != bg1, "codes sent:", sent)
        if onc != [46] or c1 != c0 + 2 or bg0 == bg1 or sent != []: ok = False
        print(name, "dpad codes", got, "ok" if got == want else "WRONG", "| key 1 sends", got2, "| errors:", errs)
        if got != want or got2 != [42] or errs: ok = False
        br.close()
sys.exit(0 if ok else 1)
