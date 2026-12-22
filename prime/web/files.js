// SPDX-License-Identifier: GPL-2.0-or-later
// Files on the computer and files on the calculator: which file is what, how
// text is read, which name a program gets, and the files and ZIP archives the
// page writes. No page and no calculator in here; link.js moves the bytes.
//
// What the files of HP's Connectivity Kit look like is taken from public
// sources and not checked against the kit itself (it is not used here):
//  - libhpcalcs (hplp project, GPL-2.0-or-later, Lionel Debroux; src/typesprime.c)
//    gives the extensions (hpprgm, hpnote, hpapp, hplist, hpmatrix, hpappprgm,
//    hpappnote) and writes the bytes the calculator sends to a file of that
//    name, unchanged;
//  - programs and notes are UTF-16 little-endian text; libhpcalcs's own sender
//    skips a leading byte order mark "that some text editors add", so files
//    with one exist and the calculator takes them without.
// Unverified: whether the kit's own files have a byte order mark, and the
// layout of .hpappdir folders and of the files of lists and matrices.

import { TYPES, decodeText, encodeText } from './link.js';

/** Extension (lower case, no dot) -> what it holds. */
export const EXTENSIONS = {
  hpprgm: { type: TYPES.program, label: 'program', text: true },
  hpnote: { type: TYPES.note, label: 'note', text: true },
  hpappprgm: { type: TYPES.appProgram, label: 'app program', text: true },
  hpappnote: { type: TYPES.appNote, label: 'app note', text: true },
  hpapp: { type: TYPES.app, label: 'app', text: false },
  hplist: { type: TYPES.list, label: 'list', text: false },
  hpmatrix: { type: TYPES.matrix, label: 'matrix', text: false },
  hpmat: { type: TYPES.matrix, label: 'matrix', text: false },
};
/** Extensions of plain text files that are programs. */
export const TEXT_EXTENSIONS = ['txt', 'ppl', 'prgm', 'pplus', 'hpppl'];

/** What a calculator file type is called, and the extension its files have. */
export const KINDS = new Map([
  [TYPES.program, { label: 'Program', plural: 'Programs', extension: 'hpprgm', text: true }],
  [TYPES.note, { label: 'Note', plural: 'Notes', extension: 'hpnote', text: true }],
  [TYPES.app, { label: 'App', plural: 'Apps', extension: 'hpapp', text: false }],
  [TYPES.appProgram, { label: 'App program', plural: 'App programs', extension: 'hpappprgm', text: true }],
  [TYPES.appNote, { label: 'App note', plural: 'App notes', extension: 'hpappnote', text: true }],
  [TYPES.list, { label: 'List', plural: 'Lists', extension: 'hplist', text: false }],
  [TYPES.matrix, { label: 'Matrix', plural: 'Matrices', extension: 'hpmatrix', text: false }],
]);

export const extensionOf = (path) => {
  const name = path.split(/[\\/]/).pop();
  const dot = name.lastIndexOf('.');
  return dot > 0 ? name.slice(dot + 1).toLowerCase() : '';
};
export const baseName = (path) => path.split(/[\\/]/).pop();
export const stemOf = (path) => {
  const name = baseName(path);
  const dot = name.lastIndexOf('.');
  return dot > 0 ? name.slice(0, dot) : name;
};

// ------------------------------------------------------------------ text

const concat = (...parts) => {
  const out = new Uint8Array(parts.reduce((n, p) => n + p.length, 0));
  let at = 0;
  for (const part of parts) {
    out.set(part, at);
    at += part.length;
  }
  return out;
};

/**
 * Text from bytes of an unknown encoding: UTF-16 with a byte order mark, UTF-8
 * with or without one, UTF-16 without one (every other byte 0), else Latin-1.
 * Returns `{ text, encoding }`.
 */
