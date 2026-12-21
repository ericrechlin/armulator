// SPDX-License-Identifier: GPL-2.0-or-later
// The HP 35s for the shared page (lite/app.js): the machine, its firmware, the dot-matrix
// display and power.
function createModel(host) {
  "use strict";
  const { $, payload } = host;
  const sourcePaint = host.screen.paint;
  // The glass, in dots of 14 units: 14 characters of 5 dots and a gap (84 columns), and 22 rows: a strip for
  // the annunciators, the two lines of 7 dots with a gap between, and a margin.
  const DOT = 14, COLUMNS = 84, ROWS = 22;
  const WIDTH = COLUMNS * DOT, HEIGHT = ROWS * DOT;
  // A character cell is CELL wide: five dots a little narrower than they are tall, and the rest is the gap
  // between cells, in which the radix point stands.
  const CELL = 6 * DOT, PITCH = DOT * 12 / 14;
  const INK = "#141a12", PAPER = "#b9c4ac";
  const ROM_SIZE = 0x40000, MEMORY_SIZE = ROM_SIZE + 0x3FC0, FONT = 0x40EB;
  const GLASS_WIDTH = 70, GLASS_HEIGHT = 14, DOTS = GLASS_WIDTH * GLASS_HEIGHT, ANNUNCIATOR_COUNT = 30, RADIX_AT = DOTS + ANNUNCIATOR_COUNT;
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
    if (bytes.length !== ROM_SIZE) throw new Error("This is not an HP 35s firmware image (it must be 262,144 bytes).");
    return bytes;
  }
  /** A core with the firmware loaded, or an Error saying what is wrong with it. */
  async function start(bytes) {
    const core = (await WebAssembly.instantiate(coreModule, {})).exports;
    fill(core, image(bytes));
    if (core.core35s_start()) throw new Error("This is not an HP 35s firmware image.");
    return core;
  }
  function fill(core, bytes) {
    const at = core.core35s_input(bytes.length);
    new Uint8Array(core.memory.buffer, at, bytes.length).set(bytes);
  }

  // Times in the calculator's own seconds. The firmware looks at the keys at its own pace, so a key stays down
  // at least HOLD and the next one waits GAP; QUIET without a key is "waiting".
  const HOLD = .3, GAP = .25, QUIET = .5, WAKE_HOLD = .3;
  // The start: the firmware runs for 20 million cycles, then C is tapped, as the core's own tests do.
  const BOOT_CYCLES = 20e6, BOOT_SETTLE = 1.5;

  class Calculator35 {
    constructor(core) {
      Object.assign(this, { core, alive: true, off: false, last: null, events: [], since: 1, waking: false,
        shown: null, sum: "", elapsed: 0, credit: 0, tapped: false });
      this.clock = core.core35s_clock();
      speed.real = this.clock / 1e6;
    }
    key(code, down) {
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
    run(seconds, most = 6e6) {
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
      }
      this.off = !!this.core.core35s_off();
      return ran;
    }
    frame() {
      const now = performance.now();
      const passed = Math.min(now - (this.last ?? now), 100) / 1000;
      this.last = now;
      // what the wall clock gave, at the chosen speed; what a frame could not run waits for the next
      this.credit = Math.min(this.credit + passed * speedFactor(), 2);
      if (this.credit > 0) this.credit -= this.run(this.credit);
      return passed > 0;
    }
    dispose() {}
  }

  const same = (a, b) => a && b && a.length === b.length && a.every((v, i) => v === b[i]);
  let forced = null;   // for the tests: a glass to show instead of the core's
  function paint(calc, force = false) {
    const shown = forced ?? calc.display();
    if (!force && same(shown, calc.shownDots)) return false;
    calc.shownDots = shown;
    draw(shown);
    return true;
  }

  // ------------------------------------------------------------ the glass

  // The annunciators, by the core's number. Text ones are written in the strip above the first line, at a column
  // (in dots); RPN and RAD are where the photograph has them. GRAD lights G (5) with RAD (6). The marks without
  // words go in the rows between the lines: the error triangle, the low battery, the busy mark, and the up and down arrows.
  const TEXT = { 2: ["ALG", 18], 3: ["RPN", 18], 4: ["EQN", 10], 5: ["G", 27], 6: ["RAD", 28.4], 12: ["ALPHA", 75],
    13: ["PRGM", 40], 14: ["HEX", 48], 15: ["OCT", 53], 16: ["BIN", 58], 17: ["HYP", 35],
    7: ["0", 64], 8: ["1", 66], 9: ["2", 68], 10: ["3", 70], 11: ["4", 72] };
  const MARKS = { 0: "yellow", 1: "blue", 18: "error", 19: "battery", 20: "busy", 21: "more-left", 22: "more-right", 23: "up", 24: "up", 25: "down", 26: "down" };
  /** The yellow or blue shift's arrow, in the strip. */
  function shift(c, column, to) {
    const x = column * DOT, y = DOT * .5;
    c.fillRect(x, y + DOT * 1.1, DOT * 2.4, DOT * .8);
    c.beginPath();
    c.moveTo(x + (to < 0 ? 0 : DOT * 3.2), y + DOT * 1.5);
    c.lineTo(x + (to < 0 ? DOT * 1.2 : DOT * 2), y + DOT * .2);
    c.lineTo(x + (to < 0 ? DOT * 1.2 : DOT * 2), y + DOT * 2.8);
    c.fill();
  }
  function mark(c, name) {
    const y = 11 * DOT;
    c.beginPath();
    if (name === "more-left" || name === "more-right") {     // the line goes on beyond the glass: under the line's ends
      const left = name === "more-left", x = (left ? .5 : 83.5) * DOT, v = 20 * DOT + DOT * 1.1;
      c.moveTo(x + (left ? 0 : 0), v); c.lineTo(x + (left ? 1.6 : -1.6) * DOT, v - DOT * .8); c.lineTo(x + (left ? 1.6 : -1.6) * DOT, v + DOT * .8);
    } else if (name === "up" || name === "down") {
      const x = (name === "up" ? 78.5 : 81.5) * DOT, up = name === "up";
      c.moveTo(x, y + DOT * (up ? 1.7 : .3)); c.lineTo(x + DOT * 2.4, y + DOT * (up ? 1.7 : .3)); c.lineTo(x + DOT * 1.2, y + DOT * (up ? .2 : 1.8));
    } else if (name === "error") {
      c.moveTo(.5 * DOT, y + DOT * 1.8); c.lineTo(2.9 * DOT, y + DOT * 1.8); c.lineTo(1.7 * DOT, y + DOT * .1);
    } else if (name === "battery") {
      c.rect(4 * DOT, y + DOT * .4, DOT * 3.4, DOT * 1.2); c.rect(7.4 * DOT, y + DOT * .75, DOT * .5, DOT * .5);
    } else {     // busy: an hourglass
      c.moveTo(9 * DOT, y + DOT * .1); c.lineTo(11 * DOT, y + DOT * .1); c.lineTo(9 * DOT, y + DOT * 1.9); c.lineTo(11 * DOT, y + DOT * 1.9);
    }
    c.fill();
  }
  /** Draw the glass: the dots of the two lines, the radix points and the annunciators. */
  function draw(shown) {
    const c = sourcePaint;
    c.save();
    c.fillStyle = PAPER;
    c.fillRect(0, 0, WIDTH, HEIGHT);
    c.fillStyle = INK;
    const gap = 1.3;
    for (let y = 0; y < GLASS_HEIGHT; y++) {
      const row = y < 7 ? 4 + y : 13 + y - 7;
      for (let x = 0; x < GLASS_WIDTH; x++)
        if (shown[y * GLASS_WIDTH + x]) {
          c.fillRect(Math.floor(x / 5) * CELL + x % 5 * PITCH + gap / 2, row * DOT + gap / 2, PITCH - gap, DOT - gap);
        }
    }
    const lit = n => shown[DOTS + n];
    // the radix marks: a point at the bottom right of the cell, in the gap before the next one
    for (let line = 0; line < 2; line++)
      for (let cell = 0; cell < 14; cell++)
        if (shown[RADIX_AT + line * 14 + cell]) {
          // a round point of its own size, close to the digit, at the foot of the line
          const row = line ? 19 : 10;
          c.beginPath();
          c.arc(cell * CELL + 5 * PITCH + DOT * .8, (row + 1) * DOT - DOT * .6, DOT * .6, 0, 2 * Math.PI);
          c.fill();
        }
    c.font = `bold ${DOT * 2.1}px "Helvetica Neue", Helvetica, Arial, sans-serif`;
    c.textBaseline = "alphabetic";
    for (const [n, [text, column]] of Object.entries(TEXT))
      if (lit(Number(n))) c.fillText(text, column * DOT, DOT * 3.1);
    if (lit(0)) shift(c, 1, -1);
    if (lit(1)) shift(c, 5, 1);
    for (const name of new Set(Object.entries(MARKS).filter(([n, name]) => Number(n) > 1 && lit(Number(n))).map(([, name]) => name))) mark(c, name);
    c.restore();
  }
  /** The text of a glass line, read back through the firmware's own font (for the tests). */
  function textOf(shown, line) {
    let text = "";
    for (let cell = 0; cell < 14; cell++) {
      const columns = [];
      for (let j = 0; j < 5; j++) {
        let value = 0;
        for (let r = 0; r < 7; r++) if (shown[(line * 7 + r) * GLASS_WIDTH + cell * 5 + j]) value |= 1 << (6 - r);
        columns.push(value);
      }
      if (columns.every(v => !v)) { text += " "; continue; }
      let found = "?";
      for (let ch = 0x21; ch < 0x7F; ch++)
        if (columns.every((v, j) => v === rom[FONT + (ch - 0x20) * 5 + j])) { found = String.fromCharCode(ch); break; }
      text += found;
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
      const bytes = image(new Uint8Array(await file.arrayBuffer()));
      await start(bytes);
      say("");
      if (!rom) {
        await keepRom(bytes).catch(() => page.notice(
          "This browser would not keep the firmware: it will ask for it again next time."));
        chosen?.(bytes);
      } else if (identify(bytes) !== romId && confirm("Start over with this firmware? The calculator's memory will be erased.")) {
        await keepRom(bytes);
        location.reload();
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
      location.reload();
    };
  }

  // A state file: a line of JSON and the core's state.
  const MAGIC = "HP35SSTATE1\n";
  async function readState(file) {
    const data = new Uint8Array(await file.arrayBuffer()), decoder = new TextDecoder();
    const end = data.indexOf(10, MAGIC.length);
    if (decoder.decode(data.subarray(0, MAGIC.length)) !== MAGIC || end < 0)
      throw new Error("this is not a saved state of this calculator");
    const header = JSON.parse(decoder.decode(data.subarray(MAGIC.length, end)));
    return { format: 1, rom: header.rom, saved: header.saved, state: data.slice(end + 1) };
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
    namespace: "35s-lite",
    screen: [WIDTH, HEIGHT],
    faces: { portrait: "35s" },
    stateName: "hp-35s",
    stateExtension: "35sstate",
    crashMessage: "The calculator stopped with an error. Reload the page to start it again.",
    keysWhileOff: true,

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
    /** The firmware starts at its memory-clear message; after 20 million cycles C is tapped and it shows 0. */
    boot(calc) {
      const after = BOOT_CYCLES / calc.clock;
      calc.run(.5);
      if (calc.elapsed >= after && !calc.tapped) {
        calc.tapped = true;
        calc.key(ON_KEY, true);
        calc.key(ON_KEY, false);
      }
      const shown = paint(calc);
      return { shown, done: calc.tapped && calc.elapsed >= after + BOOT_SETTLE && !calc.events.length };
    },
    paint,
    blank: () => PAPER,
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
    // Any build of this page reads it, as long as the firmware is the same; the core refuses a state
    // that does not fit.
    usable: record => record.format === 1 && record.rom === romId && !!record.state,
    async revive(record, calc) {
      fill(calc.core, record.state);
      if (calc.core.core35s_load() !== 0) throw new Error("the saved memory does not fit this calculator");
      calc.run(1);
      calc.elapsed = 99;
      calc.tapped = true;
      return calc;
    },
    lost: record => record.rom === romId ?
      "The saved memory could not be read, so the calculator started fresh." :
      "Another firmware: the calculator started fresh.",
    writeState: record => new Blob([MAGIC, JSON.stringify({ rom: record.rom, saved: record.saved }), "\n", record.state]),
    readState,
    size: record => record.state.length,
    files: () => null,
    holdsFiles: () => false,

    repeats: code => REPEATING_CODES.includes(code),
    mayRepeat: calc => !calc.events.length,

    setup(given_) {
      page = given_;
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
        return shown ? [...shown.subarray(RADIX_AT)].flatMap((v, n) => v ? [`${Math.floor(n / 14)},${n % 14}`] : []) : null;
      },
      /** The dots as 14 strings of 70 characters. */
      dots: () => {
        const shown = host.calc()?.display();
        return shown && Array.from({ length: GLASS_HEIGHT }, (_, y) => [...shown.subarray(y * GLASS_WIDTH, (y + 1) * GLASS_WIDTH)].join(""));
      },
      /** Show these dots (a 70 x 14 string of 0 and 1), annunciators (their numbers) and radix marks (0 to 27) instead of the core's; null gives the glass back. */
      glass: (dots, lit, radix = []) => {
        if (!dots) forced = null;
        else {
          forced = new Uint8Array(RADIX_AT + 28);
          for (let i = 0; i < dots.length; i++) forced[i] = dots[i] === "1" ? 1 : 0;
          for (const n of lit) forced[DOTS + n] = 1;
          for (const n of radix) forced[RADIX_AT + n] = 1;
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
