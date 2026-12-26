#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-2.0-or-later
"""Exercise the built HP 17bII+ Lite page in Chromium and Firefox."""
import argparse
import json
import tempfile
import time
from datetime import datetime, timedelta
from decimal import Decimal
from pathlib import Path

from playwright.sync_api import sync_playwright


def keyboard(browser, path, dest):
    """Compare actual host key events with the pending matrix transitions in a saved state."""
    main = [
        *(f"F{i}" for i in range(1, 13)),
        "Enter", "\\", "(", ")", "Backspace",
        "ArrowUp", "7", "8", "9", "/", "ArrowDown", "4", "5", "6", "*",
        "Tab", "1", "2", "3", "-", "Escape", "0", ".", "=", "+",
    ]
    assert len(set(main)) == 37
    aliases = [("[", 6), ("]", 7), ("%", 8), (";", 9), ("'", 10), ("`", 11),
               ("NumpadEnter", 12), ("Delete", 32), (",", 34)]
    groups = ["ABCDE", "FGHI", "JKLM", "NOPQ", "RSTUV", "WXYZ"]
    keypad = list(zip(["Numpad" + str(i) for i in range(10)], [33, 28, 29, 30, 23, 24, 25, 18, 19, 20]))
    keypad += [("Numpad" + op, code) for op, code in
               zip(["Divide", "Multiply", "Subtract", "Add", "Decimal"], [21, 26, 31, 36, 34])]
    page = browser.new_page(viewport={"width": 940, "height": 1420})
    page.clock.install(time="2026-01-01T12:00:00Z")
    page.goto(path.as_uri())
    page.wait_for_selector("#stage[data-running]")
    page.click("#keyboard")
    page.screenshot(path=dest / "keyboard.png")
    marks = page.evaluate("""() => Object.fromEntries([...document.querySelectorAll('.mapped-key')]
        .map(key => [key.dataset.key, [...key.children].map(c => c.textContent)]))""")
    short = {"ArrowUp": "↑", "ArrowDown": "↓", "Backspace": "Bksp", "Escape": "Esc"}
    expected = [[short.get(key, key)] for key in main]
    for i, letters in enumerate(groups):
        expected[i].append(letters[0])
    for key, code in aliases:
        if code != 12:
            if code == 32:
                expected[code].append("Del")
            else:
                expected[code].insert(0, key)
    assert marks == {str(i): keys for i, keys in enumerate(expected)}, marks
    page.locator("#face").focus()
    # Pause only the test clock. No taps can leave the queue between keydown and Save.
    page.clock.pause_at("2026-01-01T12:01:00Z")
    assert page.evaluate("!lite.booting() && lite.waiting()")
    taps = []
    for key, code in [(key, i) for i, key in enumerate(main)] + aliases:
        page.keyboard.press(key)
        taps.append(code)
    # Physical presses here report the Num Lock off codes. Like the 17BII,
    # only Down, Up and Delete reach calculator keys.
    page.evaluate("""() => {
        window.padCodes = [];
        addEventListener("keydown", e => padCodes.push(e.keyCode));
    }""")
    for key, _ in keypad[:10] + keypad[-1:]:
        page.keyboard.press(key)
    assert page.evaluate("padCodes") == [45, 35, 40, 34, 37, 12, 39, 36, 38, 33, 46]
    taps.extend([22, 17, 32])
    # Playwright's physical Numpad1 sends End. Send the Num Lock characters explicitly.
    for key, code in keypad:
        page.evaluate("""([code, key]) => {
          for (const type of ["keydown", "keyup"])
            document.activeElement.dispatchEvent(new KeyboardEvent(type, {
              code, key, location: 3, modifierNumLock: true, bubbles: true, cancelable: true
            }));
        }""", [key, main[code]])
        taps.append(code)
    for group, letters in enumerate(groups):
        for position, letter in enumerate(letters):
            for key in (letter, letter.lower()):
                page.keyboard.press(key)
                taps.extend((group, position))
    # Shift or ON held with another key stay down. B and G, with B still down, are four presses.
    together = []
    for held, other, events in (("Tab", "7", [[27, 1], [18, 1], [18, 0], [27, 0]]), ("Escape", "5", [[32, 1], [24, 1], [24, 0], [32, 0]]),
                                ("b", "g", [[0, 1], [0, 0], [1, 1], [1, 0], [1, 1], [1, 0], [1, 1], [1, 0]])):
        page.keyboard.down(held)
        page.keyboard.down(other)
        for key in (held, other) if held == "b" else (other, held):
            page.keyboard.up(key)
        together += [[code, bool(down)] for code, down in events]
    with page.expect_download() as download:
        page.evaluate("document.getElementById('state-save').click()")
    state = download.value.path().read_bytes().split(b"\n", 2)
    assert state[0] == b"HP17BIISTATE1"
    queue = json.loads(state[1])["queue"]
    assert queue == [[code, down] for code in taps for down in (True, False)] + together, queue
    page.close()
    print("37 keys, labels, aliases, numeric keypad and both cases of all menu letters passed", flush=True)


