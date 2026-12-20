// SPDX-License-Identifier: GPL-2.0-or-later
// The firmware's scanf against the emulator: a program with a number in a CAS section
// must not stop the calculator.
//
//   node web/scan-proof.mjs

import './need-hp-files.mjs';
import { readFile, writeFile } from 'node:fs/promises';
import { instantiateWasm } from './machine.js';
import { Calculator, TOUCH } from './calculator-runtime.js';
import { Link, SCREEN, TYPES, decodeText, encodeText } from './link.js';

const file = async (path) => new Uint8Array(await readFile(new URL(path, import.meta.url)));
const shots = process.argv.find((a) => a.startsWith('--shots='))?.slice(8);
let failed = 0;
function check(name, ok, detail = '') {
  console.log(`${ok ? 'ok    ' : 'FAILED'} ${name}${detail ? ` — ${detail}` : ''}`);
  if (!ok) failed += 1;
}
const same = (a, b) => a.length === b.length && a.every((byte, i) => byte === b[i]);

const machine = await instantiateWasm(await file('./prime_wasm.wasm'));
machine.attachDisk(await file('./disk.bin'));
const calc = new Calculator(machine, await file('../firmware/armfir.elf'));
const { ex } = machine;
calc.chooseSpeed(10);
const advance = (ms) => {
  for (let i = 0; i < ms; i += 1) calc.advance(1);
  calc.translator.compileNow();
};
const touch = (x, y, phase, ms) => { calc.touch(x, y, phase); advance(ms); };
const tap = (x, y) => { touch(x, y, TOUCH.begin, 60); touch(x, y, TOUCH.end, 800); };
const press = (code) => { calc.key(code, true); advance(100); calc.key(code, false); advance(150); };
/** Keep the calculator running until `promise` is settled; its value, or its error. */
async function drive(promise) {
  let state = null;
  promise.then((value) => { state = { value }; }, (error) => { state = { error }; });
  while (!state) {
    advance(5);
    await new Promise((resolve) => setImmediate(resolve));
  }
  if (state.error) throw state.error;
  return state.value;
}
/** FNV-1a 64 of the screen below the title bar, as in calculator-check.mjs. */
let shotNumber = 0;
function screen() {
  const lcd = machine.syncActiveLcd();
  const start = ex.prime_ram_ptr() + (lcd.addr - machine.base);
  const pixels = machine.heap().slice(start, start + 320 * 240 * 4);
  if (shots) writeFile(`${shots}/${String(shotNumber++).padStart(2, '0')}.raw`, pixels);
  let hash = 0xcbf29ce484222325n;
  for (const byte of pixels.subarray(20 * 320 * 4)) hash = BigInt.asUintN(64, (hash ^ BigInt(byte)) * 0x100000001b3n);
  return hash;
}
// What the screen shows (hash as above, firmware 2.4.2): the catalog with HELLO, and the dialogs "HELLO 42" and "HELLO 43".
const PINNED = { catalog: 6099741109087928961n, run42: 13587927022388672710n, run43: 6777070957299367914n };
const SHIFT = 41;
const ONE = 42;
const THREE = 44;
const BACKSPACE = 19;
const ESCAPE = 5;
const SOFT_RIGHT = [292, 230];
const SOFT_LEFT = [27, 230];
const openCatalog = () => { press(SHIFT); press(ONE); advance(1500); };

// The first-run setup, as in calculator-check.mjs.
advance(3000);
for (let i = 0; i <= 10; i += 1) touch(160 + 15 * i, 120, i ? TOUCH.move : TOUCH.begin, 30);
touch(310, 120, TOUCH.end, 100);
advance(1000);
for (let i = 0; i < 4; i += 1) tap(295, 230);

const link = new Link(calc);
await drive(link.open());

// The firmware parses numbers in the text of a CAS program with its own scanf. That
// scanner builds its callback with `ldr r3, [pc, #n] ; add r3, pc`; the emulator read
// PC in that `add` aligned to a word, so a callback sitting on a halfword that is not
// word aligned came out two bytes short and the calculator left the image (found with
// a CAS program from the web). A program of our own with a decimal number in a CAS
// section is enough.
const PROGRAM = [
  '#pragma mode( separator(.,;) integer(h32) )',
  '#cas',
  'scanprobe(x):=',
  'BEGIN',
  '  local eps;',
  '  eps:=1e-12;',
  '  return x*eps+0.5;',
  'END;',
  '#end',
  '',
].join('\r\n');
await drive(link.sendFile({ type: TYPES.program, name: 'SCANPROBE', data: encodeText(PROGRAM) }));
let fault = 0;
for (let seconds = 0; seconds < 70 && !fault; seconds += 5) {
  advance(5000);
  fault = ex.prime_last_fault();
}
check('a CAS program with a decimal number does not stop the calculator', fault === 0 && calc.alive, `fault ${fault}, pc ${(ex.prime_pc() >>> 0).toString(16)}`);
check('and the calculator still answers the cable', await drive(link.list()).then((list) => list.length > 0, () => false));
process.exit(failed ? 1 : 0);
