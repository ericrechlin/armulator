// SPDX-License-Identifier: GPL-2.0-or-later
// Paste: which keys type a text. Codes are those of data/keys.tsv.
//
// The calculator does not close brackets or quotes by itself and does not indent,
// so text goes in as it is. What has no key comes from the character table
// ([Shift][Vars]): it opens at the space, shows 48 characters of the font to a
// page, 16 to a row; F4 turns the page and F6 takes the character.

const PASTE_F1 = 0, PASTE_F4 = 3, PASTE_F6 = 5, PASTE_RIGHT = 10, PASTE_DOWN = 15;
const PASTE_TABLE = 16;  // Vars

const PASTE_KEYS = {
  0: [47], 1: [42], 2: [43], 3: [44], 4: [37], 5: [38], 6: [39], 7: [32], 8: [33], 9: [34],
  "+": [45], "-": [40], "*": [35], "/": [30], "^": [27], ".": [48], ",": [31], "(": [28], ")": [29],
  "\n": [50],
  " ": [ALPHA_KEY, 45], ":": [ALPHA_KEY, 48], ";": [ALPHA_KEY, 49], '"': [ALPHA_KEY, 47],
  "=": [SHIFT_KEY, 48], "[": [SHIFT_KEY, 38], "]": [SHIFT_KEY, 39], "{": [SHIFT_KEY, 33], "}": [SHIFT_KEY, 34],
  "!": [SHIFT_KEY, 35], "π": [SHIFT_KEY, 44], "√": [SHIFT_KEY, 26],
  "▸": [PASTE_F1],  // the STO soft key, in Home and the program editor
};

/** Typed as something else that means the same to the calculator. */
const PASTE_AS = {
  "≤": "<=", "≥": ">=", "≠": "<>", "“": '"', "”": '"', "‘": "'", "’": "'",
  "−": "-", "–": "-", "×": "*", "÷": "/", "→": "▸", "\t": " ", "\u00a0": " ",
};

/** The keys that pick `character` from the table, or null when it is not in the part used here. */
function pasteFromTable(character) {
  const code = character.codePointAt(0);
  // ASCII from 32 on the first two pages, Latin-1 from 161 on the next two.
  const index = code >= 33 && code <= 126 ? code - 32 : code >= 161 && code <= 255 ? 96 + code - 161 : -1;
  if (index < 0) return null;
  return [SHIFT_KEY, PASTE_TABLE,
    ...Array(Math.floor(index / 48)).fill(PASTE_F4),
    ...Array(Math.floor(index % 48 / 16)).fill(PASTE_DOWN),
    ...Array(index % 16).fill(PASTE_RIGHT), PASTE_F6];
}

/**
 * What to press to type `text`, with SHIFT and ALPHA off. Returns `{ keys, left }`:
 * `left` lists the characters that have no way in, each once.
 */
function planPaste(text) {
  const keys = [], left = [];
  const characters = [...text.replace(/\r\n?/g, "\n")].flatMap(c => [...PASTE_AS[c] ?? c]);
  const letter = /^[a-zA-Z]$/, capital = c => c === c.toUpperCase();
  for (let i = 0; i < characters.length; i++) {
    const c = characters[i];
    if (letter.test(c)) {
      let end = i + 1;
      while (end < characters.length && letter.test(characters[end]) && capital(characters[end]) === capital(c)) end++;
      const start = capital(c) ? [ALPHA_KEY] : [SHIFT_KEY, ALPHA_KEY];
      // A run is typed with the letters locked, a short one letter by letter.
      if (end - i >= 3) {
        keys.push(...start, ALPHA_KEY, ...characters.slice(i, end).map(x => PC_CHARS[x.toLowerCase()]), ALPHA_KEY);
      } else {
        for (const x of characters.slice(i, end)) keys.push(...start, PC_CHARS[x.toLowerCase()]);
      }
      i = end - 1;
      continue;
    }
    const found = Object.hasOwn(PASTE_KEYS, c) ? PASTE_KEYS[c] : pasteFromTable(c);
    if (found) keys.push(...found);
    else if (!left.includes(c)) left.push(c);
  }
  return { keys, left };
}
