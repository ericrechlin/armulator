// SPDX-License-Identifier: GPL-2.0-or-later
// Face order, from the six menu keys to the bottom row.
const SHIFT_KEY = 27, ON_KEY = 32, BACKSPACE_KEY = 16, ALPHA_KEY = -1;
const PAD_SIDES = {}, DELETE_IS_SHIFT_BACKSPACE = false, PC_NAVIGATION = {};
const PC_CODES = {
  F1: 0, F2: 1, F3: 2, F4: 3, F5: 4, F6: 5,
  Escape: 11, Insert: 12, Backspace: BACKSPACE_KEY, ArrowUp: 17, ArrowDown: 22,
  Backquote: SHIFT_KEY, Delete: ON_KEY, Enter: 35, NumpadEnter: 35,
};
const PC_CHARS = {
  s: 6, r: 7, "%": 8, d: 9, p: 10, i: 12, "_": 13, "(": 14, ")": 15,
  7: 18, 8: 19, 9: 20, "/": 21,
  4: 23, 5: 24, 6: 25, "*": 26,
  1: 28, 2: 29, 3: 30, "-": 31,
  c: 32, 0: 33, ".": 34, ",": 34, "=": 35, "+": 36,
};
const PC_PAIRS = { e: [SHIFT_KEY, 13], "^": [SHIFT_KEY, 26] };

function keyLabels() {
  const labels = new Map();
  const names = { ArrowUp: "↑", ArrowDown: "↓", Backspace: "Bksp", Backquote: "`", Escape: "Esc", Insert: "Ins", Delete: "Del" };
  for (const [key, code] of Object.entries(PC_CODES))
    if (key !== "NumpadEnter") labels.set(code, [names[key] || key]);
  for (const [key, code] of Object.entries(PC_CHARS)) labels.set(code, [...(labels.get(code) || []), key.toUpperCase()]);
  return labels;
}
