// SPDX-License-Identifier: GPL-2.0-or-later
function setupOutput({ $ }, page) {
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
    for (let i = 0; i < events.length; i += 2) {
      const period = events[i], value = events[i + 1];
      if (period) tone(period, value);
    }
  };
}
