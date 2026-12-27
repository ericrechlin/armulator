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
  for (const name of ["pointerdown", "keydown"]) document.body.addEventListener(name, enableAudio, true);

  /** Sounds one tone, not before the time `after`; returns when it ends. */
  function tone(halfPeriod, ticks, after) {
    if (!sound.checked || context?.state !== "running" || !ticks) return after;
    const oscillator = context.createOscillator(), volume = context.createGain();
    const start = Math.max(context.currentTime, after), end = start + ticks / 512;
    oscillator.type = "square";
    oscillator.frequency.value = 32768 / (2 * halfPeriod);
    volume.gain.setValueAtTime(.035, start);
    volume.gain.linearRampToValueAtTime(0, end);
    oscillator.connect(volume).connect(context.destination);
    oscillator.start(start);
    oscillator.stop(end);
    return end;
  }

  return events => {
    // At a high speed one frame can hold several tones: one after the other.
    let after = 0;
    for (let i = 0; i < events.length; i += 2) {
      const period = events[i], value = events[i + 1];
      if (period) after = tone(period, value, after);
    }
  };
}