export function readText(bytes) {
  const decode = (label, from = 0, fatal = false) => new TextDecoder(label, { fatal }).decode(bytes.subarray(from));
  if (bytes[0] === 0xff && bytes[1] === 0xfe) return { text: decode('utf-16le', 2), encoding: 'UTF-16 with a byte order mark' };
  if (bytes[0] === 0xfe && bytes[1] === 0xff) return { text: decode('utf-16be', 2), encoding: 'UTF-16 big endian with a byte order mark' };
  if (bytes[0] === 0xef && bytes[1] === 0xbb && bytes[2] === 0xbf) return { text: decode('utf-8', 3), encoding: 'UTF-8 with a byte order mark' };
  const sample = bytes.subarray(0, 400);
  let odd = 0;
  let even = 0;
  for (let i = 0; i + 1 < sample.length; i += 2) {
    if (sample[i + 1] === 0) odd += 1;
    if (sample[i] === 0) even += 1;
  }
  const pairs = Math.floor(sample.length / 2);
  if (pairs >= 2 && odd > pairs * 0.4 && even === 0) return { text: decode('utf-16le'), encoding: 'UTF-16' };
  if (pairs >= 2 && even > pairs * 0.4 && odd === 0) return { text: decode('utf-16be'), encoding: 'UTF-16 big endian' };
  try {
    return { text: decode('utf-8', 0, true), encoding: 'UTF-8' };
  } catch {
    return { text: decode('windows-1252'), encoding: 'Windows-1252 (not valid UTF-8)' };
  }
}

/** The same text with every line ended by CR LF, as the calculator's own editor writes it. */
export const withCalculatorLines = (text) => text.replace(/\r\n?|\n/g, '\r\n');

/** Names a program exports (`EXPORT NAME(...)` or `EXPORT variable;`), in order, each once. */
export function exportedNames(text) {
  const names = [];
  for (const match of text.matchAll(/^[ \t]*EXPORT[ \t]+([\p{L}_][\p{L}\p{N}_]*)/gimu)) {
    if (!names.includes(match[1])) names.push(match[1]);
  }
  return names;
}

// ------------------------------------------------------------------ names

export const MAX_NAME = 60;

/** Is this a name the calculator and its catalog are known to take? Letters, digits and _ ; not starting with a digit. */
export const validName = (name) => name.length > 0 && name.length <= MAX_NAME && /^[\p{L}_][\p{L}\p{N}_]*$/u.test(name);

/** A name made valid: other characters become _, a leading digit gets an _ in front, long names are cut. */
export function cleanName(name) {
  let out = name.normalize('NFC').replace(/[^\p{L}\p{N}_]/gu, '_');
  if (!/^[\p{L}_]/u.test(out)) out = `_${out}`;
  return out.slice(0, MAX_NAME);
}

// ------------------------------------------------------------------ what a file on the computer is

/**
 * One thing to send. `data` is exactly what goes into the calculator.
 * `notes` say what was done to the file; `unclear` asks the page to show the
 * name before sending.
 */
function item(fields) {
  return { notes: [], unclear: false, warnings: [], ...fields };
}

/**
 * What one file on the computer is. `file` is `{ path, data }`. Returns a list
 * of items, an empty one with `skipped` set when it is not something the
 * calculator takes. ZIP archives are opened by `expand` first.
 */
// ------------------------------------------------------------------ the calculator's own file container

const CONTAINER = [0x7c, 0x61, 0x8a, 0xb2];
/** Does this start with the container the calculator keeps its own files in? */
export const isContainer = (data) => data.length > 16 && CONTAINER.every((byte, i) => data[i] === byte);

/**
 * The text of a program, note or app program that is in the calculator's own
 * container (the .hpprgm files found on the web are this, not UTF-16 text; the
 * calculator takes text over the cable, so the text is what is sent).
 * Found by looking at such files, not from documentation: after the tag
 * 85 00 80 00 and four zero bytes come the byte count of what follows, the tag
 * 9b 00 c0 00, the text in UTF-16 little endian and its end mark. Returns
 * { text, name } or null when this does not look like that.
 */
export function unwrapContainer(data) {
  if (!isContainer(data)) return null;
  const view = new DataView(data.buffer, data.byteOffset, data.byteLength);
  for (let at = 4; at + 16 <= data.length; at += 1) {
    if (data[at] !== 0x85 || data[at + 1] !== 0 || data[at + 2] !== 0x80 || data[at + 3] !== 0) continue;
    if (view.getUint32(at + 4, true) !== 0) continue;
    const count = view.getUint32(at + 8, true);
    if (view.getUint32(at + 12, true) !== 0xc0009b || count < 6 || at + 12 + count > data.length || count % 2) continue;
    const bytes = data.subarray(at + 16, at + 12 + count - 2);
    let text;
    try { text = new TextDecoder('utf-16le', { fatal: true }).decode(bytes); } catch { continue; }
    if (text.includes('\0')) continue;
    let name = null;
    for (let n = 4; n + 8 < at; n += 1) {
      if (data[n] === 0x0b && data[n + 1] === 0x02 && data[n + 2] === 0x40 && data[n + 3] === 0) {
        const raw = new TextDecoder('utf-16le').decode(data.subarray(n + 4, Math.min(n + 4 + 64, at)));
        const end = raw.indexOf('\0');
        name = (end < 0 ? raw : raw.slice(0, end)) || null;
        break;
      }
    }
    return { text, name };
  }
  return null;
}

