#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-2.0-or-later
"""Exercise the actual offline page extracted from the Lite ZIP, in both browsers."""
import argparse
import hashlib
import tempfile
import zipfile
from pathlib import Path

from playwright.sync_api import sync_playwright


def until(tab, expression):
    # The offline page disallows eval, including Playwright’s wait predicate.
    for _ in range(300):
        if tab.evaluate(expression):
            return
        tab.wait_for_timeout(50)
    raise AssertionError(expression)


def clearance(tab):
    # The SET UP text and the surround of the top arrow extend above
    # the clickable caps. Measure space for both in the displayed page.
    return tab.evaluate("""() => {
        const face = document.querySelector('#face'), box = face.getBoundingClientRect();
        const edge = document.querySelector('#lcd').getBoundingClientRect().bottom;
        const top = (edge - box.top) * face.height / box.height;
        const space = code => {
            const k = lite.keys().find(k => k.code === code);
            return (k.y - top) / k.h;
        };
        return space(2) > .6 && space(46) > .15;
    }""")


def test(engine, url, shots, work):
    errors = []
    browser = engine.launch()
    ctx = browser.new_context(viewport={"width": 900, "height": 1400}, offline=True)
    page = ctx.new_page()
    page.set_default_timeout(12000)
    page.on("pageerror", lambda e: errors.append(str(e)))
    page.on("console", lambda m: print(m.text[:300]) if m.type == "error" else None)

    def ready(tab):
        tab.wait_for_selector("#stage[data-running]")
        until(tab, "!lite.booting() && lite.keys().length === 50")

    def view(label):
        page.wait_for_timeout(160)
        if shots:
            page.locator("#stage").screenshot(path=shots / f"{engine.name}-{label}.png")
        return bytes(page.evaluate("lite.lcd()"))

    def tap(*codes):
        page.evaluate("codes => codes.forEach(code => lite.press(code))", codes)

    def saved():
        until(page, "!lite.unsaved() && !!document.querySelector('#stage').dataset.saved")

    def result(raw):
        # Eight bottom rows of the answer, excluding the two spare columns.
        return raw[:96]

    def dots(raw):
        # All 96 x 31 pixels, excluding spare columns and the status bits.
        return bytes(raw[98*i+x] & (127 if i == 3 else 255) for i in range(4) for x in range(96))

    def mark(name, bit, x, *codes):
        tap(*codes)
        lcd = view(name)
        # Check the glass in the browser as well as the firmware's LCD RAM.
        ink = page.evaluate("""x => {
            const lcd = document.querySelector('#lcd');
            const ox = Math.floor(x * lcd.width / 1060);
            const h = Math.ceil(lcd.height * 65 / 420);
            const data = lcd.getContext('2d').getImageData(ox - 4, 0, 9, h).data;
            return data.some((v, i) => i % 4 === 0 && v < 70);
        }""", x)
        check(name + " indicator", lcd[294 + bit] & 128 and ink)

    def check(description, good):
        assert good, description
        print("PASS", engine.name, description, flush=True)

    try:
        page.goto(url)
        ready(page)
        check("title", "HP SmartCalc 300s" in page.title())
        check("all physical keys", sorted(k["code"] for k in page.evaluate("lite.keys()")) == list(range(50)))
        boot = view("boot")
        check("screen after reset", any(boot) and not page.evaluate("lite.off()"))
        mark("degrees", 55, 626)
        mark("Math", 80, 853)
        mark("shift", 0, 62, 0)
        mark("alpha", 3, 94, 3, 1)
        mark("history-down", 84, 900, 3, 0, 2)
        mark("radians", 58, 659, 31)
        mark("grads", 61, 692, 0, 2, 32)
        mark("degrees", 55, 626, 0, 2, 38)
        mark("fixed", 65, 733, 0, 2, 33, 37)
        mark("scientific", 71, 787, 0, 2, 26, 37)
        tap(0, 2, 27, 36)
        mark("store", 12, 187, 0, 43)
        mark("recall", 18, 250, 3, 43)
        tap(3)
        tap(30)
        # Establish the result glyphs with individual digits. Compare against
        # the answer line of expressions entered in three different ways.
        tap(38, 45)
        three = result(view("three"))
        mark("history-up", 87, 933)
        tap(30, 37, 45)
        two = result(view("two"))
        check("distinct answer digits", three != two and any(three) and any(two))
        page.locator("#face").focus()
        page.keyboard.press("Delete")
        for key in ("1", "+", "2", "Enter"):
            page.keyboard.press(key)
        keyboard = view("keyboard")
        check("keyboard 1+2=3", result(keyboard) == three)
        page.locator("#face").blur()
        mark("intermediate", 95, 984, 30, 36, 1, 14, 37, 45)
        tap(45)
        check("second statement", result(view("second")) == two)
        tap(30)
        page.evaluate("lite.paste('7−4=')")
        check("Paste 7−4=3", result(view("paste")) == three)
        tap(30)
        page.evaluate("lite.paste('-1+4=')")
        check("Paste with unary minus", result(view("negative")) == three)
        tap(30, 9, 36, 39, 31, 45)
        expected = dots(view("keyed-negative"))
        for modifier, bit, label in ((0, 0, "SHIFT"), (1, 3, "ALPHA")):
            tap(30, modifier)
            check(label + " lit", view("before-" + label)[294 + bit] & 128)
            page.evaluate("lite.paste('-1+4=')")
            entered = view("signed-" + label)
            check("signed Paste with " + label, dots(entered) == expected)
            check("modifiers cleared", not (entered[294] | entered[297]) & 128)
            tap(30, modifier)
            page.evaluate("lite.paste('1+2=')")
            check("Paste 1+2 with " + label, dots(view("add-" + label)) == dots(keyboard))
            tap(2, 36, 30, modifier, modifier)
            page.wait_for_timeout(220)
            tap(9, 36, 39, 31, 45)
            check("keyed negative after cancelling " + label, dots(view("manual-" + label)) == expected)
        tap(30)
        page.evaluate("lite.paste('1e2÷50=')")
        check("Paste with exponent", result(view("exponent")) == two)
        before = view("before")
        page.evaluate("lite.paste('123!')")
        check("unsupported paste is all or nothing", before == view("refused"))
        # Math display example, User's Guide p. 9.
        tap(30, 6, 37, 37, 49, 36, 32, 45)
        fraction = result(view("fraction"))
        tap(30, 6, 31, 49, 32, 48, 39, 6, 37, 49, 38, 45)
        answer = view("math")
        check("4/5 + 2/3 = 22/15", result(answer) == fraction and fraction != three)
        tap(7)
        check("S-D changes the answer format", result(view("decimal")) != fraction)
        tap(7)
        check("S-D returns to the original fraction", result(view("exact")) == fraction)
        # One-variable STAT mean of 1,2,3.
        mark("statistics", 25, 324, 30, 2, 37, 36)
        tap(36, 45, 37, 45, 38, 45, 30, 0, 36, 32, 37, 45)
        check("STAT mean is 2", result(view("stat")) == two)
        tap(30, 2, 36)
        tap(36, 39, 37, 45)
        saved()
        before = view("stored")
        page.reload()
        ready(page)
        check("reload", view("reload") == before)
        tab = ctx.new_page()
        tab.goto(url)
        ready(tab)
        check("second tab warning", "another tab" in tab.locator("#status").inner_text())
        tab.evaluate("[30,28,45].forEach(c => lite.press(c))")
        tab.close()
        page.reload()
        ready(page)
        check("second tab cannot overwrite", view("after-tab") == before)

        page.click("#settings-link")
        with page.expect_download() as event:
            page.click("#state-save")
        file = work / "saved"
        event.value.save_as(file)
        page.keyboard.press("Escape")
        tap(30, 37, 45)
        changed = view("changed")
        check("new entry", changed != before)
        page.evaluate("""() => Object.defineProperty(navigator, 'clipboard', {
            configurable:true, value:{readText:()=>new Promise(resolve => window.finishRead=resolve)}
        }) && true""")
        page.click("#paste")
        until(page, "typeof window.finishRead === 'function'")
        page.click("#settings-link")
        damaged = work / "damaged"
        damaged.write_bytes(file.read_bytes()[:-1])
        page.set_input_files("#state-file", damaged)
        until(page, "document.querySelector('#settings-status').textContent.includes('damaged')")
        check("damaged state refused without losing current answer", bytes(page.evaluate("lite.lcd()")) == changed)
        page.once("dialog", lambda d: d.accept())
        page.set_input_files("#state-file", file)
        page.wait_for_selector("#settings", state="hidden")
        check("Open State", view("opened") == before)
        page.evaluate("finishRead('999=')")
        page.wait_for_timeout(300)
        check("clipboard requested before Open State is discarded", view("late-paste") == before)
        tap(0, 30)
        until(page, "lite.off()")
        saved()
        page.reload()
        ready(page)
        check("OFF survives a reload", page.evaluate("lite.off()") and not any(view("off")))
        tap(3, 3)
        until(page, "!lite.off()")
        check("ON", any(view("on")))
        tap(0, 30, 3, 3, 36, 39, 37, 45)
        check("OFF and ON twice without a reload", result(view("on-again")) == three)
        page.click("#settings-link")
        page.once("dialog", lambda d: d.accept())
        page.click("#restart")
        page.wait_for_selector("#settings", state="hidden")
        ready(page)
        tap(36, 39, 37, 45)
        check("Reset calculator and calculate", result(view("reset")) == three)
        # Let the firmware's power timer expire while the browser is idle.
        saved()
        stamp = page.locator("#stage").get_attribute("data-saved")
        page.evaluate("""() => {
            const speed = document.getElementById("speed");
            speed.value = speed.max;
            speed.dispatchEvent(new Event("input"));
        }""")
        for _ in range(240):
            if page.evaluate("lite.off()"):
                break
            page.wait_for_timeout(250)
        check("automatic power-off", page.evaluate("lite.off()") and not any(view("automatic-off")))
        until(page, f"document.getElementById('stage').dataset.saved !== '{stamp}'")
        saved()
        page.reload()
        ready(page)
        check("automatic power-off saved", page.evaluate("lite.off()"))
        page.evaluate("""() => {
            const speed = document.getElementById("speed");
            speed.value = 2;
            speed.dispatchEvent(new Event("input"));
        }""")
        tap(3, 3, 36, 39, 37, 45)
        check("ON after automatic power-off", result(view("wake")) == three)
        # The photograph's example, entered using the real radical and
        # stacked fraction keys. Compare with the two simplified terms.
        tap(30, 37, 5, 36, 41, 48, 39, 37, 5, 38, 45)
        simplified = view("roots")
        tap(30, 31, 5, 6, 38, 49, 31, 48, 48, 39, 27, 5, 6, 32, 49, 27, 45)
        photo = view("photo")
        check("4 sqrt(3/4) + 8 sqrt(5/8) = 2 sqrt(10) + 2 sqrt(3)",
              result(photo) == result(simplified) and any(result(photo)) and result(photo) != three)
        mark("memory", 7, 134, 30, 36, 21)
        for compact in (False, True):
            if compact:
                page.click("#compact-button")
                page.wait_for_timeout(300)
                view("compact")
            check(f"SET UP and pad clear the display, compact={compact}", clearance(page))
            # A real pointer event must reach each key, including the pad.
            coords = page.evaluate("""() => {
                const face = document.querySelector('#face'), box = face.getBoundingClientRect();
                return lite.keys().map(k => [k.code, box.left+(k.x+k.w/2)*box.width/face.width,
                                            box.top+(k.y+k.h/2)*box.height/face.height]);
            }""")
            for code, x, y in coords:
                page.mouse.move(x, y)
                page.mouse.down()
                assert code in page.evaluate("lite.held()"), (code, x, y)
                if shots and not compact and code in (1, 6, 19, 33, 46):
                    view(f"held-{code}")
                page.mouse.up()
                tap(3)
            check(f"50 key centers, compact={compact}", not errors)
        check("no JavaScript errors", not errors)
    except Exception:
        print(engine.name, errors, page.locator("body").inner_text()[:450])
        if shots:
            page.screenshot(path=shots / f"{engine.name}-failure.png")
        raise
    finally:
        browser.close()


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("archive", type=Path)
    parser.add_argument("--shots", type=Path)
    args = parser.parse_args()
    if args.shots:
        args.shots.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory() as folder, zipfile.ZipFile(args.archive) as z, sync_playwright() as p:
        work = Path(folder)
        root = "modern-emulators-lite/"
        for line in z.read(root + "SHA256SUMS").decode().splitlines():
            digest, name = line.split("  ")
            assert hashlib.sha256(z.read(root + name)).hexdigest() == digest
        assert "SIL OPEN FONT LICENSE" in z.read(root + "OFL.txt").decode().upper()
        html = work / "300s.html"
        html.write_bytes(z.read(root + html.name))
        for engine in (p.chromium, p.firefox):
            test(engine, html.as_uri(), args.shots, work)


if __name__ == "__main__":
    main()
