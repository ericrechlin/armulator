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


# A computer clock that the test sets, frames that it can hold back as in a hidden tab, and the running core.
COMPUTER = """{
    const Real = Date;
    window.ahead = AHEAD;
    window.Date = class extends Real {
        constructor(...given) { given.length ? super(...given) : super(Real.now() + window.ahead); }
        static now() { return Real.now() + window.ahead; }
    };
    const frame = window.requestAnimationFrame.bind(window);
    let held = [];
    window.hidden = false;
    window.requestAnimationFrame = next => window.hidden ? held.push(next) : frame(next);
    window.show = () => { window.hidden = false; for (const next of held.splice(0)) frame(next); };
    const { instantiate } = WebAssembly;
    WebAssembly.instantiate = async (...given) => {
        const made = await instantiate.apply(WebAssembly, given);
        if (made.exports?.output && made.exports?.off) window.core = made.exports;
        return made;
    };
}"""
TIME = (27, 11, 32, 3)   # MAIN, TIME


class Clocked(Page):
    """A page on a computer with a clock of its own, which stands at `now` when the page opens."""
    def __init__(self, browser, path, now, init="", **options):
        self.path = path
        self.at(now, False)
        super().__init__(browser, path, COMPUTER.replace("AHEAD", str(self.ahead)) + init, **options)

    def at(self, now, live=True):
        """Set the computer's clock."""
        self.ahead = round((now - datetime.now()).total_seconds() * 1000)
        if live:
            self.page.evaluate("ahead => { window.ahead = ahead; }", self.ahead)

    def now(self):
        return datetime.now() + timedelta(milliseconds=self.ahead)

    def shown(self):
        return datetime.strptime(self.text() + "M", "%a %m/%d/%y %I:%M:%S%p")

    def right(self, within=5):
        """The clock on the glass gets to the computer's second."""
        end = time.monotonic() + within
        while True:
            text = self.text()
            try:
                off = abs((self.shown() - self.now()).total_seconds())
            except ValueError:
                off = None
            if off is not None and off < 1.3:
                return
            assert time.monotonic() < end, (text, self.now())
            self.page.wait_for_timeout(30)

    def settled(self):
        end = time.monotonic() + 15
        while self.page.evaluate("lite.unsaved()"):
            assert time.monotonic() < end, "not saved"
            self.page.wait_for_timeout(50)
        self.page.wait_for_timeout(100)

    def saved(self):
        return int(self.page.evaluate("document.getElementById('stage').dataset.saved ?? 0"))

    def reopen(self, now):
        """Open the page again at another time of the computer."""
        old, self.page = self.page, self.context.new_page()
        old.close()
        self.at(now, False)
        self.page.add_init_script(COMPUTER.replace("AHEAD", str(self.ahead)))
        self.page.on("pageerror", lambda e: self.errors.append(str(e)))
        self.page.on("dialog", lambda dialog: dialog.accept())
        self.page.goto(self.path.as_uri())
        end = time.monotonic() + 20
        while not self.page.evaluate("window.lite && !lite.booting() && document.getElementById('stage').hasAttribute('data-running')"):
            assert time.monotonic() < end and not self.errors, self.errors
            self.page.wait_for_timeout(20)
        self.page.locator("#face").focus()

    def appointment(self, slot, at, repeat=None):
        """Set one, from the TIME menu and back to it. `repeat`: 1 to 4 for a minute to a week."""
        self.press(1, slot)
        self.type(at.strftime("%H.%M"))
        self.press(1)
        self.type(at.strftime("%m.%d%Y"))
        self.press(0)
        if repeat is not None:
            self.press(4)
            self.type("1")
            self.press(repeat)
        self.press(11, 11)

    def rings(self):
        """An appointment that rings has its number before its date."""
        return self.text()[1:3] == ": "

    def alarm(self):
        return bool(self.page.evaluate("lite.annunciators()[3]"))

    def rang(self, within=5):
        end = time.monotonic() + within
        while not self.rings():
            assert time.monotonic() < end, self.text()
            self.page.wait_for_timeout(30)

    def silent(self, seconds):
        end = time.monotonic() + seconds
        while time.monotonic() < end:
            assert not self.rings(), self.text()
            self.page.wait_for_timeout(30)

    def list(self):
        """What the APPT menu says is set and past due, from anywhere and back to the TIME menu."""
        self.press(*TIME, 1)
        self.page.wait_for_timeout(200)
        text = self.text()
        self.press(*TIME)
        return text


