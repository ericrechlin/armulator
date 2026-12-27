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


def square(tab, plus):
    """Compact fills its rectangle with the plate, out to all four corners."""
    corners, clear = tab.evaluate("""() => {
        const face = document.querySelector('#face'), w = face.width, h = face.height;
        const data = face.getContext('2d').getImageData(0, 0, w, h).data;
        let clear = 0;
        for (let y=0; y<h; ++y) for (let x=0; x<w; ++x)
            if (data[4*(y*w+x)+3] !== 255) ++clear;
        return [[[0,0], [w-1,0], [0,h-1], [w-1,h-1]].map(([x,y]) =>
            Array.from(data.slice(4*(y*w+x), 4*(y*w+x)+4))), clear];
    }""")
    print("Compact corners", corners, "pixels not opaque", clear, flush=True)
    return clear == 0 and corners == [[36, 36, 41, 255] if plus else [0, 39, 108, 255]] * 4


def cap_bounds(page, code):
    """Measure the white legend in the rendered key, in face pixels."""
    return page.evaluate("""code => {
        const {x,y,w,h} = lite.keys().find(k => k.code === code);
        const face = document.querySelector("#face");
        const data = face.getContext("2d").getImageData(x, y, w, h).data;
        let left = w, right = 0, top = h, bottom = 0;
        for (let j=0; j<h; ++j) for (let i=0; i<w; ++i) {
            if (data[4*(j*w+i)] < 215) continue;
            left = Math.min(left,i);
            right = Math.max(right,i);
            top = Math.min(top,j);
            bottom = Math.max(bottom,j);
        }
        return [left, right, top, bottom];
    }""", code)


def keyboard_test(browser, url, model, shots):
    """Press each shortcut and the centre of its cap on two independent calculators."""
    plus = model == "300splus"
    shortcuts = [
        "Tab", "Backquote", "F8", "Escape",
        "q", "r", "f", "d",
        "^", "v" if plus else "_", "o", "g", "(", ")",
        "i" if plus else "u", "h", "s", "c", "t", "e",
        *(("p", "k", "m") if plus else ("i", "m", "v")), "b", "l", "n",
        "7", "8", "9", "Backspace", "Delete",
        "4", "5", "6", "*", "/",
        "1", "2", "3", "+", "-",
        "0", ".", "j", "a", "Enter",
        "ArrowUp", "ArrowLeft", "ArrowRight", "ArrowDown",
    ]
    assert len(set(shortcuts)) == len(shortcuts) == 50
    labels = {"Backquote": "`", "Escape": "Esc", "Backspace": "Bksp", "Delete": "Del",
              "ArrowUp": "↑", "ArrowLeft": "←", "ArrowRight": "→", "ArrowDown": "↓"}
    errors = []

    def start():
        tab = browser.new_page(viewport={"width": 920, "height": 1440}, offline=True)
        tab.on("pageerror", lambda error: errors.append(str(error)))
        # Keep both processors in step, including the blinking cursor and Disp indicator.
        tab.clock.install(time="2026-01-01T12:00:00Z")
        tab.clock.pause_at("2026-01-01T12:00:01Z")
        tab.goto(url)
        until(tab, "!!document.querySelector('#stage[data-running]')")
        tab.clock.run_for(320)
        assert tab.evaluate("!lite.booting() && !lite.off() && lite.lcd().some(Boolean)")
        return tab

    keyboard, mouse = start(), start()
    try:
        keyboard.evaluate("document.getElementById('keyboard').click()")
        marks = keyboard.evaluate("""() => Object.fromEntries([...document.querySelectorAll('.mapped-key')]
            .map(key => [key.dataset.key, key.textContent]))""")
        assert len(marks) == 50, marks
        assert "Tab presses SHIFT and backtick presses ALPHA" in keyboard.locator("#keyboard").get_attribute("title")
        if shots:
            keyboard.screenshot(path=shots / f"{browser.browser_type.name}-keyboard-labels.png")
        keyboard.evaluate("document.getElementById('face').focus()")
        centers = mouse.evaluate("""() => {
            const face = document.getElementById('face'), rect = face.getBoundingClientRect();
            return Object.fromEntries(lite.keys().map(k => [k.code, [
                rect.left + (k.x + k.w / 2) * rect.width / face.width,
                rect.top + (k.y + k.h / 2) * rect.height / face.height]]));
        }""")
        for code, shortcut in enumerate(shortcuts):
            label = labels.get(shortcut, shortcut.upper() if len(shortcut) == 1 else shortcut)
            assert marks[str(code)] == label, (code, label, marks)
            # Start a new entry with 2. Even DEL, AC and the unary functions have input.
            for tab in (keyboard, mouse):
                tab.evaluate("() => { lite.press(3); lite.press(37); }")
            keyboard.keyboard.down(shortcut)
            mouse.mouse.move(*centers[str(code)])
            mouse.mouse.down()
            for tab in (keyboard, mouse):
                assert tab.evaluate("lite.held()") == [code], (code, shortcut, tab.evaluate("lite.held()"))
            keyboard.keyboard.up(shortcut)
            mouse.mouse.up()
            for tab in (keyboard, mouse):
                tab.clock.run_for(160)
                assert tab.evaluate("!lite.off() && lite.held().length === 0"), (code, shortcut)
            lcd = keyboard.evaluate("lite.lcd()")
            assert len(lcd) == 392 and lcd == mouse.evaluate("lite.lcd()"), (code, shortcut)
        assert not errors, errors
        print("PASS", browser.browser_type.name, model, "50 shortcuts, labels, clicks and identical LCDs", flush=True)
    finally:
        keyboard.close()
        mouse.close()