class Page:
    """A page of its own, with a calculator that has just been given English, or still asks for a language."""
    def __init__(self, browser, path, init="", english=True, **options):
        self.context = browser.new_context(viewport={"width": 800, "height": 1000}, **options)
        self.page = self.context.new_page()
        self.errors = []
        self.page.on("pageerror", lambda e: self.errors.append(str(e)))
        self.page.on("dialog", lambda dialog: dialog.accept())
        if init:
            self.page.add_init_script(init)
        self.page.goto(path.as_uri())
        self.ready()
        self.page.locator("#face").focus()
        if english:
            self.press(1, 32)   # ENGL and CLR

    def ready(self):
        end = time.monotonic() + 20
        while not self.page.evaluate("!!window.lite && !lite.booting() && lite.waiting()"):
            assert time.monotonic() < end and not self.errors, self.errors
            self.page.wait_for_timeout(45)
        self.page.wait_for_timeout(220)

    def press(self, *codes):
        for code in codes:
            self.page.evaluate("code => lite.press(code)", code)
            self.ready()

    def type(self, text):
        self.page.keyboard.type(text)
        self.ready()

    def speed(self, index):
        self.page.evaluate("""index => {
            const slider = document.getElementById("speed");
            slider.value = index;
            slider.dispatchEvent(new Event("input"));
        }""", index)

    def text(self):
        return self.page.evaluate("lite.text()")

    def menu(self):
        return self.page.evaluate("lite.dots().slice(8).join()")

    def close(self):
        assert not self.errors, self.errors
        self.context.close()


def pasted(browser, path):
    """The number that arrives is the number that was pasted, exactly, or nothing is typed."""
    mantissas = ("1", "1.5", "9.99999999999", "123456789012", "1234567890.12", "0.00123456789012", "100000000000", ".5", "5.",
                 "0.0000000000000000001", "0.000000000000000000000123456789012", "000000000000000000123")
    table = [(sign + number + power,) * 2 for number in mantissas for sign in ("", "-") for power in ("", "e-5", "E+10", "e-10", "e-470")]
    table += [("+7e5", "7e5"), ("0", "0"), ("-0", "0"), ("0e-999", "0"), ("9.99999999999e499", "9.99999999999e499"), ("1e-499", "1e-499"),
              ("-1e-499", "-1e-499"), ("12345e-503", "12345e-503"), ("0.01e501", "1e499"), ("0." + 40 * "0" + "1", "1e-41"),
              ("2*-3e-5", "-6e-5"), ("1e-3/4", "2.5e-4"), ("(1e-5)*2", "2e-5"), ("1e5-3", "99997"), ("1e-5-3e-5", "-2e-5"),
              ("-1.5e-3*-2e-2", "3e-5"), ("123456789012e-10+1e-10", "12.3456789013"), ("−4×2e−3", "-8e-3"),
              ("1 + 2", "3"), ("  12\n", "12"), ("\u00a07 *\t6 ", "42"), ("100e-501", "1e-499"), ("0.0001e503", "1e499")]
    it = Page(browser, path)
    it.speed(6)
    it.press(9, 1, 32)   # DSP ALL
    for text, exact in table:
        it.page.evaluate("lite.press(32)")
        it.page.evaluate("text => lite.paste(text)", text + "=")
        it.ready()
        shown = it.text().replace(",", "")
        assert Decimal(shown) == Decimal(exact), (text, shown)
    it.type("42=")
    for text in ("1e500", "1e-500", "0.1e-499", "12345e-504", "-10e499", "1234567890123", "1.234567890123e-3", "1e", "1e-", "1e5.5",
                 "1 2", "1 2+3", "1 234", "2 e 3", "2e 3", "2e- 3", "1\u00a02", "1\t2", "1\n2"):
        it.page.evaluate("text => lite.paste(text)", text + "=")
        it.ready()
        assert it.text() == "42" and "Nothing was typed" in it.page.locator("#status").inner_text(), (text, it.text())
    it.close()
    print(f"{len(table)} pasted numbers and calculations are exact, 19 refused", flush=True)


