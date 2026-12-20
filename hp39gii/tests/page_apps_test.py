#!/usr/bin/env python3
"""The Solve app solves A^2-4=0 to 2, and the Function app plots X^2 symmetrically, in the page (Chromium and Firefox).
usage: page_apps_test.py PAGE.HTML FIRMWARE.SB"""
import sys, os, time
from playwright.sync_api import sync_playwright
page_html, fw = sys.argv[1:3]; ok = True
def screen(pg):
    return pg.evaluate("() => Array.from(document.getElementById('lcd').getContext('2d').getImageData(0,0,256,127).data).filter((v,i)=>i%4==0)")
def keys(pg, codes, wait=0.35):
    for c in codes:
        if c in (9, 10, 14, 15): pg.evaluate("press(%d)" % c)         # the cursor zones overlap at the middle: send the key
        else: pg.click('#keys button[data-code="%d"]' % c)
        time.sleep(wait)
def fresh(br):
    pg = br.new_page(viewport={"width": 480, "height": 900}); pg.errs = []
    pg.on("pageerror", lambda e: pg.errs.append(str(e)))
    pg.goto("file://" + os.path.abspath(page_html)); pg.set_input_files("#file", fw); time.sleep(2.5)
    pg.keyboard.press("Enter"); time.sleep(1.5); return pg
with sync_playwright() as p:
    for name in ("chromium", "firefox"):
        br = getattr(p, name).launch()
        # Solve: A^2-4=0, numeric view, SOLVE from the guess 0; compare with typing 2 into A
        eq = [12, 15, 50, 19, 27, 43, 40, 37, 2, 47, 50, 8]
        a = fresh(br); keys(a, eq); keys(a, [5], 0.5); time.sleep(2.5); solved = screen(a)
        b = fresh(br); keys(b, eq); keys(b, [43, 50], 0.5); time.sleep(1.0); typed = screen(b)
        c = fresh(br); keys(c, eq); time.sleep(1.0); guess = screen(c)
        row = lambda v: v[10 * 256:28 * 256]                    # the line with the value of A
        same = row(solved) == row(typed); moved = row(solved) != row(guess)
        # Function app: F1(X) = X^2, plot; the picture must be left-right symmetric about the axis and not empty
        d = fresh(br); keys(d, [6, 19, 27, 43, 50]); keys(d, [7], 0.5); time.sleep(3.0); pl = screen(d)
        rows = [pl[y * 256:(y + 1) * 256] for y in range(127)]
        dark = sum(1 for r in rows for v in r if v < 100)
        inner = [r[16:240] for r in rows[14:100]]
        left = sum(1 for r in inner for v in r[:112] if v < 100); right = sum(1 for r in inner for v in r[112:] if v < 100)
        print(name, "solve: solved == typed 2:", same, "| moved from the guess:", moved, "| plot dark pixels:", dark, "left/right:", left, right,
              "| errors:", a.errs + b.errs + c.errs + d.errs)
        if not same or not moved or dark < 600 or abs(left - right) > 0.15 * max(left, right) or (a.errs + b.errs + c.errs + d.errs): ok = False
        br.close()
sys.exit(0 if ok else 1)
