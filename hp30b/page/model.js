// SPDX-License-Identifier: GPL-2.0-or-later
// The HP 30b for the shared page (lite/app.js): the machine, its ROM, the
// segment display and power.
function createModel(host) {
  "use strict";
  const { $, payload } = host;
  const sourcePaint = host.screen.paint;
  // The glass, in the units of the LCD maker's drawing, at two thirds.
  const WIDTH = 1170, HEIGHT = 310, SCALE = 2 / 3, LEFT = 280, TOP = 450;
  const INK = "#141a12", PAPER = "#bccbae";
  const ROM_SIZE = 128 * 1024;
  const NAME = CALCULATOR, PROGRAMMABLE = NAME === "30b";
  let page = null, coreModule = null, rom = null, romId = "";
  let grid = true;      // whether the lines between the dots of the message line show
  let overlay = false;  // the stick-on programming-key labels, on the 30b only

  // ------------------------------------------------------------ the glass

  // [annunciator, how to draw it]; the numbers are core30b's annunciator bits.
  const box = (x, y, w, h) => c => c.fillRect(x, y, w, h);
  const word = (text, x, y, w) => c => c.fillText(text, x, y + 34, w);
  const ANNUNCIATORS = [
    box(1442, 560, 58, 14), box(1842, 507, 34, 9),                 // L1, L2: the two "=" signs
    box(310, 788, 55, 17), box(1700, 721, 42, 13),                 // L3, L4: the two minus signs
    c => { c.fillRect(1607, 498, 7, 26); c.beginPath(); c.moveTo(1600, 522); c.lineTo(1621, 522);
      c.lineTo(1610.5, 540); c.fill(); },                          // the arrow
    word("INPUT", 1662, 500, 142), word("BEG", 1602, 550, 92),
    c => { c.fillRect(1915, 501, 66, 35); c.fillRect(1981, 510, 10, 17); },  // the battery
    word("RPN", 1902, 602, 90), word("360", 1752, 602, 90), word("RAD", 1602, 602, 92),
    word("RCL", 1902, 550, 90), word("STO", 1752, 550, 92),
  ];
  // The other two "=" bars.
  const SECOND_BAR = { 0: box(1442, 586, 58, 15), 1: box(1842, 523, 34, 9) };

  /** A seven-bar digit in a box w by h, leaning as the glass's digits do. */
  function digit(c, bars, x, y, w, h) {
    if (!bars) return;
    const t = w * .21, lean = w * .12, half = h / 2;
    const at = (u, v) => [x + u + lean * (1 - v / h), y + v];
    const shape = (...points) => {
      c.beginPath();
      points.forEach(([u, v], i) => c[i ? "lineTo" : "moveTo"](...at(u, v)));
      c.fill();
    };
    const body = w - lean, g = t * .12;
    const flat = v => shape([g + t / 2, v], [g + t, v - t / 2], [body - g - t, v - t / 2], [body - g - t / 2, v],
      [body - g - t, v + t / 2], [g + t, v + t / 2]);
    const up = (u, v0, v1) => shape([u, v0 + g], [u + t / 2, v0 + t / 2 + g], [u + t / 2, v1 - t / 2 - g],
      [u, v1 - g], [u - t / 2, v1 - t / 2 - g], [u - t / 2, v0 + t / 2 + g]);
    [() => flat(t / 2), () => up(body - t / 2, t / 4, half), () => up(body - t / 2, half, h - t / 4),
      () => flat(h - t / 2), () => up(t / 2, half, h - t / 4), () => up(t / 2, t / 4, half), () => flat(half)]
      .forEach((draw, bar) => { if (bars >> bar & 1) draw(); });
  }

  const MATRIX = { x: 396, y: 508, columns: 43, rows: 6, pitch: [21.9, 25.2], size: [20.4, 23.6] };
  let last = null;  // the words drawn last

  /** Draw the display's words (see core30b_display) on the screen, or on `c`. */
  function draw(words, c = sourcePaint) {
    last = words;
    c.save();
    c.fillStyle = PAPER;
    c.fillRect(0, 0, WIDTH, HEIGHT);
    c.scale(SCALE, SCALE);
    c.translate(-LEFT, -TOP);
    c.fillStyle = INK;
    c.font = "bold 44px Arial, Helvetica, sans-serif";
    host.dots(c, { ...MATRIX, grid }, (column, row) => words[1 + 2 * row + (column >> 5)] >>> (column & 31) & 1);
    const [points, separators, lit] = words.subarray(28, 31);
    for (let n = 0; n < 15; n++) {
      const bars = words[13 + n];
      if (n < 12) {
        const x = 386 + n * 108.8;
        digit(c, bars, x, 712, 92, 163);
        if (points >> n & 1) { c.beginPath(); c.arc(x + 96, 857, 9, 0, 2 * Math.PI); c.fill(); }
        if (separators >> n & 1) {
          c.beginPath(); c.moveTo(x + 101, 866); c.lineTo(x + 91, 891); c.lineTo(x + 85, 891);
          c.lineTo(x + 89, 866); c.fill();
        }
      } else digit(c, bars, 1755 + (n - 12) * 87, 678, 66, 101);
    }
    ANNUNCIATORS.forEach((mark, bit) => {
      if (!(lit >> bit & 1)) return;
      mark(c);
      SECOND_BAR[bit]?.(c);
    });
    c.restore();
  }

  // ------------------------------------------------------------ the machine

  /** A core with the ROM loaded, or an Error saying what is wrong with it. */
  async function start(bytes) {
    const core = (await WebAssembly.instantiate(coreModule, {})).exports;
    if (bytes.length !== ROM_SIZE) throw new Error(`This is not a ${NAME} ROM image (it must be 131,072 bytes).`);
    fill(core, bytes);
    if (core.core30b_start()) throw new Error(`This is not a ${NAME} ROM image.`);
    return core;
  }
  function fill(core, bytes) {
    const at = core.core30b_input(bytes.length);
    new Uint8Array(core.memory.buffer, at, bytes.length).set(bytes);
  }

  // Times in the calculator's own seconds. A key stays down at least HOLD: the
  // firmware misses a shorter one. It repeats a key held for about 0.47 s, so a
  // release is never held back longer than LET_GO.
  const HOLD = .08, LET_GO = .3, GAP = .06, BUSY_GAP = .5;
  const WAKE_HOLD = .3;  // ON wakes a calculator that is off only if held this long
  // The display goes dark for a moment whenever the calculator wakes; only longer is off.
  const DARK = .5;

  class Calculator30 {
    constructor(core) {
      Object.assign(this, { core, alive: true, off: false, last: null, owed: 0, events: [],
        since: 1, dark: 0, waking: false, onHeld: false, shown: null, restored: null, sum: "", asleep: false });
    }
    key(code, down) {
      if (this.off) {
        // ON wakes it, and the display is not back before it is let go. Any other key goes to the
        // firmware too, without waking it: the test menu opens when PMT is already down as ON wakes it.
        if (code !== ON_KEY) this.events.push([code, down]);
        else if (down) this.events.push([code, true], [code, false]);
        // ON/CE held through the switch-off (the 20b goes dark at the press): its firmware sees a key held and stays
        // awake until it is told of the release, so that one is still delivered.
        else if (this.onHeld) { this.onHeld = false; this.events.push([code, false]); }
        return;
      }
      if (code === ON_KEY) this.onHeld = down;
      // Any other release without its press (after a switch off) does nothing.
      this.events.push([code, down]);
    }
    apply(code, down) {
      // ON/CE is a key of the matrix and the line that wakes the calculator, at once. With the line alone the 20b
      // came on with an empty glass, and the next key switched it off.
      if (code === ON_KEY) this.waking = down && this.off && !this.asleep;
      this.core.core30b_key(Math.floor(code / 6), code % 6, down ? 1 : 0);
    }
    /** Whether the next press (`down`) or release may reach the firmware now. */
    ready(down) {
      if (this.waking && !down) return this.since >= WAKE_HOLD;
      // A release also waits until the display is lit again: let go sooner,
      // some keys show nothing.
      if (!down) return this.since >= HOLD && (this.dark === 0 || this.since >= LET_GO);
      // A press waits until the firmware has gone to sleep, unless it stays busy.
      return this.since >= GAP && (this.core.core30b_waiting() === 2 || this.since >= BUSY_GAP);
    }
    waiting() { return !this.events.length && this.since >= GAP && !!this.core.core30b_waiting(); }
    words() {
      const at = this.core.core30b_display();
      return new Uint32Array(this.core.memory.buffer, at, 31).slice();
    }
    /** Whether the glass is on. A calculator restored switched off may light an
     * empty one (the 20b does): that stays off until something shows on it. */
    lit() {
      const words = this.words();
      if (this.asleep && words.subarray(1).some(word => word)) this.asleep = false;
      return !!words[0] && !this.asleep;
    }
    /** Run `seconds` of the calculator's time at the clock its firmware has set. */
    run(seconds, most = 6e6) {
      let done = 0, unread = 0;
      for (let left = seconds; left > 0 && done < most;) {
        if (this.events.length && this.ready(this.events[0][1])) {
          this.apply(...this.events.shift());
          this.since = 0;
          this.dark = this.lit() ? 0 : Math.max(this.dark, 1e-9);
        }
        // Short steps, so that keys and the display are looked at often. The time
        // is the core's: the firmware changes its processor clock as it goes.
        const step = this.core.core30b_clock() > 1e6 ? 1024 : 64;
        const before = this.core.core30b_time();
        this.core.core30b_run(step);
        const passed = Math.max(0, this.core.core30b_time() - before);
        left -= passed;
        done += step;
        this.since += passed;
        unread += passed;
        if (unread >= .005 || left <= 0) {
          this.dark = this.lit() ? 0 : this.dark + unread;
          unread = 0;
        }
      }
      this.off = this.dark >= DARK;
    }
    /** As after putting a battery in, or with the memory just restored. */
    switchOn() {
      this.core.core30b_on(1);
      this.run(.8);
      this.core.core30b_on(0);
      this.run(1.2);
      this.since = 1;
      this.last = null;
    }
    frame() {
      const now = performance.now();
      const passed = Math.min(now - (this.last ?? now), 100) / 1000;
      this.last = now;
      if (passed > 0) this.run(passed);
      return passed > 0;
    }
    dispose() {}
  }

  let forced = null;   // for the tests: words to show instead of the core's
  function paint(calc, force = false) {
    let words = forced ?? calc.words();
    // Dark for a moment: the glass keeps what it showed.
    if (!words[0]) return false;
    // A restored calculator writes its glass again only at the next key: until
    // then, the saved picture.
    if (calc.restored) {
      if (words.subarray(1).every(word => !word)) words = calc.restored;
      else calc.restored = null;
    }
    const sum = words.join();
    if (!force && sum === calc.sum) return false;
    calc.sum = sum;
    calc.shown = words;
    draw(words);
    return true;
  }

  // ------------------------------------------------------------ the ROM

  /** FNV-1a: enough to tell one ROM from another. */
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
        if (!rom) throw new Error("This is a saved calculator. Choose the ROM first, then drop it here again.");
        say("");
        await page.dropState(file);
        return;
      }
      await start(bytes);
      say("");
      if (!rom) {
        await keepRom(bytes).catch(() => page.notice(
          "This browser would not keep the ROM: it will ask for it again next time."));
        chosen?.(bytes);
      } else if (identify(bytes) !== romId && host.view().confirm("Start over with this ROM? The calculator's memory will be erased.")) {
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
      if (!host.view().confirm("Go back to the ROM that came with this page? The calculator's memory will be erased.")) return;
      await page.startOver(host.store("readwrite", s => s.delete("rom")), included().then(identify));
    };
  }

  // A state file: a line of JSON and the backup memory.
  const MAGIC = `HP${NAME.toUpperCase()}STATE1\n`;
  async function readState(file) {
    const data = new Uint8Array(await file.arrayBuffer()), decoder = new TextDecoder();
    const end = data.indexOf(10, MAGIC.length);
    if (decoder.decode(data.subarray(0, MAGIC.length)) !== MAGIC || end < 0)
      throw new Error("this is not a saved state of this calculator");
    const header = JSON.parse(decoder.decode(data.subarray(MAGIC.length, end)));
    return { format: 1, build: header.build, rom: header.rom, saved: header.saved, screen: header.screen, state: data.slice(end + 1) };
  }

  // ------------------------------------------------- stack, registers, programs

  let view = null;            // "memory", "program", or null when the panel is shut
  let readAt = 0, drawn = null, given = null;   // given: a report in place of the core's, for the tests

  const SECTIONS = [["stack", "Stack"], ["state", "State"], ["register", "Memory registers"], ["financial", "Financial"]];

  function report(calc) {
    if (given !== null) return given;
    const at = calc.core.core30b_memory(), length = calc.core.core30b_memory_len();
    return new TextDecoder().decode(new Uint8Array(calc.core.memory.buffer, at, length).slice());
  }

  function element(tag, text) {
    const made = document.createElement(tag);
    if (text !== undefined) made.textContent = text;
    return made;
  }

  /** Fill the panel from the calculator, at most a few times a second and only when it changed. */
  function refreshPanel(calc, now = false) {
    if (!view || !calc || !now && performance.now() - readAt < 200) return;
    readAt = performance.now();
    const text = report(calc), chosen = $("program").value;
    const key = `${view} ${chosen} ${text}`;
    if (key === drawn) return;
    drawn = key;
    const items = text.split("\n").filter(Boolean).map(line => line.split("\t"));
    const body = $("memory-body");
    body.textContent = "";
    $("memory-note").hidden = items.length > 0;
    $("memory-note").textContent = "The calculator's memory cannot be read here yet.";
    if (!items.length) return;
    if (view === "program") {
      const steps = items.filter(([section, name]) => section === "program" && name === chosen);
      if (!steps.length) { body.append(element("p", `Program ${chosen} is empty.`)); return; }
      const list = element("ol");
      list.append(...steps.map(step => element("li", step[2] ?? "")));
      body.append(list);
      return;
    }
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

  function showPanel(next) {
    view = view === next ? null : next;
    $("memory-panel").hidden = !view;
    for (const [id, name] of [["memory-button", "memory"], ["program-button", "program"]])
      $(id).setAttribute("aria-pressed", String(view === name));
    $("memory-title").textContent = view === "program" ? "Program memory" : "Stack and registers";
    $("program-row").hidden = view !== "program";
    $("memory-copy").hidden = view === "program";
    drawn = null;
    refreshPanel(host.calc(), true);
  }

  function listenPanel() {
    $("program-button").hidden = !PROGRAMMABLE;
    $("memory-button").onclick = () => showPanel("memory");
    $("program-button").onclick = () => showPanel("program");
    $("memory-close").onclick = () => { showPanel(view); $("face").focus(); };
    $("program").onchange = () => refreshPanel(host.calc(), true);
  }

  // ------------------------------------------------------------ the model

  return {
    namespace: `${NAME}-lite`,
    screen: [WIDTH, HEIGHT],
    areaScaled: true,
    get face() { return overlay ? `${NAME}-overlay` : NAME; },
    stateName: `hp-${NAME}`,
    stateExtension: `${NAME}state`,
    restartable: false,
    keysWhileOff: true,
    crashMessage: "The calculator stopped with an error. Reload the page to go back to the last saved memory.",

    get romId() { return romId; },
    async load() {
      listen();
      listenPanel();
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
    create: async () => new Calculator30(await start(rom)),
    boot(calc) {
      calc.switchOn();
      return { shown: paint(calc), done: true };
    },
    paint,
    redraw: c => draw(last, c),
    // The 43 columns are one block, so it is their width that has to be whole pixels.
    dots: [MATRIX.pitch[0] * SCALE],
    zoom: "smart",
    blank: () => PAPER,
    // The glass has rounded corners, as the paper under it.
    placed() {
      const lcd = $("lcd");
      lcd.style.clipPath = `inset(0 round ${(lcd.getBoundingClientRect().height * .042).toFixed(2)}px)`;
    },
    off: calc => calc.off,
    // Also while off: the firmware has to run to wake up.
    frame(calc) {
      const ran = calc.frame();
      refreshPanel(calc);
      return ran;
    },
    powered(on) {
      page.notice(on ? "" : "The calculator is off. Press ON/CE.", !on);
      // "Off" is known half a second after the glass goes dark: save that too.
      if (!on) page.changed();
    },
    version: () => 0,
    waiting: calc => calc.waiting(),

    async snapshot(calc) {
      // The glass is dark after ON when it switches off, and for a moment after some other keys: which of them it was,
      // shows once the firmware has finished. Saved before that, one just switched off would come back as if it were on.
      // It is also lit and still empty for a moment before it is written again, and would come back empty.
      const empty = () => !calc.restored && calc.words().subarray(1).every(word => !word);
      for (let n = 0; n < 20 && !calc.off && !calc.asleep && (!calc.lit() || empty()); n++) calc.run(.05);
      if (!calc.off && !calc.asleep) paint(calc);
      const at = calc.core.core30b_save(), length = calc.core.core30b_saved_len();
      const state = new Uint8Array(calc.core.memory.buffer, at, length).slice();
      const screen = !calc.off && !calc.asleep && calc.shown ? Array.from(calc.shown) : null;
      return { format: 1, build: payload.build, rom: romId, saved: Date.now(), screen, state };
    },
    usable: record => record.format === 1 && record.build === payload.build && record.rom === romId && !!record.state,
    /** What a calculator saved by this version of the page needs and does not find here, or "". */
    otherRom: record => record.build === payload.build && record.rom !== romId ? "ROM" : "",
    async revive(record, calc) {
      fill(calc.core, record.state);
      if (calc.core.core30b_load() !== 0) throw new Error("the saved memory does not fit this calculator");
      if (record.screen?.length === 31) calc.restored = Uint32Array.from(record.screen);
      else calc.asleep = true;
      calc.run(1);
      return calc;
    },
    writeState: record => new Blob([MAGIC, JSON.stringify({ build: record.build, rom: record.rom, saved: record.saved, screen: record.screen }), "\n", record.state]),
    readState,
    size: record => record.state.length,
    files: () => null,
    holdsFiles: () => false,

    repeats: code => REPEATING_CODES.includes(code),
    mayRepeat: calc => !calc.events.length,

    setup(given) {
      page = given;
      // The lines between the dots, as the glass has them; without them the dots run together.
      grid = $("grid").checked = page.preference("grid", "1") === "1";
      $("grid").onchange = () => {
        grid = $("grid").checked;
        page.remember("grid", grid ? "1" : "0");
        if (host.calc()) page.paintScreen(true);
      };
      if (!PROGRAMMABLE) return;
      $("overlay-row").hidden = false;
      const show = on => {
        overlay = $("overlay").checked = on;
        page.reloadFace();
      };
      $("overlay").onchange = () => {
        page.remember("overlay", $("overlay").checked ? "1" : "0");
        show($("overlay").checked);
      };
      if (page.preference("overlay", "0") === "1") show(true);
    },
    hooks: () => ({
      press: code => page.tap(code),
      /** For the page's tests: a report to show instead of the calculator's (null: the calculator's). */
      memory: text => { given = text; refreshPanel(host.calc(), true); },
      /** The display as text: the number, the message line's dots, the annunciator bits. */
      display: () => {
        const words = host.calc()?.shown;
        if (!words) return null;
        const chars = { 0: " ", 8: "_", 64: "-", 63: "0", 6: "1", 91: "2", 79: "3", 102: "4", 109: "5", 125: "6", 7: "7", 127: "8", 111: "9" };
        let number = "";
        for (let n = 0; n < 12; n++) {
          number += chars[words[13 + n]] ?? "?";
          if (words[28] >> n & 1) number += ".";
        }
        return { number: number.trim(), dots: Array.from(words.subarray(1, 13)), lit: words[30] };
      },
      /** Show these words (see core30b_display) instead of the core's; null gives the glass back. */
      glass: words => { forced = words && Uint32Array.from(words); page.paintScreen(true); },
      waiting: () => !!host.calc()?.waiting(),
      off: () => !!host.calc()?.off,
    }),
  };
}
