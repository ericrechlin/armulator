#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-2.0-or-later
"""Check Keyboard labels: no label touches another or leaves its key.

    python3 page/test_labels.py [chromium] [firefox] [--shots DIR] [--site]

A label that would be under 7 px is left out, and the Keyboard labels button says
so, with one note. Measured on the page at phone and large window sizes, light and dark; with --site
on the web site in build/site/, in landscape, which the page does not have. The four arrows of the cursor pad are one round
button: each label must be on its own side of it.
"""
import argparse
import asyncio
import contextlib
import sys
import tempfile
from pathlib import Path

from playwright.async_api import async_playwright

sys.dont_write_bytecode = True
sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "site/tests"))
from served import mark, site  # noqa: E402
from test import FAILURES, PAGE, check  # noqa: E402
from test_lastcalc import Calc, attach, first_run  # noqa: E402

SIZES = [(320, 640), (390, 844), (844, 390), (900, 950), (1280, 800), (1920, 1080)]
EVERY = 71   # labels on all the keys together
PAD = {2: "up", 12: "down", 7: "left", 8: "right"}

MEASURE = """(() => {
  const face = document.getElementById('face').getBoundingClientRect(), c = document.getElementById('face');
  const box = r => [r.left, r.top, r.right, r.bottom];
  const keys = primeLite.keys().map(k => ({ code: k.code, box: [face.left + k.x * face.width / c.width,
    face.top + k.y * face.height / c.height, face.left + (k.x + k.w) * face.width / c.width,
    face.top + (k.y + k.h) * face.height / c.height] }));
  const legends = [...document.querySelectorAll('.mapped-key .key-legend')].map(e => ({
    code: +e.parentElement.dataset.key, text: e.textContent, box: box(e.getBoundingClientRect()),
    font: parseFloat(getComputedStyle(e).fontSize) }));
  return { keys, legends, portrait: c.height > c.width };
})()"""


def problems(found):
    legends, keys = found["legends"], {k["code"]: k["box"] for k in found["keys"]}
    pad = [keys[code] for code in PAD]
    pad = [min(b[0] for b in pad), min(b[1] for b in pad), max(b[2] for b in pad), max(b[3] for b in pad)]
    out = []
    for i, a in enumerate(legends):
        for b in legends[i + 1:]:
            x = min(a["box"][2], b["box"][2]) - max(a["box"][0], b["box"][0])
            y = min(a["box"][3], b["box"][3]) - max(a["box"][1], b["box"][1])
            if x >= -.25 and y >= -.25:
                out.append(f"{a['text']} touches {b['text']}")
        key = pad if a["code"] in PAD else keys[a["code"]]
        if a["box"][0] < key[0] - .5 or a["box"][1] < key[1] - .5 or a["box"][2] > key[2] + .5 or a["box"][3] > key[3] + .5:
            out.append(f"{a['text']} leaves its key")
    middle = ((pad[0] + pad[2]) / 2, (pad[1] + pad[3]) / 2)
    for a in legends:
        if a["code"] in PAD:
            x, y = (a["box"][0] + a["box"][2]) / 2, (a["box"][1] + a["box"][3]) / 2
            side = PAD[a["code"]]
            if not {"up": y < middle[1] - 1, "down": y > middle[1] + 1, "left": x < middle[0] - 1, "right": x > middle[0] + 1}[side]:
                out.append(f"{a['text']} is not on the {side} side of the pad")
    return out


async def session(playwright, name, shots, address=None):
    print(f"== {name}{', the web site' if address else ''}", flush=True)
    turned = bool(address)
    with tempfile.TemporaryDirectory() as work:
        file = Path(work) / "prime.html"
        file.write_bytes(PAGE.read_bytes())
        calc = Calc(name, shots)
        calc.context = await getattr(playwright, name).launch_persistent_context(
            str(Path(work) / "profile"), viewport={"width": 900, "height": 950}, offline=not address)
        await attach(calc, address or file)
        await first_run(calc)
        await calc.page.set_viewport_size({"width": 1920, "height": 1080})
        if turned:
            await calc.page.locator("#rotate").click()
        await calc.js("document.getElementById('keyboard').click()")   # the web site has it in a panel
        await asyncio.sleep(1)
        most = len((await calc.js(MEASURE))["legends"])
        check(f"a large window shows all {EVERY} labels", most == EVERY, str(most))

        # The note about small labels: once, not at every change of size.
        await calc.page.set_viewport_size({"width": 320, "height": 400})
        await asyncio.sleep(1)
        check("a small calculator: the note says labels are left out", "too small" in await calc.message(), await calc.message())
        await asyncio.sleep(6)
        await calc.page.set_viewport_size({"width": 330, "height": 400})
        await asyncio.sleep(1)
        check("and says it only once", "too small" not in await calc.message(), await calc.message())
        for scheme, width, height in [(s, w, h) for s in ("light", "dark") for w, h in SIZES]:
                await calc.page.emulate_media(color_scheme=scheme)
                await calc.page.set_viewport_size({"width": width, "height": height})
                await asyncio.sleep(1)
                found = await calc.js(MEASURE)
                shape = "portrait" if found["portrait"] else "landscape"
                wrong = problems(found)
                arrows = {a["text"] for a in found["legends"] if a["code"] in PAD}
                count = len(found["legends"])
                smallest = min((a["font"] for a in found["legends"]), default=None)
                title = await calc.page.locator("#keyboard").get_attribute("title")
                label = f"{width}x{height} {shape} {scheme}: {count} labels"
                check(f"{label}, none touches another or leaves its key", not wrong, "; ".join(wrong[:5]))
                check(f"{label}, none under 7 px", smallest is None or smallest >= 6.95, f"smallest {smallest}")
                check(f"{label}, the pad has all four sides or none", not arrows or {"PgUp", "PgDn", "Home", "End"} <= arrows, str(arrows))
                check(f"{label}, the button says so if some are left out", ("too small" in title) == (count < EVERY), title)
                most = max(most, count)
                if shots:
                    await calc.page.screenshot(path=str(shots / f"labels-{name}-{width}x{height}-{shape}-{scheme}.png"))
        check("no page errors", not calc.errors, "; ".join(calc.errors[:3]))
        await calc.context.close()


async def main():
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("browsers", nargs="*", default=["chromium", "firefox"])
    parser.add_argument("--shots", type=Path)
    parser.add_argument("--site", action="store_true", help="in landscape, on the web site in build/site")
    arguments = parser.parse_args()
    if arguments.shots:
        arguments.shots.mkdir(parents=True, exist_ok=True)
    with site("prime") if arguments.site else contextlib.nullcontext() as address:
        async with async_playwright() as playwright:
            for name in arguments.browsers:
                await session(playwright, name, arguments.shots, address and address + mark("prime"))
    if FAILURES:
        print(f"{len(FAILURES)} failed")
        sys.exit(1)
    print("all passed")


if __name__ == "__main__":
    asyncio.run(main())
