// Plays what planPaste() presses on a model of the calculator's editor (it closes
// brackets and quotes by itself, has Alpha and Shift states, menus) and checks that
// the text comes out as it went in. The model is written from what the firmware does.
//
//     node page/test_paste_plan.mjs
import { readFileSync } from "node:fs";
import vm from "node:vm";

const here = new URL(".", import.meta.url).pathname;
const code = readFileSync(here + "keys.js", "utf8") + readFileSync(here + "paste.js", "utf8") +
  "\nthis.planPaste = planPaste; this.PC_CHARS = PC_CHARS; this.PASTE_PLAIN = PASTE_PLAIN; this.PASTE_POPUP = PASTE_POPUP;" +
  "\nthis.PASTE_LATIN = PASTE_LATIN; this.popupCell = popupCell; this.tableCell = tableCell;";
const sandbox = {};
vm.runInNewContext(code, sandbox);
const { planPaste, PC_CHARS, PASTE_PLAIN, PASTE_POPUP, PASTE_LATIN, popupCell, tableCell } = sandbox;

const letterOf = {};
for (const [name, key] of Object.entries(PC_CHARS)) if (/^[a-z]$/.test(name)) letterOf[key] = name;
const plainOf = {};
for (const [name, key] of Object.entries(PASTE_PLAIN)) plainOf[key] = name;
const SHIFT = 41, ALPHA = 36, ENTER = 30, LEFT = 7, RIGHT = 8, BACKSPACE = 19;

function play(ops, autoIndent = false) {
  let text = [], at = 0, shift = false, alpha = null, menu = null, picked = null;
  const put = (character, pair) => { text.splice(at, 0, character, ...(pair ? [pair] : [])); at++; };
  const letter = key => alpha === "lower" || alpha === "lockL" ? letterOf[key] : letterOf[key].toUpperCase();
  for (const op of ops) {
    if (op.settle) continue;
    if (op.touch) {
      const [x, y] = op.touch;
      if (menu === "popup") {
        const index = PASTE_POPUP.findIndex((_, i) => popupCell(i)[0] === x && popupCell(i)[1] === y);
        if (index < 0) throw new Error(`no cell at ${x},${y}`);
        put(PASTE_POPUP[index]);
        menu = null;
      } else if (menu === "chars") {
        picked = null;
        for (let i = 0; i < 112; i++) if (tableCell(i)[0] === x && tableCell(i)[1] === y) picked = i;
        if (picked === null) throw new Error(`no cell at ${x},${y}`);
      } else throw new Error("a touch with no menu");
      continue;
    }
    const k = op.key;
    if (menu === "compare") {
      const table = { 32: "<", 33: "≤", 34: ">", 35: "≥", 38: "≠" };
      if (!table[k]) throw new Error(`compare menu: key ${k}`);
      put(table[k]);
      menu = null;
      continue;
    }
    if (menu === "chars") {
      if (k !== ENTER || picked === null) throw new Error("the Characters table wants a cell and OK");
      put(picked < 96 ? String.fromCharCode(32 + picked) : PASTE_LATIN[picked - 96], picked === 8 ? ")" : null);
      menu = picked = null;
      continue;
    }
    if (k === SHIFT) { shift = !shift; continue; }
    if (k === ALPHA) {
      if (shift) { alpha = "lower"; shift = false; }
      else if (alpha === "lockU" || alpha === "lockL") alpha = null;
      else if (alpha === "lower") alpha = "lockL";
      else if (alpha === "one") alpha = "lockU";
      else alpha = "one";
      continue;
    }
    const wasShift = shift; shift = false;
    if (wasShift) {
      const table = { 48: "=", 49: "_", 44: "π", 26: "√", 31: "▸" };
      if (k === 38) put("[", "]");
      else if (k === 33) put("{", "}");
      else if (k === BACKSPACE) { if (at < text.length) text.splice(at, 1); }
      else if (k === 39) menu = "compare";
      else if (k === 34) menu = "popup";
      else if (k === 14) menu = "chars";
      else if (table[k]) put(table[k]);
      else throw new Error(`Shift and key ${k}`);
      continue;
    }
    if (alpha) {
      const oneShot = alpha === "one" || alpha === "lower";
      if (letterOf[k] && !(oneShot && k === 47)) put(letter(k));
      else if (oneShot && { 47: 1, 44: 1, 45: 1, 50: 1 }[k]) put({ 47: '"', 44: "#", 45: ":", 50: ";" }[k], k === 47 ? '"' : null);
      else throw new Error(`Alpha and key ${k}`);
      if (oneShot) alpha = null;
      continue;
    }
    if (k === 28) put("(", ")");
    else if (k === ENTER) {
      put("\n");
      if (autoIndent) {  // the program editor repeats the line before's spaces
        const before = text.slice(0, at - 1).join("").split("\n").pop();
        for (const space of before.match(/^ */)[0] + (before.trim() === "" ? " " : "")) put(space);
      }
    } else if (k === BACKSPACE) { if (at > 0) { text.splice(at - 1, 1); at--; } }
    else if (k === LEFT) at = Math.max(0, at - 1);
    else if (k === RIGHT) at = Math.min(text.length, at + 1);
    else if (plainOf[k] !== undefined) put(plainOf[k]);
    else throw new Error(`key ${k} does nothing in the model`);
  }
  return text.join("");
}

