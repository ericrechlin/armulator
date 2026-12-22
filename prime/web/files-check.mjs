// SPDX-License-Identifier: GPL-2.0-or-later
// Check of web/files.js: file types, text encodings, names, ZIP archives and
// the files the page writes. No calculator and no HP files needed.
//
//   node web/files-check.mjs

import { execFileSync } from 'node:child_process';
import { mkdtempSync, readFileSync, rmSync, writeFileSync } from 'node:fs';
import { deflateRawSync } from 'node:zlib';
import { tmpdir } from 'node:os';
import { join } from 'node:path';
import { TYPES, encodeText } from './link.js';
import {
  classify, cleanName, containerFor, driveFiles, isContainer, unwrapContainer, crc32, exportedNames, exportsOf, expand, fileSafe, isDefault, isZip, plan, readText, readZip,
  validName, withCalculatorLines, writeZip,
} from './files.js';

let failed = 0;
function check(name, ok, detail = '') {
  console.log(`${ok ? 'ok    ' : 'FAILED'} ${name}${detail ? ` — ${detail}` : ''}`);
  if (!ok) failed += 1;
}
const same = (a, b) => a.length === b.length && a.every((byte, i) => byte === b[i]);
const textOfBytes = (data) => new TextDecoder('utf-16le').decode(data);
const utf8 = (text) => new TextEncoder().encode(text);
const utf16 = (text, mark = true) => Uint8Array.from([...(mark ? [0xff, 0xfe] : []), ...encodeText(text)]);
const PROGRAM = 'EXPORT HELLO()\r\nBEGIN\r\n  RETURN 42;\r\nEND;\r\n';

check('CRC-32 of "123456789" is 0xcbf43926', crc32(utf8('123456789')) === 0xcbf43926);

// Text.
{
  const text = 'Grüße ∞ π\r\n';
  check('UTF-16 with a mark', readText(utf16(text)).text === text);
  check('UTF-16 without a mark', readText(utf16(PROGRAM, false)).text === PROGRAM && /UTF-16/.test(readText(utf16(PROGRAM, false)).encoding));
  check('UTF-16 big endian with a mark', readText(Uint8Array.from([0xfe, 0xff, 0, 0x41, 0, 0x42])).text === 'AB');
  check('UTF-8 with and without a mark', readText(Uint8Array.from([0xef, 0xbb, 0xbf, ...utf8(text)])).text === text && readText(utf8(text)).text === text);
  check('what is not UTF-8 is read as Windows-1252', readText(Uint8Array.from([0x63, 0x61, 0x66, 0xe9])).text === 'café');
  check('line ends become CR LF', withCalculatorLines('a\nb\r\nc\rd') === 'a\r\nb\r\nc\r\nd');
  check('EXPORT names, once each, any case and indent',
    exportedNames('#pragma mode\n  export A()\nexport b;\nEXPORT A()\n// EXPORT no\nx:=1; EXPORT no\n').join() === 'A,b');
}

// Names.
{
  check('names', validName('HELLO_2') && validName('Äpfel') && !validName('2fast') && !validName('a b') && !validName(''));
  check('a name is cleaned', cleanName('my prog-1') === 'my_prog_1' && cleanName('2x') === '_2x' && cleanName('é').length === 1);
  check('file names are safe', fileSafe('a/b:c') === 'a_b_c' && fileSafe('CON') === '_CON' && fileSafe('&Function') === '&Function');
}

