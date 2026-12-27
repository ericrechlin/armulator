// SPDX-License-Identifier: GPL-2.0-or-later
// The HP 10bII+ for the shared page (lite/app.js): the machine, its firmware, the
// segment display and power.
function createModel(host) {
  "use strict";
  const { $, payload } = host;
  // The core can also read the states written by the released 1.0 calculator.
  const compatible = build => build === payload.build || build === "0a45e8a1d9e5efdaadd74500";
  const sourcePaint = host.screen.paint;
  // The glass, in units of its own: a sign, twelve digits, and the words under them.
  const WIDTH = 1200, HEIGHT = 300;
  const INK = "#141a12", PAPER = "#bccbae";
  const ROM_SIZE = 112 * 1024;
  let page = null, coreModule = null, rom = null, romId = "";

  // The speed: the real calculator's processor runs at 4 MHz (the firmware's own constant for it), and the
  // firmware times everything, the five minutes before it switches itself off too, by that clock. The setting
  // is the processor's clock; at 4 MHz the calculator's time and the clock on the wall go at one pace.
  const SPEEDS = [.5, 1, 2, 4, 8, 16, 32, 64], REAL_SPEED = 3;
  const speed = { index: REAL_SPEED };
  const speedFactor = () => SPEEDS[speed.index] / SPEEDS[REAL_SPEED];
  const speedText = index => `${SPEEDS[index]} MHz${index === REAL_SPEED ? " (1× real time)" : ""}`;

  // ------------------------------------------------------------ the glass

  // The glass is drawn from outlines traced from a picture of the whole glass (glass.js, made by
  // tools/trace_glass.py), in the picture's pixels: 1400 by 373, of which the ink lies in x 24 to 1392 and
  // y 7 to 364. It is drawn at one scale in both directions, centred in this canvas.
  const TRACED = { x: 24, y: 7, w: 1368, h: 357 };
  const FIT = Math.min(WIDTH / TRACED.w, HEIGHT / TRACED.h);
  const SHAPES = (() => {
    const shape = item => item && new Path2D(item.d);
    return {
      sign: shape(GLASS.sign),
      cells: GLASS.cells.map(cell => Object.fromEntries(Object.entries(cell).map(([name, item]) => [name, shape(item)]))),
      words: Object.fromEntries(Object.entries(GLASS.words).map(([name, item]) => [name, shape(item)])),
    };
  })();
  // Which segment of a cell each bit of the core's mask lights
  const BITS = ["a", "f", "b", "g", "e", "c", "d", "dp", "comma"];

  /** Draw what core10b_display gives: thirteen cells, then the other lit segments. */
  function draw(shown) {
    const c = sourcePaint;
    c.save();
    c.fillStyle = PAPER;
    c.fillRect(0, 0, WIDTH, HEIGHT);
    c.fillStyle = INK;
    c.translate((WIDTH - TRACED.w * FIT) / 2 - TRACED.x * FIT, (HEIGHT - TRACED.h * FIT) / 2 - TRACED.y * FIT);
    c.scale(FIT, FIT);
    if (shown.cells[0] & 8) c.fill(SHAPES.sign, "evenodd");
    for (let n = 1; n < 13; n++) {
      const mask = shown.cells[n], cell = SHAPES.cells[n - 1];
      BITS.forEach((name, bit) => { if (mask >> bit & 1) c.fill(cell[name], "evenodd"); });
    }
    const words = new Set(shown.lit);
    if (words.has("3,19") || words.has("3,24")) words.add("stat-frame");   // X and Y come in their frame
    for (const key of words) if (SHAPES.words[key]) c.fill(SHAPES.words[key], "evenodd");
    c.restore();
  }

  // ------------------------------------------------------------ the machine

  /** A core with the firmware loaded, or an Error saying what is wrong with it. */
  async function start(bytes) {
    const core = (await WebAssembly.instantiate(coreModule, {})).exports;
    if (bytes.length !== ROM_SIZE) throw new Error("This is not a 10bII+ firmware image (it must be 114,688 bytes).");
    fill(core, bytes);
    if (core.core10b_start()) throw new Error("This is not a 10bII+ firmware image.");
    return core;
  }
  function fill(core, bytes) {
    const at = core.core10b_input(bytes.length);
    new Uint8Array(core.memory.buffer, at, bytes.length).set(bytes);
  }

  // Times in the calculator's own seconds. The firmware looks at the keys every 25 ms, so a key
  // stays down at least HOLD and the next one waits GAP; the core does not say when the firmware
  // has finished with a key (it sleeps and wakes within a run), so QUIET without a key is "waiting".
  const HOLD = .12, GAP = .12, QUIET = .3, WAKE_HOLD = .3;
  // The glass is blank for a moment whenever the calculator wakes; only longer is off.
  const DARK = .5;
  const ON_COLUMN = 7, ON_ROW = 0;

  class Calculator10 {
    constructor(core) {
      Object.assign(this, { core, alive: true, off: false, last: null, events: [], since: 1, dark: 0,
        waking: false, onHeld: false, shown: null, sum: "", elapsed: 0, credit: 0, down: new Set() });   // down: the keys that are held
    }
    key(code, down) {
      if (down) this.down.add(code);
      else this.down.delete(code);
      if (this.off) {
        // ON wakes it; another key goes to the firmware too, without waking it.
        if (code !== ON_KEY) this.events.push([code, down]);
        else if (down) this.events.push([code, true], [code, false]);
        // ON held through the switch-off: the processor is still told of its release, or it would not notice the next ON.
        else if (this.onHeld) { this.onHeld = false; this.events.push([code, false]); }
        return;
      }
      if (code === ON_KEY) this.onHeld = down;
      this.events.push([code, down]);
    }
    apply(code, down) {
      const value = down ? 1 : 0;
      if (code === ON_KEY) {
        this.waking = down;
        this.core.core10b_on(value);                // the key's own pin, and
        this.core.core10b_key(ON_COLUMN, ON_ROW, value);   // its place in the matrix
      } else this.core.core10b_key(Math.floor(code / 5), code % 5, value);
    }
    /** Older saves have no key events, so release any key still down in the matrix. */
    allUp() {
      this.core.core10b_on(0);
      for (let column = 0; column < 8; column++) for (let row = 0; row < 5; row++) this.core.core10b_key(column, row, 0);
    }
    ready(down) {
      if (this.waking && !down) return this.since >= WAKE_HOLD;
      if (!down) return this.since >= HOLD;
      return this.since >= GAP;
    }
    waiting() { return !this.events.length && this.since >= QUIET; }
    /** What the glass shows: the thirteen cells and the set of lit indicators, as "COM,bit". */
    display() {
      const at = this.core.core10b_display();
      const head = new Uint32Array(this.core.memory.buffer, at, 14);
      const count = head[13];
      const words = new Uint32Array(this.core.memory.buffer, at, 14 + count);
      return { cells: Array.from(words.subarray(0, 13)),
        lit: new Set(Array.from(words.subarray(14), word => `${word >> 8},${word & 255}`)) };
    }
    lit() {
      const shown = this.display();
      return shown.cells.some(cell => cell) || shown.lit.size > 0;
    }
    /** Run `seconds` of the calculator's time, in steps of up to 5 ms, or only until the last key event is through;
     * returns how much of it was run. */
    run(seconds, most = 6e6, untilDelivered = false) {
      let done = 0, unread = 0, ran = 0;
      this.clock ??= this.core.core10b_clock();
      for (let left = seconds; left > 0 && done < most;) {
        if (this.events.length && this.ready(this.events[0][1])) {
          this.apply(...this.events.shift());
          this.since = 0;
          if (untilDelivered && !this.events.length) break;
        }
        const step = Math.max(1, Math.min(20000, Math.ceil(left * this.clock)));   // processor cycles; not past what was asked
        const before = this.core.core10b_time();
        this.core.core10b_run(step);
        const passed = Math.max(0, this.core.core10b_time() - before);
        left -= passed;
        ran += passed;
        done += step;
        this.since += passed;
        this.elapsed += passed;
        unread += passed;
        if (unread >= .005 || left <= 0) {
          this.dark = this.lit() ? 0 : this.dark + unread;
          unread = 0;
        }
      }
      this.off = this.dark >= DARK;
      return ran;
    }
    frame() {
      const now = performance.now();
      const passed = Math.min(now - (this.last ?? now), 100) / 1000;
      this.last = now;
      // what the wall clock gave, at the chosen speed; what a frame could not run waits for the next
      // The firmware repeats a key held for about half a second of its own time, so while one is held no more than real
      // time passes, nor any that was left over: an ordinary press would repeat at the higher speeds.
      const held = this.down.size > 0 && speedFactor() > 1, coming = this.events.length > 0;
      if (held && !coming) this.credit = Math.min(this.credit, 0) + passed;
      else this.credit = Math.min(this.credit + passed * speedFactor(), 2);
      if (this.credit > 0) this.credit -= this.run(this.credit, 6e6, held && coming);
      if (now - (this.looked ?? 0) > 250) { this.looked = now; this.lookAtMode(); }
      return passed > 0;
    }
    /** RPN has its own legends (R-down, LAST x, x<>y, 10^x and LOG): a face of its own, taken while the firmware is in RPN. */
    lookAtMode() {
      const at = this.core.core10b_memory(), length = this.core.core10b_memory_len();
      const mode = /^state\tMode\t(\w+)$/m.exec(new TextDecoder().decode(new Uint8Array(this.core.memory.buffer, at, length)))?.[1];
      if (!mode || mode === this.mode) return;
      this.mode = mode;
      showLegends(mode === "RPN");
    }
    dispose() {}
  }

  let legends = false;
  const faceNow = () => legends ? "10b-rpn" : "10b";
  /** Take the face with the RPN legends or the one without. The two have the same geometry: nothing moves. */
  function showLegends(rpn) {
    if (rpn === legends) return;
    legends = rpn;
    page?.reloadFace();
  }

  let forced = null;   // for the tests: a glass to show instead of the core's
  function paint(calc, force = false) {
    const shown = forced ?? calc.display();
    if (!shown.cells.some(cell => cell) && !shown.lit.size) return false;   // dark: the glass keeps what it showed
    const sum = shown.cells.join() + [...shown.lit].join();
    if (!force && sum === calc.sum) return false;
    calc.sum = sum;
    if (!forced) calc.shown = shown;
    draw(shown);
    return true;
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
      const bytes = new Uint8Array(await file.arrayBuffer());
      if (page.isState(bytes)) {
        if (!rom) throw new Error("This is a saved calculator. Choose the firmware first, then drop it here again.");
        say("");
        await page.dropState(file);
        return;
      }
      await start(bytes);
      say("");
      if (!rom) {
        await keepRom(bytes).catch(() => page.notice(
          "This browser would not keep the firmware: it will ask for it again next time."));
        chosen?.(bytes);
      } else if (identify(bytes) !== romId && host.view().confirm("Start over with this firmware? The calculator's memory will be erased.")) {
        await page.startOver(keepRom(bytes), identify(bytes));
      }
    } catch (error) {
      say(error.message);
    }
  }

  function listen() {
    const carriesFiles = event => [...event.dataTransfer?.types ?? []].includes("Files");
    document.body.addEventListener("dragover", event => { if (carriesFiles(event)) event.preventDefault(); });
    document.body.addEventListener("drop", event => {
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
      if (!host.view().confirm("Go back to the firmware that came with this page? The calculator's memory will be erased.")) return;
      await page.startOver(host.store("readwrite", s => s.delete("rom")), included().then(identify));
    };
  }

  // A state file: a line of JSON and the core's state.
  const MAGIC = "HP10BSTATE1\n";
  async function readState(file) {
    const data = new Uint8Array(await file.arrayBuffer()), decoder = new TextDecoder();
    const end = data.indexOf(10, MAGIC.length);
    if (decoder.decode(data.subarray(0, MAGIC.length)) !== MAGIC || end < 0)
      throw new Error("this is not a saved state of this calculator");
    const header = JSON.parse(decoder.decode(data.subarray(MAGIC.length, end)));
    return { format: 1, build: header.build, rom: header.rom, saved: header.saved, input: header.input, state: data.slice(end + 1) };
  }

  // ------------------------------------------------------- stack and registers

  let open = false, readAt = 0, drawn = null, given = null;   // given: a report in place of the core's, for the tests
  const SECTIONS = [["stack", "Stack"], ["state", "State"], ["setting", "Settings"], ["register", "Memory registers"],
    ["financial", "Financial"], ["statistics", "Statistics"], ["cashflow", "Cash flows"]];

  function report(calc) {
    if (given !== null) return given;
    const at = calc.core.core10b_memory(), length = calc.core.core10b_memory_len();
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
    $("memory-note").textContent = "The calculator's memory cannot be read here yet.";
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
    namespace: "10b-lite",
    stateName: "hp-10biiplus",
    stateExtension: "10bstate",
    screen: [WIDTH, HEIGHT],
    get face() { return faceNow(); },
    // The firmware clears its memory whenever the processor starts, so Reset is the calculator's own OFF and ON.
    resetQuestion: "Reset the calculator? This switches it off and on again with its own keys. " +
      "What it has stored is kept.",
    async reset(calc) {
      const later = ms => new Promise(done => setTimeout(done, ms));
      const tap = code => { calc.key(code, true); calc.key(code, false); };
      const until = async good => { for (let i = 0; i < 100 && !good(); i++) await later(100); };
      if (!calc.off) {
        tap(SHIFT_KEY);
        tap(ON_KEY);
        await until(() => calc.off || (!calc.events.length && calc.since > 1.5));
      }
      if (calc.off) {
        tap(ON_KEY);
        await until(() => !calc.off);
      }
      return calc;
    },
    crashMessage: "The calculator stopped with an error. Reload the page to start it again.",
    keysWhileOff: true,

    get romId() { return romId; },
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
      rom = bytes;
      romId = identify(bytes);
      $("rom-included").hidden = !payload.files["rom.bin"];
    },
    create: async () => new Calculator10(await start(rom)),
    /** The firmware starts powered on and shows its start-up words for about a second. */
    boot(calc) {
      calc.run(.25);
      const shown = paint(calc);
      return { shown, done: calc.elapsed >= 2.2 };
    },
    paint,
    zoom: "smart",       // the same as Fit here: the glass has segments, no dots
    blank: () => PAPER,
    off: calc => calc.off,
    frame(calc) {
      const ran = calc.frame();
      refreshPanel(calc);
      return ran;
    },
    powered(on) {
      page.notice(on ? "" : "The calculator is off. Press ON.", !on);
    },
    version: () => 0,
    waiting: calc => calc.waiting(),

    async snapshot(calc, held = []) {
      const at = calc.core.core10b_save(), length = calc.core.core10b_saved_len();
      const state = new Uint8Array(calc.core.memory.buffer, at, length).slice();
      // The matrix is in the core, but slow key presses and releases wait here.
      // After reloading there will be no physical keyup for a key still held.
      const events = calc.events.concat(held.map(code => [code, false]));
      const input = events.length ? { events, since: calc.since, waking: calc.waking } : undefined;
      return { format: 1, build: payload.build, rom: romId, saved: Date.now(), input, state };
    },
    usable: record => record.format === 1 && compatible(record.build) && record.rom === romId && !!record.state,
    /** What a compatible saved calculator needs and does not find here, or "". */
    otherRom: record => compatible(record.build) && record.rom !== romId ? "firmware" : "",
    async revive(record, calc) {
      fill(calc.core, record.state);
      if (calc.core.core10b_load() !== 0) throw new Error("the saved memory does not fit this calculator");
      if (record.input === undefined) calc.allUp();
      else {
        const { events, since, waking } = record.input;
        if (!Number.isFinite(since) || since < 0 || typeof waking !== "boolean" || !Array.isArray(events) ||
            !events.every(e => Array.isArray(e) && e.length === 2 && Number.isInteger(e[0]) &&
              e[0] >= 0 && e[0] < 40 && typeof e[1] === "boolean"))
          throw new Error("the saved key events are damaged");
        calc.events = events.slice();
        calc.since = since;
        calc.waking = waking;
      }
      calc.run(1);
      calc.elapsed = 99;
      return calc;
    },
    writeState: record => new Blob([MAGIC,
      JSON.stringify({ build: record.build, rom: record.rom, saved: record.saved, input: record.input }), "\n", record.state]),
    readState,
    size: record => record.state.length,
    files: () => null,
    holdsFiles: () => false,

    repeats: code => code === BACKSPACE_KEY,
    mayRepeat: calc => !calc.events.length,

    setup(given_) {
      page = given_;
      $("state-file").accept += ",.undefined";     // what version 1.0 called its files
      const saved = Number(page.preference("speed", String(REAL_SPEED)));
      speed.index = Number.isInteger(saved) && saved >= 0 && saved < SPEEDS.length ? saved : REAL_SPEED;
      const slider = $("speed"), shown = $("speed-value");
      slider.max = String(SPEEDS.length - 1);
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
      /** The glass as text for the tests: the cells' segment masks and the lit indicators. */
      display: () => {
        const shown = host.calc()?.display();
        return shown && { cells: shown.cells, lit: [...shown.lit] };
      },
      /** The face on the page: the one with the RPN legends while the firmware is in RPN mode. */
      face: faceNow,
      /** Show these cells and indicators ("COM,bit") on the glass; null gives it back to the core. */
      glass: (cells, lit) => {
        forced = cells ? { cells, lit: new Set(lit) } : null;
        paint(host.calc(), true);
        page.paintScreen(true);
      },
      /** Seconds of the calculator's own time since it was switched on. */
      time: () => host.calc()?.core.core10b_time(),
      /** The processor's clock in MHz and how many seconds of the calculator's time pass in one on the wall. */
      speed: () => ({ mhz: SPEEDS[speed.index], factor: speedFactor() }),
      waiting: () => !!host.calc()?.waiting(),
      off: () => !!host.calc()?.off,
    }),
  };
}
