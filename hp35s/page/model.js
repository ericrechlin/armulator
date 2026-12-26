// SPDX-License-Identifier: GPL-2.0-or-later
// The HP 35s and 33s for the shared page (lite/app.js): the machine, its firmware, the dot-matrix
// display and power. What differs is MODEL, in each one's keys.js.

/** What Keyboard labels writes on each key, at most two per key. */
function keyLabels() {
  const names = { Backspace: "Bksp", Escape: "Esc", Tab: "Tab", Backquote: "`", Delete: "Del", ArrowUp: "↑", ArrowLeft: "←",
    ArrowRight: "→", ArrowDown: "↓", Home: "Home", PageUp: "PgUp", End: "End", PageDown: "PgDn", Insert: "Ins" };
  const labels = new Map();
  const add = (code, name) => {
    const list = labels.get(code) || [];
    if (list.length < 2 && !list.includes(name)) list.push(name);
    labels.set(code, list);
  };
  for (const [name, code] of Object.entries(PC_CODES))
    if (name !== "NumpadEnter") add(code, names[name] || name);
  for (const [name, code] of Object.entries(PC_CHARS))
    add(code, name === " " ? "Space" : /^[a-z]$/.test(name) ? name.toUpperCase() : name);
  for (const [name, [, code]] of Object.entries(PC_PAIRS)) add(code, name);
  return labels;
}

