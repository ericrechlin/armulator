// SPDX-License-Identifier: GPL-2.0-or-later
// The HP Prime for the shared page (lite/app.js): the machine, its saved
// state, Paste, and files in and out.
function createModel(host) {
  "use strict";
  const { $, payload } = host;
  $("keyboard").title = "Keyboard labels. Home, End, PgUp and PgDn are Shift and an arrow. Ctrl+Shift+Left Arrow leaves the keypad.";
  const sourcePaint = host.screen.paint;
  let page = null, coreModule = null, transfer = null;
  const stats = new Statistics();
  const asset = path => host.asset(path);

  // ------------------------------------------------------------ the machine


  let fresh = null;
  // The firmware and the files it starts from are unpacked for each start and not
  // kept: together they are 17 MB that nothing needs between starts.
  async function createMachine(userDisk) {
    // The machine load() made to learn what a fresh one looks like has not run: it is the first one handed out.
    const waiting = fresh;
    fresh = null;
    if (waiting && !userDisk) return waiting;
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

  const localTime = () => {
    const now = new Date();
    return now.getTime() - now.getTimezoneOffset() * 60000;
  };
  let clock = null;   // the calculator it was set on, and what its clock showed when its own time was 0, in ms
  const setClock = () => {
    const ex = host.calc()?.machine.ex;
    if (!ex) return;
    const seconds = Math.floor(localTime() / 1000);
    ex.prime_set_clock(seconds);
    clock = { ex, start: (seconds - Math.floor(Number(ex.prime_clock_ms()) / 1000)) * 1000 };
  };
  /**
   * The clock takes whole seconds and keeps its own milliseconds, so once set it is up to a second behind the computer
   * or ahead of it, and it runs on by itself. Set again and again, it went back whenever the calculator was a little
   * ahead, and Time in a program with it. So it is set only when it is a second behind, which never turns it back, or
   * two ahead: the computer has another time then, or the two have slowly drifted apart.
   */
  const keepClock = () => {
    const ex = host.calc()?.machine.ex;
    if (!ex || clock?.ex !== ex) return setClock();
    const behind = localTime() - clock.start - Number(ex.prime_clock_ms());
    if (behind >= 1000 || behind <= -2000) setClock();
  };

  function chooseSpeed() {
    const chosen = $("speed").value;
    host.calc()?.chooseSpeed(chosen === "auto" ? null : Number(chosen));
  }

  let booting = false;
  /** From reset to the first screen as fast as the computer can. */
  function boot(calc) {
    const start = performance.now();
    let executed = 0, steps = 0, shown = false;
    const from = calc.machine.ex.prime_clock_ms();
    // Idle time passes almost for free here: without a limit, minutes of it in one go once the
    // calculator is up, and after five or so it switches itself off.
    while (performance.now() - start < 40 && calc.alive && calc.machine.ex.prime_clock_ms() - from < 3000n) {
      const before = calc.executed();
      // Set the clock each time round, or the firmware would paint a time that is ahead.
      setClock();
      calc.advance(20);
      executed += calc.executed() - before;
      steps += 20 * calc.stepsPerMs;
    }
    calc.translator.poll();
    if (paint(calc)) booting = shown = true;
    // Done when the screen is up and the firmware mostly waits.
    const done = (booting && executed < steps * .5) || calc.machine.ex.prime_clock_ms() > 20000n;
    if (done) {
      booting = false;
      calc.last = null;
      calc.debt = 0;
      setClock();
    }
    return { shown, done };
  }

  function paint(calc, force = false) {
    const { machine } = calc;
    if (!machine.syncActiveLcd()) return false;
    const frame = machine.blit();
    if (!(frame.changed || (force && frame.status === 0))) return false;
    sourcePaint.putImageData(new ImageData(machine.framebufferView().slice(), frame.w, frame.h), 0, 0);
    return true;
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
  async function snapshot(calc, held) {
    const { machine } = calc;
    // All of this happens before the first await, so the files and the memory agree.
    // A key let go is still down for the firmware until its release, which may wait, has reached it.
    const first = new Map();
    for (const [kind, code, down] of calc.pending) if (kind === "key" && !first.has(code)) first.set(code, down);
    const letGo = [...first].filter(([, down]) => !down).map(([code]) => KEYCODES.indexOf(code));
    held = [...new Set([...held, ...letGo])];
    const disk = machine.saveDisk();
    const memory = machine.ex.memory.buffer;
    const size = memory.byteLength;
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
  /** Not to be read the next time either, unlike when the memory was short or the drive did not answer. */
  const damaged = () => Object.assign(new Error("The saved calculator is damaged."), { damaged: true });
  async function gunzip(blob) {
    const packed = await blob.arrayBuffer();
    try {
      return new Uint8Array(await new Response(
        new Blob([packed]).stream().pipeThrough(new DecompressionStream("gzip"))).arrayBuffer());
    } catch (error) {
      throw error instanceof TypeError ? damaged() : error;
    }
  }
  /** The saved pages, one after the other. */
  async function unpackPages(record) {
    if (!(Array.isArray(record.chunks) && record.chunks.every(c => Array.isArray(c) &&
          Number.isInteger(c[0]) && Number.isInteger(c[1]) && c[0] >= 0 && c[1] >= 0)))
      throw damaged();
    const out = new Uint8Array(record.indexes.length * PAGE);
    let at = 0, from = 0;
    for (const [count, length] of record.chunks) {
      if (at + count * PAGE > out.length || from + length > record.pages.size)
        throw damaged();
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
      throw damaged();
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

  // A state file: a line of JSON, the changed page numbers, the files, the pages.
  const MAGIC = "PRIMESTATE1\n";
  function writeState(record) {
    const header = { build: record.build, base: record.base, size: record.size, held: record.held,
      pages: record.indexes.length, disk: record.disk.length, chunks: record.chunks, saved: record.saved };
    return new Blob([MAGIC, JSON.stringify(header), "\n", record.indexes, record.disk, record.pages]);
  }

  async function readState(file) {
    const head = new Uint8Array(await file.slice(0, 65536).arrayBuffer());
    const text = new TextDecoder().decode(head);
    const end = text.indexOf("\n", MAGIC.length);
    if (!text.startsWith(MAGIC) || end < 0) throw new Error("This is not an HP Prime state file.");
    let header;
    try { header = JSON.parse(text.slice(MAGIC.length, end)); }
    catch { throw new Error("The state file is damaged."); }
    let offset = end + 1; // the header is plain ASCII
    const { pages, disk } = header ?? {};
    if (!(Number.isInteger(pages) && pages >= 0 && pages <= 262144 &&
          Number.isInteger(disk) && disk >= 0 && offset + 4 * pages + disk <= file.size))
      throw new Error("The state file is damaged.");
    const indexes = new Uint32Array(await file.slice(offset, offset += 4 * pages).arrayBuffer());
    const userDisk = new Uint8Array(await file.slice(offset, offset += disk).arrayBuffer());
    return { ...header, indexes, disk: userDisk, pages: file.slice(offset) };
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

  // ------------------------------------------------------------ paste

  // Text goes in as the keys that produce it (see paste.js), at a speed the
  // calculator keeps up with, and can be stopped.
  let pasting = null;
  /** A fingerprint of the soft-key row at the bottom of the screen. */
  function softKeys(x = 0, width = 106) {
    const { data } = sourcePaint.getImageData(x, 228, width, 12);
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
    host.view().requestAnimationFrame(() => { clearTimeout(timer); resume(); });
  });
  /**
   * Gives the page its turn (drawing, events, Esc, clicks) every 15 ms of work. The
   * time of the last turn belongs to the whole paste, not to one wait: a key that
   * settles in a millisecond would otherwise never let the page breathe.
   */
  async function breathe() {
    if (performance.now() - pasting.breathed < 15) return;
    if (page.paintScreen()) page.drewScreen();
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
    const { ex } = host.calc().machine;
    let quiet = 0;
    for (let tries = 0; tries < 20000 && quiet < slices && !pasting.stopped && host.calc().alive; tries++) {
      await breathe();
      const total = ex.prime_instructions(), waiting = ex.prime_idle_steps();
      setClock();
      host.calc().advance(2);
      const span = Number(ex.prime_instructions() - total), worked = span - Number(ex.prime_idle_steps() - waiting);
      quiet = !host.calc().pending.length && ex.prime_queued_input() === 0 && span > 0 && worked < span * .15 ? quiet + 1 : 0;
    }
    if (page.paintScreen()) page.drewScreen();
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
      page.send(key, true);
      await frame();
      page.send(key, false);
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

  // ------------------------------------------------------------ reset

  // Reset runs the calculator itself and goes by what the calculator does, never by
  // the clock on the wall: a slow computer only takes longer. The limits are in the
  // calculator's own milliseconds.
  let resetting = null;
  /** Runs `calc` until `done()`, for at most `ms` of its time; false when that passes first. */
  async function runUntil(calc, done, ms) {
    const { ex } = calc.machine, from = ex.prime_clock_ms();
    // A calculator whose clock no longer moves (one that is off) ends the wait too.
    for (let last = from, still = 0; still < 5000;) {
      if (!calc.alive || host.calc() !== calc) return false;
      if (done()) return true;
      if (ex.prime_clock_ms() - from >= BigInt(ms)) return false;
      if (performance.now() - resetting.breathed >= 15) {
        if (page.paintScreen()) page.drewScreen();
        await frame();
        resetting.breathed = performance.now();
      }
      setClock();
      calc.advance(2);
      const now = ex.prime_clock_ms();
      still = now === last ? still + 1 : 0;
      last = now;
    }
    return done();
  }
  const taken = calc => !calc.pending.length && calc.machine.ex.prime_queued_input() === 0;
  /** A test for runUntil: the firmware has read every key and mostly waits, three slices running. */
  function waits(calc) {
    const { ex } = calc.machine;
    let total = ex.prime_instructions(), idle = ex.prime_idle_steps(), quiet = 0;
    return () => {
      const span = Number(ex.prime_instructions() - total), worked = span - Number(ex.prime_idle_steps() - idle);
      if (span > 0) {
        quiet = taken(calc) && worked < span * .15 ? quiet + 1 : 0;
        total += BigInt(span);
        idle = ex.prime_idle_steps();
      }
      return quiet >= 3;
    };
  }
  /** Presses a key and lets it go, each seen by the firmware before the next step. */
  async function press(calc, code, held = 0) {
    calc.key(code, true);
    await runUntil(calc, () => taken(calc), 10000);
    if (held) await runUntil(calc, () => false, held);
    calc.key(code, false);
    await runUntil(calc, () => taken(calc), 10000);
    await runUntil(calc, waits(calc), 5000);
  }
  /** Switches the calculator off with its own keys; true when it is off and its drive is written. */
  async function switchOff(calc) {
    const { ex } = calc.machine, off = () => !!ex.prime_powered_off();
    // Held, ON stops a running program (which looks at the key only now and then) and drops an unfinished entry.
    if (!off()) await press(calc, ON_KEY, 600);
    for (let attempt = 0; attempt < 3 && !off(); attempt++) {
      paint(calc, true);   // Shift as the calculator has it now, not as an earlier frame showed it
      if (!modifiers().shift) await press(calc, SHIFT_KEY);
      calc.key(ON_KEY, true);
      calc.key(ON_KEY, false);
      await runUntil(calc, off, 10000);
    }
    // The firmware writes its drive before it switches off, and runs no further then.
    return off();
  }
  // The soft keys of an open entry outside Home, of a message or menu, and of a field with a list to choose from.
  const CANCEL_OK = 4243934981, ONLY_OK = 154582420, CHOOSE = 112228346;
  // What the calculator itself says it shows: six pointers to the soft keys it has now, each to its entry in the
  // firmware. A list has soft keys of its own, also under a menu opened from them. One not named here takes text.
  const SOFT_KEY_ENTRIES = 0x3360d38c;
  const LISTS = new Set([
    0x30c45a90,  // Program Catalog: New
    0x30c45250,  // Note Catalog: New
    0x30c2f95c,  // Application Library: Reset
    0x30c40814,  // Lists: Delete
    0x30c43744,  // Matrices: Delete
    0x30c43b68,  // Memory Manager: Info
    0x30c43a3c,  // its User Variables: Reset
    0x30c43af8,  // its Backups: the second key
  ]);
  const MENUS = new Set([
    0x30c42a6c,  // Toolbox: CAS
    0x30c46b50,  // Vars: the second key
    0x30c46cc8,  // Menu: Cancel
  ]);
  function shows(entries) {
    const { ex } = host.calc().machine;
    for (let i = 0; i < 6; i++) if (entries.has(ex.prime_peek32(SOFT_KEY_ENTRIES + 4 * i))) return true;
    return false;
  }
  /**
   * Whether a program has the screen that was started from a list. The calculator keeps the list's soft keys then, but
   * the program may read the keys itself. Its hourglass shows, or it has drawn over that and the title bar.
   */
  function programShows() {
    const { data } = sourcePaint.getImageData(0, 8, 271, 8), rows = new Set();   // below the Shift and Alpha marks
    for (let y = 0; y < 8; y++) {
      const [left, right] = [2, 270].map(x => data.slice(4 * (271 * y + x), 4 * (271 * y + x) + 3).join());
      if (left !== right) return true;
      rows.add(left);
    }
    return rows.size < 4 || programRunning();  // the bar is shaded from top to bottom
  }
  /** Why text would not arrive as text, or "". */
  function refusal() {
    if (shows(LISTS) && !programShows()) return "The calculator shows a list, not a text field.";
    if (shows(MENUS)) return "The calculator shows a message or a menu. Close it first.";
    if (softKeys(0, 52) === CHOOSE || softKeys(53, 52) === CHOOSE) return "A choice is selected on the calculator, not a text field.";
    if (softKeys(212, 108) === ONLY_OK) return "The calculator shows a message or a menu. Close it first.";
    return "";
  }
  /** How high the line over an entry is: 202 when the entry is one line of text, less when it shows
   *  a fraction, power or root, 0 when nothing is being entered (or it is a program or a note). */
  function entryLine() {
    if (!HOME_SOFT_KEYS.includes(softKeys()) && softKeys(212, 108) !== CANCEL_OK) return 0;
    const { data } = sourcePaint.getImageData(0, 30, 320, 174);
    const color = (x, y) => { const i = (y * 320 + x) * 4; return data[i] << 16 | data[i + 1] << 8 | data[i + 2]; };
    const line = y => {
      const c = color(0, y);
      for (let x = 1; x < 320; x++) if (color(x, y) !== c) return false;
      return color(0, y - 1) !== c && color(319, y - 1) !== c && color(319, y + 1) !== c;
    };
    for (let y = 202 - 30; y > 0; y--) if (line(y)) return y + 30;
    return 0;
  }
  const raised = () => entryLine() > 0 && entryLine() < 202;
  /** Nothing but the cursor is on the entry line. */
  function entryEmpty() {
    if (entryLine() !== 202) return false;
    const { data } = sourcePaint.getImageData(0, 204, 320, 14), columns = new Set();
    for (let x = 0; x < 320; x++) for (let y = 0; y < 14; y++) {
      const i = (y * 320 + x) * 4;
      if (data[i] !== data[1276] || data[i + 1] !== data[1277] || data[i + 2] !== data[1278]) columns.add(x);
    }
    return columns.size <= 2;
  }

  // ------------------------------------------------------------ closing brackets

  // The calculator closes a bracket as soon as it is opened. So one that is typed on the computer
  // steps over the one that is there, and is typed only where there is none.
  const open = new OpenThings();
  let typing = null;   // keys of the computer that wait for one that is being closed
  const CLOSERS = { ")": [28], "]": [SHIFT_KEY, 38], "}": [SHIFT_KEY, 33] };
  function closes(character) {
    if (!(character in CLOSERS) && character !== '"' || pasting || resetting || programRunning()) return false;
    return open.steps(character, true) > 0 || character !== '"' && editing();
  }
  // HP's repeat of a held key, in the memory of firmware 2.4.2: the interface object, in it the number of the
  // timer that runs (0: none), the 12 timers of 16 bytes, each with its period and its end in ms, and the ms
  // counted so far, in steps of 10.
  const INTERFACE = 0x30d6a910, REPEAT_TIMER = 0x98, TIMERS = 0x30d6a914, MILLISECONDS = 0x30d69dc0;
  /** Whether that timer ends within the next moments. Also true for numbers that make no sense. */
  function repeatFallsDue() {
    const { ex } = host.calc().machine, read = at => ex.prime_peek32(at) >>> 0;
    const inRam = at => at >= (ex.prime_ram_base() >>> 0) && at < (ex.prime_ram_base() >>> 0) + ex.prime_ram_len();
    const object = read(INTERFACE), timers = read(TIMERS);
    if (!inRam(object) || !inRam(timers)) return true;
    const number = read(object + REPEAT_TIMER);
    if (!number) return false;
    if (number > 12) return true;
    const timer = timers + 16 * (number - 1), period = read(timer);
    const left = read(timer + 4) - read(MILLISECONDS) | 0;
    return !period || left < 30 || left > period + 20;
  }
  /**
   * Presses a key for a paste; false if it was not pressed, because the paste has stopped. A press of an arrow
   * or Backspace starts HP's timer for repeating it, 400 ms, and letting go does not stop it: when it ends, HP
   * looks whether the key is down at that moment. The same key pressed again just then would repeat and act as
   * well: a Backspace takes two characters, an arrow moves twice. The end can also come later than 400 ms, as
   * HP starts its timers again when its clock has gone back. So the paste looks at the timer itself, and rather
   * stops than presses into its end.
   */
  let pressed = null;
  async function pastePress(code) {
    const calc = host.calc();
    if (EDITING_KEYS.includes(code) || code === pressed) {
      for (let slices = 0; !pasting.stopped && calc.alive && repeatFallsDue(); slices++) {
        if (slices === 500) {  // a second of the calculator's time
          pasting.stopped = true;
          pasting.why = "The calculator was not ready for the next arrow or Backspace, which could have acted twice.";
          break;
        }
        await breathe();
        setClock();
        calc.advance(2);
      }
    }
    if (pasting.stopped || !calc.alive) return false;
    pressed = code;
    page.send(code, true);
    return true;
  }
  async function tapSettled(code) {
    if (code === KEY_RIGHT || code === KEY_LEFT || code === KEY_DELETE) await settled(150);
    if (!await pastePress(code)) return;
    await settled(1);
    page.send(code, false);
    await settled(1);
  }
  async function typeClosing(character) {
    const steps = () => open.steps(character, raised());
    if (open.steps(character, true)) {
      await settled(150);
      if (modifiers().shift) await tapSettled(SHIFT_KEY);
      const count = steps();
      for (let i = 0; i < count && !pasting.stopped; i++) await tapSettled(KEY_RIGHT);
      return;
    }
    if (!(character in CLOSERS) || !await clearModifiers()) return;
    for (const code of CLOSERS[character]) await tapSettled(code);
    await settled(PASTE_OPEN_SETTLE);
    for (const code of [KEY_LEFT, SHIFT_KEY, KEY_DELETE, KEY_RIGHT]) if (!pasting.stopped) await tapSettled(code);
  }
  async function typeQueued(first) {
    typing = [first];
    pasting = { stopped: false, breathed: performance.now() };
    try {
      while (typing.length && !pasting.stopped && host.calc()?.alive) {
        const name = typing.shift(), lower = name.toLowerCase();
        if (open.steps(name, true) || name in CLOSERS) await typeClosing(name);
        else if (Object.hasOwn(PC_PAIRS, name)) for (const code of PC_PAIRS[name]) await tapSettled(code);
        else {
          const code = PC_CHARS[lower] ?? PC_CODES[name];
          if (code !== undefined) await tapSettled(code);
        }
      }
      if (pasting.why) page.notice(`Stopped. ${pasting.why}`, true);
    } finally {
      pasting = typing = null;
    }
  }

  async function pasteText(text) {
    if (pasting || resetting) return;
    if (!host.calc()?.alive || host.booting() || host.isOff()) { page.notice("The calculator is off or still starting; nothing was typed."); return; }
    if (![...text].length) { page.notice("There is no text on the clipboard."); return; }
    const state = pasting = { stopped: false, breathed: performance.now() };
    $("paste").setAttribute("aria-pressed", "true");
    page.releaseAll();
    let plan = { ops: [], left: [], tabs: false }, refused = "";
    try {
      await settled(30);
      refused = refusal();
      if (refused) {
        pasting = null;
        $("paste").setAttribute("aria-pressed", "false");
        page.notice(refused.endsWith("first.") ? refused.replace(/\.$/, "; nothing was typed.") : `${refused} Nothing was typed.`, true);
        return;
      }
      if (!await clearModifiers() && !state.stopped) page.notice("Shift or Alpha would not switch off; the text may come out wrong.", true);
      // after this: the soft keys are those of the plain screen
      plan = planPaste(text, { autoIndent: inProgramEditor(), cas: inCas(), math: !inProgramEditor() });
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
        if (state.stopped || !host.calc().alive) break;
        // a menu or table opening: a while, not just a moment; after a bracket: longer
        if (op.settle) await settled(op.settle === true ? 30 : op.settle);
        // After a line break: an error the calculator shows would take the next key, and a list to choose from all of them.
        if (op.line && !editor && (refused = refusal())) state.stopped = true;
        if (state.stopped) break;
        if (op.settle) continue;
        if (op.touch) {
          host.calc().touch(...op.touch, TOUCH.begin);
          host.calc().touch(...op.touch, TOUCH.end);
          page.changed();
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
          if (op.leaves && !raised()) { done++; continue; }
          if (op.spare) {
            await settled(done < 4 ? 150 : 1);
            if (entryLine()) { done++; continue; }
          }
          let code = op.key;
          if (op.first !== undefined) {
            await settled(150);
            if (entryEmpty()) code = op.first;
            else if (!entryLine()) {
              // The first key opens the entry of a formula or cell. If the minus did and took Ans: again, with the sign.
              await tapSettled(op.key);
              await settled(150);
              if (!entryLine()) { done++; continue; }
              await tapSettled(KEY_ESC);
              await settled(150);
              code = op.first;
            }
          }
          for (let attempt = 0; attempt < 4; attempt++) {
            const before = watch ? bodyPixels() : null;
            if (!await pastePress(code)) break;
            await settled(1);
            page.send(code, false);
            await settled(op.key === KEY_ENTER ? 150 : 1);  // 300 ms of calculator time after a line break
            if (!watch) break;
            let moved = false;
            for (let slice = 0; slice < 250 && !moved && !state.stopped; slice++) {  // up to half a second
              await breathe();
              page.paintScreen();
              moved = pixelsApart(before, bodyPixels()) > 60;  // more than the blinking cursor
              if (!moved) { setClock(); host.calc().advance(2); }
            }
            if (moved || state.stopped) break;
            again++;
          }
          done++;
        }
        if (performance.now() - shown > 250) {
          shown = performance.now();
          page.notice(`Typing: ${Math.floor(100 * done / typed)}% of ${typed.toLocaleString()} keys. Esc, or a click here, stops.`, true);
        }
      }
      if (!state.stopped) await clearModifiers();
      if (state.why) refused = state.why;
    } finally {
      pasting = null;
      $("paste").setAttribute("aria-pressed", "false");
    }
    if (!host.calc()?.alive) return;  // it stopped with an error, and the page says so: not "Typed"
    const home = text.includes("[") && HOME_SOFT_KEYS.includes(softKeys()) ?
      " In Home, brackets make matrices from templates unless Entry is Algebraic (Shift+Home)." : "";
    const left = plan.left.length ? ` Left out, no way to type them: ${plan.left.join(" ")}.` : "";
    const tabs = (plan.tabs ? " Tabs became spaces." : "") + (again ? ` ${again} line break${again > 1 ? "s were" : " was"} sent again.` : "");
    page.notice(state.stopped ? `Stopped after ${Math.floor(100 * done / typed)}%.${refused && ` ${refused}`}${left}${tabs}${home}`
                         : `Typed ${[...text].length.toLocaleString()} characters.${left}${tabs}${home}`,
           state.stopped || !!(left || tabs || home));
  }
  function setupPasteButton() {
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

  // ------------------------------------------------------------ the model

  let sampled = [0n, 0n];
  return {
    namespace: "prime-lite",
    hooksName: "primeLite",
    screen: [320, 240],
    dots: [1],
    face: "prime",
    stateName: "hp-prime",
    stateExtension: "primestate",

    async load() {
      coreModule = await WebAssembly.compile(await asset("core.wasm"));
      const first = await createMachine(null);
      baseHashes = hashes(first.machine.ex.memory.buffer);
      baseDigest = digestOf(baseHashes);
      fresh = first;
    },
    create: createMachine,
    installed(calc) {
      open.reset();
      const { key, touch } = calc;
      let last = 0;
      const since = new Map();
      calc.key = (code, down) => {
        // The calculator repeats a held arrow or Backspace itself, and how often is not known here.
        if (down) since.set(code, performance.now());
        else {
          if (REPEATING_CODES.includes(code) && !pasting && performance.now() - since.get(code) > 400) open.reset();
          since.delete(code);
        }
        if (down) {
          // Left alone for a moment, the calculator shows whether Shift and Alpha are on; it also switches them off itself.
          const now = performance.now();
          if (now - last > 400 && !calc.pending.length && calc.machine.ex.prime_queued_input() === 0) {
            const { shift, alpha } = modifiers();
            open.shift = shift;
            if (!alpha) open.alpha = 0;
            else if (!open.alpha) open.alpha = 2;
          }
          last = now;
          // With Algebraic entry an arrow does not stop at the end of a fraction.
          if (code === KEY_RIGHT && !raised()) while ("/^√".includes(open.top.close) && open.stack.length > 1) open.stack.pop();
          open.pressed(code, !inProgramEditor());
        }
        return key.call(calc, code, down);
      };
      calc.touch = (...where) => { open.reset(); return touch.apply(calc, where); };
      stats.clear();
      chooseSpeed();
      setClock();
    },
    boot, paint,
    off: calc => !!calc.machine.ex.prime_powered_off(),
    powered(on) {
      // A reset switches the calculator off for a moment, on its way to the new start.
      if (!resetting) page.notice(on ? "" : "The calculator is off. Press On.", !on);
    },
    frame: calc => calc.frame().executed > 0,
    tick: () => keepClock(),
    /** Whether input sent to it has not been read yet. */
    busy: calc => !!(calc.pending.length || calc.machine.ex.prime_queued_input()),
    version: calc => calc.machine.ex.prime_disk_version(),
    /** Whether the firmware mostly waited since the last call. */
    waiting(calc) {
      const { ex } = calc.machine, total = ex.prime_instructions(), waiting = ex.prime_idle_steps();
      const worked = Number(total - sampled[0] - (waiting - sampled[1])), span = Number(total - sampled[0]);
      sampled = [total, waiting];
      return worked < span * .2;
    },

    snapshot, revive, usable, writeState, readState,
    size: record => record.pages.size,
    files: calc => calc.machine.saveDisk(),
    carried: record => record.disk,
    // An archive this short holds the drive and no file.
    holdsFiles: disk => disk.length > 18,

    repeats: (code, types) => (types || REPEATING_CODES.includes(code)) && editing(),
    modifiers,
    mayRepeat(calc, was) {
      if (calc.pending.length || calc.machine.ex.prime_queued_input()) return false;
      // A Shift or Alpha meant for one key only went with the first press: the same
      // key without it would be something else.
      const now = modifiers();
      return !((was.shift && !now.shift) || (was.alpha && !now.alpha));
    },
    // Variables and history are in memory until the firmware switches off and writes them to its
    // drive, so Reset does that first. A calculator that cannot be switched off (stopped with an
    // error, or lost in something ON does not stop) is restarted only if the user says so.
    // Returns the new calculator, or null when this one stays.
    async reset(calc) {
      if (pasting) pasting.stopped = true;   // a paste would go on typing into it
      while (pasting) await frame();
      resetting = { breathed: performance.now() };
      let off = false;
      try {
        if (calc.alive) {
          page.notice("Resetting…");
          off = await switchOff(calc);
        }
      } catch (error) {
        console.warn("Could not switch the calculator off", error);
      } finally {
        if (host.calc() === calc) page.checkPower();    // seen while it is still part of the reset
        resetting = null;
      }
      if (host.calc() !== calc) return null;   // replaced meanwhile
      if (!off && !host.view().confirm("The calculator could not be switched off, so what it has not saved cannot be written " +
          "first. Restart it anyway? Variables and history that were not saved are lost.")) {
        page.notice("The calculator was not reset.");
        return null;
      }
      return createMachine(calc.machine.saveDisk());
    },
    types: name => typing ? name in PC_CODES || name.length === 1 : closes(name),
    typeChar: name => { if (typing) typing.push(name); else typeQueued(name); },
    driving: () => !!(pasting || resetting),
    stopDriving: () => { if (pasting) pasting.stopped = true; },
    cancel: reason => transfer?.cancel(reason),

    setup(given) {
      page = given;
      const { releaseAll, changed, notice, tap, preference, remember } = page;
      $("speed").value = preference("speed", "auto");
      if (!$("speed").value) $("speed").value = "auto";
      $("speed").onchange = () => { remember("speed", $("speed").value); chooseSpeed(); };
      setupPasteButton();
      // Loading and saving files (transfer.js) talk to the calculator over its USB port
      // only while someone asks; the rest of the time nothing of it is plugged in.
      transfer = setupTransfer({
        $, calc: host.calc, drive: () => host.calc()?.machine.saveDisk(), starting: () => !!host.booting(),
        driveVersion: () => host.calc().machine.ex.prime_disk_version(),
        isOff: host.isOff, notice, releaseAll, changed,
        readOnly: () => host.readOnly() === "tab" ?
          "This calculator is open in another tab, so files loaded here would not be saved. Load them in the other tab." : "",
        afterDialog: () => $("face").focus({ preventScroll: true }),
        /** Press On and wait for the calculator to come back. */
        async wake() {
          tap(ON_KEY);
          for (let i = 0; i < 80 && host.isOff(); i++) await new Promise(resume => setTimeout(resume, 100));
          await new Promise(resume => setTimeout(resume, 1500));
        },
      });
    },
    hooks: () => ({
      base: () => baseDigest,
      machine: () => host.calc()?.machine,
      disk: () => host.calc()?.machine.saveDisk(),
      softKeys,
      paste: pasteText,
      typing: () => !!typing,
      files: () => transfer,
    }),
  };
}
