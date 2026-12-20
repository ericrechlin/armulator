#!/usr/bin/env python3
"""A file that is not a firmware gets a message and no page error; the loader text is shown first (Chromium and Firefox).
usage: page_loader_test.py PAGE.HTML"""
import sys, os, tempfile
from playwright.sync_api import sync_playwright
page_html = sys.argv[1]; ok = True
junk = tempfile.NamedTemporaryFile(suffix=".sb", delete=False); junk.write(b"this is not a firmware file" * 100); junk.close()
with sync_playwright() as p:
    for name in ("chromium", "firefox"):
        br = getattr(p, name).launch(); pg = br.new_page(); errs = []
        pg.on("pageerror", lambda e: errs.append(str(e)))
        pg.goto("file://" + os.path.abspath(page_html))
        intro = pg.inner_text("#intro")
        pg.set_input_files("#file", junk.name); pg.wait_for_timeout(1500)
        msg = pg.inner_text("#msg"); shown = pg.is_visible("#loader") and not pg.is_visible("#calc")
        print(name, "intro mentions firmware.sb:", "firmware.sb" in intro, "| message:", repr(msg), "| still on the loader:", shown, "| errors:", errs)
        if "firmware.sb" not in intro or "not a firmware" not in msg or not shown or errs: ok = False
        br.close()
os.unlink(junk.name); sys.exit(0 if ok else 1)
