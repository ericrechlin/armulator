// SPDX-License-Identifier: GPL-2.0-or-later
// The computer keyboard for the HP 33s: which calculator keys each computer key presses.
// A code is the key's number on the face (data/keys-face.tsv): ENG 0, MODES 1, SOLVE 2, DISPLAY 3, then the grid of
// five by eight row by row (e^x is 4, + is 43), then the arrows (44 up, 45 left, 46 right, 47 down).

/** The 33s's glyphs the tests read, as runs of (first glyph, the characters from it on); the core's display.rs has the same. */
const GLYPHS = [[45, "0123456789"], [55, "ABCDEFGHIJKLMNOPQRSTUVWXYZ"], [81, "abcdeEfgh"], [90, "lnt"], [93, "x"], [95, "y"], [96, "+-*/^"],
  [102, "²"], [104, "√"], [106, "()π%"], [112, "\""], [121, "Σ"], [124, "=."], [127, ","], [129, ":!→"], [140, "<>"], [145, ";"],
  [153, "∫"], [166, "[]"], [195, "↑↓"], [201, "_?"], [204, "×÷"], [256, "←"], [0, "ABCDEFGGHIJKLMNOPQRRSTUVWXYZΣ"],
  [171, "0123456789"]];

/** What the shared page code (hp35s/page/model.js) needs to know about this model. */
const MODEL = {
  name: "33s",
  boot: { cycles: 3e6, settle: .5, tap: false },    // it shows 0 by itself
  // The 33s has no reset button: its User's Guide resets by keys, to stop what is running with stored data kept. The C key
  // does that on the running firmware; a restart of the processor would not keep the programs.
  resetQuestion: "Reset the calculator? This presses C: it stops a running program, SOLVE or integration and cancels " +
    "what is being entered. It also clears X. Variables, programs and the rest of the stack are kept.",
  signs: [28, 29],          // the minus sign of each line is a segment of its own, left of the first character
  character(rom, columns) {           // the firmware's font: seven row bytes a glyph, bit 4 the left pixel
    if (columns.join() === "0,32,32,32,32") return "-";             // an exponent's sign
    const rows = Array.from({ length: 7 }, (_, r) => columns.reduce((row, column, j) => row | (column >> (6 - r) & 1) << (4 - j), 0));
    const find = () => {
      for (const [first, characters] of GLYPHS) {
        const list = [...characters];
        for (let n = 0; n < list.length; n++)
          if (rows.every((v, r) => v === rom[0x5E62 + (first + n) * 7 + r])) return list[n];
      }
      return null;
    };
    let found = find();
    if (found === null && rows[6] === 31) { rows[6] = 0; found = find(); }    // menus underline their items
    return found ?? "?";
  },
};

const YELLOW_KEY = 29;      // the left shift
const BLUE_KEY = 34;        // the right shift
const SHIFT_KEY = YELLOW_KEY;
const ALPHA_KEY = -1;       // the calculator has none: it asks for a letter when it wants one
const BACKSPACE_KEY = 23;
const ON_KEY = 39;          // C: clears, and switches the calculator on
/** Keys that repeat when held: the one that takes back a digit, and the arrows. */
const REPEATING_CODES = [BACKSPACE_KEY, 44, 45, 46, 47];
const PAD_SIDES = {};
const DELETE_IS_SHIFT_BACKSPACE = false;

/** The core's matrix place of each key, [column, row] (data/keys-33s.tsv), by code; C goes to the core's own C line. */
const MATRIX = [
  [1, 3], [11, 3], [1, 1], [11, 1],                       // ENG MODES SOLVE DISPLAY
  [2, 2], [3, 2], [4, 2], [5, 2], [12, 2],                // e^x LN y^x 1/x Sigma+
  [2, 1], [3, 1], [4, 1], [5, 1], [12, 1],                // R-down x^2 sqrt xroot %
  [2, 3], [3, 3], [4, 3], [5, 3], [12, 3],                // STO RCL SIN COS TAN
  [2, 4], [3, 4], [4, 4], [5, 4], [12, 4],                // XEQ x<>y +/- E backspace
  [6, 4], [7, 4], [8, 4], [9, 4], [10, 4],                // R/S 7 8 9 divide
  [6, 3], [7, 3], [8, 3], [9, 3], [10, 3],                // left-shift 4 5 6 multiply
  [6, 1], [7, 1], [8, 1], [9, 1], [10, 1],                // right-shift 1 2 3 subtract
  null, [7, 2], [8, 2], [9, 2], [10, 2],                  // C 0 . ENTER +
  [0, 1], [0, 2], [0, 4], [0, 3],                         // up left right down
];

/** By event.code, for keys whose character does not matter. */
const PC_CODES = {
  Backspace: BACKSPACE_KEY, Escape: ON_KEY, Delete: ON_KEY, Enter: 42, NumpadEnter: 42, Tab: BLUE_KEY, Backquote: YELLOW_KEY,
  ArrowUp: 44, ArrowLeft: 45, ArrowRight: 46, ArrowDown: 47,
  Home: 0, PageUp: 1, End: 2, PageDown: 3,      // ENG MODES SOLVE DISPLAY, which lie around the arrows the same way
  Insert: 19,                                   // XEQ
};

/** By character: digits and the four operations as printed; the letters name the key that carries that letter. */
const PC_CHARS = {
  7: 25, 8: 26, 9: 27, "/": 28,
  4: 30, 5: 31, 6: 32, "*": 33,
  1: 35, 2: 36, 3: 37, "-": 38,
  0: 40, ".": 41, "+": 43, ";": 8, "[": 15, "]": 14, "\\": 7, " ": 24, ":": 9,   // Space is R/S, : is printed by R-down
  a: 4, b: 5, c: 6, d: 7, e: 8,               // A e^x, B LN, C y^x, D 1/x, E Sigma+,
  f: 10, g: 11, h: 12, i: 13,                 // F x^2, G sqrt, H xroot, I %,
  j: 15, k: 16, l: 17, m: 18,                 // J RCL, K SIN, L COS, M TAN,
  n: 20, o: 21, p: 22,                        // N x<>y, O +/-, P E,
  q: 25, r: 26, s: 27, t: 30, u: 31, v: 32,   // Q 7, R 8, S 9, T 4, U 5, V 6,
  w: 35, x: 36, y: 37, z: 40,                 // W 1, X 2, Y 3, Z 0
};

/** A shift, then a key, as a person would press them: ( and ) are right shift +/- and E, = is right shift backspace, ! left shift 1/x. */
const PC_PAIRS = { "(": [BLUE_KEY, 21], ")": [BLUE_KEY, 22], "=": [BLUE_KEY, 23], "!": [YELLOW_KEY, 7] };
const PC_NAVIGATION = {};
