// SPDX-License-Identifier: GPL-2.0-or-later
// The 17bII+ transmits a character at a time. Keep a text roll for this tab.
function setupOutput({ $ }, page) {
  const paper = $("paper"), printer = $("printer"), dialog = $("print-dialog");
  printer.onclick = () => {
    printer.removeAttribute("data-unread");
    dialog.showModal();
    paper.scrollTop = paper.scrollHeight;
  };
  $("clear-paper").onclick = () => { paper.textContent = ""; };
  $("save-paper").onclick = () => {
    const a = document.createElement("a");
    a.download = "hp-17b.txt";
    a.href = URL.createObjectURL(new Blob([paper.textContent], { type: "text/plain" }));
    a.click();
    setTimeout(() => URL.revokeObjectURL(a.href), 30000);
  };

  const sound = $("beep");
  let context;
  function enableAudio() {
    if (!sound.checked || !window.AudioContext) return;
    try {
      context ??= new AudioContext();
      if (context.state === "suspended") context.resume().catch(() => {});
    } catch {
      page.notice("This browser could not start the beeper.");
    }
  }
  sound.checked = page.preference("beep", "1") === "1";
  sound.onchange = () => {
    page.remember("beep", sound.checked ? "1" : "0");
    enableAudio();
  };
  for (const name of ["pointerdown", "keydown"]) addEventListener(name, enableAudio, true);

  function tone(halfPeriod, ticks) {
    if (!sound.checked || context?.state !== "running" || !ticks) return;
    const oscillator = context.createOscillator(), volume = context.createGain();
    const start = context.currentTime, end = start + ticks / 512;
    oscillator.type = "square";
    oscillator.frequency.value = 32768 / (2 * halfPeriod);
    volume.gain.setValueAtTime(.035, start);
    volume.gain.linearRampToValueAtTime(0, end);
    oscillator.connect(volume).connect(context.destination);
    oscillator.start(start);
    oscillator.stop(end);
  }

  return events => {
    let text = "";
    for (let i = 0; i < events.length; i += 2) {
      const period = events[i], value = events[i + 1];
      if (period) tone(period, value);
      else if (value === 10) text += "\n";
      else if (value >= 32) text += String.fromCharCode(value);
    }
    if (text) {
      paper.textContent = (paper.textContent + text).slice(-65536);
      if (dialog.open) paper.scrollTop = paper.scrollHeight;
      else printer.setAttribute("data-unread", "");
    }
  };
}
