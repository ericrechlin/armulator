// SPDX-License-Identifier: GPL-2.0-or-later
// The computer keyboard for the HP 10bII+: which calculator keys each computer key presses.
// A code is the key's place on the face, row * 5 + column, counting from the top left (N is 0,
// ON is 35): the core's matrix column is the row and its matrix row the place in it
// (data/keys-10bii.tsv).
const BLUE_SHIFT_KEY = 20;
const SHIFT_KEY = 25;       // the orange one: most of the printed legends
const ALPHA_KEY = -1;       // the calculator has none
const BACKSPACE_KEY = 14;
const ON_KEY = 35;
/** Keys that repeat when held: the one that takes back a digit. */
const REPEATING_CODES = [BACKSPACE_KEY];
const PAD_SIDES = {};
const DELETE_IS_SHIFT_BACKSPACE = false;

/** By event.code, for keys whose character does not matter. */
const PC_CODES = {
  Backspace: BACKSPACE_KEY, Escape: ON_KEY, Enter: 38, NumpadEnter: 38, Tab: SHIFT_KEY, Backquote: BLUE_SHIFT_KEY,
  Delete: 30,
};

/** By character: the same keys as the 30b where the two have one (n i p m f for the top row). */
const PC_CHARS = {
  n: 0, i: 1, p: 2, m: 3, f: 4,
  " ": 5, u: 6, s: 7, e: 8, a: 9,
  k: 10, "%": 11, j: 12, h: 13,
  "~": 15, r: 16, q: 17, w: 18, y: 19,
  7: 21, 8: 22, 9: 23, "/": 24,
  4: 26, 5: 27, 6: 28, "*": 29,
  c: 30, 1: 31, 2: 32, 3: 33, "-": 34,
  o: 35, 0: 36, ".": 37, ",": 37, "=": 38, "+": 39,
};

const PC_PAIRS = {};
const PC_NAVIGATION = {};

/** What Keyboard labels writes on each key, at most two per key. */
function keyLabels() {
  const names = { Backspace: "Bksp", Escape: "Esc", Tab: "Tab", Backquote: "`", Delete: "Del" };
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
