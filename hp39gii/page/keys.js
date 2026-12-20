// SPDX-License-Identifier: GPL-2.0-or-later
// The computer keyboard: which calculator keys each computer key presses.
// Codes are those of data/keys.tsv, which the faceplate uses too.
const SHIFT_KEY = 41;
const ALPHA_KEY = 36;
const BACKSPACE_KEY = 20;
const ON_KEY = 46;
/** Keys that repeat when held: the arrows and Backspace, as on the calculator. */
const REPEATING_CODES = [9, 10, 14, 15, BACKSPACE_KEY];
/** The cursor pad's codes: each gets its own side of the round button. */
const PAD_SIDES = { 9: "up", 15: "down", 14: "left", 10: "right" };
/** Shift and Backspace is Clear here, so the Delete key does not stand for it. */
const DELETE_IS_SHIFT_BACKSPACE = false;

/** By event.code, for keys whose character does not matter. */
const PC_CODES = {
  F1: 0, F2: 1, F3: 2, F4: 3, F5: 4, F6: 5,
  ArrowUp: 9, ArrowRight: 10, ArrowLeft: 14, ArrowDown: 15,
  Home: 11, Escape: 12, Backspace: BACKSPACE_KEY, Enter: 50, NumpadEnter: 50,
  Tab: SHIFT_KEY, Insert: ALPHA_KEY,
};

/** By character. Letters press the key that carries the letter. */
const PC_CHARS = {
  0: 47, 1: 42, 2: 43, 3: 44, 4: 37, 5: 38, 6: 39, 7: 32, 8: 33, 9: 34,
  "+": 45, "-": 40, "*": 35, "/": 30, ".": 48, ",": 31, "(": 28, ")": 29,
};
[16, 17, 18, 19, 21, 22, 23, 24, 25, 26, 27, 28, 29, 30, 31, 32, 33, 34, 35, 37, 38, 39, 40, 42, 43, 44]
  .forEach((code, i) => { PC_CHARS[String.fromCharCode(97 + i)] = code; });

const PC_PAIRS = {};
const PC_NAVIGATION = {};

/** What Keyboard labels writes on each key, at most two per key. */
function keyLabels() {
  const names = { ArrowUp: "↑", ArrowLeft: "←", ArrowRight: "→", ArrowDown: "↓", Escape: "Esc",
    Backspace: "Bksp", Tab: "Tab", Insert: "Ins" };
  const labels = new Map();
  const add = (code, name) => {
    const list = labels.get(code) || [];
    if (list.length < 2 && !list.includes(name)) list.push(name);
    labels.set(code, list);
  };
  for (const [name, code] of Object.entries(PC_CODES))
    if (name !== "NumpadEnter") add(code, names[name] || name);
  for (const [name, code] of Object.entries(PC_CHARS))
    add(code, /^[a-z]$/.test(name) ? name.toUpperCase() : name);
  return labels;
}
