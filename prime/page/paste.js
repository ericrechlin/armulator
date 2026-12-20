// Typing text into the calculator: which keys produce each character.
// Uses the key codes of keys.js (the same numbers the faceplates use).

const KEY_ENTER = 30, KEY_RIGHT = 8, KEY_LEFT = 7, KEY_DELETE = BACKSPACE_KEY;
const KEY_CHARS_MENU = 14;   // [Shift][Vars]
const KEY_COMPARE_MENU = 39; // [Shift][6]: < ≤ > ≥ == ≠ and or not xor

/** Characters on a key of their own, or under [Shift] or [Alpha]: [modifier, key]. */
const PASTE_PLAIN = {
  0: 47, 1: 42, 2: 43, 3: 44, 4: 37, 5: 38, 6: 39, 7: 32, 8: 33, 9: 34,
  "+": 50, "-": 45, "*": 40, "/": 35, ".": 48, ",": 29, "^": 20, " ": 49,
};
const PASTE_PAIRS = {
  "=": [SHIFT_KEY, 48], "_": [SHIFT_KEY, 49], "π": [SHIFT_KEY, 44], "√": [SHIFT_KEY, 26], "▸": [SHIFT_KEY, 31],
  "#": [ALPHA_KEY, 44], ":": [ALPHA_KEY, 45], ";": [ALPHA_KEY, 50],
};
/** The menu behind [Shift][6]: the number key that picks each. */
const PASTE_COMPARE = { "<": 32, "≤": 33, ">": 34, "≥": 35, "≠": 38 };
/** The menu behind [Shift][9], by row and column. Touching a cell types it. */
const PASTE_POPUP = [..."!→∞°′″&Å", ..."αβγΔδελθ", ..."μρΣστφχΩ"];
/** The Characters table ([Shift][Vars]): ASCII from 32, 16 to a row, then this row. */
const PASTE_LATIN = "¡Ç£¤¥¦§¨©ª«¬\0®¯°";
const PASTE_ASCII_VIA_TABLE = new Set("$%'?@\\|~`");
const PASTE_OPENERS = { "(": ")", "[": "]", "{": "}", '"': '"' };
/**
 * How long the calculator is given after an opening bracket or quote, in 2 ms
 * stretches of its own time. It shows the closing one long before it is done with
 * it: a Right Arrow up to 80 ms after the opening key could move two places (seen
 * in the program editor at 118 MIPS), so it gets 300 ms, like a line break.
 */
const PASTE_OPEN_SETTLE = 150;

const popupCell = index => [55 + 30 * (index % 8), 84 + 35 * Math.floor(index / 8)];
const tableCell = index => [10 + 20 * (index % 16), 32 + 24 * Math.floor(index / 16)];

/**
 * What to press to type `text`. Returns `{ ops, left, tabs }`: `ops` are
 * `{ key }` (tap a key), `{ touch: [x, y] }` (tap the screen after the menu that
 * the key before opened), and `{ settle: true }` (wait until the calculator
 * has caught up); `left` lists the characters that have no way in, in the
 * order they appear, each once; `tabs` is true when tabs became spaces.
 *
 * The calculator closes every bracket and quote it opens, so a closing one in
 * the text moves over the one already there instead of typing another. The
 * program editor starts each new line with the spaces of the line before (and
 * one more after a line with nothing but spaces); with `autoIndent` those are
 * deleted again, so the text comes out as it went in. In CAS (`cas`) [Alpha]
 * gives a small letter and [Shift][Alpha] a capital, the other way round.
 */
