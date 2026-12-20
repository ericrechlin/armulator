// SPDX-License-Identifier: GPL-2.0-or-later
// Check of web/link.js without the firmware: the pieces of the protocol, and
// the whole Link against a small stand-in for the calculator that speaks the
// same messages. The firmware itself is checked by link-proof.mjs.
//
//   node web/link-check.mjs

import {
  COMMANDS, Link, Reader, SCREEN, TYPES, crc16, decodeText, encodeText, fileMessage, readFile, readScreen, toFrames,
} from './link.js';

let failed = 0;
function check(name, ok, detail = '') {
  console.log(`${ok ? 'ok    ' : 'FAILED'} ${name}${detail ? ` — ${detail}` : ''}`);
  if (!ok) failed += 1;
}
const same = (a, b) => a.length === b.length && a.every((byte, i) => byte === b[i]);
const bytes = (n, seed = 1) => Uint8Array.from({ length: n }, (_, i) => (i * 31 + seed) & 255);

// The check sum is CRC-16/XMODEM: its published test value.
check('the CRC-16 of "123456789" is 0x31c3', crc16(new TextEncoder().encode('123456789')) === 0x31c3);

// Messages and frames.
{
  let all = true;
  for (const n of [0, 1, 6, 54, 55, 56, 62, 63, 64, 117, 118, 119, 126, 1000, 20000]) {
    const message = bytes(n);
    const frames = toFrames(message, 7);
    const reader = new Reader();
    const done = frames.flatMap((frame) => reader.push(frame).messages);
    all &&= frames.every((f) => f.length <= 64) && done.length === 1 && same(done[0], message);
  }
  check('a message of any length is cut into frames and put together again', all);
  const long = toFrames(bytes(20000), 1);
  const numbers = long.map((f) => f[0]);
  check('the first frame is 1, then 2 to 253 over and over, never 0xfe or 0xff',
    numbers[0] === 1 && numbers[1] === 2 && numbers[252] === 253 && numbers[253] === 2 && numbers.every((n) => n < 254),
    `${long.length} frames`);
  const first = toFrames(Uint8Array.of(9, 8, 7), 0x01020304)[0];
  check('the first frame has its number and length in front, little endian',
    same(first.subarray(0, 12), Uint8Array.of(1, 4, 3, 2, 1, 3, 0, 0, 0, 9, 8, 7)));
  const acks = [];
  const reader = new Reader();
  for (const frame of toFrames(bytes(64 * 63), 5)) acks.push(...reader.push(frame).acknowledgements);
  check('the reader acknowledges every 64 frames and the end', acks.length === 2 && acks.every((a) => a[0] === 0xfe && a[1] === 1)
    && new DataView(acks[1].buffer).getUint32(4, true) === 64 * 63 && new DataView(acks[1].buffer).getUint32(8, true) === 5);
  check('acknowledgements and filler are not messages', new Reader().push(Uint8Array.of(0xfe, 1, 2, 3)).messages.length === 0
    && new Reader().push(new Uint8Array(64).fill(0xff)).messages.length === 0);
  const frames = toFrames(bytes(300), 1);
  const broken = new Reader();
  broken.push(frames[0]);
  let error = null;
  try { broken.push(frames[2]); } catch (e) { error = e.message; }
  check('a frame out of order is an error', /out of order/.test(error ?? ''), error ?? 'no error');
  error = null;
  try { new Reader().push(frames[1]); } catch (e) { error = e.message; }
  check('so is a frame without a start', /out of order/.test(error ?? ''), error ?? 'no error');
}
{
  const data = bytes(300, 9);
  const message = fileMessage(COMMANDS.file, { type: TYPES.note, name: 'Notes', data });
  const file = readFile(message);
  check('a file message reads back', file.type === TYPES.note && file.name === 'Notes' && same(file.data, data) && file.crcOk);
  const damaged = Uint8Array.from(message);
  damaged[40] ^= 1;
  check('a flipped bit is noticed', !readFile(damaged).crcOk);
  check('the header has command, 1, length, type, name length', message[0] === 0xf7 && message[1] === 1
    && new DataView(message.buffer).getUint32(2) === 4 + 10 + 300 && message[6] === 5 && message[7] === 10);
  check('the text of a program is UTF-16 and loses what the calculator added', decodeText(Uint8Array.from([0xff, 0xfe, ...encodeText('A\r\n'), 0, 0])) === 'A\r\n');
}
{
  const png = bytes(500, 3);
  const message = new Uint8Array(13 + png.length);
  message.set([COMMANDS.screen, 1, 0, 0, 0, 0, 0, 0, SCREEN.full, 255, 255, 255, 255]);
  message.set(png, 13);
  new DataView(message.buffer).setUint32(2, message.length - 6);
  const crc = crc16(message.subarray(6));
  message[6] = crc >> 8;
  message[7] = crc & 255;
  const shot = readScreen(message, SCREEN.full);
  check('a screenshot message reads back', shot.crcOk && same(shot.png, png));
  message[100] ^= 1;
  check('and a flipped bit in it is noticed', !readScreen(message, SCREEN.full).crcOk);
}