def stop_paste(page):
    """AC between the twentieth and twenty-first taps must keep the entry clear."""
    for keyboard in (True, False):
        page.locator("#face").focus()
        page.keyboard.press("Delete")
        page.evaluate("""() => {
            const timer = window.setTimeout;
            let count = 0;
            window.resumePaste = null;
            window.setTimeout = (fn, delay, ...args) => {
                if (delay === 20 && ++count === 20) {
                    window.setTimeout = timer;
                    window.resumePaste = fn;
                } else return timer(fn, delay, ...args);
            };
            window.job = lite.paste("1+".repeat(39) + "1=");
        }""")
        until(page, "!!window.resumePaste")
        if keyboard:
            page.keyboard.press("Delete")
        else:
            x, y = page.evaluate("""() => {
                const k = lite.keys().find(k => k.code === 30), b = face.getBoundingClientRect();
                return [b.x + (k.x + k.w / 2) * b.width / face.width, b.y + (k.y + k.h / 2) * b.height / face.height];
            }""")
            page.mouse.click(x, y)
        # Compare the answer row without the blinking entry cursor.
        cleared = page.evaluate("lite.lcd().slice(0, 96)")
        page.evaluate("() => { resumePaste(); return job; }")
        assert page.evaluate("lite.lcd().slice(0, 96)") == cleared, ("keyboard" if keyboard else "face")
    print("PASS keyboard and face AC stop a paste", flush=True)