def clock(browser, path):
    """The calculator's clock goes on where the page was left, also when no key was pressed since it was opened."""
    it = Page(browser, path)
    it.press(27, 11, 32, 3, 3)   # TIME, SET
    it.type("4.032008")
    it.press(0)
    it.type("21.0850")
    it.press(1)
    it.press(11, 1, 0)           # an appointment at 9:09
    it.type("21.09")
    it.press(1, 11, 11)
    first = it.page

    def time_shown():
        return datetime.strptime(it.text() + "M", "%a %m/%d/%y %I:%M:%S%p")

    def saved():
        return int(it.page.evaluate("document.getElementById('stage').dataset.saved ?? 0"))

    def settled():
        end = time.monotonic() + 15
        while it.page.evaluate("lite.unsaved()"):
            assert time.monotonic() < end, "not saved"
            it.page.wait_for_timeout(50)

    def reopen():
        old, it.page = it.page, it.context.new_page()
        old.close()
        it.page.on("pageerror", lambda e: it.errors.append(str(e)))
        it.page.on("dialog", lambda dialog: dialog.accept())
        it.page.goto(path.as_uri())
        it.ready()

    assert time_shown().hour == 21, it.text()
    settled()
    it.speed(6)
    end = time.monotonic() + 20
    while not it.page.evaluate("lite.annunciators()[3]"):
        assert time.monotonic() < end, it.text()
        it.page.wait_for_timeout(100)
    it.page.wait_for_timeout(500)
    it.press(18)                 # answers it
    assert not it.page.evaluate("lite.annunciators()[3]"), it.text()
    it.speed(2)
    it.page.wait_for_timeout(3500)
    settled()
    reopen()
    it.page.wait_for_timeout(5000)
    assert not it.page.evaluate("lite.annunciators()[3]"), it.text()
    # Untouched for 12 seconds at 16 times real time, more than three minutes of its own.
    start, stamp = time_shown(), saved()
    it.speed(6)
    it.page.wait_for_timeout(12000)
    it.speed(2)
    settled()
    shown = time_shown()
    assert shown - start > timedelta(minutes=2) and saved() > stamp, (start, shown)
    cost = max(took[0] for took in it.page.evaluate("lite.timing()"))
    assert cost < 100, f"{cost} ms to take the state"
    it.page.goto("about:blank")
    it.page.wait_for_timeout(15000)   # the clock stops while the page is closed
    reopen()
    again = time_shown()
    assert timedelta(seconds=-90) <= again - shown <= timedelta(seconds=10), (shown, again)   # the last save was a few seconds ago
    assert not it.page.evaluate("lite.annunciators()[3]"), it.text()
    # Left before that: it is saved as the page is hidden.
    it.speed(6)
    it.page.wait_for_timeout(5000)
    it.speed(2)
    stamp, shown = saved(), time_shown()
    assert shown - again > timedelta(minutes=1), (again, shown)
    it.page.evaluate("""() => {
        Object.defineProperty(document, "visibilityState", { configurable: true, get: () => "hidden" });
        document.dispatchEvent(new Event("visibilitychange", { bubbles: true }));
    }""")
    end = time.monotonic() + 10
    while saved() == stamp:
        assert time.monotonic() < end, "not saved as the page was hidden"
        it.page.wait_for_timeout(50)
    reopen()
    assert abs(time_shown() - shown) <= timedelta(seconds=10), (shown, time_shown())
    # A second tab shows the calculator, but never writes.
    other = it.context.new_page()
    other.goto(path.as_uri())
    other.wait_for_function("() => window.lite && !lite.booting() && lite.waiting()")
    stamp = other.evaluate("document.getElementById('stage').dataset.saved")
    other.wait_for_timeout(12000)
    other.evaluate("dispatchEvent(new Event('pagehide'))")
    other.wait_for_timeout(500)
    assert other.evaluate("document.getElementById('stage').dataset.saved") == stamp
    other.close()
    it.close()
    assert first.is_closed()
    # A new calculator that nobody has touched is not saved, however long it stands there.
    it = Page(browser, path, english=False)
    it.page.wait_for_timeout(12000)
    it.page.evaluate("dispatchEvent(new Event('pagehide'))")
    it.page.wait_for_timeout(500)
    assert not saved() and not it.page.evaluate("lite.unsaved()")
    it.close()
    print("the clock goes on after reopening without a key, the answered appointment stays gone", flush=True)


LANGUAGES = ("SPEICHERVERLUST", "MEMORY LOST", "SE BORRO LA MEMORIA", "MEMOIRE PERDUE", "PERDITA DELLA MEMORIA", "MEMORIA APAGADA")