def clock_opened(browser, path):
    """The computer's time at the first start, in a saved calculator and in one opened from a file."""
    it = Clocked(browser, path, datetime(2031, 2, 28, 23, 59, 40), accept_downloads=True)
    it.press(*TIME)
    it.right(1)
    it.press(3, 4)   # 24 hours
    it.type("9")     # a number on the entry line
    it.settled()
    with it.page.expect_download() as download:
        it.page.evaluate("document.getElementById('state-save').click()")
    state = {"name": "clock.17bstate", "mimeType": "application/octet-stream", "buffer": download.value.path().read_bytes()}
    it.reopen(datetime(2032, 2, 29, 13, 5, 6))
    assert it.text() == "9", it.text()
    it.press(32)
    assert it.text().startswith("SUN 02/29/32 13:05:"), it.text()
    it.press(4)
    it.right()
    # The first picture after opening already has the time.
    it.settled()
    it.reopen(datetime(2030, 7, 4, 5, 6, 7))
    first = it.shown()
    assert abs(first - it.now()) < timedelta(seconds=4), first
    it.at(datetime(2035, 12, 31, 23, 59, 57))
    it.page.set_input_files("#state-file", state)
    end = time.monotonic() + 10
    while it.text() != "9":
        assert time.monotonic() < end, it.text()
        it.page.wait_for_timeout(50)
    it.press(32)
    assert it.text().startswith(("MON 12/31/35 23:59:", "TUE 01/01/36 00:00:")), it.text()
    it.close()


def clock_changes(browser, path):
    """Time zone, summer time, a sleeping computer and a hidden page."""
    it = Clocked(browser, path, datetime(2026, 3, 29, 1, 59, 50))
    it.press(*TIME)
    it.right(1)
    for now in (datetime(2026, 3, 29, 3, 0, 0), datetime(2026, 3, 28, 17, 0, 1), datetime(2026, 10, 25, 2, 59, 59), datetime(2026, 10, 25, 2, 0, 0),
                datetime(2028, 2, 29, 12, 0, 0), datetime(2027, 12, 31, 23, 59, 59), datetime(2068, 12, 31, 11, 0, 0), datetime(2026, 4, 1, 8, 0, 3)):
        it.at(now)
        it.right(1)
    it.page.evaluate("window.hidden = true")
    it.page.wait_for_timeout(2500)
    it.at(it.now() + timedelta(hours=8))
    it.page.evaluate("show()")
    it.right(1)
    it.close()


def clock_speeds(browser, path):
    """Real time at every speed, also with a key held."""
    it = Clocked(browser, path, datetime(2026, 5, 6, 7, 8, 9))
    it.press(*TIME)
    for speed in range(7):
        it.speed(speed)
        it.right(1.5)
        for _ in range(8):
            it.page.wait_for_timeout(200)
            behind = (it.now() - it.shown()).total_seconds()
            assert -.6 < behind < 1.7, (speed, behind)
    it.page.keyboard.down("Tab")
    it.page.wait_for_timeout(3000)
    behind = (it.now() - it.shown()).total_seconds()
    assert -.6 < behind < 1.7, behind
    it.page.keyboard.up("Tab")
    it.close()