export function classify(file) {
  const extension = extensionOf(file.path);
  const stem = stemOf(file.path);
  const known = EXTENSIONS[extension];
  const isText = TEXT_EXTENSIONS.includes(extension);
  if (extension === 'hpappvars') {
    return { items: [], skipped: `${baseName(file.path)}: the variables of an app; this page does not know how to put them into the calculator` };
  }
  if (!known && !isText) {
    return { items: [], skipped: `${baseName(file.path)}: not a file type the calculator takes (${extension ? `.${extension}` : 'no extension'})` };
  }
  if (known && !known.text) {
    const data = file.data;
    const entry = item({
      type: known.type, kind: known.label, name: stem, data, source: file.path,
      unclear: !validName(stem),
    });
    if (!validName(stem)) entry.name = cleanName(stem);
    if (known.type === TYPES.list && !/^L\d$/i.test(entry.name)) entry.warnings.push('The calculator keeps its lists in L0 to L9; other names may not be stored.');
    if (known.type === TYPES.matrix && !/^M\d$/i.test(entry.name)) entry.warnings.push('The calculator keeps its matrices in M0 to M9; other names may not be stored.');
    return { items: [entry] };
  }
  let wrapped = null;
  if (isContainer(file.data)) {
    wrapped = unwrapContainer(file.data);
    if (!wrapped) {
      return { items: [], skipped: `${baseName(file.path)}: in the calculator's own file format, and this page could not find the text in it` };
    }
  }
  const { text, encoding } = wrapped ? { text: wrapped.text, encoding: 'the calculator’s own file format' } : readText(file.data);
  const type = known ? known.type : TYPES.program;
  const label = known ? known.label : 'program';
  const entry = item({ type, kind: label, source: file.path });
  const bareLines = /(?<!\r)\n|\r(?!\n)/.test(text);
  if (!wrapped && /^UTF-16( with a byte order mark)?$/.test(encoding) && !bareLines) {
    // Already what the calculator stores: UTF-16 little endian with CR LF line ends.
    entry.data = file.data[0] === 0xff && file.data[1] === 0xfe ? file.data.slice(2) : file.data;
    if (file.data[0] === 0xff) entry.notes.push('The byte order mark was left out.');
  } else {
    entry.data = encodeText(withCalculatorLines(text));
    entry.notes.push(wrapped ? `Its text was taken out of the calculator’s own file format${bareLines ? ', with CR LF line ends' : ''}.` : `Read as ${encoding}, converted to UTF-16${bareLines ? ' with CR LF line ends' : ''}.`);
  }
  const names = type === TYPES.program || type === TYPES.appProgram ? exportedNames(text) : [];
  if (isText && names.length === 1) {
    entry.name = names[0];
    entry.notes.push(`Named after what it exports, ${names[0]}.`);
  } else {
    entry.name = stem;
  }
  entry.unclear = isText;
  if (!validName(entry.name)) {
    entry.notes.push(`The name “${entry.name}” was changed to a valid one.`);
    entry.name = cleanName(entry.name);
    entry.unclear = true;
  }
  if (isText && names.length > 1) entry.notes.push(`It exports ${names.join(', ')}; the file name is used.`);
  entry.exports = names;
  if (isText && !/\bBEGIN\b/i.test(text)) {
    entry.docs = true;
    entry.warnings.push('This does not look like a program (no BEGIN), more like a description. It is not ticked.');
  }
  return { items: [entry] };
}

// ------------------------------------------------------------------ ZIP

const CRC_TABLE = (() => {
  const table = new Uint32Array(256);
  for (let n = 0; n < 256; n += 1) {
    let c = n;
    for (let k = 0; k < 8; k += 1) c = c & 1 ? 0xedb88320 ^ (c >>> 1) : c >>> 1;
    table[n] = c >>> 0;
  }
  return table;
})();

export function crc32(bytes) {
  let crc = 0xffffffff;
  for (const byte of bytes) crc = CRC_TABLE[(crc ^ byte) & 255] ^ (crc >>> 8);
  return (crc ^ 0xffffffff) >>> 0;
}

