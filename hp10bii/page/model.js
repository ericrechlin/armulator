// SPDX-License-Identifier: GPL-2.0-or-later
// The HP 10bII+ for the shared page (lite/app.js): the machine, its firmware, the
// segment display and power.
function createModel(host) {
  "use strict";
  const { $, payload } = host;
  const sourcePaint = host.screen.paint;
  // The glass, in units of its own: a sign, twelve digits, and the words under them.
  const WIDTH = 1200, HEIGHT = 300;
  const INK = "#141a12", PAPER = "#bccbae";
  const ROM_SIZE = 112 * 1024;
  let page = null, coreModule = null, rom = null, romId = "";

  // ------------------------------------------------------------ the glass

  // The indicators, by the core's (COM line, bit) (hp10bii/data/indicators.tsv), where they are on the
  // glass. The numbers are positions in a picture of the whole glass, 1400 by 373, which this glass
  // draws at X and Y times that.
  const X = value => value * WIDTH / 1400, Y = value => value * HEIGHT / 373;
  const SIZE = () => Math.round(Y(46));
  const text = (words, x, y, size = 1) => c => {
    c.font = `${Math.round(SIZE() * size)}px Jost, "Helvetica Neue", Helvetica, Arial, sans-serif`;
    c.textAlign = "center";
    c.textBaseline = "middle";
    c.lineWidth = Y(1);                                 // regular weight, a little firmer than the font's thin strokes
    c.lineJoin = "round";
    c.strokeText(words, X(x), Y(y), X(words.length * 28));
    c.fillText(words, X(x), Y(y), X(words.length * 28));
  };
  /** A rounded bracket, open at the top between two x where its title is. */
  const frame = (left, right, from, to) => c => {
    const top = Y(11), bottom = Y(113), r = X(22);
    c.lineWidth = Y(7);
    c.beginPath();
    c.moveTo(X(from), top); c.lineTo(X(left) + r, top);
    c.arcTo(X(left), top, X(left), top + r, r); c.lineTo(X(left), bottom - r);
    c.arcTo(X(left), bottom, X(left) + r, bottom, r); c.lineTo(X(right) - r, bottom);
    c.arcTo(X(right), bottom, X(right), bottom - r, r); c.lineTo(X(right), top + r);
    c.arcTo(X(right), top, X(right) - r, top, r); c.lineTo(X(to), top);
    c.stroke();
  };
  /** A dark box with the arrow cut out of it: down for the orange shift, up for the blue one. */
  const shiftMark = (x, down) => c => {
    const left = X(x), top = Y(322), w = X(50), h = Y(40);
    c.beginPath(); c.roundRect(left, top, w, h, X(6)); c.fill();
    c.save();
    c.strokeStyle = c.fillStyle = PAPER;
    c.lineWidth = Y(5);
    const at = (u, v) => [left + w * u, top + h * (down ? v : 1 - v)];
    c.beginPath(); c.moveTo(...at(.22, .26)); c.lineTo(...at(.68, .26)); c.lineTo(...at(.68, .56)); c.stroke();
    c.beginPath(); c.moveTo(...at(.68, .84)); c.lineTo(...at(.5, .54)); c.lineTo(...at(.86, .54)); c.closePath(); c.fill();
    c.restore();
  };
  const battery = c => {
    c.lineWidth = Y(4);
    c.strokeRect(X(1280), Y(26), X(66), Y(24));
    c.fillRect(X(1346), Y(32), X(5), Y(12));
    c.beginPath(); c.moveTo(X(1340), Y(30)); c.lineTo(X(1340), Y(46)); c.lineTo(X(1322), Y(46)); c.closePath(); c.fill();
  };
  const bracket = (left, right, from, to, title) => c => { frame(left, right, from, to)(c); if (title) text(title, (from + to) / 2, 30, 1.12)(c); };
  const INDICATORS = {
    "0,0": shiftMark(42, true), "0,1": shiftMark(142, false),
    "0,5": text("INV", 278, 345), "0,9": text("RAD", 410, 345), "0,12": text("BEG", 538, 345), "0,15": text("D.MY", 690, 345),
    "0,18": text("360", 833, 345), "0,22": text("SEMI", 960, 345), "0,26": text("PEND", 1115, 345), "0,29": text("INPUT", 1295, 345),
    "3,4": text("PER", 85, 88), "3,11": text("PRIN", 195, 88), "3,10": text("INT", 305, 88), "3,8": text("BAL", 410, 88),
    "3,7": bracket(25, 470, 75, 285, "AMORT"),
    "3,13": bracket(490, 665, 505, 650, "CFLO"),
    "3,16": text("CF", 548, 88), "3,14": text("N", 622, 88),
    "3,19": c => { bracket(688, 850, 698, 840, "STAT")(c); text("X", 738, 88)(c); },    // the STAT frame comes with X and Y
    "3,24": c => { bracket(688, 850, 698, 840, "STAT")(c); text("Y", 800, 88)(c); },
    "3,27": bracket(872, 1385, 905, 1100, "ERROR"),
    "3,25": text("TVM", 935, 88), "3,33": text("FULL", 1065, 88), "3,31": text("STAT", 1185, 88), "3,30": text("FUNC", 1305, 88),
    "battery": battery,
  };

  /** A seven-bar digit in a box w by h, leaning as the glass's digits do: the bars are cut at 45 degrees where
   *  they meet, the outer corners are chamfered, and a thin seam shows between neighbours. */
  function digit(c, bars, x, y, w, h) {
    if (!bars) return;
    const lean = w * .15, body = w - lean, t = body * .3, half = h / 2, cut = t * .45;
    const at = (u, v) => [x + u + lean * (1 - v / h), y + v];
    const path = points => { c.beginPath(); points.forEach(([u, v], i) => c[i ? "lineTo" : "moveTo"](...at(u, v))); c.closePath(); };
    c.save();
    path([[cut, 0], [body - cut, 0], [body, cut], [body, h - cut], [body - cut, h], [cut, h], [0, h - cut], [0, cut]]);
    c.clip();                                                         // the chamfered outline
    const m = t / 2;
    const shapes = [                                                              // in the order of bars(): a b c d e f g
      [[0, 0], [body, 0], [body - t, t], [t, t]],                                   // a
      [[body, 0], [body, half], [body - t, half - m], [body - t, t]],               // b
      [[body, half], [body, h], [body - t, h - t], [body - t, half + m]],           // c
      [[0, h], [t, h - t], [body - t, h - t], [body, h]],                           // d
      [[0, half], [t, half + m], [t, h - t], [0, h]],                               // e
      [[0, 0], [t, t], [t, half - m], [0, half]],                                   // f
      [[0, half], [t, half - m], [body - t, half - m], [body, half], [body - t, half + m], [t, half + m]],   // g
    ];

    shapes.forEach((points, bar) => {
      if (!(bars >> bar & 1)) return;
      path(points);
      c.fill();
      c.save(); c.strokeStyle = PAPER; c.lineWidth = Math.max(2, w * .02); c.stroke(); c.restore();   // the seam
    });
    c.restore();
  }

  /** The core's nine segment bits (a f b g e c d, point, comma tail) as the bars digit() takes them. */
  const bars = mask => (mask & 1) | (mask >> 2 & 1) << 1 | (mask >> 5 & 1) << 2 | (mask >> 6 & 1) << 3 |
    (mask >> 4 & 1) << 4 | (mask >> 1 & 1) << 5 | (mask >> 3 & 1) << 6;

  /** Draw what core10b_display gives: thirteen cells, then the other lit segments. */
  function draw(shown) {
    const c = sourcePaint;
    c.save();
    c.fillStyle = PAPER;
    c.fillRect(0, 0, WIDTH, HEIGHT);
    c.fillStyle = INK;
    if (shown.cells[0] & 8) c.fillRect(X(22), Y(208), X(50), Y(20));      // the sign
    for (let n = 1; n < 13; n++) {
      const mask = shown.cells[n], x = X(82 + (n - 1) * 109), w = X(100);
      digit(c, bars(mask), x, Y(126), w, Y(170));
      const dotX = x + w + X(6), dotY = Y(284), r = X(9);
      if (mask & 0x80) { c.beginPath(); c.arc(dotX, dotY, r, 0, 2 * Math.PI); c.fill(); }
      if (mask & 0x100) {                                               // the comma: a tail under the point
        c.beginPath(); c.moveTo(dotX + r, dotY); c.lineTo(dotX + r * .5, dotY + Y(14)); c.lineTo(dotX - r * 1.6, dotY + Y(17));
        c.lineTo(dotX - r * .3, dotY + Y(4)); c.lineTo(dotX - r, dotY); c.fill();
      }
    }
    c.strokeStyle = INK;
    for (const key of shown.lit) INDICATORS[key]?.(c);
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
        waking: false, shown: null, sum: "", elapsed: 0 });
    }
    key(code, down) {
      if (this.off) {
        // ON wakes it; another key goes to the firmware too, without waking it.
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
        this.core.core10b_on(value);                // the key's own pin, and
        this.core.core10b_key(ON_COLUMN, ON_ROW, value);   // its place in the matrix
      } else this.core.core10b_key(Math.floor(code / 5), code % 5, value);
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
    /** Run `seconds` of the calculator's time. */
    run(seconds, most = 6e6) {
      let done = 0, unread = 0;
      for (let left = seconds; left > 0 && done < most;) {
        if (this.events.length && this.ready(this.events[0][1])) {
          this.apply(...this.events.shift());
          this.since = 0;
        }
        const step = 20000;   // processor cycles: 5 ms
        const before = this.core.core10b_time();
        this.core.core10b_run(step);
        const passed = Math.max(0, this.core.core10b_time() - before);
        left -= passed;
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
    }
    frame() {
      const now = performance.now();
      const passed = Math.min(now - (this.last ?? now), 100) / 1000;
      this.last = now;
      if (passed > 0) this.run(passed);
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

  const FACE = { portrait: "10b" };
  let legends = false;
  /** Take the face with the RPN legends or the one without. The two have the same geometry: nothing moves. */
  function showLegends(rpn) {
    if (rpn === legends) return;
    legends = rpn;
    FACE.portrait = rpn ? "10b-rpn" : "10b";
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
  const MAGIC = "HP10BSTATE1\n";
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
    screen: [WIDTH, HEIGHT],
    faces: FACE,
    stateName: "hp-10b",
    stateExtension: "10bstate",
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

    async snapshot(calc) {
      const at = calc.core.core10b_save(), length = calc.core.core10b_saved_len();
      const state = new Uint8Array(calc.core.memory.buffer, at, length).slice();
      return { format: 1, build: payload.build, rom: romId, saved: Date.now(), state };
    },
    // Any build of this page reads it, as long as the firmware is the same; the core refuses a state
    // that does not fit.
    usable: record => record.format === 1 && record.rom === romId && !!record.state,
    async revive(record, calc) {
      fill(calc.core, record.state);
      if (calc.core.core10b_load() !== 0) throw new Error("the saved memory does not fit this calculator");
      calc.run(1);
      calc.elapsed = 99;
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

    repeats: code => code === BACKSPACE_KEY,
    mayRepeat: calc => !calc.events.length,

    setup(given_) { page = given_; },
    hooks: () => ({
      press: code => page.tap(code),
      memory: text => { given = text; refreshPanel(host.calc(), true); },
      /** The glass as text for the tests: the cells' segment masks and the lit indicators. */
      display: () => {
        const shown = host.calc()?.display();
        return shown && { cells: shown.cells, lit: [...shown.lit] };
      },
      /** The face on the page: the one with the RPN legends while the firmware is in RPN mode. */
      face: () => FACE.portrait,
      /** Show these cells and indicators ("COM,bit") on the glass; null gives it back to the core. */
      glass: (cells, lit) => {
        forced = cells ? { cells, lit: new Set(lit) } : null;
        paint(host.calc(), true);
        page.paintScreen(true);
      },
      waiting: () => !!host.calc()?.waiting(),
      off: () => !!host.calc()?.off,
    }),
  };
}