def clock_memory(browser, path):
    """Setting the clock changes the clock's own bytes and nothing else, and it is not set in a calculation."""
    it = Clocked(browser, path, datetime(2026, 6, 7, 8, 9, 10))
    it.type("12+34=")
    it.press(6, 28)                 # STO 1
    it.press(4, 3)                  # the name of a new equation
    it.type("ABC")
    set_clock = """time => {
        const take = () => { const at = core.save(); return new Uint8Array(core.memory.buffer, at, core.size()).slice(); };
        const before = take(), at = core.input(7);
        new Uint8Array(core.memory.buffer, at, 7).set(time);
        const done = core.set_time(250), after = take(), changed = [];
        for (let i = 0; i < before.length; i++) if (before[i] !== after[i]) changed.push(i);
        return [done, changed];
    }"""
    ram = 163                       # where the memory starts in a snapshot; the interrupt's timer is at 9
    own = {*range(9, 17), *range(ram + 0xfef, ram + 0xff7), ram + 0x1039, ram + 0x103b}
    for entry in ("", "77"):
        end = time.monotonic() + 10
        while True:
            done, changed = it.page.evaluate(set_clock, [20, 27, 1, 2, 3, 4, 5])
            if done:
                break
            assert not changed and time.monotonic() < end
            it.page.wait_for_timeout(20)
        assert set(changed) <= own and len(changed) > 6, changed
        name = it.text()
        it.page.wait_for_timeout(1000)
        assert it.text().replace("?", "") == name.replace("?", ""), (name, it.text())
        it.press(11)
        it.press(32, 32, 27, 11)
        it.type("77")
    assert it.text() == "77", it.text()
    it.press(7, 28)                 # RCL 1
    assert it.text().endswith("46.00"), it.text()
    # In the middle of an instruction or a calculation the core refuses it.
    it.page.evaluate("""() => { core.key(35, 1); core.run(3000); }""")
    refused = it.page.evaluate("""time => {
        let refused = 0;
        for (let i = 0; i < 400; i++) {
            core.run(500);
            const at = core.input(7);
            new Uint8Array(core.memory.buffer, at, 7).set(time);
            refused += !core.set_time(0);
        }
        core.key(35, 0);
        return refused;
    }""", [20, 27, 1, 2, 3, 4, 5])
    assert refused > 20, refused
    it.press(32, 32, 27, 11)
    it.type("5*6=")
    assert it.text() == "30.00", it.text()
    it.close()


def clock_of_the_user(browser, path):
    """Another time set on the calculator goes, the formats stay."""
    it = Clocked(browser, path, datetime(2026, 8, 9, 14, 15, 16))
    it.press(*TIME, 3)
    it.type("1.012005")
    it.press(0)
    it.type("3.04")
    it.press(1)
    it.right(2)
    it.press(3, 4)   # day.month.year and 24 hours
    it.settled()
    it.reopen(datetime(2026, 11, 30, 20, 21, 22))
    # Saved while the firmware was busy with a key, it has to finish that first.
    end = time.monotonic() + 1
    while not it.text().startswith("MON 30.11.26 20:21:"):
        assert time.monotonic() < end, it.text()
        it.page.wait_for_timeout(20)
    it.close()


def clock_missed(browser, path):
    """An appointment that fell due while the page was closed or hidden is past due, once, and an answered one is gone."""
    start = datetime(2026, 9, 10, 11, 12, 13)
    for off in (False, True):
        it = Clocked(browser, path, start)
        it.press(*TIME)
        it.appointment(0, datetime(2026, 9, 10, 12, 30))
        it.appointment(2, datetime(2026, 9, 11, 7, 0), repeat=3)
        it.appointment(3, datetime(2026, 9, 20, 9, 0))
        assert it.list() == "SET:1,3,4", it.list()
        if off:
            it.press(27, 32)
            it.page.wait_for_timeout(1500)
            assert it.page.evaluate("lite.off()")
        it.settled()
        for opened in range(2):   # the second time nothing new has happened
            it.reopen(datetime(2026, 9, 12, 10, opened, 30))
            it.silent(3)
            assert it.alarm(), it.text()
            it.settled()
        it.press(*TIME)
        it.right()
        assert it.list() == "DUE:1,3 SET:4", it.list()
        for slot in (0, 2):          # looking at them answers them
            it.press(1, slot, 11)
            it.page.wait_for_timeout(1500)
            it.press(*TIME)
        assert not it.alarm() and it.list() == "SET:3,4", it.list()
        it.press(1, 2)               # the daily one is on its next date
        assert it.text().startswith("3: SUN 09/13/26") and "07:00A" in it.text(), it.text()
        it.press(11, *TIME)          # the firmware forgets one that is left with MAIN instead of EXIT
        it.settled()
        it.reopen(datetime(2026, 9, 12, 10, 5, 0))
        it.silent(1.5)
        assert not it.alarm() and it.list() == "SET:3,4", it.list()
        # Now the page is hidden meanwhile.
        it.page.evaluate("window.hidden = true")
        it.at(datetime(2026, 9, 13, 7, 30, 10))
        it.page.evaluate("show()")
        it.silent(2)
        assert it.alarm() and it.list() == "DUE:3 SET:4", it.list()
        it.right()
        it.close()