/** Unpack deflated bytes, and stop as soon as more comes out than `limit`: the size the archive gives for them. */
async function inflateRaw(bytes, limit) {
  const reader = new Blob([bytes]).stream().pipeThrough(new DecompressionStream('deflate-raw')).getReader();
  const out = new Uint8Array(limit);
  let length = 0;
  for (;;) {
    const { done, value } = await reader.read();
    if (done) return out.subarray(0, length);
    if (length + value.length > limit) {
      await reader.cancel().catch(() => {});
      throw new Error('more data than the archive says');
    }
    out.set(value, length);
    length += value.length;
  }
}

export const ZIP_LIMITS = { entries: 2000, entryBytes: 64 << 20, totalBytes: 256 << 20 };

/** Is this a ZIP archive? */
export const isZip = (bytes) => bytes.length >= 22 && bytes[0] === 0x50 && bytes[1] === 0x4b && (bytes[2] === 3 || bytes[2] === 5);

/**
 * The files in a ZIP archive, `[{ path, data }]`, folders left out. Stored and
 * deflated entries; anything else, a password or an archive too big is an error.
 */
export async function readZip(bytes) {
  const view = new DataView(bytes.buffer, bytes.byteOffset, bytes.length);
  let end = -1;
  for (let at = bytes.length - 22; at >= Math.max(0, bytes.length - 22 - 65535); at -= 1) {
    if (view.getUint32(at, true) === 0x06054b50) { end = at; break; }
  }
  if (end < 0) throw new Error('This is not a ZIP archive, or it is damaged.');
  const count = view.getUint16(end + 10, true);
  let at = view.getUint32(end + 16, true);
  if (count > ZIP_LIMITS.entries) throw new Error(`The archive has ${count} files; at most ${ZIP_LIMITS.entries} are taken.`);
  const files = [];
  let total = 0;
  for (let i = 0; i < count; i += 1) {
    if (at + 46 > bytes.length || view.getUint32(at, true) !== 0x02014b50) throw new Error('The ZIP archive is damaged.');
    const flags = view.getUint16(at + 8, true);
    const method = view.getUint16(at + 10, true);
    const crc = view.getUint32(at + 16, true);
    const packed = view.getUint32(at + 20, true);
    const size = view.getUint32(at + 24, true);
    const nameLength = view.getUint16(at + 28, true);
    const extraLength = view.getUint16(at + 30, true);
    const commentLength = view.getUint16(at + 32, true);
    const local = view.getUint32(at + 42, true);
    const raw = bytes.subarray(at + 46, at + 46 + nameLength);
    const path = new TextDecoder(flags & 0x800 ? 'utf-8' : 'utf-8').decode(raw).replaceAll('\\', '/');
    at += 46 + nameLength + extraLength + commentLength;
    if (path.endsWith('/')) continue;
    if (flags & 1) throw new Error(`${path} is protected by a password.`);
    if (size > ZIP_LIMITS.entryBytes || (total += size) > ZIP_LIMITS.totalBytes) throw new Error('The archive is too big.');
    if (local + 30 > bytes.length || view.getUint32(local, true) !== 0x04034b50) throw new Error('The ZIP archive is damaged.');
    const start = local + 30 + view.getUint16(local + 26, true) + view.getUint16(local + 28, true);
    const body = bytes.subarray(start, start + packed);
    let data;
    if (method === 0) data = body.slice();
    else if (method === 8) data = await inflateRaw(body, size).catch(() => { throw new Error(`${path} is damaged in the archive.`); });
    else throw new Error(`${path} is packed in a way this page does not read.`);
    if (data.length !== size || crc32(data) !== crc) throw new Error(`${path} is damaged in the archive.`);
    // A path that climbs out of the archive is not a file name.
    files.push({ path: path.split('/').filter((part) => part && part !== '.' && part !== '..').join('/'), data });
  }
  return files;
}