// What each kind of file is.
{
  const one = (path, data) => classify({ path, data });
  let r = one('Folder/HELLO.hpprgm', utf16(PROGRAM));
  check('a .hpprgm with a mark is a program named after the file, the mark left out',
    r.items[0].type === TYPES.program && r.items[0].name === 'HELLO' && same(r.items[0].data, encodeText(PROGRAM)) && !r.items[0].unclear, r.items[0].notes.join(' '));
  r = one('x.hpprgm', utf16(PROGRAM, false));
  check('without a mark it goes as it is', same(r.items[0].data, encodeText(PROGRAM)));
  r = one('x.hpprgm', utf8('EXPORT X()\nBEGIN\nEND;\n'));
  check('UTF-8 text with LF is converted', same(r.items[0].data, encodeText('EXPORT X()\r\nBEGIN\r\nEND;\r\n')) && /UTF-8/.test(r.items[0].notes.join()));
  r = one('hello world.txt', utf8(PROGRAM));
  check('a .txt is a program, named after its only EXPORT, and shown first', r.items[0].name === 'HELLO' && r.items[0].unclear && r.items[0].type === TYPES.program);
  r = one('tools.ppl', utf8('EXPORT A()\nBEGIN\nEND;\nEXPORT B()\nBEGIN\nEND;\n'));
  check('with two EXPORTs the file name is used', r.items[0].name === 'tools' && /exports A, B/.test(r.items[0].notes.join()));
  r = one('2 bad name.txt', utf8('x'));
  check('a name that does not fit is changed and shown', r.items[0].name === '_2_bad_name' && r.items[0].unclear);
  r = one('A.hpnote', utf16('A note\r\n'));
  check('a note', r.items[0].type === TYPES.note && same(r.items[0].data, encodeText('A note\r\n')));
  r = one('M1.hpmatrix', Uint8Array.of(1, 2, 3));
  check('a matrix goes as it is', r.items[0].type === TYPES.matrix && r.items[0].name === 'M1' && same(r.items[0].data, Uint8Array.of(1, 2, 3)) && !r.items[0].warnings.length);
  r = one('mine.hplist', Uint8Array.of(1));
  check('a list that is not L0 to L9 gets a warning', r.items[0].type === TYPES.list && r.items[0].warnings.length === 1);
  r = one('Game.hpapp', Uint8Array.of(7));
  check('an app', r.items[0].type === TYPES.app && r.items[0].name === 'Game');
  r = one('picture.png', Uint8Array.of(1));
  check('anything else is left out and says so', r.items.length === 0 && /not a file type/.test(r.skipped));
}