function planPaste(text, { autoIndent = false, cas = false } = {}) {
  const ops = [], left = [], pending = [];
  let tabs = false;
  const key = (...codes) => { for (const code of codes) ops.push({ key: code }); };
  const skip = () => ops.push({ settle: true });

  function open(character) {
    if (character === "(") key(28);
    else if (character === "[") key(SHIFT_KEY, 38);
    else if (character === "{") key(SHIFT_KEY, 33);
    else key(ALPHA_KEY, 47);
    // The calculator adds the closing one after the key is taken, and is busy with it
    // for longer than it looks (see PASTE_OPEN_SETTLE).
    ops.push({ settle: PASTE_OPEN_SETTLE });
  }
  function close(character) {
    const at = pending.lastIndexOf(character);
    // A quote closes the string it is in, also past brackets opened inside it.
    if (at >= 0 && (character === '"' || at === pending.length - 1)) {
      while (pending.length - 1 > at) { key(SHIFT_KEY, KEY_DELETE); pending.pop(); }
      key(KEY_RIGHT);
      pending.pop();
    } else {
      // Not one the calculator is waiting for: make a pair, and remove the opening half.
      open({ ")": "(", "]": "[", "}": "{" }[character]);
      key(KEY_LEFT, SHIFT_KEY, KEY_DELETE, KEY_RIGHT);
    }
  }

  const characters = [...text.replace(/\r\n?/g, "\n")];
  let indent = 0, inIndent = true;  // the spaces the current line starts with
  for (let i = 0; i < characters.length; i++) {
    const c = characters[i];
    if (c === "\n") { /* the count is used below, then reset */ }
    else if (inIndent && (c === " " || c === "\t")) indent++;
    else inIndent = false;
    if (/[a-zA-Z]/.test(c)) {
      const upper = c === c.toUpperCase();
      let end = i;
      while (end < characters.length && /[a-zA-Z]/.test(characters[end]) && (characters[end] === characters[end].toUpperCase()) === upper) end++;
      const run = characters.slice(i, end);
      // A run is typed with the letters locked, a short one letter by letter.
      const lock = run.length >= 3;
      const start = upper !== cas ? [ALPHA_KEY] : [SHIFT_KEY, ALPHA_KEY];
      if (lock) key(...start, ALPHA_KEY);
      for (const letter of run) {
        if (!lock) key(...start);
        key(PC_CHARS[letter.toLowerCase()]);
      }
      if (lock) key(ALPHA_KEY);
      i = end - 1;
    } else if (Object.hasOwn(PASTE_PLAIN, c)) key(PASTE_PLAIN[c]);
    else if (Object.hasOwn(PASTE_PAIRS, c)) key(...PASTE_PAIRS[c]);
    else if (c === "\n") {
      key(KEY_ENTER);
      // After a line with nothing on it but spaces the editor adds one more.
      if (autoIndent) for (let n = indent + (inIndent ? 1 : 0); n > 0; n--) key(BACKSPACE_KEY);
    }
    else if (c === "\t") { key(PASTE_PLAIN[" "]); tabs = true; }
    else if (Object.hasOwn(PASTE_OPENERS, c) && !(pending.includes(PASTE_OPENERS[c]) && c === '"')) {
      open(c);
      pending.push(PASTE_OPENERS[c]);
    } else if (c === '"' || c === ")" || c === "]" || c === "}") close(c);
    else if (Object.hasOwn(PASTE_COMPARE, c)) { key(SHIFT_KEY, KEY_COMPARE_MENU); skip(); key(PASTE_COMPARE[c]); }
    else if (PASTE_POPUP.includes(c)) { key(SHIFT_KEY, 34); skip(); ops.push({ touch: popupCell(PASTE_POPUP.indexOf(c)) }); }
    else if (PASTE_ASCII_VIA_TABLE.has(c) || PASTE_LATIN.includes(c) && c !== "\0") {
      const index = PASTE_LATIN.includes(c) ? 96 + PASTE_LATIN.indexOf(c) : c.charCodeAt(0) - 32;
      key(SHIFT_KEY, KEY_CHARS_MENU);
      ops.push({ settle: true }, { touch: tableCell(index) }, { settle: true }, { key: KEY_ENTER });
    } else if (!left.includes(c)) left.push(c);
    else continue;
    if (c === "\n") { indent = 0; inIndent = true; skip(); }
    else if (Object.hasOwn(PASTE_COMPARE, c) || PASTE_POPUP.includes(c)) skip();
  }
  // Closers the calculator added for brackets the text never closed.
  while (pending.length) { key(SHIFT_KEY, KEY_DELETE); pending.pop(); }
  return { ops, left, tabs };
}