def language(browser, path):
    """A new calculator shows the firmware's own first screen and waits there for the user."""
    asks = "SELECT LANGUAGE"
    for touch in (False, True):
        if touch and browser.browser_type.name != "chromium":
            continue
        for slot, lost in enumerate(LANGUAGES):
            it = Page(browser, path, english=False, has_touch=touch)
            assert it.text() == asks, it.text()
            it.speed((0, 1, 2, 3, 5, 6)[slot])
            box = it.page.locator("#lcd").bounding_box()
            at = (box["x"] + box["width"] * (16 + 4.06 * (22 * slot + 10.5)) / 564, box["y"] + box["height"] * (52 + 6.2 * 12.5) / 166)
            (it.page.touchscreen.tap if touch else it.page.mouse.click)(*at)
            end = time.monotonic() + 15
            while it.text() == asks and time.monotonic() < end:
                it.page.wait_for_timeout(100)
            it.ready()
            assert it.text() == lost, (slot, it.text())
            it.speed(2)
            it.type("1+2=")
            assert it.text().replace(",", ".") == "3.00", (slot, it.text())   # some languages come with a decimal comma
            it.close()
    for speed in (0, 2, 6):
        it = Page(browser, path, english=False, accept_downloads=True)
        it.speed(speed)
        it.page.wait_for_timeout(1500)
        assert it.text() == asks
        # Neither a paste nor a reload, a reset or a saved file answers for the user.
        it.page.evaluate("lite.paste('2+3=')")
        it.ready()
        assert it.text() == asks and "Choose a language" in it.page.locator("#status").text_content()
        with it.page.expect_download() as download:
            it.page.evaluate("document.getElementById('state-save').click()")
        state = {"name": "new.17bstate", "mimeType": "application/octet-stream", "buffer": download.value.path().read_bytes()}
        it.page.evaluate("document.getElementById('restart').click()")
        it.ready()
        end = time.monotonic() + 15
        while (it.text() != asks or it.page.evaluate("lite.off() || lite.unsaved()")) and time.monotonic() < end:
            it.page.wait_for_timeout(100)
        assert it.text() == asks, it.text()
        it.page.reload()
        it.ready()
        assert it.text() == asks, it.text()
        it.page.locator("#face").focus()
        it.page.keyboard.press("F2")
        it.page.wait_for_timeout(1500)
        it.speed(2)
        it.ready()
        assert it.text() == "MEMORY LOST", it.text()
        it.type("7*8=")
        assert it.text() == "56.00", it.text()
        it.page.evaluate("document.getElementById('reset').click()")   # Factory reset makes a new calculator
        end = time.monotonic() + 15
        while it.text() != asks and time.monotonic() < end:
            it.page.wait_for_timeout(100)
        it.page.wait_for_timeout(1000)
        it.ready()
        assert it.text() == asks, it.text()
        it.page.locator("#face").focus()
        it.page.keyboard.press("F3")
        it.page.wait_for_timeout(1500)
        assert it.text() == "SE BORRO LA MEMORIA", it.text()
        it.page.set_input_files("#state-file", state)
        end = time.monotonic() + 15
        while it.text() != asks and time.monotonic() < end:
            it.page.wait_for_timeout(100)
        assert it.text() == asks, it.text()
        it.close()
    print("a new calculator asks for the language and waits; all six can be chosen", flush=True)


def alarm_tones(browser, path):
    """At 16 times the speed one frame holds several tones of an alarm: they sound one after the other."""
    it = Page(browser, path, """
      window.tones = [];
      let frame = 0;
      (function next() { frame++; requestAnimationFrame(next); })();
      const { start, stop } = OscillatorNode.prototype;
      OscillatorNode.prototype.start = function (at) { tones.push({frame, at}); return start.call(this, at); };
      OscillatorNode.prototype.stop = function (at) { tones.at(-1).end = at; return stop.call(this, at); };
    """)
    # Set the clock to 9:08:50 PM and an appointment for 9:09 PM.
    it.type("1")
    # Without a sound card Firefox starts its audio only after a dialog.
    it.page.evaluate("confirm('Start the audio')")
    it.press(32, 32, 27, 11, 32, 3, 3)
    it.type("4.032008")
    it.press(0)
    it.type("21.0850")
    it.press(1, 11, 1, 0)
    it.type("21.09")
    it.press(1, 11, 11)
    it.page.evaluate("tones.length = 0")
    it.speed(6)
    it.page.wait_for_timeout(6000)
    tones = it.page.evaluate("tones")
    pairs = [(a, b) for a, b in zip(tones, tones[1:]) if a["frame"] == b["frame"]]
    over = [pair for pair in pairs if pair[1]["at"] < pair[0]["end"] - 1e-6]
    print("alarm tones", len(tones), "in the frame of the one before", len(pairs), "over it", len(over), flush=True)
    assert len(tones) >= 10 and pairs and not over
    it.close()


def changed_part(browser, path):
    """Only the part of the glass that changed is drawn again: the picture is the one that is drawn afresh."""
    for ratio in (1, 1.25, 3):
        it = Page(browser, path, device_scale_factor=ratio)

        def pictures():
            """Each screen that shows within a second, for the cursor blinks, with its picture."""
            seen = {}
            for _ in range(12):
                dots, picture = it.page.evaluate("""[lite.dots().join() + lite.annunciators(),
                    document.getElementById("lcd").toDataURL()]""")
                assert seen.setdefault(dots, picture) == picture, ratio
                it.page.wait_for_timeout(90)
            return seen
        width = it.page.evaluate("document.getElementById('lcd').width")
        for step in ("123", "+4", "5=", None):
            it.type(step) if step else it.press(4)
            parts = pictures()
            for smaller in (True, False):
                it.page.set_viewport_size({"width": 700, "height": 800} if smaller else {"width": 800, "height": 1000})
                end = time.monotonic() + 15
                while (it.page.evaluate("document.getElementById('lcd').width") != width) != smaller:
                    assert time.monotonic() < end
                    it.page.wait_for_timeout(100)
            afresh = pictures()
            both = parts.keys() & afresh.keys()
            assert both and all(parts[dots] == afresh[dots] for dots in both), (ratio, step)
        it.close()
    print("the parts drawn again make the same picture", flush=True)


