// SPDX-License-Identifier: GPL-2.0-or-later
// The other end of the calculator's USB cable: send and receive programs,
// notes, apps, lists and matrices, take a screenshot or a backup, while the
// calculator runs.
//
// What the calculator answers is the firmware's own behavior, seen through
// the port in `Calculator.plug` (firmware trace). The layout of the messages
// (the commands, the 63-byte pieces with a sequence number, the file header,
// the two CRC-16 and the screenshot marker) follows libhpcalcs, the
// connectivity library of the hplp project (src/prime_cmd.c, src/prime_vpkt.c,
// src/typesprime.h), GPL-2.0-or-later, copyright (C) 2013 Lionel Debroux, with
// code patterns by Romain Lievin, Benjamin Moody and the other libti* authors;
// see third_party/libhpcalcs/. The code below is our own.
//
//   const link = new Link(calculator);
//   await link.open();
//   await link.sendFile({ type: TYPES.program, name: 'HELLO', data });
//   const file = await link.receiveFile(TYPES.program, 'HELLO');
//   const files = await link.list();
//
// Nothing here advances the calculator: the page's frame loop (or a test's
// loop) must keep calling `calculator.advance` while a promise is pending.

import { USB_REPORT } from './calculator-runtime.js';

/** Bytes of a message in the first frame (after the 9 bytes of its header) and in the others. */
const FIRST_FRAME = USB_REPORT - 9;
const NEXT_FRAME = USB_REPORT - 1;
/** Frames after which the receiver acknowledges, if the message is not complete by then. */
const ACK_WINDOW = 64;

/** File types; the names are the ones of libhpcalcs' typesprime.h. */
export const TYPES = {
  settings: 0x00,
  app: 0x02,
  list: 0x03, // L0 to L9
  matrix: 0x04, // M0 to M9
  note: 0x05,
  program: 0x06,
  appNote: 0x07,
  appProgram: 0x08,
  complex: 0x09, // Z0 to Z9
  real: 0x0a, // A to Z
  modeConfig: 0x0b,
};

/** Commands, the first byte of a message. */
export const COMMANDS = {
  ready: 0xff,
  info: 0xfa,
  screen: 0xfc,
  backup: 0xf9,
  requestFile: 0xf8,
  file: 0xf7,
};

/** Screenshot formats the firmware knows: PNG, 320x240 or 160x120, 16 or 4 gray levels. */
export const SCREEN = { full: 8, fullSmall: 9, half: 10, halfSmall: 11 };

/** CRC-16 with the polynomial 0x1021, start value 0, bits shifted out at the top. */
export function crc16(bytes) {
  let crc = 0;
  for (const byte of bytes) {
    crc ^= byte << 8;
    for (let bit = 0; bit < 8; bit += 1) crc = crc & 0x8000 ? ((crc << 1) ^ 0x1021) & 0xffff : (crc << 1) & 0xffff;
  }
  return crc;
}

const textOf = (bytes) => new TextDecoder('utf-16le').decode(bytes);

/** Text as the calculator stores it: UTF-16, little endian, no terminator and no byte order mark. */
export function encodeText(text) {
  const bytes = new Uint8Array(text.length * 2);
  const view = new DataView(bytes.buffer);
  for (let i = 0; i < text.length; i += 1) view.setUint16(i * 2, text.charCodeAt(i), true);
  return bytes;
}

/** A name as the calculator stores it. */
export function encodeName(name) {
  if (!name || name.length > 127) throw new Error('a name has 1 to 127 characters');
  return encodeText(name);
}

/** The text of a program or note, without the byte order mark or the end mark the calculator adds. */
export function decodeText(bytes) {
  let text = textOf(bytes);
  if (text.charCodeAt(0) === 0xfeff) text = text.slice(1);
  return text.replace(/\0+$/, '');
}

/** A message that asks for something: the command and its bytes. */
export function command(cmd, ...bytes) {
  return Uint8Array.from([cmd, ...bytes]);
}

/**
 * A message that holds a file: command, 1, the length of the rest, then the
 * type, the length of the name, the CRC of everything but the last 6 bytes, the
 * name and the data. `cmd` is `COMMANDS.file` to send a file and
 * `COMMANDS.requestFile` (no data) to ask for one.
 */
export function fileMessage(cmd, { type, name, data = new Uint8Array(0) }) {
  const nameBytes = encodeName(name);
  const size = 4 + nameBytes.length + data.length;
  const message = new Uint8Array(6 + size);
  message.set([cmd, 1, 0, 0, 0, 0, type, nameBytes.length]);
  new DataView(message.buffer).setUint32(2, size);
  message.set(nameBytes, 10);
  message.set(data, 10 + nameBytes.length);
  const crc = crc16(message.subarray(0, size));
  message[8] = crc & 0xff;
  message[9] = crc >> 8;
  return message;
}

