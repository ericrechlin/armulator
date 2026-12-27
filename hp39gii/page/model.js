// SPDX-License-Identifier: GPL-2.0-or-later
// The HP 39gII for the shared page (lite/app.js): the machine, its firmware,
// annunciators, contrast and power.
function createModel(host) {
  "use strict";
  const { $, payload } = host;
  // The core can also read the states written by the released 1.0 calculator.
  const compatible = build => build === payload.build || build === "3070b15d1f55a363334380ec";
  const sourcePaint = host.screen.paint;
  const WIDTH = 256, HEIGHT = 127;
  const IDLE_OFF = 10 * 60 * 1000;
  let page = null, coreModule = null, firmware = null, firmwareId = "";
  let glass = null;  // the glass around the screen, in screens: [x, y, width, height]

  // The first painting of the face can come before or after load() reads it.
  let drawn = null;
  function placeGlass() {
    if (!glass || !drawn) return;
    const { width, height, screen } = drawn, [x, y, w, h] = glass;
    for (const id of ["glass", "ann"]) Object.assign($(id).style, {
      left: `${100 * (screen.x + x * screen.w) / width}%`, top: `${100 * (screen.y + y * screen.h) / height}%`,
      width: `${100 * w * screen.w / width}%`, height: `${100 * h * screen.h / height}%`,
    });
  }

  // ------------------------------------------------------------ the cursor pad

  // Its button moves toward a pressed arrow and tips that way, as on the HP Prime: the
  // button is cut out of the resting picture and drawn shifted. With two arrows held,
  // the one pressed last wins.
  const LEAN = { 10: 0, 15: 90, 14: 180, 9: 270 };  // the direction of each, in degrees
  let padShape = null;  // the button's radius and travel, in widths of the pad's cover
  let held = [], restOf = null, rest = null;

  function drawPad(key, down, paint, full) {
    if (!Object.hasOwn(LEAN, key.code) || !padShape) return false;
    if (!down) held = held.filter(code => code !== key.code);
    else if (!held.includes(key.code)) held.push(key.code);
    const { x, y, w, h } = key.cover;
    paint.putImageData(full, 0, 0, x, y, w, h);
    if (!held.length) return true;
    if (restOf !== full) {
      restOf = full;
      rest = Object.assign(document.createElement("canvas"), { width: full.width, height: full.height });
      rest.getContext("2d").putImageData(full, 0, 0);
    }
    const cx = x + w / 2, cy = y + h / 2, r = padShape[0] * w;
    const turn = LEAN[held[held.length - 1]] * Math.PI / 180;
    const ox = padShape[1] * w * Math.cos(turn), oy = padShape[1] * w * Math.sin(turn);
    paint.save();
    const gap = paint.createLinearGradient(0, cy - r, 0, cy + r);
    gap.addColorStop(0, "#24221f");
    gap.addColorStop(1, "#4a4743");
    paint.fillStyle = gap;
    paint.beginPath();
    paint.arc(cx, cy, r + .5, 0, 2 * Math.PI);
    paint.fill();
    paint.beginPath();
    paint.arc(cx + ox, cy + oy, r, 0, 2 * Math.PI);
    paint.clip();
    paint.drawImage(rest, ox, oy);
    paint.translate(cx + ox, cy + oy);
    paint.rotate(turn);
    paint.fillStyle = "rgba(0,0,0,.035)";  // veils ever nearer the middle: the tip
    for (let i = 1; i <= 8; i++) paint.fillRect(r * (1 - i / 9.5), -r, r, 2 * r);
    paint.restore();
    return true;
  }

  // ------------------------------------------------------------ speed

  // The 39gII's processor runs at 80 MHz. The setting is a number of instructions a
  // second, or "auto": as many as this computer manages, but no more than that.
  const REAL_MIPS = 80, MIN_MIPS = 10, HOST_SHARE = .6;
  const speed = { chosen: "auto", host: 0, mips: REAL_MIPS, executed: 0, busy: 0 };
  let busyShown = false;
  function setBusy(busy) {
    if (busy === busyShown) return;
    busyShown = busy;
    $("reset-now").hidden = !busy;
  }

  function setSpeed() {
    const mips = speed.chosen === "auto" ?
      Math.round(Math.max(MIN_MIPS, Math.min(speed.host ? speed.host * HOST_SHARE : REAL_MIPS, REAL_MIPS))) :
      Number(speed.chosen);
    speed.mips = mips;
    host.calc()?.core.core39_speed(mips);
  }
  /** Learn from a frame how fast this computer runs the calculator. */
  function learn(executed, busy) {
    if (executed < 50000) return;  // waiting frames say nothing
    speed.executed += executed;
    speed.busy += busy;
    if (speed.busy < 40) return;
    const measured = speed.executed / speed.busy / 1000;
    speed.executed = speed.busy = 0;
    speed.host = speed.host ? (speed.host + measured) / 2 : measured;
    if (speed.chosen === "auto") setSpeed();
  }

  // ------------------------------------------------------------ paste

  // Text goes in as the keys that type it (paste.js). Each is sent when the firmware
  // has read the one before, so it follows the calculator, not the clock.
  // Where that would not type it, the calculator itself says so: six pointers to the soft keys it has now, each to
  // its entry in the firmware, the same in every language. One not named here takes text.
  const SOFT_KEY_ENTRIES = 0x1003a1c;
  const LISTS = new Set([
    0x45dd48, 0x45de20,  // Program Catalog: New; the first key after Other
    0x3f6988, 0x3f6a84,  // Note Catalog: New; the first key after Other
    0x3f61a4,            // Application Library: Save
    0x3f75d4,            // Lists: Edit
    0x3f7830,            // Matrices: Edit
    0x3f6298,            // Memory Manager: Clone
  ]);
  const MENUS = new Set([
    0x549474,            // Cancel under a menu or a choice; an open entry has another
    0x3f62e0,            // Characters: Echo
  ]);
  /** Why text would not arrive as text, or "". */
  function refusal(core) {
    const entries = Array.from({ length: 6 }, (_, i) => core.core39_peek32(SOFT_KEY_ENTRIES + 4 * i) >>> 0);
    // Under the hourglass (bit 4) a program runs that was started from the list; it may read the keys itself.
    if (entries.some(entry => LISTS.has(entry)) && !(core.core39_annunciators() & 16)) return "The calculator shows a list, not a text field.";
    if (entries.some(entry => MENUS.has(entry))) return "The calculator shows a message or a menu. Close it first.";
    return "";
  }

  let pasting = null;
  async function pasteText(text) {
    if (pasting) return;
    const calc = host.calc();
    if (!calc?.alive || host.booting() || calc.off) { page.notice("The calculator is off or still starting; nothing was typed."); return; }
    if (!text) { page.notice("There is no text on the clipboard."); return; }
    const { core } = calc;
    const refused = refusal(core);
    if (refused) { page.notice(refused.endsWith("first.") ? refused.replace(/\.$/, "; nothing was typed.") : `${refused} Nothing was typed.`, true); return; }
    const state = pasting = { stopped: false };
    $("paste").setAttribute("aria-pressed", "true");
    page.releaseAll();
    let drawn = performance.now(), why = "";
    // The core silently drops a key when full. Wait until it has read the
    // earlier keys, including any Shift or Alpha that changes what comes next.
    const caughtUp = async () => {
      const started = performance.now();
      while (calc.pending.length || core.core39_queued()) {
        if (state.stopped || !calc.alive) return false;
        if (performance.now() - started >= 120000) {
          why = "The calculator did not take the waiting keys.";
          return false;
        }
        calc.deliver();
        core.core39_run_ticks(1);
        await breathe();
      }
      return true;
    };
    /** Run until the key sent has been read and dealt with; the page gets its turn meanwhile. */
    const send = async code => {
      if (!await caughtUp()) return false;
      core.core39_key(code);
      // ON/C after Paste must not pair with a Shift pressed before it.
      calc.lastKey = code;
      page.changed();  // typed, as by hand: saved soon after the last key
      if (!await caughtUp()) return false;
      core.core39_run_ticks(1);
      await breathe();
      return true;
    };
    const breathe = async () => {
      if (performance.now() - drawn < 15) return;
      if (page.paintScreen()) page.drewScreen();
      annunciate(core.core39_annunciators());
      await new Promise(resume => {
        const timer = setTimeout(resume, 100);  // a hidden page gets no frames
        host.view().requestAnimationFrame(() => { clearTimeout(timer); resume(); });
      });
      drawn = performance.now();
    };
    /** SHIFT and ALPHA off: the plan counts on it. Bit 0 SHIFT, 2 and 3 ALPHA. */
    const clear = async () => {
      const lit = () => { core.core39_run_ticks(5); return core.core39_annunciators(); };
      if (lit() & 1 && !await send(SHIFT_KEY)) return;
      for (let i = 0; i < 2 && lit() & 12; i++) if (!await send(ALPHA_KEY)) return;
    };
    /** Home, by its only soft key, STO: "empty" when nothing but the cursor is on the entry line, or "used". */
    const entry = () => {
      const pixels = calc.pixels(), at = (x, y) => pixels[y * 256 + x], paper = at(255, 96);
      const plain = (left, right, top, bottom) => {
        for (let y = top; y < bottom; y++) for (let x = left; x < right; x++) if (at(x, y) !== at(left, top)) return false;
        return true;
      };
      if (at(0, 94) === paper || !plain(0, 256, 94, 95) || plain(0, 42, 112, 127)) return "";
      for (let key = 1; key < 6; key++) if (!plain(43 * key, 43 * key + 41, 112, 127)) return "";
      let columns = 0;
      for (let x = 0; x < 256; x++) if (!plain(x, x + 1, 95, 111) || at(x, 95) !== paper) columns++;
      return columns <= 2 ? "empty" : "used";
    };
    /** In an empty entry the minus key takes Ans, so a minus that starts a line there is the sign key. */
    const signed = async (code, before) => {
      if (code !== PASTE_MINUS || core.core39_annunciators() & 13) return code;
      // The line before may still be worked out.
      for (let ticks = 0; before === PASTE_ENTER && ticks < 300 && entry() === "used" && !state.stopped; ticks++) {
        core.core39_run_ticks(1);
        await breathe();
      }
      return entry() === "empty" ? PASTE_SIGN : code;
    };
    /** After a line: why the next one has no place to go, once the calculator has dealt with this one, or "". */
    const stopsHere = async () => {
      for (let ticks = 0, waiting = 0; waiting < 3 && ticks < 300 && !state.stopped; ticks++) {
        core.core39_run_ticks(1);
        waiting = core.core39_running() || core.core39_annunciators() & 16 ? 0 : waiting + 1;
        await breathe();
      }
      return refusal(core);
    };
    try {
      if (await caughtUp()) await clear();
      const { keys, left } = planPaste(text);
      let done = 0, told = 0;
      for (const code of keys) {
        if (why || state.stopped || !calc.alive) break;
        if (keys[done - 1] === PASTE_ENTER && (why = await stopsHere())) break;
        if (!await send(await signed(code, keys[done - 1]))) break;
        done++;
        if (performance.now() - told > 250) {
          told = performance.now();
          page.notice(`Typing: ${Math.floor(100 * done / keys.length)}% of ${keys.length.toLocaleString()} keys. Esc, or a click here, stops.`, true);
        }
      }
      if (!why) await clear();
      const missed = left.length ? ` Left out, no way to type them: ${left.join(" ")}` : "";
      page.notice(why ? `${why} Stopped after ${Math.floor(100 * done / keys.length)}%.${missed}` : state.stopped ? `Stopped after ${Math.floor(100 * done / keys.length)}%.${missed}` :
        `Typed ${[...text].length.toLocaleString()} characters.${missed}`, !!why || state.stopped || !!missed);
    } finally {
      pasting = null;
      $("paste").setAttribute("aria-pressed", "false");
      calc.touched();
      calc.last = null;
      if (page.paintScreen()) page.drewScreen();
    }
  }
  function setupPaste() {
    $("paste").onclick = async () => {
      if (pasting) { pasting.stopped = true; return; }
      const target = host.calc();
      const current = () => target?.alive && target === host.calc() && !host.booting() && !host.isOff();
      if (!current()) return;
      let text;
      try { text = await host.view().navigator.clipboard.readText(); }
      catch {
        if (!current()) return;
        $("paste-text").value = "";
        $("paste-dialog").showModal();
        return;
      }
      if (current()) await pasteText(text);
    };
    $("paste-type").onclick = () => { const text = $("paste-text").value; $("paste-dialog").close(); pasteText(text); };
    document.body.addEventListener("paste", event => {
      if (host.view().document.querySelector("dialog[open]") || event.target.closest?.("input, textarea, select")) return;
      event.preventDefault();
      pasteText(event.clipboardData?.getData("text/plain") ?? "");
    });
  }

  // ------------------------------------------------------------ contrast

  // 0..8; ON/C held with + or - changes it, or Ctrl and + or - on a keyboard.
  let contrast = 4, palette = [[196, 203, 196]];  // until setup() reads the setting
  function makePalette() {
    const f = contrast / 8, mix = (a, b, t) => a + (b - a) * t;
    const back = [mix(222, 170, f), mix(228, 178, f), mix(224, 168, f)], ink = [8, 10, 8];
    palette = [0, .25, .5, 1].map(x => x * (.7 + .3 * f))
      .map(depth => back.map((c, i) => Math.round(mix(c, ink[i], depth))));
    $("glass").style.background = `rgb(${palette[0]})`;   // the display has none: see #lcd in lite/page.html
    $("ann").style.color = `rgb(${palette[3]})`;
  }
  function setContrast(value) {
    contrast = Math.min(8, Math.max(0, value));
    page.remember("contrast", String(contrast));
    makePalette();
    const calc = host.calc();
    if (calc && !calc.off) page.paintScreen(true);
    page.notice(`Contrast ${contrast}`);
  }

  // ------------------------------------------------------------ annunciators

  let lit = 0;
  /** Bit n lights the shapes with data-ann="n". */
  function annunciate(mask) {
    if (mask === lit) return;
    lit = mask;
    for (const g of $("ann").querySelectorAll("g")) g.classList.toggle("on", (mask >> g.dataset.ann & 1) === 1);
  }

  // ------------------------------------------------------------ the machine

  /** A core with the firmware loaded, or an Error saying what is wrong with it. */
  async function start(bytes) {
    const core = (await WebAssembly.instantiate(coreModule, {})).exports;
    fill(core, bytes);
    const result = core.core39_start();
    if (result === 1) throw new Error("This is not a firmware.sb file (no STMP header).");
    if (result) throw new Error("This firmware has no readable application section.");
    return core;
  }
  function fill(core, bytes) {
    const at = core.core39_input(bytes.length);
    new Uint8Array(core.memory.buffer, at, bytes.length).set(bytes);
  }

  const CORE_QUEUE = 16;   // KEY_QUEUE_MAX in the core
  const PENDING_MAX = 240;
  class Calculator39 {
    constructor(core) {
      Object.assign(this, { core, alive: true, off: false, last: null, debt: 0, sum: null,
        pending: [], lastKey: -1, onHeld: false, onUsed: false, idle: 0, booted: 0, still: 0, bootSum: null });
      this.held = new Set();  // keys the core has been told are down (a program can ask with ISKEYDOWN)
    }
    /** A key goes down for the core when it goes down here and up when it comes up, so ISKEYDOWN sees it as long as it is held. */
    letGo(code) {
      if (!this.held.delete(code)) return;
      this.core.core39_key_up?.(code);
    }
    key(code, down) {
      if (!down) this.letGo(code);
      if (this.off) {
        if (code === ON_KEY && down) this.powerOn();
        return;
      }
      if (down) this.touched();
      if (code === ON_KEY) {
        // Sent on release, unless + or - were used meanwhile for the contrast.
        if (down) { this.onHeld = true; this.onUsed = false; }
        else if (this.onHeld) { this.onHeld = false; if (!this.onUsed) this.fire(ON_KEY); }
        return;
      }
      if (!down) return;
      if (this.onHeld && (code === 45 || code === 40)) {
        this.onUsed = true;
        setContrast(contrast + (code === 45 ? 1 : -1));
        return;
      }
      this.fire(code, true);
    }
    /** `first`: the key has just gone down and stays down until key() is told it is up. The firmware repeats a held arrow or Backspace. */
    fire(code, first = false) {
      if (this.off) return;
      this.touched();
      // OFF is Shift then ON/C: the Shift is taken back and the screen goes dark.
      if (code === ON_KEY && this.lastKey === SHIFT_KEY) {
        this.lastKey = -1;
        this.queue(SHIFT_KEY);
        this.powerOff();
        return;
      }
      this.lastKey = code;
      this.queue(code, first && code !== ON_KEY && !!this.core.core39_key_down && !this.held.has(code));
    }
    queue(code, holds = false) {
      this.deliver();
      const before = this.core.core39_queued();
      if (holds) {
        this.held.add(code);
        this.core.core39_key_down(code);
      } else this.core.core39_key(code);
      // The core lets only so many keys wait: one that found no place (a program that asks which keys are down has seen
      // it all the same) waits here. Far more than anyone types; but presses in a game must not all be typed after it.
      if (this.core.core39_queued() > before || this.pending.length >= PENDING_MAX) return;
      this.pending.push(code);
    }
    /** Hand over the keys that had to wait, in order, as the firmware takes those before them. */
    deliver() {
      while (this.pending.length && this.core.core39_queued() < CORE_QUEUE) this.core.core39_key(this.pending.shift());
    }
    touched() {
      clearTimeout(this.idle);
      this.idle = setTimeout(() => this.powerOff(), IDLE_OFF);
    }
    powerOff() {
      clearTimeout(this.idle);
      for (const code of [...this.held]) this.letGo(code);
      this.off = true;
    }
    powerOn() {
      this.off = false;
      this.last = null;
      this.debt = 0;
      this.touched();
    }
    /** Run as much as has passed on the clock; ticks are 10 ms each. */
    frame() {
      const now = performance.now();
      this.debt += Math.min(now - (this.last ?? now), 100) / 10;
      this.last = now;
      const ticks = Math.floor(this.debt);
      this.debt -= ticks;
      // In slices: where the computer cannot keep up, the calculator falls behind
      // the clock instead of the page stopping to answer.
      if (ticks > 0) {
        const { core } = this, before = core.core39_executed(), start = performance.now();
        const until = core.core39_ticks() + ticks;
        this.deliver();
        do core.core39_run_slice(until, 100000);
        while (core.core39_ticks() < until && performance.now() - start < 13);
        learn(core.core39_executed() - before, performance.now() - start);
        // A restored calculation can finish without a single new key. Wait for both queues and the
        // firmware to settle. Loading resets the core's idle counter, so give it two ticks first.
        if (this.resume && (core.core39_ticks() - this.resume.at >>> 0) >= 2) {
          if (this.pending.length || core.core39_queued() || core.core39_running()) this.resume.working = true;
          else {
            this.finished = this.resume.working;
            this.resume = null;
          }
        }
      }
      annunciate(this.core.core39_annunciators());
      return ticks > 0;
    }
    pixels() {
      const at = this.core.core39_frame();
      return at ? new Uint8Array(this.core.memory.buffer, at, WIDTH * HEIGHT) : null;
    }
    dispose() {
      clearTimeout(this.idle);
    }
  }

  /** Whether the calculator is worth saving: not one that has frozen or stopped. */
  function sound(calc) {
    try { return calc.core.core39_sound() === 1; } catch { return false; }
  }

  const checksum = pixels => {
    let sum = 0;
    for (let i = 0; i < pixels.length; i++) sum = (Math.imul(sum, 31) + pixels[i]) | 0;
    return sum;
  };

  function paint(calc, force = false) {
    const pixels = calc.pixels();
    if (!pixels) return false;
    const sum = `${contrast} ${checksum(pixels)}`;
    if (!force && sum === calc.sum) return false;
    calc.sum = sum;
    const image = sourcePaint.createImageData(WIDTH, HEIGHT);
    for (let i = 0; i < pixels.length; i++) image.data.set([...palette[pixels[i]], 255], 4 * i);
    sourcePaint.putImageData(image, 0, 0);
    return true;
  }

  // ------------------------------------------------------------ firmware

  /** FNV-1a: enough to tell one firmware file from another. */
  function identify(bytes) {
    let hash = 2166136261;
    for (let i = 0; i < bytes.length; i++) hash = Math.imul(hash ^ bytes[i], 16777619) >>> 0;
    return `${bytes.length}-${hash.toString(16)}`;
  }
  const storedFirmware = () => host.store("readonly", s => s.get("firmware")).catch(() => null);
  const keepFirmware = bytes => host.store("readwrite", s => s.put(bytes, "firmware"));
  const included = () => payload.files["firmware.sb"] ? host.asset("firmware.sb") : null;

  let chosen = null;  // resolves load() when it waits for a file
  async function take(file) {
    if (!file) return;
    const say = text => { $("loader-status").textContent = text; if (firmware) page.notice(text, !!text); };
    try {
      say(`Reading ${file.name}…`);
      const bytes = new Uint8Array(await file.arrayBuffer());
      if (page.isState(bytes)) {
        if (!firmware) throw new Error("This is a saved calculator. Choose the firmware first, then drop it here again.");
        say("");
        await page.dropState(file);
        return;
      }
      await start(bytes);
      say("");
      if (!firmware) {
        await keepFirmware(bytes).catch(() => page.notice(
          "This browser would not keep the firmware: it will ask for it again next time."));
        chosen?.(bytes);
      } else if (identify(bytes) !== firmwareId &&
          host.view().confirm("Start over with this firmware? The calculator's memory will be erased.")) {
        await page.startOver(keepFirmware(bytes), identify(bytes));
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
    for (const id of ["firmware-choose", "firmware-load"]) $(id).onclick = () => $("firmware-file").click();
    $("firmware-file").onchange = () => {
      const file = $("firmware-file").files[0];
      $("firmware-file").value = "";
      $("settings").close();
      take(file);
    };
    $("firmware-included").onclick = async () => {
      if (!host.view().confirm("Go back to the firmware that came with this page? The calculator's memory will be erased.")) return;
      await page.startOver(host.store("readwrite", s => s.delete("firmware")), included().then(identify));
    };
  }

  // A state file: a line of JSON and the core's saved bytes.
  const MAGIC = "39GIISTATE1\n";
  async function readState(file) {
    const data = new Uint8Array(await file.arrayBuffer()), decoder = new TextDecoder();
    const end = data.indexOf(10, MAGIC.length);
    if (decoder.decode(data.subarray(0, MAGIC.length)) !== MAGIC || end < 0)
      throw new Error("this is not a saved state of this calculator");
    const header = JSON.parse(decoder.decode(data.subarray(MAGIC.length, end)));
    return { format: 1, build: header.build, firmware: header.firmware, saved: header.saved, pending: header.pending, state: data.slice(end + 1) };
  }

  // ------------------------------------------------------------ the model

  return {
    namespace: "39gii-lite",
    screen: [WIDTH, HEIGHT],
    // One-bit-style text on a small screen: scale it by area, not through the browser.
    areaScaled: true,
    dots: [1],
    face: "39gii",
    stateName: "hp-39gii",
    stateExtension: "39giistate",
    // The core cannot reboot and keep the calculator's memory: see reset for what is lost when.
    resetQuestion: "Reset the calculator? This presses ON/C, which stops a running program and drops what is being entered. " +
      "If the calculator does not stop, it goes back to an earlier point, and what it stored since then is lost. " +
      "If there is none, the page asks again before it starts with empty memory.",
    crashMessage: "The calculator stopped with an error. Reload the page to go back to what was last saved. Reset calculator in Settings can lose programs and variables.",

    get romId() { return firmwareId; },
    async load() {
      listen();
      coreModule = await WebAssembly.compile(await host.asset("core.wasm"));
      // The glass and the screen as the face's source picture has them.
      const face = new TextDecoder().decode(await host.asset("faces/39gii.face"));
      const rect = name => face.match(new RegExp(`^# ${name} (.*)$`, "m"))[1].split(" ").map(Number);
      const [gx, gy, gw, gh] = rect("glass"), [x, y, w, h] = rect("screen");
      glass = [(gx - x) / w, (gy - y) / h, gw / w, gh / h];
      // The pad's button against the box it is repainted in.
      const [, , radius, travel] = rect("pad");
      const cover = Number(face.match(/^key 9 .* cover \S+ \S+ (\S+)/m)[1]);
      padShape = [radius / cover, travel / cover];
      placeGlass();

      let bytes = await storedFirmware() ?? await included();
      if (!bytes) {
        page.notice("");
        $("loader").hidden = false;
        bytes = await new Promise(resolve => { chosen = resolve; });
      }
      $("loader").hidden = true;
      firmware = bytes;
      firmwareId = identify(bytes);
      $("firmware-included").hidden = !payload.files["firmware.sb"];
    },
    create: async () => new Calculator39(await start(firmware)),
    installed() { annunciate(0); setBusy(false); },
    /** The reset button on the back. ON/C is held, which stops a running program and drops what is being
     * entered, and everything stored stays. Only a calculator that is still lost after that, or stopped with
     * an error, goes back to the core's checkpoint: before one of the last key presses it took while it waited for input.
     * Without one, as after opening a saved calculator that never waited since, it starts with empty memory, but only after
     * the stored calculator was made a file and the user has agreed; else null, and this one stays. */
    async reset(calc) {
      const later = ms => new Promise(done => setTimeout(done, ms));
      const { core } = calc;
      let lost = !calc.alive;
      if (!lost) try {
        // ON/C after Shift would be OFF, so a pending Shift is taken back first.
        if (core.core39_annunciators() & 1) core.core39_key(SHIFT_KEY);
        // By the calculator's own time, not the clock: on a slow computer it is far behind.
        const passed = async (ticks, enough = () => false) => {
          const end = core.core39_ticks() + ticks;
          while (calc.alive && !calc.off && core.core39_ticks() < end && !enough()) await later(50);   // off, it gets no time
        };
        core.core39_key_down(ON_KEY);
        await passed(60);
        core.core39_key_up(ON_KEY);
        await passed(250);   // longer than it takes the core to call a calculator busy
        await passed(750, () => core.core39_busy() !== 1);
        lost = !calc.alive || core.core39_busy() === 1;
      } catch { lost = true; }
      calc.dispose();   // no timer of the old session stays behind
      if (!lost) return new Calculator39(core);
      let kept = 0;
      try { kept = core.core39_warm_reset(); } catch { /* a core that stopped with an error */ }
      if (kept) {
        page.afterStart("The calculator could not be stopped, so it went back to an earlier point. What it stored since then is gone.", true);
        return new Calculator39(core);
      }
      if (!await page.mayEmpty()) return null;
      page.afterStart("There was nothing to go back to, so the calculator started with empty memory.", true);
      return new Calculator39(await start(firmware));
    },
    boot(calc) {
      const began = performance.now();
      while (performance.now() - began < 40) {
        calc.core.core39_run_ticks(10);
        calc.booted += 10;
        const pixels = calc.pixels();
        const sum = pixels?.some(p => p) ? checksum(pixels) : null;
        calc.still = sum !== null && sum === calc.bootSum ? calc.still + 10 : 0;
        calc.bootSum = sum;
        if (calc.still >= 100 || calc.booted >= 6000) break;
      }
      annunciate(calc.core.core39_annunciators());
      const done = calc.still >= 100 || calc.booted >= 6000;
      if (done) { calc.touched(); setSpeed(); }
      return { shown: paint(calc), done };
    },
    paint,
    blank: () => `rgb(${palette[0]})`,
    off: calc => calc.off,
    frame(calc) {
      const ran = !calc.off && calc.frame();
      // A program that does not end: offer Reset calculator on the toolbar.
      let busy = false;
      try { busy = !calc.off && calc.core.core39_busy() === 1; } catch { /* a core that stopped with an error */ }
      setBusy(busy);
      // Said once. A moment of doubt (just opened) is not worth a word.
      if (calc.off || calc.lostSaid || sound(calc)) calc.lostSince = 0;
      else if (performance.now() - (calc.lostSince ||= performance.now()) > 2000) {
        calc.lostSaid = true;
        page.notice("The calculator has stopped working and is not being saved. What was saved before is kept: reload the page to go back to it, or use Reset calculator in Settings.", true);
      }
      return ran;
    },
    powered(on) {
      if (!on) annunciate(0);
      page.notice(on ? "" : "The calculator is off. Press ON/C.", !on);
    },
    placed(width, height, screen) {
      drawn = { width, height, screen };
      placeGlass();
    },
    // Save once after a restored calculation finishes, never for the blinking cursor alone.
    version: calc => !!calc.finished,
    // One that has frozen is not saved over the one that is stored. A long program has not (see the core).
    sound,

    async snapshot(calc) {
      const at = calc.core.core39_save(), length = calc.core.core39_saved_len();
      const state = new Uint8Array(calc.core.memory.buffer, at, length).slice();
      return { format: 1, build: payload.build, firmware: firmwareId, saved: Date.now(), pending: calc.pending.slice(), state };
    },
    usable: record => record.format === 1 && compatible(record.build) && record.firmware === firmwareId && !!record.state,
    /** What a compatible saved calculator needs and does not find here, or "". */
    otherRom: record => compatible(record.build) && record.firmware !== firmwareId ? "firmware" : "",
    async revive(record, calc) {
      const { pending = [] } = record;   // version 1.0 had only the core's queue
      if (!Array.isArray(pending) || pending.length > PENDING_MAX || pending.some(key => !Number.isInteger(key) || key < 0 || key > 50))
        throw new Error("invalid keys in the saved calculator");
      fill(calc.core, record.state);
      if (calc.core.core39_load() !== 0) throw new Error("the saved memory does not fit this calculator");
      calc.pending = pending.slice();
      calc.resume = { at: calc.core.core39_ticks(), working: !!(pending.length || calc.core.core39_queued()) };
      calc.touched();
      calc.core.core39_speed(speed.mips);
      return calc;
    },
    writeState: record => new Blob([MAGIC,
      JSON.stringify({ build: record.build, firmware: record.firmware, saved: record.saved, pending: record.pending }), "\n", record.state]),
    readState,
    size: record => record.state.length,
    files: () => null,
    holdsFiles: () => false,

    drawKey: drawPad,
    // A held arrow is a held key for the calculator, whose firmware repeats it, so the computer's repeat and the
    // short release lite does before it would only interrupt it.
    repeats: () => false,
    driving: () => !!pasting,
    stopDriving: () => { if (pasting) pasting.stopped = true; },
    types: character => Object.hasOwn(CHARS, character),
    /** ALPHA and SHIFT as the character needs them, then its key. */
    typeChar(character) {
      const [code, alpha, shift] = CHARS[character], { core } = host.calc();
      // The annunciators once the keys so far have reached the firmware: bit 0 SHIFT, 2 and 3 ALPHA.
      const state = () => { core.core39_run_ticks(5); return core.core39_annunciators(); };
      if (state() & 1) page.tap(SHIFT_KEY);  // take back a pending SHIFT
      if (alpha) { if (!(state() & 12)) page.tap(ALPHA_KEY); }
      // Off from "next letter" takes two: locked, then off.
      else for (let i = 0; i < 2 && state() & 12; i++) page.tap(ALPHA_KEY);
      if (shift) page.tap(SHIFT_KEY);
      page.tap(code);
    },
    mayRepeat: () => true,

    setup(given) {
      page = given;
      contrast = Number(page.preference("contrast", "4"));
      if (!(contrast >= 0 && contrast <= 8)) contrast = 4;
      $("stage").insertBefore($("glass"), $("lcd"));
      makePalette();
      setupPaste();
      $("reset-now").onclick = () => $("restart").click();
      speed.chosen = page.preference("speed", "auto");
      $("speed").value = speed.chosen;
      if (!$("speed").value) $("speed").value = speed.chosen = "auto";
      $("speed").onchange = () => { speed.chosen = $("speed").value; page.remember("speed", speed.chosen); setSpeed(); };
      setSpeed();
      document.body.addEventListener("keydown", event => {
        if (!event.ctrlKey || event.altKey || event.metaKey || host.view().document.querySelector("dialog[open]")) return;
        if (["+", "=", "-"].includes(event.key)) setContrast(contrast + (event.key === "-" ? -1 : 1));
        else if (event.key.toLowerCase() === "z") { if (!event.repeat) page.tap(ON_KEY); }
        else return;
        event.preventDefault();
      });
    },
    hooks: () => ({
      press: code => page.tap(code),
      calc: () => host.calc(),
      pixels: () => Array.from(host.calc()?.pixels() ?? []),
      // As if the calculator had been left alone for ten minutes.
      idle: () => host.calc()?.powerOff(),
      off: () => !!host.calc()?.off,
      ticks: () => host.calc()?.core.core39_ticks() ?? 0,
      faults: () => host.calc()?.core.core39_faults() ?? 0,
      paste: pasteText,
      mips: () => speed.mips,
      executed: () => host.calc()?.core.core39_executed() ?? 0,
      contrast: () => contrast,
      annunciators: () => lit,
    }),
  };
}