/** A ZIP archive of `[{ path, data }]`, stored without packing. */
export function writeZip(files, date = new Date()) {
  const encoder = new TextEncoder();
  const time = (date.getHours() << 11) | (date.getMinutes() << 5) | (date.getSeconds() >> 1);
  const day = ((Math.max(1980, date.getFullYear()) - 1980) << 9) | ((date.getMonth() + 1) << 5) | date.getDate();
  const parts = [];
  const central = [];
  let offset = 0;
  for (const { path, data } of files) {
    const name = encoder.encode(path);
    const crc = crc32(data);
    const local = new Uint8Array(30 + name.length);
    const lv = new DataView(local.buffer);
    lv.setUint32(0, 0x04034b50, true);
    lv.setUint16(4, 20, true);
    lv.setUint16(6, 0x800, true);
    lv.setUint16(10, time, true);
    lv.setUint16(12, day, true);
    lv.setUint32(14, crc, true);
    lv.setUint32(18, data.length, true);
    lv.setUint32(22, data.length, true);
    lv.setUint16(26, name.length, true);
    local.set(name, 30);
    const entry = new Uint8Array(46 + name.length);
    const ev = new DataView(entry.buffer);
    ev.setUint32(0, 0x02014b50, true);
    ev.setUint16(4, 20, true);
    ev.setUint16(6, 20, true);
    ev.setUint16(8, 0x800, true);
    ev.setUint16(12, time, true);
    ev.setUint16(14, day, true);
    ev.setUint32(16, crc, true);
    ev.setUint32(20, data.length, true);
    ev.setUint32(24, data.length, true);
    ev.setUint16(28, name.length, true);
    ev.setUint32(42, offset, true);
    entry.set(name, 46);
    parts.push(local, data);
    central.push(entry);
    offset += local.length + data.length;
  }
  const size = central.reduce((n, e) => n + e.length, 0);
  const end = new Uint8Array(22);
  const dv = new DataView(end.buffer);
  dv.setUint32(0, 0x06054b50, true);
  dv.setUint16(8, files.length, true);
  dv.setUint16(10, files.length, true);
  dv.setUint32(12, size, true);
  dv.setUint32(16, offset, true);
  return concat(...parts, ...central, end);
}

/**
 * The files of a drop or a choice: `[{ path, data }]`, with ZIP archives
 * opened (their files take the archive's folder names), and `problems` for
 * what could not be read.
 */
export async function expand(files, depth = 0) {
  const out = [];
  const problems = [];
  for (const file of files) {
    if (extensionOf(file.path) === 'zip' || (isZip(file.data) && !EXTENSIONS[extensionOf(file.path)])) {
      try {
        const inside = await readZip(file.data);
        // A ZIP inside a ZIP, as some downloads have, is opened too; the inner folder name keeps its place.
        const inner = depth < 2 ? await expand(inside, depth + 1) : { files: inside, problems: [] };
        out.push(...inner.files);
        problems.push(...inner.problems);
      } catch (error) {
        problems.push(`${baseName(file.path)}: ${error.message}`);
      }
    } else {
      out.push(file);
    }
  }
  return { files: out, problems };
}

/**
 * Everything to send for a set of files on the computer: items in the order
 * to send them (an app before its program and its note), a note for each file
 * that was left out, and the items that belong to one `.hpappdir` folder.
 */
export function plan(files) {
  const items = [];
  const skipped = [];
  const apps = new Map(); // directory and name of an app -> its files
  const rest = [];
  for (const file of files) {
    const extension = extensionOf(file.path);
    if (extension === 'hpapp' || extension === 'hpappnote' || extension === 'hpappprgm' || extension === 'hpappvars') {
      const key = file.path.slice(0, file.path.length - extension.length - 1);
      if (!apps.has(key)) apps.set(key, {});
      apps.get(key)[extension] = file;
    } else {
      rest.push(file);
    }
  }
  const taken = new Set();
  for (const [key, group] of apps) {
    const where = key.split('/');
    if (!group.hpapp) {
      for (const file of Object.values(group)) skipped.push(`${baseName(file.path)}: a part of an app, and the app file (.hpapp) is not with it`);
      continue;
    }
    const directory = key.slice(0, key.lastIndexOf('/') + 1);
    const folder = where.length > 1 ? where[where.length - 2] : '';
    // In its own folder, everything else in the folder goes with the app, as files in the app's folder.
    const extras = [];
    const nested = [];
    if (/\.hpappdir$/i.test(folder)) {
      for (const file of rest) {
        if (!file.path.startsWith(directory)) continue;
        taken.add(file);
        (file.path.slice(directory.length).includes('/') ? nested : extras).push(file);
      }
    }
    const built = appItem(group, folder, extras, nested);
    if (built.skipped) skipped.push(built.skipped);
    else items.push(built.item);
  }
  for (const file of rest.filter((f) => !taken.has(f))) {
    const { items: found, skipped: why } = classify(file);
    if (why) skipped.push(why);
    for (const entry of found) {
      const parts = file.path.split('/');
      const folder = parts.length > 1 ? parts[parts.length - 2] : '';
      if (/\.hpappdir$/i.test(folder)) entry.folder = folder;
      items.push(entry);
    }
  }
  // Two of one name in one load: the second would replace the first.
  const seen = new Set();
  for (const entry of items) {
    const key = `${entry.type}:${entry.name.toLowerCase()}`;
    if (seen.has(key)) {
      entry.docs = true;
      entry.warnings.push(`Another ${entry.kind} in this load has the name ${entry.name}; sending both would replace the first. This one is not ticked.`);
    }
    seen.add(key);
  }
  items.sort((a, b) => (a.type === TYPES.app ? 0 : 1) - (b.type === TYPES.app ? 0 : 1));
  return { items, skipped };
}

