// SPDX-License-Identifier: GPL-2.0-or-later
// The ePS6800 calculator for lite/app.js.
function createModel(host) {
  "use strict";
  const { $, payload } = host;
  const plus = MODEL.name === "300splus";
  $("keyboard").title = "Keyboard labels. Tab presses SHIFT and backtick presses ALPHA. Ctrl+Shift+Left Arrow leaves the keypad.";
  // Match each window's proportions.
  const WIDTH = 1060, HEIGHT = plus ? 420 : 424;
  const PAPER = plus ? "#82a6ae" : "#a4bc99", INK = plus ? "#112542" : "#1c2750";
  const SPEEDS = [.25, .5, 1, 2, 4, 8, 16];
  let page, module, rom, grid, speed, last;
  const view = (core, at, size) => new Uint8Array(core.memory.buffer, at, size);

  class Calculator {
    constructor(core) {
      this.core = core;
      this.alive = true;
      this.off = false;
      this.down = new Set();   // the keys that are held
      this.since = 1;
      this.seconds = 0;
      this.last = null;
    }
    run(seconds) {
      if (seconds <= 0) return;
      const ticks = Math.ceil(seconds * MODEL.hz);
      const result = this.core.run(ticks);
      this.seconds += ticks / MODEL.hz;
      if (result < 0) throw new Error("Unknown ePS6800 instruction");
      this.off = !!result;
      this.since += seconds;
    }
    key(code, down) {
      if (!MATRIX[code]) return;
      if (down) this.down.add(code);
      else this.down.delete(code);
      // Let each transition reach the firmware before a save, including
      // taps in the same browser frame and typing at the slowest speed.
      this.core.key(...MATRIX[code], +down);
      this.since = 0;
      this.run(down ? .09 : .10);
      // Lite defers key-up while powered off. The key that put the
      // calculator to sleep may already be up when ON next arrives.
      if (down && this.off) this.core.key(...MATRIX[code], 0);
    }
    display() {
      const at = this.core.display();
      return at ? view(this.core, at, 392).slice() : new Uint8Array(392);
    }
    dispose() {}
  }

  function clear(c) {
    c.fillStyle = PAPER;
    c.fillRect(0, 0, WIDTH, HEIGHT);
    const shade = c.createLinearGradient(0, 0, 0, 54);
    shade.addColorStop(0, "#12291770");
    shade.addColorStop(1, "#12291700");
    c.fillStyle = shade;
    c.fillRect(0, 0, WIDTH, 54);
  }
  const dot = (bytes, x, y) => (bytes[(y >> 3) * 98 + x] >> (y & 7)) & 1;
  // Common 31 drives the discrete indicators above the dot matrix.
  // Each is centred over its own position on the glass.
  const indicators = {
    0: ["S", 62], 3: ["A", 94], 7: ["M", 134], 12: ["STO", 187], 18: ["RCL", 250],
    25: ["STAT", 324], 55: ["D", 626], 58: ["R", 659], 61: ["G", 692],
    65: ["FIX", 733], 71: ["SCI", 787], 80: ["Math", 853], 84: ["down", 900], 87: ["up", 933],
    95: ["Disp", 984],
  };
  function showIndicators(c) {
    c.save();
    c.textAlign = "center";
    c.textBaseline = "middle";
    c.font = "bold 33px Arial, sans-serif";
    for (const [bit, [label, x]] of Object.entries(indicators)) {
      if (!dot(last, +bit, 31)) continue;
      c.fillStyle = INK;
      if (label === "up" || label === "down") {
        const d = label === "up" ? 1 : -1;
        c.beginPath();
        c.moveTo(x, 43-15*d);
        c.lineTo(x-14, 43+14*d);
        c.lineTo(x+14, 43+14*d);
        c.fill();
      } else if (label.length === 1 && label !== "M") {
        c.fillRect(x-12, 28, 24, 30);
        c.fillStyle = PAPER;
        c.fillText(label, x, 44, 19);
      } else {
        c.fillText(label, x, 44, label.length*18);
      }
    }
    c.restore();
  }
  function draw(c) {
    clear(c);
    if (!last) return;
    showIndicators(c);
    c.fillStyle = INK;
    host.dots(c, {x: 50, y: 82, columns: 96, rows: 31, pitch: [10, 10], size: [9, 9], grid},
      (x, y) => dot(last, x, 30 - y));
  }
  function paint(calc, force = false) {
    const lcd = calc.display();
    if (!force && last && lcd.every((v, i) => v === last[i])) return false;
    last = lcd;
    draw(host.screen.paint);
    return true;
  }

  const magic = "HP" + MODEL.name.toUpperCase() + "STATE1\n";
  /** Over all that is saved, not only the memory. */
  function checksum({ format, build, rom, saved, state }) {
    let hash = 2166136261;
    for (const part of [new TextEncoder().encode(JSON.stringify([format, build, rom, saved])), state])
      for (const x of part) hash = Math.imul(hash ^ x, 16777619) >>> 0;
    return hash;
  }
  const intact = item => item.state instanceof Uint8Array && item.sum === checksum(item);
  async function readState(file) {
    const bytes = new Uint8Array(await file.arrayBuffer()), text = new TextDecoder();
    const end = bytes.indexOf(10, magic.length);
    if (text.decode(bytes.subarray(0, magic.length)) !== magic || end < 0)
      throw new Error("this is not a saved state of this calculator");
    let item = {};
    try {
      const { format, build, rom, saved, sum } = JSON.parse(text.decode(bytes.subarray(magic.length, end)));
      item = { format, build, rom, saved, sum, state: bytes.slice(end + 1) };
    } catch { /* it is damaged */ }
    if (!intact(item)) throw new Error("the file is damaged");
    return item;
  }

  let typing = null, clipboardRequest = null;
  function stop() {
    clipboardRequest = null;
    if (typing) typing.stopped = true;
  }
  const LINE = 247, ROOM = 99;   // where the firmware keeps the length of the entry line, and what fits there
  /** How long the entry line is after these keys: tried on a copy, as the first key of a paste can begin a new line. */
  async function lineAfter(calc, codes) {
    const core = (await WebAssembly.instantiate(module, {})).exports;
    view(core, core.reset(), rom.length).set(rom);
    view(core, core.state(), core.length()).set(view(calc.core, calc.core.state(), calc.core.length()));
    if (!core.restore()) throw new Error("invalid processor state");
    const copy = new Calculator(core), length = () => view(core, core.state(), core.length())[LINE];
    const before = length();
    for (const code of codes) { copy.key(code, true); copy.key(code, false); }
    return before >= ROOM && length() >= ROOM ? ROOM + 1 : length();   // full already
  }
  async function paste(text) {
    const calc = host.calc();
    if (typing || !calc?.alive || host.booting() || calc.off) return;
    const codes = [];
    text = text.trim().replace(/\r\n?/g, "\n").replace(/\u2212/g, "-").replace(/×/g, "*").replace(/÷/g, "/");
    // Without the space 1 2 would become 12.
    if (/[\d.e]\s+[\d.e]|e\s+[+-]|e[+-]\s+\d/i.test(text)) {
      page.notice("Paste a number or calculation without a space or line break inside a number. Nothing was typed.");
      return;
    }
    // The calculator has room for 99 characters, and calculates with those when more are typed. One that begins
    // with an operator has Ans before it.
    const parts = text.split(/[=\n]/).map(part => part.replace(/\s/g, ""));
    if (parts.some(part => part.length + /^[+*\/]/.test(part) > ROOM)) {
      page.notice("The calculator takes at most 99 characters in one calculation. Nothing was typed.");
      return;
    }
    let sign = true;
    for (const ch of text) {
      if (ch !== "\n" && /\s/.test(ch)) continue;
      if (!"0123456789.+-*/()=\neE".includes(ch)) {
        page.notice("Cannot type “" + ch + "”. Nothing was pasted.");
        return;
      }
      if (sign && ch === "-") codes.push(...(plus ? PC_PAIRS["_"] : [9]));
      else codes.push(ch === "\n" ? 45 : PC_CHARS[ch.toLowerCase()]);
      sign = "+-*/(=\neE".includes(ch);
    }
    if (!codes.length) { page.notice("There is no text on the clipboard."); return; }
    if (parts[0]) {
      const lit = calc.display(), first = parts[0][0] === "-" && plus ? 2 : 1;
      const keys = [...dot(lit, 0, 31) ? [SHIFT_KEY] : [], ...dot(lit, 3, 31) ? [ALPHA_KEY] : [], ...codes.slice(0, first)];
      const request = clipboardRequest = {};
      const line = await lineAfter(calc, keys);
      if (request !== clipboardRequest || typing || host.calc() !== calc || !calc.alive || calc.off) return;
      if (line + parts[0].length - 1 > ROOM) {
        page.notice("Together with what is on the entry line this is more than the calculator's 99 characters. Press AC first. Nothing was typed.");
        return;
      }
    }
    const job = typing = {stopped: false};
    page.releaseAll();
    // A modifier can still be lit after the key itself was released.
    // Tap it again before typing the first character of the expression.
    const lcd = calc.display();
    if (dot(lcd, 0, 31)) page.tap(SHIFT_KEY);
    if (dot(lcd, 3, 31)) page.tap(ALPHA_KEY);
    $("paste").setAttribute("aria-pressed", "true");
    try {
      for (const code of codes) {
        if (job.stopped || host.calc() !== calc || !calc.alive || calc.off) break;
        page.tap(code);
        if (code === 45) calc.run(.6);
        await new Promise(resolve => setTimeout(resolve, 20));
      }
    } finally {
      $("paste").setAttribute("aria-pressed", "false");
      typing = null;
    }
  }

  return {
    namespace: MODEL.name + "-lite", face: MODEL.name, screen: [WIDTH, HEIGHT],
    areaScaled: true,
    stateName: "hp-" + MODEL.name, stateExtension: MODEL.name + "state",
    async load() {
      module = await WebAssembly.compile(await host.asset("core.wasm"));
      rom = await host.asset("rom.bin");
    },
    async create() {
      const core = (await WebAssembly.instantiate(module, {})).exports;
      view(core, core.reset(), rom.length).set(rom);
      return new Calculator(core);
    },
    boot(calc) {
      calc.run(.7);
      return {shown: paint(calc, true), done: true};
    },
    resetQuestion: "Press ON to clear the entry and return to the calculation screen?",
    reset(calc) {
      calc.key(ON_KEY, true);
      calc.key(ON_KEY, false);
      return calc;
    },
    frame(calc) {
      const now = performance.now();
      const elapsed = Math.min(100, now - (calc.last ?? now));
      calc.last = now;
      // The firmware repeats a held arrow after about half a second of its
      // own time. A held key therefore gets no more than real time, or an
      // ordinary press would repeat at the higher speeds.
      const rate = calc.down.size ? Math.min(1, SPEEDS[speed]) : SPEEDS[speed];
      if (!calc.off) calc.run(elapsed * rate / 1000);
      return true;
    },
    timing: calc => ({time: calc.seconds, clock: MODEL.hz}),
    dots: [10,10], paint, redraw: draw, clear,
    // Automatic power-off changes the saved calculator without a keypress.
    blank: () => PAPER, off: calc => calc.off, version: calc => Number(calc.off),
    placed() { $("lcd").style.borderRadius = "1.8% / 4.5%"; },
    powered(on) { page.notice(on ? "" : "The calculator is off. Press ON.", !on); },
    waiting: calc => !typing && (calc.off || calc.since >= .3),
    repeats: () => false, mayRepeat: () => false,
    driving: () => !!typing, stopDriving: stop, cancel: stop,

    async snapshot(calc) {
      const state = view(calc.core, calc.core.state(), calc.core.length()).slice();
      const item = {format: 1, build: payload.build, rom: MODEL.rom, saved: Date.now(), state};
      return {...item, sum: checksum(item)};
    },
    usable: item => item.format === 1 && item.build === payload.build && item.rom === MODEL.rom,
    otherRom: item => item.rom !== MODEL.rom && intact(item) ? "firmware" : "",
    async revive(item, calc) {
      const { core } = calc;
      if (!intact(item) || item.state.length !== core.length())
        throw new Error("the saved memory is damaged");
      view(core, core.state(), core.length()).set(item.state);
      if (!core.restore()) throw new Error("invalid processor state");
      calc.run(.2);
      return calc;
    },
    writeState: ({state, ...header}) => new Blob([magic, JSON.stringify(header), "\n", state]),
    readState, size: item => item.state.length, files: () => null, holdsFiles: () => false,
    setup(api) {
      page = api;
      grid = $("grid").checked = page.preference("grid", "1") === "1";
      $("grid").onchange = () => {
        grid = $("grid").checked;
        page.remember("grid", grid ? "1" : "0");
        if (host.calc()) page.paintScreen(true);
      };
      const slider = $("speed");
      const saved = page.preference("speed", "2");
      slider.value = /^[0-6]$/.test(saved) ? saved : "2";
      const update = () => {
        speed = +slider.value;
        $("speed-value").textContent = SPEEDS[speed] === 1 ? "1× real time" : SPEEDS[speed] + "×";
      };
      update();
      slider.oninput = () => { update(); page.remember("speed", slider.value); };
      // Stop before a touch becomes a key, and after the shared keyboard handler accepts a key.
      $("face").addEventListener("pointerdown", stop, true);
      document.body.addEventListener("keydown", event => { if (event.defaultPrevented) stop(); });
      $("paste").onclick = async () => {
        if (typing) { stop(); return; }
        const target = host.calc();
        if (!target?.alive || target.off || host.booting()) return;
        // Browser permission can outlast the calculator that requested it.
        const request = clipboardRequest = {};
        const current = () => clipboardRequest === request && target === host.calc() &&
          target.alive && !target.off && !host.booting() && !host.view().document.querySelector("dialog[open]");
        let text;
        try { text = await host.view().navigator.clipboard.readText(); }
        catch {
          if (!current()) return;
          $("paste-text").value = "";
          $("paste-dialog").showModal();
          return;
        }
        if (current()) await paste(text);
      };
      $("paste-type").onclick = () => { $("paste-dialog").close(); paste($("paste-text").value); };
      document.body.addEventListener("paste", event => {
        if (host.view().document.querySelector("dialog[open]") || event.target.closest?.("input, textarea, select")) return;
        clipboardRequest = null;
        event.preventDefault();
        paste(event.clipboardData.getData("text/plain"));
      });
      document.body.addEventListener("dragover", event => {
        if (event.dataTransfer.types.includes("Files")) event.preventDefault();
      });
      document.body.addEventListener("drop", event => {
        const file = event.dataTransfer.files[0];
        if (file) { event.preventDefault(); page.dropState(file); }
      });
    },
    hooks: () => ({
      press: code => page.tap(code), paste, off: () => host.calc()?.off,
      lcd: () => Array.from(host.calc().display()),
    }),
  };
}