// ZIP.
{
  const files = [
    { path: 'a/HELLO.hpprgm', data: utf16(PROGRAM) },
    { path: 'Game.hpappdir/Game.hpapp', data: Uint8Array.from([0x7c, 0x61, 0x8a, 0xb2, 0xff, 0xff, 0xff, 0xff, ...new Uint8Array(20)]) },
    { path: 'Game.hpappdir/Game.hpappprgm', data: utf16('EXPORT G()\r\nBEGIN\r\nEND;\r\n') },
    { path: 'empty.hpnote', data: new Uint8Array(0) },
  ];
  const zipped = writeZip(files);
  check('a ZIP is recognized', isZip(zipped) && !isZip(utf8('hello')));
  const back = await readZip(zipped);
  check('our ZIP reads back', back.length === 4 && back.every((f, i) => f.path === files[i].path && same(f.data, files[i].data)));

  // A ZIP packed by another program, deflated.
  const dir = mkdtempSync(join(tmpdir(), 'files-check-'));
  try {
    const big = utf8('EXPORT BIG()\r\nBEGIN\r\n'.concat('  PRINT("line");\r\n'.repeat(500), 'END;\r\n'));
    writeFileSync(join(dir, 'big.txt'), big);
    writeFileSync(join(dir, 'make.py'), `import zipfile\nz=zipfile.ZipFile(${JSON.stringify(join(dir, 'x.zip'))},'w',zipfile.ZIP_DEFLATED)\nz.write(${JSON.stringify(join(dir, 'big.txt'))},'sub/big.txt')\nz.writestr('d/','')\nz.close()\n`);
    execFileSync('python3', ['-I', join(dir, 'make.py')]);
    const packed = new Uint8Array(readFileSync(join(dir, 'x.zip')));
    const read = await readZip(packed);
    check('a deflated ZIP from another program reads', read.length === 1 && read[0].path === 'sub/big.txt' && same(read[0].data, big), `${packed.length} bytes for ${big.length}`);
    const damaged = packed.slice();
    damaged[60] ^= 0xff;
    check('a damaged ZIP is an error, not wrong data', await readZip(damaged).then(() => false, (e) => /damaged|packed|too big/.test(e.message)));
  } finally {
    rmSync(dir, { recursive: true });
  }
  check('something that is no ZIP is an error', await readZip(utf8('PK but no')).then(() => false, () => true));
  {
    // An entry that says it holds 100 bytes and unpacks to 100 MB: refused without unpacking it all.
    const body = new Uint8Array(deflateRawSync(new Uint8Array(100 << 20)));
    const lying = writeZip([{ path: 'small.txt', data: new Uint8Array(100) }]);
    const name = lying.subarray(30, 39), central = lying.slice(139, 139 + 46 + 9), end = lying.slice(lying.length - 22);
    const local = lying.slice(0, 30);
    for (const [part, at] of [[local, 8], [central, 10]]) new DataView(part.buffer).setUint16(at, 8, true);            // deflated
    for (const [part, at] of [[local, 18], [central, 20]]) new DataView(part.buffer).setUint32(at, body.length, true);  // packed size
    new DataView(end.buffer).setUint32(16, 39 + body.length, true);
    const bomb = Uint8Array.from([...local, ...name, ...body, ...central, ...end]);
    const Real = globalThis.DecompressionStream;
    let unpacked = 0;
    globalThis.DecompressionStream = class {
      constructor(format) {
        const real = new Real(format);
        this.writable = real.writable;
        this.readable = real.readable.pipeThrough(new TransformStream({ transform(chunk, to) { unpacked += chunk.length; to.enqueue(chunk); } }));
      }
    };
    const refused = await readZip(bomb).then(() => false, (e) => /damaged/.test(e.message));
    globalThis.DecompressionStream = Real;
    check('an entry that unpacks to far more than the archive says is refused before it is all unpacked', refused && unpacked < 8 << 20, `${unpacked} bytes unpacked`);
  }
  const climbing = await readZip(writeZip([{ path: '../../etc/passwd', data: Uint8Array.of(1) }]));
  const nested = await expand([{ path: 'outer.zip', data: writeZip([{ path: 'App.hpappdir.zip', data: writeZip([{ path: 'App.hpappdir/App.hpapp', data: Uint8Array.of(1) }]) }]) }]);
  check('a ZIP inside a ZIP is opened', nested.files.length === 1 && nested.files[0].path === 'App.hpappdir/App.hpapp' && !nested.problems.length);
  check('a path that climbs out is cut to its parts', climbing[0].path === 'etc/passwd');
  const { files: opened, problems } = await expand([{ path: 'many.zip', data: zipped }, { path: 'bad.zip', data: utf8('nope') }, { path: 'p.hpprgm', data: utf16(PROGRAM) }]);
  check('a drop opens its ZIPs and reports the bad one', opened.length === 5 && problems.length === 1 && /bad.zip/.test(problems[0]), problems.join());
  const { items, skipped } = plan(opened);
  check('an app and its program and note are one item, first, with its folder', items[0].type === TYPES.app && items[0].folder === 'Game.hpappdir'
    && items.length === 4 && skipped.length === 0, items.map((i) => i.name).join());
}

