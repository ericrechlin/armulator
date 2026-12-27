// SPDX-License-Identifier: GPL-2.0-or-later
// Files in and out of the running calculator: the Load and Save dialogs, drag
// and drop, and the sessions on the USB cable (web/link.js). The page hands in
// what it owns through `host`; nothing here runs unless someone loads or saves.

function setupTransfer(host) {
  const { $ } = host;
  const body = document.body;
  const DRIVE_EXTENSION = { 3: "hplist", 4: "hpmat", 5: "hpnote", 6: "hpprgm" };
  const sleep = (ms) => new Promise((resume) => setTimeout(resume, ms));
  const sizeText = (n) => (n < 1024 ? `${n} bytes` : `${(n / 1024).toFixed(n < 10240 ? 1 : 0)} KB`);
  const MAX_FILE = 32 << 20;

  /** The session on the cable, while there is one: `cancel(reason)` ends it; `dialog` is the one it was started for. */
  let busy = null;
  /** End what a closed dialog had started. Its close event can come late, when the other dialog already has a session. */
  const stopFor = (dialog) => { if (busy?.dialog === dialog) busy.cancel("Stopped."); };
  const buttons = () => body.querySelectorAll("[data-needs-idle]");
  const refreshButtons = () => { for (const button of buttons()) button.disabled = !!busy; };

  const el = (tag, props = {}, ...children) => {
    const node = Object.assign(document.createElement(tag), props);
    node.append(...children);
    return node;
  };
  const say = (node, text) => { node.textContent = text; };

  /**
   * Run `work(link)` on the cable. The calculator is woken first if it is off.
   * Whatever happens the cable is unplugged afterwards, so a calculator that
   * nobody transfers to is not touched at all. Never waits for ever: the link
   * has its own time limits (the calculator's clock), and this has one of the
   * computer's clock for a page that is not drawn.
   */
  async function session(work, { write = false, progress = () => {}, dialog = null } = {}) {
    const calc = host.calc();
    if (busy) throw new Error("Another transfer is still running.");
    if (!calc?.alive) throw new Error("The calculator is not running. Use Reset calculator in Settings.");
    if (host.starting()) throw new Error("The calculator is still starting. Try again in a moment.");
    if (write && host.readOnly()) throw new Error(host.readOnly());
    const link = new Link(calc);
    let reason = null;
    const entry = { dialog, cancel(why) { reason = why; link.close(why); } };
    busy = entry;
    refreshButtons();
    const limit = setTimeout(() => entry.cancel("The transfer took too long and was stopped."), 240000);
    try {
      if (host.isOff()) {
        progress("Waking the calculator…");
        await host.wake();
        if (reason) throw new Error(reason);  // stopped while it woke
      }
      progress("Connecting…");
      await link.open();
      return await work(link);
    } catch (error) {
      throw reason ? new Error(reason) : error;
    } finally {
      clearTimeout(limit);
      link.close();
      busy = null;
      refreshButtons();
      if (write) host.changed();
    }
  }

  function friendly(error) {
    const text = error?.message || String(error);
    if (/did not answer|does not take|stayed silent|ended early|out of order/.test(text)) {
      return `${text} The calculator may be busy: a program that is running, or a menu that wants an answer. ` +
        "Press On to stop a program, close the menu, and try again.";
    }
    return text;
  }

  // ------------------------------------------------------------ reading files on the computer

  async function readOne(file, path) {
    if (file.size > MAX_FILE) throw new Error(`${path || file.name}: larger than ${sizeText(MAX_FILE)}, not read.`);
    return { path: path || file.webkitRelativePath || file.name, data: new Uint8Array(await file.arrayBuffer()) };
  }

  /** The files of a drop, folders included. Returns `{ files, problems }`. */
  async function readDrop(transfer) {
    const files = [];
    const problems = [];
    const walk = async (entry, prefix) => {
      if (entry.isFile) {
        const file = await new Promise((done, fail) => entry.file(done, fail));
        try { files.push(await readOne(file, prefix + entry.name)); } catch (error) { problems.push(error.message); }
      } else if (entry.isDirectory) {
        const reader = entry.createReader();
        for (;;) {
          const batch = await new Promise((done, fail) => reader.readEntries(done, fail));
          if (!batch.length) break;
          for (const child of batch) await walk(child, `${prefix}${entry.name}/`);
        }
      }
    };
    const walkHandle = async (handle, prefix) => {
      if (handle.kind === "file") {
        try { files.push(await readOne(await handle.getFile(), prefix + handle.name)); } catch (error) { problems.push(error.message); }
      } else {
        for await (const child of handle.values()) await walkHandle(child, `${prefix}${handle.name}/`);
      }
    };
    // Plain files are read as files, and folders through their handle where the browser
    // gives one: Chromium refuses to read through a folder entry when the page itself was
    // opened from a file.
    for (const { entry, file, handle } of transfer.dropped) {
      try {
        const folder = entry?.isDirectory ? await handle : null;
        if (folder) await walkHandle(folder, "");
        else if (entry?.isDirectory) await walk(entry, "");
        else if (file) files.push(await readOne(file));
      } catch (error) {
        problems.push(entry?.isDirectory
          ? `${entry.name}: this browser does not let the page read a dropped folder. Use "Choose a folder…" instead.`
          : error.message);
      }
    }
    return { files, problems };
  }

  async function readChosen(list) {
    const files = [];
    const problems = [];
    for (const file of list) {
      try { files.push(await readOne(file)); } catch (error) { problems.push(error.message); }
    }
    return { files, problems };
  }

  // ------------------------------------------------------------ load dialog

  const dialog = $("load-dialog");
  const rows = $("load-rows");
  const loadStatus = $("load-status");
  const loadResult = $("load-result");
  const sendButton = $("load-send");
  let model = null; // { items, existing, skipped, problems }
  let closed = 0;   // how often the dialog was closed: closing it stops what was being prepared for it

  const sameName = (a, b) => a.type === b.type && a.name.toLowerCase() === b.name.toLowerCase();
  const sameFile = (a, b) => sameName(a, b) && a.data.length === b.data.length &&
    a.data.every((byte, i) => byte === b.data[i]);

  /** What is in the way of each item: the same thing already there, a program that exports a name another has. */
  function analyse() {
    const { items, existing } = model;
    const exporting = []; // programs that will be on the calculator: { owner, names }
    const staying = existing.filter((f) => !items.some((i) => i.include && sameName(i, f)));
    for (const f of staying) {
      if (f.type === TYPES.program || f.type === TYPES.appProgram) exporting.push({ owner: f.name, names: exportedNames(decodeText(f.data)) });
    }
    for (const item of items) {
      item.clash = null;
      item.replaces = existing.find((f) => sameName(item, f)) ?? null;
      if (!item.include || !item.exports?.length) continue;
      const other = exporting.find((o) => o.names.some((n) => item.exports.includes(n)));
      if (other) item.clash = `${other.owner} already exports ${other.names.find((n) => item.exports.includes(n))}`;
      else exporting.push({ owner: item.name, names: item.exports });
    }
  }

  function needsReview() {
    return model.items.some((i) => i.unclear || i.replaces || i.clash || i.warnings.length || i.notes.length) ||
      model.skipped.length > 0 || model.problems.length > 0;
  }

  function renderRows() {
    analyse();
    rows.replaceChildren();
    model.items.forEach((item, index) => {
      const id = `load-${index}`;
      const include = el("input", { type: "checkbox", id: `${id}-include`, checked: item.include });
      include.onchange = () => { item.include = include.checked; renderRows(); };
      const name = el("input", { type: "text", id: `${id}-name`, value: item.name, size: 14, spellcheck: false, autocomplete: "off" });
      name.setAttribute("aria-label", `Name of ${item.source} on the calculator`);
      name.onchange = () => {
        const wanted = name.value.trim();
        item.name = validName(wanted) ? wanted : cleanName(wanted || "Program");
        item.unclear = false;
        item.renamed = true;
        renderRows();
      };
      const lines = [];
      if (item.replaces) lines.push(`${item.kind[0].toUpperCase()}${item.kind.slice(1)} ${item.name} is already on the calculator; sending replaces it.`);
      if (item.clash) lines.push(`${item.clash}. Two programs exporting the same name are both kept; which one runs when the name is called is up to the calculator.`);
      lines.push(...item.warnings, ...item.notes);
      const label = el("label", { htmlFor: `${id}-include` }, `${item.kind}, ${sizeText(item.data.length)}`);
      const row = el("li", { className: "load-row" },
        el("div", { className: "load-main" }, include, label, name),
        el("div", { className: "load-source" }, `from ${item.source}`));
      for (const line of lines) row.append(el("div", { className: "load-note" }, line));
      rows.append(row);
    });
    const count = model.items.filter((i) => i.include).length;
    sendButton.disabled = !!busy || !count;
    sendButton.textContent = count === 1 ? "Send 1 file" : `Send ${count} files`;
    const notes = [...model.skipped, ...model.problems];
    $("load-skipped").replaceChildren(...notes.map((text) => el("li", {}, text)));
    $("load-skipped-title").hidden = !notes.length;
  }

  function showLoad(state) {
    dialog.dataset.state = state;
    $("load-review").hidden = state !== "review";
    loadResult.hidden = state !== "done";
    $("load-choose").hidden = state === "busy" || state === "review";
  }

  /** While files are being read or sent, more cannot be taken: say so, and leave things as they are. */
  const working = () => !!busy || (dialog.open && dialog.dataset.state === "busy");
  const refused = $("load-refused");

  async function prepare(read) {
    if (working()) {
      const text = "Still working on the files before. Nothing was taken from this drop; drop it again when this is done.";
      if (dialog.open) { say(refused, text); refused.hidden = false; }
      else host.notice("A transfer is already running; nothing was loaded.", true);
      return;
    }
    if (!dialog.open) loadClosed();   // its close event may still be on the way
    // Files that arrive while a list waits to be sent join it.
    const joining = dialog.open && dialog.dataset.state === "review" ? model : null;
    refused.hidden = true;
    host.releaseAll();
    if (host.readOnly()) {
      loadResult.replaceChildren(el("p", {}, host.readOnly()));
      showLoad("done");
      if (!dialog.open) dialog.showModal();
      return;
    }
    say(loadStatus, "Reading the files…");
    loadResult.replaceChildren();
    showLoad("busy");
    if (!dialog.open) dialog.showModal();
    const round = closed;
    try {
      const { files, problems } = await read();
      const opened = await expand(files);
      if (round !== closed) return;  // the dialog was closed while the files were read: nothing is sent
      // The new files replace those of the same path in a waiting list; the rest stays.
      const all = new Map([...(joining?.files ?? []), ...opened.files].map((f) => [f.path, f]));
      const { items, skipped } = plan([...all.values()]);
      model = { files: [...all.values()], items, skipped,
        problems: [...(joining?.problems ?? []), ...problems, ...opened.problems], existing: [] };
      for (const item of items) item.include = true;
      if (!items.length) {
        say(loadStatus, "");
        showLoad("done");
        loadResult.append(el("p", {}, "There is nothing here the calculator takes."), el("ul", {}, ...[...skipped, ...model.problems].map((t) => el("li", {}, t))),
          el("p", {}, "It takes programs (.hpprgm, or text as .txt or .ppl), notes (.hpnote), apps (.hpapp, .hpappprgm, .hpappnote, or a .hpappdir folder), lists (.hplist), matrices (.hpmatrix), and ZIP archives of those."));
        return;
      }
      say(loadStatus, "Looking at what is on the calculator…");
      const existing = await session((link) => link.backup(), { dialog, progress: (t) => say(loadStatus, t) });
      if (round !== closed) return;
      model.existing = existing;
      model.version = host.driveVersion();
      // Items that would clash start unticked: they are known not to be stored.
      analyse();
      for (const item of items) item.include = !item.replaces && !item.python && !item.docs;
      // A backup can advance the disk version even when the file the user
      // agreed to replace is unchanged. The approval is for that pair of files.
      for (const item of items) {
        const before = joining?.items.find((i) => i.type === item.type && i.source === item.source);
        if (!before) continue;
        if (before.renamed) Object.assign(item, { name: before.name, renamed: true, unclear: false });
        const target = existing.find(f => sameName(item, f));
        item.include = before.include && (!target || !!before.replaces &&
          sameFile(before.replaces, target) && sameFile(before, item));
      }
      renderRows();
      if (needsReview()) {
        say(loadStatus, "");
        showLoad("review");
        sendButton.focus();
      } else {
        await send();
      }
    } catch (error) {
      if (round !== closed) return;
      say(loadStatus, "");
      if (joining) {  // the list that was waiting is not lost
        model = joining;
        renderRows();
        showLoad("review");
        say(refused, friendly(error));
        refused.hidden = false;
        return;
      }
      showLoad("done");
      loadResult.replaceChildren(el("p", { className: "load-bad" }, friendly(error)));
    }
  }

  async function send() {
    if (!model || busy) return;
    const round = closed;
    refused.hidden = true;
    const todo = model.items.filter((i) => i.include);
    showLoad("busy");
    say(loadStatus, "Sending…");
    const results = [];
    try {
      // In the site's side panel the calculator can still change while a list waits for Send.
      if (model.version !== host.driveVersion()) {
        const existing = await session(link => link.backup(), { dialog });
        if (round !== closed) return;
        model.existing = existing;
        model.version = host.driveVersion();
        for (const item of todo) if (existing.some(f => sameName(item, f))) item.include = false;
        renderRows();
        say(loadStatus, "The files on the calculator changed. Check the list before sending.");
        showLoad("review");
        return;
      }
      const apps = todo.filter((i) => i.type === TYPES.app);
      const others = todo.filter((i) => i.type !== TYPES.app);
      const state = new Map();
      const after = await session(async (link) => {
        let done = 0;
        // An app is written to the calculator's drive after its message is in; a big one takes seconds and the
        // calculator does not answer the cable meanwhile (a file sent then can crash it). So each app is waited
        // for until all of its files are on the drive, and only then the next file goes.
        for (const item of todo) {
          say(loadStatus, `Sending ${item.name} (${++done} of ${todo.length})…`);
          await link.sendFile({ type: item.type, name: item.name, data: item.data });
          if (item.type !== TYPES.app) {
            // A program, note or list is on the drive a moment after the message; wait until its file stops changing.
            const file = `${item.name}.${DRIVE_EXTENSION[item.type] || "?"}`.toLowerCase();
            const started = performance.now();
            let last = null, still = 0;
            while (performance.now() - started < 30000) {
              const have = driveFiles(host.drive()).get(file);
              const signature = have ? `${have.length}` : "none";
              still = signature === last ? still + 1 : 0;
              last = signature;
              if (have && still >= 3) break;
              await sleep(300);
            }
            state.set(item, { file: last === "none" ? null : last });
            continue;
          }
          const want = appExpectation(item);
          const prefix = `c\\data\\${item.name.toLowerCase()}.hpappdir\\`;
          const started = performance.now();
          let last = "", still = 0, missing = [];
          while (performance.now() - started < 120000) {
            const sizes = driveSizes(host.drive());
            missing = [...want].filter(([file, size]) => {
              const have = sizes.get(prefix + file.toLowerCase());
              return have === undefined || (size !== null && have !== size);
            }).map(([file]) => file);
            const signature = [...sizes].filter(([p]) => p.startsWith(prefix)).map(([p, s]) => `${p}:${s}`).join();
            still = signature === last ? still + 1 : 0;
            last = signature;
            if (!missing.length && still >= 3) break;
            say(loadStatus, `Waiting for the calculator to store ${item.name}${missing.length ? ` (${want.size - missing.length} of ${want.size} files)` : ""}…`);
            await sleep(500);
          }
          state.set(item, { missing, folder: [...driveSizes(host.drive()).keys()].some((p) => p.startsWith(prefix)) });
        }
        return [];
      }, { dialog, write: true, progress: (t) => say(loadStatus, t) });
      for (const item of todo) {
        if (item.type === TYPES.app) {
          const { missing, folder } = state.get(item);
          if (!folder) results.push({ ok: false, text: `${item.name}: not stored. The calculator made no folder for it.` });
          else if (missing.length) results.push({ ok: false, text: `${item.name}: not all stored. Missing on the calculator: ${missing.slice(0, 6).join(", ")}${missing.length > 6 ? ", …" : ""}.` });
          else results.push({ ok: true, text: `${item.name}: stored${item.replaces ? ", replacing the one that was there" : ""}${item.files.length ? `, with ${item.files.length} more file${item.files.length === 1 ? "" : "s"} in its folder` : ""}.` });
          continue;
        }
        const { file } = state.get(item);
        if (file) results.push({ ok: true, text: `${item.name}: stored${item.replaces ? ", replacing the one that was there" : ""}.` });
        else results.push({ ok: false, text: `${item.name}: not stored.${item.clash ? ` ${item.clash}, which may be why.` : " The calculator did not say why."}` });
      }
    } catch (error) {
      results.push({ ok: false, text: friendly(error) });
      results.push({ ok: false, text: "Some of the files may have gone in; Save files shows what the calculator has." });
    }
    if (round !== closed) return;
    for (const item of model.items.filter((i) => !i.include)) {
      results.push({ ok: null, text: `${item.name}: not sent${item.replaces ? " (you chose not to replace it)" : ""}.` });
    }
    say(loadStatus, "");
    showLoad("done");
    const good = results.filter((r) => r.ok).length, bad = results.filter((r) => r.ok === false).length;
    loadResult.replaceChildren(
      el("p", { className: bad ? "load-bad" : "load-good" }, bad ? `${good} stored, ${bad} not.` : `${good} stored.`),
      el("ul", {}, ...results.map((r) => el("li", {}, `${r.ok ? "✓" : r.ok === false ? "✗" : "–"} ${r.text}`))));
    host.notice(bad ? `Loaded ${good} of ${todo.length}; ${bad} not stored. See Load files.` : `Loaded ${good} file${good === 1 ? "" : "s"} into the calculator.`, !!bad);
    dialog.querySelector("form button").focus();
  }

  sendButton.onclick = () => send();
  function loadClosed() { closed++; stopFor(dialog); model = null; sendButton.disabled = true; refused.hidden = true; delete dialog.dataset.state; }
  // Open again when the event comes: prepare() has done this already, and what runs now is newer.
  dialog.addEventListener("close", () => { if (!dialog.open) loadClosed(); });

  const chooser = $("load-input");
  const folder = $("load-folder");
  $("load-link").onclick = () => { host.releaseAll(); chooser.click(); };
  $("load-pick").onclick = () => chooser.click();
  $("load-pick-folder").onclick = () => folder.click();
  for (const input of [chooser, folder]) {
    input.onchange = () => {
      const list = [...input.files];
      input.value = "";
      if (list.length) prepare(() => readChosen(list));
    };
  }

  // ------------------------------------------------------------ drag and drop

  // Files can be dropped on the calculator and on the open Load files dialog. Nothing
  // dropped anywhere on the page may make the browser open it and leave the page.
  const area = $("stage-area");
  const hasFiles = (event) => [...(event.dataTransfer?.types ?? [])].includes("Files");
  const typing = (event) => !hasFiles(event) && !!event.target.closest?.("textarea, input[type=text]");
  /** Where a drop at this event goes: the Load files dialog, the calculator, or nowhere. */
  function zone(event) {
    if (dialog.open) return dialog.contains(event.target) ? dialog : null;
    if (body.querySelector("dialog[open]")) return null;
    return area.contains(event.target) ? area : null;
  }
  let lit = null, fade = 0;
  function light(where) {
    clearTimeout(fade);
    if (lit && lit !== where) delete lit.dataset.drop;
    lit = where;
    if (!lit) return;
    lit.dataset.drop = working() ? "busy" : "";
    // "dragover" repeats while something is held over the page; when it stops, the mark goes.
    fade = setTimeout(() => light(null), 600);
  }
  for (const type of ["dragenter", "dragover"]) body.addEventListener(type, (event) => {
    if (typing(event)) return;  // dragging text into a text box
    event.preventDefault();
    const where = hasFiles(event) ? zone(event) : null;
    event.dataTransfer.dropEffect = where ? "copy" : "none";
    light(where);
  });
  body.addEventListener("dragleave", (event) => { if (!event.relatedTarget) light(null); });
  body.addEventListener("dragend", () => light(null));
  body.addEventListener("drop", (event) => {
    if (typing(event)) return;
    event.preventDefault();
    light(null);
    if (!hasFiles(event) || !zone(event)) return;
    const transfer = event.dataTransfer;
    // All of this must be asked for before the first wait: the browser empties the drop afterwards.
    let dropped = [...(transfer.items ?? [])].filter((i) => i.kind === "file").map((i) => {
      const entry = i.webkitGetAsEntry?.() ?? null;
      const handle = entry?.isDirectory ? i.getAsFileSystemHandle?.().catch(() => null) : null;
      return { entry, file: i.getAsFile(), handle };
    });
    if (!dropped.length) dropped = [...transfer.files].map((file) => ({ entry: null, file }));
    const snapshot = { dropped };
    prepare(() => readDrop(snapshot));
  });

  // ------------------------------------------------------------ save dialog

  const saveDialog = $("save-dialog");
  const saveStatus = $("save-status");
  const saveList = $("save-list");
  let have = []; // what the calculator had when the dialog was opened
  let drive = null; // the files of the calculator's own drive, for the Save buttons

  const download = (name, data, type = "application/octet-stream") => {
    const link = el("a", { href: URL.createObjectURL(new Blob([data], { type })), download: name });
    body.append(link);
    link.click();
    link.remove();
    setTimeout(() => URL.revokeObjectURL(link.href), 60000);
  };

  function shown() {
    const all = $("save-all-items").checked;
    return have.filter((f) => KINDS.has(f.type) && (all || !isDefault(f)));
  }

  function renderSave() {
    saveList.replaceChildren();
    const list = shown();
    for (const [type, kind] of KINDS) {
      const group = list.filter((f) => f.type === type).sort((a, b) => a.name.localeCompare(b.name));
      if (!group.length) continue;
      const items = group.map((file) => {
        const outputs = exportsOf(file, drive);
        return el("li", { className: "save-row" },
          el("span", { className: "save-name" }, file.name, el("span", { className: "save-size" }, ` ${sizeText(file.data.length)}${file.crcOk ? "" : ", damaged on the way"}`)),
          el("span", { className: "save-buttons" }, ...outputs.map((out) => {
            const button = el("button", { type: "button", title: out.note ? `${out.name}: ${out.note}` : `Save ${out.name}` }, `Save ${out.label}`);
            button.setAttribute("aria-label", `Save ${file.name} as ${out.label === ".txt" || /text/.test(out.label) ? "text" : out.label}`);
            button.onclick = () => download(out.name, out.data, /text/.test(out.label) ? "text/plain;charset=utf-8" : undefined);
            return button;
          })));
      });
      saveList.append(el("h3", {}, `${kind.plural} (${group.length})`), el("ul", { className: "save-group" }, ...items));
    }
    $("save-empty").hidden = list.length > 0 || !have.length;
    $("save-zip").disabled = !list.length;
  }

  function clearSave() {
    have = [];
    drive = null;
    renderSave();
  }

  async function openSave() {
    if (busy) { host.notice("A transfer is running; wait for it to finish."); return; }
    host.releaseAll();
    say(saveStatus, "Reading the calculator…");
    clearSave();
    if (!saveDialog.open) saveDialog.showModal();
    const calc = host.calc();
    try {
      const files = await session((link) => link.backup(), { dialog: saveDialog, progress: (t) => say(saveStatus, t) });
      if (calc !== host.calc() || !saveDialog.open) return;
      drive = driveFiles(host.drive());
      have = files;
      say(saveStatus, "");
      renderSave();
    } catch (error) {
      clearSave();
      say(saveStatus, friendly(error));
    }
  }

  $("save-link").onclick = openSave;
  $("save-refresh").onclick = openSave;
  $("save-all-items").onchange = renderSave;
  saveDialog.addEventListener("close", () => { if (!saveDialog.open) stopFor(saveDialog); });
  $("save-zip").onclick = () => {
    const entries = [];
    for (const file of shown()) {
      const [main, text] = exportsOf(file, drive);
      if (main.files) entries.push(...main.files);
      else entries.push({ path: main.name, data: main.data });
      if (text) entries.push({ path: `text/${text.name}`, data: text.data });
    }
    const day = new Date().toLocaleDateString("sv-SE");
    download(`hp-prime-files-${day}.zip`, writeZip(entries), "application/zip");
    say(saveStatus, `Saved ${entries.length} files in one ZIP.`);
  };

  for (const d of [dialog, saveDialog]) d.addEventListener("close", () => host.afterDialog());
  function cancel(why) {
    busy?.cancel(why);
    // A review and the user's choices belong to the calculator whose files were checked.
    loadClosed();
    if (dialog.open) dialog.close();
    clearSave();
    if (saveDialog.open) saveDialog.close();
  }
  return { cancel, busy: () => !!busy, session, load: (files) => prepare(async () => ({ files, problems: [] })) };
}