def clock_rings(browser, path):
    """An appointment rings at its minute, whatever small corrections come then, and not again when the clock goes back."""
    due = datetime(2026, 9, 10, 12, 30)
    for before, after in ((-2, 1), (-1.5, 3), (-30, -3)):   # the clock is corrected over the minute, or to just before it
        it = Clocked(browser, path, due - timedelta(minutes=30))
        it.press(*TIME)
        it.appointment(0, due)
        it.at(due + timedelta(seconds=before - 3))
        it.silent(2.5)
        it.at(due + timedelta(seconds=after))
        it.rang(6)
        it.press(18)
        it.page.wait_for_timeout(700)
        assert not it.rings() and not it.alarm(), it.text()
        for back in (timedelta(seconds=-4), timedelta(hours=-9)):
            it.at(due + back)
            it.silent(5.5)
        assert not it.alarm() and it.list() == "SELECT AN APPOINTMENT", it.list()
        it.settled()
        it.reopen(due - timedelta(seconds=2))
        it.silent(4)
        it.close()
    # A few seconds more or less ten minutes before it do nothing.
    it = Clocked(browser, path, due - timedelta(minutes=10, seconds=3))
    it.press(*TIME)
    it.appointment(0, due)
    for seconds in (4, -4, 2, -2):
        it.at(it.now() + timedelta(seconds=seconds))
        it.silent(1)
    assert it.list() == "SET:1", it.list()
    # It rings for a page that is opened in its minute. Not answered, it is past due and saved so without a key.
    it.settled()
    it.reopen(due + timedelta(seconds=5))
    it.rang()
    stamp = it.saved()
    end = time.monotonic() + 40
    while it.rings():
        assert time.monotonic() < end
        it.page.wait_for_timeout(100)
    it.settled()
    it.page.wait_for_timeout(1000)
    assert it.alarm() and it.saved() > stamp
    it.reopen(due + timedelta(minutes=5))
    it.silent(2)
    assert it.alarm()
    it.close()


# What appointments at 12:30 and 12:31 do when the page is left and comes back: which one rings then, and what the APPT menu
# says after it was answered. One of the present minute rings, one of an earlier minute is past due.
PAUSES = (
    # appointments, page left, page back, rings, afterwards
    (1, "12:30:02", "12:30:10", 1, "SELECT AN APPOINTMENT"),   # rang when the page was left
    (1, "12:30:02", "12:30:40", None, "DUE:1"),
    (1, "12:30:02", "12:31:30", None, "DUE:1"),
    (1, "12:30:02", "18:45:06", None, "DUE:1"),
    (1, "12:28:00", "12:30:10", 1, "SELECT AN APPOINTMENT"),   # fell due meanwhile
    (1, "12:28:00", "12:31:05", None, "DUE:1"),
    (1, "12:28:00", "18:45:06", None, "DUE:1"),
    (1, "12:28:00", "12:29:30", None, "SET:1"),                # comes later
    (2, "12:30:02", "12:30:40", None, "DUE:1 SET:2"),
    (2, "12:30:57", "12:31:04", 2, "DUE:1"),
    (2, "12:30:02", "12:31:10", 2, "DUE:1"),
    (2, "12:28:00", "12:30:10", 1, "SET:2"),
    (2, "12:28:00", "12:31:10", 2, "DUE:1"),
    (2, "12:28:00", "18:45:06", None, "DUE:1,2"),
)


def clock_pauses(browser, path):
    """The table above, for a hidden and for a closed page. The next key is taken for an answer only by one that rings."""
    def time_of(text):
        return datetime.strptime("2026-09-10 " + text, "%Y-%m-%d %H:%M:%S")

    wrong = []
    for count, left, back, ringing, afterwards in PAUSES:
        for closed in (False, True):
            it = Clocked(browser, path, time_of("12:20:00"))
            it.press(*TIME)
            for slot in range(count):
                it.appointment(slot, time_of(f"12:3{slot}:00"))
            it.press(27, 11, 32)
            it.type("12+")
            if left > "12:30":
                it.at(time_of(left) - timedelta(seconds=2))
                it.rang()
            else:
                it.at(time_of(left))
                it.page.wait_for_timeout(200)
            it.settled()
            if closed:
                it.reopen(time_of(back))
            else:
                it.page.evaluate("window.hidden = true")
                it.at(time_of(back))
                it.page.evaluate("show()")
            it.page.wait_for_timeout(700)
            found = int(it.text()[0]) if it.rings() else None
            if found:
                it.press(18)
                it.page.wait_for_timeout(700)
            it.type("3=")
            result, menu = it.text(), it.list()
            if (found, result, menu) != (ringing, "15.00", afterwards):
                wrong.append((count, left, back, "closed" if closed else "hidden", found, result, menu))
            it.close()
    assert not wrong, wrong


