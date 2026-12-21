// SPDX-License-Identifier: GPL-2.0-or-later
// The computer keyboard for the HP 35s: which calculator keys each computer key presses.
// A code is the key's place on the face in reading order, row by row from the top (R/S is 0,
// + is 38), then the four arrow keys (39 up, 40 left, 41 right, 42 down); C is 34.
const YELLOW_KEY = 24;
const BLUE_KEY = 29;
const SHIFT_KEY = YELLOW_KEY;
const ALPHA_KEY = -1;       // the calculator has none: the letters are on the blue shift
const BACKSPACE_KEY = 18;
const ON_KEY = 34;          // C: clears, and switches the calculator on
/** Keys that repeat when held: the one that takes back a digit, and the arrows. */
const REPEATING_CODES = [BACKSPACE_KEY, 39, 40, 41, 42];
const PAD_SIDES = {};
const DELETE_IS_SHIFT_BACKSPACE = false;

/** The core's matrix place of each key, [column, row] (data/keys-35s.tsv), by code; C goes to the core's own C line. */
const MATRIX = [
  [2, 4], [1, 4], [1, 3], [2, 1],                         // R/S GTO XEQ MODE
  [3, 4], [2, 3], [3, 3], [3, 1],                         // RCL R-down x<>y i
  [4, 4], [4, 3], [5, 3], [4, 1], [2, 2], [3, 2],         // SIN COS TAN sqrt y^x 1/x
  [5, 4], [6, 3], [5, 1], [4, 2], [5, 2],                 // ENTER +/- E ( ) backspace
  [6, 4], [7, 3], [6, 1], [6, 2], [7, 2],                 // EQN 7 8 9 divide
  [7, 4], [8, 3], [7, 1], [8, 1], [8, 2],                 // yellow 4 5 6 multiply
  [8, 4], [9, 4], [9, 3], [9, 1], [9, 2],                 // blue 1 2 3 subtract
  null, [10, 4], [10, 3], [10, 1], [10, 2],               // C 0 . Sigma+ +
  [0, 4], [0, 3], [0, 2], [0, 1],                         // up left right down
];

/** By event.code, for keys whose character does not matter. */
const PC_CODES = {
  Backspace: BACKSPACE_KEY, Escape: ON_KEY, Delete: ON_KEY, Enter: 14, NumpadEnter: 14, Tab: BLUE_KEY, Backquote: YELLOW_KEY,
  ArrowUp: 39, ArrowLeft: 40, ArrowRight: 41, ArrowDown: 42,
};

/** By character: digits and the four operations as printed; the letters name the key that carries that letter in blue. */
const PC_CHARS = {
  7: 20, 8: 21, 9: 22, "/": 23,
  4: 25, 5: 26, 6: 27, "*": 28,
  1: 30, 2: 31, 3: 32, "-": 33,
  0: 35, ".": 36, "+": 38, ";": 37, "[": 4, "\\": 13,
  "(": 17, ")": 17,
  a: 0, b: 1, c: 2, d: 3,             // the letter printed in blue on each key: A R/S, B GTO, C XEQ, D MODE,
  e: 5, f: 6, g: 7,                   // E R-down, F x<>y, G i,
  h: 8, i: 9, j: 10, k: 11, l: 12, m: 13,   // H SIN ... M 1/x,
  n: 15, o: 16, p: 17, q: 19,         // N +/-, O E, P ( ), Q EQN,
  r: 20, s: 21, t: 22, u: 25, v: 26, w: 27, x: 30, y: 31, z: 32,   // R 7 ... Z 3
};

/** A shift, then a key, as a person would press them: ] is blue shift RCL (STO), the comma yellow shift 0, ! blue shift Sigma+, = yellow shift +/-. */
const PC_PAIRS = { "]": [BLUE_KEY, 4], ",": [YELLOW_KEY, 35], "!": [BLUE_KEY, 37], "=": [YELLOW_KEY, 15] };
const PC_NAVIGATION = {};

/** What Keyboard labels writes on each key, at most two per key. */
function keyLabels() {
  const names = { Backspace: "Bksp", Escape: "Esc", Tab: "Tab", Backquote: "`", Delete: "Del", ArrowUp: "↑", ArrowLeft: "←",
    ArrowRight: "→", ArrowDown: "↓" };
  const labels = new Map();
  const add = (code, name) => {
    const list = labels.get(code) || [];
    if (list.length < 2 && !list.includes(name)) list.push(name);
    labels.set(code, list);
  };
  for (const [name, code] of Object.entries(PC_CODES))
    if (name !== "NumpadEnter") add(code, names[name] || name);
  for (const [name, code] of Object.entries(PC_CHARS))
    add(code, name === " " ? "Space" : /^[a-z]$/.test(name) ? name.toUpperCase() : name);
  for (const [name, [, code]] of Object.entries(PC_PAIRS)) add(code, name);
  return labels;
}
