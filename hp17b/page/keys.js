// SPDX-License-Identifier: GPL-2.0-or-later
// Emu-web's 17BII (keyb17b.kmi), translated from row and column to face order.
const SHIFT_KEY = 27, ON_KEY = 32, BACKSPACE_KEY = 16, ALPHA_KEY = -1;
const PAD_SIDES = {}, DELETE_IS_SHIFT_BACKSPACE = false, PC_NAVIGATION = {};
const PC_CODES = {
  F1: 0, F2: 1, F3: 2, F4: 3, F5: 4, F6: 5,
  F7: 6, F8: 7, F9: 8, F10: 9, F11: 10, F12: 11,
  Tab: SHIFT_KEY, Escape: ON_KEY, Delete: ON_KEY, Backspace: BACKSPACE_KEY,
  ArrowUp: 17, ArrowDown: 22, Enter: 12, NumpadEnter: 12,
};
// With Num Lock off the 17BII accepts the navigation codes 38, 40 and 46.
// The physical codes stay the same when the pad types digits. Resolve
// these three aliases before the shared key handler, leaving keyup to it.
document.body.addEventListener("keydown", event => {
  if (event.code === "Numpad2" || event.code === "Numpad8" || event.code === "NumpadDecimal") {
    // Keep aliases out of the lists of shortcuts. With Num Lock on the
    // undefined value leaves the digit or decimal character to PC_CHARS.
    Object.defineProperty(PC_CODES, event.code, { configurable: true, value: PC_CODES[event.key] });
  }
}, true);
const PC_CHARS = {
  "[": 6, "]": 7, "%": 8, ";": 9, "'": 10, "`": 11,
  "\\": 13, "(": 14, ")": 15,
  7: 18, 8: 19, 9: 20, "/": 21,
  4: 23, 5: 24, 6: 25, "*": 26,
  1: 28, 2: 29, 3: 30, "-": 31,
  0: 33, ",": 34, ".": 34, "=": 35, "+": 36,
};
// A letter presses its group, then its place within that group, on the six menu keys.
const MENU_LETTERS = ["ABCDE", "FGHI", "JKLM", "NOPQ", "RSTUV", "WXYZ"];
const PC_PAIRS = {};
MENU_LETTERS.forEach((letters, group) => {
  Array.from(letters).forEach((letter, place) => {
    PC_PAIRS[letter] = PC_PAIRS[letter.toLowerCase()] = [group, place];
  });
});

function keyLabels() {
  // The two labels on each key follow the order on the 17BII Lite page.
  const labels = new Map(MENU_LETTERS.map((letters, i) => [i, ["F" + (i+1), letters[0]]]));
  const names = { Escape: "Esc", Backspace: "Bksp", Delete: "Del", ArrowUp: "↑", ArrowDown: "↓" };
  for (const [key, code] of Object.entries(PC_CODES))
    if (code >= 12 && key !== "NumpadEnter")
      labels.set(code, [...(labels.get(code) || []), names[key] || key]);
  for (const [key, code] of Object.entries(PC_CHARS)) labels.set(code, [key]);
  for (const [i, key] of ["[", "]", "%", ";", "'", "`"].entries()) labels.set(i+6, [key, "F" + (i+7)]);
  labels.set(34, [",", "."]);
  return labels;
}
