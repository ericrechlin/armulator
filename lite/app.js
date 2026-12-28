// SPDX-License-Identifier: GPL-2.0-or-later
// The page every model shares: faceplate, screen, input and saved calculator.
// The model (its model.js) supplies the machine; see createModel there.
(async () => {
  "use strict";
  // The tab owns the machine, its lock and its saves. Move only the live
  // body. Window listeners and drawing follow it, one window at a time.
  const body = document.body, bindings = [];
  let surface = window, lifetime = new AbortController();
  const $ = id => body.ownerDocument.getElementById(id);
  function onView(start) {
    bindings.push(start);
    start(surface, lifetime.signal);
  }
  function moveView(next) {
    releaseAll();
    fingers.clear();
    lifetime.abort();
    surface = next;
    lifetime = new AbortController();
    for (const start of bindings) start(surface, lifetime.signal);
    layout();
    if (!body.querySelector("dialog[open]")) face.focus({ preventScroll: true });
  }
  function offerFloating() {
    if (window !== top || !window.documentPictureInPicture?.requestWindow) return;
    // The site manages its own panels. A Lite page can have one beside the face.
    if (body.querySelector(":scope > #memory-panel")) {
      let previous;
      onView(win => {
        const current = body.querySelector(':is(#memory-button, #program-button)[aria-pressed="true"]');
        body.classList.toggle("floating", win !== window);
        if (win !== window) {
          previous = current;
          current?.click();
        } else if (previous !== current) (previous || current)?.click();
      });
      body.addEventListener("keydown", event => {
        if (surface === window || event.key !== "Escape" || $("memory-panel").hidden || body.querySelector("dialog[open]")) return;
        event.preventDefault();
        event.stopPropagation();
        $("memory-close").click();
      }, true);
    }
    const button = $("on-top");
    button.hidden = button.disabled = false;
    button.onclick = async () => {
      if (button.disabled) return;
      button.disabled = true;
      const parked = document.createElement("body"), back = document.createElement("button");
      back.textContent = "Return calculator to this tab";
      parked.style.cssText = "display:grid;grid-template:auto auto/auto;place-content:center;gap:.75rem;text-align:center";
      parked.append(back, "Closing this tab also closes the calculator.");
      let child;
      function restore() {
        button.hidden = button.disabled = false;
        if (!parked.isConnected) return;
        // Moving a dialog drops its modal state. Keep edits and pending
        // questions without sending a close event or choosing an answer.
        const dialogs = [...body.querySelectorAll("dialog[open]")];
        parked.replaceWith(body);
        for (const dialog of dialogs) {
          dialog.removeAttribute("open");
          dialog.showModal();
        }
        moveView(window);
      }
      try {
        const ratio = face.width / face.height;
        const width = Math.max(360, Math.min(560, Math.round(600 * ratio)));
        const height = Math.min(610, Math.round(width / ratio)) + ($("model") ? 86 : 48);
        child = await window.documentPictureInPicture.requestWindow({ width, height });
        const dest = child.document;
        dest.title = document.title;
        for (const attr of document.documentElement.attributes)
          dest.documentElement.setAttribute(attr.name, attr.value);
        for (const style of document.head.querySelectorAll("style")) dest.head.append(style.cloneNode(true));
        child.addEventListener("pagehide", restore, { once: true });
        back.onclick = () => child.close();
        button.hidden = true;
        body.replaceWith(parked);
        dest.body.replaceWith(body);
        moveView(child);
      } catch (error) {
        child?.removeEventListener("pagehide", restore);
        restore();
        child?.close();
        notice("Cannot open On top. " + error.message, true);
      }
    };
  }
  const payload = JSON.parse($("payload").textContent);
  const stage = $("stage"), face = $("face"), lcd = $("lcd"), labels = $("labels");
  const area = $("stage-area"), toolbar = $("toolbar"), settings = $("settings");
  const facePaint = face.getContext("2d"), lcdPaint = lcd.getContext("2d");
  const screenSource = document.createElement("canvas");
  const sourcePaint = screenSource.getContext("2d");
  // What the model may use of the page.
  const host = {
    $, payload, onView, layout, view: () => surface, screen: { canvas: screenSource, paint: sourcePaint },
    calc: () => calc, booting: () => booting || stage.inert, isOff: () => isOff(), readOnly: () => readOnly,
  };
  const model = createModel(host);
  const SCREEN_W = model.screen[0], SCREEN_H = model.screen[1];
  screenSource.width = SCREEN_W;
  screenSource.height = SCREEN_H;
  const namespace = `${model.namespace}:${location.pathname}`;

  // ------------------------------------------------------------ preferences

  // Where they are kept, and which counts when two tabs or two places disagree: kept.js.
  const preference = (key, fallback) => kept.read(`${namespace}:${key}`) ?? fallback;
  const remember = (key, value) => kept.write(`${namespace}:${key}`, value);

  let noticeTimer = 0;
  function notice(message, keep = false) {
    clearTimeout(noticeTimer);
    const toast = $("status");
    toast.textContent = message;
    toast.toggleAttribute("data-keep", keep);
    placeNotice();
    $("status-live").textContent = message;
    if (message && !keep) noticeTimer = setTimeout(() => notice(""), 5000);
  }
  /**
   * "The calculator is off. Press On" stands at the bottom left, as every message. Where it would lie over that very key
   * (a phone), it stands in the middle of the dark display instead; a wide one reaches past the sides of the calculator.
   * Should it touch a key or a legend there, it takes two lines.
   */
  function placeNotice() {
    const box = $("status");
    Object.assign(box.style, { transform: "", maxWidth: "" });
    if (!box.hasAttribute("data-off") || !box.textContent) return;
    const at = face.getBoundingClientRect(), glass = lcd.getBoundingClientRect();
    const x = at.width / face.width, y = at.height / face.height;
    /** Whether the box lies over the key; `legend`: or over what is printed above it, below the display. */
    const touches = (key, legend) => {
      const own = box.getBoundingClientRect(), top = at.top + key.y * y, bottom = top + key.h * y;
      const above = !legend ? top : Math.max(top - .9 * key.h * y, top >= glass.bottom ? glass.bottom : 0);
      return own.left < at.left + (key.x + key.w) * x && own.right > at.left + key.x * x && own.top < bottom && own.bottom > above;
    };
    if (!keys.some(key => key.code === ON_KEY && touches(key))) return;
    const center = () => {
      box.style.transform = "";
      const { left, top, width, height } = box.getBoundingClientRect();
      const inside = (start, size, room) => Math.max(0, Math.min(start, room - size));
      box.style.transform = `translate(${inside(glass.left + (glass.width - width) / 2, width, surface.innerWidth) - left}px, ${
        inside(glass.top + (glass.height - height) / 2, height, surface.innerHeight) - top}px)`;
    };
    center();
    if (!keys.some(key => touches(key, true))) return;
    box.style.maxWidth = `${.62 * box.getBoundingClientRect().width}px`;
    center();
  }
  body.addEventListener("scroll", placeNotice, { capture: true, passive: true });
  $("status").onclick = () => { if (model.driving?.()) model.stopDriving(); else notice(""); };

  // ------------------------------------------------------------ assets

  function packed(path) {
    const source = payload.files[path];
    if (!source) throw new Error(`File unavailable in this calculator: ${path}`);
    if (Uint8Array.fromBase64) return Uint8Array.fromBase64(source);
    const binary = atob(source);
    const data = new Uint8Array(binary.length);
    for (let i = 0; i < data.length; i++) data[i] = binary.charCodeAt(i);
    return data;
  }
  const inflate = async data => new Uint8Array(await new Response(
    new Blob([data]).stream().pipeThrough(new DecompressionStream("gzip"))).arrayBuffer());
  const asset = path => inflate(packed(path));

  host.asset = asset;
  host.preference = preference;
  host.store = (mode, action) => store(mode, action);
  // What a screen with nothing on it looks like.
  const blank = () => model.blank?.() ?? "#000";
  /** The blank glass: the model's own way if it has one (a shadow that lies on the glass whether or not it is lit), else a flat color. */
  function clearScreen(paint = sourcePaint) {
    cleared = true;
    if (paint === sourcePaint) host.screen.touch(0, 0, SCREEN_W, SCREEN_H);
    if (model.clear) { model.clear(paint); return; }
    paint.fillStyle = blank();
    paint.fillRect(0, 0, SCREEN_W, SCREEN_H);
  }
  /** A model that knows it says which part of the screen its paint can have changed, before it is drawn; without that it is all of it. */
  let touched = null;
  host.screen.touch = (x, y, w, h) => {
    const right = Math.min(SCREEN_W, Math.max(Math.ceil(x + w), touched ? touched.x + touched.w : 0));
    const bottom = Math.min(SCREEN_H, Math.max(Math.ceil(y + h), touched ? touched.y + touched.h : 0));
    x = Math.max(0, Math.min(Math.floor(x), touched?.x ?? SCREEN_W));
    y = Math.max(0, Math.min(Math.floor(y), touched?.y ?? SCREEN_H));
    touched = { x, y, w: right - x, h: bottom - y };
  };
  let cleared = true;   // the glass shows nothing: clearScreen drew it last, not the model

  /**
   * Draw the lit dots of a dot matrix. Its first dot is at (x, y), `pitch` is from dot to dot and
   * `size` one dot, across and down; what is left between two dots is the grid. Without the grid,
   * dots that touch are one shape, with no seam. On the window's canvas use a uniform whole
   * pitch wherever the resulting block fits.
   */
  host.dots = (c, { x, y, columns, rows, pitch, size, grid }, lit) => {
    const whole = c === lcdPaint;
    if (grid && !whole) {
      for (let row = 0; row < rows; row++) for (let column = 0; column < columns; column++)
        if (lit(column, row)) c.fillRect(x + column * pitch[0], y + row * pitch[1], ...size);
      return;
    }
    const at = c.getTransform();
    const edges = (from, count, step, limit) => {
      if (whole) {
        const even = Math.max(1, Math.round(step)), first = Math.round(from + count * (step - even) / 2);
        if (first >= 0 && first + count * even <= limit) return i => first + i * even;
      }
      // Smart may make only the other axis integral. Rounding the pitch up across
      // a long row can push both ends off the glass. Round each boundary instead.
      return i => Math.round(from + i * step);
    };
    const left = edges(x * at.a + at.e, columns, pitch[0] * at.a, c.canvas.width);
    const top = edges(y * at.d + at.f, rows, pitch[1] * at.d, c.canvas.height);
    const share = grid ? [size[0] / pitch[0], size[1] / pitch[1]] : [1, 1];
    c.save();
    c.resetTransform();
    for (let row = 0; row < rows; row++) for (let column = 0; column < columns; column++)
      if (lit(column, row)) c.fillRect(left(column), top(row),
        (left(column + 1) - left(column)) * share[0], (top(row + 1) - top(row)) * share[1]);
    c.restore();
  };

  // ------------------------------------------------------------ theme, header

  const themes = ["auto", "light", "dark"];
  function applyTheme(choice) {
    for (const root of new Set([document.documentElement, body.ownerDocument.documentElement])) {
      if (choice === "auto") delete root.dataset.theme;
      else root.dataset.theme = choice;
    }
    const label = "Theme: " + choice[0].toUpperCase() + choice.slice(1);
    $("theme").setAttribute("aria-label", label);
    $("theme").title = label;
  }
  // Kept here too: a browser that stores nothing still goes round all three.
  let theme = preference("theme", "auto");
  applyTheme(theme);
  $("theme").onclick = () => {
    theme = themes[(themes.indexOf(theme) + 1) % themes.length];
    remember("theme", theme);
    applyTheme(theme);
  };
  function collapseHeader(collapsed) {
    toolbar.hidden = collapsed;
    $("expand-header").hidden = !collapsed;
    remember("hide-header", collapsed ? "1" : "0");
    layout();
  }
  $("expand-header").hidden = !toolbar.hidden;
  Object.assign($("expand-header").style, { left: "0px", top: "0px" });
  $("collapse-header").onclick = () => collapseHeader(true);
  $("expand-header").onclick = () => collapseHeader(false);
  $("about-link").onclick = () => { releaseAll(); $("about").showModal(); };
  $("settings-link").onclick = () => { releaseAll(); settings.showModal(); };
  // Closing a dialog would otherwise leave the focus on its toolbar button,
  // where the next Enter opens it again instead of reaching the calculator.
  // The close event can arrive while Reset still has the keypad disabled.
  // Retry only if the user has left focus where the dialog returned it.
  let pendingFocus = null;
  for (const dialog of [settings, $("about"), $("resetdlg")])
    dialog?.addEventListener("close", () => {
      if (body.querySelector("dialog[open]")) return;
      if (stage.inert) {
        pendingFocus = dialog === settings ? $("settings-link") : dialog === $("resetdlg") ? $("reset-button") : $("about-link");
      } else face.focus({ preventScroll: true });
    });
  body.addEventListener("focusin", () => { pendingFocus = null; });
  function enableKeypad() {
    if (!stage.inert) return;
    stage.inert = false;
    // If the dialog closed before the keypad was disabled, disabling it
    // removed focus from the face itself. No control has it in that case.
    const doc = body.ownerDocument, active = doc.activeElement;
    if ((active === body || active === doc.documentElement || active === pendingFocus) && !body.querySelector("dialog[open]"))
      face.focus({ preventScroll: true });
    pendingFocus = null;
  }
  // After a mouse click on the toolbar, typing goes to the calculator again. Not after one on a
  // list: taking the focus would shut it at once. The key handler takes what is typed there.
  toolbar.addEventListener("click", event => {
    if (event.detail && !event.target.closest("select") && !body.querySelector("dialog[open]"))
      face.focus({ preventScroll: true });
  });

  // ------------------------------------------------------------ faceplate

  const faces = await FaceEngine({ wasmBinary: await asset("face.wasm") });
  faces.FS.mkdir("/faces");
  for (const path of Object.keys(payload.files))
    if (path.startsWith("faces/")) faces.FS.writeFile(`/${path}`, await asset(path));

  let design = null, keys = [], full = null, hasCompact = false;
  let glass = { x: 0, y: 0, w: SCREEN_W, h: SCREEN_H };
  let renderTimer = 0;
  // A face whose screen is not a whole number of dots says where it really is, on a
  // "# screen x y w h" line: [x, y, w, h] as fractions of the engine's display box.
  let trueScreen = null;
  let screenUnit = 0;   // how much of the face, in its own units, one unit of the screen takes

  function measureScreen(name) {
    const text = new TextDecoder().decode(faces.FS.readFile(`/faces/${name}.face`));
    const numbers = pattern => text.match(pattern)?.[1].split(" ").map(Number);
    const screen = numbers(/^# screen (.*)$/m), box = numbers(/^display (\S+ \S+ \S+ \S+)/m);
    const [, , width, height] = screen ?? box ?? [0, 0, 0, 0];
    screenUnit = Math.min(width / SCREEN_W, height / SCREEN_H);
    trueScreen = null;
    if (!screen || !box) return;
    const [x, y, w, h] = screen, [bx, by, bw, bh] = box;
    trueScreen = [(x - bx) / bw, (y - by) / bh, w / bw, h / bh];
  }

  function loadFace() {
    const name = model.face;
    if (!faces.ccall("pf_load", "number", ["string"], [`/faces/${name}.face`]))
      throw new Error(`The faceplate did not load: ${faces.UTF8ToString(faces._pf_error())}`);
    measureScreen(name);
    hasCompact = !!faces._pf_has_compact();
    $("compact-button").hidden = !hasCompact;
    const compact = hasCompact && preference("compact", "0") === "1";
    faces._pf_set_compact(compact ? 1 : 0);
    $("compact-button").setAttribute("aria-pressed", String(compact));
    design = [faces._pf_design_width(), faces._pf_design_height()];
    full = null;
  }

  const box = (which, i) => {
    const at = faces._pf_box(which, i) >> 2;
    const [x, y, w, h] = faces.HEAP32.subarray(at, at + 4);
    return { x, y, w, h };
  };
  const rgba = (pointer, w, h) =>
    new ImageData(new Uint8ClampedArray(faces.HEAPU8.buffer, pointer, w * h * 4).slice(), w, h);

  // Fit fills the room there is. Fit (Smart) takes the largest size in it at which the dots of the
  // screen are whole pixels of the window, across or down. The website also offers fixed scales.
  const zoom = $("zoom"), firstZoom = model.zoom ?? "fit";
  zoom.value = preference("zoom", firstZoom);
  if (!zoom.value) zoom.value = firstZoom;
  zoom.addEventListener("change", () => { remember("zoom", zoom.value); layout(); });
  let whole = false;   // the size now is one of Fit (Smart)'s

  /** The scale of Fit (Smart), or 0 where it is Fit's: a screen without dots, or a dot smaller than a pixel. */
  function smartScale(fit) {
    const pixels = (model.dots ?? []).map(pitch => pitch * screenUnit * (surface.devicePixelRatio || 1));
    if (!pixels.length || Math.min(...pixels) * fit < 1 - 1e-6) return 0;
    return Math.max(...pixels.map(pixel => Math.floor(pixel * fit + 1e-6) / pixel));
  }

  /** Size the stage to the window now; paint the face at that size shortly. */
  function layout() {
    if (!design) return;
    const space = area.getBoundingClientRect();
    const inset = Math.min(surface.innerWidth, surface.innerHeight) * .007;
    // The page around this one can give the calculator another shape: this many times as tall for its width.
    const tall = design[1] * (Number(stage.dataset.stretch) || 1);
    // A fixed zoom keeps the face at its chosen size even if its margin has to shrink.
    const fit = Number(zoom.value) || Math.max(0, Math.min((space.width - 2 * inset) / design[0],
      (space.height - 2 * inset) / tall));
    const smart = zoom.value === "smart" ? smartScale(fit) : 0, scale = smart || fit;
    const ratio = surface.devicePixelRatio || 1;
    whole = smart > 0;
    // A dot matrix averaged to the device resolution needs both edges on
    // pixel boundaries too. Otherwise the browser can duplicate or drop a
    // row or column even though the backing canvas has the right size.
    const align = whole || (model.areaScaled && !!model.redraw);
    const side = length => align ? Math.round(length * scale * ratio) / ratio : length * scale;
    Object.assign(stage.style, { width: `${side(design[0])}px`, height: `${side(tall)}px`, left: "", top: "" });
    if (align) {
      const at = stage.getBoundingClientRect(), off = start => (Math.round(start * ratio) - start * ratio) / ratio;
      Object.assign(stage.style, { left: `${off(at.left)}px`, top: `${off(at.top)}px` });
    }
    clearTimeout(renderTimer);
    if (full) renderTimer = setTimeout(render, 120);
    else render();
    placeNotice();
  }

  /** The tab's icon, drawn from the face: its top, with the screen, as a square (all of a wide face). */
  function setIcon() {
    for (const size of [16, 32, 64]) {
      const art = document.createElement("canvas"), c = art.getContext("2d");
      art.width = art.height = size;
      c.imageSmoothingQuality = "high";
      const high = Math.min(face.height, face.width), tall = size * high / face.width;
      const at = size / face.width, top = (size - tall) / 2;
      c.drawImage(face, 0, 0, face.width, high, 0, top, size, tall);
      // The screen is a canvas of its own, still blank at load: its blank color, or a pale one, is the lit glass.
      c.fillStyle = model.blank?.() ?? "#cfd8e3";
      c.fillRect(glass.x * at, top + glass.y * at, glass.w * at, glass.h * at);
      const link = document.head.appendChild(document.createElement("link"));
      Object.assign(link, { rel: "icon", type: "image/png", sizes: `${size}x${size}`, href: art.toDataURL() });
    }
    document.querySelector("link[rel=icon]:not([sizes])")?.remove();
  }

  function render() {
    clearTimeout(renderTimer);
    const ratio = surface.devicePixelRatio || 1;
    const width = Math.round(parseFloat(stage.style.width) * ratio);
    const height = Math.round(parseFloat(stage.style.height) * ratio);
    if (!(width >= 64 && height >= 64 && width <= 8192 && height <= 8192)) return;
    if (!faces._pf_resolve(width, height)) throw new Error("The faceplate could not be drawn.");
    face.width = width;
    face.height = height;
    full = rgba(faces._pf_pixels(), width, height);
    facePaint.putImageData(full, 0, 0);
    keys = Array.from({ length: faces._pf_key_count() }, (_, i) =>
      ({ i, code: faces._pf_key_code(i), ...box(0, i), cover: box(1, i), tile: undefined }));
    // The screen keeps its shape inside the face's glass.
    let d = box(2, 0);
    if (trueScreen) {
      const [x, y, w, h] = trueScreen;
      d = { x: d.x + x * d.w, y: d.y + y * d.h, w: w * d.w, h: h * d.h };
    }
    const w = whole ? SCREEN_W * screenUnit * width / design[0] : Math.min(d.w, d.h * SCREEN_W / SCREEN_H);
    const h = w * SCREEN_H / SCREEN_W;
    glass = { x: Math.round(d.x + (d.w - w) / 2), y: Math.round(d.y + (d.h - h) / 2),
              w: Math.round(w), h: Math.round(h) };
    Object.assign(lcd.style, {
      left: `${100 * glass.x / width}%`, top: `${100 * glass.y / height}%`,
      width: `${100 * glass.w / width}%`, height: `${100 * glass.h / height}%`,
    });
    direct = whole && !!model.redraw;
    if (direct) scaler = null;
    // The area-averaged grid already contains the subpixel gaps. Even on
    // aligned edges, nearest-neighbour CSS can drop a row at half a CSS
    // pixel (for example 211 device pixels at a ratio of two).
    lcd.style.imageRendering = whole || (model.areaScaled && !model.redraw) ? "pixelated" : "";
    if (direct) {
      lcd.width = glass.w;
      lcd.height = glass.h;
    } else if (model.areaScaled) {
      // One canvas pixel for each of the window's, so the browser resamples nothing.
      lcd.width = glass.w;
      lcd.height = glass.h;
      if (scaler?.width !== glass.w || scaler.height !== glass.h) scaler = makeScaler(glass.w, glass.h);
    } else {
      // Whole multiples with hard edges, then a smooth reduction to the glass.
      const multiple = Math.max(1, Math.ceil(glass.w / SCREEN_W - .01));
      lcd.width = SCREEN_W * multiple;
      lcd.height = SCREEN_H * multiple;
    }
    model.placed?.(width, height, glass);
    placeNotice();
    if (!document.querySelector("link[rel=icon][sizes]")) setIcon();
    drawScreen(true);
    for (const code of pressed.keys()) drawKey(code, true);
    drawLabels();
    stage.setAttribute("data-ready", "");
  }

  // Area scaling: each pixel drawn is the average of the dots it covers, by how much
  // of each it covers. Dots stay even at any size; only their edges are blended.
  // Its tables and its pictures are kept for as long as the size stays the same.
  let scaler = null;

  /** For each of `to` pixels along one side of `from` dots, its entries: from at[i] up to at[i + 1], the dots and their shares. */
  function spans(from, to) {
    const at = new Int32Array(to + 1), dots = [], shares = [];
    for (let i = 0; i < to; i++) {
      const start = i * from / to, end = (i + 1) * from / to;
      for (let dot = Math.floor(start); dot < end - 1e-9; dot++) {
        dots.push(dot);
        shares.push((Math.min(end, dot + 1) - Math.max(start, dot)) * to / from);
      }
      at[i + 1] = dots.length;
    }
    return { at, dots: Int32Array.from(dots), shares: Float64Array.from(shares) };
  }

  function makeScaler(width, height) {
    return {
      width, height, columns: spans(SCREEN_W, width), rows: spans(SCREEN_H, height),
      seen: new Uint8ClampedArray(4 * SCREEN_W * SCREEN_H),   // the screen that `image` shows
      empty: true,                                            // it shows none yet
      changed: new Uint8Array(SCREEN_H),                      // its lines that are new
      wide: new Float32Array(SCREEN_H * width * 3),           // its lines, averaged across
      line: new Float32Array(width * 3), image: lcdPaint.createImageData(width, height),
    };
  }

  /** `all`: the canvas is blank, so everything goes on it; else only the part that changed. */
  function areaScale(all) {
    const { width, height, columns, rows, seen, changed, wide, line, image } = scaler, pixels = new Uint32Array(seen.buffer);
    const { x, y: above, w, h } = !scaler.empty && touched || { x: 0, y: 0, w: SCREEN_W, h: SCREEN_H };
    const now = new Uint32Array(sourcePaint.getImageData(x, above, w, h).data.buffer);
    // The lines that changed, and from which dot to which.
    let left = SCREEN_W, right = -1;
    changed.fill(0);
    for (let y = 0; y < h; y++) {
      const from = y * w, to = from + w, there = (above + y) * SCREEN_W + x - from;
      let at = from, end = to - 1;
      if (!scaler.empty) {
        while (at < to && now[at] === pixels[at + there]) at++;
        if (at === to) continue;
        while (now[end] === pixels[end + there]) end--;
      }
      changed[above + y] = 1;
      left = Math.min(left, x + at - from);
      right = Math.max(right, x + end - from);
      pixels.set(now.subarray(from, to), from + there);
    }
    scaler.empty = false;
    // The pixels across that take part in it: x0 up to x1.
    let x0 = 0, x1 = width;
    while (x0 < x1 && columns.dots[columns.at[x0 + 1] - 1] < left) x0++;
    while (x1 > x0 && columns.dots[columns.at[x1 - 1]] > right) x1--;
    const length = 3 * width, low = 3 * x0, high = 3 * x1, { fround } = Math;
    let top = height, bottom = 0;
    // Across first, one line of dots at a time, then down.
    if (x0 < x1) for (let y = 0; y < SCREEN_H; y++) {
      if (!changed[y]) continue;
      const from = y * SCREEN_W, to = from + SCREEN_W, put = y * length;
      // Most lines are the same as the one above.
      let same = y ? from : to + 1;
      while (same < to && pixels[same] === pixels[same - SCREEN_W]) same++;
      if (same === to) { wide.copyWithin(put + low, put - length + low, put - length + high); continue; }
      for (let x = x0, n = columns.at[x0], i = put + low; x < x1; x++) {
        let r = 0, g = 0, b = 0;
        for (const end = columns.at[x + 1]; n < end; n++) {
          const dot = 4 * (from + columns.dots[n]), share = columns.shares[n];
          r = fround(r + seen[dot] * share);
          g = fround(g + seen[dot + 1] * share);
          b = fround(b + seen[dot + 2] * share);
        }
        wide[i++] = r;
        wide[i++] = g;
        wide[i++] = b;
      }
    }
    const { data } = image;
    if (x0 < x1) for (let y = 0; y < height; y++) {
      const start = rows.at[y], end = rows.at[y + 1];
      let some = false;
      for (let n = start; n < end; n++) if (changed[rows.dots[n]]) some = true;
      if (!some) continue;
      if (y < top) top = y;
      bottom = y + 1;
      line.fill(0, low, high);
      for (let n = start; n < end; n++) {
        const share = rows.shares[n];
        for (let i = low, from = rows.dots[n] * length + low; i < high; i++, from++) line[i] += wide[from] * share;
      }
      for (let i = low, to = 4 * (y * width + x0); i < high; to += 4) {
        data[to] = line[i++] + .5 | 0;
        data[to + 1] = line[i++] + .5 | 0;
        data[to + 2] = line[i++] + .5 | 0;
        data[to + 3] = 255;
      }
    }
    if (all) lcdPaint.putImageData(image, 0, 0);
    else if (top < bottom) lcdPaint.putImageData(image, 0, 0, x0, top, x1 - x0, bottom - top);
  }

  let direct = false;   // the model draws straight in the window's pixels, not on the screen's own canvas first

  /** `fresh`: the canvas has just got its size, and with it lost its picture. */
  function drawScreen(fresh = false) {
    paintNow(fresh);
    touched = null;
    // What follows a blank glass is all new, whatever the model last drew.
    if (cleared) host.screen.touch(0, 0, SCREEN_W, SCREEN_H);
  }
  function paintNow(fresh) {
    if (direct) {
      lcdPaint.setTransform(lcd.width / SCREEN_W, 0, 0, lcd.height / SCREEN_H, 0, 0);
      if (cleared) clearScreen(lcdPaint);
      else model.redraw(lcdPaint);
      lcdPaint.resetTransform();
      return;
    }
    if (model.areaScaled) {
      if (scaler) areaScale(fresh);
      return;
    }
    lcdPaint.imageSmoothingEnabled = false;
    lcdPaint.drawImage(screenSource, 0, 0, lcd.width, lcd.height);
  }

  function drawKey(code, down) {
    const key = keys.find(k => k.code === code);
    if (!key || !full) return;
    // A model may draw a key itself (a cursor pad that leans, say).
    if (model.drawKey?.(key, down, facePaint, full)) return;
    const { x, y, w, h } = key.cover;
    if (!down) {
      facePaint.putImageData(full, 0, 0, x, y, w, h);
      for (const other of pressed.keys()) if (other !== code) drawKey(other, true);
      return;
    }
    if (key.tile === undefined) {
      const pointer = faces._pf_pressed(key.i);
      key.tile = pointer ? rgba(pointer, w, h) : null;
    }
    if (key.tile) facePaint.putImageData(key.tile, x, y);
    else {
      facePaint.fillStyle = "#0006";
      facePaint.fillRect(key.x, key.y, key.w, key.h);
    }
  }

  // The cursor pad is one round button: the four arrows' boxes each cover all of it,
  // so their labels would sit on each other. Each gets its own side of the button.
  function padArea(side) {
    const pad = keys.filter(key => Object.hasOwn(PAD_SIDES, key.code));
    const x = Math.min(...pad.map(key => key.x)), y = Math.min(...pad.map(key => key.y));
    const w = Math.max(...pad.map(key => key.x + key.w)) - x, h = Math.max(...pad.map(key => key.y + key.h)) - y;
    if (side === "up") return { x, y, w, h: h / 3 };
    if (side === "down") return { x, y: y + h * 2 / 3, w, h: h / 3 };
    return { x: side === "left" ? x : x + w / 2, y: y + h / 3, w: w / 2, h: h / 3 };
  }
  // In ems: each label, and the gap between two.
  const labelsWidth = list => list.reduce((sum, name) => sum + Math.max(1.5, name.length * .65 + .7), .3 * (list.length - 1));

  // A label below this size cannot be read: that key then goes without, and the
  // Keyboard labels button says so, with a note the first time.
  const SMALLEST_LABEL = 7;  // CSS pixels
  const LABELS_TITLE = $("keyboard").title;
  let toldTooSmall = false;
  function sayTooSmall(some) {
    const text = some ? "Some keys are too small here to show a readable label; a larger window shows more." : "";
    $("keyboard").title = text ? `${LABELS_TITLE} ${text}` : LABELS_TITLE;
    if (text && !toldTooSmall) { toldTooSmall = true; notice(text); }
  }

  function drawLabels() {
    if (labels.hidden || !full) return;
    const scale = face.getBoundingClientRect().width / face.width;  // CSS pixels for one of the picture's
    let tooSmall = false;
    const names = keyLabels();
    const ratio = surface.devicePixelRatio || 1;
    // One size for the four sides of the pad: the smallest that any of them needs.
    const padSize = Math.min(22 * ratio, ...keys.filter(key => Object.hasOwn(PAD_SIDES, key.code) && names.has(key.code))
      .map(key => { const area = padArea(PAD_SIDES[key.code]); return Math.min(.55 * area.h, .92 * area.w / labelsWidth(names.get(key.code))); }));
    // Two labels go side by side, or one above the other where that lets them be larger.
    const beside = key => Math.min(.5 * key.h, .95 * key.w / labelsWidth(names.get(key.code)), 22 * ratio);
    const above = key => names.get(key.code).length < 2 ? 0 :
      Math.min(.27 * key.h, .95 * key.w / Math.max(...names.get(key.code).map(name => labelsWidth([name]))), 22 * ratio);
    const sizeOf = key => Object.hasOwn(PAD_SIDES, key.code) ? padSize : Math.max(beside(key), above(key));
    const readable = key => sizeOf(key) * scale >= SMALLEST_LABEL || !(tooSmall = true);
    labels.replaceChildren(...keys.filter(key => names.has(key.code) && readable(key)).map(key => {
      const side = PAD_SIDES[key.code];
      const area = side ? padArea(side) : key;
      const mark = document.createElement("div");
      mark.className = "mapped-key";
      mark.dataset.key = key.code;
      if (side) mark.dataset.side = side;
      else if (above(key) > beside(key)) mark.dataset.stacked = "";
      Object.assign(mark.style, {
        left: `${100 * area.x / face.width}%`, top: `${100 * area.y / face.height}%`,
        width: `${100 * area.w / face.width}%`, height: `${100 * area.h / face.height}%`,
      });
      const pixel = facePaint.getImageData(key.x + Math.round(key.w * .2), key.y + Math.round(key.h * .3), 1, 1).data;
      mark.style.setProperty("--key-tint", `rgb(${pixel[0]} ${pixel[1]} ${pixel[2]} / 69%)`);
      const list = names.get(key.code);
      mark.style.setProperty("--label-size", `${100 * sizeOf(key) / area.w}cqw`);
      for (const name of list) {
        const legend = document.createElement("span");
        legend.className = "key-legend";
        legend.textContent = name;
        mark.append(legend);
      }
      return mark;
    }));
    sayTooSmall(tooSmall);
  }

  $("keyboard").onclick = () => {
    labels.hidden = !labels.hidden;
    $("keyboard").setAttribute("aria-pressed", String(!labels.hidden));
    if (labels.hidden) $("keyboard").title = LABELS_TITLE;
    drawLabels();
  };
  function setCompact(on) {
    releaseAll();
    remember("compact", on ? "1" : "0");
    loadFace();
    layout();
  }
  $("compact-button").onclick = () => setCompact($("compact-button").getAttribute("aria-pressed") !== "true");

  // ------------------------------------------------------------ copying the stack

  /** Puts `text` on the clipboard; false where the browser refuses. */
  async function copyText(text) {
    const { navigator, document } = surface;
    if (isSecureContext && navigator.clipboard?.writeText)
      try { await navigator.clipboard.writeText(text); return true; } catch { /* the copy command, then */ }
    // The one way for a page that came over plain http.
    let done = false;
    const give = event => { event.clipboardData.setData("text/plain", text); event.preventDefault(); done = true; };
    document.addEventListener("copy", give, true);
    try { document.execCommand("copy"); } catch { /* refused */ }
    document.removeEventListener("copy", give, true);
    return done;
  }

  /** What the panel of the stack and registers lists: [heading, [[name, value], ...]] for each part. */
  const listed = () => [...$("memory-body").querySelectorAll("table")].map(table => [
    table.previousElementSibling.textContent, [...table.rows].map(row => [...row.cells].map(cell => cell.textContent))]);

  if ($("memory-copy")) {
    const copy = async (what, text) => notice(!text ? "There is nothing to copy yet." :
      await copyText(text) ? `${what} copied to the clipboard.` : "The browser did not let this page copy.");
    // The number itself, to be pasted elsewhere: X, or the last result where the calculator is not in RPN mode.
    $("copy-stack").onclick = () => {
      const rows = listed().flatMap(([heading, rows]) => ["Stack", "State"].includes(heading) ? rows : []);
      const [name, value] = rows.find(([name]) => name === "X") ?? rows.find(([name]) => name === "Last result") ?? [];
      copy(name, value);
    };
    $("copy-memory").onclick = () => copy("Stack and registers", listed().map(([heading, rows]) =>
      [heading, ...rows.map(row => row.join(": "))].join("\n") + "\n").join("\n"));
  }

  // ------------------------------------------------------------ calculator

  let calc = null;
  let crashed = false, booting = false, lastDiskVersion = null;
  let inputAt = 0, unsaved = false, screenChanged = false, savedAt = performance.now();
  let untouched = false;   // a new calculator that nothing was done with yet: there is nothing to lose in it

  function install(next) {
    // A paste that is still typing was meant for the calculator that goes.
    if (model.driving?.()) model.stopDriving();
    model.cancel?.("The calculator was restarted.");
    releaseAll();
    calc = next;
    enableKeypad();   // Open State can replace the calculator during a slow reset
    crashed = false;
    armed = false;
    dark = false;
    $("status").removeAttribute("data-off");
    released = [];
    lastDiskVersion = model.version(calc);
    model.installed?.(calc);
  }

  /** Put the firmware's screen on the face. `force` after a restore. */
  function paintScreen(force = false) {
    if (dark || !model.paint(calc, force)) return false;
    cleared = false;
    drawScreen();
    return true;
  }

  // A calculator that is off has a dark screen, and only On, which turns it on
  // again, gets through.
  let dark = false, released = [];
  const isOff = () => !!calc && model.off(calc);
  function checkPower() {
    if (isOff() === dark) return;
    dark = !dark;
    $("status").toggleAttribute("data-off", dark);
    if (dark) {
      clearScreen();
      drawScreen();
    } else {
      // Keys let go while it was off.
      for (const code of released) calc.key(code, false);
      released = [];
      paintScreen(true);
    }
    model.powered?.(!dark);
  }

  /** From reset to the first screen as fast as the computer can. */
  function hurry() {
    const state = model.boot(calc);
    if (state.shown) { cleared = false; drawScreen(); }
    if (state.done) {
      booting = false;
      notice("");
    }
  }

  let frame;
  function animate() {
    frame = surface.requestAnimationFrame(animate);
    if (!calc) return;
    // A calculator can also stop outside a frame (a paste runs it itself): that is said here too.
    if (calc.alive) try {
      if (booting) hurry();
      else if (model.driving?.()) {
        // A paste runs the calculator itself; running it here too would only
        // change what it measures.
        checkPower();
        if (paintScreen()) screenChanged = true;
      } else {
        const ran = model.frame(calc);
        checkPower();
        if (ran && paintScreen()) screenChanged = true;
      }
    } catch (error) {
      calc.alive = false;
      console.error(error);
    }
    if (!calc.alive && !crashed) {
      crashed = true;
      notice(model.crashMessage ?? "The calculator stopped with an error. Use Reset calculator in Settings; your files are kept.", true);
    }
  }

  // ------------------------------------------------------------ saved state

  function database() {
    return new Promise((resolve, reject) => {
      const request = indexedDB.open(namespace, 1);
      request.onupgradeneeded = () => request.result.createObjectStore("state");
      request.onsuccess = () => resolve(request.result);
      request.onerror = () => reject(request.error);
    });
  }
  async function store(mode, action) {
    const db = await database();
    try {
      return await new Promise((resolve, reject) => {
        const transaction = db.transaction("state", mode);
        const request = action(transaction.objectStore("state"));
        transaction.oncomplete = () => resolve(request.result);
        transaction.onabort = () => reject(transaction.error);
      });
    } finally {
      db.close();
    }
  }

  // Set when saving must not happen: another tab owns this file's calculator,
  // or what is stored could not be read and must not be overwritten.
  let readOnly = "";
  // Over plain http from another computer the browser has no locks, and two tabs do not know of each other. Then each
  // save looks first: what is stored must be what this page opened or saved last (its time; null for nothing).
  let owned = false, storedAt = null;
  const CHANGED_ELSEWHERE = "The stored calculator was changed in another tab. What is done here is no longer saved. " +
    "Use Save State As in Settings to keep your work.";
  /** Also check the time for Factory reset (null), in the same transaction as the deletion. */
  async function updateStored(record) {
    let ours = true;
    await store("readwrite", s => {
      const write = () => record ? s.put(record, "current") : s.delete("current");
      if (owned) return write();
      const look = s.get("current");
      look.onsuccess = () => {
        ours = (look.result?.saved ?? null) === storedAt;
        if (ours) write();
      };
      return look;
    });
    if (ours) storedAt = record?.saved ?? null;
    else {
      readOnly = "tab";
      notice(CHANGED_ELSEWHERE, true);
      remind(CHANGED_ELSEWHERE);
    }
    return ours;
  }
  let saving = null, saveFailed = false, erasing = false;
  const timing = []; // milliseconds to snapshot and to store, and bytes stored, for the tests

  const frozen = () => !!model.sound && !!calc && !model.sound(calc);
  function save() {
    if (erasing || saving || readOnly || crashed || booting || !calc?.alive) return saving;
    // What is stored is better than a calculator that has frozen; the model tells the user.
    if (frozen()) return saving;
    unsaved = screenChanged = false;
    savedAt = performance.now();
    saving = (async () => {
      try {
        const began = performance.now();
        const record = await model.snapshot(calc, [...pressed.keys()]);
        const hashed = performance.now();
        if (!await updateStored(record)) { unsaved = true; return; }
        timing.push([Math.round(hashed - began), Math.round(performance.now() - hashed), model.size(record), Math.round(began)]);
        if (timing.length > 50) timing.shift();
        stage.dataset.saved = String(record.saved);
        if (saveFailed) notice("Saved.");
        saveFailed = false;
      } catch (error) {
        unsaved = true;
        saveFailed = true;
        notice(`The calculator could not be saved in this browser (${error.message}). ` +
          "Use Save State As in Settings before closing this page.", true);
      } finally {
        saving = null;
      }
    })();
    return saving;
  }

  function viewInterval(callback, ms) {
    onView((win, signal) => {
      const timer = win.setInterval(callback, ms);
      signal.addEventListener("abort", () => win.clearInterval(timer));
    });
  }
  viewInterval(() => {
    if (!calc?.alive || booting) return;
    model.tick?.(calc);
    const version = model.version(calc);
    if (version !== lastDiskVersion) { lastDiskVersion = version; unsaved = true; }
    const now = performance.now();
    if (pressed.size || finger !== null) return;
    // After a save the browser refused, the next try is half a minute later.
    if (saveFailed) { if (now - savedAt > 30000) save(); return; }
    // Soon after the last input, and now and then while a program draws.
    if ((unsaved && now - inputAt > 1500) || (screenChanged && inputAt && now - savedAt > 20000)) save();
  }, 250);
  const changed = () => { unsaved = true; untouched = false; inputAt = performance.now(); };

  // Save as soon as the firmware has finished with what was typed: about 300 ms after
  // the last key, when it is waiting again. A program that keeps it busy is saved by
  // the slower rules above.
  viewInterval(() => {
    if (!calc?.alive || booting) return;
    const waiting = model.waiting?.(calc);
    if (!unsaved || saving || saveFailed || pressed.size || finger !== null) return;
    if (performance.now() - inputAt > 300 && waiting) save();
  }, 100);
  function visibilityChanged() {
    if (body.ownerDocument.hidden) {
      releaseAll();
      if (unsaved || screenChanged && inputAt) save();
    } else if (calc) model.tick?.(calc);
  }
  addEventListener("pagehide", () => { if (unsaved || screenChanged && inputAt) save(); });
  addEventListener("beforeunload", event => {
    // Ask only while something typed is not yet stored, and can be.
    if (!readOnly && !crashed && !frozen() && (unsaved && inputAt || saving)) {
      agreement = null;   // Stay must not authorize a later change of firmware.
      save();
      event.preventDefault();
      event.returnValue = "";
    }
  });

  // ------------------------------------------------------------ keys

  const pressed = new Map(); // calculator key -> what holds it down
  const locked = new Set();  // keys held down with the right mouse button
  let armed = false;         // Shift was the last key: the next one is shifted

  function send(code, down) {
    if (!calc || stage.inert) return;
    if (isOff() && !(code === ON_KEY && down) && !model.keysWhileOff) {
      if (!down) released.push(code);
      return;
    }
    calc.key(code, down);
    if (down) {
      if (code === SHIFT_KEY) armed = !armed;
      else if (code !== ALPHA_KEY) armed = false;
    }
    changed();
  }

  function press(code, source) {
    let holders = pressed.get(code);
    // Held already by something else that was pressed, such as the key of the letter typed before:
    // let go and pressed again, or this press would be lost.
    if (holders?.size && !holders.has(source) && source !== "held" && !holders.has("held")) {
      if (!lifted.delete(code)) send(code, false);
      send(code, true);
    } else if (!holders) {
      pressed.set(code, holders = new Set());
      send(code, true);
      drawKey(code, true);
    }
    holders.add(source);
  }

  function release(code, source) {
    const holders = pressed.get(code);
    if (!holders?.delete(source) || holders.size) return;
    pressed.delete(code);
    if (!lifted.delete(code)) send(code, false);
    // Long enough to be seen even for a tap.
    setTimeout(() => { if (!pressed.has(code)) drawKey(code, false); }, 70);
  }

  function tap(code) {
    if (pressed.has(code)) {
      if ([ON_KEY, SHIFT_KEY, ALPHA_KEY].includes(code) || pressed.get(code).has("held")) return;
      if (!lifted.has(code)) { send(code, false); lifted.add(code); }
    }
    send(code, true);
    send(code, false);
    drawKey(code, true);
    setTimeout(() => { if (!pressed.has(code)) drawKey(code, false); }, 90);
  }

  const typed = new Map(); // physical key -> calculator key
  const repeating = new Map(); // physical key -> how it repeats, for those that do

  // The calculator starts repeating a held key itself after about half a second, which
  // is when the computer's repeat usually starts too. A key that repeats is let go on
  // the calculator just before that, so only the computer's repeat acts.
  const LIFT_AFTER = 350;
  const lifted = new Set(); // calculator keys still held here but let go on the calculator

  function lift(code) {
    if (!lifted.has(code) && pressed.get(code)?.size === 1) {
      send(code, false);
      lifted.add(code);
    }
  }

  /**
   * A key held on the computer repeats as the computer repeats it, each time as a new
   * press of the calculator key. A repeat that comes before the calculator has taken
   * the one before is dropped, not queued: nothing goes on after release.
   */
  function repeatKey(entry) {
    const { code, modifier, was } = entry;
    if (model.driving?.() || !calc?.alive || isOff() || !pressed.has(code)) return;
    if (!model.mayRepeat(calc, was)) return;
    lift(code);
    if (modifier !== undefined) {
      send(modifier, true);
      send(modifier, false);
    }
    lifted.delete(code);
    send(code, true);
    clearTimeout(entry.timer);
    entry.timer = setTimeout(() => lift(code), LIFT_AFTER);
  }

  function stopRepeating(key) {
    clearTimeout(repeating.get(key)?.timer);
    repeating.delete(key);
  }

  function releaseAll() {
    locked.clear();
    typed.clear();
    for (const key of [...repeating.keys()]) stopRepeating(key);
    pointers.clear();
    for (const id of [...waiting.keys()]) forget(id);
    for (const [code, holders] of [...pressed])
      for (const source of [...holders]) release(code, source);
    endTouch();
  }

  const pointers = new Map(); // pointer -> calculator key

  // The fingers of a pinch, or of a scroll on a zoomed page, must not type. So a finger
  // presses a moment after it lands: longer than the second finger of a pinch takes to
  // follow, and longer still with two down. If the browser takes it for a gesture in
  // that time, nothing was pressed, nor if it moves off while the page is zoomed or
  // another finger is down. A finger lifted sooner is a tap and presses then.
  const ONE_FINGER_WAIT = 180, MORE_FINGERS_WAIT = 300;
  const waiting = new Map(); // touch pointer -> { press, timer }
  const scale = () => surface.visualViewport?.scale ?? 1;
  const zoomed = () => scale() > 1.01;
  // A zoom that has changed since a finger landed is a pinch. The browser does not
  // always cancel the fingers for it, and the page stays under them as it zooms.
  const zoomedSince = entry => Math.abs(scale() / entry.scale - 1) > .005;
  function viewportChanged() {
    body.ownerDocument.documentElement.classList.toggle("zoomed", zoomed());
    for (const entry of [...waiting.values()]) if (zoomedSince(entry)) forget(entry.id);
  }
  // Every finger on the page, also one that is not on the calculator: a second one
  // anywhere makes it a two-finger gesture.
  const fingers = new Set();
  body.addEventListener("pointerdown", event => {
    if (event.pointerType !== "touch") return;
    fingers.add(event.pointerId);
    if (fingers.size < 2) return;
    for (const entry of waiting.values()) { entry.several = true; wait(entry, MORE_FINGERS_WAIT); }
  }, true);
  for (const type of ["pointerup", "pointercancel"])
    body.addEventListener(type, event => { if (event.isPrimary) fingers.clear(); else fingers.delete(event.pointerId); });
  // A finger's moves, and the browser taking it for a gesture, arrive with the frames,
  // which a busy page is late with; a timer is not. So when the time is up, two more
  // frames let in what happened meanwhile.
  const wait = (entry, ms) => {
    const turn = entry.turn = (entry.turn || 0) + 1;
    const still = () => waiting.get(entry.id) === entry && entry.turn === turn;
    clearTimeout(entry.timer);
    entry.timer = setTimeout(() => surface.requestAnimationFrame(() => surface.requestAnimationFrame(() => {
      if (still()) pressNow(entry.id);
    })), ms);
  };
  function soon(event, press) {
    if (event.pointerType !== "touch") { press(); return; }
    const id = event.pointerId, several = fingers.size > 1;
    const entry = { id, press, several, x: event.screenX, y: event.screenY, scale: scale() };
    waiting.set(id, entry);
    wait(entry, several ? MORE_FINGERS_WAIT : ONE_FINGER_WAIT);
  }
  function pressNow(id) {
    if (!waiting.has(id)) return;
    // The ones that landed before this one first: taps that overlap keep their order.
    for (const [other, entry] of [...waiting]) {
      forget(other);
      if (!zoomedSince(entry)) entry.press();
      if (other === id) return;
    }
  }
  /** A finger that is still waiting has moved: a gesture, if zoomed or not alone. */
  function moving(event) {
    const entry = waiting.get(event.pointerId);
    // On the screen: in the page, a finger that zooms it hardly moves.
    if (!entry || Math.hypot(event.screenX - entry.x, event.screenY - entry.y) <= 10) return;
    if (zoomed() || entry.several) forget(entry.id);
  }
  /** The finger turned out to be a gesture. True if it had not pressed yet. */
  function forget(id) {
    clearTimeout(waiting.get(id)?.timer);
    return waiting.delete(id);
  }

  function keyAt(event) {
    const bounds = face.getBoundingClientRect();
    const x = (event.clientX - bounds.left) * face.width / bounds.width;
    const y = (event.clientY - bounds.top) * face.height / bounds.height;
    let best = null, distance = Infinity;
    for (const key of keys) {
      if (x < key.x || y < key.y || x >= key.x + key.w || y >= key.y + key.h) continue;
      const d = Math.hypot((x - key.x - key.w / 2) / key.w, (y - key.y - key.h / 2) / key.h);
      if (d < distance) { best = key; distance = d; }
    }
    return best;
  }

  // A key held down with the mouse, for the combinations that need two keys at once (such as the
  // self-test of the 30b): a click with the right button holds it, another lets it go.
  function unlock(code) {
    if (locked.delete(code)) release(code, "held");
  }
  face.addEventListener("pointerdown", event => {
    if (event.button !== 0 && event.button !== 2) return;
    event.preventDefault();
    face.focus({ preventScroll: true });
    const key = keyAt(event);
    if (key) pointAt(face, event, key.code);
  });
  /** A mouse button or a finger went down on `element`, where it means this key. */
  function pointAt(element, event, code) {
    if (event.button === 2) {
      if (locked.has(code)) unlock(code);
      else if (!isOff() || code === ON_KEY || model.keysWhileOff) { locked.add(code); press(code, "held"); }
      return;
    }
    element.setPointerCapture(event.pointerId);
    pointers.set(event.pointerId, code);
    soon(event, () => {
      press(code, `pointer ${event.pointerId}`);
      unlock(code);
      if (event.pointerType === "touch") {
        try { navigator.vibrate?.(8); } catch { /* vibration is optional */ }
      }
    });
  }
  face.addEventListener("pointermove", event => { moving(event); face.style.cursor = keyAt(event) ? "pointer" : ""; });
  // The menu labels on the glass, for the models that say where they are: each is its key below the glass.
  const labelAt = event => {
    if (!calc?.alive || booting) return undefined;
    const bounds = lcd.getBoundingClientRect();
    return model.labelAt(calc, (event.clientX - bounds.left) / bounds.width * SCREEN_W, (event.clientY - bounds.top) / bounds.height * SCREEN_H);
  };
  if (model.labelAt) {
    lcd.addEventListener("pointerdown", event => {
      const code = labelAt(event);
      if (code === undefined || (event.button !== 0 && event.button !== 2)) return;
      event.preventDefault();
      face.focus({ preventScroll: true });
      pointAt(lcd, event, code);
    });
    lcd.addEventListener("pointermove", event => { moving(event); lcd.style.cursor = labelAt(event) === undefined ? "" : "pointer"; });
  }
  for (const element of model.labelAt ? [face, lcd] : [face]) for (const type of ["pointerup", "pointercancel", "lostpointercapture"])
    element.addEventListener(type, event => {
      const code = pointers.get(event.pointerId);
      if (code === undefined) return;
      if (event.type === "pointerup") pressNow(event.pointerId);
      else forget(event.pointerId);
      pointers.delete(event.pointerId);
      release(code, `pointer ${event.pointerId}`);
    });
  face.addEventListener("contextmenu", event => event.preventDefault());

  // A browser may also report :focus-visible on returning to a tab or window.
  function showTabFocus(face) {
    const body = document.body;
    let tab = false;
    const clear = () => { tab = false; face.classList.remove("tab-focus"); };
    body.addEventListener("keydown", e => {
      clear();
      tab = e.isTrusted && e.key === "Tab" && !e.altKey && !e.ctrlKey && !e.metaKey && e.target !== face;
    }, true);
    body.addEventListener("keyup", () => { tab = false; }, true);
    body.addEventListener("pointerdown", clear, true);
    body.addEventListener("focusin", e => {
      if (e.target === face) face.classList.toggle("tab-focus", tab);
      tab = false;
    }, true);
    face.addEventListener("blur", clear);
  }
  showTabFocus(face);

  // A button or a list outside the toolbar that the keyboard moved to is worked with the keyboard. After a click
  // on one, what is typed still goes to the calculator.
  let pointerLast = false, focusByKeys = false;
  body.addEventListener("pointerdown", () => { pointerLast = true; }, true);
  body.addEventListener("keydown", () => { pointerLast = false; }, true);
  body.addEventListener("focusin", () => { focusByKeys = !pointerLast; });

  body.addEventListener("keydown", event => {
    if (model.driving?.() && event.code === "Escape") { event.preventDefault(); model.stopDriving(); return; }
    if (body.querySelector("dialog[open]")) return;
    if (event.ctrlKey && event.shiftKey && event.code === "ArrowLeft") {
      event.preventDefault();
      releaseAll();
      // The first button of the toolbar that can be used; the arrow that hides the toolbar is not one of them.
      const first = () => [...$("toolbar").querySelectorAll(".toolbar-button")].find(e => !e.disabled && e.offsetParent);
      ($("toolbar").hidden ? $("expand-header") : first()).focus();
      return;
    }
    const altGraph = event.getModifierState("AltGraph");
    if (event.metaKey || (!altGraph && (event.ctrlKey || event.altKey))) return;
    // A list that was clicked still has the focus: what is typed now is the calculator's, not the list's.
    if (!focusByKeys && event.target.matches?.("select") && event.key !== "Tab") {
      event.preventDefault();
      face.focus({ preventScroll: true });
    } else if (event.target.closest?.("header, #expand-header")) return;
    if (event.code === "Tab" && event.shiftKey) return;
    const control = focusByKeys && event.target.closest?.("button, select, input, textarea, a[href], summary");
    if (control && (control.matches("select, input, textarea") || [" ", "Enter", "Tab"].includes(event.key))) return;
    // No calculator yet (it waits for its firmware): Tab goes on to the button that chooses the file.
    if (!calc || stage.inert) return;
    // A character the model types its own way, with whatever it needs first.
    if (model.types?.(event.key)) {
      event.preventDefault();
      if (!event.repeat && calc?.alive && !booting && !isOff()) model.typeChar(event.key);
      return;
    }
    const source = `key ${event.code}`;
    let code = Object.hasOwn(PC_CODES, event.code) ? PC_CODES[event.code] : undefined;
    const character = event.key.length === 1 ? event.key : "";
    let pair;
    if (code === undefined && Object.hasOwn(PC_NAVIGATION, event.code)) pair = PC_NAVIGATION[event.code];
    else if (code === undefined) {
      const lower = character.toLowerCase();
      if (Object.hasOwn(PC_CHARS, lower)) code = PC_CHARS[lower];
      else if (Object.hasOwn(PC_PAIRS, character)) pair = PC_PAIRS[character];
    }
    const remove = DELETE_IS_SHIFT_BACKSPACE &&
      (event.code === "Delete" || (event.code === "NumpadDecimal" && event.key === "Delete"));
    if (code === undefined && !pair && !remove) return;
    event.preventDefault();
    if (event.repeat) {
      if (repeating.has(event.code)) repeatKey(repeating.get(event.code));
      return;
    }
    const was = model.modifiers?.();
    let modifier;
    if (remove) {
      // [Shift][Backspace]; a Shift already pressed counts as that Shift.
      if (!armed) tap(SHIFT_KEY);
      code = BACKSPACE_KEY;
      modifier = SHIFT_KEY;
    } else if (pair) {
      modifier = pair[0];
      if (!(modifier === SHIFT_KEY && armed)) tap(modifier);
      code = pair[1];
    }
    if (typed.has(event.code)) return;
    typed.set(event.code, code);
    const repeats = !!model.repeats?.(code, !!character || remove);
    press(code, source);
    if (repeats)
      repeating.set(event.code, { code, modifier, was, timer: setTimeout(() => lift(code), LIFT_AFTER) });
  });
  body.addEventListener("keyup", event => {
    const code = typed.get(event.code);
    if (code === undefined) return;
    event.preventDefault();
    typed.delete(event.code);
    stopRepeating(event.code);
    release(code, `key ${event.code}`);
  });

  // ------------------------------------------------------------ touch screen

  let waitingMoves = [];
  let finger = null, at = [0, 0], touching = false;  // touching: the calculator was told
  function locate(event) {
    const bounds = lcd.getBoundingClientRect();
    const scale = (value, size, limit) => Math.max(0, Math.min(limit - 1, Math.floor(value / size * limit)));
    at = [scale(event.clientX - bounds.left, bounds.width, SCREEN_W),
          scale(event.clientY - bounds.top, bounds.height, SCREEN_H)];
    lcd.dataset.touch = at.join(",");
  }
  function endTouch() {
    endWheel();
    if (finger === null) return;
    finger = null;
    if (!touching) return;
    touching = false;
    calc?.touch(...at, 2);
    changed();
  }
  lcd.addEventListener("pointerdown", event => {
    if (!calc?.touch || isOff() || finger !== null || event.button !== 0) return;
    endWheel();
    event.preventDefault();
    face.focus({ preventScroll: true });
    finger = event.pointerId;
    lcd.setPointerCapture(finger);
    locate(event);
    const start = [...at], moves = waitingMoves = [];
    soon(event, () => {   // with the moves made while it waited, or a quick swipe would be lost
      touching = true;
      calc.touch(...start, 0);
      for (const to of moves) calc.touch(...to, 1);
      changed();
    });
  });
  lcd.addEventListener("pointermove", event => {
    if (event.pointerId !== finger) return;
    moving(event);
    if (!touching && !waiting.has(finger)) return;  // a gesture
    locate(event);
    if (!touching) { waitingMoves.push([...at]); return; }
    calc.touch(...at, 1);
    changed();
  });
  for (const type of ["pointerup", "pointercancel", "lostpointercapture"])
    lcd.addEventListener(type, event => {
      if (event.pointerId !== finger) return;
      if (event.type === "pointerup") pressNow(finger);
      else forget(finger);
      endTouch();
    });
  lcd.addEventListener("contextmenu", event => event.preventDefault());

  // ------------------------------------------------------------ wheel

  // The wheel over a touch screen scrolls what it shows, as HP's own emulator does:
  // a finger of its own drags the view along, so the firmware does the scrolling.
  const NOTCH = 24;                    // screen pixels for a notch of a wheel: about a row
  const SHORTEST = 10;                 // a shorter drag could be taken for a tap
  const STEP = 6, TICK = 30, HOLD = 4; // pixels a move, ms between, ticks still before lifting
  const TOP = 22, BOTTOM = 215;        // between the title bar and the soft keys
  let wheel = null;                    // { x, y, start, left, down, still, timer }

  function endWheel() {
    if (!wheel) return;
    clearInterval(wheel.timer);
    if (wheel.down) {
      calc?.touch?.(wheel.x, wheel.y, 2);
      changed();
    }
    wheel = null;
  }

  function turn() {
    if (!calc?.alive || isOff()) { endWheel(); return; }
    // Not before the calculator has taken the last event: events that reach it
    // together look like a tap.
    if (model.busy?.(calc)) return;
    if (wheel.still < 0) { wheel.still++; return; }  // between two strokes
    const far = Math.abs(wheel.left);
    if (!wheel.down) {
      // Small movements of a trackpad add up to a drag, or are forgotten.
      if (far < SHORTEST) { if (++wheel.still >= 3 * HOLD) endWheel(); return; }
      wheel.y = wheel.start;
      wheel.down = true;
      calc.touch(wheel.x, wheel.y, 0);
    } else if (far >= 1) {
      const step = Math.sign(wheel.left) * Math.min(STEP, Math.round(far));
      if (wheel.y - step < TOP || wheel.y - step > BOTTOM) {
        // Out of screen: hold, lift, and take hold again where it began.
        if (++wheel.still < HOLD) return;
        calc.touch(wheel.x, wheel.y, 2);
        wheel.down = false;
        wheel.still = -HOLD;
        changed();
        return;
      } else {
        wheel.y -= step;
        wheel.left -= step;
        calc.touch(wheel.x, wheel.y, 1);
      }
    } else {
      // Held still a moment first, so that lifting is no flick.
      if (++wheel.still >= HOLD) endWheel();
      return;
    }
    wheel.still = 0;
    changed();
  }

  lcd.addEventListener("wheel", event => {
    // With Ctrl it is the browser's zoom (also a trackpad's pinch).
    if (!calc?.touch || event.ctrlKey) return;
    event.preventDefault();
    if (isOff() || booting || finger !== null || model.driving?.()) return;
    // Read the mode first: Firefox then counts a wheel in lines.
    const mode = event.deltaMode, delta = event.deltaY;
    if (!delta) return;
    let pixels;
    if (mode === 1) pixels = delta / 3 * NOTCH;
    else if (mode === 2) pixels = Math.sign(delta) * 5 * NOTCH;
    // A mouse's notch comes as one large step, a trackpad as many small ones,
    // which move the view as far as the fingers moved.
    else if (Math.abs(delta) >= 40) pixels = Math.sign(delta) * Math.max(1, Math.round(Math.abs(delta) / 100)) * NOTCH;
    else pixels = delta * SCREEN_H / lcd.getBoundingClientRect().height;
    if (!wheel) {
      locate(event);
      const [x, y] = at;
      wheel = { x, y, start: Math.max(TOP + 18, Math.min(BOTTOM - 15, y)), left: 0, down: false, still: 0 };
      wheel.timer = setInterval(turn, TICK);
    } else if (Math.sign(pixels) !== Math.sign(wheel.left)) wheel.left = 0;  // turned back
    wheel.left += pixels;
    if (wheel.still > 0) wheel.still = 0;
  }, { passive: false });

  // ------------------------------------------------------------ settings

  const status = text => { $("settings-status").textContent = text; };

  function startBoot() {
    booting = true;
    clearScreen();
    drawScreen();
    notice("Starting the calculator…", true);
  }


  /** A notice that is still there when the calculator has started. */
  function afterStart(message, keep) {
    const later = setInterval(() => {
      if (!booting) { clearInterval(later); notice(message, keep); }
    }, 100);
  }

  $("restart").onclick = async () => {
    // A model resets itself with what it stored kept (model.reset); else a new processor on the same files.
    if (!surface.confirm(model.resetQuestion ?? "Reset the calculator? This stops a running program and drops what is being entered. What it has stored is kept.")) return;
    settings.close();
    const original = calc, files = model.files(original);
    // A model's reset can take a few seconds: no second reset meanwhile.
    releaseAll();
    stage.inert = $("restart").disabled = $("reset").disabled = true;
    let next = null;
    try {
      // A model's reset returns null when it leaves the calculator as it is.
      next = model.reset ? await model.reset(original) : await model.create(files);
    } finally {
      $("restart").disabled = $("reset").disabled = false;
      enableKeypad();
    }
    if (!next || calc !== original) return;   // Open State took its place while the reset was running
    install(next);
    startBoot();
    changed();
  };
  $("reset").onclick = async () => {
    // In a second tab the stored calculator belongs to the first one: only this tab starts over.
    const second = readOnly === "tab";
    if (readOnly === "kept" && restarted) {
      // The calculator on the page has the damaged one's files already: it is saved in its place.
      if (!await mayGo()) return;
      settings.close();
      notice("");
      readOnly = "";
      restarted = false;
      changed();
      return;
    }
    if (readOnly === "kept" ? !await mayGo() : !surface.confirm(second ? "Start a new calculator in this tab? What is stored is not erased: the calculator is open in another tab."
      : ERASE)) return;
    settings.close();
    // Nothing, including pagehide, may queue another save behind the deletion.
    // Keep this calculator and its unsaved changes until the transaction succeeds.
    releaseAll();
    stage.inert = erasing = true;
    $("restart").disabled = $("reset").disabled = $("state-open").disabled = true;
    try {
      await saving;
      if (!second) {
        if (readOnly === "tab") return;   // the last save found a change
        try { if (!await updateStored(null)) return; }
        catch {
          notice("The saved calculator could not be erased. Try again later.", true);
          return;
        }
        readOnly = "";
      }
      delete stage.dataset.saved;
      install(await model.create(null));
      untouched = true;
      startBoot();
      unsaved = screenChanged = saveFailed = false;
      inputAt = 0;
    } finally {
      erasing = false;
      $("restart").disabled = $("reset").disabled = $("state-open").disabled = false;
      enableKeypad();
    }
  };

  /** Returns the file's name. */
  function download(record, date) {
    const link = document.createElement("a");
    link.href = URL.createObjectURL(model.writeState(record));
    link.download = `${model.stateName}-${date.toLocaleDateString("sv-SE")}.${model.stateExtension}`;
    link.click();
    setTimeout(() => URL.revokeObjectURL(link.href), 60000);
    return link.download;
  }
  const ERASE = "Erase everything stored on this calculator and start over?";
  /** Whether the stored calculator, which this page cannot go on with, may go: it is made a file first. */
  async function mayGo() {
    let name = "";
    try {
      const record = await store("readonly", s => s.get("current"));
      if (!record) return restarted || surface.confirm(ERASE);
      name = download(record, new Date(record.saved ?? Date.now()));
      await new Promise(resume => setTimeout(resume, 500));     // the question would hold the download up
    } catch (error) {
      console.error(error);
    }
    return surface.confirm(name ? `The saved calculator was sent to your downloads as ${name}. Check that the file is there. ` +
        `${restarted ? "Save this one" : "Start a new one"} in its place? Cancel keeps it here, too.`
      : `The saved calculator could not be made a file. Erase it and ${restarted ? "save this one" : "start a new one"}?`);
  }

  /** Asked by a model whose reset can only start with empty memory, which is then saved over the stored calculator. */
  async function mayEmpty() {
    await save();   // the newest one, unless it has frozen or stopped: then the stored one is better
    if (readOnly) return surface.confirm("The calculator could not be stopped. Start with empty memory on this page? What is stored is not erased.");
    return mayGo();
  }

  $("state-save").onclick = async () => {
    try {
      status("Saving…");
      download(await model.snapshot(calc, [...pressed.keys()]), new Date());
      status("");
    } catch (error) {
      status(`The state could not be saved: ${error.message}`);
    }
  };

  $("state-open").onclick = () => $("state-file").click();

  $("state-file").onchange = () => {
    const file = $("state-file").files[0];
    $("state-file").value = "";
    if (file) openState(file, status);
  };
  /**
   * Opens a state file, chosen or dropped; `say` shows how it goes. A file that does not open changes nothing. Then
   * comes the question, as the calculator on the page is gone afterwards, unless nothing was done with it yet.
   */
  async function openState(file, say) {
    const original = calc;
    try {
      say("Opening…");
      const record = await model.readState(file);
      const other = model.otherRom?.(record);
      if (other) throw new Error(`it belongs to another ${other}`);
      if (!model.usable(record)) throw new Error("it was saved by another version of this page");
      const next = await model.revive(record, await model.create(null));
      if (erasing || calc !== original) { say(""); return; }
      if (!untouched && !surface.confirm("Open this saved calculator? It replaces the one on this page.")) { say(""); return; }
      install(next);
      settings.close();
      say("");
      booting = false;
      notice("");
      checkPower();
      paintScreen(true);
      changed();
    } catch (error) {
      say(`The state could not be opened: ${error.message}`);
    }
  }
  /** Whether a file is a saved state, of whichever calculator. */
  const isState = bytes => /^[0-9A-Z]{2,12}STATE1\n/.test(String.fromCharCode(...bytes.subarray(0, 24)));
  /** A state file dropped on the page. */
  async function dropState(file) {
    if (!calc || $("state-open").disabled) return;
    await openState(file, text => notice(text, !!text));
  }

  // ------------------------------------------------------------ start

  loadFace();
  layout();
  clearScreen();
  drawScreen();
  onView((win, signal) => {
    win.addEventListener("blur", releaseAll, { signal });
    win.document.addEventListener("visibilitychange", visibilityChanged, { signal });
    win.visualViewport?.addEventListener("resize", viewportChanged, { signal });
    viewportChanged();
    const size = new win.ResizeObserver(layout), legends = new win.ResizeObserver(() => drawLabels());
    size.observe(area);
    legends.observe(face);
    signal.addEventListener("abort", () => { size.disconnect(); legends.disconnect(); });
    const watch = () => win.matchMedia(`(resolution: ${win.devicePixelRatio}dppx)`)
      .addEventListener("change", () => { layout(); watch(); }, { once: true, signal });
    watch();
  });

  $("restart").hidden = model.restartable === false;
  $("state-file").accept = `.${model.stateExtension}`;
  model.setup?.({ notice, afterStart, preference, remember, send, tap, releaseAll, changed, paintScreen,
    drewScreen: () => { screenChanged = true; }, checkPower, isState, dropState, startOver, mayEmpty,
    // After the model has changed which face it names.
    reloadFace: () => { releaseAll(); loadFace(); layout(); } });

  globalThis[model.hooksName ?? "lite"] = {
    /** For the page's tests: where the keys are, in face pixels, and what is on the screen. */
    keys: () => keys.map(({ code, x, y, w, h }) => ({ code, x, y, w, h })),
    screen: () => screenSource.toDataURL(),
    held: () => [...pressed.keys()],
    booting: () => !!booting,
    build: payload.build,
    unsaved: () => unsaved || !!saving,
    saveBlocked: () => !!readOnly && unsaved,
    timing: () => timing,
    ...model.hooks?.(),
  };

  /** Takes this file's calculator for this tab, for as long as the tab is there or until the function it
   * gives is called. False when another tab has it. */
  const claim = () => new Promise(done => {
    navigator.locks.request(namespace, { ifAvailable: true }, lock => {
      if (!lock) { done(false); return undefined; }
      return new Promise(release => done(release));
    }).catch(() => done(null));
  });

  // Loading another ROM asks whether the calculator may go. The page is loaded again then, and does not ask twice.
  // Where this page is not saved, the yes was for its own calculator, not for the stored one: then it asks.
  const AGREED = `${namespace}:startOver`;
  let agreement = null;
  async function startOver(write, nextRom) {
    const saved = storedAt, last = inputAt;
    const [, to] = await Promise.all([write, nextRom]);
    // The answer covers this save and this pair of ROMs, not later work.
    if (!readOnly && saved && saved === storedAt && last === inputAt)
      agreement = JSON.stringify([saved, model.romId, to]);
    location.reload();
  }
  addEventListener("pagehide", () => {
    if (agreement) try { sessionStorage.setItem(AGREED, agreement); } catch { /* it asks again */ }
  });
  function agreed(record) {
    try {
      const yes = sessionStorage.getItem(AGREED);
      sessionStorage.removeItem(AGREED);
      return record && model.romId && yes === JSON.stringify([record.saved, record.rom ?? record.firmware, model.romId]);
    } catch { return false; }
  }

  const FAILED = "The saved calculator could not be opened. It is kept, and this one is not saved. " +
    "Reload the page to try again, or start a new one with New Calculator in Settings.";
  const OTHER = "The stored calculator was saved by another version of this page. It is kept, and this one is not saved. " +
    "New Calculator in Settings saves the stored one as a file and starts a new one.";
  // A damaged calculator restarted with the files on its drive; the stored one is kept until the user has answered.
  let restarted = false;
  const DAMAGED = files => "The saved calculator was damaged, so it restarted. " + (files ?
    "The files on its drive were kept; notes, variables, lists, settings and history since it last wrote its drive are gone. " :
    "What was on it is gone. ") +
    "This one is not saved until New Calculator in Settings has saved the damaged one as a file.";
  /** A message that comes back after others, for as long as this page does not save. */
  let reminder;
  function remind(message) {
    clearInterval(reminder);
    const reason = readOnly;
    reminder = setInterval(() => {
      if (readOnly !== reason) clearInterval(reminder);
      else if (!booting && !$("status").textContent) notice(message, true);
    }, 1000);
  }

  /** The stored calculator, or a new one, into the page. `greeting` is said when there is nothing else to say. */
  async function begin(greeting = "") {
    let next = await model.create(null);
    let record = null, message = "";
    try {
      record = await store("readonly", s => s.get("current"));
      storedAt = record?.saved ?? null;
    } catch (error) {
      readOnly ||= "storage";
      message = `This browser is not letting this page store data (${error?.message || error}). ` +
        "Use Save State As in Settings to keep your work.";
    }
    let restored = false, failed = false, carried = false;
    restarted = false;
    const said = agreed(record), other = record && !readOnly && !said && model.otherRom?.(record);
    if (other && !surface.confirm(`The saved calculator belongs to another ${other}. Start a new one in its place? ` +
        "If you cancel, the saved calculator is kept and the new one is not saved.")) {
      readOnly = "kept";
      message = `The saved calculator belongs to another ${other} and is kept. This one is not saved. ` +
        "Use Save State As in Settings to keep your work.";
    } else if (record) {
      const ours = model.usable(record);
      let files = null;
      try {
        if (ours) { next = await model.revive(record, next); restored = true; }
      } catch (error) {
        console.error(error);
        if (error.damaged) files = model.carried?.(record);
      }
      // One that does not open is kept until the user has answered: one of another version, a damaged one, and one that
      // may open the next time (the memory was short, say). The files of a damaged one, a plain archive, come along if
      // they can still be read.
      if (!restored) {
        next = null;
        if (!ours) {
          if (!model.otherRom?.(record)) {   // else it was asked
            failed = true;
            readOnly ||= "kept";
            message = OTHER;
          }
        } else try {
          if (!files) throw new Error("The saved calculator could not be opened.");
          next = await model.create(files);
          carried = failed = true;
          readOnly ||= "kept";
          restarted = readOnly === "kept";
          message = DAMAGED(model.holdsFiles(files));
        } catch (error) {
          console.error(error);
          failed = true;
          readOnly ||= "kept";
          message = FAILED;
        }
        next ??= await model.create(null);
      }
    }
    if (readOnly === "tab") {
      message = "This calculator is already open in another tab. Changes made here are not saved. " +
        "Use Save State As in Settings to keep your work.";
      remind(message);
    }
    install(next);
    untouched = !restored && !carried;
    if (restored) {
      notice("");
      checkPower();
      const off = dark ? $("status").textContent : "";     // "The calculator is off", as the model says it: that stays
      stage.dataset.saved = String(record.saved);
      paintScreen(true);
      notice([message || greeting, off].filter(Boolean).join(" "), !!(message || off));
    } else {
      startBoot();
      if (message || greeting) afterStart(message || greeting, !!message);
      if (failed && readOnly === "kept") remind(message);
    }
    stage.dataset.running = "";
    for (const id of STATE_BUTTONS) $(id).disabled = false;
  }
  const STATE_BUTTONS = ["state-save", "state-open", "restart", "reset"];

  // A second tab goes on with the stored calculator once the first one has gone. The first
  // holds its claim until it is gone, with everything it stored; a claim that is free for a
  // moment only is the first tab being loaded again, which keeps its calculator.
  const GONE_AFTER = 5000;
  const CHANGED = "This calculator was changed in another tab. Reload the page to go on with it.";
  function waitForOtherTab() {
    let freeSince = 0, looking = false;
    const watch = setInterval(async () => {
      if (looking) return;
      looking = true;
      try {
        const { held } = await navigator.locks.query();
        const now = performance.now();
        if (held.some(lock => lock.name === namespace)) { freeSince = 0; return; }
        freeSince ||= now;
        if (now - freeSince < GONE_AFTER) return;
        // Not in the middle of something, and a question only where it is seen.
        if (booting && !crashed || model.driving?.() || pressed.size || finger !== null || body.querySelector("dialog[open]")) return;
        if (inputAt && body.ownerDocument.hidden) return;
        const release = await claim();
        if (!release) { freeSince = 0; return; }
        clearInterval(watch);
        if (!await takeOver()) release();   // a tab opened later can have it
      } catch (error) {
        console.error(error);
      } finally {
        looking = false;
      }
    }, 1000);
  }
  async function takeOver() {
    // Another ROM, or another version of the page: this page cannot go on with that calculator and leaves it alone.
    const record = await store("readonly", s => s.get("current")).catch(() => null);
    if (record && !model.usable(record)) {
      notice(CHANGED, true);
      remind(CHANGED);
      return false;
    }
    if (inputAt && !surface.confirm("The other tab with this calculator was closed. Go on with its calculator in this tab? " +
        "What was done in this tab is not kept. Cancel keeps it, and it is still not saved.")) return false;
    releaseAll();
    // No calculator until the stored one is in: nothing of this tab's own can be saved over it.
    calc = null;
    for (const id of STATE_BUTTONS) $(id).disabled = true;
    unsaved = screenChanged = false;
    inputAt = 0;
    readOnly = "";
    owned = true;
    delete stage.dataset.saved;
    try {
      await begin("The other tab was closed. This one goes on with its calculator, and saves it.");
    } catch (error) {
      console.error(error);
      notice(`The calculator could not start: ${error.message}`, true);
    }
    return true;
  }

  try {
    await model.load();
    // One calculator per file: a second tab must not overwrite the first.
    const mine = navigator.locks ? await claim() : null;
    if (mine === false) readOnly = "tab";
    owned = !!mine;
    await begin();
    onView((win, signal) => {
      frame = win.requestAnimationFrame(animate);
      signal.addEventListener("abort", () => win.cancelAnimationFrame(frame));
    });
    offerFloating();
    if (readOnly === "tab") waitForOtherTab();
  } catch (error) {
    console.error(error);
    notice(`The calculator could not start: ${error.message}`, true);
  }
})().catch(error => {
  console.error(error);
  document.getElementById("face-loading").remove();
  const status = document.getElementById("status");
  status.textContent = `The calculator could not start: ${error.message}`;
  document.getElementById("status-live").textContent = status.textContent;
  document.getElementById("about-link").onclick = () => document.getElementById("about").showModal();
});
