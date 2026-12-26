// SPDX-License-Identifier: GPL-2.0-or-later
// Reading order. The four sides of the pad follow the last row.
// Each pair is an output column and its active-low input bit.
const MATRIX = [
  [5,64], [6,64], [6,4], [0,128],
  [2,1], [1,1], [0,1], [4,4],
  [3,1], [0,2], [1,2], [1,4], [2,4], [3,4],
  [6,16], [2,2], [3,2], [4,2], [5,2], [2,64],
  [5,8], [5,4], [5,16], [6,8], [4,1], [5,1],
  [0,8], [1,8], [2,8], [3,8], [4,8],
  [0,16], [1,16], [2,16], [3,16], [4,16],
  [0,32], [1,32], [2,32], [3,32], [4,32],
  [0,64], [1,64], [0,4], [3,64], [4,64],
  [6,2], [6,32], [6,1], [5,32],
];
const SHIFT_KEY = 0, ALPHA_KEY = 1, ON_KEY = 3, BACKSPACE_KEY = 29, AC_KEY = 30;
const PAD_SIDES = {46:"up", 47:"left", 48:"right", 49:"down"};
const DELETE_IS_SHIFT_BACKSPACE = false;
const PC_CODES = {
  Backquote: SHIFT_KEY, Tab: ALPHA_KEY, F8: 2, Escape: ON_KEY, Backspace: BACKSPACE_KEY,
  Delete: AC_KEY, Enter: 45, NumpadEnter: 45, ArrowUp: 46, ArrowLeft: 47, ArrowRight: 48, ArrowDown: 49,
};
const PC_CHARS = {
  7:26, 8:27, 9:28, 4:31, 5:32, 6:33, 1:36, 2:37, 3:38, 0:41,
  "*":34, "/":35, "+":39, "-":40, ".":42, "=":45, "(":12, ")":13, "^":8,
  s:16, c:17, t:18, e:19, r:5, f:6, l:24, n:25,
};
const PC_PAIRS = {",":[0,13], "%":[0,12]}, PC_NAVIGATION = {};
// The 300s+ has ÷R in place of the separate negative sign key.
if (MODEL.name === "300splus") {
  Object.assign(PC_CHARS, {h:15, i:14, m:22, a:44});
  PC_PAIRS["_"] = [SHIFT_KEY, 20]; // SHIFT Simp
}

function keyLabels() {
  const labels = new Map();
  for (const [key, code] of Object.entries(PC_CHARS)) labels.set(code, [key.toUpperCase()]);
  for (const [code, key] of Object.entries({0:"`", 1:"Tab", 2:"F8", 3:"Esc", 29:"Bksp", 30:"Del",
    45:"Enter", 46:"↑", 47:"←", 48:"→", 49:"↓"})) labels.set(+code, [key]);
  return labels;
}
