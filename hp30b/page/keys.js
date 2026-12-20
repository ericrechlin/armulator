// SPDX-License-Identifier: GPL-2.0-or-later
// The computer keyboard: which calculator keys each computer key presses.
// A code is the key's place in the matrix, column * 6 + row; each printed row
// of keys is one column, from N (0) down to ON/CE (36).
const SHIFT_KEY = 30;
const ALPHA_KEY = -1;  // the calculator has none
const BACKSPACE_KEY = 16;
const ON_KEY = 36;
/** Keys that repeat when held: the arrows and Backspace. */
const REPEATING_CODES = [18, 24, BACKSPACE_KEY];
const PAD_SIDES = {};
const DELETE_IS_SHIFT_BACKSPACE = false;

/** By event.code, for keys whose character does not matter. */
const PC_CODES = {
  F1: 0, F2: 1, F3: 2, F4: 3, F5: 4, F6: 5, F7: 6, F8: 7, F9: 8, F10: 9, F11: 10, F12: 11,
  Insert: 12, ArrowUp: 18, ArrowDown: 24, Escape: ON_KEY, Backspace: BACKSPACE_KEY, Delete: ON_KEY,
  Enter: 39, NumpadEnter: 39, Tab: SHIFT_KEY,
};

/** By character. */
const PC_CHARS = {
  0: 37, 1: 31, 2: 32, 3: 33, 4: 25, 5: 26, 6: 27, 7: 19, 8: 20, 9: 21,
  ".": 38, ",": 38, "+": 40, "-": 34, "*": 28, "/": 22, "=": 39, "(": 13, ")": 14, "%": 10, "\\": 15,
  " ": 12,
  n: 0, i: 1, p: 2, m: 3, f: 4, a: 5, c: 6, r: 7, v: 8, b: 9, l: 11,
};

const PC_PAIRS = {};
const PC_NAVIGATION = {};

/** What Keyboard labels writes on each key, at most two per key. */
function keyLabels() {
  const names = { ArrowUp: "↑", ArrowDown: "↓", Escape: "Esc", Backspace: "Bksp", Tab: "Tab",
    Insert: "Ins", Delete: "Del" };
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
  return labels;
}
