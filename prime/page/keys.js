// SPDX-License-Identifier: GPL-2.0-or-later
// The computer keyboard: which calculator keys each computer key presses.
// Codes are those of keys.tsv, which the faceplates use too.
const SHIFT_KEY = 41;
const ALPHA_KEY = 36;
const BACKSPACE_KEY = 19;
const ON_KEY = 46;
/** The computer's Delete key is Shift and Backspace. */
const DELETE_IS_SHIFT_BACKSPACE = true;
/** Keys that repeat when held on the computer, besides those that type. */
const REPEATING_CODES = [BACKSPACE_KEY, 2, 7, 8, 12];  // and the arrows
/** The cursor pad's codes: each gets its own side of the round button. */
const PAD_SIDES = { 2: "up", 12: "down", 7: "left", 8: "right" };

/** By event.code, for keys whose character does not matter. */
const PC_CODES = {
  F1: 0, F2: 5, F3: 1, F4: 6, F5: 11, F6: 3, F7: 9, F8: 13, F9: 4, F10: 10, F12: 46,
  ArrowUp: 2, ArrowLeft: 7, ArrowRight: 8, ArrowDown: 12,
  Escape: 4, Backspace: BACKSPACE_KEY, Enter: 30, NumpadEnter: 30,
  Tab: SHIFT_KEY, Backquote: ALPHA_KEY,
};

/** By character. Letters press the key that carries the letter. */
const PC_CHARS = {
  0: 47, 1: 42, 2: 43, 3: 44, 4: 37, 5: 38, 6: 39, 7: 32, 8: 33, 9: 34,
  "+": 50, "-": 45, "*": 40, "/": 35, ".": 48, ",": 29, "(": 28, "\\": 27, " ": 49, "^": 20,
};
[14, 15, 16, 17, 18, 20, 21, 22, 23, 24, 25, 26, 27, 28, 29, 31, 32, 33, 34, 35, 37, 38, 39, 40, 42, 43]
  .forEach((code, i) => { PC_CHARS[String.fromCharCode(97 + i)] = code; });

/** Characters printed as a Shift or Alpha legend: [modifier, key]. */
const PC_PAIRS = {
  "=": [SHIFT_KEY, 48], "_": [SHIFT_KEY, 49], "[": [SHIFT_KEY, 38], "]": [SHIFT_KEY, 38],
  "{": [SHIFT_KEY, 33], "}": [SHIFT_KEY, 33],
  "#": [ALPHA_KEY, 44], ":": [ALPHA_KEY, 45], ";": [ALPHA_KEY, 50], '"': [ALPHA_KEY, 47],
};

/** By event.code: the computer's navigation keys are Shift and an arrow. */
const PC_NAVIGATION = {
  Home: [SHIFT_KEY, 7], End: [SHIFT_KEY, 8], PageUp: [SHIFT_KEY, 2], PageDown: [SHIFT_KEY, 12],
};

/** What Keyboard labels writes on each key, at most two per key. */
function keyLabels() {
  const names = { ArrowUp: "↑", ArrowLeft: "←", ArrowRight: "→", ArrowDown: "↓", Escape: "Esc",
    Backspace: "Bksp", Tab: "Tab", Backquote: "`" };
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
  add(BACKSPACE_KEY, "Del");
  for (const [name, [, code]] of Object.entries(PC_NAVIGATION)) add(code, name === "PageUp" ? "PgUp" : name === "PageDown" ? "PgDn" : name);
  return labels;
}