/** The file in a message from the calculator; `crcOk` says whether its check sum was right. */
export function readFile(message) {
  if (message.length < 10 || message[0] !== COMMANDS.file) throw new Error('not a file message');
  const size = new DataView(message.buffer, message.byteOffset).getUint32(2);
  const nameLength = message[7];
  if (message.length !== 6 + size || size < 4 + nameLength) throw new Error('the file message has the wrong length');
  const copy = Uint8Array.from(message);
  const embedded = copy[8] | (copy[9] << 8);
  copy[8] = 0;
  copy[9] = 0;
  return {
    type: message[6],
    name: textOf(message.subarray(10, 10 + nameLength)),
    data: message.slice(10 + nameLength),
    crcOk: crc16(copy.subarray(0, size)) === embedded,
  };
}

/** A screenshot in a message from the calculator: the PNG, and whether its check sum was right. */
export function readScreen(message, format) {
  const marker = [format, 0xff, 0xff, 0xff, 0xff];
  if (message.length < 14 || message[0] !== COMMANDS.screen || marker.some((byte, i) => message[8 + i] !== byte)) {
    throw new Error('not a screenshot message');
  }
  const copy = Uint8Array.from(message);
  const embedded = (copy[6] << 8) | copy[7];
  copy[6] = 0;
  copy[7] = 0;
  return { png: message.slice(13), crcOk: crc16(copy.subarray(6)) === embedded };
}

const u32le = (bytes, at) => new DataView(bytes.buffer, bytes.byteOffset).getUint32(at, true);

/** The number of the frame after `number`: 2 to 253, then 2 again. */
const nextFrame = (number) => (number === 253 ? 2 : number + 1);

/**
 * Cut a message into reports, as the firmware wants them after the switch to
 * its second protocol: the first has 1, the message's number and its length
 * (both little endian) in front of up to 55 bytes of it; the others have their
 * own number, from 2 on, in front of up to 63.
 */
export function toFrames(message, id) {
  const first = new Uint8Array(9 + Math.min(message.length, FIRST_FRAME));
  first[0] = 1;
  new DataView(first.buffer).setUint32(1, id, true);
  new DataView(first.buffer).setUint32(5, message.length, true);
  first.set(message.subarray(0, FIRST_FRAME), 9);
  const frames = [first];
  let number = 1;
  for (let at = FIRST_FRAME; at < message.length; at += NEXT_FRAME) {
    number = nextFrame(number);
    frames.push(Uint8Array.from([number, ...message.subarray(at, at + NEXT_FRAME)]));
  }
  return frames;
}

/** The acknowledgement of the first `received` bytes of message `id`, as a report. */
function acknowledgement(id, number, received) {
  const report = new Uint8Array(12);
  report.set([0xfe, 1, number, 0]);
  new DataView(report.buffer).setUint32(4, received, true);
  new DataView(report.buffer).setUint32(8, id, true);
  return report;
}

/**
 * Puts the reports of the other side together. `push` returns the messages a
 * report completed and the acknowledgements to send back, which the firmware
 * wants for every message and for every 64 frames of a long one. Reports that
 * start with 0xfe or 0xff (acknowledgements, filler) are not part of a message.
 */
export class Reader {
  constructor() {
    this.current = null;
  }

  reset() {
    this.current = null;
  }

  push(report) {
    const none = { messages: [], acknowledgements: [] };
    if (report[0] >= 0xfe) return none;
    let m = this.current;
    if (report[0] === 1) {
      if (m) {
        this.reset();
        throw new Error('a message started before the one before it ended');
      }
      m = { id: u32le(report, 1), size: u32le(report, 5), parts: [report.subarray(9)], got: report.length - 9, number: 1, frames: 1 };
      this.current = m;
    } else {
      if (!m || report[0] !== nextFrame(m.number)) {
        const wanted = m ? nextFrame(m.number) : 1;
        this.reset();
        throw new Error(`a report arrived out of order: got ${report[0]}, expected ${wanted}`);
      }
      m.parts.push(report.subarray(1));
      m.got += report.length - 1;
      m.number = report[0];
      m.frames += 1;
    }
    const complete = m.got >= m.size;
    const result = { messages: [], acknowledgements: [] };
    if (complete || m.frames % ACK_WINDOW === 0) {
      result.acknowledgements.push(acknowledgement(m.id, m.number, Math.min(m.got, m.size)));
    }
    if (complete) {
      const message = new Uint8Array(m.size);
      let at = 0;
      for (const part of m.parts) {
        message.set(part.subarray(0, Math.min(part.length, m.size - at)), at);
        at += part.length;
      }
      this.reset();
      result.messages.push(message);
    }
    return result;
  }
}

