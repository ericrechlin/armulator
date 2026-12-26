#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-2.0-or-later
"""Check both edge columns on the visible LCD in the built pages.

    python3 lite/tests/lcd_test.py --models 17b [--site] [chromium] [firefox]

With --folder use an unpacked site or Lite package in place of build/site
or build. The files are served unmodified. Only the browser running this
test gets the instrumentation, when the calculator unpacks its scripts.
"""
import argparse
import base64
import html
import json
import subprocess
import sys
import tempfile
from pathlib import Path

from playwright.sync_api import sync_playwright

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[1]
sys.path.insert(0, str(ROOT / "site/tests"))
from served import mark, serve  # noqa: E402

RESOLVER = """
#include "bridge.c"
EMSCRIPTEN_KEEPALIVE int only_box(int w, int h) {
    np_face_layout_free(&layout);
    return np_face_resolve(face, w, h, &layout);
}
"""

# Skip the key and case artwork while measuring the LCD at hundreds of Fit
# sizes. The package still supplies the face, layout and the entire LCD path.
INSTALL = """(() => {
    const append = Element.prototype.append;
    Element.prototype.append = function (...nodes) {
        for (const s of nodes) {
            if (s.tagName !== "SCRIPT" || !s.textContent.includes("const model = createModel(host);")) continue;
            const begin = "if (!faces._pf_resolve(width, height))", end = "let d = box(2, 0);";
            const hooks = 'globalThis[model.hooksName ?? "lite"] = {';
            for (const token of [begin, end, hooks])
                if (!s.textContent.includes(token)) throw Error("cannot find " + token);
            s.textContent = s.textContent
                .replace(begin, "let d; if (globalThis.probeBox) d = probeBox(width, height); else {" + begin)
                .replace(end, "d = box(2, 0); }")
                .replace(hooks, () => "globalThis.edgeSample = await (" + %s + ")();" + hooks);
        }
        return append.apply(this, nodes);
    };
})()"""


def instrumentation():
    with tempfile.TemporaryDirectory() as tmp:
        source = Path(tmp) / "display.c"
        source.write_text(RESOLVER)
        subprocess.run(["emcc", "-Oz", "-DNP_FACE_EMBED", "-DNDEBUG", "-ffp-contract=off", "-Ilite/face",
                        source, "lite/face/face.c", "lite/face/face_raster.c", "-o", source.with_suffix(".js"), "--no-entry",
                        "-sMODULARIZE=1", "-sEXPORT_NAME=QuickFace", "-sENVIRONMENT=web", "-sFORCE_FILESYSTEM=1",
                        "-sINCOMING_MODULE_JS_API=wasmBinary", "-sALLOW_MEMORY_GROWTH=1",
                        "-sEXPORTED_RUNTIME_METHODS=FS,ccall,UTF8ToString,HEAPU8,HEAP32", "-lm"], cwd=ROOT, check=True)
        wasm = base64.b64encode(source.with_suffix(".wasm").read_bytes()).decode()
        return (source.with_suffix(".js").read_text() +
                ";globalThis.resolveOnly = QuickFace({wasmBinary:Uint8Array.from(atob('" + wasm + "'), c => c.charCodeAt(0))});" +
                INSTALL % json.dumps((HERE / "lcd_edges.js").read_text()))


# Resize a same-origin frame synchronously. Force the site's resize handler
# before measuring, including for the numeric zoom options.
SWEEP = """async sizes => {
    const frame = document.querySelector("iframe"), w = frame.contentWindow;
    const zoom = frame.contentDocument.getElementById("zoom"), states = new Map(), failures = [];
    let count = 0, held = 0;
    for (const option of [...zoom.options]) {
        zoom.value = option.value;
        zoom.dispatchEvent(new w.Event("change", { bubbles: true }));
        for (const [x, y] of sizes) {
            frame.width = x;
            frame.height = y;
            void frame.offsetHeight;
            w.dispatchEvent(new w.Event("resize"));
            if (w.innerWidth !== x || w.innerHeight !== y) throw Error("wrong viewport " + [x, y]);
            const [key, result] = w.edgeSample();
            if (!result) { held++; continue; }
            states.set(key, result);
            if (result.missing) failures.push([option.value, x, y, key, result]);
            if (++count % 50 === 0) await new Promise(done => setTimeout(done, 0));
        }
    }
    frame.width = 900;
    frame.height = 950;
    zoom.value = "smart";
    zoom.dispatchEvent(new w.Event("change", { bubbles: true }));
    return {count, held, failures, renders: [...states.keys()]};
}"""
SIZES = ([(900, 950), (390, 844), (844, 390), (1280, 800)] +
         [(x, 950) for x in range(320, 1401, 10)] + [(900, y) for y in range(350, 1501, 10)])


