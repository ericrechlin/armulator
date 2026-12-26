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
  Tab: SHIFT_KEY, Backquote: ALPHA_KEY, F8: 2, Escape: ON_KEY, Backspace: BACKSPACE_KEY,
  Delete: AC_KEY, Enter: 45, NumpadEnter: 45, ArrowUp: 46, ArrowLeft: 47, ArrowRight: 48, ArrowDown: 49,
};
const PC_CHARS = {
  7:26, 8:27, 9:28, 4:31, 5:32, 6:33, 1:36, 2:37, 3:38, 0:41,
  "*":34, "/":35, "+":39, "-":40, ".":42, "=":45,
  q:4, r:5, f:6, d:7,                     // square, root, fraction, decimal
  "^":8, o:10, g:11, "(":12, ")":13,       // power, degrees, engineering
  h:15, s:16, c:17, t:18, e:19,           // hyperbolic, trig, exponent
  b:23, l:24, n:25, j:43, a:44,           // log base, log, ln, recall (as on the 33s), answer
};
const PC_PAIRS = {",":[SHIFT_KEY,13], "%":[SHIFT_KEY,12]}, PC_NAVIGATION = {};
if (MODEL.name === "300splus") {
  Object.assign(PC_CHARS, {v:9, i:14, p:20, k:21, m:22});  // ÷R, inverse, Simp, CALC, M+
  PC_PAIRS["_"] = [SHIFT_KEY, 20]; // SHIFT Simp
} else {
  Object.assign(PC_CHARS, {"_":9, u:14, i:20, m:21, v:22});  // sign, cube, inverse, M+, absolute value
}

function keyLabels() {
  const labels = new Map();
  for (const [key, code] of Object.entries(PC_CHARS)) labels.set(code, [key.toUpperCase()]);
  const names = {Backquote:"`", Escape:"Esc", Backspace:"Bksp", Delete:"Del",
    ArrowUp:"↑", ArrowLeft:"←", ArrowRight:"→", ArrowDown:"↓"};
  for (const [key, code] of Object.entries(PC_CODES))
    if (key !== "NumpadEnter") labels.set(code, [names[key] ?? key]);
  return labels;
}