def overlapping_letters(browser, path):
    """Letters typed so fast that one or two keys are still down when the next one goes down: each arrives once, in order."""
    it = Page(browser, path)
    keyboard = it.page.keyboard
    it.press(4, 3)   # the name of a new equation
    for speed in (2, 6):
        it.speed(speed)
        for still in (1, 2):
            for word in ("BGLQ", "ABCDEFG", "MONTHS", "PRICE", "WXYZABC"):
                for i, letter in enumerate(word):
                    keyboard.down(letter)
                    if i >= still:
                        it.page.wait_for_timeout(10)
                        keyboard.up(word[i - still])
                    it.page.wait_for_timeout(40)
                for letter in word[-still:]:
                    keyboard.up(letter)
                it.ready()
                shown = it.text().rstrip("?")
                assert shown == word, (speed, still, word, shown)
                it.press(32)
    print("letters with one and two keys still down arrive once and in order", flush=True)
    if browser.browser_type.name == "chromium":
        # Two fingers on the six keys, the second down before the first is up.
        it.close()
        it = Page(browser, path, has_touch=True)
        it.press(4, 3)
        touch = it.context.new_cdp_session(it.page)
        face = it.page.locator("#face").bounding_box()
        size = it.page.evaluate("[document.getElementById('face').width, document.getElementById('face').height]")
        at = {k["code"]: (face["x"] + (k["x"] + k["w"] / 2) * face["width"] / size[0], face["y"] + (k["y"] + k["h"] / 2) * face["height"] / size[1])
              for k in it.page.evaluate("lite.keys()")}
        down = []

        def fingers(kind, changed):
            touch.send("Input.dispatchTouchEvent", {"type": kind, "touchPoints": [
                {"x": at[code][0] + 8 * (number % 2), "y": at[code][1], "id": number % 2} for number, code in changed]})
        for number, code in enumerate((0, 1, 1, 1, 2, 2, 3, 3)):   # B G L Q
            down.append((number, code))
            fingers("touchStart", down[-1:])
            it.page.wait_for_timeout(40)
            if len(down) > 1:
                fingers("touchEnd", [down.pop(0)])
            it.page.wait_for_timeout(40)
        fingers("touchEnd", down)
        it.ready()
        assert it.text().rstrip("?") == "BGLQ", it.text()
        print("and so with two fingers", flush=True)
    it.close()


def menu_labels(browser, path):
    """A menu label on the glass is the key below it, for the mouse and for a finger; the rest of the glass is not."""
    for touch in (False, True):
        if touch and browser.browser_type.name != "chromium":
            continue
        it = Page(browser, path, has_touch=touch)

        def glass(slot, row):
            """The middle of a label, or of what is above it, on the page: rows of dots from the first text line."""
            box = it.page.locator("#lcd").bounding_box()
            return (box["x"] + box["width"] * (16 + 4.06 * (22 * slot + 10.5)) / 564,
                    box["y"] + box["height"] * (52 + 6.2 * row) / 166)

        def click(slot, row=12.5):
            (it.page.touchscreen.tap if touch else it.page.mouse.click)(*glass(slot, row))
            it.page.wait_for_timeout(250)
            it.ready()

        for width, height, compact in ((800, 1000, False), (420, 800, True), (1500, 1400, False)):
            it.page.set_viewport_size({"width": width, "height": height})
            if (it.page.get_attribute("#compact-button", "aria-pressed") == "true") != compact:
                it.page.evaluate("document.getElementById('compact-button').click()")
            it.page.wait_for_timeout(500)
            it.press(27, 11)
            main = it.menu()
            for slot in range(6):
                it.press(slot)
                wanted = it.menu()
                it.press(27, 11)
                assert it.menu() == main != wanted
                click(slot, 9.6 if slot % 2 else 15.4)
                assert it.menu() == wanted, (width, height, slot)
                it.press(27, 11)
            for row in (-6, 3, 8):   # the annunciators, the line of numbers and the gap
                click(0, row)
                assert it.menu() == main, (width, height, row)
        it.press(4)   # the Solver has four labels
        four = it.menu()
        for slot in (4, 5):
            click(slot)
            assert it.menu() == four
        if not touch:
            it.press(27, 11)
            it.type("12")
            it.page.mouse.move(*glass(3, 12.5))
            assert it.page.evaluate("document.getElementById('lcd').style.cursor") == "pointer"
            it.page.mouse.down()
            it.page.wait_for_timeout(300)
            it.page.mouse.move(5, 5)
            it.page.mouse.up()
            it.ready()
            assert it.menu() != main
            it.type("7")   # the keyboard goes on typing to the calculator
            assert "7" in it.text(), it.text()
        it.close()
    print("the menu labels are the six keys below them", flush=True)


