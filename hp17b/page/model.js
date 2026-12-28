// SPDX-License-Identifier: GPL-2.0-or-later
// HP 17bII+ for the shared Lite page.
function createModel(host) {
  "use strict";
  const { $, payload } = host;
  const K = 3, W = 564 * K, H = 166 * K, PAPER = "#b9c4ac", INK = "#141a12";
  const COLS = 131, DOTS = COLS * 16;
  const PAST_DUE = 4;   // the firmware's state of an appointment that nobody answered
  const SPEEDS = [.25, .5, 1, 2, 4, 8, 16];
  let speed = 2;
  const MAGIC = "HP17BIISTATE1\n";
  let page, paste, output, module, rom, last, grid = true;
  // Annunciators above the dot matrix, in the same units as the LCD.
  function marks(c, shown) {
    c.save();
    c.lineWidth = 2.6;
    c.strokeStyle = INK;
    c.lineJoin = "round";
    if (shown[DOTS]) c.fill(new Path2D("M5 30L11 15L17 30ZM14 15H26L20 30Z"));
    if (shown[DOTS + 1]) c.fill(new Path2D("M24 31H49V21H43L52 11L61 21H55V34Q55 37 52 37H24Z"));
    if (shown[DOTS + 2]) {
      c.stroke(new Path2D("M92 23V14H112V23M92 33H88V22H116V33H112M92 28H112V38H92Z"));
      c.fillRect(108, 24, 4, 2);
    }
    if (shown[DOTS + 3]) {
      c.stroke(new Path2D("M166 12Q152 25 166 38M171 17Q163 25 171 33M184 17Q192 25 184 33M189 12Q203 25 189 38"));
      c.fill(new Path2D("M178 18L183 25L178 32L173 25Z"));
    }
    if (shown[DOTS + 4]) {
      c.strokeRect(496, 17, 29, 16);
      c.fillRect(525, 21, 4, 8);
      c.fillRect(500, 20, 4, 10);
    }
    if (shown[DOTS + 5] || shown[DOTS + 6]) {
      c.font = "bold 18px sans-serif";
      if (shown[DOTS + 5]) c.fillText("G", 397, 34);
      if (shown[DOTS + 6]) c.fillText("RAD", 415, 34);
    }
    c.restore();
  }

  function glass(c, shown) {
    c.save();
    c.fillStyle = PAPER;
    c.fillRect(0, 0, W, H);
    const shade = (x, y, opacity) => {
      const g = c.createLinearGradient(0, 0, x, y);
      g.addColorStop(0, `rgba(18,26,18,${opacity})`);
      g.addColorStop(1, "rgba(18,26,18,0)");
      c.fillStyle = g;
      c.fillRect(0, 0, x || W, y || H);
    };
    shade(0, 12 * K, .6);
    shade(15 * K, 0, .42);
    if (shown) {
      c.scale(K, K);
      c.fillStyle = INK;
      marks(c, shown);
      // Menu labels start one dot below the second text line. Keep row
      // eight too: TOTAL and the Solver use both full character rows.
      host.dots(c, { x: 16, y: 52, columns: COLS, rows: 16, pitch: [4.06, 6.2],
        size: [3.76, 5.86], grid }, (x, y) => shown[y * COLS + x]);
    }
    c.restore();
  }

  // The firmware uses its own five-column glyphs for the calculator line.
  // Read those same dots back for the page checks, ignoring the blinking cursor.
  function text(shown, row) {
    let result = "";
    for (let cell = 0; cell < 22; ++cell) {
      const cols = Array.from({ length: 5 }, (_, i) => {
        let bits = 0;
        for (let y = 0; y < 8; y++) bits |= shown[(row + y) * COLS + 6 * cell + i] << y;
        return bits;
      });
      if (cols.every(b => b === 0 || b === 127 || b === 255) && cols.every(b => b === cols[0])) { result += " "; continue; }
      let glyph = "?";
      for (let c = 33; c <= 95; ++c) {
        const index = 0x3e2cf + 2 * rom[0x3e7a9 + c - 30];
        const at = 0x34000 + rom[index] + 256 * rom[index + 1];
        if (cols.every((b, i) => b === rom[at + i])) { glyph = String.fromCharCode(c); break; }
      }
      result += glyph;
    }
    return result.trim();
  }

  function paint(calc, force = false) {
    const shown = calc.display();
    const { touch } = host.screen;
    if (force || !last) touch(0, 0, W, H);
    else {
      // The dots that changed, with a margin for their soft edges; an annunciator can be anywhere.
      let left = COLS, right = -1, top = 16, bottom = -1;
      for (let i = 0; i < DOTS; i++) if (shown[i] !== last[i]) {
        const x = i % COLS, y = (i - x) / COLS;
        left = Math.min(left, x); right = Math.max(right, x);
        top = Math.min(top, y); bottom = Math.max(bottom, y);
      }
      if (shown.some((b, i) => i >= DOTS && b !== last[i])) touch(0, 0, W, H);
      else if (right < 0) return false;
      else touch(K * (16 + 4.06 * left) - 3, K * (52 + 6.2 * top) - 3, K * 4.06 * (right + 1 - left) + 6, K * 6.2 * (bottom + 1 - top) + 6);
    }
    last = shown;
    glass(host.screen.paint, shown);
    return true;
  }

  function fill(core, bytes) {
    const at = core.input(bytes.length);
    new Uint8Array(core.memory.buffer, at, bytes.length).set(bytes);
  }

  /** The computer's local date and time, in milliseconds, as if they were UTC. */
  const localTime = () => {
    const now = new Date();
    return Date.UTC(now.getFullYear(), now.getMonth(), now.getDate(), now.getHours(), now.getMinutes(), now.getSeconds(),
      now.getMilliseconds());
  };
  const MINUTE = 60000;

  class Calculator {
    constructor(core) {
      this.core = core;
      this.clock = core.clock();
      this.queue = [];
      this.delay = 0;
      this.last = null;
      this.alive = true;
      this.off = false;
      this.started = false;
      this.down = new Set();   // the keys that are held
      this.used = false;       // a new one that nobody has touched is not worth saving
      this.pace = 1;
    }
    key(code, down) {
      this.used = true;
      if (down) this.down.add(code);
      else this.down.delete(code);
      this.queue.push([code, down]);
    }
    /** How long a press or a release takes to reach the firmware, in processor cycles. */
    pause(code, down) { return Math.round(this.clock * (down && code === ON_KEY ? .17 : .065)); }
    /** A new calculator waits at this screen, and the first key of a paste could choose for the user. */
    asksLanguage() { return text(this.display(), 0) === "SELECT LANGUAGE"; }
    shifted() { return !!this.display()[DOTS + 1]; }
    display() {
      const at = this.core.display();
      return new Uint8Array(this.core.memory.buffer, at, DOTS + 7).slice();
    }
    /** The firmware's clock, and its ten appointments, 44 bytes each. The first byte is the state. */
    time() {
      const at = this.core.time(), bytes = new Uint8Array(this.core.memory.buffer, at, this.core.size()).slice();
      const [century, year, month, day, hour, minute, second] = bytes.subarray(3);
      const set = bytes[11] | bytes[12] << 8, list = bytes.subarray(13);
      const states = Array.from({ length: 10 }, (_, i) => set >> i & 1 ? list[44 * i] : PAST_DUE);
      return {
        idle: !!bytes[0],
        shown: Date.UTC(100 * century + year, month - 1, day, hour, minute, second, bytes[1] | bytes[2] << 8),
        appointments: String([set, ...list]),
        // One that is set and not past due waits, or it rings.
        waits: states.some(state => state !== PAST_DUE),
        rings: states.some(state => state === 2 || state === 3),
        left: 1000 * bytes[10],   // milliseconds until those that ring are past due
      };
    }
    setTime(time) {
      const at = new Date(time), year = at.getUTCFullYear();
      fill(this.core, [Math.floor(year / 100), year % 100, at.getUTCMonth() + 1, at.getUTCDate(),
        at.getUTCHours(), at.getUTCMinutes(), at.getUTCSeconds()]);
      return !!this.core.set_time(at.getUTCMilliseconds());
    }
    /**
     * Put the clock on the computer's time when it has another. The firmware counts it up itself, so that is so only
     * after a pause, a held key at a high speed, or a change of the computer's time. The core refuses it in the middle
     * of a calculation; then it is done when that is over.
     */
    keepTime() {
      if (!this.started || this.queue.length || this.delay > 0) return false;
      const { idle, shown, waits, rings, left } = this.time(), now = localTime();
      if (!idle || Math.abs(now - shown) < 250) return false;
      // An appointment of the present minute rings. One of an earlier minute has rung for its 20 seconds unseen, as on
      // a calculator that was switched off, and is past due, also when it had begun to ring before the pause. Let the
      // firmware do that now, in silence, from the start of a minute, so that the next one is not reached.
      const start = time => Math.floor(time / MINUTE) * MINUTE, before = start(now) - MINUTE;
      const unseen = waits && before > shown;
      if (unseen || rings && (now - shown >= left || start(now) > shown)) {
        this.setTime(unseen ? before : start(shown));
        this.core.pace(1 / 16);
        let state, steps = 0;
        do {
          if (this.core.run(this.clock / 10)) throw new Error("The calculator stopped.");
          state = this.time();
        } while ((state.rings || !state.idle) && ++steps < 200);
        this.core.output();
        this.core.pace(this.pace);
        this.off = !!this.core.off();
      }
      this.setTime(localTime());
      return true;
    }
    run(cycles) {
      while (cycles > 0) {
        if (this.delay <= 0 && this.queue.length) {
          const [code, down] = this.queue.shift();
          this.core.key(code, Number(down));
          this.delay = this.pause(code, down);
        }
        const step = this.delay > 0 ? Math.min(cycles, this.delay) : cycles;
        if (this.core.run(step)) throw new Error("The calculator stopped.");
        this.delay = Math.max(0, this.delay - step);
        cycles -= step;
      }
      this.off = !!this.core.off();
      const at = this.core.output();
      if (at && this.started) output(new Uint8Array(this.core.memory.buffer, at, this.core.size()));
    }
    frame() {
      const now = performance.now();
      const delta = Math.min(now - (this.last ?? now), 250);
      this.last = now;
      // The clock's timer keeps real time at every speed. The processor and the other timers
      // run together. Key delays stay in processor cycles and beeper periods in crystal ticks.
      let cycles = Math.round(this.clock * delta * SPEEDS[speed] / 1000), pace = SPEEDS[speed];
      // The firmware repeats a key held for about half a second of its own
      // time. Once what was typed is through, a held key gets real time, or
      // an ordinary press would repeat at the higher speeds.
      if (this.down.size && SPEEDS[speed] > 1) {
        const typed = Math.min(cycles, this.queue.reduce((sum, key) => sum + this.pause(...key), this.delay));
        if (typed < cycles) pace = 1;
        cycles = typed + Math.round((cycles - typed) / SPEEDS[speed]);
      }
      if (this.pace !== pace) this.core.pace(this.pace = pace);
      this.run(cycles);
      this.keepTime();
      return delta > 0;
    }
    dispose() {}
  }

  /** Over all that is saved, so that a file with even one changed bit is refused and not a wrong number recalled. */
  function checksum({ format, build, saved, queue, delay, state }) {
    let hash = 2166136261;
    for (const part of [new TextEncoder().encode(JSON.stringify([format, build, saved, queue, delay])), state])
      for (const byte of part) hash = Math.imul(hash ^ byte, 16777619) >>> 0;
    return hash;
  }
  const intact = record => record.state instanceof Uint8Array && record.sum === checksum(record);

  // Keep pending taps with the processor state, including a release still
  // waiting for the end of the firmware's debounce interval.
  function snapshot(calc, pressed = []) {
    const at = calc.core.save();
    const state = new Uint8Array(calc.core.memory.buffer, at, calc.core.size()).slice();
    const queue = calc.queue.map(([code, down]) => [code, down]);
    for (const code of pressed) queue.push([code, false]);
    const record = { format: 1, build: payload.build, saved: Date.now(), state, queue, delay: calc.delay };
    return { ...record, sum: checksum(record) };
  }
  function writeState({ state, ...header }) {
    return new Blob([MAGIC, JSON.stringify(header), "\n", state]);
  }
  async function readState(file) {
    if (file.size > 1024 * 1024) throw new Error("the state file is too large");
    const bytes = new Uint8Array(await file.arrayBuffer()), decoder = new TextDecoder();
    const end = bytes.indexOf(10, MAGIC.length);
    if (end < 0 || decoder.decode(bytes.subarray(0, MAGIC.length)) !== MAGIC)
      throw new Error("this is not an HP 17bII+ state");
    let record = {};
    try {
      const { format, build, saved, queue, delay, sum } = JSON.parse(decoder.decode(bytes.subarray(MAGIC.length, end)));
      record = { format, build, saved, queue, delay, sum, state: bytes.slice(end + 1) };
    } catch { /* it is damaged */ }
    if (!intact(record)) throw new Error("the file is damaged");
    return record;
  }

  return {
    namespace: "17b-lite", face: "17b", stateName: "hp-17b", stateExtension: "17bstate",
    screen: [W, H], dots: [4.06 * K, 6.2 * K],
    areaScaled: true,
    blank: () => PAPER, clear: c => glass(c, null), redraw: c => glass(c, last), paint,
    /** The key of the menu label at this place on the glass. A label is a dark block of 21 by 7 dots. */
    labelAt(calc, x, y) {
      const column = (x / K - 16) / 4.06, row = (y / K - 52) / 6.2, slot = Math.floor(column / 22);
      if (row < 9 || row >= 16 || slot < 0 || slot > 5 || column >= COLS) return undefined;
      // Its edge is dark, except where the tilde of ESPAÑ meets the top.
      const at = 9 * COLS + 22 * slot, shown = calc.display();
      for (let i = 0; i < 21; i++) if (!shown[at + 6 * COLS + i]) return undefined;
      for (let y = 0; y < 6; y++) if (!shown[at + y * COLS] || !shown[at + y * COLS + 20]) return undefined;
      return slot;
    },
    placed() { $("lcd").style.borderRadius = `${8 * $("lcd").getBoundingClientRect().width / 564}px`; },
    async load() {
      module = await WebAssembly.compile(await host.asset("core.wasm"));
      rom = await host.asset("rom.bin");
    },
    async create() {
      const core = (await WebAssembly.instantiate(module, {})).exports;
      fill(core, rom);
      if (core.start()) throw new Error("Wrong HP 17bII+ firmware.");
      return new Calculator(core);
    },
    boot(calc) {
      // To the screen where a new calculator waits for a language.
      if (!calc.started) calc.run(4 * calc.clock);
      calc.started = true;
      return { shown: paint(calc, true), done: true };
    },
    frame: calc => calc.frame(),
    off: calc => calc.off,
    keysWhileOff: true,
    powered(on) { page.notice(on ? "" : "The calculator is off. Press ON.", !on); },
    // An appointment can ring, become past due or be answered after the last save: that is saved, too.
    version: calc => calc.used ? calc.time().appointments : "",
    // Before the first picture, so that it shows the right time.
    installed(calc) { if (calc.keepTime()) calc.run(calc.clock / 20); },
    waiting: calc => !calc.queue.length && !calc.delay,
    snapshot, writeState, readState, size: record => record.state.length,
    // Correcting the printer's use of the beeper left the first 1.1 save format unchanged.
    usable: record => record.format === 1 && (record.build === payload.build || record.build === "5a4e6af3c21152ea17115c3c") &&
      record.state instanceof Uint8Array,
    async revive(record, calc) {
      if (!intact(record)) throw new Error("the saved calculator is damaged");
      if (!Number.isInteger(record.delay) || record.delay < 0 || record.delay > calc.clock ||
          !Array.isArray(record.queue) || record.queue.length > 20000 ||
          !record.queue.every(t => Array.isArray(t) && Number.isInteger(t[0]) && t[0] >= 0 && t[0] < 37 && typeof t[1] === "boolean"))
        throw new Error("the saved keyboard data is invalid");
      fill(calc.core, record.state);
      if (calc.core.load()) throw new Error("the saved memory does not fit this calculator");
      calc.queue = record.queue.slice();
      calc.delay = record.delay;
      calc.started = calc.used = true;
      calc.off = !!calc.core.off();
      return calc;
    },
    files: () => null, holdsFiles: () => false,
    repeats: () => false, mayRepeat: () => false,
    crashMessage: "The calculator stopped. Reload the page to start it again.",
    resetQuestion: "Switch the calculator off and back on? This keeps stored numbers, lists and equations.",
    reset(calc) {
      paste.cancel();
      page.releaseAll();
      const tap = code => { calc.key(code, true); calc.key(code, false); };
      calc.run(calc.clock / 2);
      if (!calc.off) {
        if (!calc.shifted()) tap(SHIFT_KEY);
        tap(ON_KEY);
        calc.run(calc.clock);
      }
      if (calc.off) { tap(ON_KEY); calc.run(calc.clock); }
      return calc;
    },
    cancel() { paste?.cancel(); },
    setup(given) {
      document.body.addEventListener("dragover", event => {
        if (event.dataTransfer?.types.includes("Files")) event.preventDefault();
      });
      document.body.addEventListener("drop", event => {
        const file = event.dataTransfer?.files[0];
        if (!file) return;
        event.preventDefault();
        page.dropState(file);
      });
      page = given;
      paste = setupPaste(host, page);
      output = setupOutput(host, page);
      const slider = $("speed");
      const saved = page.preference("speed", "2");
      slider.value = /^[0-6]$/.test(saved) ? saved : "2";
      const update = () => {
        speed = +slider.value;
        $("speed-value").textContent = SPEEDS[speed] === 1 ? "1× real time" : SPEEDS[speed] + "×";
      };
      update();
      slider.oninput = () => { update(); page.remember("speed", slider.value); };
      grid = $("grid").checked = page.preference("grid", "1") === "1";
      $("grid").onchange = () => {
        grid = $("grid").checked;
        page.remember("grid", grid ? "1" : "0");
        page.paintScreen(true);
      };
    },
    hooks: () => ({
      press: code => page.tap(code),
      paste: text => paste.type(text),
      text: (row = 0) => text(host.calc().display(), row ? 8 : 0),
      dots: () => {
        const d = host.calc().display();
        return Array.from({ length: 16 }, (_, y) => d.slice(y * COLS, (y + 1) * COLS).join(""));
      },
      annunciators: () => Array.from(host.calc().display().slice(DOTS)),
      waiting: () => !!host.calc() && !host.calc().queue.length && !host.calc().delay,
      off: () => host.calc().off,
    }),
  };
}