function createModel(host) {
  "use strict";
  const { $, payload } = host;
  // The core can also read the states written by the released 1.0 calculator.
  const compatible = build => build === payload.build ||
    MODEL.name === "35s" && build === "dafd8fd2fac657e0224cbeb2" ||
    MODEL.name === "33s" && build === "b9ccd39f77cea01ea54c4f18";
  const sourcePaint = host.screen.paint;
  // The glass is drawn from the dimension drawing of the calculator: its window is 388 by 132 units of the drawing
  // (the picture's pixels); the top 7 of them are the shade the frame casts, which the face draws, so the canvas
  // starts there and is 125 high, three times that. Positions below are the drawing's own, measured from
  // the window's top left corner (X0, Y0 in the picture).
  const K = 3, X0 = 72, Y0 = 116, CORNER = 6;
  const WIDTH = 388 * K, HEIGHT = 132 * K;
  // The characters: cell k's left edge, the dots 3 units apart across and 5.9 down, and the two lines' top rows.
  const CELL_X = k => 91 + 24.9 * k, DOT_W = 3, DOT_PITCH = 3, ROW_PITCH = 5.9, ROW_H = 5.5, LINE_Y = [145, 197];
  const INK = "#141a12", PAPER = "#b9c4ac";
  const ROM_SIZE = 0x40000, MEMORY_SIZE = ROM_SIZE + 0x3FC0;
  const GLASS_WIDTH = 70, GLASS_HEIGHT = 14, DOTS = GLASS_WIDTH * GLASS_HEIGHT, ANNUNCIATOR_COUNT = 30, RADIX_AT = DOTS + ANNUNCIATOR_COUNT, COMMA_AT = RADIX_AT + 28;
  let page = null, coreModule = null, rom = null, romId = "";

  // The speed: the setting is the processor's clock as a multiple of the real calculator's (the core says what
  // that is). At the real speed the calculator's time and the clock on the wall go at one pace.
  const FACTORS = [.25, .5, 1, 2, 4, 8, 16], REAL_SPEED = 2;
  const speed = { index: REAL_SPEED, real: 3 };     // real: the real clock in MHz, as the core gives it once it runs
  const speedFactor = () => FACTORS[speed.index];
  const speedText = index => `${+(speed.real * FACTORS[index]).toFixed(2)} MHz${index === REAL_SPEED ? " (real calculator)" : ""}`;

  // ------------------------------------------------------------ the machine

  /** The 256 KB program image out of what the user gave (the image itself or a memory file of a simulator). */
  function image(bytes) {
    if (bytes.length === MEMORY_SIZE) bytes = bytes.slice(0x3FC0);
    if (bytes.length !== ROM_SIZE) throw new Error(`This is not an HP ${MODEL.name} firmware image (it must be 262,144 bytes).`);
    return bytes;
  }
  /** A core with the firmware loaded, or an Error saying what is wrong with it. */
  async function start(bytes) {
    const core = (await WebAssembly.instantiate(coreModule, {})).exports;
    fill(core, image(bytes));
    if (core.core35s_start()) throw new Error(`This is not an HP ${MODEL.name} firmware image.`);
    return core;
  }
  function fill(core, bytes) {
    const at = core.core35s_input(bytes.length);
    new Uint8Array(core.memory.buffer, at, bytes.length).set(bytes);
  }

  // Times in the calculator's own seconds. The firmware looks at the keys at its own pace and needs a key down for
  // about 10 ms of its own time (the core's tests/timing.rs types at 20 ms down, 20 ms up), so a key stays down at least
  // HOLD and the next one waits GAP; QUIET without a key is "waiting". Because these are the calculator's seconds,
  // a slow setting stretches them on the wall clock (a quarter of the speed makes them four times as long), so they are
  // kept near what the firmware needs: they were .05 and .03, which at 4 MHz held typing to about three keys a second.
  const HOLD = .02, GAP = .02, QUIET = .5, WAKE_HOLD = .3;

  class Calculator35 {
    constructor(core) {
      Object.assign(this, { core, alive: true, off: false, last: null, events: [], since: 1, waking: false,
        shown: null, sum: "", elapsed: 0, credit: 0, tapped: false, down: new Set() });   // down: the keys that are held
      this.clock = core.core35s_clock();
      speed.real = this.clock / 1e6;
    }
    key(code, down) {
      if (down) this.down.add(code);
      else this.down.delete(code);
      if (this.off) {
        // C wakes it; another key goes to the firmware too, without waking it.
        if (code !== ON_KEY) this.events.push([code, down]);
        else if (down) this.events.push([code, true], [code, false]);
        return;
      }
      this.events.push([code, down]);
    }
    apply(code, down) {
      const value = down ? 1 : 0;
      if (code === ON_KEY) {
        this.waking = down;
        this.core.core35s_on(value);
      } else {
        const [column, row] = MATRIX[code];
        this.core.core35s_key(column, row, value);
      }
    }
    /** A calculator can be saved while a key is down, and its release is not saved: once loaded, every key is up. */
    allUp() {
      this.core.core35s_on(0);
      for (const place of MATRIX) if (place) this.core.core35s_key(...place, 0);   // C has no place of its own there
    }
    ready(down) {
      if (this.waking && !down) return this.since >= WAKE_HOLD;
      if (!down) return this.since >= HOLD;
      return this.since >= GAP;
    }
    waiting() { return !this.events.length && this.since >= QUIET; }
    /** What the glass shows: 70 by 14 dots, then the 30 annunciators. */
    display() {
      const at = this.core.core35s_display(), length = this.core.core35s_display_len();
      return new Uint8Array(this.core.memory.buffer, at, length).slice();
    }
    /** Run `seconds` of the calculator's time, in steps of up to 5 ms; returns how much of it was run. */
    run(seconds, most = 6e6, untilDelivered = false) {
      let done = 0, ran = 0;
      for (let left = seconds; left > 0 && done < most;) {
        if (this.events.length && this.ready(this.events[0][1])) {
          this.apply(...this.events.shift());
          this.since = 0;
        }
        const step = Math.max(1, Math.min(15000, Math.ceil(left * this.clock)));   // processor cycles; not past what was asked
        const before = this.core.core35s_time();
        this.core.core35s_run(step);
        const passed = Math.max(0, this.core.core35s_time() - before);
        left -= passed;
        ran += passed;
        done += step;
        this.since += passed;
        this.elapsed += passed;
        if (untilDelivered && !this.events.length) break;       // the last press or release is through: no further
      }
      this.off = !!this.core.core35s_off();
      return ran;
    }
    frame() {
      const now = performance.now();
      const passed = Math.min(now - (this.last ?? now), 100) / 1000;
      this.last = now;
      // what the wall clock gave, at the chosen speed; what a frame could not run waits for the next
      // A press or release that waits to be delivered gets the core at full speed until it is through, whatever the slider
      // says (not while the calculator is off or waking); a key that is merely held does not: the firmware's own repeat
      // runs on the real clock.
      if (this.events.length && !this.off && !this.waking) this.run(2, 6e6, true);
      // The firmware repeats a key held for about half a second of its own time, so while one is held no more than real
      // time passes, nor any that was left over: an ordinary press would repeat at the higher speeds.
      const held = this.down.size > 0 && speedFactor() > 1;
      if (held) this.credit = Math.min(this.credit, 0);
      this.credit = Math.min(this.credit + passed * (held ? 1 : speedFactor()), 2);
      if (this.credit > 0) this.credit -= this.run(this.credit);
      return passed > 0;
    }
    dispose() {}
  }

  const same = (a, b) => a && b && a.length === b.length && a.every((v, i) => v === b[i]);
  let grid = true;     // whether the lines between the dots show
  let last = null;     // the glass drawn last
  let forced = null;   // for the tests: a glass to show instead of the core's
  function paint(calc, force = false) {
    const shown = forced ?? calc.display();
    if (!force && same(shown, calc.shownDots)) return false;
    calc.shownDots = shown;
    draw(shown);
    return true;
  }

  // ------------------------------------------------------------ the glass

  // The annunciators, by the core's number, as a photograph of the calculator has them: one row along the top, each word
  // over its span [left, right] (in the picture's units), its capitals 11.5 high. The G has no span of its own: it ends
  // where RAD begins, so that both lit read GRAD.
  const WORDS = { 2: ["ALG", 125.5, 146], 3: ["RPN", 150, 171], 4: ["EQN", 175, 197], 5: ["G"], 6: ["RAD", 209, 229.5],
    7: ["0", 233, 237.8], 8: ["1", 241, 245.8], 9: ["2", 249, 253.8], 10: ["3", 257, 261.8], 11: ["4", 265, 269.8], 12: ["A..Z", 273.5, 293],
    13: ["PRGM", 296.8, 325.8], 14: ["HEX", 330.5, 351], 15: ["OCT", 354, 375], 16: ["BIN", 379.5, 397.5], 17: ["HYP", 400, 420.5] };
  /** A mark of the drawing, by the core's number; all in the picture's units. */
  const SHIFT_MARK = new Path2D(
    "M 146 46 H 596 C 643 46 681 84 681 131 V 378 C 681 425 643 463 596 463 H 146 C 99 463 61 425 61 378 V 131 C 61 84 99 46 146 46 Z " +
    "M 570 463 V 278 C 570 246 544 220 512 220 H 251.5 L 315 156.5 C 328.3 143.2 328.3 121.2 315 107.9 C 301.7 94.6 280.65 94.6 267.35 107.9 " +
    "L 118.75 256.5 L 266 404 C 279.3 417.3 300.8 417.3 314.1 404 C 327.4 390.7 327.4 369.2 314.1 355.9 L 250.5 292 H 461 " +
    "C 481.4 292 498 308.6 498 329 V 463 Z");
  function mark(c, n) {
    const arrow = (x0, y0, x1, y1, to) => {          // a thick arrow in the box, pointing "up", "down", "left" or "right"
      const w = x1 - x0, h = y1 - y0;
      c.beginPath();
      if (to === "up" || to === "down") {
        const mid = x0 + w / 2, head = h * .5, tip = to === "up" ? y0 : y1, base = to === "up" ? y0 + head : y1 - head, end = to === "up" ? y1 : y0;
        c.moveTo(mid, tip); c.lineTo(x1, base); c.lineTo(mid + w * .18, base); c.lineTo(mid + w * .18, end);
        c.lineTo(mid - w * .18, end); c.lineTo(mid - w * .18, base); c.lineTo(x0, base);
      } else {
        const mid = y0 + h / 2, head = w * .45, tip = to === "left" ? x0 : x1, base = to === "left" ? x0 + head : x1 - head, end = to === "left" ? x1 : x0;
        c.moveTo(tip, mid); c.lineTo(base, y0); c.lineTo(base, mid - h * .2); c.lineTo(end, mid - h * .2);
        c.lineTo(end, mid + h * .2); c.lineTo(base, mid + h * .2); c.lineTo(base, y1);
      }
      c.closePath(); c.fill();
    };
    // A shift key's mark, the 32SII's: a dark rounded box with the arrow cut out of it (the cut-out is the bare glass, so the
    // ink only darkens). The outline is the 32SII's own drawing, 620 by 417 units, scaled to the box; the right mark is its mirror.
    const hook = (x0, y0, x1, y1, right) => {
      c.save();
      c.translate(right ? x1 : x0, y0);
      c.scale((right ? -1 : 1) * (x1 - x0) / 620, (y1 - y0) / 417);
      c.translate(-61, -46);
      c.fill(SHIFT_MARK, "evenodd");
      c.restore();
    };
    if (n === 0) hook(75, 123, 95, 136, false);
    else if (n === 1) hook(101, 123, 121, 136, true);
    else if (n === 18) {                                   // the warning triangle: solid, its ! the bare glass
      c.beginPath(); c.moveTo(422.6, 135.8); c.lineTo(436.2, 135.8); c.lineTo(429.4, 123.6); c.closePath();
      c.rect(428.5, 127.8, 1.8, 4.3); c.rect(428.5, 133, 1.8, 1.7); c.fill("evenodd");
    } else if (n === 19) {                                 // the battery, its terminal at the left
      c.save(); c.lineWidth = 1.4; c.strokeStyle = INK; c.strokeRect(443, 125.7, 10.4, 7.8); c.restore();
      c.fillRect(440.3, 128.1, 2, 3);
    } else if (n === 20) {                                 // the small box at the left of the upper line: a B cut out of it
      // (the bare glass shows through the letter: ink only darkens, and the glass is shaded here)
      c.beginPath(); c.roundRect(75.2, 145.6, 13.8, 10.8, 2.4);
      c.moveTo(79.4, 147.5); c.lineTo(83, 147.5); c.bezierCurveTo(85.4, 147.5, 85.4, 150.8, 83.5, 150.9);
      c.bezierCurveTo(85.9, 151, 85.9, 154.6, 83.2, 154.6); c.lineTo(79.4, 154.6); c.closePath();
      c.rect(81, 148.9, 2, 1.4); c.rect(81, 151.7, 2.2, 1.5); c.fill("evenodd");
    } else if (n === 21) arrow(76, 188, 86, 196, "left");
    else if (n === 22) arrow(444, 188, 454, 196, "right");
    else if (MODEL.signs.includes(n))                      // the minus sign of a line, left of its first character
      c.fillRect(75, LINE_Y[MODEL.signs.indexOf(n)] + 3 * ROW_PITCH, 14.5, ROW_H);
    else if (n === 23 || n === 24) arrow(445, 146, 452, 156, "up");
    else if (n === 25 || n === 26) arrow(445, 163, 452, 173, "down");
  }
  /** The shadow the frame throws on the glass, as in the photograph: strongest along the top edge (the paper's light times
      about .57 there) and gone by the top 11 % of the glass, a lighter one (times about .76) along the left edge over 4 %.
      It goes on the paper, under the dots and marks. */
  function shadow(c) {
    const ease = (x0, y0, x1, y1, strength) => {
      const g = c.createLinearGradient(x0, y0, x1, y1);
      for (let i = 0; i <= 8; i++) g.addColorStop(i / 8, `rgba(24, 32, 22, ${(strength * (1 - i / 8) ** 1.1).toFixed(3)})`);
      return g;
    };
    c.save();
    c.fillStyle = ease(0, 0, 0, HEIGHT * .11, .5);
    c.fillRect(0, 0, WIDTH, HEIGHT * .11);
    c.fillStyle = ease(0, 0, WIDTH * .04, 0, .28);
    c.fillRect(0, 0, WIDTH * .04, HEIGHT);
    c.restore();
  }
  /** Draw the glass: the dots of the two lines, the radix points and the annunciators. */
  function draw(shown, c = sourcePaint) {
    last = shown;
    c.save();
    c.fillStyle = PAPER;
    c.fillRect(0, 0, WIDTH, HEIGHT);
    shadow(c);
    c.scale(K, K);
    c.translate(-X0, -Y0);
    c.fillStyle = INK;
    for (let line = 0; line < 2; line++)
      for (let cell = 0; cell < 14; cell++)
        host.dots(c, { x: CELL_X(cell), y: LINE_Y[line], columns: 5, rows: 7, pitch: [DOT_PITCH, ROW_PITCH], size: [DOT_W - .3, ROW_H], grid },
          (column, row) => shown[(line * 7 + row) * GLASS_WIDTH + cell * 5 + column]);
    const lit = n => shown[DOTS + n];
    // the radix point: a round dot at the foot of the line, after the digit
    for (let line = 0; line < 2; line++)
      for (let cell = 0; cell < 14; cell++)
        if (shown[RADIX_AT + line * 14 + cell]) {
          const cx = CELL_X(cell) + 19, cy = LINE_Y[line] + 6 * ROW_PITCH + ROW_H / 2 - .5;
          c.beginPath();
          c.arc(cx, cy, 1.9, 0, 2 * Math.PI);
          c.fill();
          if (shown[COMMA_AT + line * 14 + cell]) {            // a comma: the point with a tail below it, a little to the left
            c.save();                                              // traced from the photograph: a round point and, a hair below it, an upright tail that ends in a short hook to the left
            c.lineCap = "round"; c.lineJoin = "round"; c.lineWidth = 2; c.strokeStyle = INK;
            c.beginPath(); c.moveTo(cx - .3, cy + 3); c.lineTo(cx - .4, cy + 4.6); c.quadraticCurveTo(cx - .5, cy + 5.8, cx - 2, cy + 6.3); c.stroke();
            c.restore();
          }
        }
    c.textBaseline = "alphabetic";
    c.font = 'bold 16px Arial, "Liberation Sans", Helvetica, sans-serif';
    c.textAlign = "left";
    // (every word is scaled to its span: one width of letter whatever the computer's font is)
    const word = (text, at, wide) => {
      c.save(); c.translate(at, 136); c.scale(wide / c.measureText(text).width, 1); c.fillText(text, 0, 0); c.restore();
    };
    for (const [n, [text, left, right]] of Object.entries(WORDS)) {
      if (!lit(Number(n))) continue;
      if (text === "G") {
        const wide = c.measureText(text).width * (WORDS[6][2] - WORDS[6][1]) / c.measureText("RAD").width;
        word(text, WORDS[6][1] - wide, wide);
      } else word(text, left, right - left);
    }
    for (const n of [0, 1, 18, 19, 20, 21, 22, 23, 25, ...MODEL.signs]) if (lit(n) || (n === 23 && lit(24)) || (n === 25 && lit(26))) mark(c, n);
    c.restore();
  }
  /** The text of a glass line, read back through the firmware's own font (for the tests). */
  function textOf(shown, line) {
    let text = shown[DOTS + MODEL.signs[line]] ? "-" : "";
    for (let cell = 0; cell < 14; cell++) {
      const columns = [];
      for (let j = 0; j < 5; j++) {
        let value = 0;
        for (let r = 0; r < 7; r++) if (shown[(line * 7 + r) * GLASS_WIDTH + cell * 5 + j]) value |= 1 << (6 - r);
        columns.push(value);
      }
      text += columns.every(v => !v) ? " " : MODEL.character(rom, columns);
    }
    return text.trimEnd();
  }

  // ------------------------------------------------------------ the firmware

  /** FNV-1a: enough to tell one image from another. */
  function identify(bytes) {
    let hash = 2166136261;
    for (let i = 0; i < bytes.length; i++) hash = Math.imul(hash ^ bytes[i], 16777619) >>> 0;
    return `${bytes.length}-${hash.toString(16)}`;
  }
  const storedRom = () => host.store("readonly", s => s.get("rom")).catch(() => null);
  const keepRom = bytes => host.store("readwrite", s => s.put(bytes, "rom"));
  const included = () => payload.files["rom.bin"] ? host.asset("rom.bin") : null;

  let chosen = null;  // resolves load() when it waits for a file
  async function take(file) {
    if (!file) return;
    const say = text => { $("loader-status").textContent = text; if (rom) page.notice(text, !!text); };
    try {
      say(`Reading ${file.name}…`);
      const data = new Uint8Array(await file.arrayBuffer());
      if (page.isState(data)) {
        if (!rom) throw new Error("This is a saved calculator. Choose the firmware first, then drop it here again.");
        say("");
        await page.dropState(file);
        return;
      }
      const bytes = image(data);
      await start(bytes);
      say("");
      if (!rom) {
        await keepRom(bytes).catch(() => page.notice(
          "This browser would not keep the firmware: it will ask for it again next time."));
        chosen?.(bytes);
      } else if (identify(bytes) !== romId && confirm("Start over with this firmware? The calculator's memory will be erased.")) {
        await keepRom(bytes);
        page.startOver();
      }
    } catch (error) {
      say(error.message);
    }
  }

  function listen() {
    const carriesFiles = event => [...event.dataTransfer?.types ?? []].includes("Files");
    addEventListener("dragover", event => { if (carriesFiles(event)) event.preventDefault(); });
    addEventListener("drop", event => {
      if (!carriesFiles(event)) return;
      event.preventDefault();
      take(event.dataTransfer.files[0]);
    });
    for (const id of ["rom-choose", "rom-load"]) $(id).onclick = () => $("rom-file").click();
    $("rom-file").onchange = () => {
      const file = $("rom-file").files[0];
      $("rom-file").value = "";
      $("settings").close();
      take(file);
    };
    $("rom-included").onclick = async () => {
      if (!confirm("Go back to the firmware that came with this page? The calculator's memory will be erased.")) return;
      await host.store("readwrite", s => s.delete("rom"));
      page.startOver();
    };
  }

  // A state file: a line of JSON and the core's state.
  const MAGIC = `HP${MODEL.name.toUpperCase()}STATE1\n`;
  async function readState(file) {
    const data = new Uint8Array(await file.arrayBuffer()), decoder = new TextDecoder();
    const end = data.indexOf(10, MAGIC.length);
    if (decoder.decode(data.subarray(0, MAGIC.length)) !== MAGIC || end < 0)
      throw new Error("this is not a saved state of this calculator");
    const header = JSON.parse(decoder.decode(data.subarray(MAGIC.length, end)));
    return { format: 1, build: header.build, rom: header.rom, saved: header.saved, state: data.slice(end + 1) };
  }

  // ------------------------------------------------------- stack and registers

  let open = false, readAt = 0, drawn = null, given = null;   // given: a report in place of the core's, for the tests
  const SECTIONS = [["stack", "Stack"], ["state", "State"], ["register", "Variables"], ["statistics", "Statistics"], ["flag", "Flags"]];

  function report(calc) {
    if (given !== null) return given;
    const at = calc.core.core35s_memory(), length = calc.core.core35s_memory_len();
    return new TextDecoder().decode(new Uint8Array(calc.core.memory.buffer, at, length).slice());
  }

  function element(tag, text) {
    const made = document.createElement(tag);
    if (text !== undefined) made.textContent = text;
    return made;
  }

  /** Fill the panel from the calculator, at most a few times a second and only when it changed. */
  function refreshPanel(calc, now = false) {
    if (!open || !calc || !now && performance.now() - readAt < 200) return;
    readAt = performance.now();
    const text = report(calc);
    if (text === drawn) return;
    drawn = text;
    const items = text.split("\n").filter(Boolean).map(line => line.split("\t"));
    const body = $("memory-body");
    body.textContent = "";
    $("memory-note").hidden = items.length > 0;
    $("memory-note").textContent = "The calculator's memory cannot be read yet.";
    for (const [wanted, heading] of SECTIONS) {
      const rows = items.filter(item => item[0] === wanted);
      if (!rows.length) continue;
      const table = element("table");
      for (const [, name, value] of rows) {
        const row = table.insertRow();
        row.append(element("th", name), element("td", value ?? ""));
      }
      body.append(element("h3", heading), table);
    }
  }

  function showPanel() {
    open = !open;
    $("memory-panel").hidden = !open;
    $("memory-button").setAttribute("aria-pressed", String(open));
    drawn = null;
    refreshPanel(host.calc(), true);
  }

  // ------------------------------------------------------------ the model

  return {
    namespace: `${MODEL.name}-lite`,
    screen: [WIDTH, HEIGHT],
    areaScaled: true,
    /** The glass has rounded corners, all four alike: the drawing's opening has a radius of CORNER units. */
    placed() {
      const lcd = $("lcd");
      lcd.style.borderRadius = `${(CORNER * lcd.getBoundingClientRect().width / 388).toFixed(2)}px`;
    },
    face: MODEL.name,
    stateName: `hp-${MODEL.name}`,
    stateExtension: `${MODEL.name}state`,
    crashMessage: "The calculator stopped with an error. Reload the page to start it again.",
    keysWhileOff: true,
    // Reset is the calculator's own OFF and ON: a restart of the processor would lose what is stored, and C alone
    // clears X. A running program takes no OFF: the C of it stops the program.
    resetQuestion: "Reset the calculator? This switches it off and on again with its own keys, which stops a running " +
      "program, SOLVE or integration. What it has stored is kept, the stack included.",
    async reset(calc) {
      const later = ms => new Promise(done => setTimeout(done, ms));
      const tap = code => { calc.key(code, true); calc.key(code, false); };
      const until = async good => { for (let i = 0; i < 100 && !good(); i++) await later(100); };
      if (!calc.off) {
        // Annunciator 0 is a pending yellow shift, which another press would cancel.
        if (!calc.display()[DOTS]) tap(SHIFT_KEY);
        tap(ON_KEY);
        await until(() => calc.off || (!calc.events.length && calc.since > 1));
      }
      if (calc.off) {
        tap(ON_KEY);
        await until(() => !calc.off);
      }
      return calc;
    },

    async load() {
      listen();
      $("memory-button").onclick = showPanel;
      $("memory-close").onclick = () => { showPanel(); $("face").focus(); };
      coreModule = await WebAssembly.compile(await host.asset("core.wasm"));
      let bytes = await storedRom() ?? await included();
      if (!bytes) {
        page.notice("");
        $("loader").hidden = false;
        bytes = await new Promise(resolve => { chosen = resolve; });
      }
      $("loader").hidden = true;
      rom = image(bytes);
      romId = identify(rom);
      $("rom-included").hidden = !payload.files["rom.bin"];
    },
    create: async () => {
      const calc = new Calculator35(await start(rom));
      $("speed-value").textContent = speedText(speed.index);
      return calc;
    },
    /** The start: MODEL.boot's cycles, then for a firmware that waits at a message (the 35s's MEMORY CLEAR) a tap on C. */
    boot(calc) {
      const after = MODEL.boot.cycles / calc.clock;
      calc.run(.5);
      if (MODEL.boot.tap && calc.elapsed >= after && !calc.tapped) {
        calc.tapped = true;
        calc.key(ON_KEY, true);
        calc.key(ON_KEY, false);
      }
      const shown = paint(calc);
      return { shown, done: (calc.tapped || !MODEL.boot.tap) && calc.elapsed >= after + MODEL.boot.settle && !calc.events.length };
    },
    paint,
    redraw: c => draw(last, c),
    dots: [DOT_PITCH * K, ROW_PITCH * K],
    zoom: "smart",
    blank: () => PAPER,
    /** The glass with nothing on it, off, waking or starting: the paper and the frame's shadow, which is physical. */
    clear(c) { c.save(); c.fillStyle = PAPER; c.fillRect(0, 0, WIDTH, HEIGHT); shadow(c); c.restore(); },
    off: calc => calc.off,
    frame(calc) {
      const ran = calc.frame();
      refreshPanel(calc);
      return ran;
    },
    powered(on) {
      page.notice(on ? "" : "The calculator is off. Press C.", !on);
    },
    version: () => 0,
    waiting: calc => calc.waiting(),

    async snapshot(calc) {
      const at = calc.core.core35s_save(), length = calc.core.core35s_saved_len();
      const state = new Uint8Array(calc.core.memory.buffer, at, length).slice();
      return { format: 1, build: payload.build, rom: romId, saved: Date.now(), state };
    },
    usable: record => record.format === 1 && compatible(record.build) && record.rom === romId && !!record.state,
    /** What a compatible saved calculator needs and does not find here, or "". */
    otherRom: record => compatible(record.build) && record.rom !== romId ? "firmware" : "",
    async revive(record, calc) {
      fill(calc.core, record.state);
      if (calc.core.core35s_load() !== 0) throw new Error("the saved memory does not fit this calculator");
      calc.allUp();
      calc.run(1);
      calc.elapsed = 99;
      calc.tapped = true;
      return calc;
    },
    writeState: record => new Blob([MAGIC, JSON.stringify({ build: record.build, rom: record.rom, saved: record.saved }), "\n", record.state]),
    readState,
    size: record => record.state.length,
    files: () => null,
    holdsFiles: () => false,

    // A held backspace or arrow is a held key for the calculator, which repeats it itself (after about half a second, then
    // several a second); the computer's repeat as one slow tap each gave one a second.
    repeats: () => false,
    mayRepeat: calc => !calc.events.length,

    setup(given_) {
      page = given_;
      // The lines between the dots, as the glass has them; without them the dots run together.
      grid = $("grid").checked = page.preference("grid", "1") === "1";
      $("grid").onchange = () => {
        grid = $("grid").checked;
        page.remember("grid", grid ? "1" : "0");
        if (host.calc()) page.paintScreen(true);
      };
      const saved = Number(page.preference("speed", String(REAL_SPEED)));
      speed.index = Number.isInteger(saved) && saved >= 0 && saved < FACTORS.length ? saved : REAL_SPEED;
      const slider = $("speed"), shown = $("speed-value");
      slider.max = String(FACTORS.length - 1);
      slider.value = String(speed.index);
      shown.textContent = speedText(speed.index);
      slider.oninput = () => {
        speed.index = Number(slider.value);
        shown.textContent = speedText(speed.index);
        page.remember("speed", String(speed.index));
      };
    },
    hooks: () => ({
      press: code => page.tap(code),
      memory: text => { given = text; refreshPanel(host.calc(), true); },
      /** A line of the glass (0 upper, 1 lower) as text, read through the firmware's font. */
      text: line => { const calc = host.calc(); return calc ? textOf(calc.display(), line) : null; },
      /** The lit annunciators, as the core numbers them. */
      annunciators: () => {
        const shown = host.calc()?.display();
        return shown ? [...shown.subarray(DOTS, RADIX_AT)].flatMap((v, n) => v ? [n] : []) : null;
      },
      /** The radix marks that are lit, as "line,cell". */
      radix: () => {
        const shown = host.calc()?.display();
        return shown ? [...shown.subarray(RADIX_AT, COMMA_AT)].flatMap((v, n) => v ? [`${Math.floor(n / 14)},${n % 14}`] : []) : null;
      },
      /** The marks of a line (0 upper, 1 lower), one character a cell: "p" a point, "c" a comma, "." none. */
      marks: line => {
        const shown = host.calc()?.display();
        return shown && Array.from({ length: 14 }, (_, cell) => shown[COMMA_AT + line * 14 + cell] ? "c" : shown[RADIX_AT + line * 14 + cell] ? "p" : ".").join("");
      },
      /** The dots as 14 strings of 70 characters. */
      dots: () => {
        const shown = host.calc()?.display();
        return shown && Array.from({ length: GLASS_HEIGHT }, (_, y) => [...shown.subarray(y * GLASS_WIDTH, (y + 1) * GLASS_WIDTH)].join(""));
      },
      /** Show these dots (a 70 x 14 string of 0 and 1), annunciators (their numbers) and radix marks (0 to 27) and their comma tails (0 to 27) instead of the core's; null gives the glass back. */
      glass: (dots, lit, radix = [], commas = []) => {
        if (!dots) forced = null;
        else {
          forced = new Uint8Array(COMMA_AT + 28);
          for (let i = 0; i < dots.length; i++) forced[i] = dots[i] === "1" ? 1 : 0;
          for (const n of lit) forced[DOTS + n] = 1;
          for (const n of radix) forced[RADIX_AT + n] = 1;
          for (const n of commas) forced[COMMA_AT + n] = 1;
        }
        paint(host.calc(), true);
        page.paintScreen(true);
      },
      /** Seconds of the calculator's own time since it was switched on. */
      time: () => host.calc()?.core.core35s_time(),
      /** The processor's clock in MHz and how many seconds of the calculator's time pass in one on the wall. */
      speed: () => ({ mhz: +(speed.real * FACTORS[speed.index]).toFixed(2), factor: speedFactor() }),
      waiting: () => !!host.calc()?.waiting(),
      off: () => !!host.calc()?.off,
    }),
  };
}
