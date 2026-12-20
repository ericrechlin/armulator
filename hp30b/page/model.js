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
  let page = null, coreModule = null, rom = null, romId = "";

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

  /** Draw the display's words (see core30b_display) on the screen. */
  function draw(words) {
    const c = sourcePaint;
    c.save();
    c.fillStyle = PAPER;
    c.fillRect(0, 0, WIDTH, HEIGHT);
    c.setTransform(SCALE, 0, 0, SCALE, -LEFT * SCALE, -TOP * SCALE);
    c.fillStyle = INK;
    c.font = "bold 44px Arial, Helvetica, sans-serif";
    for (let row = 0; row < 6; row++)
      for (let column = 0; column < 43; column++)
        if (words[1 + 2 * row + (column >> 5)] >>> (column & 31) & 1)
          c.fillRect(396 + column * 21.9, 508 + row * 25.2, 20.4, 23.6);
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
    if (bytes.length !== ROM_SIZE) throw new Error("This is not a 30b ROM image (it must be 131,072 bytes).");
    fill(core, bytes);
    if (core.core30b_start()) throw new Error("This is not a 30b ROM image.");
    return core;
  }
  function fill(core, bytes) {
    const at = core.core30b_input(bytes.length);
    new Uint8Array(core.memory.buffer, at, bytes.length).set(bytes);
  }

  // A press or release reaches the firmware only after the one before has had time
  // to be seen: the calculator misses a key held for a thousandth of a second.
  const HOLD = .06, BUSY_HOLD = .5;  // seconds of the calculator's time
  const IDLE_HOLD = .15;
  const WAKE_HOLD = .3;  // ON wakes a calculator that is off only if held this long
  // After waking by ON the firmware ignores keys until it first sleeps (about
  // 3.6 s as the core times it now): presses wait for that, at most this long.
  const WOKEN_LIMIT = 5;
  // The display goes dark for a moment whenever the calculator wakes; only longer is off.
  const DARK = .5;

  class Calculator30 {
    constructor(core) {
      Object.assign(this, { core, alive: true, off: false, last: null, owed: 0, events: [],
        since: 1, dark: 0, waking: false, woken: false, shown: null, restored: null, sum: "" });
    }
    key(code, down) {
      if (this.off) {
        // Only ON gets here, and the display is not back before it is let go.
        if (code === ON_KEY && down) this.events.push([code, true], [code, false]);
        return;
      }
      // A release without its press (after a switch off) does nothing.
      this.events.push([code, down]);
    }
    apply(code, down) {
      // ON/CE is a key of the matrix; a calculator that is off hears only its ON line.
      if (code === ON_KEY && (down ? this.off : this.waking)) {
        this.waking = down;
        this.woken = true;
        this.core.core30b_on(down ? 1 : 0);
      } else this.core.core30b_key(Math.floor(code / 6), code % 6, down ? 1 : 0);
    }
    /** Whether the next press (`down`) or release may reach the firmware now. */
    ready(down) {
      if (this.waking && !down) return this.since >= WAKE_HOLD;
      if (this.since < HOLD) return false;
      if (this.core.core30b_waiting() === 2) this.woken = false;
      if (down && this.woken) return this.since >= WOKEN_LIMIT;
      // A release waits until the display is lit again: let go sooner, some keys
      // show nothing. A press waits until the firmware has gone to sleep, or has
      // waited a while without going (it stays awake for a time after ON).
      if (this.since >= BUSY_HOLD) return true;
      if (!down) return this.dark === 0;
      const state = this.core.core30b_waiting();
      return state === 2 || state === 1 && this.since >= IDLE_HOLD;
    }
    waiting() {
      const state = this.core.core30b_waiting();
      if (state === 2) this.woken = false;
      return !this.events.length && !this.woken && this.since >= IDLE_HOLD && !!state;
    }
    words() {
      const at = this.core.core30b_display();
      return new Uint32Array(this.core.memory.buffer, at, 31).slice();
    }
    /** Run `seconds` of the calculator's time at the clock its firmware has set. */
    run(seconds, most = 3e6) {
      let done = 0, unread = 0;
      for (let left = seconds; left > 0 && done < most;) {
        if (this.events.length && this.ready(this.events[0][1])) {
          const [code, down] = this.events.shift();
          if (down) this.woken = false;
          this.apply(code, down);
          this.since = 0;
          this.dark = this.words()[0] ? 0 : Math.max(this.dark, 1e-9);
        }
        // Small steps: the firmware changes its clock as it goes, and one step is
        // counted at one clock. A long step loses keys.
        const clock = this.core.core30b_clock(), step = clock > 1e6 ? 256 : 64;
        this.core.core30b_run(step);
        const passed = step / clock;
        left -= passed;
        done += step;
        this.since += passed;
        unread += passed;
        if (unread >= .005 || left <= 0) {
          this.dark = this.words()[0] ? 0 : this.dark + unread;
          unread = 0;
        }
      }
      this.off = this.dark >= DARK;
    }
    /** As after putting a battery in, or with the memory just restored. */
    switchOn() {
      this.core.core30b_on(1);
      this.run(.3);
      this.core.core30b_on(0);
      this.run(.7);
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

  function paint(calc, force = false) {
    let words = calc.words();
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
      await start(bytes);
      say("");
      if (!rom) {
        await keepRom(bytes).catch(() => page.notice(
          "This browser would not keep the ROM: it will ask for it again next time."));
        chosen?.(bytes);
      } else if (identify(bytes) !== romId && confirm("Start over with this ROM? The calculator's memory will be erased.")) {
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
      if (!confirm("Go back to the ROM that came with this page? The calculator's memory will be erased.")) return;
      await host.store("readwrite", s => s.delete("rom"));
      location.reload();
    };
  }

  // A state file: a line of JSON and the backup memory.
  const MAGIC = "HP30BSTATE1\n";
  async function readState(file) {
    const data = new Uint8Array(await file.arrayBuffer()), decoder = new TextDecoder();
    const end = data.indexOf(10, MAGIC.length);
    if (decoder.decode(data.subarray(0, MAGIC.length)) !== MAGIC || end < 0)
      throw new Error("this is not a saved state of this calculator");
    const header = JSON.parse(decoder.decode(data.subarray(MAGIC.length, end)));
    return { format: 1, rom: header.rom, saved: header.saved, screen: header.screen, state: data.slice(end + 1) };
  }

  // ------------------------------------------------------------ the model

  return {
    namespace: "30b-lite",
    screen: [WIDTH, HEIGHT],
    faces: { portrait: "30b" },
    stateName: "hp-30b",
    stateExtension: "30bstate",
    restartable: false,
    crashMessage: "The calculator stopped with an error. Reload the page to go back to the last saved memory.",

    async load() {
      listen();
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
    blank: () => PAPER,
    off: calc => calc.off,
    // Also while off: the firmware has to run to wake up.
    frame: calc => calc.frame(),
    powered(on) { page.notice(on ? "" : "The calculator is off. Press ON/CE.", !on); },
    version: () => 0,
    waiting: calc => calc.waiting(),

    async snapshot(calc) {
      const at = calc.core.core30b_save(), length = calc.core.core30b_saved_len();
      const state = new Uint8Array(calc.core.memory.buffer, at, length).slice();
      const screen = !calc.off && calc.shown ? Array.from(calc.shown) : null;
      return { format: 1, build: payload.build, rom: romId, saved: Date.now(), screen, state };
    },
    usable: record => record.format === 1 && record.rom === romId && !!record.state,
    async revive(record, calc) {
      fill(calc.core, record.state);
      if (calc.core.core30b_load() !== 0) throw new Error("the saved memory does not fit this calculator");
      if (record.screen?.length === 31) calc.restored = Uint32Array.from(record.screen);
      calc.run(1);
      return calc;
    },
    lost: record => record.rom === romId ?
      "The saved memory could not be read, so the calculator started fresh." :
      "Another ROM: the calculator started fresh.",
    writeState: record => new Blob([MAGIC, JSON.stringify({ rom: record.rom, saved: record.saved, screen: record.screen }), "\n", record.state]),
    readState,
    size: record => record.state.length,
    files: () => null,
    holdsFiles: () => false,

    repeats: code => REPEATING_CODES.includes(code),
    mayRepeat: calc => !calc.events.length,

    setup(given) { page = given; },
    hooks: () => ({
      press: code => page.tap(code),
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
      waiting: () => !!host.calc()?.waiting(),
      off: () => !!host.calc()?.off,
    }),
  };
}
