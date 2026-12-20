// SPDX-License-Identifier: GPL-2.0-or-later
// The HP Prime page: faceplate, screen, input and saved calculator. The
// emulator itself is web/machine.js and web/calculator-runtime.js.
(async () => {
  "use strict";
  const $ = id => document.getElementById(id);
  const payload = JSON.parse($("payload").textContent);
  const namespace = `prime-lite:${location.pathname}`;
  const stage = $("stage"), face = $("face"), lcd = $("lcd"), labels = $("labels");
  const area = $("stage-area"), toolbar = $("toolbar"), settings = $("settings");
  const facePaint = face.getContext("2d"), lcdPaint = lcd.getContext("2d");
  const screenSource = document.createElement("canvas");
  screenSource.width = 320;
  screenSource.height = 240;
  const sourcePaint = screenSource.getContext("2d");

  // ------------------------------------------------------------ preferences

  function preference(key, fallback) {
    try { return localStorage.getItem(`${namespace}:${key}`) ?? fallback; }
    catch { return fallback; }
  }
  function remember(key, value) {
    try { localStorage.setItem(`${namespace}:${key}`, value); } catch { /* optional preferences */ }
  }

  let noticeTimer = 0;
  function notice(message, keep = false) {
    clearTimeout(noticeTimer);
    const toast = $("status");
    toast.textContent = message;
    toast.toggleAttribute("data-keep", keep);
    $("status-live").textContent = message;
    if (message && !keep) noticeTimer = setTimeout(() => notice(""), 5000);
  }
  $("status").onclick = () => { if (pasting) pasting.stopped = true; else notice(""); };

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

  // ------------------------------------------------------------ theme, header

  const themes = ["auto", "light", "dark"];
  function applyTheme(choice) {
    if (choice === "auto") delete document.documentElement.dataset.theme;
    else document.documentElement.dataset.theme = choice;
    const label = "Theme: " + choice[0].toUpperCase() + choice.slice(1);
    $("theme").setAttribute("aria-label", label);
    $("theme").title = label;
  }
  applyTheme(preference("theme", "auto"));
  $("theme").onclick = () => {
    const choice = themes[(themes.indexOf(preference("theme", "auto")) + 1) % themes.length];
    remember("theme", choice);
    applyTheme(choice);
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
  for (const dialog of [settings, $("about")])
    dialog.addEventListener("close", () => {
      face.classList.add("pointer-focus"); // no focus ring round the whole face
      face.focus({ preventScroll: true });
    });
  // After a mouse click on the toolbar, typing goes to the calculator again.
  toolbar.addEventListener("click", event => {
    if (event.detail && !document.querySelector("dialog[open]")) face.focus({ preventScroll: true });
  });

  // ------------------------------------------------------------ faceplate

  const faces = await FaceEngine({ wasmBinary: await asset("face.wasm") });
  faces.FS.mkdir("/faces");
  for (const path of Object.keys(payload.files))
    if (path.startsWith("faces/")) faces.FS.writeFile(`/${path}`, await asset(path));

  let orientation = preference("orientation", "portrait");
  let loaded = null, design = null, keys = [], full = null, hasCompact = false;
  let glass = { x: 0, y: 0, w: 320, h: 240 };
  let renderTimer = 0;

  function loadFace() {
    const name = orientation === "landscape" ? "prime-landscape" : "prime";
    if (!faces.ccall("pf_load", "number", ["string"], [`/faces/${name}.face`]))
      throw new Error(`The faceplate did not load: ${faces.UTF8ToString(faces._pf_error())}`);
    hasCompact = !!faces._pf_has_compact();
    $("compact-row").hidden = !hasCompact;
    $("compact-button").hidden = !hasCompact;
    const compact = hasCompact && preference("compact", "0") === "1";
    faces._pf_set_compact(compact ? 1 : 0);
    $("compact").checked = compact;
    $("compact-button").setAttribute("aria-pressed", String(compact));
    design = [faces._pf_design_width(), faces._pf_design_height()];
    loaded = orientation;
    full = null;
    stage.dataset.orientation = orientation;
    $("rotate").setAttribute("aria-pressed", String(orientation === "landscape"));
  }

  const box = (which, i) => {
    const at = faces._pf_box(which, i) >> 2;
    const [x, y, w, h] = faces.HEAP32.subarray(at, at + 4);
    return { x, y, w, h };
  };
  const rgba = (pointer, w, h) =>
    new ImageData(new Uint8ClampedArray(faces.HEAPU8.buffer, pointer, w * h * 4).slice(), w, h);

  /** Size the stage to the window now; paint the face at that size shortly. */
  function layout() {
    if (!design) return;
    const space = area.getBoundingClientRect();
    const inset = Math.min(innerWidth, innerHeight) * .007;
    const scale = Math.max(0, Math.min((space.width - 2 * inset) / design[0],
      (space.height - 2 * inset) / design[1]));
    stage.style.width = `${design[0] * scale}px`;
    stage.style.height = `${design[1] * scale}px`;
    clearTimeout(renderTimer);
    if (full) renderTimer = setTimeout(render, 120);
    else render();
  }

  function render() {
    clearTimeout(renderTimer);
    const ratio = devicePixelRatio || 1;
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
    // The screen stays 4:3 inside the face's glass.
    const d = box(2, 0);
    const w = Math.min(d.w, d.h * 4 / 3), h = w * 3 / 4;
    glass = { x: Math.round(d.x + (d.w - w) / 2), y: Math.round(d.y + (d.h - h) / 2),
              w: Math.round(w), h: Math.round(h) };
    Object.assign(lcd.style, {
      left: `${100 * glass.x / width}%`, top: `${100 * glass.y / height}%`,
      width: `${100 * glass.w / width}%`, height: `${100 * glass.h / height}%`,
    });
    // Whole multiples with hard edges, then a smooth reduction to the glass.
    const multiple = Math.max(1, Math.ceil(glass.w / 320 - .01));
    lcd.width = 320 * multiple;
    lcd.height = 240 * multiple;
    drawScreen();
    for (const code of pressed.keys()) drawKey(code, true);
    drawLabels();
    stage.setAttribute("data-ready", "");
  }

  function drawScreen() {
    lcdPaint.imageSmoothingEnabled = false;
    lcdPaint.drawImage(screenSource, 0, 0, lcd.width, lcd.height);
  }

  function drawKey(code, down) {
    const key = keys.find(k => k.code === code);
    if (!key || !full) return;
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
  const PAD_SIDES = { 2: "up", 12: "down", 7: "left", 8: "right" };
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
    const ratio = devicePixelRatio || 1;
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
  // Which labels can be read depends on the size the calculator is shown at.
  new ResizeObserver(() => drawLabels()).observe(face);
  $("rotate").onclick = () => {
    releaseAll();
    orientation = loaded === "landscape" ? "portrait" : "landscape";
    remember("orientation", orientation);
    loadFace();
    layout();
  };
  function setCompact(on) {
    releaseAll();
    remember("compact", on ? "1" : "0");
    loadFace();
    layout();
  }
  $("compact").onchange = () => setCompact($("compact").checked);
  $("compact-button").onclick = () => setCompact($("compact-button").getAttribute("aria-pressed") !== "true");

  // ------------------------------------------------------------ calculator

  let calc = null, coreModule = null, transfer = null;
  let crashed = false, booting = false, lastDiskVersion = 0n;
  let inputAt = 0, unsaved = false, screenChanged = false, savedAt = performance.now();
  const stats = new Statistics();

  // The firmware and the files it starts from are unpacked for each start and not
  // kept: together they are 17 MB that nothing needs between starts.
  async function createMachine(userDisk) {
    const engine = { module: coreModule, firmware: await asset("firmware.elf"), disk: await asset("disk.bin") };
    const instance = await WebAssembly.instantiate(engine.module, {});
    const machine = new PrimeMachine(instance.exports);
    machine.attachDisk(engine.disk);
    if (userDisk && !machine.restoreDisk(userDisk))
      throw new Error("The saved files are damaged.");
    const made = new Calculator(machine, engine.firmware);
    made.firmware = machine.image = null;
    return made;
  }

  const setClock = () => {
    const now = new Date();
    calc?.machine.ex.prime_set_clock(Math.floor(now.getTime() / 1000) - now.getTimezoneOffset() * 60);
  };

  function chooseSpeed() {
    const chosen = $("speed").value;
    calc?.chooseSpeed(chosen === "auto" ? null : Number(chosen));
  }

  function install(next) {
    transfer?.cancel("The calculator was restarted.");
    releaseAll();
    calc = next;
    crashed = false;
    armed = false;
    dark = false;
    released = [];
    lastDiskVersion = calc.machine.ex.prime_disk_version();
    stats.clear();
    chooseSpeed();
    setClock();
  }

  /** Put the firmware's screen on the face. `force` after a restore. */
  function paintScreen(force = false) {
    const { machine } = calc;
    if (dark || !machine.syncActiveLcd()) return false;
    const frame = machine.blit();
    if (!(frame.changed || (force && frame.status === 0))) return false;
    sourcePaint.putImageData(new ImageData(machine.framebufferView().slice(), frame.w, frame.h), 0, 0);
    drawScreen();
    return true;
  }

  // Shift+On powers the calculator off: its screen is dark and only On, which
  // turns it on again, gets through.
  const ON_KEY = 46;
  let dark = false, released = [];
  const isOff = () => !!calc.machine.ex.prime_powered_off();
  function checkPower() {
    if (isOff() === dark) return;
    dark = !dark;
    if (dark) {
      sourcePaint.fillStyle = "#000";
      sourcePaint.fillRect(0, 0, 320, 240);
      drawScreen();
    } else {
      // Keys let go while it was off.
      for (const code of released) calc.key(code, false);
      released = [];
      paintScreen(true);
    }
  }

  /** From reset to the first screen as fast as the computer can. */
  function hurry() {
    const start = performance.now();
    let executed = 0, steps = 0;
    while (performance.now() - start < 40 && calc.alive) {
      const before = calc.executed();
      // Idle time passes almost for free here, minutes of it in one go. Set the
      // clock each time round, or the firmware would paint a time that is ahead.
      setClock();
      calc.advance(20);
      executed += calc.executed() - before;
      steps += 20 * calc.stepsPerMs;
    }
    calc.translator.poll();
    const shown = paintScreen();
    if (shown) booting = "shown";
    // Done when the screen is up and the firmware mostly waits.
    if ((booting === "shown" && executed < steps * .5) || calc.machine.ex.prime_clock_ms() > 20000n) {
      booting = false;
      calc.last = null;
      calc.debt = 0;
      setClock();
      notice("");
    }
  }

  function animate() {
    requestAnimationFrame(animate);
    if (!calc || !calc.alive) return;
    try {
      if (booting) hurry();
      else if (pasting) {
        // The paste runs the calculator itself, as far as it needs for each key
        // (settled); running it here too would only change what it measures.
        checkPower();
        if (paintScreen()) screenChanged = true;
      } else {
        const frame = calc.frame();
        checkPower();
        if (frame.executed > 0 && paintScreen()) screenChanged = true;
      }
    } catch (error) {
      calc.alive = false;
      console.error(error);
    }
    if (!calc.alive && !crashed) {
      crashed = true;
      notice("The calculator stopped with an error. Use Restart in Settings; your files are kept.", true);
    }
  }

  // ------------------------------------------------------------ saved state

  // A saved machine is the pages of its memory that differ from a fresh one. The
  // pages are compared in place: copying all of memory for every save was the
  // largest thing this page did to a phone.
  const PAGE = 4096;
  function hash(words, at, end) {
    let a = 0x811c9dc5 | 0, b = 0x2545f491 | 0;
    for (let i = at; i < end; i++) {
      a = Math.imul(a ^ words[i], 0x01000193);
      b = Math.imul(b + words[i] | 0, 0x85ebca6b) ^ (b >>> 13);
    }
    return [a, b];
  }
  function hashes(buffer) {
    const words = new Int32Array(buffer), n = words.length / 1024, out = new Int32Array(2 * n);
    for (let p = 0; p < n; p++) out.set(hash(words, p * 1024, p * 1024 + 1024), 2 * p);
    return out;
  }
  const zero = hash(new Int32Array(1024), 0, 1024);
  let baseHashes = null, baseDigest = null;
  const digestOf = made => {
    const [a, b] = hash(made, 0, made.length);
    return (a >>> 0).toString(16) + "-" + (b >>> 0).toString(16);
  };
  const compress = async bytes => await new Response(new Blob([bytes]).stream()
    .pipeThrough(new CompressionStream("gzip"))).blob();

  /** The whole machine as it is now, plus the user's files on their own. */
  async function snapshot() {
    const { machine } = calc;
    // All of this happens before the first await, so the files and the memory agree.
    const disk = machine.saveDisk();
    const memory = machine.ex.memory.buffer;
    const size = memory.byteLength, held = [...pressed.keys()];
    const now = hashes(memory), changed = [];
    for (let p = 0; p < now.length / 2; p++) {
      const [a, b] = 2 * p < baseHashes.length ? [baseHashes[2 * p], baseHashes[2 * p + 1]] : zero;
      if (now[2 * p] !== a || now[2 * p + 1] !== b) changed.push(p);
    }
    // The pages go in blocks, each compressed on its own, and a block whose pages
    // have not changed since the last save is not compressed again.
    const bytes = new Uint8Array(memory), blocks = new Map();
    for (const p of changed) {
      const block = Math.floor(p / BLOCK);
      if (!blocks.has(block)) blocks.set(block, []);
      blocks.get(block).push(p);
    }
    const parts = await Promise.all([...blocks].map(async ([block, list]) => {
      const key = list.map(p => `${p}:${now[2 * p]}:${now[2 * p + 1]}`).join(",");
      const kept = packedBlocks.get(block);
      if (kept?.key === key) return kept;
      const raw = new Uint8Array(list.length * PAGE);
      list.forEach((p, i) => raw.set(bytes.subarray(p * PAGE, (p + 1) * PAGE), i * PAGE));
      const made = { key, count: list.length, blob: await compress(raw) };
      packedBlocks.set(block, made);
      return made;
    }));
    for (const block of [...packedBlocks.keys()]) if (!blocks.has(block)) packedBlocks.delete(block);
    return { format: 1, build: payload.build, base: baseDigest, size, held, disk,
             indexes: Uint32Array.from(changed), pages: new Blob(parts.map(part => part.blob)),
             chunks: parts.map(part => [part.count, part.blob.size]), saved: Date.now() };
  }
  const BLOCK = 64; // pages
  const packedBlocks = new Map();
  const gunzip = async blob => new Uint8Array(await new Response(
    blob.stream().pipeThrough(new DecompressionStream("gzip"))).arrayBuffer());
  /** The saved pages, one after the other. */
  async function unpackPages(record) {
    if (!(Array.isArray(record.chunks) && record.chunks.every(c => Array.isArray(c) &&
          Number.isInteger(c[0]) && Number.isInteger(c[1]) && c[0] >= 0 && c[1] >= 0)))
      throw new Error("The saved calculator is damaged.");
    const out = new Uint8Array(record.indexes.length * PAGE);
    let at = 0, from = 0;
    for (const [count, length] of record.chunks) {
      if (at + count * PAGE > out.length || from + length > record.pages.size)
        throw new Error("The saved calculator is damaged.");
      out.set(await gunzip(record.pages.slice(from, from + length)), at);
      at += count * PAGE;
      from += length;
    }
    return out;
  }

  const digest = machine => digestOf(hashes(machine.ex.memory.buffer));

  /** A calculator that continues where `record` was taken, on `next`, fresh. */
  async function revive(record, next) {
    const { machine } = next;
    const pages = await unpackPages(record);
    const { size, indexes } = record;
    if (!(size % 65536 === 0 && size <= 1024 * 1048576 && pages.length === indexes.length * 4096 &&
          indexes.every(p => (p + 1) * 4096 <= size)))
      throw new Error("The saved calculator is damaged.");
    const grow = size - machine.ex.memory.buffer.byteLength;
    if (grow > 0) machine.ex.memory.grow(grow / 65536);
    const memory = new Uint8Array(machine.ex.memory.buffer);
    indexes.forEach((p, i) => memory.set(pages.subarray(i * 4096, (i + 1) * 4096), p * 4096));
    // Translated code lived in the old page's function table.
    next.translator = new Translator(machine);
    next.pending = [];
    next.debt = 0;
    next.last = null;
    next.alive = true;
    for (const code of record.held) next.key(code, false);
    return next;
  }

  const usable = record => record.build === payload.build && record.base === baseDigest;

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
  let saving = null, saveFailed = false;
  const timing = []; // milliseconds to snapshot and to store, and bytes stored, for the tests

  function save() {
    if (saving || readOnly || crashed || booting || !calc?.alive) return saving;
    unsaved = screenChanged = false;
    savedAt = performance.now();
    saving = (async () => {
      try {
        const began = performance.now();
        const record = await snapshot();
        const hashed = performance.now();
        await store("readwrite", s => s.put(record, "current"));
        timing.push([Math.round(hashed - began), Math.round(performance.now() - hashed), record.pages.size, Math.round(began)]);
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

  setInterval(() => {
    if (!calc?.alive || booting) return;
    setClock();
    const version = calc.machine.ex.prime_disk_version();
    if (version !== lastDiskVersion) { lastDiskVersion = version; unsaved = true; }
    const now = performance.now();
    if (pressed.size || finger !== null) return;
    // Soon after the last input, and now and then while a program draws.
    if ((unsaved && now - inputAt > 1500) || (screenChanged && inputAt && now - savedAt > 20000) ||
        (saveFailed && now - savedAt > 30000)) save();
  }, 250);
  const changed = () => { unsaved = true; inputAt = performance.now(); };

  // Save as soon as the firmware has finished with what was typed: about 300 ms after
  // the last key, when it is waiting again. A program that keeps it busy is saved by
  // the slower rules above.
  let sampled = [0n, 0n];
  setInterval(() => {
    if (!calc?.alive || booting) return;
    const { ex } = calc.machine, total = ex.prime_instructions(), waiting = ex.prime_idle_steps();
    const worked = Number(total - sampled[0] - (waiting - sampled[1])), span = Number(total - sampled[0]);
    sampled = [total, waiting];
    if (!unsaved || saving || pressed.size || finger !== null) return;
    if (performance.now() - inputAt > 300 && worked < span * .2) save();
  }, 100);
  addEventListener("visibilitychange", () => {
    if (document.visibilityState === "hidden") {
      releaseAll();
      if (unsaved || screenChanged && inputAt) save();
    } else setClock();
  });
  addEventListener("pagehide", () => { if (unsaved || screenChanged && inputAt) save(); });
  addEventListener("beforeunload", event => {
    // Ask only while something typed is not yet stored.
    if (!readOnly && !crashed && (unsaved && inputAt || saving)) {
      save();
      event.preventDefault();
      event.returnValue = "";
    }
  });

  // ------------------------------------------------------------ keys

  const pressed = new Map(); // calculator key -> what holds it down
  let armed = false;         // Shift was the last key: the next one is shifted

  function send(code, down) {
    if (!calc) return;
    if (isOff() && !(code === ON_KEY && down)) {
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
    if (!holders) {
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
    if (pressed.has(code)) return;
    send(code, true);
    send(code, false);
    drawKey(code, true);
    setTimeout(() => { if (!pressed.has(code)) drawKey(code, false); }, 90);
  }

  const typed = new Map(); // physical key -> calculator key
  const repeating = new Map(); // physical key -> how it repeats, for those that do
  const REPEATING_CODES = [BACKSPACE_KEY, 2, 7, 8, 12];  // and the arrows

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

  // Only where one types: the program editor, Home and CAS, with nothing running. A
  // program reads the keys itself (ISKEYDOWN, GETKEY), and for it a held key has to be
  // one press that lasts until the key on the computer goes up.
  const editing = () => !programRunning() && (inProgramEditor() || HOME_SOFT_KEYS.includes(softKeys()));
  /** The orange hourglass over the battery mark. */
  function programRunning() {
    const { data } = sourcePaint.getImageData(312, 0, 8, 17);
    for (let i = 0; i < data.length; i += 4)
      if (data[i] > 150 && data[i + 1] > 80 && data[i + 1] < 170 && data[i + 2] < 110) return true;
    return false;
  }

  /**
   * A key held on the computer repeats as the computer repeats it, each time as a new
   * press of the calculator key. A repeat that comes before the calculator has taken
   * the one before is dropped, not queued: nothing goes on after release.
   */
  function repeatKey(entry) {
    const { code, modifier, was } = entry;
    if (pasting || !calc?.alive || isOff() || !pressed.has(code)) return;
    if (calc.pending.length || calc.machine.ex.prime_queued_input()) return;
    // A Shift or Alpha meant for one key only went with the first press: the same
    // key without it would be something else.
    const now = modifiers();
    if ((was.shift && !now.shift) || (was.alpha && !now.alpha)) return;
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
  const scale = () => window.visualViewport?.scale ?? 1;
  const zoomed = () => scale() > 1.01;
  // A zoom that has changed since a finger landed is a pinch. The browser does not
  // always cancel the fingers for it, and the page stays under them as it zooms.
  const zoomedSince = entry => Math.abs(scale() / entry.scale - 1) > .005;
  window.visualViewport?.addEventListener("resize", () => {
    document.documentElement.classList.toggle("zoomed", zoomed());
    for (const entry of [...waiting.values()]) if (zoomedSince(entry)) forget(entry.id);
  });
  // Every finger on the page, also one that is not on the calculator: a second one
  // anywhere makes it a two-finger gesture.
  const fingers = new Set();
  addEventListener("pointerdown", event => {
    if (event.pointerType !== "touch") return;
    fingers.add(event.pointerId);
    if (fingers.size < 2) return;
    for (const entry of waiting.values()) { entry.several = true; wait(entry, MORE_FINGERS_WAIT); }
  }, true);
  for (const type of ["pointerup", "pointercancel"])
    addEventListener(type, event => { if (event.isPrimary) fingers.clear(); else fingers.delete(event.pointerId); });
  // A finger's moves, and the browser taking it for a gesture, arrive with the frames,
  // which a busy page is late with; a timer is not. So when the time is up, two more
  // frames let in what happened meanwhile.
  const wait = (entry, ms) => {
    const turn = entry.turn = (entry.turn || 0) + 1;
    const still = () => waiting.get(entry.id) === entry && entry.turn === turn;
    clearTimeout(entry.timer);
    entry.timer = setTimeout(() => requestAnimationFrame(() => requestAnimationFrame(() => {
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

  face.addEventListener("pointerdown", event => {
    if (event.button !== 0) return;
    event.preventDefault();
    face.classList.add("pointer-focus");
    face.focus({ preventScroll: true });
    const key = keyAt(event);
    if (!key) return;
    face.setPointerCapture(event.pointerId);
    pointers.set(event.pointerId, key.code);
    soon(event, () => press(key.code, `pointer ${event.pointerId}`));
  });
  face.addEventListener("pointermove", event => { moving(event); face.style.cursor = keyAt(event) ? "pointer" : ""; });
  for (const type of ["pointerup", "pointercancel", "lostpointercapture"])
    face.addEventListener(type, event => {
      const code = pointers.get(event.pointerId);
      if (code === undefined) return;
      if (event.type === "pointerup") pressNow(event.pointerId);
      else forget(event.pointerId);
      pointers.delete(event.pointerId);
      release(code, `pointer ${event.pointerId}`);
    });
  face.addEventListener("contextmenu", event => event.preventDefault());
  face.addEventListener("blur", () => face.classList.remove("pointer-focus"));

  addEventListener("keydown", event => {
    if (pasting && event.code === "Escape") { event.preventDefault(); pasting.stopped = true; return; }
    if (document.querySelector("dialog[open]")) return;
    if (event.ctrlKey && event.shiftKey && event.code === "ArrowLeft") {
      event.preventDefault();
      releaseAll();
      ($("toolbar").hidden ? $("expand-header") : $("rotate")).focus();
      return;
    }
    const altGraph = event.getModifierState("AltGraph");
    if (event.metaKey || (!altGraph && (event.ctrlKey || event.altKey))) return;
    if (event.target.closest?.("header, #expand-header")) return;
    if (event.code === "Tab" && event.shiftKey) return;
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
    const remove = event.code === "Delete" || (event.code === "NumpadDecimal" && event.key === "Delete");
    if (code === undefined && !pair && !remove) return;
    event.preventDefault();
    if (event.repeat) {
      if (repeating.has(event.code)) repeatKey(repeating.get(event.code));
      return;
    }
    const was = modifiers();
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
    const repeats = (character || remove || REPEATING_CODES.includes(code)) && editing();
    press(code, source);
    if (repeats)
      repeating.set(event.code, { code, modifier, was, timer: setTimeout(() => lift(code), LIFT_AFTER) });
  });
  addEventListener("keyup", event => {
    const code = typed.get(event.code);
    if (code === undefined) return;
    event.preventDefault();
    typed.delete(event.code);
    stopRepeating(event.code);
    release(code, `key ${event.code}`);
  });
  addEventListener("blur", releaseAll);

  // ------------------------------------------------------------ paste

  // Text goes in as the keys that produce it (see paste.js), at a speed the
  // calculator keeps up with, and can be stopped.
  let pasting = null;
  /** A fingerprint of the soft-key row at the bottom of the screen. */
  function softKeys() {
    const { data } = sourcePaint.getImageData(0, 228, 106, 12);
    let hash = 2166136261;
    for (let i = 0; i < data.length; i++) hash = Math.imul(hash ^ data[i], 16777619) >>> 0;
    return hash;
  }
  // The program editor ("Cmds", "Tmplt" ...) starts every new line with the spaces of
  // the line before. Its soft keys look like this.
  const PROGRAM_EDITOR_SOFT_KEYS = 4006615334;
  const inProgramEditor = () => softKeys() === PROGRAM_EDITOR_SOFT_KEYS;
  // CAS marks itself with a white "CAS" at the left of the title bar.
  const CAS_MARK = 2067205153;
  function inCas() {
    const { data } = sourcePaint.getImageData(0, 8, 44, 12);
    let hash = 2166136261;
    for (let i = 0; i < data.length; i += 4) {
      const white = data[i] > 200 && data[i + 1] > 200 && data[i + 2] > 200 ? 1 : 0;
      hash = Math.imul(hash ^ white, 16777619) >>> 0;
    }
    return hash === CAS_MARK;
  }
  // Home and CAS ("Sto" and "Save", "Sto" and "Simplif"): in Textbook entry they build
  // matrices out of templates, so [[1,2],[3,4]] does not come out as written.
  const HOME_SOFT_KEYS = [2970051386, 1298498790];
  const frame = () => new Promise(resume => {
    const timer = setTimeout(resume, 100);  // a hidden page gets no frames
    requestAnimationFrame(() => { clearTimeout(timer); resume(); });
  });
  /**
   * Gives the page its turn (drawing, events, Esc, clicks) every 15 ms of work. The
   * time of the last turn belongs to the whole paste, not to one wait: a key that
   * settles in a millisecond would otherwise never let the page breathe.
   */
  async function breathe() {
    if (performance.now() - pasting.breathed < 15) return;
    if (paintScreen()) screenChanged = true;
    await frame();
    pasting.breathed = performance.now();
  }
  /**
   * Until everything sent so far has been read by the firmware (nothing waits in
   * our queue or the firmware's) and it is waiting for input again, `slices` short
   * stretches of its time in a row. This follows the calculator, not the clock: the
   * calculator is run ahead for as long as it takes, so a slow computer only takes
   * longer and a fast one is quick.
   */
  async function settled(slices = 3) {
    const { ex } = calc.machine;
    let quiet = 0;
    for (let tries = 0; tries < 20000 && quiet < slices && !pasting.stopped && calc.alive; tries++) {
      await breathe();
      const total = ex.prime_instructions(), waiting = ex.prime_idle_steps();
      setClock();
      calc.advance(2);
      const span = Number(ex.prime_instructions() - total), worked = span - Number(ex.prime_idle_steps() - waiting);
      quiet = !calc.pending.length && ex.prime_queued_input() === 0 && span > 0 && worked < span * .15 ? quiet + 1 : 0;
    }
    if (paintScreen()) screenChanged = true;
  }
  /**
   * What the title bar says about [Shift] and [Alpha]: a cyan mark for Shift and an
   * orange one for Alpha, in either case, once or locked.
   */
  function modifiers() {
    const { data } = sourcePaint.getImageData(0, 0, 64, 20);
    let shift = 0, alpha = 0;
    for (let i = 0; i < data.length; i += 4) {
      const [r, g, b] = [data[i], data[i + 1], data[i + 2]];
      if (b > 180 && g > 180 && r < 110) shift++;
      else if (r > 200 && g > 110 && g < 210 && b < 90) alpha++;
    }
    return { shift: shift > 8, alpha: alpha > 8 };
  }
  /**
   * Leaves [Shift] and [Alpha] off, with the keys that are meant for it: Shift
   * switches itself off when pressed again, Alpha moves from one letter to a lock
   * to off. Nothing else is pressed, so nothing else happens.
   */
  async function clearModifiers() {
    for (let tries = 0; tries < 6 && !pasting.stopped; tries++) {
      await settled();
      const now = modifiers();
      if (!now.shift && !now.alpha) return true;
      const key = now.shift ? SHIFT_KEY : ALPHA_KEY;
      send(key, true);
      await frame();
      send(key, false);
    }
    return false;
  }
  const bodyPixels = () => sourcePaint.getImageData(0, 22, 320, 200).data;
  function pixelsApart(a, b) {
    let apart = 0;
    for (let i = 0; i < a.length; i += 4) if (a[i] !== b[i] || a[i + 1] !== b[i + 1] || a[i + 2] !== b[i + 2]) apart++;
    return apart;
  }
  const EDITING_KEYS = [KEY_RIGHT, KEY_LEFT, KEY_DELETE];
  async function pasteText(text) {
    if (pasting) return;
    if (!calc?.alive || booting || isOff()) { notice("The calculator is off or still starting; nothing was typed."); return; }
    if (![...text].length) { notice("There is no text on the clipboard."); return; }
    const state = pasting = { stopped: false, breathed: performance.now() };
    $("paste").setAttribute("aria-pressed", "true");
    releaseAll();
    let plan = { ops: [], left: [], tabs: false };
    try {
      if (!await clearModifiers() && !state.stopped) notice("Shift or Alpha would not switch off; the text may come out wrong.", true);
      // after this: the soft keys are those of the plain screen
      plan = planPaste(text, { autoIndent: inProgramEditor(), cas: inCas() });
    } catch (error) {
      pasting = null;
      $("paste").setAttribute("aria-pressed", "false");
      throw error;
    }
    const typed = plan.ops.filter(op => op.key !== undefined).length;
    let done = 0, shown = 0, again = 0;
    const editor = inProgramEditor();
    try {
      for (const op of plan.ops) {
        if (state.stopped || !calc.alive) break;
        // a menu or table opening: a while, not just a moment; after a bracket: longer
        if (op.settle) await settled(op.settle === true ? 30 : op.settle);
        else if (op.touch) {
          calc.touch(...op.touch, TOUCH.begin);
          calc.touch(...op.touch, TOUCH.end);
          changed();
        } else {
          // Press, wait until the firmware has read it and waits again, release, wait
          // the same: no key is let go before it was seen, and none is sent while
          // the editor is still busy with the one before.
          // In the program editor a line break is also checked by its effect: the
          // text must have moved. The editor finishes a line break on a timer of its
          // own, and a waiting firmware looks the same as one that dropped the key.
          const watch = editor && op.key === KEY_ENTER;
          // A key that moves or deletes, sent while the editor is still busy with what was
          // typed before, can act twice: a Right Arrow moved past text that was already
          // there, and a line break was lost, seemingly to a Backspace.
          if (EDITING_KEYS.includes(op.key)) await settled(150);
          for (let attempt = 0; attempt < 4; attempt++) {
            const before = watch ? bodyPixels() : null;
            send(op.key, true);
            await settled(1);
            send(op.key, false);
            await settled(op.key === KEY_ENTER ? 150 : 1);  // 300 ms of calculator time after a line break
            if (!watch) break;
            let moved = false;
            for (let slice = 0; slice < 250 && !moved && !state.stopped; slice++) {  // up to half a second
              await breathe();
              paintScreen();
              moved = pixelsApart(before, bodyPixels()) > 60;  // more than the blinking cursor
              if (!moved) { setClock(); calc.advance(2); }
            }
            if (moved || state.stopped) break;
            again++;
          }
          done++;
        }
        if (performance.now() - shown > 250) {
          shown = performance.now();
          notice(`Typing: ${Math.floor(100 * done / typed)}% of ${typed.toLocaleString()} keys. Esc, or a click here, stops.`, true);
        }
      }
      if (!state.stopped) await clearModifiers();
    } finally {
      pasting = null;
      $("paste").setAttribute("aria-pressed", "false");
    }
    const home = text.includes("[") && HOME_SOFT_KEYS.includes(softKeys()) ?
      " In Home, brackets make matrices from templates unless Entry is Algebraic (Shift+Home)." : "";
    const left = plan.left.length ? ` Left out, no way to type them: ${plan.left.join(" ")}.` : "";
    const tabs = (plan.tabs ? " Tabs became spaces." : "") + (again ? ` ${again} line break${again > 1 ? "s were" : " was"} sent again.` : "");
    notice(state.stopped ? `Stopped after ${Math.floor(100 * done / typed)}%.${left}${tabs}${home}`
                         : `Typed ${[...text].length.toLocaleString()} characters.${left}${tabs}${home}`,
           state.stopped || !!(left || tabs || home));
  }
  $("paste").onclick = async () => {
    if (pasting) { pasting.stopped = true; return; }
    try {
      await pasteText(await navigator.clipboard.readText());
    } catch (error) {
      $("paste-text").value = "";
      $("paste-dialog").showModal();
    }
  };
  $("paste-type").onclick = () => { const text = $("paste-text").value; $("paste-dialog").close(); pasteText(text); };
  addEventListener("paste", event => {
    if (document.querySelector("dialog[open]") || event.target.closest?.("input, textarea, select")) return;
    event.preventDefault();
    pasteText(event.clipboardData?.getData("text/plain") ?? "");
  });

  // ------------------------------------------------------------ touch screen

  let waitingMoves = [];
  let finger = null, at = [0, 0], touching = false;  // touching: the calculator was told
  function locate(event) {
    const bounds = lcd.getBoundingClientRect();
    const scale = (value, size, limit) => Math.max(0, Math.min(limit - 1, Math.floor(value / size * limit)));
    at = [scale(event.clientX - bounds.left, bounds.width, 320),
          scale(event.clientY - bounds.top, bounds.height, 240)];
    lcd.dataset.touch = at.join(",");
  }
  function endTouch() {
    if (finger === null) return;
    finger = null;
    if (!touching) return;
    touching = false;
    calc?.touch(...at, TOUCH.end);
    changed();
  }
  lcd.addEventListener("pointerdown", event => {
    if (!calc || isOff() || finger !== null || event.button !== 0) return;
    event.preventDefault();
    face.classList.add("pointer-focus");
    face.focus({ preventScroll: true });
    finger = event.pointerId;
    lcd.setPointerCapture(finger);
    locate(event);
    const start = [...at], moves = waitingMoves = [];
    soon(event, () => {   // with the moves made while it waited, or a quick swipe would be lost
      touching = true;
      calc.touch(...start, TOUCH.begin);
      for (const to of moves) calc.touch(...to, TOUCH.move);
      changed();
    });
  });
  lcd.addEventListener("pointermove", event => {
    if (event.pointerId !== finger) return;
    moving(event);
    if (!touching && !waiting.has(finger)) return;  // a gesture
    locate(event);
    if (!touching) { waitingMoves.push([...at]); return; }
    calc.touch(...at, TOUCH.move);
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

  // ------------------------------------------------------------ files in and out

  // Loading and saving files (transfer.js) talk to the calculator over its USB port
  // only while someone asks; the rest of the time nothing of it is plugged in.
  transfer = setupTransfer({
    $, calc: () => calc, drive: () => calc?.machine.saveDisk(), starting: () => !!booting, isOff, notice, releaseAll, changed,
    readOnly: () => readOnly === "tab" ?
      "This calculator is open in another tab, so files loaded here would not be saved. Load them in the other tab." : "",
    afterDialog: () => { face.classList.add("pointer-focus"); face.focus({ preventScroll: true }); },
    /** Press On and wait for the calculator to come back. */
    async wake() {
      tap(ON_KEY);
      for (let i = 0; i < 80 && isOff(); i++) await new Promise(resume => setTimeout(resume, 100));
      await new Promise(resume => setTimeout(resume, 1500));
    },
  });

  // ------------------------------------------------------------ settings

  const status = text => { $("settings-status").textContent = text; };
  $("speed").value = preference("speed", "auto");
  if (!$("speed").value) $("speed").value = "auto";
  $("speed").onchange = () => { remember("speed", $("speed").value); chooseSpeed(); };

  function startBoot() {
    booting = true;
    sourcePaint.fillStyle = "#000";
    sourcePaint.fillRect(0, 0, 320, 240);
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
    settings.close();
    const disk = calc.machine.saveDisk();
    install(await createMachine(disk));
    startBoot();
    changed();
  };
  $("reset").onclick = async () => {
    if (!confirm("Erase everything stored on this calculator and start over?")) return;
    settings.close();
    await saving;
    unsaved = false;
    inputAt = 0;
    try { await store("readwrite", s => s.clear()); }
    catch (error) { console.warn("Could not erase the saved calculator", error); }
    readOnly = readOnly === "tab" ? readOnly : "";
    delete stage.dataset.saved;
    install(await createMachine(null));
    startBoot();
    unsaved = false;
    inputAt = 0;
  };

  // A state file: a line of JSON, the changed page numbers, the files, the pages.
  const MAGIC = "PRIMESTATE1\n";
  $("state-save").onclick = async () => {
    try {
      status("Saving…");
      const record = await snapshot();
      const header = { build: record.build, base: record.base, size: record.size, held: record.held,
        pages: record.indexes.length, disk: record.disk.length, chunks: record.chunks, saved: record.saved };
      const file = new Blob([MAGIC, JSON.stringify(header), "\n", record.indexes, record.disk, record.pages]);
      const link = document.createElement("a");
      const day = new Date().toLocaleDateString("sv-SE");
      link.href = URL.createObjectURL(file);
      link.download = `hp-prime-${day}.primestate`;
      link.click();
      setTimeout(() => URL.revokeObjectURL(link.href), 60000);
      status("");
    } catch (error) {
      status(`The state could not be saved: ${error.message}`);
    }
  };

  async function readState(file) {
    const head = new Uint8Array(await file.slice(0, 65536).arrayBuffer());
    const text = new TextDecoder().decode(head);
    const end = text.indexOf("\n", MAGIC.length);
    if (!text.startsWith(MAGIC) || end < 0) throw new Error("This is not an HP Prime state file.");
    const header = JSON.parse(text.slice(MAGIC.length, end));
    let offset = end + 1; // the header is plain ASCII
    const { pages, disk } = header;
    if (!(Number.isInteger(pages) && pages >= 0 && pages <= 262144 &&
          Number.isInteger(disk) && disk >= 0 && offset + 4 * pages + disk <= file.size))
      throw new Error("The state file is damaged.");
    const indexes = new Uint32Array(await file.slice(offset, offset += 4 * pages).arrayBuffer());
    const userDisk = new Uint8Array(await file.slice(offset, offset += disk).arrayBuffer());
    return { ...header, indexes, disk: userDisk, pages: file.slice(offset) };
  }

  $("state-open").onclick = () => $("state-file").click();
  $("state-file").onchange = async () => {
    const file = $("state-file").files[0];
    $("state-file").value = "";
    if (!file) return;
    try {
      status("Opening…");
      const record = await readState(file);
      if (!usable(record)) throw new Error("it was saved by another version of this page");
      const next = await revive(record, await createMachine(null));
      install(next);
      settings.close();
      status("");
      booting = false;
      notice("");
      checkPower();
      paintScreen(true);
      changed();
    } catch (error) {
      status(`The state could not be opened: ${error.message}`);
    }
  };

  // ------------------------------------------------------------ start

  orientation = orientation === "landscape" ? "landscape" : "portrait";
  loadFace();
  layout();
  sourcePaint.fillStyle = "#000";
  sourcePaint.fillRect(0, 0, 320, 240);
  drawScreen();
  new ResizeObserver(layout).observe(area);
  const watchResolution = () => matchMedia(`(resolution: ${devicePixelRatio}dppx)`)
    .addEventListener("change", () => { layout(); watchResolution(); }, { once: true });
  watchResolution();

  globalThis.primeLite = {
    /** For the page's tests: where the keys are, in face pixels, and what is on the screen. */
    keys: () => keys.map(({ code, x, y, w, h }) => ({ code, x, y, w, h })),
    screen: () => screenSource.toDataURL(),
    held: () => [...pressed.keys()],
    booting: () => !!booting,
    build: payload.build,
    base: () => baseDigest,
    unsaved: () => unsaved || !!saving,
    timing: () => timing,
    machine: () => calc?.machine,
    disk: () => calc?.machine.saveDisk(),
    softKeys,
    paste: pasteText,
    files: () => transfer,
  };

  try {
    coreModule = await WebAssembly.compile(await asset("core.wasm"));
    let next = await createMachine(null);
    baseHashes = hashes(next.machine.ex.memory.buffer);
    baseDigest = digestOf(baseHashes);

    // One calculator per file: a second tab must not overwrite the first.
    if (navigator.locks) await new Promise(granted => {
      navigator.locks.request(namespace, { ifAvailable: true }, lock => {
        if (!lock) readOnly = "tab";
        granted();
        return lock ? new Promise(() => {}) : undefined;
      }).catch(() => granted());
    });

    let record = null, message = "", passing = false;
    try {
      record = await store("readonly", s => s.get("current"));
    } catch (error) {
      readOnly ||= "storage";
      message = `This browser is not letting this page store data (${error?.message || error}). ` +
        "Use Save State As in Settings to keep your work.";
    }
    let restored = false;
    if (record) {
      try {
        if (usable(record)) { next = await revive(record, next); restored = true; }
      } catch (error) {
        console.error(error);
      }
      // Another build's session, or a damaged one, is not used: the calculator starts
      // fresh and the first save replaces it. The files on its drive are a plain
      // archive that any build reads, so they come along.
      if (!restored) {
        try {
          next = await createMachine(record.disk);
          // An archive this short holds the drive and no file.
          if (record.disk.length > 18) {
            message = (usable(record) ? "The saved calculator was damaged, so it restarted."
              : "New version: the calculator restarted.") + " The files on its drive were kept.";
            passing = !usable(record); // good news need not stay over the keys
          }
        } catch (error) {
          console.error(error);
          next = await createMachine(null);
          message = "The calculator was restarted, and its saved files could not be read.";
        }
      }
    }
    if (readOnly === "tab") {
      message = "This calculator is already open in another tab. Changes made here are not saved.";
      passing = false;
    }
    install(next);
    if (restored) {
      checkPower();
      stage.dataset.saved = String(record.saved);
      paintScreen(true);
      notice(message, !!message);
    } else {
      startBoot();
      if (message) afterStart(message, !passing);
    }
    stage.dataset.running = "";
    for (const id of ["state-save", "state-open", "restart", "reset"]) $(id).disabled = false;
    requestAnimationFrame(animate);
  } catch (error) {
    console.error(error);
    notice(`The calculator could not start: ${error.message}`, true);
  }
})().catch(error => {
  console.error(error);
  const status = document.getElementById("status");
  status.textContent = `The calculator could not start: ${error.message}`;
  document.getElementById("about-link").onclick = () => document.getElementById("about").showModal();
});
