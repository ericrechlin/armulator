// SPDX-License-Identifier: GPL-2.0-or-later
// Unpack the calculator's scripts and run them in order.
(async () => {
  "use strict";
  try {
    if (typeof DecompressionStream !== "function")
      throw new Error("This browser can’t unpack this calculator. " +
        "Open this page in a current version of Chrome, Edge, Firefox or Safari.");
    // The page came with its calculator in parts; the scripts read it whole.
    const payload = document.createElement("script"), parts = [...document.querySelectorAll("[data-part]")];
    payload.id = "payload";
    payload.type = "application/json";
    payload.textContent = parts.map(part => part.textContent).join("");
    parts[0].before(payload);
    for (const part of parts) part.remove();
    const { files } = JSON.parse(payload.textContent);
    const sources = await Promise.all(["engine", "page", "app"].map(name => {
      const packed = Uint8Array.from(atob(files[`scripts/${name}.js`]), c => c.charCodeAt(0));
      return new Response(new Blob([packed]).stream()
        .pipeThrough(new DecompressionStream("gzip"))).text();
    }));
    for (const source of sources) {
      const script = document.createElement("script");
      script.textContent = source;
      document.body.append(script);
    }
  } catch (error) {
    // The calculator cannot start. Keep the message and About usable.
    const status = document.getElementById("status");
    document.getElementById("face-loading").remove();
    status.textContent = error.message;
    document.getElementById("status-live").textContent = error.message;
    status.dataset.error = "";
    document.getElementById("about-link").onclick = () => document.getElementById("about").showModal();
  }
})();