def run(browser, url, site, dpr, init, name):
    context = browser.new_context(viewport={"width": 900, "height": 950}, device_scale_factor=dpr)
    context.add_init_script(script=init)
    page = context.new_page()
    errors = []
    page.on("pageerror", lambda error: errors.append(str(error)))
    # Load the child as part of the document. With a dynamically appended
    # frame Firefox can still report just the parent when append returns.
    outer = ('<!doctype html><style>body{margin:0}iframe{border:none}</style>'
             f'<iframe width="900" height="950" src="{html.escape(url)}"></iframe>')
    page.route("**/lcd-test-frame", lambda route: route.fulfill(content_type="text/html", body=outer))
    page.goto(url.split("#")[0].rsplit("/", 1)[0] + "/lcd-test-frame")
    frame = page.locator("iframe").element_handle().content_frame()
    assert frame and frame.parent_frame == page.main_frame, (url, errors)
    frame.wait_for_function("""() => document.querySelector("#stage[data-running]") &&
        (globalThis.primeLite ?? globalThis.lite)?.booting() === false""", timeout=90000)
    assert frame.evaluate("devicePixelRatio") == dpr
    assert frame.evaluate("!!globalThis.edgeSample"), errors
    total, held, renders, bad = 0, 0, set(), 0
    for orientation in (["portrait", "landscape"] if site else ["portrait"]):
        if orientation == "landscape":
            frame.evaluate("document.getElementById('rotate').click()")
            page.wait_for_timeout(250)
        if site:
            assert frame.evaluate("document.getElementById('stage').dataset.orientation") == orientation
        for compact in ([False, True] if orientation == "portrait" else [True, False]):
            button = frame.locator("#compact-button")
            if (button.get_attribute("aria-pressed") == "true") != compact:
                button.evaluate("b => b.click()")
                page.wait_for_timeout(250)
            assert (button.get_attribute("aria-pressed") == "true") == compact
            for panel in (False, True):
                if panel:
                    frame.evaluate("document.getElementById('settings-link').click()")
                    page.wait_for_timeout(280)
                assert frame.evaluate("document.getElementById('settings').open") == panel
                sample = page.evaluate(SWEEP, SIZES)
                total += sample["count"]
                held += sample["held"]
                renders.update(sample["renders"])
                failures = sample["failures"]
                if failures:
                    bad += len(failures)
                    print(f"{name} DPR {dpr} {orientation} {compact=} {panel=} {len(failures)} failed", failures[:2])
                if panel:
                    frame.evaluate("document.getElementById('settings').close()")
    assert not errors, errors
    context.close()
    assert renders
    print(f"{name} DPR {dpr}, {total} measured, {len(renders)} distinct renders, {held} beyond the renderer's limit, {bad} failures", flush=True)
    return bad


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("browsers", nargs="*", default=["chromium", "firefox"])
    parser.add_argument("--models", default="17b")
    parser.add_argument("--site", action="store_true")
    parser.add_argument("--folder", type=Path)
    args = parser.parse_args()
    folder = args.folder or ROOT / ("build/site" if args.site else "build")
    init = instrumentation()
    server = serve(folder)
    base = f"http://127.0.0.1:{server.server_port}/"
    failed = 0
    try:
        with sync_playwright() as playwright:
            for name in args.browsers:
                with getattr(playwright, name).launch() as browser:
                    for model in args.models.split(","):
                        path = mark(model) if args.site else {"10bii": "10biiplus", "17b": "17biiplus"}.get(model, model) + ".html"
                        for dpr in (1, 1.25, 1.5, 2):
                            failed += run(browser, base + path, args.site, dpr, init, f"{name} {model}")
    finally:
        server.shutdown()
    if failed:
        raise SystemExit(f"{failed} views lost at least one dot")


if __name__ == "__main__":
    main()