def run(browser, path, dest):
    context = browser.new_context(viewport={"width": 940, "height": 1420})
    page = context.new_page()
    page.add_init_script("""
      window.notes = [];
      const start = OscillatorNode.prototype.start;
      OscillatorNode.prototype.start = function (...args) {
        notes.push(this.frequency.value);
        return start.apply(this, args);
      };
    """)
    errors = []
    page.on("pageerror", lambda e: errors.append(str(e)))
    page.on("dialog", lambda dialog: dialog.accept())

    # Poll with evaluate. The page CSP forbids eval in the document.
    def wait(condition, timeout=10000):
        end = time.monotonic() + timeout / 1000
        while not page.evaluate(condition):
            assert not errors, errors
            assert time.monotonic() < end, (condition, page.locator("#status").inner_text())
            page.wait_for_timeout(45)

    def ready():
        wait("window.lite && !lite.booting() && lite.waiting()", timeout=20000)
        page.wait_for_timeout(220)
        assert not errors, errors

    def keys(*codes):
        page.evaluate("codes => codes.forEach(lite.press)", codes)
        ready()

    def type_keys(s="", clear=0):
        page.locator("#face").focus()
        for _ in range(clear):
            page.keyboard.press("Delete")
        for key in s:
            page.keyboard.press("Enter" if key == "\n" else key)
        ready()

    def check(label, expected):
        actual = page.evaluate("lite.text()")
        print(label, repr(actual), flush=True)
        assert expected in actual, (label, expected, actual)

    page.goto(path.as_uri())
    ready()
    page.locator("#face").screenshot(path=dest / "language.png")
    check("new", "SELECT LANGUAGE")
    keys(1, 32)
    # At fractional Fit sizes the subpixel gaps need area coverage. Letting
    # the browser shrink the large source canvas can lose entire grid lines.
    page.set_viewport_size({"width": 454, "height": 1024})
    wait("""(() => {
        const lcd = document.getElementById("lcd"), box = lcd.getBoundingClientRect();
        return lcd.width < 400 && Math.abs(lcd.width - box.width * devicePixelRatio) < 1 &&
               Math.abs(lcd.height - box.height * devicePixelRatio) < 1;
    })()""")
    page.locator("#lcd").screenshot(path=dest / "fit.png")
    page.set_viewport_size({"width": 940, "height": 1420})
    ready()
    page.locator("#face").screenshot(path=dest / "main.png")
    print("main", page.evaluate("lite.text()"), flush=True)
    boxes = page.evaluate("lite.keys()")
    assert sorted(b["code"] for b in boxes) == list(range(37))
    for a in boxes:
        for b in boxes:
            if a["code"] < b["code"]:
                assert (a["x"] + a["w"] <= b["x"] or b["x"] + b["w"] <= a["x"] or
                        a["y"] + a["h"] <= b["y"] or b["y"] + b["h"] <= a["y"]), (a, b)

    type_keys("1+2=")
    check("algebraic", "3.00")
    wait("!lite.unsaved()")
    page.reload()
    ready()
    check("automatic reopen", "3.00")
    # The first tab owns the calculator. Typing in another must not replace it.
    other = page.context.new_page()
    other.goto(path.as_uri())
    for _ in range(200):
        if other.evaluate("!!window.lite && !lite.booting() && lite.waiting()"):
            break
        other.wait_for_timeout(50)
    assert other.evaluate("lite.text()") == "3.00"
    other.keyboard.press("Delete")
    other.keyboard.type("47=")
    other.wait_for_timeout(1700)
    print("second tab", other.evaluate("lite.text()"), other.locator("#status").text_content(), flush=True)
    assert other.evaluate("lite.text()") == "47.00"
    other.close()
    page.reload()
    ready()
    check("first tab preserved", "3.00")
    page.click("#settings-link")
    with page.expect_download() as download:
        page.click("#state-save")
    saved = dest / "number.17bstate"
    download.value.save_as(saved)
    page.keyboard.press("Escape")
    type_keys("9=", clear=1)
    check("changed", "9.00")
    page.click("#settings-link")
    page.set_input_files("#state-file", saved)
    wait("!document.querySelector('#settings').open")
    ready()
    check("Open State", "3.00")
    # Reset uses the same processor, so comparing calculator objects alone
    # cannot identify a clipboard request from before the power cycle.
    page.evaluate("""() => {
      Object.defineProperty(navigator, 'clipboard', {configurable: true, value: {
        readText: () => new Promise((ok, fail) => {
          window.deliver = denied => denied ? fail(new Error('denied')) : ok('19=');
        })
      }});
    }""")
    for denied in (False, True):
        page.click("#paste")
        page.click("#settings-link")
        page.click("#restart")
        ready()
        page.evaluate("denied => deliver(denied)", denied)
        page.wait_for_timeout(800)
        ready()
        assert not page.locator("#paste-dialog").is_visible()
        check("late clipboard rejection" if denied else "late paste after reset", "3.00")
    page.evaluate("delete navigator.clipboard")
    keys(27, 32)
    assert page.evaluate("lite.off()")
    keys(28)
    assert page.evaluate("lite.off()")
    keys(32)
    assert not page.evaluate("lite.off()")
    check("power cycle", "3.00")
    page.click("#settings-link")
    damaged = dest / "short.17bstate"
    damaged.write_bytes(saved.read_bytes()[:-1])
    page.set_input_files("#state-file", damaged)
    wait("document.querySelector('#settings-status').textContent.includes('could not be opened')")
    check("truncated state refused", "3.00")
    page.keyboard.press("Escape")
    keys(27)
    assert page.evaluate("lite.annunciators()[1]") == 1
    page.locator("#face").screenshot(path=dest / "shift.png")
    page.evaluate("lite.paste('8*6=')")
    ready()
    check("paste with shift lit", "48.00")
    page.evaluate("lite.paste('4q9')")
    ready()
    check("refused whole paste", "48.00")
    keys(32)
    page.evaluate("lite.paste('-1.2e2+3=')")
    ready()
    check("negative scientific notation", "-117.00")
    type_keys("123='", clear=1)
    check("PRT leaves the result in Lite", "123.00")
    assert not page.locator("#printer,#print-dialog,#paper,#save-paper,#clear-paper").count()
    assert "printer" not in page.locator("body").inner_text().lower()
    page.click("#settings-link")
    page.click("#restart")
    ready()
    check("reset", "123.00")
    # Save while Backspace is down in the firmware. Both paths must replay
    # the pending release, even after the browser loses the physical key.
    type_keys("1234", clear=1)
    page.keyboard.down("Backspace")
    page.wait_for_timeout(130)
    assert page.evaluate("lite.held()") == [16]
    held = dest / "held.17bstate"
    with page.expect_download() as download:
        page.evaluate("""() => {
          document.querySelector('#state-save').click();
          dispatchEvent(new Event('pagehide'));
        }""")
    download.value.save_as(held)
    wait("!lite.unsaved()")
    page.reload()
    page.keyboard.up("Backspace")
    ready()
    page.wait_for_timeout(800)
    check("automatic reopen during Backspace", "123")
    type_keys("5=")
    check("automatic release", "1,235.00")
    page.click("#settings-link")
    page.set_input_files("#state-file", held)
    wait("!document.querySelector('#settings').open")
    ready()
    page.wait_for_timeout(800)
    check("Open State during Backspace", "123")
    type_keys("6=")
    check("file release", "1,236.00")
    type_keys(clear=1)
    page.evaluate("notes.length = 0")
    type_keys("1/0=", clear=1)
    check("division by zero", "ERROR")
    print("beeper frequencies", page.evaluate("notes"), flush=True)
    assert page.evaluate("notes.length > 0")
    page.click("#settings-link")
    page.uncheck("#beep")
    page.keyboard.press("Escape")
    page.evaluate("notes.length = 0")
    type_keys("1/0=", clear=2)
    check("muted", "ERROR")
    assert page.evaluate("notes.length === 0")
    type_keys(clear=2)

    # Whatever the speed, an ordinary press acts once, fast typing loses
    # and doubles nothing, and a held key repeats as on the calculator.
    def set_speed(index):
        page.evaluate("""index => {
            const slider = document.getElementById("speed");
            slider.value = index;
            slider.dispatchEvent(new Event("input"));
        }""", index)

    def digits():
        return sum(c.isdigit() for c in page.evaluate("lite.text()"))

    held = {}
    for index in (2, 4, 5, 6):
        set_speed(index)
        for ms in (40, 90, 150, 300):
            type_keys("12345678", clear=1)
            check(f"typed at speed {index}", "12,345,678")
            page.keyboard.press("Backspace", delay=ms)
            ready()
            check(f"one Backspace of {ms} ms", "1,234,567")
            assert digits() == 7
        # Each key goes down before the one before it comes up.
        type_keys(clear=1)
        for old, new in zip(" 123456", "123456 "):
            if new != " ":
                page.keyboard.down(new)
            page.wait_for_timeout(35)
            if old != " ":
                page.keyboard.up(old)
        ready()
        check("rolled over", "123,456")
        assert digits() == 6
        type_keys("123456789012", clear=1)
        page.keyboard.press("Backspace", delay=1500)
        ready()
        held[index] = 12 - digits()
    print("digits taken by a Backspace held for 1.5 s, by speed", held, flush=True)
    assert held[2] >= 3 and all(abs(n - held[2]) <= 2 for n in held.values()), held
    # A damaged setting means the real speed.
    for saved_speed in ("abc", "", "9", "-1", "2.6"):
        page.evaluate("value => kept.write(`17b-lite:${location.pathname}:speed`, value)", saved_speed)
        page.reload()
        ready()
        assert page.input_value("#speed") == "2", saved_speed
        assert page.locator("#speed-value").text_content() == "1 × real time", saved_speed
    type_keys(clear=2)

    # Quick Start Guide, table 1-4. Monthly payments in END mode.
    keys(27, 11, 0, 0)
    check("payment settings", "END MODE")
    page.locator("#face").screenshot(path=dest / "tvm.png")
    type_keys("360")
    keys(0)
    type_keys("6.9")
    keys(1)
    type_keys("125000")
    keys(2)
    type_keys("0")
    keys(4, 3)
    payment = -125000 * (.069 / 12) / (1 - (1 + .069 / 12) ** -360)
    wait("lite.text().includes('PMT')", timeout=5000)
    check("loan payment", f"{payment:.2f}")
    keys(27, 11, 32, 3, 3)
    type_keys("4.032008")
    keys(0)
    check("date", "THU 04/03/08")
    type_keys("21.0830")
    keys(1)
    check("time", "09:08:3")
    then = page.evaluate("lite.text()")
    page.wait_for_timeout(1250)
    assert page.evaluate("lite.text()") != then
    page.locator("#face").screenshot(path=dest / "time.png")
    keys(27, 11, 32, 2)
    for n in (28, 29, 30):
        keys(n, 12)
    keys(5)
    total = page.evaluate("lite.text(1)")
    print("SUM lower line", repr(total), flush=True)
    assert "6.00" in total
    page.locator("#face").screenshot(path=dest / "sum.png")
    keys(32)
    keys(27, 11, 32, 27, 9, 4)
    check("RPN", "RPN MODE")
    keys(11, 32)
    type_keys("3\n4+5\n6+*")
    check("RPN arithmetic", "77.00")
    keys(27, 9, 3, 11, 32)
    keys(4, 3, 0, 0, 36, 0, 1, 35, 0, 2, 12)
    check("new equation", "A+B=C")
    keys(0, 28, 0, 29, 1, 2)
    wait("lite.text().includes('C=3.00')")
    check("solve", "C=3.00")
    # Use real pointer events, including on the double-width INPUT key.
    def keypad(layout):
        bounds = page.locator("#face").bounding_box()
        screen = page.locator("#lcd").bounding_box()
        assert bounds["x"] < screen["x"] < screen["x"] + screen["width"] < bounds["x"] + bounds["width"]
        boxes = page.evaluate("lite.keys()")
        assert len(boxes) == 37
        width, height = page.evaluate("[document.querySelector('#face').width, document.querySelector('#face').height]")
        for key in boxes:
            x = bounds["x"] + (key["x"] + key["w"] / 2) * bounds["width"] / width
            y = bounds["y"] + (key["y"] + key["h"] / 2) * bounds["height"] / height
            page.mouse.move(x, y)
            page.mouse.down()
            assert page.evaluate("lite.held()") == [key["code"]], (layout, key)
            page.mouse.up()
            assert not page.evaluate("lite.held()")
        print(layout, "37 keys pressed and released", flush=True)

    page.locator("#face").screenshot(path=dest / "solver.png")
    page.click("#keyboard")
    page.locator("#face").screenshot(path=dest / "labels.png")
    page.click("#keyboard")

    def row_offsets(height):
        positions = {key["code"]: key["y"] for key in page.evaluate("lite.keys()")}
        scale = height / page.evaluate("document.getElementById('face').height")
        return [(positions[code] - positions[0]) * scale for code in (6, 12, 17, 22, 27, 32)]

    full_rows = row_offsets(1308)
    page.click("#compact-button")
    page.wait_for_timeout(400)
    compact_rows = row_offsets(1038)
    assert all(abs(a-b) <= 2 for a, b in zip(full_rows, compact_rows)), (full_rows, compact_rows)
    assert page.evaluate("""() => {
        const face = document.getElementById("face"), c = face.getContext("2d");
        return [1, face.width - 2].every(x => [1, face.height - 2].every(y =>
            c.getImageData(x, y, 1, 1).data[3] === 255));
    }""")
    page.locator("#face").screenshot(path=dest / "compact.png")
    keypad("Compact")
    page.click("#compact-button")
    page.wait_for_timeout(400)
    keypad("Full")
    assert not errors, errors
    context.close()


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("page", type=Path)
    parser.add_argument("--shots", type=Path)
    args = parser.parse_args()
    with sync_playwright() as p, tempfile.TemporaryDirectory() as tmp:
        for engine in (p.chromium, p.firefox):
            folder = (args.shots or Path(tmp)) / engine.name
            folder.mkdir(parents=True, exist_ok=True)
            print(engine.name, flush=True)
            with engine.launch() as browser:
                keyboard(browser, args.page.resolve(), folder)
                language(browser, args.page.resolve())
                pasted(browser, args.page.resolve())
                clock(browser, args.page.resolve())
                changed_part(browser, args.page.resolve())
                overlapping_letters(browser, args.page.resolve())
                menu_labels(browser, args.page.resolve())
                alarm_tones(browser, args.page.resolve())
                run(browser, args.page.resolve(), folder)
    print("17bII+ Lite passed in both browsers")
