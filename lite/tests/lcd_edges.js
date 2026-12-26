// SPDX-License-Identifier: GPL-2.0-or-later
// Run in the calculator's closure by lcd_test.py, in the browser under test.
async () => {
  const seen = new Map();
  // Resolve a face without painting all the key artwork for every 10-pixel
  // step. Check this shortcut against the page's own renderer for every
  // Smart size and for ordinary Fit at the initial size.
  const engine = await globalThis.resolveOnly;
  engine.FS.mkdir("/faces");
  for (const name of Object.keys(payload.files))
    if (name.startsWith("faces/")) engine.FS.writeFile("/" + name, faces.FS.readFile("/" + name));
  let lastFace;
  const compact = () => $("compact-button").getAttribute("aria-pressed") === "true";
  function displayBox(w, h) {
    if (model.face !== lastFace) {
      if (!engine.ccall("pf_load", "number", ["string"], ["/faces/" + model.face + ".face"])) throw Error(model.face);
      lastFace = model.face;
    }
    engine._pf_set_compact(compact() ? 1 : 0);
    if (!engine._only_box(w, h)) throw Error("cannot resolve " + [w, h]);
    const i = engine._pf_box(2, 0) >> 2;
    const [x, y, width, height] = engine.HEAP32.subarray(i, i + 4);
    return { x, y, w: width, h: height };
  }

  function lightEdges() {
    const draw = host.dots, boxes = [];
    if (!model.redraw) {
      // No host.dots on Prime, 39gII or 10bII+. Pass two lit columns through
      // the bitmap path. This checks the scaler, not the source of the bitmap.
      sourcePaint.save();
      sourcePaint.resetTransform();
      sourcePaint.fillStyle = "black";
      sourcePaint.fillRect(0, 0, SCREEN_W, SCREEN_H);
      sourcePaint.fillStyle = "#ff00ff";
      for (const x of [0, SCREEN_W - 1]) sourcePaint.fillRect(x, 0, 1, SCREEN_H);
      sourcePaint.restore();
      drawScreen();
      for (let y = 0; y < lcd.height; y++)
        for (const x of [0, lcd.width - 1]) boxes.push([x, y, x + 1, y + 1]);
      return boxes;
    }
    // Mark both ends of every row of every block (28 blocks on the 35s).
    // Use the model's geometry and the real dot painter. Record its rectangles
    // before the canvas clips them, including the current transform.
    host.dots = (c, spec) => {
      const rect = c.fillRect, before = boxes.length;
      c.save();
      c.fillStyle = "#ff00ff";
      c.fillRect = (x, y, w, h) => {
        const t = c.getTransform();
        boxes.push([x * t.a + t.e, y * t.d + t.f, (x + w) * t.a + t.e, (y + h) * t.d + t.f]);
        rect.call(c, x, y, w, h);
      };
      try {
        draw(c, spec, column => column === 0 || column === spec.columns - 1);
        if (boxes.length - before !== 2 * spec.rows) throw Error("edge column missing");
      } finally {
        c.fillRect = rect;
        c.restore();
      }
    };
    try {
      if (!direct) model.redraw(sourcePaint);
      drawScreen();
    } finally {
      host.dots = draw;
    }
    if (!boxes.length) throw Error("no dots");
    if (!direct) for (const b of boxes) {
      b[0] *= lcd.width / SCREEN_W;
      b[2] *= lcd.width / SCREEN_W;
      b[1] *= lcd.height / SCREEN_H;
      b[3] *= lcd.height / SCREEN_H;
    }
    return boxes;
  }

  function measure() {
    const boxes = lightEdges(), w = lcd.width, h = lcd.height;
    const pixels = lcdPaint.getImageData(0, 0, w, h).data;
    const rect = lcd.getBoundingClientRect();
    if (!rect.width || !rect.height) throw Error("no glass");
    // The models with rounded glass use four equal radii, in px or %.
    const [a, b = a] = getComputedStyle(lcd).borderTopLeftRadius.split(" ");
    const radius = (s, n, actual) => parseFloat(s) * n / (s.endsWith("%") ? 100 : actual);
    const rx = radius(a, w, rect.width), ry = radius(b, h, rect.height);
    function outside(x, y) {
      if (x < -.001 || x > w + .001 || y < -.001 || y > h + .001) return true;
      if (!rx || !ry) return false;
      const dx = Math.max(0, 1 - Math.min(x, w - x) / rx);
      const dy = Math.max(0, 1 - Math.min(y, h - y) / ry);
      return dx * dx + dy * dy > 1.0001;
    }
    function ink(l, t, r, b) {
      for (let y = Math.max(0, Math.floor(t)); y < Math.min(h, b); y++)
        for (let x = Math.max(0, Math.floor(l)); x < Math.min(w, r); x++) {
          const i = (y * w + x) * 4;
          if (Math.min(pixels[i], pixels[i + 2]) - pixels[i + 1] > 4) return true;
        }
      return false;
    }
    const missing = boxes.filter(([l, t, r, b]) => l >= r || t >= b ||
      outside(l, t) || outside(l, b) || outside(r, t) || outside(r, b) || !ink(l, t, r, b));
    return { w, h, dots: boxes.length, missing: missing.length, first: missing[0] };
  }

  return () => {
    layout();
    clearTimeout(renderTimer);
    const w = Math.round(parseFloat(stage.style.width) * devicePixelRatio);
    const h = Math.round(parseFloat(stage.style.height) * devicePixelRatio);
    // Only reuse the exact same face and stage in device pixels. In particular
    // the 39gII area scaler depends on both dimensions even outside Smart.
    const key = [model.face, design, compact(), whole, w, h].join("/");
    // Outside the face renderer's size range it keeps the last image. That
    // image is not a fresh measurement at this size.
    if (Math.min(w, h) < 64 || Math.max(w, h) > 8192) return [key, null];
    if (!seen.has(key)) {
      if (whole || (innerWidth === 900 && innerHeight === 950 && zoom.value === "fit")) {
        render();
        if (JSON.stringify(box(2, 0)) !== JSON.stringify(displayBox(w, h)) || face.width !== w || face.height !== h)
          throw Error("different face geometry " + key);
      } else {
        globalThis.probeBox = displayBox;
        try { render(); } finally { delete globalThis.probeBox; }
      }
      seen.set(key, measure());
    }
    return [key, seen.get(key)];
  };
}