/** Emulated milliseconds a reply may take after the firmware has said it finished the request. */
const HANDLED_GRACE = 300;

/** The device information the firmware gives before the switch: 6 bytes of header and 0x6c of data, in two reports. */
const INFO_BYTES = 0x72;

/**
 * The cable. One request at a time; a second one waits for the first.
 * `timeout` is emulated milliseconds without any report from the calculator.
 */
export class Link {
  constructor(calculator, { timeout = 5000, clock = () => Number(calculator.machine.ex.prime_clock_ms()) } = {}) {
    this.calculator = calculator;
    this.timeout = timeout;
    this.clock = clock;
    this.reader = new Reader();
    this.nextId = 1;
    /** Whole messages from the calculator that nobody has taken yet. */
    this.inbox = [];
    /** The reports of the answer in the first protocol, while that lasts. */
    this.legacy = null;
    /** What the firmware said about itself when the cable was plugged in, as it said it. */
    this.information = null;
    this.problem = null;
    this.closed = null;
    this.isOpen = false;
    this.queue = Promise.resolve();
    this.waiting = null;
    /** When the last report came, by the calculator's clock. */
    this.activity = 0;
    /** The number of the request in flight, and when the firmware said it was done with it (0xff acknowledgement). */
    this.expect = 0;
    this.limit = timeout;
    this.graceful = false;
    this.handledAt = null;
  }

  /**
   * Plug in and switch the firmware to its second protocol. It starts in the
   * first, where a request for the device information is answered in two
   * reports; once those are in, `[0xff, 0xec]` makes it speak in numbered messages.
   */
  open() {
    return new Promise((resolve, reject) => {
      this.closed = null;
      this.problem = null;
      this.isOpen = false;
      this.legacy = [];
      this.nextId = 1;
      this.reader.reset();
      this.inbox.length = 0;
      this.opened = (link) => {
        clearInterval(this.openTimer);
        resolve(link);
      };
      this.notOpened = reject;
      // The calculator may be busy or not listening: say so instead of waiting for ever.
      const began = this.clock();
      clearInterval(this.openTimer);
      this.openTimer = setInterval(() => {
        if (this.isOpen || this.closed) {
          clearInterval(this.openTimer);
        } else if (this.clock() - began > 2 * this.timeout) {
          clearInterval(this.openTimer);
          this.calculator.unplug();
          reject(new Error('The calculator did not answer on the USB cable.'));
        }
      }, 20);
      this.calculator.plug({
        onReport: (report) => this.#arrived(report),
        onReady: () => this.calculator.sendReport(Uint8Array.from([0, COMMANDS.info])),
        onClose: (reason) => {
          clearInterval(this.openTimer);
          this.closed = reason;
          this.isOpen = false;
          reject(new Error(reason));
          this.#wake();
        },
      });
    });
  }

  /** Unplug. Requests still waiting end with `reason`, and so does an `open` that has not finished. */
  close(reason = null) {
    clearInterval(this.openTimer);
    this.calculator.unplug();
    this.isOpen = false;
    this.notOpened?.(new Error(reason ?? 'The cable was unplugged.'));
    if (reason) {
      this.closed = reason;
      this.#wake();
    }
  }

