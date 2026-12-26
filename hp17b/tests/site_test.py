#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-2.0-or-later
"""Use the 17bII+ on the site and exchange calculators with its Lite page."""
import argparse
import sys
import tempfile
import time
from pathlib import Path

from playwright.sync_api import sync_playwright

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "site/tests"))
from served import mark, site  # noqa: E402


def run(browser, url, lite, dest):
    context = browser.new_context(viewport={"width": 900, "height": 950})
    page = context.new_page()
    errors = []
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

    def enter(keys):
        page.locator("#face").focus()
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

    page.goto(lite.as_uri())
    ready()
    enter("11+12=")
    result("23.00")
    save("lite.17bstate")
    page.goto(url + "#17bII+")
    ready()
    assert page.url == url + mark("17b")
    assert page.locator("#model").input_value() == "17b"
    assert page.locator('optgroup[label="Financial"] option:checked').inner_text() == "HP 17bII+ Financial Calculator"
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
    enter("p")
    wait("document.querySelector('#printer').hasAttribute('data-unread')")
    page.click("#printer")
    wait("document.querySelector('#paper').textContent.includes('56.00')")
    page.screenshot(path=dest / "printer.png")
    with page.expect_download() as dl:
        page.click("#save-paper")
    assert "56.00" in dl.value.path().read_text(encoding="utf-8")
    page.click("#clear-paper")
    assert not page.locator("#paper").text_content()
    page.click('[data-panel="printer"] .panel-title button')
    page.click("#about-link")
    assert "Printer" in page.locator("#about-model").inner_text()
    wait("document.querySelectorAll('#about details').length >= 3")
    page.evaluate("document.querySelectorAll('#about details').forEach(d => d.open = true)")
    wait("Array.from(document.querySelectorAll('#about details')).every(d => d.querySelector('code')?.textContent)")
    assert "SIL Open Font License" in page.locator("#about-model").text_content()
    page.keyboard.press("Escape")
    print("offline keyboard, Paste, Printer and notices passed", flush=True)

    enter("c1/0=")
    result("ERROR")
    wait("notes.length > 0")
    page.click("#settings-link")
    # Keep this open for two samples. A quick click can miss a bad timer.
    wait("document.querySelector('#mips').textContent.includes('× real time')")
    speed = page.locator("#mips").text_content()
    print(speed, flush=True)
    assert "6.0 MHz" in speed and "NaN" not in speed
    page.screenshot(path=dest / "settings.png")
    page.uncheck("#beep")
    page.uncheck("#grid")
    page.click("#settings-link")
    page.evaluate("notes.length = 0")
    enter("cc1/0=")
    result("ERROR")
    assert page.evaluate("notes.length === 0")
    enter("cc7+2=")
    result("9.00")
    save("site.17bstate")
    context.set_offline(False)
    page.reload()
    ready()
    result("9.00")
    assert not page.is_checked("#beep") and not page.is_checked("#grid")
    page.goto(lite.as_uri())
    ready()
    restore("site.17bstate")
    result("9.00")
    assert not errors, errors
    context.close()


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("browsers", nargs="*", default=["chromium", "firefox"])
    parser.add_argument("--lite", type=Path, default=ROOT / "build/17b.html")
    parser.add_argument("--shots", type=Path)
    args = parser.parse_args()
    with site("17b") as url, sync_playwright() as p, tempfile.TemporaryDirectory() as tmp:
        for name in args.browsers:
            folder = (args.shots or Path(tmp)) / name
            folder.mkdir(parents=True, exist_ok=True)
            with getattr(p, name).launch() as browser:
                run(browser, url, args.lite.resolve(), folder)
            print(f"17bII+ site passed in {name}")
