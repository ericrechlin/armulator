  // SPDX-License-Identifier: GPL-2.0-or-later
  // Where the page keeps its settings. A page opened from a file and loaded again right after a change can find
  // Chromium's localStorage empty for as long as it is open, and now and then the tab's sessionStorage too. So each
  // setting is written at once to both and to the tab's place in its history, which is loaded again with the page.
  // With each goes the time: the newest is the one that counts, whichever of them has it.
  const kept = (() => {
    const places = [
      { get: name => localStorage.getItem(name), set: all => { for (const name in all) localStorage.setItem(name, all[name]); } },
      { get: name => sessionStorage.getItem(name), set: all => { for (const name in all) sessionStorage.setItem(name, all[name]); } },
      { get: name => history.state?.[name] ?? null, set: all => history.replaceState({ ...history.state, ...all }, "") },
    ];
    const timeOf = name => `${name}@time`;
    function newest(name) {
      let found = { value: null, time: -1 };
      for (const place of places)
        try {
          const value = place.get(name), time = Number(place.get(timeOf(name))) || 0;
          if (value !== null && time > found.time) found = { value, time };
        } catch { /* A page may be refused any of them. */ }
      return found;
    }
    function put(name, value, time, into = places) {
      for (const place of into)
        try { place.set({ [name]: value, [timeOf(name)]: String(time) }); } catch { /* the others have it */ }
    }
    // What another tab changes: this one has it too if localStorage is empty when it is loaded again.
    const told = new Map();
    addEventListener("storage", event => {
      if (event.newValue === null) return;
      told.set(event.key, event.newValue);
      const name = event.key.replace(/@time$/, "");
      if (name === event.key) return;
      const now = newest(name), value = told.get(name) ?? now.value;
      if (value !== null && Number(event.newValue) >= now.time) put(name, value, event.newValue, places.slice(1));
    });
    return {
      read: name => newest(name).value,
      write(name, value) {
        told.delete(name);   // another tab that writes this same value next sends only its time
        put(name, value, Math.max(Date.now(), newest(name).time + 1));
      },
    };
  })();
