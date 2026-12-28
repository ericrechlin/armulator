#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-2.0-or-later
"""Use the 17bII+ on the site and exchange calculators with its Lite page."""
import argparse
import sys
import tempfile
import time
from datetime import datetime
from pathlib import Path

from playwright.sync_api import sync_playwright

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "site/tests"))
from served import mark, site  # noqa: E402


def run(browser, url, lite, dest):
    context = browser.new_context(viewport={"width": 900, "height": 950})
    page = context.new_page()
    errors = []
    incorrect = []
    page.on("pageerror", lambda e: errors.append(e.stack or str(e)))
    page.on("dialog", lambda d: d.accept())
    page.add_init_script("""
      window.notes = [];
      const start = OscillatorNode.prototype.start;
      OscillatorNode.prototype.start = function (...args) {
        notes.push(this.frequency.value);
        return start.apply(this, args);
      };
    """)

    def wait(condition):
        end = time.monotonic() + 20
        while not page.evaluate(condition):
            assert not errors, errors
            assert time.monotonic() < end, (condition, page.locator("#status").text_content())
            page.wait_for_timeout(50)

    def ready():
        wait("window.lite && !lite.booting() && lite.waiting()")

    def result(expected):
        wait(f"lite.waiting() && lite.text().includes('{expected}')")
        print(page.url.split("/")[-1], page.evaluate("lite.text()"), flush=True)

    def visible():
        # At 900 by 950, Smart makes the rows four pixels high. Read the centre
        # of every dot on the visible glass, including the menu below the answer.
        # The firmware and the offscreen canvas can both have an intact answer
        # when a digit is missing on the page.
        page.wait_for_timeout(300)  # layout repaints the case after the panel moves
        missed = page.evaluate("""() => {
            const lcd = document.getElementById("lcd"), w = lcd.width, h = lcd.height;
            const pixels = lcd.getContext("2d").getImageData(0, 0, w, h).data;
            const wrong = [];
            lite.dots().forEach((line, row) => {
                const y = Math.floor((52 + (row + .5) * 6.2) * h / 166);
                for (let col = 0; col < line.length; ++col) {
                    const x = Math.floor((16 + (col + .5) * 4.06) * w / 564);
                    if ((pixels[4 * (y * w + x)] < 110) !== (line[col] === "1")) wrong.push([col, row]);
                }
            });
            return wrong;
        }""")
        if missed:
            incorrect.append((page.evaluate("lite.text()"), len(missed), missed[:10]))

    def enter(keys, clear=0):
        page.locator("#face").focus()
        for _ in range(clear):
            page.keyboard.press("Delete")
        page.keyboard.type(keys)
        ready()

    def save(name):
        page.click("#settings-link")
        with page.expect_download() as dl:
            page.click("#state-save")
        assert dl.value.suggested_filename.endswith(".17bstate")
        dl.value.save_as(dest / name)

    def restore(name):
        page.click("#settings-link")
        with page.expect_file_chooser() as chooser:
            page.click("#state-open")
        chooser.value.set_files(dest / name)
        wait("!document.querySelector('#settings').open")
        ready()

    def english():
        assert page.evaluate("lite.text()") == "SELECT LANGUAGE"
        page.wait_for_timeout(300)
        box = page.locator("#lcd").bounding_box()
        page.mouse.click(box["x"] + box["width"] * (16 + 4.06 * 32.5) / 564, box["y"] + box["height"] * (52 + 6.2 * 12.5) / 166)
        result("MEMORY LOST")

    page.goto(lite.as_uri())
    ready()
    english()
    enter("11+12=")
    result("23.00")
    visible()
    save("lite.17bstate")
    page.goto(url + "#17bII+")
    ready()
    assert page.url == url + mark("17b")
    assert page.locator("#model").input_value() == "17b"
    assert page.locator('optgroup[label="Financial"] option:checked').inner_text() == "HP 17bII+ Financial Calculator"
    wait("!lite.unsaved()")
    page.reload()
    ready()
    english()
    restore("lite.17bstate")
    result("23.00")
    wait("!lite.unsaved()")
    page.reload()
    ready()
    result("23.00")
    page.click("#reset-button")
    page.click("#restart")
    ready()
    result("23.00")

    context.set_offline(True)
    page.click("#keys-button")
    wait("document.querySelectorAll('#key-list tr').length >= 37")
    assert "F6" in page.locator("#key-list").inner_text()
    page.screenshot(path=dest / "keyboard.png")
    page.click("#keys-button")
    page.evaluate("Object.defineProperty(navigator, 'clipboard', {value: undefined})")
    page.click("#paste")
    page.fill("#paste-text", "7 × 8 =")
    page.click("#paste-type")
    result("56.00")
    page.evaluate("notes.length = 0")
    enter("'")
    wait("document.querySelector('#printer').hasAttribute('data-unread')")
    page.click("#printer")
    assert page.locator("#printer-mode").input_value() == "auto"
    wait("document.querySelector('#paper').textContent.includes('56.00')")
    wait("document.querySelector('#printer-vector').width > 0 && !document.querySelector('#paper-tear').hidden")
    wait("document.querySelector('#printer-vector').getContext('2d').getImageData(30,30,1,1).data[3] === 255")
    page.wait_for_timeout(1400)
    visible()
    page.screenshot(path=dest / "printer.png")
    corner = page.get_by_role("slider", name="Printer scale")
    assert corner.count() == 1, "the printer needs its own resize handle"
    assert page.locator("#printer-mode option").all_inner_texts() == [
        "Auto", "Authentic", "Always 82240A", "Always 82240B"]
    assert page.get_by_role("button", name="Paper advance").is_visible()

    def printer_width():
        return page.locator("#printer-vector").bounding_box()["width"]

    fitted = printer_width()
    assert "Fit" in corner.get_attribute("aria-valuetext")
    corner.scroll_into_view_if_needed()
    handle = corner.bounding_box()
    x, y = handle["x"] + handle["width"] / 2, handle["y"] + handle["height"] / 2
    page.mouse.move(x, y)
    page.mouse.down()
    # Aim just short of one physical pixel per printed dot. At this
    # device scale 178 dots across 512 of the 800 units give 278 px.
    page.mouse.move(x + 270 - fitted, y - 10, steps=3)
    page.mouse.up()
    assert printer_width() == 278
    corner.dblclick()
    assert abs(printer_width() - fitted) < 1
    corner.press("ArrowRight")
    assert abs(printer_width() - fitted - 80) < 1
    panel = page.locator('[data-panel="printer"]')
    for _ in range(3):
        corner.press("ArrowUp")
    assert panel.bounding_box()["width"] == 900 - 360
    for _ in range(6):
        corner.press("ArrowDown")
    assert printer_width() == 80
    corner.press("Home")
    assert abs(printer_width() - fitted) < 1
    assert page.evaluate("lite.text()") == "56.00"

    with page.expect_download() as dl:
        page.click("#save-paper")
    assert "56.00" in dl.value.path().read_text(encoding="utf-8")
    with page.expect_download() as dl:
        page.click("#paper-save")
    png = dl.value.path().read_bytes()
    assert png.startswith(b"\x89PNG\r\n") and int.from_bytes(png[16:20], "big") == 166
    first = page.locator("#paper").text_content()
    page.locator("#face").focus()
    page.keyboard.press("F11")
    wait(f"document.querySelector('#paper').textContent === {first + first!r}")
    assert page.evaluate("notes") == [], "printing should not sound the beeper"
    page.click("#printer-power")
    assert page.is_disabled("#paper-feed")
    page.wait_for_timeout(200)
    still = page.locator("#printer-vector").screenshot()
    page.wait_for_timeout(250)
    assert still == page.locator("#printer-vector").screenshot()
    printed = page.locator("#paper").text_content()
    enter("78='", clear=1)
    # Until the calculator has sent the whole line, as its printer sign tells: a printer that is switched
    # on before that, the real one too, prints the rest of it.
    wait("lite.annunciators()[2]")
    wait("!lite.annunciators()[2]")
    assert page.locator("#paper").text_content() == printed
    page.click("#printer-power")
    assert page.is_enabled("#paper-feed")
    enter("'")
    wait("document.querySelector('#paper').textContent.includes('78.00')")
    before = page.locator("#paper-status").text_content()
    page.click("#paper-feed")
    wait(f"document.querySelector('#paper-status').textContent !== {before!r}")
    page.uncheck("#real-printer")
    assert page.is_visible("#paper") and not page.is_visible("#printer-vector")
    # Switching to the roll repaints the bitmap on the next animation frame.
    wait("document.querySelector('#paper-bitmap').height >= 32")
    page.screenshot(path=dest / "paper.png")
    page.locator("#paper-bitmap").press("Enter")
    assert page.locator("#confirm-cancel").evaluate("el => el === document.activeElement")
    page.keyboard.press("Escape")
    assert page.is_visible("#paper") and "78.00" in page.locator("#paper").inner_text()
    page.check("#real-printer")
    page.click("#paper-tear")
    page.click("#confirm-ok")
    wait("document.querySelector('#paper').textContent === '(no text)'")
    corner.press("ArrowLeft")
    saved_width = printer_width()
    assert abs(saved_width - fitted + 80) < 1
    page.select_option("#printer-mode", "B")
    page.click("#printer-power")
    page.click('[data-panel="printer"] .panel-title button')
    page.click("#help-link")
    assert page.get_by_role("link", name="HP 17bII+ Owner's Manual").get_attribute("href") == "https://literature.hpcalc.org/items/87"
    page.click("#about-link")
    assert "82240B" not in page.locator("#about-model").inner_text()
    assert page.locator("#about-model h3 a").get_attribute("href") == "LICENSE"
    license_text = (ROOT / "build/site/LICENSE").read_text(encoding="utf-8")
    for notice in ("site/printer/NOTICE", "hp10bii/NOTICE"):
        assert (ROOT / notice).read_text(encoding="utf-8") in license_text
    assert "libc++" in license_text and "LLVM" in license_text
    wait("document.querySelectorAll('#about details').length >= 3")
    page.evaluate("document.querySelectorAll('#about details').forEach(d => d.open = true)")
    wait("Array.from(document.querySelectorAll('#about details')).every(d => d.querySelector('code')?.textContent)")
    assert "SIL Open Font License" in page.locator("#about-model").text_content()
    page.keyboard.press("Escape")
    print("offline keyboard, Paste, Printer and notices passed", flush=True)

    enter("1/0=", clear=1)
    result("ERROR")
    wait("notes.length > 0")
    page.click("#settings-link")
    # Keep this open for two samples. A quick click can miss a bad timer.
    wait("document.querySelector('#mips').textContent.includes('× real time')")
    speed = page.locator("#mips").text_content()
    print(speed, flush=True)
    assert "6.0 MHz" in speed and "NaN" not in speed
    visible()
    page.screenshot(path=dest / "settings.png")
    page.uncheck("#beep")
    page.uncheck("#grid")
    page.click("#settings-link")
    page.evaluate("notes.length = 0")
    enter("1/0=", clear=2)
    result("ERROR")
    assert page.evaluate("notes.length === 0")
    enter("7+2=", clear=2)
    result("9.00")
    save("site.17bstate")
    context.set_offline(False)
    page.reload()
    ready()
    result("9.00")
    page.click("#printer")
    assert abs(printer_width() - saved_width) < 1, (printer_width(), saved_width)
    assert page.locator("#printer-mode").input_value() == "B"
    page.set_viewport_size({"width": 390, "height": 844})
    corner.press("Home")
    phone_fit = printer_width()
    corner.press("ArrowLeft")
    assert abs(printer_width() - phone_fit + 80) < 1
    # Opening Settings while the printer is below the calculator must not
    # scroll the keys out of sight. The saved pair has the same layout.
    page.locator("#toolbar").scroll_into_view_if_needed()
    page.click("#settings-link")
    for pair in ("opened", "restored"):
        if pair == "restored":
            page.reload()
            ready()
        page.locator("#speed").wait_for(state="visible")
        page.wait_for_timeout(450)
        face = page.locator("#face").bounding_box()
        speed = page.locator("#speed").bounding_box()
        printer = page.locator("[data-panel=printer]").bounding_box()
        assert 0 <= face["y"] < face["y"] + face["height"] <= speed["y"], (pair, face, speed)
        assert speed["y"] + speed["height"] <= 844 <= printer["y"] + 1, (pair, speed, printer)
        page.locator("#speed").press("ArrowRight")
        page.keyboard.press("ArrowLeft")
        assert abs(printer_width() - phone_fit + 80) < 1
        page.screenshot(path=dest / f"settings-printer-{pair}.png")
    page.click("#settings-link")
    corner.scroll_into_view_if_needed()
    corner.press("Escape")
    assert not corner.is_visible()
    page.set_viewport_size({"width": 900, "height": 950})
    page.click("#printer")
    corner.press("Home")
    page.select_option("#printer-mode", "auto")
    assert page.is_disabled("#paper-feed")
    page.click("#printer-power")
    assert page.is_enabled("#paper-feed")
    page.click('[data-panel="printer"] .panel-title button')
    assert not page.is_checked("#beep") and not page.is_checked("#grid")
    # In landscape too a menu label is the key below the glass.
    for compact in (False, True):
        page.click("#rotate")
        if compact:
            page.click("#compact-button")
        page.wait_for_timeout(600)
        for slot in (0, 5):
            enter("`")
            page.evaluate("lite.press(27)")
            enter("`")
            main = page.evaluate("lite.dots().slice(8).join()")
            page.evaluate("slot => lite.press(slot)", slot)
            page.wait_for_timeout(300)
            ready()
            wanted = page.evaluate("lite.dots().slice(8).join()")
            page.evaluate("lite.press(27)")
            enter("`")
            assert page.evaluate("lite.dots().slice(8).join()") == main != wanted
            box = page.locator("#lcd").bounding_box()
            page.mouse.click(box["x"] + box["width"] * (16 + 4.06 * (22 * slot + 10.5)) / 564, box["y"] + box["height"] * (52 + 6.2 * 12.5) / 166)
            page.wait_for_timeout(300)
            ready()
            assert page.evaluate("lite.dots().slice(8).join()") == wanted, ("landscape", compact, slot)
        page.evaluate("lite.press(27)")
        enter("`")
        if compact:
            page.click("#compact-button")
        page.click("#rotate")
        page.wait_for_timeout(400)
    # The clock has the computer's time, also in a calculator that is opened again.
    page.evaluate("[27, 11, 32, 3].forEach(code => lite.press(code))")
    for opened in range(2):
        ready()
        page.wait_for_timeout(1500)
        shown = page.evaluate("lite.text()")
        off = datetime.strptime(shown + "M", "%a %m/%d/%y %I:%M:%S%p") - datetime.now()
        assert abs(off.total_seconds()) < 2, (shown, off)
        if not opened:
            wait("!lite.unsaved()")
            page.goto("about:blank")
            page.wait_for_timeout(3000)
            page.goto(url + "#17bII+")
    page.goto(lite.as_uri())
    ready()
    restore("site.17bstate")
    result("9.00")
    assert not errors, errors
    assert not incorrect, ("incorrect dots on the glass", incorrect)
    context.close()


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("browsers", nargs="*", default=["chromium", "firefox"])
    parser.add_argument("--lite", type=Path, default=ROOT / "build/17biiplus.html")
    parser.add_argument("--shots", type=Path)
    args = parser.parse_args()
    with site("17b") as url, sync_playwright() as p, tempfile.TemporaryDirectory() as tmp:
        for name in args.browsers:
            folder = (args.shots or Path(tmp)) / name
            folder.mkdir(parents=True, exist_ok=True)
            with getattr(p, name).launch() as browser:
                run(browser, url, args.lite.resolve(), folder)
            print(f"17bII+ site passed in {name}")
