// SPDX-License-Identifier: GPL-2.0-or-later
// Installed only in the 17bII+ site bundle, after the calculator's beeper.
const setupBeeper = setupOutput;
setupOutput = function (host, page) {
  const { $ } = host, beep = setupBeeper(host, page);
  const button = $("printer"), dialog = $("print-dialog"), roll = new Printer82240();
  const art = $("printer-vector"), frame = $("printer-frame"), tear = $("paper-tear");
  const holder = $("printer-holder"), handle = $("printer-resize");
  const mode = $("printer-mode"), real = $("real-printer"), status = $("paper-status");
  const power = $("printer-power"), paper = $("paper"), bitmap = $("paper-bitmap");
  let on = page.preference("printer-power", "1") === "1";
  let renderer, loading, pending, last = 0, reset = true, dirty = true;
  let position = Number(on), switched = 0, start = position;

  // Adapted from emu-web's fitPrinterPhoto, wireScaleHandle and wirePrinter.
  // Keep the requested size even when a smaller window limits the drawing.
  const win = () => dialog.ownerDocument.defaultView;
  const scale = () => frame.getBoundingClientRect().width / 800;
  let zoom = "fit", drag = null, needsFit = false;
  const rememberZoom = () => page.remember("printer-zoom", zoom);
  function describeScale() {
    const shown = scale();
    if (!shown) return;
    handle.setAttribute("aria-valuenow", Math.max(.1, shown).toFixed(2));
    handle.setAttribute("aria-valuetext", `${zoom === "fit" ? "Fit, " : ""}${Math.round(shown * 100)} percent`);
  }
  function fitPrinter() {
    needsFit = false;
    dialog.setPrinterWidth(zoom === "fit" ? 0 : 800 * Number(zoom));
    if (!dialog.open || holder.hidden) return;
    const panel = dialog.closest("aside");
    const top = holder.getBoundingClientRect().top + dialog.parentElement.scrollTop;
    const offset = win().innerWidth <= 719 ? top - panel.getBoundingClientRect().top : top;
    // Room below the drawing for the corner, status and padding.
    const height = Math.max(160, win().innerHeight - offset - 44);
    holder.style.setProperty("--printer-fit-height", `${height}px`);
    describeScale();
  }
  dialog.fitPrinter = fitPrinter;
  function setZoom(value, remember) {
    zoom = value === "fit" || !Number.isFinite(Number(value)) ? "fit" : String(Math.max(.1, Number(value)));
    if (zoom === "fit") holder.style.removeProperty("--printer-width");
    else holder.style.setProperty("--printer-width", `${800 * Number(zoom)}px`);
    fitPrinter();
    if (remember) rememberZoom();
  }
  setZoom(page.preference("printer-zoom", "fit"), false);
  handle.onpointerdown = event => {
    if (event.button !== 0 || drag) return;
    drag = { id: event.pointerId, x: event.clientX, y: event.clientY, scale: scale() };
    handle.setPointerCapture(event.pointerId);
    event.preventDefault();
  };
  handle.onpointermove = event => {
    if (event.pointerId !== drag?.id) return;
    const across = (event.clientX - drag.x) / 800, down = (event.clientY - drag.y) / 1644;
    const next = drag.scale + (Math.abs(across) >= Math.abs(down) ? across : down);
    // Snap when a printed dot is close to a whole number of device pixels.
    const ratio = win().devicePixelRatio, dots = next * 512 * ratio / 178;
    const nearest = Math.round(dots);
    setZoom(nearest > 0 && Math.abs(dots - nearest) <= .1
      ? Math.round(nearest * 178 * 800 / 512) / (800 * ratio) : next, false);
  };
  handle.onpointerup = handle.onpointercancel = handle.onlostpointercapture = event => {
    if (event.pointerId !== drag?.id) return;
    drag = null;
    rememberZoom();
  };
  handle.ondblclick = event => { event.preventDefault(); setZoom("fit", true); };
  handle.onkeydown = event => {
    const step = { ArrowRight: .1, ArrowUp: .1, ArrowLeft: -.1, ArrowDown: -.1 }[event.key];
    if (!step && event.key !== "Home") return;
    event.preventDefault();
    setZoom(event.key === "Home" ? "fit" : scale() + step, true);
  };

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
    if (needsFit) fitPrinter();
    const state = roll.status;
    status.textContent = `row ${state.row}, column ${state.column}` +
      (state.outOfPaper ? " — OUT OF PAPER (tear off the tape)" : "") +
      (state.textTruncated ? " — Text shortened. Save PNG for the full roll." : "") +
      (on ? "" : " — Power off");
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
  }
  function view() {
    holder.hidden = !real.checked;
    $("paper-holder").hidden = real.checked;
    fitPrinter();
    request();
  }
  function update() {
    paper.textContent = roll.getText() || "(no text)";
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
  // Keep the question modal, separate from the calculator's side panels.
  const question = $("paper-question").content.querySelector("dialog");
  tear.onclick = bitmap.onclick = () => {
    if (!(roll.paperRows || roll.hasPrinted)) return;
    dialog.ownerDocument.body.append(question);
    question.returnValue = "";
    question.showModal();
  };
  question.onclose = () => {
    if (question.returnValue === "ok") {
      roll.clear();
      reset = true;
      update();
    }
    $("face").focus({ preventScroll: true });
  };
  bitmap.onkeydown = event => {
    if (event.key !== "Enter" && event.key !== " ") return;
    event.preventDefault();
    bitmap.click();
  };
  $("save-paper").onclick = () => save(new Blob([roll.getText()], {type: "text/plain"}), "txt");
  $("paper-save").onclick = () => {
    plainPaper();
    bitmap.toBlob(blob => save(blob, "png"), "image/png");
  };
  host.onView((win, signal) => {
    // Fit can resize the observed elements. Do it in the next paint.
    const resize = new win.ResizeObserver(() => { needsFit = true; request(); });
    for (const item of [dialog, frame, $("scroller"), $("workspace")]) resize.observe(item);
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