  #arrived(report) {
    if (this.legacy) {
      this.legacy.push(Uint8Array.from(report));
      const bytes = this.legacy.flatMap((part) => [...part.subarray(1)]);
      if (this.legacy.length >= 2 && bytes.length >= INFO_BYTES) {
        this.information = Uint8Array.from(bytes.slice(0, INFO_BYTES));
        this.legacy = null;
        this.calculator.sendReport(Uint8Array.from([0xff, 0xec]));
        this.isOpen = true;
        this.opened(this);
      }
      return;
    }
    if (report[0] === 0xfe && report[2] === 0xff && u32le(report, 8) === this.expect) this.handledAt = this.clock();
    if (report[0] < 0xfe) this.activity = this.clock();
    try {
      const { messages, acknowledgements } = this.reader.push(report);
      for (const acknowledgement of acknowledgements) this.calculator.sendReport(acknowledgement);
      this.inbox.push(...messages);
      if (messages.length) this.#wake();
    } catch (error) {
      this.problem = error;
      this.#wake();
    }
  }

  #wake() {
    const waiting = this.waiting;
    this.waiting = null;
    waiting?.();
  }

  /** Wait for the next message, the end of the connection, or `timeout` of the calculator's time. */
  #pause(since) {
    return new Promise((resolve) => {
      this.waiting = resolve;
      const poll = () => {
        if (this.waiting !== resolve) return;
        const now = this.clock();
        // Once the firmware says it is done with the request, a reply on its way has 300 ms to show.
        if (now - Math.max(since, this.activity) >= this.limit || (this.graceful && this.handledAt !== null && now - Math.max(this.handledAt, this.activity) >= HANDLED_GRACE)) {
          this.waiting = null;
          resolve();
        } else {
          setTimeout(poll, 4);
        }
      };
      setTimeout(poll, 4);
    });
  }

  /** Hand the message to the calculator and wait until it has taken all of it. */
  async #deliver(message) {
    const { calculator } = this;
    for (const report of toFrames(message, this.nextId)) calculator.sendReport(report);
    this.nextId += 1;
    let since = this.clock();
    let left = calculator.usb?.outgoing.length;
    while (left) {
      if (this.closed) throw new Error(this.closed);
      const now = calculator.usb?.outgoing.length ?? 0;
      if (now < left) since = this.clock();
      else if (this.clock() - since > this.timeout) throw new Error('the calculator does not take the data');
      left = now;
      if (left) await new Promise((resolve) => setTimeout(resolve, 4));
    }
  }

  /**
   * Send `message`, then collect the messages the calculator answers with until
   * `done(messages)` says there are enough, or it stays silent for `timeout`.
   */
  #request(message, done, timeout = this.timeout, graceful = false) {
    const run = async () => {
      if (!this.isOpen) throw new Error(this.closed ?? 'the cable is not plugged in; call open() first');
      this.inbox.length = 0;
      this.reader.reset();
      this.problem = null;
      this.limit = timeout;
      this.graceful = graceful;
      this.expect = this.nextId;
      this.handledAt = null;
      await this.#deliver(message);
      const messages = [];
      let since = this.clock();
      while (!done(messages)) {
        if (this.closed) throw new Error(this.closed);
        if (this.problem) throw this.problem;
        if (!this.inbox.length) {
          await this.#pause(since);
          if (this.problem) throw this.problem;
          if (!this.inbox.length) break;
        }
        since = this.clock();
        messages.push(...this.inbox.splice(0));
      }
      return messages;
    };
    const result = this.queue.then(run, run);
    this.queue = result.catch(() => {});
    return result;
  }

  /** Send a file: `{ type, name, data }` with `data` as the bytes the calculator keeps. Resolves once all of it left the page. */
  async sendFile(file) {
    if (!(file.data instanceof Uint8Array)) throw new Error('data must be a Uint8Array');
    // The calculator takes programs and notes without the byte order mark that text editors add.
    const bom = (file.type === TYPES.program || file.type === TYPES.note) && file.data[0] === 0xff && file.data[1] === 0xfe;
    const data = bom ? file.data.subarray(2) : file.data;
    await this.#request(fileMessage(COMMANDS.file, { ...file, data }), () => true);
  }

  /**
   * Ask for one file; `null` when the calculator has none of that type and name.
   * The firmware does not always answer a request for a single file (it says it
   * is done and sends nothing, firmware trace), but it always gives the whole
   * backup; so when the direct request stays unanswered, the backup is searched.
   */
  async receiveFile(type, name) {
    const [message] = await this.#request(fileMessage(COMMANDS.requestFile, { type, name }), (m) => m.length > 0, this.timeout, true);
    if (message) return readFile(message);
    return (await this.backup()).find((file) => file.type === type && file.name === name) ?? null;
  }

  /** Everything on the calculator: programs, notes, apps, lists, matrices, settings. */
  async backup() {
    const messages = await this.#request(command(COMMANDS.backup, 1), (all) => all.at(-1)?.[0] === COMMANDS.backup);
    if (messages.at(-1)?.[0] !== COMMANDS.backup) throw new Error('the backup ended early');
    return messages.slice(0, -1).map(readFile);
  }

  /** What is on the calculator: `{ type, name, size }` for each file. */
  async list() {
    return (await this.backup()).map(({ type, name, data }) => ({ type, name, size: data.length }));
  }

  /** A screenshot as PNG bytes. */
  async screenshot(format = SCREEN.full) {
    // The firmware needs a while to compress the picture, longer when the emulation is slow.
    const [message] = await this.#request(command(COMMANDS.screen, format), (m) => m.length > 0, Math.max(this.timeout, 30000));
    if (!message) throw new Error('the calculator sent no screenshot');
    const { png, crcOk } = readScreen(message, format);
    if (!crcOk) throw new Error('the screenshot arrived damaged');
    return png;
  }

  /** What the calculator said about itself when the cable was plugged in, as it said it: not interpreted. */
  info() {
    return this.information;
  }
}