// Files out.
{
  const stored = Uint8Array.from([...encodeText(PROGRAM), 0, 0]);
  const [kit, text] = exportsOf({ type: TYPES.program, name: 'HELLO', data: stored });
  check('a program is saved as .hpprgm (UTF-16 with a mark, bytes as the calculator has them) and as UTF-8 text without the end mark',
    kit.name === 'HELLO.hpprgm' && kit.data[0] === 0xff && kit.data[1] === 0xfe && same(kit.data.subarray(2), stored)
    && text.name === 'HELLO.txt' && new TextDecoder().decode(text.data) === PROGRAM);
  check('a note has no text copy', exportsOf({ type: TYPES.note, name: 'N', data: stored }).length === 1);
  check('a list is saved as it is', same(exportsOf({ type: TYPES.list, name: 'L1', data: Uint8Array.of(9) })[0].data, Uint8Array.of(9)));
  check('the empty list and matrix and the built-in apps are the defaults',
    isDefault({ type: TYPES.list, name: 'L0', data: Uint8Array.of(0xfe, 0xff, 0x16, 0, 0, 0, 0, 0) })
    && !isDefault({ type: TYPES.list, name: 'L0', data: Uint8Array.of(1) })
    && isDefault({ type: TYPES.app, name: '&Function', data: Uint8Array.of(1) }) && !isDefault({ type: TYPES.app, name: 'Mine', data: Uint8Array.of(1) }));
}

// A file in the calculator's own container, made here to the layout seen in files
// from the web: header, a name field, then the text chunk.
function container(name, text) {
  const nameField = new Uint8Array(68);
  nameField.set([0x0b, 0x02, 0x40, 0x00]);
  nameField.set(encodeText(name), 4);
  const body = encodeText(text);
  const chunk = new Uint8Array(16 + body.length + 2);
  chunk.set([0x85, 0, 0x80, 0, 0, 0, 0, 0]);
  new DataView(chunk.buffer).setUint32(8, body.length + 6, true);
  chunk.set([0x9b, 0, 0xc0, 0], 12);
  chunk.set(body, 16);
  return Uint8Array.from([0x7c, 0x61, 0x8a, 0xb2, 0xfe, 0xff, 0xff, 0xff, 0, 0, 0, 0, ...nameField, ...new Uint8Array(40), ...chunk, ...new Uint8Array(24)]);
}
{
  const file = container('NAND', 'EXPORT NAND(a,b)\nBEGIN\n  RETURN NOT (a AND b);\nEND;');
  check('the calculator’s own container is recognised', isContainer(file) && !isContainer(encodeText('EXPORT X()')));
  const inside = unwrapContainer(file);
  check('its text and name are found', inside?.name === 'NAND' && inside.text.startsWith('EXPORT NAND') && inside.text.endsWith('END;'), JSON.stringify(inside)?.slice(0, 80));
  const result = classify({ path: 'x/NAND.hpprgm', data: file });
  const entry = result.items?.[0];
  check('a program in the container is sent as UTF-16 text with CR LF line ends',
    entry && entry.type === TYPES.program && entry.name === 'NAND' && textOfBytes(entry.data).includes('BEGIN\r\n  RETURN'), entry?.notes?.join(' '));
  const broken = classify({ path: 'y.hpprgm', data: Uint8Array.from([0x7c, 0x61, 0x8a, 0xb2, ...new Uint8Array(40)]) });
  check('a container without text is said so, not sent as garbage', !broken.items?.length && /own file format/.test(broken.skipped), broken.skipped);
}