def test(engine, url, shots, work, model, other):
    plus = model == "300splus"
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
        keyboard_test(browser, url, model, shots)
        page.goto(url)
        ready(page)
        check("starts at Fit", page.locator("#zoom").input_value() == "fit")
        check("title", ("HP 300s+" if plus else "HP SmartCalc 300s") in page.title())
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
        mark("intermediate", 95, 984, 30, 36, 1, 20 if plus else 14, 37, 45)
        tap(45)
        check("second statement", result(view("second")) == two)
        tap(30)
        page.evaluate("lite.paste('7−4=')")
        check("Paste 7−4=3", result(view("paste")) == three)
        tap(30)
        page.evaluate("lite.paste('-1+4=')")
        check("Paste with unary minus", result(view("negative")) == three)
        sign = (0, 20) if plus else (9,)
        tap(30, *sign, 36, 39, 31, 45)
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
            tap(*sign, 36, 39, 31, 45)
            check("keyed negative after cancelling " + label, dots(view("manual-" + label)) == expected)
        tap(30)
        page.evaluate("lite.paste('1e2÷50=')")
        check("Paste with exponent", result(view("exponent")) == two)
        # The number that arrives is the number that was pasted: without its exponent it is the same, by difference and quotient.
        def answer(text):
            tap(30)
            page.evaluate("text => lite.paste(text)", text)
            page.wait_for_timeout(200)
            return result(bytes(page.evaluate("lite.lcd()")))
        zero, one = answer("0="), answer("1=")
        assert zero != one
        exact = (("1e-5", "0.00001"), ("-1e-5", "-0.00001"), ("1.5e-12", "0.0000000000015"), ("-1.5E-12", "-0.0000000000015"), ("1e+5", "100000"),
                 ("123456789012e-10", "12.3456789012"), ("-123456789012345e-5", "-1234567890.12345"), (".5e-10", "0.00000000005"),
                 ("9.99999999999e10", "99999999999.9"), ("0.00123456789012e5", "123.456789012"), ("1e-3/4", "0.00025"), ("2/1e3", "0.002"),
                 ("−2×3e−5", "-0.00006"), ("1e5-3", "99997"), (" 12 ", "12"), ("1 + 2", "3"), ("(1\u00a0+ 2 )*\t3", "9"))
        for text, plain in exact:
            assert answer(f"({text})-({plain})=") == zero and answer(f"({text})/({plain})=") == one, (text, plain)
        check(f"{len(exact)} pasted numbers and calculations are exact", True)
        check("99 characters fit", answer("+".join("1" * 50) + "=") == answer("50="))
        before = answer("42=")
        for text in ("1 2+3", "1 234", "2 e 3", "2e 3", "2e -3", "2e- 3", "1\u00a02", "1\t2", "1\n2", "1 .5", "+".join("1" * 49) + "+12",
                     "+".join("1" * 60), "+" + "+".join("1" * 50)):
            page.evaluate("text => lite.paste(text)", text + "=")
            page.wait_for_timeout(200)
            assert result(bytes(page.evaluate("lite.lcd()"))) == before and "Nothing was typed" in page.locator("#status").inner_text(), text
        check("a space inside a number, and more than 99 characters, are refused", True)
        # What is on the entry line already counts, and an operator after an answer puts Ans there.
        def after(keys, text):
            """Whether it is refused, and the answer. When it is refused, 1 = goes on with what was there."""
            tap(30, *keys)
            page.evaluate("text => lite.paste(text)", text)
            page.wait_for_timeout(200)
            refused = "Press AC first" in page.locator("#status").inner_text()
            if refused:
                tap(36, 45)
                page.wait_for_timeout(200)
            return refused, result(bytes(page.evaluate("lite.lcd()")))
        ones = lambda count: "+".join("1" * count)
        assert after((36, 39), ones(49) + "+7=") == (True, two)         # 1 + and 99 characters
        page.evaluate("document.getElementById('status').textContent = ''")
        assert after((36, 39), ones(49) + "=") == (False, answer("50="))   # 2 and 97
        assert after((36, 39), "2=") == (False, three)
        assert after((36, 39, 37, 45), ones(50) + "=") == (False, answer("50="))        # an answer gives way to a new line
        assert after((36, 39, 37, 45), "+" + ones(49) + "=") == (False, answer("52="))  # and Ans is one character
        assert after((36, 36, 39), ones(49) + "=") == (True, answer("12="))             # 3 and 97
        check("a paste counts with what is on the entry line", True)
        stop_paste(page)
        tap(30)
        page.evaluate("lite.paste('2e-1×10=')")
        check("negative exponent", result(view("negative-exponent")) == two)
        if plus:
            page.locator("#face").focus()
            for text, label in (("_1+4=", "negative sign"), ("50%*6=", "percent")):
                tap(30)
                page.keyboard.type(text)
                check("keyboard " + label, result(view(label.replace(" ", "-"))) == three)
            page.locator("#face").blur()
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
        # One-variable STAT mean of 1,2,3. Var is option 4 on the 300s+.
        mark("statistics", 25, 324, 30, 2, 37, 36)
        tap(36, 45, 37, 45, 38, 45, 30, 0, 36, 31 if plus else 32, 37, 45)
        check("STAT mean is 2", result(view("stat")) == two)
        if plus:
            tap(2, 36, 36, 45)
            one = result(view("one"))
            check("distinct answer for 1", any(one) and one not in (two, three))
            tap(2, 38)
            menu = view("eqn")
            check("EQN has only the first two choices", any(menu[196:294]) and not any(menu[:196]))
            # Disp can blink independently of the menu text.
            for key in (38, 31, 49, 46, 47, 48):
                tap(key)
                check(f"unchanged EQN text after key {key}", dots(view(f"eqn-{key}")) == dots(menu))
            # x+y=5, x+2y=7. Check both answers against the digits above.
            tap(36, 36, 45, 36, 45, 32, 45, 36, 45, 37, 45, 26, 45, 45)
            check("EQN X = 3", result(view("eqn-x")) == three)
            tap(45)
            check("EQN Y = 2", result(view("eqn-y")) == two)
            # x+y+z=6, x+2y+z=8, 2x+y+z=7.
            tap(2, 38, 37)
            for coefficient in (36,36,36,33, 36,37,36,27, 37,36,36,26):
                tap(coefficient, 45)
            view("eqn-three-rows")
            for variable, digit in zip("XYZ", (one, two, three)):
                tap(45)
                if variable == "X":
                    # The firmware solves the system before showing X.
                    page.wait_for_timeout(650)
                check(f"three-variable EQN {variable}", result(view("eqn-three-" + variable)) == digit)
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
        if other:
            # Exchange real state files in both directions. The pages share a
            # processor, but the program images and machine states differ.
            tab = ctx.new_page()
            tab.goto(other)
            ready(tab)
            check("independent tabs for the two models", "another tab" not in tab.locator("#status").inner_text())
            tab.evaluate("[30,28,45].forEach(c => lite.press(c))")
            tab.click("#settings-link")
            with tab.expect_download() as event:
                tab.click("#state-save")
            foreign = work / "other"
            event.value.save_as(foreign)
            for target, source in ((tab, file), (page, foreign)):
                screen = target.evaluate("lite.lcd()")
                target.set_input_files("#state-file", source)
                until(target, "document.querySelector('#settings-status').textContent.includes('not a saved state')")
                check(target.title() + " rejects foreign state without losing the answer",
                      target.evaluate("lite.lcd()") == screen)
            tab.close()
            page.bring_to_front()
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
        # Whatever the speed, an ordinary press of an arrow moves the cursor
        # once: the firmware repeats only one held for longer.
        def after_left(taps, slider=None, held=0):
            page.keyboard.press("Delete")
            page.wait_for_timeout(200)
            page.evaluate("keys => keys.forEach(key => lite.press(key))", [36] * 8 + [47] * taps)
            page.wait_for_timeout(200)
            if held:
                set_speed(slider)
                page.keyboard.press("ArrowLeft", delay=held)
                set_speed(2)
            page.keyboard.press("5")
            # The cursor blinks: every picture of a second.
            seen = set()
            for _ in range(10):
                seen.add(page.evaluate("lite.lcd().slice(98).join()"))
                page.wait_for_timeout(100)
            return seen

        def set_speed(index):
            page.evaluate("""index => {
                const slider = document.getElementById("speed");
                slider.value = index;
                slider.dispatchEvent(new Event("input"));
            }""", index)
        page.locator("#face").focus()
        places = [after_left(taps) for taps in range(4)]
        for slider, held in ((2, 90), (4, 300), (6, 90), (6, 150), (6, 300)):
            seen = after_left(0, slider, held)
            check(f"a left arrow of {held} ms at speed {slider} moves the cursor once",
                  [taps for taps, place in enumerate(places) if place & seen] == [1])
        # A damaged setting means the real speed.
        for value in ("abc", "", "9", "-1", "2.6"):
            saved()
            page.evaluate("([name, value]) => kept.write(`${name}-lite:${location.pathname}:speed`, value)", [model, value])
            page.reload()
            ready(page)
            check(f"speed {value!r} from storage becomes the real one", page.input_value("#speed") == "2" and
                  page.locator("#speed-value").text_content() == "1 × real time")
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
        mark("memory", 7, 134, 30, 36, 22 if plus else 21)
        for compact in (False, True):
            if compact:
                page.click("#compact-button")
                page.wait_for_timeout(300)
                view("compact")
                check("Compact has square corners", square(page, plus))
            check(f"SET UP and pad clear the display, compact={compact}", clearance(page))
            # A real pointer event must reach each key, including the pad.
            coords = page.evaluate("""() => {
                const face = document.querySelector('#face'), box = face.getBoundingClientRect();
                return lite.keys().map(k => [k.code, box.left+(k.x+k.w/2)*box.width/face.width,
                                            box.top+(k.y+k.h/2)*box.height/face.height]);
            }""")
            for code, x, y in coords:
                page.mouse.move(x, y)
                measure = plus and code in (16, 33, 46)
                if measure:
                    rest = cap_bounds(page, code)
                page.mouse.down()
                assert code in page.evaluate("lite.held()"), (code, x, y)
                if measure:
                    held = cap_bounds(page, code)
                    dx, right, dy, bottom = [a-b for a,b in zip(held, rest)]
                    print("key", code, "rest", rest, "held", held)
                    check(f"key {code} moves straight down", dy > 0 and bottom > 0 and
                          abs(bottom - dy) <= 1 and abs(dx) <= 1 and abs(right) <= 1)
                if shots and not compact and code in (1, 6, 19, 33, 46):
                    view(f"held-{code}")
                page.mouse.up()
                tap(3)
            check(f"50 key centers, compact={compact}", not errors)
            if plus:
                # The boxes of the triangular arrows meet at their empty
                # corners. All of each cap, out to its shoulders and its
                # tip, still belongs to that arrow.
                pad = page.evaluate("""() => {
                    const face = document.querySelector('#face'), box = face.getBoundingClientRect();
                    const sides = {46:[0,-1], 47:[-1,0], 48:[1,0], 49:[0,1]};
                    return lite.keys().filter(k => k.code in sides).flatMap(k => {
                        const [dx, dy] = sides[k.code];
                        return [[-.9,.7], [.9,.7], [-.5,-.1], [.5,-.1], [0,.95], [0,-.95]].map(([u, v]) => [k.code,
                            box.left+(k.x+k.w*(1+dx*v-dy*u)/2)*box.width/face.width,
                            box.top+(k.y+k.h*(1+dy*v+dx*u)/2)*box.height/face.height]);
                    });
                }""")
                assert len(pad) == 24
                for code, x, y in pad:
                    page.mouse.move(x, y)
                    page.mouse.down()
                    assert page.evaluate("lite.held()") == [code], (code, x, y)
                    page.mouse.up()
                    tap(3)
                check(f"arrow caps out to their edges, compact={compact}", not errors)
        check("no JavaScript errors", not errors)
    except Exception:
        print(engine.name, errors, page.locator("body").inner_text()[:450])
        if shots:
            page.screenshot(path=shots / f"{engine.name}-failure.png")
        raise
    finally:
        browser.close()


def unpack(path, work, model):
    with zipfile.ZipFile(path) as z:
        root = "modern-emulators-lite/"
        for line in z.read(root + "SHA256SUMS").decode().splitlines():
            digest, name = line.split("  ")
            assert hashlib.sha256(z.read(root + name)).hexdigest() == digest
        assert "SIL OPEN FONT LICENSE" in z.read(root + "OFL.txt").decode().upper()
        html = work / (model + ".html")
        html.write_bytes(z.read(root + html.name))
        return html.as_uri()


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("archive", type=Path)
    parser.add_argument("--model", choices=("300s", "300splus"), default="300s")
    parser.add_argument("--other", type=Path, help="also exchange state files with the other model's Lite ZIP")
    parser.add_argument("--shots", type=Path)
    args = parser.parse_args()
    if args.shots:
        args.shots.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory() as folder, sync_playwright() as p:
        work = Path(folder)
        url = unpack(args.archive, work, args.model)
        other_model = "300s" if args.model == "300splus" else "300splus"
        other = unpack(args.other, work, other_model) if args.other else None
        for engine in (p.chromium, p.firefox):
            test(engine, url, args.shots, work, args.model, other)


if __name__ == "__main__":
    main()