const sectionOf = (bytes) => {
  const out = new Uint8Array(4 + bytes.length);
  new DataView(out.buffer).setUint32(0, bytes.length);
  out.set(bytes, 4);
  return out;
};

/**
 * An app of other people: its `.hpapp`, and the note and the program that go with it.
 * The calculator takes it in one message made of three parts, each with its length
 * (four bytes, big endian) in front: the `.hpapp`, the note's text, the program's
 * text, the texts in UTF-16 with the end mark. Found by comparing what the
 * calculator sends for an app with what it kept on its drive (the note comes
 * before the program).
 */
function appItem(group, folder, extras, nested) {
  const file = group.hpapp;
  const stem = stemOf(file.path);
  const texts = {};
  const notes = [];
  for (const [part, label] of [['hpappnote', 'note'], ['hpappprgm', 'program']]) {
    const source = group[part];
    if (!source) { texts[part] = ''; continue; }
    if (source.data.length <= 2 && (source.data.length === 0 || (source.data[0] === 0x85 && source.data[1] === 0xff))) { texts[part] = ''; continue; }
    if (isContainer(source.data)) {
      const inside = unwrapContainer(source.data);
      // A program in the container that holds no text is an empty one (the program of an app whose code is Python).
      if (!inside) { texts[part] = ''; notes.push(`The app's ${label} holds no text.`); continue; }
      texts[part] = inside.text;
    } else {
      texts[part] = readText(source.data).text;
    }
  }
  if (!isContainer(file.data)) return { skipped: `${baseName(file.path)}: not an app file` };
  // Apps keep their names as they are (they have spaces: 'Linear Solver'); only what no file name can hold goes.
  const name = stem.replace(/[\\/:*?"<>|\u0000-\u001f]/g, '_').trim().slice(0, 60) || 'App';
  // Files that go with it: named in the message, flat (a name with a folder in it is not kept by the calculator).
  const parts = [sectionOf(file.data), sectionOf(encodeText(`${texts.hpappnote}\0`)), sectionOf(encodeText(`${texts.hpappprgm}\0`))];
  const sent = [];
  const withVars = [...extras.map((f) => ({ name: baseName(f.path), data: f.data })),
    ...(group.hpappvars ? [{ name: `${name}.hpappvars`, data: group.hpappvars.data }] : [])];
  for (const extra of withVars) {
    parts.push(sectionOf(concat(encodeText(`${extra.name}\0`), extra.data)));
    sent.push(extra.name);
  }
  const entry = item({ type: TYPES.app, kind: 'app', name, data: concat(...parts), source: file.path });
  if (name !== stem) {
    entry.notes.push(`The name “${stem}” was changed to a valid one.`);
    entry.unclear = true;
  }
  entry.notes.push(...notes);
  entry.notes.push(`App with ${texts.hpappprgm ? 'its program' : 'no program text'}${texts.hpappnote ? ' and its note' : ''}${sent.length ? `, and ${sent.length} more file${sent.length === 1 ? '' : 's'} in its folder (${sent.slice(0, 6).join(', ')}${sent.length > 6 ? ', …' : ''})` : ''}.`);
  if (nested.length) {
    entry.warnings.push(`${nested.length} file${nested.length === 1 ? '' : 's'} in folders inside the app's folder cannot be sent (the calculator keeps no folders inside an app): ${nested.slice(0, 4).map((f) => f.path.split('/').slice(-2).join('/')).join(', ')}${nested.length > 4 ? ', …' : ''}.`);
  }
  if (folder) entry.folder = folder;
  entry.files = sent;
  return { item: entry };
}

/** The names of the extra files in the message of an app (the parts after its program). */
export function appFileNames(data) {
  const names = [];
  let index = 0;
  for (let at = 0; at + 4 <= data.length; index += 1) {
    const length = new DataView(data.buffer, data.byteOffset + at, 4).getUint32(0);
    if (at + 4 + length > data.length) break;
    if (index >= 3) {
      const part = data.subarray(at + 4, at + 4 + length);
      let end = 0;
      while (end + 1 < part.length && (part[end] || part[end + 1])) end += 2;
      names.push(new TextDecoder('utf-16le').decode(part.subarray(0, end)));
    }
    at += 4 + length;
  }
  return names;
}

// ------------------------------------------------------------------ files out

/** A name usable as a file name on Windows, macOS, Linux and Android. */
export function fileSafe(name) {
  const out = name.replace(/[\\/:*?"<>|\u0000-\u001f]/g, '_').replace(/[. ]+$/, '');
  return out && !/^(con|prn|aux|nul|com\d|lpt\d)$/i.test(out) ? out : `_${out}`;
}

/** The UTF-16 bytes of a file of the calculator, with the byte order mark first. */
const withMark = (data) => concat(Uint8Array.of(0xff, 0xfe), data);

/** The files on the calculator's own drive, `Map` of lower-case file name to bytes, from `machine.saveDisk()`. */
export function driveFiles(archive) {
  const out = new Map();
  if (!archive || archive.length < 8 || new TextDecoder().decode(archive.subarray(0, 8)) !== 'PRIMEDSK') return out;
  const view = new DataView(archive.buffer, archive.byteOffset, archive.byteLength);
  let at = 8;
  while (at + 9 <= archive.length) {
    const kind = archive[at];
    const length = view.getUint32(at + 1, true);
    if (at + 9 + length > archive.length) break;
    const path = new TextDecoder().decode(archive.subarray(at + 5, at + 5 + length));
    const size = view.getUint32(at + 5 + length, true);
    if (kind && at + 9 + length + size <= archive.length) {
      out.set(path.split(/[\\/]/).pop().toLowerCase(), archive.subarray(at + 9 + length, at + 9 + length + size));
    }
    at += 9 + length + size;
  }
  return out;
}

/** Sizes of the files on the calculator's drive: `Map` of lower-case path (backslashes) to bytes. */
export function driveSizes(archive) {
  const out = new Map();
  if (!archive || archive.length < 8 || new TextDecoder().decode(archive.subarray(0, 8)) !== 'PRIMEDSK') return out;
  const view = new DataView(archive.buffer, archive.byteOffset, archive.byteLength);
  let at = 8;
  while (at + 9 <= archive.length) {
    const length = view.getUint32(at + 1, true);
    if (at + 9 + length > archive.length) break;
    const path = new TextDecoder().decode(archive.subarray(at + 5, at + 5 + length));
    const size = view.getUint32(at + 5 + length, true);
    if (archive[at]) out.set(path.toLowerCase(), size);
    at += 9 + length + size;
  }
  return out;
}

/** What an app should have in its folder on the drive: file name to size (null: any). */
export function appExpectation(item) {
  const want = new Map([[`${item.name}.hpapp`, null], [`${item.name}.hpappnote`, null], [`${item.name}.hpappprgm`, null]]);
  let at = 0;
  for (let index = 0; at + 4 <= item.data.length; index += 1) {
    const length = new DataView(item.data.buffer, item.data.byteOffset + at, 4).getUint32(0);
    if (index >= 3) {
      const part = item.data.subarray(at + 4, at + 4 + length);
      let end = 0;
      while (end + 1 < part.length && (part[end] || part[end + 1])) end += 2;
      want.set(new TextDecoder('utf-16le').decode(part.subarray(0, end)), part.length - end - 2);
    }
    at += 4 + length;
  }
  return want;
}

/** Does `haystack` contain `needle`? */
function contains(haystack, needle) {
  if (!needle.length) return true;
  outer: for (let at = haystack.indexOf(needle[0]); at >= 0 && at + needle.length <= haystack.length; at = haystack.indexOf(needle[0], at + 1)) {
    for (let i = 1; i < needle.length; i += 1) if (haystack[at + i] !== needle[i]) continue outer;
    return true;
  }
  return false;
}

/**
 * The file a program, note or app program has in the calculator's own container,
 * the format of the .hpprgm files found on the web: the calculator keeps one on
 * its drive. It is used only when the text in it is the text that came over the
 * cable (the drive may be a moment behind), otherwise null.
 */
export function containerFor({ type, name, data }, drive) {
  const kind = KINDS.get(type);
  const found = kind && drive?.get(`${name.toLowerCase()}.${kind.extension}`);
  if (!found || !isContainer(found)) return null;
  const text = decodeText(data).replace(/\r\n/g, '\n').replace(/\n+$/, '');
  // Text typed on the calculator has bare line feeds, text that came over the cable has CR LF.
  return contains(found, encodeText(text)) || contains(found, encodeText(text.replace(/\n/g, '\r\n'))) ? found : null;
}

/**
 * The files to save for one thing on the calculator `{ type, name, data }`:
 * the file as the web has it (the calculator's own container for programs, notes
 * and apps; the same bytes as on the cable for lists and matrices), then, for
 * programs, a UTF-8 text file without the end mark the calculator adds. Each
 * is `{ name, data, label, note? }`. `drive` is `driveFiles(...)`.
 */
export function exportsOf({ type, name, data }, drive = null) {
  const kind = KINDS.get(type);
  if (!kind) return [];
  const base = fileSafe(name);
  let main;
  if (type === TYPES.app) {
    // The cable's app: three parts, each with its length (see appItem). Saved as the folder
    // the calculator keeps it in, files named like the app.
    const parts = [];
    for (let at = 0; at + 4 <= data.length;) {
      const length = new DataView(data.buffer, data.byteOffset + at, 4).getUint32(0);
      if (at + 4 + length > data.length) break;
      parts.push(data.subarray(at + 4, at + 4 + length));
      at += 4 + length;
    }
    if (parts.length < 1 || !isContainer(parts[0])) return [{ name: `${base}.${kind.extension}`, data, label: `.${kind.extension}` }];
    const folder = `${base}.hpappdir`;
    const files = [{ path: `${folder}/${base}.hpapp`, data: parts[0].slice() }];
    for (const [index, extension, ty] of [[1, 'hpappnote', TYPES.appNote], [2, 'hpappprgm', TYPES.appProgram]]) {
      const text = parts[index] ? decodeText(parts[index]) : '';
      if (!text) continue;
      const found = drive?.get(`${name.toLowerCase()}.${extension}`);
      const wrapped = found && isContainer(found) && contains(found, encodeText(text.replace(/\r\n/g, '\n').replace(/\n+$/, ''))) ? found.slice() : withMark(parts[index]);
      files.push({ path: `${folder}/${base}.${extension}`, data: wrapped });
    }
    // The files that came with it: a name (UTF-16, end mark), then the file.
    for (const part of parts.slice(3)) {
      let end = 0;
      while (end + 1 < part.length && (part[end] || part[end + 1])) end += 2;
      if (end + 1 >= part.length) continue;
      const own = new TextDecoder('utf-16le').decode(part.subarray(0, end));
      files.push({ path: `${folder}/${fileSafe(own)}`, data: part.slice(end + 2) });
    }
    return [{ name: `${folder}.zip`, data: writeZip(files), label: '.hpappdir, zipped', files }];
  } else if (kind.text) {
    const container = containerFor({ type, name, data }, drive);
    main = container
      ? { name: `${base}.${kind.extension}`, data: container.slice(), label: `.${kind.extension}` }
      : { name: `${base}.${kind.extension}`, data: withMark(data), label: `.${kind.extension}`, note: 'UTF-16 text; the calculator’s own file was not available' };
  } else {
    main = { name: `${base}.${kind.extension}`, data, label: `.${kind.extension}` };
  }
  if (type !== TYPES.program && type !== TYPES.appProgram) return [main];
  return [main, { name: `${base}.txt`, data: new TextEncoder().encode(decodeText(data)), label: 'text, UTF-8' }];
}

/** Is this the empty list or matrix every calculator has, or a built-in app? Those are hidden unless asked for. */
export function isDefault({ type, name, data }) {
  if (type === TYPES.app && name.startsWith('&')) return true;
  if (type === TYPES.list || type === TYPES.matrix) return data.every((byte, i) => byte === (EMPTY[type][i] ?? 0)) && data.length === EMPTY[type].length;
  return false;
}
const EMPTY = {
  [TYPES.list]: Uint8Array.of(0xfe, 0xff, 0x16, 0, 0, 0, 0, 0),
  [TYPES.matrix]: Uint8Array.of(1, 0, 0x14, 0, 2, 0, 0, 0, 1, 0, 0, 0, 1, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0),
};
