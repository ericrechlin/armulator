#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-2.0-or-later
"""Exchange real state files with Lite and exercise the installed 300s models."""
import argparse
import sys
import tempfile
from pathlib import Path

from playwright.sync_api import sync_playwright

ROOT = Path(__file__).resolve().parents[2]
sys.path[:0] = [str(Path(__file__).resolve().parent), str(ROOT / "site/tests")]
from page_test import clearance, square, until  # noqa: E402
from served import site  # noqa: E402

NAMES = {"300s": "HP SmartCalc 300s", "300splus": "HP 300s+"}


def exercise(browser, url, models, lite, dest):
    context = browser.new_context(viewport={"width": 1140, "height": 850})
    page = context.new_page()
    errors, fetched, answers, files = [], [], {}, {}
    page.on("pageerror", lambda error: errors.append(error.stack or str(error)))
    page.on("dialog", lambda dialog: dialog.accept())
    page.on("request", lambda request: fetched.append(request.url) if "/models/" in request.url else None)

    def ready():
        page.wait_for_selector("#stage[data-running]")
        until(page, "window.lite && !lite.booting() && lite.keys().length === 50")

    def glass():
        ready()
        # Exclude the status line and its blinking Disp indicator.
        raw = page.evaluate("lite.lcd()")
        return bytes(raw[98*i+x] & (127 if i == 3 else 255) for i in range(4) for x in range(96))

    def enter(text):
        page.locator("#face").focus()
        page.keyboard.press("Delete")
        page.keyboard.type(text)
        until(page, "!lite.unsaved()")
        return glass()

    def save(model, origin):
        page.click("#settings-link")
        with page.expect_download() as event:
            page.click("#state-save")
        extension = "." + model + "state"
        assert event.value.suggested_filename.endswith(extension)
        path = dest / (origin + extension)
        event.value.save_as(path)
        return path

    def restore(path):
        page.click("#settings-link")
        with page.expect_file_chooser() as event:
            page.click("#state-open")
        event.value.set_files(path)
        until(page, "!document.querySelector('#settings').open")
        until(page, "!lite.unsaved()")
        ready()

    def speeds(model):
        # Read the selected multiplier and allow the meter two new
        # samples after a change. The processor clock stays the same.
        slider = page.locator("#speed")
        clock = page.evaluate("MODEL.hz / 1e6")
        for step, target in ((0, .25), (4, 4), (2, 1)):
            slider.fill(str(step))
            value = page.locator("#speed-value").text_content()
            assert value == ("1× real time" if target == 1 else f"{target}×"), value
            # The first interval can include time at the previous speed.
            page.wait_for_timeout(2000)
            until(page, f"""(() => {{
                const measured = document.querySelector('#mips').textContent;
                const rate = parseFloat(measured.split(': ')[1]);
                return measured.includes('× real time') && Math.abs(rate / {target} - 1) < .2;
            }})()""")
            line = page.locator("#mips").text_content()
            assert f"{clock:.1f} MHz" in line, line
            print(model, "target", value, line, flush=True)
            if target != 1:
                page.screenshot(path=dest / f"{model}-speed-{target}.png")

    def select(model):
        count = len(fetched)
        with page.expect_event("load"):
            page.select_option("#model", model)
        page.wait_for_url(url + "#" + model)
        page.wait_for_selector(f'#model option[value="{model}"]:checked', state="attached")
        ready()
        assert all(f"/models/{model}-" in path for path in fetched[count:])

    try:
        for model in models:
            plus = model == "300splus"
            page.goto((lite / (model + ".html")).resolve().as_uri())
            ready()
            digit = enter("3=")[:96]
            entered = enter("11+12=" if plus else "21+13=")
            assert any(digit) and entered[:96] != digit
            first = save(model, "lite")
            count = len(fetched)
            page.goto(url + ("#300S+" if plus else "#300S"))
            ready()
            assert page.url == url + "#" + model
            assert page.title() == NAMES[model] + " — Modern Emulators"
            assert page.locator("#model").input_value() == model
            selected = page.locator('optgroup[label="Scientific"] option:checked').inner_text()
            assert selected == NAMES[model] + " Scientific Calculator"
            assert len(fetched) > count and all(f"/models/{model}-" in path for path in fetched[count:])
            assert page.evaluate("""() => SITE_MODELS.every(m =>
                m.size > 0 && document.querySelector('#model option[value="'+m.id+'"]'))""")
            restore(first)
            assert glass() == entered
            page.reload()
            assert glass() == entered
            print(model, "Lite to site and reload passed", flush=True)

            # All remaining actions on the open calculator must work offline.
            context.set_offline(True)
            page.click("#keys-button")
            until(page, "document.querySelectorAll('#key-list tr').length > 0")
            rows = page.locator("#key-list tr").evaluate_all("""rows => rows
                .filter(row => row.querySelectorAll("canvas").length === 1)
                .map(row => row.cells[0].textContent)""")
            assert len(rows) == 50 and {"F8", "Tab", "`", "S", "C", "T", "L", "N"} <= set(rows), rows
            page.screenshot(path=dest / (model + "-keys.png"))
            page.click("#keys-button")
            page.click("#reset-button")
            page.click("#restart")
            ready()
            page.evaluate("Object.defineProperty(navigator, 'clipboard', {value: undefined})")
            page.evaluate("lite.press(30); lite.press(0)")

            def paste_in_field(text):
                page.click("#paste")
                field = page.locator("#paste-text")
                field.fill(text)
                field.press("Control+a")
                field.press("Control+x")
                assert not field.input_value()
                field.press("Control+v")
                until(page, "document.getElementById('paste-text').value !== ''")
                assert field.input_value() == text

            until(page, "!lite.unsaved()")
            before = glass()[:96]
            paste_in_field("1+2=")
            page.click("aside[data-panel=paste] .panel-title button")
            assert glass()[:96] == before and page.evaluate("!lite.unsaved()")
            paste_in_field("-1+4=")
            page.click("#paste-type")
            until(page, "!lite.unsaved() && document.querySelector('#paste').getAttribute('aria-pressed') === 'false'")
            assert glass()[:96] == digit
            for button, label in ((None, "portrait"), ("rotate", "wide"), ("compact-button", "wide-compact")):
                if button:
                    page.click("#" + button)
                    page.wait_for_timeout(400)
                assert clearance(page) and glass()[:96] == digit
                assert label != "wide-compact" or square(page, plus)
                assert page.evaluate("document.querySelector('#stage').offsetWidth > document.querySelector('#stage').offsetHeight") == (label != "portrait")
                page.screenshot(path=dest / (model + "-" + label + ".png"))
            page.click("#help-link")
            page.click("#about-link")
            until(page, "document.querySelectorAll('#about details').length >= 3")
            page.evaluate("document.querySelectorAll('#about details').forEach(d => d.open = true)")
            until(page, "Array.from(document.querySelectorAll('#about details')).every(d => d.querySelector('code')?.textContent)")
            about = page.locator("#about-model").text_content()
            for text in ("SIL OPEN FONT LICENSE", "EPS6800", "GNU GENERAL PUBLIC LICENSE", "HEWLETT-PACKARD"):
                assert text in about.upper(), text
            page.keyboard.press("Escape")
            answers[model] = enter("8*7=" if plus else "4*5=")
            assert answers[model] != entered
            files[model] = save(model, "site")
            speeds(model)
            page.uncheck("#grid")
            page.screenshot(path=dest / (model + "-settings.png"))
            until(page, "!lite.unsaved()")
            print(model, "offline layouts, Paste, licenses and save passed", flush=True)
            context.set_offline(False)
            page.reload()
            assert glass() == answers[model] and not page.is_checked("#grid")
            page.goto((lite / (model + ".html")).resolve().as_uri())
            ready()
            restore(files[model])
            assert glass() == answers[model]
            print(model, "site to Lite passed", flush=True)
        if len(models) == 2:
            page.goto(url + "#" + models[0])
            ready()
            assert answers[models[0]] != answers[models[1]]
            for model, other in (models[::-1], models):
                select(model)
                assert glass() == answers[model]
                page.click("#settings-link")
                page.set_input_files("#state-file", files[other])
                until(page, "document.querySelector('#settings-status').textContent.includes('not a saved state')")
                assert glass() == answers[model]
                page.click("#settings-link")
            print("Chooser round trip and both foreign file refusals passed", flush=True)
        assert not errors, errors
    except Exception:
        page.screenshot(path=dest / "failure.png")
        print(page.url, errors, page.locator("#status").text_content(), flush=True)
        raise
    finally:
        context.close()


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("engines", nargs="*", default=["chromium", "firefox"])
    parser.add_argument("--models", default="300s,300splus")
    parser.add_argument("--lite", type=Path, default=ROOT / "build")
    parser.add_argument("--shots", type=Path)
    args = parser.parse_args()
    names = args.models.split(",")
    with site(*names) as url, tempfile.TemporaryDirectory() as work, sync_playwright() as p:
        for engine in args.engines:
            folder = (args.shots or Path(work)) / engine
            folder.mkdir(parents=True, exist_ok=True)
            with getattr(p, engine).launch() as browser:
                exercise(browser, url, names, args.lite, folder)
            print(engine, "site checks passed")
