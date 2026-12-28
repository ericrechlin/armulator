// SPDX-License-Identifier: GPL-2.0-or-later
// The site around the calculators. The calculator itself is the Lite pages' own
// script and the model's own script, unchanged: this loads the chosen model,
// gives them the elements they expect, and puts their dialogs into side panels.
(async () => {
  "use strict";
  siteStarted();
  const root = document.body, view = () => root.ownerDocument.defaultView;
  const $ = id => root.ownerDocument.getElementById(id);

  // ------------------------------------------------------------ preferences

  const { read, write } = kept;   // lite/kept.js

  // One address for one saved calculator: the folder, never index.html.
  const rewrite = address => {
    // Chromium does not let a page opened from disk change its address.
    try { history.replaceState(history.state, "", address); } catch (error) { if (location.protocol !== "file:") throw error; }
  };
  if (location.pathname.endsWith("/index.html"))
    rewrite(location.pathname.slice(0, -10) + location.search + location.hash);

  // The model is in the address after the #, in small letters and digits: #35s, #10biiplus. An address that names
  // none has the model used last; one that names an unknown one, the 35s.
  const plain = name => name.replace(/\+$/, "plus").toLowerCase().replace(/[^a-z0-9]/g, "");
  const hashOf = model => `#${plain(model.short.replace(/^HP /, ""))}`;
  function asked() {
    let name = location.hash.slice(1);
    try { name = decodeURIComponent(name); } catch { /* as written */ }
    return SITE_MODELS.find(model => hashOf(model) === `#${plain(name)}`);
  }
  const listed = id => SITE_MODELS.find(model => model.id === id);
  const entry = asked() ?? (location.hash ? null : listed(read("armulator:model"))) ?? listed("35s") ?? SITE_MODELS[0];
  const id = entry.id;
  const nameHere = () => { if (location.hash !== hashOf(entry)) rewrite(hashOf(entry)); };
  write("armulator:model", id);
  nameHere();

  $("model").value = id;
  $("model-short").textContent = entry.short;
  // The name at the top left is that of the folder the page is in; at the top of a server there is none.
  const folder = location.pathname.replace(/[^/]*$/, "").split("/").filter(Boolean).pop() || "";
  let named = folder;
  try { named = decodeURIComponent(folder); } catch { /* shown as written */ }
  $("home").textContent = named;
  $("home").hidden = !named;
  // The parent site is outside the installed app. Leave the calculator open.
  if (matchMedia("(display-mode: standalone)").matches) $("home").target = "_blank";

  const theme = () => read("armulator:theme") ?? "auto";
  if (theme() !== "auto") document.documentElement.dataset.theme = theme();
  $("toolbar").hidden = read("armulator:hide-header") === "1";

  // English editions in the HP Calculator Literature catalog. Help remains
  // available if the model file could not be loaded.
  const manuals = {
    prime: [["HP Prime User Guide", 322], ["HP Prime Quick Start Guide", 313]],
    "39gii": [["HP 39gII User's Guide", 186], ["HP 39gII Quick Start Guide", 1959]],
    "35s": [["HP 35s User's Guide", 171], ["HP 35s Quick Start Guide", 1902]],
    "33s": [["HP 33s User's Guide", 159], ["HP 33s User's Manual", 164]],
    "300s": [["HP SmartCalc 300s User's Guide", 331]],
    "300splus": [["HP 300s+ User Guide", 131]],
    "30b": [["HP 20b/30b User's Guide", 130], ["HP 30b Quick Start Guide", 2007]],
    "20b": [["HP 20b/30b User's Guide", 130], ["HP 20b Financial Calculator Manual", 129], ["HP 20b Quick Start Guide", 121]],
    "17b": [["HP 17bII+ User's Guide", 105], ["HP 17bII+ Owner's Manual", 87], ["HP 17bII+ Quick Start Guide", 91]],
    "10bii": [["HP 10bII+ User's Guide", 20], ["HP 10bII+ Quick Start Guide", 19]],
  };
  const help = $("help-link"), menu = $("help-menu");
  const helpRoot = document.body;   // follows the calculator into and out of the floating window
  for (const [name, item] of manuals[id] || []) {
    const link = document.createElement("a");
    link.href = `https://literature.hpcalc.org/items/${item}`;
    link.target = "_blank";
    link.rel = "noopener";
    link.textContent = name;
    $("help-manuals").append(link);
  }
  function closeHelp() {
    menu.hidden = true;
    help.setAttribute("aria-expanded", "false");
    helpRoot.removeEventListener("pointerdown", outsideHelp);
    helpRoot.removeEventListener("keydown", escapeHelp, true);
  }
  function outsideHelp(event) {
    if (!help.contains(event.target) && !menu.contains(event.target)) closeHelp();
  }
  function escapeHelp(event) {
    if (event.key !== "Escape") return;
    event.preventDefault();
    event.stopPropagation();
    closeHelp();
    help.focus();
  }
  help.onclick = () => {
    if (!menu.hidden) return closeHelp();
    menu.style.setProperty("--help-top", `${help.getBoundingClientRect().bottom + 4}px`);
    menu.hidden = false;
    help.setAttribute("aria-expanded", "true");
    helpRoot.addEventListener("pointerdown", outsideHelp);
    helpRoot.addEventListener("keydown", escapeHelp, true);
  };
  menu.addEventListener("click", closeHelp);

  // The keyboard steps through the closed list one model at a time: that only picks the name. Enter, or
  // leaving the list, loads it. A choice made in the open list, or with the mouse, loads it at once.
  const list = $("model");
  let stepping = false;
  const change = () => { location.hash = hashOf(listed(list.value)); };
  // Another model in the address, chosen in the list, written there or by going back: the page starts anew with it.
  let leaving = false;
  addEventListener("hashchange", async () => {
    const next = location.hash ? asked() ?? listed("35s") ?? SITE_MODELS[0] : entry;
    list.value = next.id;
    showName();
    if (leaving) return;
    if (next === entry) { nameHere(); return; }
    leaving = true;
    // What was typed last is stored before the page goes.
    for (let i = 0; i < 40 && hooks()?.unsaved() && !hooks().saveBlocked(); i++)
      await new Promise(done => setTimeout(done, 100));
    // The last save can discover a change in another tab while we wait.
    if (hooks()?.saveBlocked() && !view().confirm("Changes in this tab could not be saved. Discard them and switch calculators? " +
        "Cancel to stay here and use Save State As in Settings.")) {
      list.value = id;
      showName();
      nameHere();
      leaving = false;
      return;
    }
    location.reload();
  });
  const showName = () => { $("model-short").textContent = listed(list.value).short; };
  list.addEventListener("keydown", event => {
    if (event.key === "Enter" && list.value !== id) { event.preventDefault(); change(); }
    else if (event.key === "Escape") { list.value = id; showName(); }
    step(event);
  });
  // A letter's change comes with the keypress, which may be a turn of its own.
  list.addEventListener("keypress", step);
  // The closed list changes within the key press. The mark goes right after it, not on keyup: where an
  // arrow key opens the list instead, the open list takes the keyup.
  function step(event) {
    stepping = !event.altKey && (/^(Arrow|Page)|^(Home|End)$/.test(event.key) || (event.key.length === 1 && event.key !== " "));
    setTimeout(() => { stepping = false; });
  }
  list.onchange = () => { showName(); if (!stepping) change(); };
  // Another window taking over is not leaving the list: the list keeps the focus then.
  list.addEventListener("blur", () => { if (root.ownerDocument.activeElement !== list && list.value !== id) change(); });

  // ------------------------------------------------------------ panels

  const panels = new Map();   // name -> { name, box, open() }
  // A file transfer or a hand-typed paste lasts until its own Close, even
  // when its panel is put away while the calculator moves between windows.
  const editors = new Set(), drafts = new Set();
  let panelArea = $("panels"), tabPanels;
  const shownPanels = () => [...panelArea.children].map(box => box.dataset.panel);
  let restoring = false;
  function rememberPanels() {
    if (!restoring && !tabPanels) write(`armulator:panels:${id}`, JSON.stringify(shownPanels()));
  }

  // The memory panels also have a model button or a refresh timer to turn off.
  function putAway(name) {
    const item = panels.get(name);
    if (name === "memory" || name === "program") item.close();
    item.hide();
  }

  function movePanels(win, signal) {
    if (win === window && !tabPanels) return;
    if (win !== window) tabPanels = shownPanels().filter(name => !editors.has(name));
    // Put the same controls away without closing a file transfer or clearing a draft.
    shownPanels().forEach(putAway);
    panelArea = $(win === window ? "panels" : "floating-panels");
    closeHelp();
    if (win === window) {
      // The last panels keep their place when space is short. Put work
      // typed by hand last, in the order it was edited.
      const other = [...editors].filter(name => !drafts.has(name));
      for (const name of [...tabPanels, ...other, ...drafts]) {
        if (name === "memory") $("memory-button").click();
        panels.get(name).show();
      }
      tabPanels = null;
      return;
    }
    win.matchMedia("(max-width: 719px)").addEventListener("change", event => {
      if (event.matches) shownPanels().slice(0, -1).forEach(putAway);
    }, { signal });
    win.addEventListener("keydown", event => {
      if (event.key !== "Escape" || !menu.hidden || root.querySelector("dialog[open]")) return;
      const close = panelArea.lastElementChild?.querySelector(".panel-title button");
      if (!close) return;
      event.preventDefault();
      event.stopPropagation();
      close.click();
    }, { capture: true, signal });
  }

  /** A side panel around `content`; opened and closed by show() and hide(). */
  function panel(name, title, content, { button, close, shown, changed } = {}) {
    const box = document.createElement("aside");
    box.dataset.panel = name;
    box.setAttribute("aria-label", title);
    const grip = document.createElement("div");
    grip.className = "grip";
    grip.tabIndex = 0;
    grip.setAttribute("role", "separator");
    grip.setAttribute("aria-orientation", "vertical");
    grip.setAttribute("aria-label", `Width of ${title}`);
    const bar = document.createElement("div");
    bar.className = "panel-title";
    const heading = document.createElement("h2"), shut = document.createElement("button");
    heading.textContent = title;
    shut.type = "button";
    shut.textContent = "Close";
    bar.append(heading, shut);
    const body = document.createElement("div");
    body.className = "panel-body";
    body.append(content);
    box.append(grip, bar, body);
    // Kept in the document while shut, so the scripts find what is in it.
    $("parked").append(box);
    const opened = () => box.parentElement === panelArea;

    const printer = name === "printer";
    const state = printer ? "aria-expanded" : "aria-pressed";
    const widthKey = `armulator:width:${name}`;
    // The printer has two sizes. Its corner can enlarge the panel, without
    // changing the width chosen with the divider. Fit restores that width.
    let printerWidth = 0, divider = printer ? Number(read(widthKey)) : 0;
    const viewport = () => box.ownerDocument.defaultView.innerWidth;
    const room = () => printer ? Math.max(360, viewport() * .3) : 260;
    function printerLimit(width) {
      // When opening, show() makes room for the new panel. Later resizing
      // keeps the panels beside it in place.
      const others = opened() ? [...panelArea.children].reduce((sum, other) =>
        sum + (other === box ? 0 : other.getBoundingClientRect().width), 0) : 0;
      return Math.max(256, Math.min(width, viewport() - room() - others));
    }
    function width() {
      if (!printer) return Number(read(widthKey)) || 19 * 16;
      const win = box.ownerDocument.defaultView;
      const rem = parseFloat(win.getComputedStyle(box.ownerDocument.documentElement).fontSize);
      const preferred = divider || Math.min(23 * rem, win.innerWidth * .45);
      return printerLimit(Math.max(preferred, printerWidth + 54));
    }
    if (printer) {
      content.setPrinterWidth = pixels => {
        printerWidth = pixels;
        if (opened()) box.style.width = `${width()}px`;
      };
      grip.ondblclick = () => resize(null);
    }
    function resize(to) {
      if (printer) divider = to === null ? 0 : Math.round(printerLimit(to));
      const size = printer ? divider : Math.round(Math.max(200, Math.min(to, viewport() * .6)));
      write(widthKey, String(size));
      box.style.width = `${printer ? width() : size}px`;
    }
    let drag = null;
    grip.onpointerdown = event => {
      if (event.button !== 0) return;
      event.preventDefault();
      grip.setPointerCapture(event.pointerId);
      drag = { x: event.clientX, width: box.getBoundingClientRect().width };
    };
    grip.onpointermove = event => { if (drag) resize(drag.width + drag.x - event.clientX); };
    grip.onlostpointercapture = () => { drag = null; };
    grip.onkeydown = event => {
      const step = { ArrowLeft: 16, ArrowRight: -16 }[event.key];
      if (step) { event.preventDefault(); resize(box.getBoundingClientRect().width + step); }
    };

    const made = {
      name, box,
      open: opened,
      show() {
        if (opened()) return;
        box.style.width = `${width()}px`;
        panelArea.append(box);
        // The oldest panels make room even when a new draft returns with the calculator.
        const wide = () => [...panelArea.children].reduce((sum, other) => sum + other.getBoundingClientRect().width, 0);
        if (view() !== window && viewport() <= 719) shownPanels().slice(0, -1).forEach(putAway);
        while (viewport() > 719 && panelArea.children.length > 1 && wide() > viewport() - room())
          putAway(panelArea.firstElementChild.dataset.panel);
        button?.setAttribute(state, "true");
        shown?.();
        changed?.();
        rememberPanels();
        // On a phone, scroll down to the printer only when asked to open it.
        if (!tabPanels && viewport() <= 719 && !(printer && restoring)) box.scrollIntoView({ block: "nearest" });
      },
      hide() {
        if (!opened()) return;
        $("parked").append(box);
        button?.setAttribute(state, "false");
        changed?.();
        rememberPanels();
      },
      close: () => (close ?? (() => made.hide()))(),
      toggle: () => opened() ? made.close() : made.show(),
    };
    shut.onclick = () => { made.close(); $("face").focus({ preventScroll: true }); };
    // Keys typed into a panel's fields are theirs, not the calculator's.
    box.addEventListener("keydown", event => {
      if (event.key === "Escape") { event.preventDefault(); event.stopPropagation(); shut.click(); return; }
      if (printer || event.target.matches("input, textarea, select") ||
          (event.target.matches("button, summary") && [" ", "Enter", "Tab"].includes(event.key)))
        event.stopPropagation();
    });
    // After a mouse click in a panel, typing goes to the calculator again.
    box.addEventListener("click", event => {
      if (event.detail && event.target.closest("button")) $("face").focus({ preventScroll: true });
    });
    panels.set(name, made);
    return made;
  }

  /**
   * The model's scripts open their dialogs with showModal(). In the site these are
   * panels: give the element what the scripts use of a dialog.
   */
  function asPanel(element, name, title, options) {
    const made = panel(name, title, element, { ...options, close: () => element.close() });
    const editor = ["load", "save", "paste"].includes(name);
    Object.defineProperty(element, "open", { get: () => made.open() || editors.has(name) });
    element.showModal = () => {
      if (editor) editors.add(name);
      made.show();
    };
    if (editor) element.addEventListener("input", event => {
      if (!event.target.matches("textarea, input[type=text]")) return;
      drafts.delete(name);
      if (event.target.value) drafts.add(name);
    });
    if (editor) options.button.addEventListener("click", event => {
      // Resume the existing work before the button can read the clipboard
      // or start a different transfer.
      if (!editors.has(name) || made.open()) return;
      event.stopImmediatePropagation();
      made.show();
    }, true);
    element.close = () => {
      if (!element.open) return;
      editors.delete(name);
      drafts.delete(name);
      made.hide();
      element.dispatchEvent(new Event("close"));
    };
    element.addEventListener("click", event => {
      if (!event.target.closest("form[method=dialog] button")) return;
      event.preventDefault();
      element.close();
    });
    return made;
  }

  // ------------------------------------------------------------ loading

  let engine = null, model = null, host = null;
  const hooks = () => globalThis[model?.hooksName ?? "lite"];

  function run(source) {
    const script = document.createElement("script");
    script.textContent = source;
    document.body.append(script);
  }
  const unpack = async text => new Response(new Blob([Uint8Array.from(atob(text), c => c.charCodeAt(0))])
    .stream().pipeThrough(new DecompressionStream("gzip"))).text();

  /** The model's own dialogs and fields, in the places this page has for them. */
  function insert(bundle) {
    document.title = `${bundle.title} — Modern Emulators`;
    $("face").setAttribute("aria-label", `${bundle.title} keypad. Ctrl+Shift+Left Arrow leaves the keypad.`);
    $("model-style").textContent = bundle.parts.STYLE;
    $("model-buttons").innerHTML = bundle.parts.BUTTONS;
    $("model-fields").innerHTML = bundle.parts.FIELDS;
    for (const button of $("model-fields").querySelectorAll("button"))   // sentence case
      button.textContent = button.textContent.replace(/(?<= )[A-Z](?=[a-z])/g, letter => letter.toLowerCase());
    $("stage").insertAdjacentHTML("beforeend", bundle.parts.STAGE);
    $("parked").insertAdjacentHTML("beforeend", bundle.parts.DIALOGS);
    $("about-model").innerHTML = `<h3></h3>${bundle.credits}<h3><a href="LICENSE" target="_blank" rel="noopener">Licenses</a></h3>` + bundle.notices
      .map((heading, i) => `<details data-notice data-stored="${i}.txt"><summary>${heading}</summary></details>`).join("");
    $("about-model").firstChild.textContent = entry.full;
    const payload = document.createElement("script");
    payload.id = "payload";
    payload.type = "application/json";
    payload.textContent = JSON.stringify(bundle.payload);
    document.body.append(payload);
    // notices.js looked for the sections before they were here.
    run($("about").nextElementSibling.textContent);

    // Dialogs become panels: a <div> that takes a dialog's place and name.
    for (const dialog of [...$("parked").querySelectorAll("dialog")]) {
      const div = document.createElement("div");
      for (const { name, value } of dialog.attributes) div.setAttribute(name, value);
      div.append(...dialog.childNodes);
      dialog.replaceWith(div);
    }
  }

  function setupPanels() {
    asPanel($("settings"), "settings", "Settings", { button: $("settings-link") });
    if ($("load-dialog")) {
      asPanel($("load-dialog"), "load", "Load files", { button: $("load-link") });
      // A file dropped on the calculator goes to the panel too, when it is open.
      const dialog = $("load-dialog");
      dialog.contains = node => Node.prototype.contains.call(dialog, node) || $("stage-area").contains(node);
    }
    if ($("save-dialog")) asPanel($("save-dialog"), "save", "Save files", { button: $("save-link") });
    if ($("paste-dialog")) asPanel($("paste-dialog"), "paste", "Paste", { button: $("paste") });
    if ($("print-dialog")) {
      $("printer").removeAttribute("aria-haspopup");
      const dialog = $("print-dialog");
      asPanel(dialog, "printer", "Printer", { button: $("printer"), shown: () => dialog.fitPrinter() });
    }
    panel("keys", "Keyboard labels", $("keys-panel"), { button: $("keys-button"), shown: listKeys, changed: syncMappings });
    $("mappings").checked = read("armulator:mappings") !== "0";
    $("mappings").onchange = () => { write("armulator:mappings", $("mappings").checked ? "1" : "0"); syncMappings(); };
    $("keys-button").onclick = () => panels.get("keys").toggle();
  }

  const KEY_NAMES = { ArrowUp: "↑", ArrowDown: "↓", ArrowLeft: "←", ArrowRight: "→", Escape: "Esc",
    Backquote: "`", PageUp: "Page Up", PageDown: "Page Down", " ": "Space" };
  const keyName = name => KEY_NAMES[name] ?? (/^[a-z]$/.test(name) ? name.toUpperCase() : name);

  /** The model's keyboard map as rows: the computer's keys, then pictures of the calculator's. */
  function listKeys() {
    const list = $("key-list"), face = $("face");
    const at = hooks()?.keys();
    if (!at?.length) { setTimeout(() => { if (panels.get("keys").open()) listKeys(); }, 200); return; }
    // The cursor pad is one button to the face: each arrow is its own side of it.
    const pad = at.filter(key => Object.hasOwn(PAD_SIDES, key.code));
    const area = key => {
      const side = PAD_SIDES[key.code];
      if (!side) return key;
      const x = Math.min(...pad.map(k => k.x)), y = Math.min(...pad.map(k => k.y));
      const w = Math.max(...pad.map(k => k.x + k.w)) - x, h = Math.max(...pad.map(k => k.y + k.h)) - y;
      if (side === "up") return { x, y, w, h: h / 3 };
      if (side === "down") return { x, y: y + h * 2 / 3, w, h: h / 3 };
      return { x: side === "left" ? x : x + w / 2, y: y + h / 3, w: w / 2, h: h / 3 };
    };
    const picture = code => {
      const found = at.find(other => other.code === code);
      if (!found) return null;
      const key = area(found), art = document.createElement("canvas");
      art.width = Math.round(key.w);
      art.height = Math.round(key.h);
      art.getContext("2d").drawImage(face, key.x, key.y, key.w, key.h, 0, 0, art.width, art.height);
      return art;
    };
    const rows = new Map();   // calculator keys pressed -> the computer keys that press them
    const add = (name, codes) => {
      const row = rows.get(codes.join()) ?? { codes, names: new Set() };
      row.names.add(keyName(name));
      rows.set(codes.join(), row);
    };
    for (const [name, code] of Object.entries(PC_CODES)) if (name !== "NumpadEnter") add(name, [code]);
    for (const [name, code] of Object.entries(PC_CHARS)) add(name, [code]);
    for (const [name, pair] of Object.entries(PC_PAIRS)) add(name, pair);
    for (const [name, pair] of Object.entries(PC_NAVIGATION)) add(name, pair);
    if (DELETE_IS_SHIFT_BACKSPACE) add("Delete", [SHIFT_KEY, BACKSPACE_KEY]);
    list.replaceChildren(...[...rows.values()].flatMap(({ codes, names }) => {
      const art = codes.map(picture);
      if (art.includes(null)) return [];
      const row = document.createElement("tr");
      row.insertCell().textContent = [...names].join("  ");
      row.insertCell().append(...art);
      return [row];
    }));
  }

  /** The names on the calculator's keys: only while the panel is open and its box is ticked. */
  function syncMappings() {
    if (!("running" in $("stage").dataset)) return;
    const wanted = panels.get("keys").open() && $("mappings").checked;
    if ($("labels").hidden === wanted) $("keyboard").click();
  }

  /** Stack and registers, and the 30b's program memory: the model shows and hides its own. */
  function memoryPanels() {
    const memory = $("memory-panel");
    if (!memory) return;
    const stackButton = $("memory-button"), programButton = $("program-button");
    let synced = false;
    const stack = panel("memory", "Stack and registers", memory,
      { close: () => $("memory-close").click() });
    const sync = () => {
      if (memory.hidden) stack.hide(); else stack.show();
    };
    new MutationObserver(sync).observe(memory, { attributes: true, attributeFilter: ["hidden"] });
    synced = true;
    stackButton.title = "Stack and registers";

    if (programButton && !programButton.hidden && synced) {
      // Its own panel here, so it can stand beside the stack.
      $("program-panel").prepend($("program-row"));
      let timer = 0, drawn = null;
      const draw = () => {
        const calc = host.calc(), chosen = $("program").value;
        if (!calc) return;
        const address = calc.core.core30b_memory(), length = calc.core.core30b_memory_len();
        const text = new TextDecoder().decode(new Uint8Array(calc.core.memory.buffer, address, length).slice());
        if (`${chosen} ${text}` === drawn) return;
        drawn = `${chosen} ${text}`;
        const steps = text.split("\n").map(line => line.split("\t"))
          .filter(([section, name]) => section === "program" && name === chosen);
        const made = document.createElement(steps.length ? "ol" : "p");
        if (!steps.length) made.textContent = `Program ${chosen} is empty.`;
        else made.append(...steps.map(step => Object.assign(document.createElement("li"), { textContent: step[2] ?? "" })));
        $("program-body").replaceChildren(made);
      };
      const program = panel("program", "Program memory", $("program-panel"), {
        button: programButton,
        shown() { $("program-row").hidden = false; drawn = null; draw(); timer = setInterval(draw, 250); },
        close() { clearInterval(timer); program.hide(); },
      });
      programButton.onclick = () => program.toggle();
    }
  }

  function restore() {
    let saved = [];
    try { saved = JSON.parse(read(`armulator:panels:${id}`) ?? "[]"); } catch { /* none */ }
    restoring = true;
    for (const name of saved) {
      if (name === "memory") { if ($("memory-panel").hidden) $("memory-button").click(); }
      else if (name === "program") $("program-button").click();
      else if (name !== "load" && name !== "save" && name !== "paste") panels.get(name)?.show();
    }
    setTimeout(() => { restoring = false; });
  }

  // ------------------------------------------------------------ dragging an enlarged calculator

  // Two fingers already move it, and pinch the page. One finger does from beside the calculator; on it,
  // the browser leaves a single finger to the page, so this moves it for one that lands between the keys.
  // A finger on a key is a key press, and one on a touch screen is the screen's.
  function between(finger) {
    if (!$("stage").contains(finger.target) || finger.target === $("face-resize") || (finger.target === $("lcd") && host?.calc()?.touch)) return false;
    const face = $("face"), bounds = face.getBoundingClientRect();
    const x = (finger.clientX - bounds.left) * face.width / bounds.width;
    const y = (finger.clientY - bounds.top) * face.height / bounds.height;
    return !hooks()?.keys()?.some(key => x >= key.x && y >= key.y && x < key.x + key.w && y < key.y + key.h);
  }
  let drag = null;   // where the finger that moves the calculator was last
  $("scroller").addEventListener("touchstart", event => {
    const [finger] = event.touches;
    drag = event.touches.length === 1 && between(finger) ? { x: finger.clientX, y: finger.clientY } : null;
  }, { passive: true });
  $("scroller").addEventListener("touchmove", event => {
    // While the page is zoomed, the browser does all the moving.
    if (!drag || event.touches.length !== 1 || (view().visualViewport?.scale ?? 1) > 1.01) return;
    const { clientX: x, clientY: y } = event.touches[0];
    $("scroller").scrollBy(drag.x - x, drag.y - y);
    drag = { x, y };
  }, { passive: true });
  for (const type of ["touchend", "touchcancel"])
    $("scroller").addEventListener(type, () => { drag = null; }, { passive: true });

  // ------------------------------------------------------------ landscape

  let turn = () => {};

  /** Rotate: each face of a model has one in landscape beside it, which the Lite pages do not have. */
  function landscape(model) {
    const own = Object.getOwnPropertyDescriptor(model, "face"), setup = model.setup;
    const upright = () => own.get ? own.get.call(model) : own.value, key = `armulator:orientation:${id}`;
    let turned = read(key) === "landscape";
    const show = () => {
      $("stage").dataset.orientation = turned ? "landscape" : "portrait";
      $("rotate").setAttribute("aria-pressed", String(turned));
    };
    Object.defineProperty(model, "face", { get: () => turned ? `${upright()}-wide` : upright() });
    model.setup = tools => {
      turn = () => {
        turned = !turned;
        write(key, turned ? "landscape" : "portrait");
        show();
        tools.reloadFace();
      };
      $("rotate").onclick = () => {
        if (stretch() !== 1) { reshape(1); keepSize(); }   // turned, it has its own shape again
        turn();
      };
      $("rotate").hidden = false;
      return setup?.call(model, tools);
    };
    show();
  }

  // ------------------------------------------------------------ zoom, theme, header

  const design = () => [engine._pf_design_width(), engine._pf_design_height()];
  const scaleShown = () => parseFloat($("stage").style.width) / design()[0];
  // How many times as tall as its own shape the calculator is for its width, after a drag of its corner with Ctrl.
  const stretch = () => Number($("stage").dataset.stretch) || 1;
  const reshape = times => {
    if (times === 1) delete $("stage").dataset.stretch;
    else $("stage").dataset.stretch = times;
  };

  function zoom() {
    const chosen = $("zoom").value, area = $("stage-area"), scale = Number(chosen);
    if (!engine?._pf_design_width()) return;
    const [width, height] = design();
    $("zoom").title = `1× is ${width} × ${height} CSS pixels for this face. Fit follows the window.`;
    if (!scale) area.style.width = area.style.height = "";
    else {
      const inset = Math.min(view().innerWidth, view().innerHeight) * .007;
      // Give up the margin before asking for a scrollbar. The corner stays
      // inside this area, so only the face itself can make the page scroll.
      const side = size => `clamp(${size}px, 100%, ${size + 2 * inset}px)`;
      area.style.width = side(width * scale);
      area.style.height = side(height * stretch() * scale);
    }
    const now = scale || scaleShown();
    $("face-resize").setAttribute("aria-valuenow", now.toFixed(2));
    $("face-resize").setAttribute("aria-valuetext", scale ? $("zoom").selectedOptions[0].textContent :
      `fit to window (${+now.toFixed(3)}×)`);
    keepOffTheKeys();
  }
  /** The largest square from the outer end of the corner that reaches no key; the browser may round it up by a pixel. */
  function keepOffTheKeys() {
    const face = $("face"), at = face.getBoundingClientRect(), corner = $("face-resize").getBoundingClientRect();
    const across = at.width / face.width, down = at.height / face.height;
    const room = Math.min(...(hooks()?.keys() ?? []).map(key => Math.max(
      corner.right - at.left - (key.x + key.w) * across, corner.bottom - at.top - (key.y + key.h) * down)));
    if (room < Infinity) $("face-resize").style.setProperty("--room", `${Math.max(0, Math.floor(room - 1))}px`);
  }
  // The calculator's script keeps the choice, and does Fit and Fit (Smart) itself.
  $("zoom").onchange = () => {
    if (!("dragged" in $("zoom").selectedOptions[0].dataset)) $("zoom").querySelector("[data-dragged]")?.remove();
    if (stretch() !== 1) { reshape(1); keepSize(); }
    zoom();
    if (root.ownerDocument.activeElement !== $("face-resize")) $("face").focus();
  };
  // Another face (Rotate, Compact) has another design size.
  new MutationObserver(zoom).observe($("stage"), { attributes: true, attributeFilter: ["data-orientation", "style", "data-ready"] });
  let stopResizing;

  /** Choose this scale. One that the list does not have gets a line there, between its neighbors. */
  function chooseScale(scale) {
    const list = $("zoom");
    list.querySelector("[data-dragged]")?.remove();
    const sizes = [...list.options].filter(option => Number(option.value));
    let option = sizes.find(size => Math.abs(size.value / scale - 1) <= .005);
    if (!option) {
      const value = String(Math.round(scale * 1000) / 1000);
      option = new Option(value + "×", value);
      option.dataset.dragged = "";
      list.insertBefore(option, sizes.find(size => size.value > scale) ?? null);
    }
    option.selected = true;
  }

  // The size is kept where the calculator's script keeps it, which reads it at the start.
  let sizeKey = null;
  function keepSize() {
    write(sizeKey, $("zoom").value);
    write(`${sizeKey}-stretch`, String(stretch()));
  }
  function restoreSize(namespace) {
    sizeKey = `${namespace}:${location.pathname}:zoom`;
    const scale = Number(read(sizeKey)), shape = Number(read(`${sizeKey}-stretch`));
    if (!(scale > 0 && scale <= MOST)) return;
    chooseScale(scale);
    if (shape > 0 && shape < 100) reshape(shape);
  }

  // The corner: drag it to resize the calculator, in its own shape; with Ctrl, to any shape. A double click, or
  // Home, fits it to the window, and the arrow keys resize it in steps, while the corner has the focus.
  const LEAST = .1, MOST = 6, SMALLEST = 64, LARGEST = 8190;   // times its size; a side, in pixels of the screen, as the face is drawn (64 to 8192)
  const within = (value, least, most) => Math.max(least, Math.min(most, value));
  function resize(scale, shape = 1) {
    const [width, height] = design(), sides = [width, height * shape].map(side => side * (view().devicePixelRatio || 1));
    reshape(shape);
    chooseScale(within(scale, Math.max(LEAST, SMALLEST / Math.min(...sides)), Math.min(MOST, LARGEST / Math.max(...sides))));
    zoom();
    // A short drag can change only the margin, without resizing the surrounding area.
    host.layout();
  }
  function resizeFreely(width, height) {
    let [across, down] = design();
    if (width !== height && width > height !== across > down) { turn(); [across, down] = design(); }
    const ratio = view().devicePixelRatio || 1;
    const scale = within(width / across, LEAST, Math.min(MOST, LARGEST / ratio / across));
    resize(scale, within(height, SMALLEST / ratio, LARGEST / ratio) / (down * scale));
  }
  {
    const corner = $("face-resize");
    let held = null;
    /** However a drag ends, the calculator keeps the size it has been shown at. */
    function release() {
      if (!held) return;
      const { id, moved } = held;
      held = null;
      if (moved) keepSize();
      if (corner.hasPointerCapture(id)) corner.releasePointerCapture(id);
    }
    corner.addEventListener("pointerdown", event => {
      if (event.button !== 0 || held && !event.isPrimary) return;   // a second finger changes nothing
      release();
      const { width, height } = $("stage").getBoundingClientRect();
      held = { id: event.pointerId, x: event.clientX, y: event.clientY, width, height, moved: false };
      corner.setPointerCapture(event.pointerId);
      event.preventDefault();
    });
    corner.addEventListener("pointermove", event => {
      if (event.pointerId !== held?.id) return;
      const x = event.clientX - held.x, y = event.clientY - held.y;
      if (!held.moved && !x && !y) return;
      held.moved = true;
      if (event.ctrlKey) { resizeFreely(held.width + x, held.height + y); return; }
      // The side that the pointer moved further leads.
      const [width, height] = design(), byWidth = x / width, byHeight = y / height;
      resize(held.width / width + (Math.abs(byWidth) >= Math.abs(byHeight) ? byWidth : byHeight));
    });
    for (const type of ["pointerup", "pointercancel", "lostpointercapture"]) corner.addEventListener(type, event => {
      if (event.pointerId === held?.id) release();
    });
    // The browser does not always tell that the button was let go, as outside the window: a move without it, wherever
    // the pointer is now, comes too late to resize. A finger or a pen counts as a button.
    root.addEventListener("pointermove", event => {
      if (event.pointerId === held?.id && !(event.buttons & 1)) release();
    }, true);
    stopResizing = release;
    root.addEventListener("keydown", event => {      // before the calculator, for which Esc is a key
      if (event.key !== "Escape" || !held) return;
      event.preventDefault();
      event.stopImmediatePropagation();
      release();
    }, true);
    const fit = () => {
      release();
      $("zoom").value = model?.zoom ?? "fit";
      $("zoom").dispatchEvent(new Event("change"));
    };
    corner.addEventListener("dblclick", event => { event.preventDefault(); fit(); });
    corner.addEventListener("keydown", event => {
      const step = { ArrowRight: .05, ArrowUp: .05, ArrowLeft: -.05, ArrowDown: -.05 }[event.key];
      if (step === undefined && event.key !== "Home") return;
      event.preventDefault();
      event.stopPropagation();   // no key of the calculator
      if (event.key === "Home") { fit(); return; }
      release();
      resize((Number($("zoom").value) || scaleShown()) + step);
      keepSize();
    });
  }

  /** The calculator's script keeps theme and header per model; the site has one of each. */
  function sharePreferences(namespace) {
    const own = `${namespace}:${location.pathname}`;
    write(`${own}:theme`, theme());
    write(`${own}:hide-header`, read("armulator:hide-header") ?? "0");
    // On the body: after the script's own handler on the button, and at once, so that
    // a reload straight after the click loses nothing.
    root.addEventListener("click", event => {
      const button = event.target.closest("#theme, #collapse-header, #expand-header");
      if (!button) return;
      if (button.id === "theme") write("armulator:theme", document.documentElement.dataset.theme ?? "auto");
      else write("armulator:hide-header", $("toolbar").hidden ? "1" : "0");
    });
  }

  // ------------------------------------------------------------ reset, messages

  // Only these can be reset with their memory kept; the others can only start from empty memory.
  const SOFT_RESET = ["prime", "39gii", "35s", "33s", "10bii", "17b", "300s", "300splus"];

  function setupReset() {
    const soft = SOFT_RESET.includes(id);
    $("restart").hidden = !soft;
    $("reset-note").textContent = id === "39gii"
      ? "Reset stops a running program. If that fails, you can lose programs and variables. Factory reset starts the calculator again with cleared memory."
      : soft
      ? "Reset keeps what the calculator has stored. Factory reset starts it again with cleared memory."
      : "Factory reset starts the calculator again with cleared memory. Save the state first, in Settings, if you want to keep it.";
    $("reset-button").onclick = () => $("resetdlg").showModal();
    for (const button of [$("restart"), $("reset")]) button.addEventListener("click", () => $("resetdlg").close());
    // The calculator's messages name the Lite pages' buttons, also in the Prime's dialogs for files.
    for (const line of ["status", "status-live", "load-refused", "save-status"].map($).filter(Boolean)) new MutationObserver(() => {
      const text = line.textContent, here = text
        .replace("Reset calculator in Settings", "Reset in the toolbar")
        .replace("New Calculator in Settings", "Factory reset, under Reset in the toolbar")
        .replace("Save State As", "Save state as");
      if (here !== text) line.textContent = here;
    }).observe(line, { childList: true });
  }

  // ------------------------------------------------------------ speed

  let last = null;
  function speed() {
    const calc = host?.calc(), line = $("mips");
    if (!calc?.alive || !$("settings").open) { last = null; return; }
    const now = performance.now();
    const ex = calc.machine?.ex, core = calc.core;
    let sample = null;
    // The Prime and 39gII cores count the instructions they run; the others keep time only.
    if (ex?.prime_instructions) sample = { now, done: Number(ex.prime_instructions() - ex.prime_idle_steps()) };
    else if (core?.core39_executed) sample = { now, done: Number(core.core39_executed()) };
    else if (model.timing) {
      if (calc !== last?.calc) last = null;
      sample = { now, calc, ...model.timing(calc) };
    }
    else if (id === "17b") {
      // The shared processor exports core35s_time, but there is no 35s
      // machine here. Count the cycles the 17bII+ runs between samples.
      if (calc.measuredCycles === undefined) {
        const run = calc.run.bind(calc);
        calc.measuredCycles = 0;
        calc.run = cycles => { run(cycles); calc.measuredCycles += cycles; };
        last = null;
      }
      sample = { now, time: calc.measuredCycles / calc.clock, clock: calc.clock };
    }
    else {
      const time = Object.keys(core ?? {}).find(name => /^core\w+_time$/.test(name));
      if (time) sample = { now, time: core[time](), clock: core[time.replace("_time", "_clock")]?.() };
    }
    if (sample && last) {
      const seconds = (sample.now - last.now) / 1000;
      if ("done" in sample) {   // the 39gII's counter is 32 bits wide and wraps
        const ran = sample.done - last.done + (sample.done < last.done ? 2 ** 32 : 0);
        line.textContent = `Emulated speed: ${(ran / seconds / 1e6).toFixed(1)} MIPS`;
      }
      else line.textContent = `Emulated speed: ${((sample.time - last.time) / seconds).toFixed(2)}× real time` +
        (sample.clock ? `, processor at ${(sample.clock / 1e6).toFixed(1)} MHz` : "");
    }
    last = sample;
  }

  // ------------------------------------------------------------ start

  /** What failed, a button to try again, the model list and the theme: the rest of the toolbar has nothing to work on. */
  function failed(message) {
    $("status").textContent = "";
    loadingFailed(message);
    $("toolbar").hidden = false;   // the model list is in it
    $("expand-header").hidden = true;
    for (const control of $("toolbar").querySelectorAll("button, select"))
      if (!["model", "theme", "help-link", "about-link"].includes(control.id)) control.disabled = true;
    $("about-link").onclick = () => $("about").showModal();
    // The calculator's script may not be there to do it, so this button works here too.
    const order = ["auto", "light", "dark"], button = $("theme");
    button.onclick = () => {
      const next = order[(order.indexOf(document.documentElement.dataset.theme ?? "auto") + 1) % order.length];
      if (next === "auto") delete document.documentElement.dataset.theme;
      else document.documentElement.dataset.theme = next;
      button.title = `Theme: ${next[0].toUpperCase()}${next.slice(1)}`;
      button.setAttribute("aria-label", button.title);
      write("armulator:theme", next);
    };
  }

  try {
    let bundle;
    // A connection can stop without an end: after 20 seconds with nothing new it is given up.
    const given = new AbortController();
    let timer;
    const wait = () => {
      clearTimeout(timer);
      timer = setTimeout(() => given.abort(new Error("the download has stopped")), 20000);
    };
    try {
      wait();
      const response = await fetch(entry.file, { signal: given.signal });
      if (!response.ok) throw new Error(`the server answered ${response.status}`);
      const parts = [], reader = response.body.getReader();
      for (let here = 0; ;) {
        const { done, value } = await reader.read();
        if (done) break;
        wait();
        parts.push(value);
        loadingProgress(here += value.length, entry.size);
      }
      bundle = JSON.parse(await new Blob(parts).text());
    } catch (error) {
      if (location.protocol === "file:")
        throw new Error("this page was opened from disk, and the browser does not let it read the calculators' files. " +
          "Run python3 -m http.server in the folder with index.html, then open http://localhost:8000.");
      throw new Error(`its file, ${entry.file}, could not be loaded (${error.message})`);
    } finally {
      clearTimeout(timer);
    }
    insert(bundle);
    sharePreferences(bundle.namespace);
    restoreSize(bundle.namespace);
    setupPanels();

    for (const name of ["engine", "page"]) run(await unpack(bundle.payload.files[`scripts/${name}.js`]));
    // Keep hold of the model and the face renderer as the calculator's script makes them.
    const create = globalThis.createModel, renderer = globalThis.FaceEngine;
    globalThis.FaceEngine = async options => engine = await renderer(options);
    globalThis.createModel = given => {
      host = given;
      const target = $("home").target;
      host.onView((win, signal) => {
        $("home").target = win === window ? target : "_blank";
        movePanels(win, signal);
        win.addEventListener("resize", zoom, { signal });
        win.addEventListener("blur", stopResizing, { signal });
        zoom();
      });
      model = create(given);
      landscape(model);
      return model;
    };
    run(await unpack(bundle.payload.files["scripts/app.js"]));

    $("settings-link").onclick = () => panels.get("settings").toggle();
    setupReset();
    new MutationObserver((_, watch) => {
      if (!("running" in $("stage").dataset)) return;
      watch.disconnect();
      memoryPanels();
      restore();
      syncMappings();
      zoom();
      setInterval(speed, 1000);
    }).observe($("stage"), { attributes: true, attributeFilter: ["data-running"] });
  } catch (error) {
    console.error(error);
    failed(`The ${entry.short} could not start: ${error.message}`);
  }
})();
