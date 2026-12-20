// Prints, as JSON, the firmware key codes that Paste sends for a text (the keys only,
// in order, press and release as pairs): node page/plan_keys.mjs FILE [--editor]
import { readFileSync } from "node:fs";
import vm from "node:vm";
import { KEYCODES } from "../web/calculator-runtime.js";

const here = new URL(".", import.meta.url).pathname;
const sandbox = {};
vm.runInNewContext(readFileSync(here + "keys.js", "utf8") + readFileSync(here + "paste.js", "utf8") +
  "\nthis.planPaste = planPaste;", sandbox);
const text = readFileSync(process.argv[2], "utf8");
const plan = sandbox.planPaste(text, { autoIndent: process.argv.includes("--editor") });
console.log(JSON.stringify({ ops: plan.ops.map(op => op.key !== undefined ? KEYCODES[op.key] : op.touch ? "touch" : "settle"),
                             left: plan.left }));