let failures = 0;
function check(name, ok, detail = "") {
  console.log(`${ok ? "ok  " : "FAIL"}  ${name}${ok ? "" : " — " + detail}`);
  if (!ok) failures++;
}
function roundTrip(name, text, expected = text, autoIndent = false) {
  const plan = planPaste(text, { autoIndent });
  let got;
  try { got = play(plan.ops, autoIndent); } catch (error) { got = `error: ${error.message}`; }
  check(name, got === expected && plan.left.length === 0, JSON.stringify({ got, expected, left: plan.left }));
}

roundTrip("digits and operators", "12+3*4-5/6.7,8^9");
roundTrip("upper and lower case, runs and single letters", "Hello World ABC abc aBc X y");
roundTrip("assignment and comparison", "x:=a<b AND c≥d OR e≠f");
roundTrip("balanced brackets", "f(a,[1,{2,3}],(4))");
roundTrip("an empty pair", "f()");
roundTrip("quotes, with brackets inside", 'PRINT("a (b [c {d");');
roundTrip("a quote after a quote", 'a:="x";b:="y";');
roundTrip("two quotes together", '""');
roundTrip("an unclosed bracket", "f(a,b");
roundTrip("a lone closing bracket", "a)b");
roundTrip("lone closers of every kind", "a)b]c}d");
roundTrip("mismatched brackets", "(a]b)");
roundTrip("an unclosed quote", 'a"b');
roundTrip("line breaks", "a\nb\r\nc\rd", "a\nb\nc\nd");
roundTrip("brackets across lines", "f(a,\n  b)\nx");
roundTrip("symbols with keys", "π√▸ #;:_=");
roundTrip("symbols from menus", "α+β≠γ!&→∞°");
roundTrip("symbols from the Characters table", "50% $5 'x' a?b @ \\ | ~ `");
roundTrip("Latin letters in the table", "©®°£");
roundTrip("a short program", 'EXPORT AB(n)\nBEGIN\n  LOCAL k,s:=0;\n  FOR k FROM 1 TO n DO\n    s:=s+k^2;\n  END;\n  RETURN s;\nEND;');
roundTrip("indented lines in the program editor", "BEGIN\n  a:=1;\n    b:=2;\n\n   \n  c:=3;\nEND;", undefined, true);
roundTrip("blank lines, with and without spaces", "a\n\nb\n   \n\n  c", undefined, true);
roundTrip("an indented line inside brackets", "f(a,\n    b)\n  x", undefined, true);
roundTrip("a tab at the start of a line", "a\n\tb", "a\n b", true);
const openerThenRight = planPaste("f()").ops;
check("paste waits between an opening bracket and moving past its partner",
  openerThenRight.findIndex(op => op.settle) === openerThenRight.findIndex(op => op.key === RIGHT) - 1);
check("in CAS a capital is [Shift][Alpha] and a small letter [Alpha]",
  planPaste("A", { cas: true }).ops[0].key === SHIFT && planPaste("a", { cas: true }).ops[0].key === ALPHA);
check("what has no key is named, once", JSON.stringify(planPaste("a≈b≈∑").left) === JSON.stringify(["≈", "∑"]));
check("what has no key is not typed", play(planPaste("a≈b").ops) === "ab");
check("tabs are spaces, and said so", planPaste("a\tb").tabs && play(planPaste("a\tb").ops) === "a b");
const arrows = (text, given) => planPaste(text, { math: true, ...given }).ops.filter(op => op.leaves).length;
check("a fraction is left before the next operator, a power inside it with it", arrows("1/2+3") === 1 && arrows("1/2^2*3") === 2 && arrows("(1/2)*3") === 1);
check("a sign and an exponent of an exponent stay", arrows("2^-1") === 1 && arrows("2^-1+1") === 1 && arrows("2^3^2") === 2);
check("in quotes nothing is left", arrows('"1/2+3"') === 0);
check("only a minus at the start is a sign for an empty entry", planPaste("-2-3", { math: true }).ops.filter(op => op.first).length === 1);
const spare = text => planPaste(text, { math: true }).ops.filter(op => op.spare).length;
check("spaces next to operators are spare, those between words and in quotes are not", spare("1 + 2 a") === 2 && spare('"1 + 2"') === 0 && spare(" 4 / 2 ") === 4);
check("empty text types nothing", planPaste("").ops.length === 0);
const long = Array.from({ length: 400 }, (_, i) => `  IF v[${i}]>${i} THEN w:=w+"x${i}"; END;`).join("\n");
roundTrip("400 lines", long);

if (failures) { console.log(`${failures} failed`); process.exit(1); }
console.log("all passed");