def clock_saved(browser, path):
    """Nothing is written without a change: neither for a new calculator nor for a saved one that only stands there."""
    it = Clocked(browser, path, datetime(2026, 9, 10, 11, 12, 13), english=False)
    it.page.wait_for_timeout(3000)
    it.at(datetime(2026, 9, 12, 11, 12, 13))
    it.page.wait_for_timeout(1000)
    it.page.evaluate("dispatchEvent(new Event('pagehide'))")
    it.page.wait_for_timeout(500)
    assert not it.saved() and not it.page.evaluate("lite.unsaved()")
    it.press(1, 32, *TIME)
    it.right()
    it.settled()
    it.reopen(datetime(2026, 9, 14, 1, 2, 3))
    stamp = it.saved()              # the page before may have saved once more as it was closed
    it.right()
    it.at(datetime(2026, 9, 14, 2, 2, 3))
    it.page.wait_for_timeout(12000)
    it.page.evaluate("dispatchEvent(new Event('pagehide'))")
    it.page.wait_for_timeout(500)
    assert it.saved() == stamp and not it.page.evaluate("lite.unsaved()")
    # A second tab shows the time, but never writes.
    other = it.context.new_page()
    other.goto(path.as_uri())
    other.wait_for_timeout(2000)
    assert other.evaluate("!lite.booting() && lite.waiting()")
    other.evaluate("dispatchEvent(new Event('pagehide'))")
    other.wait_for_timeout(500)
    assert int(other.evaluate("document.getElementById('stage').dataset.saved")) == stamp
    other.close()
    it.close()


CLOCK = (clock_opened, clock_changes, clock_speeds, clock_memory, clock_of_the_user, clock_missed, clock_rings, clock_pauses, clock_saved)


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
    it = Clocked(browser, path, datetime(2026, 9, 10, 20, 0), """
      window.tones = [];
      let frame = 0;
      // Slow frames, so that several tones fall into one on a fast computer, too.
      (function next() {
        frame++;
        for (const end = performance.now() + 60; performance.now() < end;);
        requestAnimationFrame(next);
      })();
      const { start, stop } = OscillatorNode.prototype;
      OscillatorNode.prototype.start = function (at) { tones.push({frame, at}); return start.call(this, at); };
      OscillatorNode.prototype.stop = function (at) { tones.at(-1).end = at; return stop.call(this, at); };
    """)
    it.type("1")
    # Without a sound card Firefox starts its audio only after a dialog.
    it.page.evaluate("confirm('Start the audio')")
    it.press(32, 32, *TIME)
    it.appointment(0, datetime(2026, 9, 10, 21, 9))
    it.at(datetime(2026, 9, 10, 21, 8, 59))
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
    # A date and a time of one's own go at once: the computer's are back.
    for number, key in ("4.032008", 0), ("21.0830", 1):
        type_keys(number)
        keys(key)
        page.wait_for_timeout(500)
        then = page.evaluate("lite.text()")
        print("clock", then, flush=True)
        off = datetime.strptime(then + "M", "%a %m/%d/%y %I:%M:%S%p") - datetime.now()
        assert abs(off.total_seconds()) < 3, then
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
                for check in CLOCK:
                    check(browser, args.page.resolve())
                    print(check.__name__.replace("_", " "), "passed", flush=True)
                changed_part(browser, args.page.resolve())
                overlapping_letters(browser, args.page.resolve())
                menu_labels(browser, args.page.resolve())
                alarm_tones(browser, args.page.resolve())
                run(browser, args.page.resolve(), folder)
    print("17bII+ Lite passed in both browsers")