// A stand-in for the calculator: the same messages the firmware answers with,
// first in the old framing for the device information, then in numbered messages.
function standIn() {
  const files = new Map();
  const key = (type, name) => `${type}:${name}`;
  const reader = new Reader();
  const usb = { outgoing: [] };
  let handlers = null;
  let switched = false;
  let nextId = 100;
  const pad = (report) => {
    const padded = new Uint8Array(64);
    padded.set(report);
    return padded;
  };
  const deliver = (report) => setTimeout(() => handlers?.onReport(pad(report)), 1);
  const emit = (messages) => {
    for (const m of messages) {
      for (const frame of toFrames(m, nextId++)) deliver(frame);
      deliver(new Uint8Array(64).fill(0xff));
    }
  };
  const answer = (message) => {
    if (message[0] === COMMANDS.file) {
      const f = readFile(message);
      // The firmware stores text with one more NUL at the end.
      const data = f.type === TYPES.program || f.type === TYPES.note ? Uint8Array.from([...f.data, 0, 0]) : f.data;
      files.set(key(f.type, f.name), { ...f, data });
    } else if (message[0] === COMMANDS.requestFile) {
      const f = readFile(Object.assign(Uint8Array.from(message), { 0: COMMANDS.file }));
      const have = files.get(key(f.type, f.name));
      if (have) emit([fileMessage(COMMANDS.file, have)]);
    } else if (message[0] === COMMANDS.backup) {
      emit([...[...files.values()].map((f) => fileMessage(COMMANDS.file, f)), Uint8Array.from([COMMANDS.backup, 1, 0, 0, 0, 0])]);
    } else if (message[0] === COMMANDS.screen) {
      const png = bytes(300, 5);
      const m = new Uint8Array(13 + png.length);
      m.set([COMMANDS.screen, 1, 0, 0, 0, 0, 0, 0, message[1], 255, 255, 255, 255]);
      m.set(png, 13);
      new DataView(m.buffer).setUint32(2, m.length - 6);
      const crc = crc16(m.subarray(6));
      m[6] = crc >> 8;
      m[7] = crc & 255;
      emit([m]);
    }
  };
  const info = Uint8Array.from({ length: 0x72 }, (_, i) => (i < 6 ? [0xfa, 1, 0, 0, 0, 0x6c][i] : i));
  const timer = setInterval(() => {
    for (const r of usb.outgoing.splice(0, 8)) {
      if (!switched) {
        if (r[0] === 0 && r[1] === COMMANDS.info) {
          deliver(Uint8Array.from([0, ...info.subarray(0, 63)]));
          deliver(Uint8Array.from([1, ...info.subarray(63)]));
        } else if (r[0] === 0xff && r[1] === 0xec) {
          switched = true;
        }
        continue;
      }
      for (const m of reader.push(r).messages) answer(m);
    }
  }, 1);
  const calculator = {
    usb,
    plug(h) { handlers = h; setTimeout(() => h.onReady(), 5); },
    unplug() { handlers = null; },
    sendReport(r) { usb.outgoing.push(r); },
  };
  return { calculator, files, info, stop: () => clearInterval(timer) };
}

{
  const { calculator, files, info, stop } = standIn();
  const link = new Link(calculator, { timeout: 150, clock: () => performance.now() });
  let early = null;
  await link.list().catch((e) => { early = e.message; });
  check('nothing works before the cable is plugged in', /open\(\)/.test(early ?? ''), early ?? 'no error');
  await link.open();

  const text = encodeText('EXPORT HELLO()\r\nBEGIN\r\n  RETURN 42;\r\nEND;\r\n');
  await link.sendFile({ type: TYPES.program, name: 'HELLO', data: Uint8Array.from([0xff, 0xfe, ...text]) });
  check('a program arrives without the byte order mark', same(files.get('6:HELLO').data.subarray(0, text.length), text));
  const back = await link.receiveFile(TYPES.program, 'HELLO');
  check('it comes back as the calculator keeps it', back.crcOk && back.name === 'HELLO' && back.type === 6
    && same(back.data, Uint8Array.from([...text, 0, 0])));
  check('a missing file is null', (await link.receiveFile(TYPES.program, 'MISSING')) === null);

  const list = bytes(8, 4);
  await link.sendFile({ type: TYPES.list, name: 'L1', data: list });
  await link.sendFile({ type: TYPES.note, name: 'Notes', data: encodeText('hi') });
  const [a, b] = await Promise.all([link.receiveFile(TYPES.list, 'L1'), link.receiveFile(TYPES.note, 'Notes')]);
  check('two requests at once are answered one after the other', same(a.data, list) && b.name === 'Notes');

  const listing = await link.list();
  check('the list names every file', listing.length === 3 && listing.some((f) => f.name === 'L1' && f.type === 3 && f.size === 8),
    JSON.stringify(listing.map((f) => f.name)));
  check('the backup holds the same files with their data', (await link.backup()).every((f) => f.crcOk && f.data.length > 0));

  const png = await link.screenshot();
  check('a screenshot comes with a good check sum', same(png, bytes(300, 5)));
  check('the device information is kept as the firmware gave it', same(link.info(), info));

  const big = bytes(70000, 2);
  await link.sendFile({ type: TYPES.list, name: 'BIG', data: big });
  check('70000 bytes go in and come back', same((await link.receiveFile(TYPES.list, 'BIG')).data, big));
  check('a name of 128 characters is refused', await link.sendFile({ type: 6, name: 'x'.repeat(128), data: new Uint8Array(1) }).then(() => false, () => true));
  stop();
}
process.exitCode = failed ? 1 : 0;
