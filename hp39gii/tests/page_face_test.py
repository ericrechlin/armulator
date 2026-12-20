#!/usr/bin/env python3
"""The faceplate, without any firmware (Chromium and Firefox, a desktop and a phone window): every key code of
data/keys.tsv has one button, the middle of every key is that key's to click, a held key is repainted pressed and
repainted back, the screen's dots are square and clear of the annunciator row, the annunciators are invisible
until lit on request (faint only with the page's option), and the page raises no error.
usage: page_face_test.py PAGE.HTML"""
import sys, os
from playwright.sync_api import sync_playwright
page_html = sys.argv[1]; ok = True
with open(os.path.join(os.path.dirname(__file__), "..", "data", "keys.tsv"), encoding="utf-8") as f:
    codes = sorted(int(l.split("\t")[0]) for l in f if l.strip() and not l.startswith("#"))
CHECK = """(codes) => {
  const bad = [];
  for (const c of codes) {
    const all = document.querySelectorAll('#keys [data-code="' + c + '"]');
    if (all.length !== 1) { bad.push(c + ': ' + all.length + ' buttons'); continue; }
    const el = all[0]; el.scrollIntoView({block: 'center'});
    const r = el.getBoundingClientRect();
    const at = {9: [.5, .16], 15: [.5, .84], 14: [.16, .5], 10: [.84, .5]}[c] || [.5, .5];
    if (document.elementFromPoint(r.x + r.width * at[0], r.y + r.height * at[1]) !== el) bad.push(c + ': covered');
  }
  return bad;
}"""
SCREEN = """() => {
  const box = (e) => e.getBoundingClientRect(), s = box(document.getElementById('screen'));
  if (Math.abs(s.width / 256 - s.height / 127) > .01 * s.width / 256) return 'dots not square: ' + s.width + 'x' + s.height;
  const all = [...document.querySelectorAll('#ann g')];
  if (all.length !== 10) return 'annunciators: ' + all.length;
  if (all.some((g) => box(g).bottom > s.top)) return 'an annunciator overlaps the dots';
  const shown = (o) => all.filter((g) => getComputedStyle(g).opacity === o).map((g) => g.dataset.ann).join();
  const lit = () => shown('1');
  if (shown('0').split(',').length !== 10) return 'unlit ones visible at the start';
  setAnnunciators(1 | 16 | 64); const some = lit(), rest = shown('0'); setAnnunciators(0);
  if (some !== '0,4,6' || rest !== '1,2,3,5,7,8,9' || lit() !== '') return 'lit: ' + some + ', invisible: ' + rest;
  // the option that is off: unlit ones faint, lit ones still dark
  const ann = document.getElementById('ann');
  ann.classList.add('faint'); setAnnunciators(1);
  const faint = all.filter((g) => { const o = +getComputedStyle(g).opacity; return o > 0 && o < .2; }).length, on = lit();
  setAnnunciators(0); ann.classList.remove('faint');
  if (faint !== 9 || on !== '0') return 'faint option: ' + faint + ' faint, lit ' + on;
  return '';
}"""
PIXELS = """() => { const f = document.getElementById('face'), d = f.getContext('2d').getImageData(0, 0, f.width, f.height).data;
  let h = 0; for (let i = 0; i < d.length; i += 4) h = (h * 31 + d[i]) | 0; return h; }"""
with sync_playwright() as p:
    for name in ("chromium", "firefox"):
        br = getattr(p, name).launch()
        for size in ((1280, 1000), (390, 844)):
            pg = br.new_page(viewport={"width": size[0], "height": size[1]}); errs = []
            pg.on("pageerror", lambda e: errs.append(str(e)))
            pg.on("console", lambda m: errs.append(m.text[:200]) if m.type == "error" else None)
            pg.goto("file://" + os.path.abspath(page_html))
            pg.evaluate("document.getElementById('calc').classList.remove('hide')")
            pg.wait_for_selector("#calc[data-ready]", timeout=15000)
            bad = pg.evaluate(CHECK, codes)
            still = pg.evaluate(PIXELS); unchanged = []
            for c in codes:
                sel = '#keys [data-code="%d"]' % c
                pg.dispatch_event(sel, "pointerdown"); pg.wait_for_timeout(20)
                down = pg.evaluate(PIXELS)
                pg.dispatch_event(sel, "pointerup"); pg.wait_for_timeout(20)
                if down == still or pg.evaluate(PIXELS) != still: unchanged.append(c)
            screen = pg.evaluate(SCREEN)
            if screen: bad.append(screen)
            print(name, "%dx%d" % size, len(codes), "keys | hit:", bad or "ok", "| pressed art:", unchanged or "ok", "| errors:", errs)
            if bad or unchanged or errs: ok = False
            pg.close()
        br.close()
sys.exit(0 if ok else 1)
