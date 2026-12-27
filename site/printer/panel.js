// SPDX-License-Identifier: GPL-2.0-or-later
// Installed only in the 17bII+ site bundle, after the calculator's beeper.
const setupBeeper = setupOutput;
setupOutput = function (host, page) {
  const { $ } = host, beep = setupBeeper(host, page);
  const button = $("printer"), dialog = $("print-dialog"), roll = new Printer82240();
  const art = $("printer-vector"), frame = $("printer-frame"), tear = $("paper-tear");
  const mode = $("printer-mode"), real = $("real-printer"), status = $("paper-status");
  const power = $("printer-power"), paper = $("paper"), bitmap = $("paper-bitmap");
  let on = page.preference("printer-power", "1") === "1";
  let renderer, loading, pending, last = 0, reset = true, dirty = true;
  let position = Number(on), switched = 0, start = position;

  function request() {
    const win = host.view();
    if (!pending && dialog.open && !win.document.hidden) pending = win.requestAnimationFrame(draw);
  }

  async function load() {
    loading = true;
    try {
      const module = await makePrinterFace({ wasmBinary: await host.asset("printer.wasm") });
      const error = module._printerLoadFace();
      if (error) throw new Error(module.UTF8ToString(error));
      renderer = module;
      request();
    } catch (error) {
      page.notice("The printer drawing could not load. The printed roll is still available.");
      real.checked = false;
      view();
    } finally {
      loading = false;
    }
  }

  function draw() {
    const now = performance.now();
    pending = 0;
    if (!dialog.open) return;
    const state = roll.status;
    status.textContent = !on ? "Power off" : state.outOfPaper ? "Out of paper. Tear off the roll." :
      state.textTruncated ? "Text shortened. Save PNG for the full roll." :
      state.row || state.column ? "Row " + state.row + " · Column " + state.column : "Ready";
    if (!real.checked) {
      plainPaper();
      return;
    }
    if (!renderer) {
      if (!loading) load();
      return;
    }
    const width = Math.min(3986, Math.round(frame.getBoundingClientRect().width * host.view().devicePixelRatio));
    const height = Math.round(width * 1644 / 800);
    if (width < 2) return;
    if (dirty) roll.copyInkTo(renderer.HEAPU8, renderer._printerInk());
    const moving = renderer._printerTick(last ? now - last : 0, roll.row, roll.column, reset);
    last = now;
    reset = dirty = false;
    const slide = Math.min(1, (now - switched) / 150);
    position = start + (Number(on) - start) * slide;
    const pixels = renderer._printerPaint(width, height, on, position);
    if (!pixels) return;
    if (art.width !== width || art.height !== height) {
      art.width = width;
      art.height = height;
    }
    const bytes = new Uint8ClampedArray(renderer.HEAPU8.buffer, pixels, width * height * 4);
    art.getContext("2d").putImageData(new ImageData(bytes, width, height), 0, 0);
    const top = renderer._printerPaperTop(), bottom = renderer._printerPaperBottom();
    tear.hidden = top >= bottom;
    tear.style.top = 100 * top / height + "%";
    tear.style.height = 100 * (bottom - top) / height + "%";
    if (moving || slide < 1) request();
  }

  function plainPaper() {
    const {width, height, data} = roll.getBitmap();
    bitmap.width = width;
    bitmap.height = height;
    bitmap.getContext("2d").putImageData(new ImageData(data, width, height), 0, 0);
    const holder = $("paper-holder");
    holder.scrollTop = holder.scrollHeight;
  }
  function view() {
    frame.hidden = !real.checked;
    $("paper-holder").hidden = real.checked;
    request();
  }
  function update() {
    paper.textContent = roll.getText();
    dirty = true;
    if (!dialog.open) button.setAttribute("data-unread", "");
    request();
  }
  function charset() {
    // The 17bII+ uses the original character set, just like the 17BII.
    roll.charsetOverride = mode.value === "authentic" ? null : mode.value === "B" ? "B" : "A";
  }
  function save(blob, extension) {
    if (!blob) return page.notice("Could not save the paper.");
    const link = document.createElement("a");
    link.download = "hp82240." + extension;
    link.href = URL.createObjectURL(blob);
    link.click();
    setTimeout(() => URL.revokeObjectURL(link.href), 30000);
  }
  mode.value = page.preference("printer-mode", "auto");
  if (!mode.value) mode.value = "auto";
  mode.onchange = () => { charset(); page.remember("printer-mode", mode.value); };
  charset();
  real.checked = page.preference("real-printer", "1") === "1";
  real.onchange = () => { view(); page.remember("real-printer", real.checked ? "1" : "0"); };
  button.onclick = () => {
    if (dialog.open) return dialog.close();
    button.removeAttribute("data-unread");
    dialog.showModal();
    view();
  };
  function syncPower() {
    power.setAttribute("aria-pressed", String(on));
    $("paper-feed").disabled = $("paper-advance").disabled = !on;
  }
  syncPower();
  power.onclick = () => {
    start = position;
    switched = performance.now();
    on = !on;
    syncPower();
    roll.reset();
    reset = true;
    page.remember("printer-power", on ? "1" : "0");
    request();
  };
  $("paper-advance").onclick = $("paper-feed").onclick = () => {
    if (on) { roll.feed(real.checked); update(); }
  };
  $("clear-paper").onclick = tear.onclick = () => {
    if (!host.view().confirm("Tear off the paper and clear this roll?")) return;
    roll.clear();
    reset = true;
    update();
  };
  $("save-paper").onclick = () => save(new Blob([roll.getText()], {type: "text/plain"}), "txt");
  $("paper-save").onclick = () => {
    plainPaper();
    bitmap.toBlob(blob => save(blob, "png"), "image/png");
  };
  host.onView((win, signal) => {
    const resize = new win.ResizeObserver(request);
    resize.observe(dialog);
    win.document.addEventListener("visibilitychange", request, { signal });
    signal.addEventListener("abort", () => {
      resize.disconnect();
      win.cancelAnimationFrame(pending);
      pending = 0;
    });
    request();
  });
  view();
  return events => {
    beep(events);
    if (!on) return;
    let printed = false;
    for (let i = 0; i < events.length; i += 2) {
      if (events[i] === 0) {
        roll.write(events[i+1]);
        printed = true;
      }
    }
    if (printed) update();
  };
};
