// SPDX-License-Identifier: GPL-2.0-or-later
// A paste goes through the same key queue as a tap. Check all of it first.
// In particular an unsupported character must never join two numbers.
function numberKeys(text) {
  const input = text.trim().replaceAll("−", "-").replaceAll("×", "*").replaceAll("÷", "/");
  const result = [];
  let operand = true, i = 0;
  while (i < input.length) {
    if (/\s/.test(input[i])) { i++; continue; }
    if (operand && input[i] === "(") { result.push(14); i++; continue; }
    if (!operand && input[i] === ")") { result.push(15); i++; continue; }
    if (!operand && "+-*/=".includes(input[i])) {
      result.push(PC_CHARS[input[i++]]);
      operand = true;
      continue;
    }
    if (!operand) return null;
    const number = /^([+-]?)((?:\d+\.?\d*|\.\d+))(?:[eE]([+-]?)(\d{1,3}))?/.exec(input.slice(i));
    if (!number) return null;
    const [, sign, digits, exponentSign, exponent] = number;
    const significant = digits.replace(".", "").replace(/^0+/, "");
    if (significant.length > 12) return null;
    // The first digit that counts stands between 10^-499 and 10^499: beyond that the calculator makes it 0 or 1E500.
    const place = (digits.split(".")[1] ?? "").length, power = significant.length - 1 - place + Number((exponentSign ?? "") + (exponent ?? 0));
    if (/[1-9]/.test(digits) && Math.abs(power) > 499) return null;
    for (const digit of digits) result.push(PC_CHARS[digit]);
    if (sign === "-") result.push(13);
    if (exponent) {
      // The sign key would turn the sign of the whole number: after E the exponent's sign is the minus key.
      result.push(SHIFT_KEY, 13);
      if (exponentSign === "-") result.push(PC_CHARS["-"]);
      for (const digit of exponent) result.push(PC_CHARS[digit]);
    }
    operand = false;
    i += number[0].length;
  }
  return result;
}

function setupPaste(host, page) {
  const { $ } = host;
  let active = null;
  const cancel = () => { active = null; $("paste").setAttribute("aria-pressed", "false"); };
  async function type(text) {
    const calc = host.calc();
    if (!calc || host.booting() || host.isOff() || active) return;
    const keys = text.length <= 4096 && numberKeys(text);
    if (!keys) {
      page.notice("Paste a number or calculation with a decimal point and up to 12 significant digits in a number, from 1E-499 to 9.99999999999E499. Nothing was typed.");
      return;
    }
    if (calc.asksLanguage()) {
      page.notice("Choose a language on the calculator first. Nothing was typed.");
      return;
    }
    const token = active = {};
    $("paste").setAttribute("aria-pressed", "true");
    try {
      const wait = async () => {
        while (active === token && calc.alive && (calc.queue.length || calc.delay))
          await new Promise(resolve => setTimeout(resolve, 20));
        return active === token && host.calc() === calc && calc.alive && !calc.off;
      };
      if (!keys.length || !await wait()) return;
      if (calc.shifted()) keys.unshift(SHIFT_KEY);
      for (const code of keys) {
        if (!await wait()) break;
        page.tap(code);
      }
    } finally { if (active === token) cancel(); }
  }

  $("paste").onclick = async () => {
    if (active) { cancel(); return; }
    const calc = host.calc();
    if (!calc || host.booting() || calc.off) return;
    // Reset reuses the processor. Invalidate the pending request even
    // when the current calculator has the same identity as before.
    const request = active = {};
    $("paste").setAttribute("aria-pressed", "true");
    let text;
    try {
      text = await host.view().navigator.clipboard.readText();
    } catch {
      if (request !== active) return;
      cancel();
      if (calc !== host.calc()) return;
      $("paste-text").value = "";
      $("paste-dialog").showModal();
      return;
    }
    if (request !== active) return;
    cancel();
    if (calc === host.calc()) await type(text);
  };
  $("paste-type").onclick = () => { $("paste-dialog").close(); type($("paste-text").value); };
  document.body.addEventListener("paste", event => {
    if (host.view().document.querySelector("dialog[open]") || event.target.closest?.("input, textarea, select")) return;
    event.preventDefault();
    type(event.clipboardData?.getData("text/plain") ?? "");
  });
  document.body.addEventListener("keydown", event => {
    if (!active) return;
    if (event.key === "Escape") event.stopImmediatePropagation();
    cancel();
  }, true);
  $("face").addEventListener("pointerdown", cancel, true);
  return { type, cancel };
}
