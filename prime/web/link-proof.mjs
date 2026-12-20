// SPDX-License-Identifier: GPL-2.0-or-later
// The page as the other side of the calculator's USB port, against the real
// firmware: a .hpprgm goes into the running calculator, shows up in the
// Program Catalog, runs, is changed on the calculator and comes back over the
// cable, byte for byte. Then the other things the cable carries.
//
//   node web/link-check.mjs && node web/link-proof.mjs [--shots=DIR]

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
check('the cable is plugged in and the firmware listens', link.isOpen);
check('the calculator gave its device information', link.info().length === 0x72 && link.info()[0] === 0xfa, `${link.info().length} bytes`);
const before = await drive(link.list());
check('the calculator starts with no program of ours', !before.some((f) => f.name === 'HELLO'), `${before.length} files`);

// 1. A program goes in.
const source = '#pragma mode( separator(.,;) integer(h32) )\r\nEXPORT HELLO()\r\nBEGIN\r\n  RETURN 42;\r\nEND;\r\n';
const sent = encodeText(source);
await drive(link.sendFile({ type: TYPES.program, name: 'HELLO', data: sent }));
const after = await drive(link.list());
const entry = after.find((f) => f.name === 'HELLO');
check('the program is on the calculator', entry?.type === TYPES.program, `${entry?.size} bytes`);

// 2. It is in the Program Catalog and runs.
openCatalog();
const catalog = screen();
tap(...SOFT_RIGHT); // Run
const ran42 = screen();
check('the program is in the Program Catalog, and Run shows HELLO 42', catalog === PINNED.catalog && ran42 === PINNED.run42, `${catalog}, ${ran42}`);
tap(...SOFT_RIGHT); // OK

// 3. It is changed on the calculator: 42 becomes 43.
tap(...SOFT_LEFT); // Edit
tap(95, 76); // right behind the 2
press(BACKSPACE);
press(THREE);
const edited = screen();
press(ESCAPE);
openCatalog();
tap(...SOFT_RIGHT);
const ran43 = screen();
check('the changed program shows HELLO 43', ran43 === PINNED.run43 && edited !== catalog, `${ran43}`);
tap(...SOFT_RIGHT);

// 4. It comes back, changed, byte for byte.
press(ESCAPE);
advance(1000);
screen();
const back = await drive(link.receiveFile(TYPES.program, 'HELLO'));
const wanted = encodeText(source.replace('RETURN 42', 'RETURN 43'));
check('it comes back with the check sum right', back?.crcOk && back.name === 'HELLO' && back.type === TYPES.program);
check('the text is what we sent with 42 changed to 43', decodeText(back.data) === source.replace('RETURN 42', 'RETURN 43'));
check('the bytes are ours plus the UTF-16 end mark the calculator adds',
  same(back.data.subarray(0, wanted.length), wanted) && same(back.data.subarray(wanted.length), Uint8Array.of(0, 0)),
  `${back.data.length} bytes`);

// 5. What comes out goes in again unchanged.
await drive(link.sendFile({ type: TYPES.program, name: 'HELLO', data: back.data }));
const again = await drive(link.receiveFile(TYPES.program, 'HELLO'));
check('a received program sent again replaces itself and comes back the same', same(again.data, back.data));

// 6. A text editor's byte order mark does not matter.
const other = encodeText('EXPORT MARKED()\r\nBEGIN\r\n  RETURN 1;\r\nEND;\r\n');
await drive(link.sendFile({ type: TYPES.program, name: 'MARKED', data: Uint8Array.from([0xff, 0xfe, ...other]) }));
check('a program with a byte order mark is stored without it', same((await drive(link.receiveFile(TYPES.program, 'MARKED'))).data.subarray(0, other.length), other));

// 7. The other kinds of file.
const note = encodeText('A note\r\n');
await drive(link.sendFile({ type: TYPES.note, name: 'MyNote', data: note }));
const noteBack = await drive(link.receiveFile(TYPES.note, 'MyNote'));
check('a note comes back', decodeText(noteBack.data) === 'A note\r\n');
const l0 = (await drive(link.receiveFile(TYPES.list, 'L0'))).data;
const m0 = (await drive(link.receiveFile(TYPES.matrix, 'M0'))).data;
await drive(link.sendFile({ type: TYPES.list, name: 'L5', data: l0 }));
await drive(link.sendFile({ type: TYPES.matrix, name: 'M5', data: m0 }));
check('a list and a matrix, as the calculator gave them, go into other variables and come back',
  same((await drive(link.receiveFile(TYPES.list, 'L5'))).data, l0) && same((await drive(link.receiveFile(TYPES.matrix, 'M5'))).data, m0),
  `${l0.length} and ${m0.length} bytes`);
check('a file the calculator does not have is null', (await drive(link.receiveFile(TYPES.program, 'NOPE'))) === null);

// 8. Backup and screenshot.
const backup = await drive(link.backup());
const names = backup.map((f) => f.name);
check('the backup holds our program, the note and the apps', names.includes('HELLO') && names.includes('MyNote') && backup.some((f) => f.type === TYPES.app),
  `${backup.length} files`);
check('every file in it has a good check sum', backup.every((f) => f.crcOk));
const png = await drive(link.screenshot(SCREEN.full));
const view = new DataView(png.buffer, png.byteOffset);
check('the screenshot is a 320 by 240 PNG', png[1] === 0x50 && view.getUint32(16) === 320 && view.getUint32(20) === 240, `${png.length} bytes`);
const small = await drive(link.screenshot(SCREEN.half));
check('and a half-size one a 160 by 120 PNG', new DataView(small.buffer, small.byteOffset).getUint32(16) === 160);

check('the machine is alive', calc.alive);
link.close();
process.exitCode = failed ? 1 : 0;
