#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-2.0-or-later
"""Every mapped computer key sends the calculator key, or keys, it stands for (Chromium and Firefox).

    python3 hp39gii/tests/keyboard_test.py PAGE.HTML FIRMWARE.SB [chromium] [firefox]
"""
import os
import string
import sys
import time

from playwright.sync_api import sync_playwright

page_html, fw = sys.argv[1:3]
SHIFT, ALPHA = 41, 36
KEYS = {"F1": 0, "F2": 1, "F3": 2, "F4": 3, "F5": 4, "F6": 5,
        "F7": 6, "F8": 7, "F9": 8, "F10": 11, "F11": 12, "F12": 13,
        "Insert": 6, "Home": 7, "PageUp": 8, "Delete": 11, "End": 12, "PageDown": 13,
        "ArrowUp": 9, "ArrowRight": 10, "ArrowLeft": 14, "ArrowDown": 15,
        "Tab": 41, "`": 36, "Backspace": 20, "Enter": 50, "Escape": 46, "Control+z": 46,
        "0": 47, "1": 42, "2": 43, "3": 44, "4": 37, "5": 38, "6": 39, "7": 32, "8": 33, "9": 34,
        "+": 45, "=": 45, " ": 45, "-": 40, "*": 35, "/": 30, ".": 48, "(": 28, ")": 29, ",": 31, "^": 27}
LETTERS = [16, 17, 18, 19, 21, 22, 23, 24, 25, 26, 27, 28, 29, 30, 31, 32, 33, 34, 35, 37, 38, 39, 40, 42, 43, 44]
for i, c in enumerate(string.ascii_lowercase):
    KEYS[c] = KEYS[c.upper()] = LETTERS[i]
# character: (key, ALPHA on, SHIFT on)
CHARS = {"\\": (49, False, False), ";": (49, True, False), ":": (48, True, False), "[": (38, False, True),
         "]": (39, False, True), "{": (33, False, True), "}": (34, False, True), "!": (35, False, True)}
# the state before the character: the keys that lead to it from a clear one, and whether ALPHA is then on
STATES = {"clear": ([], False), "shift": ([SHIFT], False), "alpha": ([ALPHA], True), "alpha lock": ([ALPHA, ALPHA], True),
          "lower case": ([SHIFT, ALPHA], True), "shift in alpha lock": ([ALPHA, ALPHA, SHIFT], True)}
ANNUNCIATORS = "lite.calc().core.core39_annunciators() & 13"
CLEAR = ("() => { const core = lite.calc().core; for (let i = 0; i < 2 && core.core39_annunciators() & 13; i++)"
         " { core.core39_key(36); core.core39_run_ticks(10); } }")


def expected(char, state):
    code, alpha, shift = CHARS[char]
    _, alpha_on = STATES[state]
    want = [SHIFT] if state in ("shift", "lower case", "shift in alpha lock") else []      # SHIFT still lit: taken back
    if alpha and not alpha_on:
        want.append(ALPHA)
    if not alpha and alpha_on:                       # "next letter" (either case) needs two presses to get to off
        want += [ALPHA, ALPHA] if state in ("alpha", "lower case") else [ALPHA]
    return want + ([SHIFT] if shift else []) + [code]


ok = True
with sync_playwright() as p:
    for name in sys.argv[3:] or ["chromium", "firefox"]:
        br = getattr(p, name).launch()
        pg = br.new_page(viewport={"width": 480, "height": 900})
        errs = []
        pg.on("pageerror", lambda e: errs.append(str(e)))
        pg.goto("file://" + os.path.abspath(page_html))
        pg.set_input_files("#firmware-file", fw)
        pg.wait_for_function("() => document.querySelector('#stage').dataset.running !== undefined && !lite.booting()",
                             timeout=90000)
        pg.keyboard.press("ArrowDown")  # goes with the icon a new calculator shows
        time.sleep(1)
        pg.keyboard.press("Enter")
        time.sleep(1.5)
        # Record what reaches the calculator; the plain keys are not passed on.
        pg.evaluate("""() => { window.__k = []; window.__pass = false; const c = lite.calc(), fire = c.fire.bind(c);
            c.fire = code => { window.__k.push(code); if (window.__pass) fire(code); }; }""")
        bad = []
        for key, code in KEYS.items():
            pg.evaluate("window.__k = []")
            pg.keyboard.press(key)
            got = pg.evaluate("window.__k")
            if got != [code]:
                bad.append((key, got, [code]))
        print(name, len(KEYS), "plain keys, wrong:", bad)
        pg.evaluate("window.__pass = true")
        home = "() => { const core = lite.calc().core; core.core39_key(46); core.core39_key(46); core.core39_run_ticks(30); }"
        # The screen, sampled often enough to see the text cursor both shown and hidden.
        screens = """() => { const calc = lite.calc(), out = new Set(); for (let i = 0; i < 40; i++) {
            calc.core.core39_run_ticks(5); out.add(Array.from(calc.pixels()).join("")); } return [...out]; }"""
        wrong, typed = [], {}
        for state, (before, _) in STATES.items():
            for char in CHARS:
                pg.evaluate(home)
                pg.evaluate(CLEAR)
                pg.evaluate("(keys) => { const core = lite.calc().core; for (const c of keys)"
                            " { core.core39_key(c); core.core39_run_ticks(10); } window.__k = []; }", before)
                pg.keyboard.press(char)
                time.sleep(0.05)
                got = pg.evaluate("window.__k")
                left = pg.evaluate("() => { lite.calc().core.core39_run_ticks(5); return " + ANNUNCIATORS + "; }")
                # Afterwards nothing is pending, except that a locked ALPHA stays for the characters typed with it.
                stays = CHARS[char][1] and state not in ("clear", "shift", "alpha", "lower case")
                if got != expected(char, state) or bool(left) != stays:
                    wrong.append((state, char, got, expected(char, state), left))
                seen = set(pg.evaluate(screens))     # and the same character is on the screen as from a clear state
                if state == "clear":
                    typed[char] = seen
                elif not seen & typed[char]:
                    wrong.append((state, char, "another screen"))
        print(name, len(CHARS) * len(STATES), "typed characters, wrong:", wrong)
        if len(set().union(*typed.values())) < len(CHARS):
            wrong.append("the characters do not look different")
        print(name, "errors:", errs)
        if bad or wrong or errs:
            ok = False
        br.close()
print("all passed" if ok else "FAILED")
sys.exit(0 if ok else 1)