// Files out: the calculator's own container from its drive, when it is the same text.
{
  const file = container('NAND', 'EXPORT NAND(a,b)\nBEGIN\nEND;');
  const path = new TextEncoder().encode('\\NAND.hpprgm');
  const archive = new Uint8Array(8 + 9 + path.length + file.length);
  archive.set(new TextEncoder().encode('PRIMEDSK'));
  archive[8] = 1;
  const view = new DataView(archive.buffer);
  view.setUint32(9, path.length, true);
  archive.set(path, 13);
  view.setUint32(13 + path.length, file.length, true);
  archive.set(file, 17 + path.length);
  const drive = driveFiles(archive);
  check('the drive archive is read', drive.has('nand.hpprgm') && drive.get('nand.hpprgm').length === file.length);
  const cable = encodeText('EXPORT NAND(a,b)\r\nBEGIN\r\nEND;\r\n');
  const [main, text] = exportsOf({ type: TYPES.program, name: 'NAND', data: cable }, drive);
  check('a program is saved in the calculator’s own container when the drive has the same text', same(main.data, file) && main.name === 'NAND.hpprgm');
  check('and as text for people', text.name === 'NAND.txt' && new TextDecoder().decode(text.data).startsWith('EXPORT NAND'));
  const crlf = container('NAND', 'EXPORT NAND(a,b)\r\nBEGIN\r\nEND;\r\n');
  const crlfDrive = new Map([['nand.hpprgm', crlf]]);
  check('text with CR LF in the container matches too', same(exportsOf({ type: TYPES.program, name: 'NAND', data: cable }, crlfDrive)[0].data, crlf));
  const [other] = exportsOf({ type: TYPES.program, name: 'NAND', data: encodeText('EXPORT NAND(a,b)\r\nBEGIN\r\n  RETURN 1;\r\nEND;\r\n') }, drive);
  check('a drive that is a moment behind is not used', other.data[0] === 0xff && other.data[1] === 0xfe && /not available/.test(other.note));
  const appFile = Uint8Array.from([0x7c, 0x61, 0x8a, 0xb2, 0xff, 0xff, 0xff, 0xff, ...new Uint8Array(20)]);
  const sent = plan([{ path: 'A.hpappdir/A.hpapp', data: appFile }, { path: 'A.hpappdir/A.hpappprgm', data: encodeText('EXPORT A()\nBEGIN\nEND;') }]).items[0].data;
  const length = new DataView(sent.buffer, sent.byteOffset).getUint32(0);
  check('an app goes over the cable as three parts, each with its length: app, note, program',
    length === appFile.length && same(sent.subarray(4, 4 + length), appFile)
    && new DataView(sent.buffer, sent.byteOffset).getUint32(4 + length) === 2 && sent.length === 4 + length + 6 + 4 + encodeText('EXPORT A()\nBEGIN\nEND;\0').length);
  const [folder] = exportsOf({ type: TYPES.app, name: 'A', data: sent });
  check('and is saved as its folder in a ZIP, with the program named like the app',
    folder.name === 'A.hpappdir.zip' && folder.files.map((f) => f.path).join() === 'A.hpappdir/A.hpapp,A.hpappdir/A.hpappprgm' && same(folder.files[0].data, appFile));
  const doc = classify({ path: 'readme.txt', data: utf8('# Game\nWelcome to the game.\n') }).items[0];
  check('a text that is no program is warned about and not ticked', doc.docs && doc.warnings.length === 1);
  const more = plan([
    { path: 'P.hpappdir/P.hpapp', data: appFile }, { path: 'P.hpappdir/main.py', data: utf8('print(1)') },
    { path: 'P.hpappdir/pic.png', data: Uint8Array.of(137, 80, 78, 71) }, { path: 'P.hpappdir/P.hpappvars', data: Uint8Array.of(1, 2, 3) },
    { path: 'P.hpappdir/sub/deep.txt', data: utf8('x') }, { path: 'other.hpprgm', data: utf16(PROGRAM) },
  ]);
  const app = more.items.find((i) => i.type === TYPES.app);
  check('files in an app folder go with the app, a loose program stays its own', more.items.length === 2 && app.files.join() === 'main.py,pic.png,P.hpappvars' && more.skipped.length === 0, JSON.stringify(app.files));
  check('files in folders inside an app folder are said to be lost', app.warnings.length === 1 && /deep.txt/.test(app.warnings[0]));
  const [again] = exportsOf({ type: TYPES.app, name: 'P', data: app.data });
  check('and come back out of the app, in its folder', again.files.map((f) => f.path).join() === 'P.hpappdir/P.hpapp,P.hpappdir/main.py,P.hpappdir/pic.png,P.hpappdir/P.hpappvars'
    && same(again.files[2].data, Uint8Array.of(137, 80, 78, 71)), again.files.map((f) => f.path).join());
}
process.exitCode = failed ? 1 : 0;
