#!/usr/bin/env python3
"""Check Paste: text from the real clipboard typed into the calculator.

    python3 page/test_paste.py [chromium] [firefox] [--program FILE] [--shots DIR]

Ctrl+V sends the clipboard text, as keys, into the calculator. A program of over
100 lines is pasted into the program editor and read back from the calculator's
drive, and the same is done for a note; Home and CAS get lines of mathematics,
which are compared with the same typed by hand.
"""
import argparse
import asyncio
import base64
import itertools
import json
import struct
import subprocess
import sys
import tempfile
import time
from pathlib import Path

from playwright.async_api import async_playwright

sys.dont_write_bytecode = True
from test import APPS, CAS, ESC, FAILURES, HOME, PAGE, SHIFT, check, same, BODY  # noqa: E402
from test_lastcalc import ENTER, Calc, attach, first_run  # noqa: E402

ALPHA, ONE, ZERO, L_KEY, M_KEY = 36, 42, 47, 26, 27
HERE = Path(__file__).resolve().parent


def files(archive):
    """The files of the calculator's drive: {path: bytes}."""
    assert archive[:8] == b"PRIMEDSK", "not a drive archive"
    out, at = {}, 8
    while at < len(archive):
        kind = archive[at]
        (n,) = struct.unpack_from("<I", archive, at + 1)
        path = archive[at + 5: at + 5 + n].decode()
        (size,) = struct.unpack_from("<I", archive, at + 5 + n)
        if kind:
            out[path] = archive[at + 9 + n: at + 9 + n + size]
        at += 9 + n + size
    return out


# Every key the page hands the firmware and every moment the firmware reads one, logged.
KEYLOG = """
(() => {
  const log = window.__klog = [];
  const real = Object.getOwnPropertyDescriptor(WebAssembly.Instance.prototype, 'exports').get;
  const wrapped = new WeakMap();
  Object.defineProperty(WebAssembly.Instance.prototype, 'exports', { configurable: true, get() {
    const original = real.call(this);
    if (!wrapped.has(original) && original.prime_send_key) {
      const copy = {};
      for (const name of Object.keys(original)) copy[name] = original[name];
      const queued = original.prime_queued_input, instructions = original.prime_instructions;
      // How many ms HP's timer for repeating a key still runs, null when it does not; and a way to change it.
      const peek = at => original.prime_peek32(at) >>> 0;
      const poke = (at, value) => new DataView(original.memory.buffer).setUint32(original.prime_ram_ptr() + at - (original.prime_ram_base() >>> 0), value, true);
      const number = () => peek(0x30d6a910) + 0x98, end = () => peek(0x30d6a914) + 16 * (peek(number()) - 1) + 4, ms = () => peek(0x30d69dc0);
      const repeat = window.__repeat = { peek, poke, number, end, ms, left: () => peek(number()) ? peek(end()) - ms() | 0 : null };
      copy.prime_send_key = (code, down) => {
        const ret = original.prime_send_key(code, down);
        log.push(['s', code, down, ret, queued(), Number(instructions()), Number(original.prime_clock_ms()), repeat.left()]);
        return ret;
      };
      copy.prime_send_touch = (x, y, phase) => {
        const ret = original.prime_send_touch(x, y, phase);
        log.push(['t', x, y, phase, ret, queued()]);
        return ret;
      };
      copy.prime_run_fast = steps => {
        const before = queued();
        window.__disturb?.(repeat);
        const ret = original.prime_run_fast(steps);
        const after = queued();
        if (after !== before) log.push(['r', before, after, Number(instructions())]);
        return ret;
      };
      wrapped.set(original, copy);
    }
    return wrapped.get(original) || original;
  } });
})();
"""


BRACKETS = 'x:=f()+g({})+h("")+(())+k(m(),"")+START();'


RIGHT_KEY, LEFT_KEY, BACKSPACE = 4, 2, 12   # as the firmware numbers them
# HP's own way of starting a timer again: its end is the whole period from now. Twice, so that it ends when it is wanted.
DISTURB_LATE = """(() => { let mine = null, at = 0, goal = 0, count = 0; window.__ends = 0;
  window.__disturb = r => { if (r.left() === null) return; const now = r.ms();
    if (r.peek(r.end()) !== mine) { at = now; goal = 700 + 10 * (count++ % 19); mine = r.peek(r.end()); }
    if (now - at < goal - 400 ? now - at >= 300 && mine < at + 600 : mine < at + goal) {
      if (now - at >= goal - 400) window.__ends++;
      mine = now + 400; r.poke(r.end(), mine); } }; })()"""
DISTURB_ENDLESS = "(() => { window.__disturb = r => { if (r.left() !== null && r.left() < 20) r.poke(r.end(), r.ms() + 20); }; })()"
DISTURB_NONSENSE = "(() => { let seen = false; window.__disturb = r => { seen ||= r.left() !== null; if (seen) r.poke(r.number(), 99); }; })()"


async def program_of(calc, title):
    """The text of the program `title` on the calculator's drive."""
    drive = await calc.disk()
    return next((text_of(data) for path, data in drive.items() if path.lower().endswith(f"{title.lower()}.hpprgm")), "").replace("\r\n", "\n")


async def set_speed(calc, mips):
    """Run the calculator at `mips`, as on a computer of that speed; "auto" to follow this one."""
    await calc.js(f"""(() => {{ const s = document.getElementById('speed');
        if (![...s.options].some(o => o.value === '{mips}')) s.add(new Option('{mips}', '{mips}'));
        s.value = '{mips}'; s.dispatchEvent(new Event('change')); }})()""")


async def brackets_once(calc, name, record):
    """Paste BRACKETS into a new program `name` and read it back from the drive.

    True if it is there. If it is not, `record`/(browser)-(name).json says what WAS
    saved (at once and 20 s later), what the screen showed before the editor was
    left, what the page said, and every key sent and read.
    """
    await calc.keys(HOME, ESC, HOME, wait=1)
    await calc.new_document(ONE, name)
    await calc.js("window.__klog.length = 0; window.__w.texts = new Set()")
    message = await calc.paste(BRACKETS + "\n")
    log = await calc.js("window.__klog")
    messages = await calc.js("[...window.__w.texts]")
    screen = await calc.screen()
    await calc.keys(HOME, ESC, HOME, wait=1.5)
    saved = bool(await calc.saved())

    async def read():
        found = [d for path, d in (await calc.disk()).items() if path.lower().endswith(f"{name.lower()}.hpprgm")]
        return text_of(found[0]) if found else None

    stored = await read()
    if stored is not None and BRACKETS in stored:
        return True
    await asyncio.sleep(20)
    later = await read()
    record.mkdir(parents=True, exist_ok=True)
    base = record / f"{calc.browser}-{name}"
    screen.save(f"{base}-before-leaving.png")
    base.with_suffix(".json").write_text(json.dumps({
        "message": message, "messages": messages, "saved_in_time": saved, "stored": stored,
        "stored_20s_later": later, "there_later": later is not None and BRACKETS in later, "log": log}, indent=1))
    print(f"      recorded in {base}.json: saved in time {saved}, there 20 s later "
          f"{later is not None and BRACKETS in later}, stored {stored!r}", flush=True)
    return False


async def brackets_many(playwright, browser, times, busy, record, speed=None):
    """BRACKETS `times` times in a row on a busy machine; a fresh calculator every 20."""
    print(f"== {browser}", flush=True)
    names = ["".join(n) for n in itertools.product("ABC", repeat=4)]
    burners = [subprocess.Popen([sys.executable, "-c", "while True: pass"]) for _ in range(busy)]
    bad = done = 0
    try:
        while done < times:
            with tempfile.TemporaryDirectory() as work:
                file = Path(work) / "prime.html"
                file.write_bytes(PAGE.read_bytes())
                calc = Paster(browser, None)
                options = {"permissions": ["clipboard-read", "clipboard-write"]} if browser == "chromium" else {}
                calc.context = await getattr(playwright, browser).launch_persistent_context(
                    str(Path(work) / "profile"), viewport={"width": 900, "height": 950}, offline=True, **options)
                await calc.context.add_init_script(KEYLOG)
                await attach(calc, file)
                await first_run(calc)
                await calc.js(WATCH)
                if speed:
                    await set_speed(calc, speed)
                for name in names[:min(20, times - done)]:
                    ok = await brackets_once(calc, name, record)
                    done += 1
                    bad += not ok
                    print(f"  {browser} {done}/{times} {'exact' if ok else 'DIFFERENT'}, {bad} different so far", flush=True)
                if calc.errors:
                    check(f"{browser}: no page errors", False, "; ".join(calc.errors[:3]))
                await calc.context.close()
    finally:
        for burner in burners:
            burner.kill()
            burner.wait()
    check(f"{browser}: {times} times, the brackets read back as pasted", bad == 0, f"{bad} differ")


class Paster(Calc):
    async def disk(self):
        data = await self.js("""(() => { const d = primeLite.disk(); let s = ''; 
            for (let i = 0; i < d.length; i += 8192) s += String.fromCharCode(...d.subarray(i, i + 8192));
            return btoa(s); })()""")
        return files(base64.b64decode(data))

    async def paste(self, text, timeout=900):
        """Put `text` on the real clipboard and press Ctrl+V; wait until it is typed."""
        await self.page.evaluate("text => navigator.clipboard.writeText(text)", text)
        await self.page.locator("#face").focus()
        await self.page.keyboard.press("Control+V")
        started = time.time()
        await asyncio.sleep(1)
        while time.time() - started < timeout:
            message = await self.message()
            if message.startswith("Typed") or message.startswith("Stopped"):
                return message
            await asyncio.sleep(.5)
        raise RuntimeError("the paste did not finish: " + await self.message())

    async def new_document(self, catalog, name="AB"):
        await self.keys(HOME, SHIFT, catalog, wait=1.5)
        await self.touch(80, 228, 1)
        await self.keys(ALPHA, ALPHA, *[{"A": 14, "B": 15, "C": 16}[c] for c in name], wait=.5)
        await self.touch(293, 228, 1)
        await self.touch(293, 228, 2)

    async def leave_and_save(self):
        await self.keys(HOME, ESC, HOME, wait=1.5)
        await self.saved()


def text_of(data):
    """A program or note file as text: UTF-16 or UTF-8, with or without a mark."""
    for encoding in ("utf-16-le", "utf-8"):
        try:
            text = data.decode(encoding)
        except UnicodeDecodeError:
            continue
        if "BEGIN" in text or "END" in text or "(" in text:
            return text.lstrip("\ufeff")
    return data.decode("latin-1")


WATCH = """() => { const w = window.__w = {gaps: [], texts: new Set(), last: performance.now()};
  setInterval(() => { const now = performance.now(); w.gaps.push(now - w.last); w.last = now;
    w.texts.add(document.getElementById('status').textContent); }, 50); }"""
TAKE = """(() => { const w = window.__w;
  const out = [Math.max(0, ...w.gaps) - 50, [...w.texts].filter(t => t.startsWith('Typing')).length];
  w.gaps = []; w.texts = new Set(); w.last = performance.now(); return out; })()"""
BLOCK_LIMIT = 250  # ms the page may be blocked in one piece while it types
JUDGE = True       # with --untimed the longest block is printed only: beside other tests it says nothing about the page


async def stays_alive(calc, label, expect_progress=True):
    """No block over BLOCK_LIMIT (a 50 ms timer) and the progress text moved, since the last call."""
    block, texts = await calc.js(TAKE)
    if JUDGE:
        check(f"{label}: the page is never blocked over {BLOCK_LIMIT} ms", block <= BLOCK_LIMIT, f"blocked {block:.0f} ms")
    else:
        print(f"      {label}: blocked {block:.0f} ms at most", flush=True)
    if expect_progress:
        check(f"{label}: the progress text changes", texts >= 3, f"{texts} different texts")


async def long_lines(calc):
    """A long line in Home and in CAS: the page stays alive."""
    for view, keys in (("Home", [HOME]), ("CAS", [CAS])):
        await calc.keys(HOME, ESC, *keys, ESC, wait=2)
        await calc.js(TAKE)
        message = await calc.paste("1+" * 2000)
        check(f"{view}: 2,000 terms are typed", message.startswith("Typed"), message)
        await stays_alive(calc, view)


async def timed(calc, program):
    """Only what has a time limit: the program, and the long lines."""
    await calc.new_document(ONE)
    await calc.js(TAKE)
    message = await calc.paste(program)
    check("the program is typed", message.startswith("Typed"), message)
    await stays_alive(calc, "program editor")
    await calc.leave_and_save()
    await long_lines(calc)


async def stop_by(calc, label, how):
    """Start a long paste, stop it by `how`, and time it."""
    await calc.keys(HOME, ESC, HOME, wait=1)
    await calc.page.evaluate("text => navigator.clipboard.writeText(text)", "1+" * 6000)
    await calc.page.locator("#face").focus()
    await calc.page.keyboard.press("Control+V")
    await asyncio.sleep(2.5)
    check(f"{label}: the Paste button is down while it types", await calc.js("document.getElementById('paste').ariaPressed") == "true")
    await calc.js(TAKE)
    began = time.time()
    await how()
    while time.time() - began < 20 and await calc.js("document.getElementById('paste').ariaPressed") == "true":
        await asyncio.sleep(.02)
    took = time.time() - began
    message = await calc.message()
    check(f"{label}: it stops within half a second", took <= .5 and message.startswith("Stopped"), f"{took:.2f} s, {message}")


NAMES = ["AB", "AC", "BA", "BB", "BC", "CA", "CB", "CC"]


async def repeat_program(calc, program, runs):
    """The program, `runs` times into new programs; each is read back and compared byte for byte."""
    wanted = program.replace("\r\n", "\n").rstrip("\n")
    for run in range(runs):
        title = NAMES[run]
        await calc.new_document(ONE, title)
        started = time.time()
        message = await calc.paste(program)
        took = time.time() - started
        await calc.leave_and_save()
        drive = await calc.disk()
        found = [data for path, data in drive.items() if path.lower().endswith(f"{title.lower()}.hpprgm")]
        stored = text_of(found[0]).replace("\r\n", "\n").replace("\r", "\n") if found else ""
        at = stored.find(wanted.split("\n")[0])
        exact = bool(found) and at >= 0 and stored[at:at + len(wanted)] == wanted
        first = next((i for i, (a, b) in enumerate(zip(wanted, stored[at:])) if a != b), "?")
        check(f"run {run + 1}: the program reads back byte for byte ({took:.0f} s)", exact,
              message if exact else f"first difference at character {first}: wanted {wanted[first - 20:first + 30]!r}, stored {stored[at + first - 20:at + first + 30]!r}")


async def session(playwright, name, program, shots, runs=0, busy=0, speed=None, only_timed=False):
    print(f"== {name}", flush=True)
    with tempfile.TemporaryDirectory() as work:
        file = Path(work) / "prime.html"
        file.write_bytes(PAGE.read_bytes())
        calc = Paster(name, shots)
        options = {"permissions": ["clipboard-read", "clipboard-write"]} if name == "chromium" else {}
        calc.context = await getattr(playwright, name).launch_persistent_context(
            str(Path(work) / "profile"), viewport={"width": 900, "height": 950}, offline=True, **options)
        await calc.context.add_init_script(KEYLOG)
        await attach(calc, file)
        await first_run(calc)
        await calc.js(WATCH)
        if speed:
            await set_speed(calc, speed)
        if only_timed:
            await timed(calc, program)
            check("no page errors", not calc.errors, "; ".join(calc.errors[:3]))
            await calc.context.close()
            return
        if runs:
            burners = [subprocess.Popen([sys.executable, "-c", "while True: pass"]) for _ in range(busy)]
            try:
                await repeat_program(calc, program, runs)
            finally:
                for burner in burners:
                    burner.kill()
                    burner.wait()
            check("no page errors", not calc.errors, "; ".join(calc.errors[:3]))
            await calc.context.close()
            return

        # A program of over 100 lines, into the program editor.
        lines = program.count("\n") + 1
        await calc.new_document(ONE)
        started = time.time()
        message = await calc.paste(program)
        took = time.time() - started
        print(f"      {lines} lines, {len(program)} characters in {took:.0f} s: {message}", flush=True)
        await calc.shot("program-pasted")
        await stays_alive(calc, "program editor")
        check("a program of over 100 lines is typed", lines > 100 and message.startswith("Typed"), f"{lines} lines: {message}")
        await calc.leave_and_save()
        drive = await calc.disk()
        found = [path for path in drive if path.lower().endswith(".hpprgm")]
        check("the program is stored", len(found) >= 1, str(list(drive)[:12]))
        if found:
            text = text_of(drive[found[0]])
            wanted = program.replace("\r\n", "\n").rstrip("\n").split("\n")
            stored = text.replace("\r\n", "\n").replace("\r", "\n")
            stored = stored[stored.index(wanted[0]):].split("\n")
            wrong = [(n + 1, a, b) for n, (a, b) in enumerate(zip(wanted, stored)) if a != b]
            check("every line read back from the calculator's drive is the line that was pasted",
                  not wrong and len(stored) >= len(wanted), f"{len(stored)} lines stored, {len(wanted)} pasted")
            ind = lambda t: len(t) - len(t.lstrip(" "))
            print("      indent pasted->stored:", " ".join(f"{ind(a)}>{ind(b)}" for a, b in zip(wanted, stored)))
            for number, a, b in wrong[:3]:
                print(f"      line {number}:\n        pasted: {a!r}\n        stored: {b!r}")
        # Blank lines, and lines with nothing but spaces, in a second program.
        spaced = "a:=1;\n   \n\n  b:=2;\n \n\n\nEND_OF_TEXT\n"
        await calc.new_document(ONE, "AC")
        await calc.paste(spaced)
        await calc.leave_and_save()
        drive = await calc.disk()
        stored = text_of(next(data for path, data in drive.items() if path.lower().endswith("ac.hpprgm"))).replace("\r\n", "\n")
        check("blank lines and spaces come out as they went in",
              spaced.rstrip("\n") in stored, repr(stored[stored.find("a:=1"):][:60]))

        # HP repeats a key 400 ms after its press if the key is down just then, also when that is the next
        # press. At about 40 MIPS the Backspaces after a line break came at that distance and took two.
        commented = "a:=1;\n    // one\n    b:=2;\n   // two\n  c:=3;\nEND_OF_TEXT\n"
        for mips, title in ((36, "CCA"), (40, "CCB"), (44, "CCC")):
            await calc.keys(HOME, ESC, HOME, wait=1)
            await calc.new_document(ONE, title)
            await set_speed(calc, mips)
            await calc.js("window.__klog.length = 0")
            await calc.paste(commented)
            log = await calc.js("window.__klog")
            await set_speed(calc, "auto")
            await calc.leave_and_save()
            stored = next((text_of(data) for path, data in (await calc.disk()).items() if path.lower().endswith(f"{title.lower()}.hpprgm")), "").replace("\r\n", "\n")
            check(f"at {mips} MIPS an indented line after a comment stays a line", commented.rstrip("\n") in stored,
                  repr(stored[max(stored.find("a:=1"), 0):][:70]))
            presses = [entry for entry in log if entry[0] == "s" and entry[2]]
            near = [entry[7] for entry in presses if entry[1] in (RIGHT_KEY, LEFT_KEY, BACKSPACE) and entry[7] is not None and entry[7] < 20]
            check(f"at {mips} MIPS no arrow or Backspace is pressed as HP's repeat falls due", len(presses) > 60 and not near, f"{len(presses)} presses, {near} ms before")

        # HP starts its timers again when its clock has gone back, so the repeat of an arrow can also fall due long
        # after 400 ms, at the next arrow: that one moved twice. Here every arrow's timer is started again, to end
        # 700 to 880 ms after the press.
        rows = "M:=[" + ",".join(f"[{n % 7},{n % 5},{n % 3}]" for n in range(76)) + "];\nEND_OF_TEXT\n"
        await calc.keys(HOME, ESC, HOME, wait=1)
        await calc.new_document(ONE, "ABA")
        await calc.js(DISTURB_LATE)
        message = await calc.paste(rows)
        ends = await calc.js("(() => { window.__disturb = null; return window.__ends; })()")
        await calc.leave_and_save()
        stored = await program_of(calc, "ABA")
        check("arrows act once when HP's repeat falls due late", rows.rstrip("\n") in stored and message.startswith("Typed") and ends >= 70,
              f"{ends} timers started again; {message} {stored[max(stored.find('M:='), 0):][:90]!r}")
        # A timer that does not end, and one that cannot be: the paste stops before the arrow and says so.
        for label, disturb, title in (("does not end", DISTURB_ENDLESS, "ABB"), ("makes no sense", DISTURB_NONSENSE, "ABC")):
            await calc.keys(HOME, ESC, HOME, wait=1)
            await calc.new_document(ONE, title)
            await calc.js(disturb)
            message = await calc.paste("[[1,2,3],[4,5,6]]\nEND_OF_TEXT\n")
            await calc.js("window.__disturb = null; window.__repeat.poke(window.__repeat.number(), 0)")
            await calc.leave_and_save()
            stored = await program_of(calc, title)
            check(f"if HP's timer {label}, the paste stops and says so", message.startswith("Stopped") and "could have acted twice" in message
                  and "[1,2,3" in stored and "END_OF_TEXT" not in stored, f"{message} {stored[-60:]!r}")

        # A note: several lines, brackets and quotes, and a character that has no key.
        note = 'Shopping list (draft)\n  - "milk" [2]\n  - {eggs; bread}\nTotal: 3+4*5 ≈ 23\nDone.'
        await calc.new_document(ZERO, "AB")
        message = await calc.paste(note)
        check("a character with no key is named, not skipped silently",
              "Left out" in message and "≈" in message, message)
        await calc.leave_and_save()
        drive = await calc.disk()
        notes = [data for path, data in drive.items() if path.lower().endswith(".hpnote")]
        shown = "\n".join(text_of(data) for data in notes).replace("\r\n", "\n")
        # A note is stored in pieces with markings between; every word must be there, in order.
        tokens = note.replace("≈ ", "").split()
        at, missing = 0, []
        for token in tokens:
            found = shown.find(token, at)
            if found < 0:
                missing.append(token)
            else:
                at = found + len(token)
        check("the note holds every word, in order", not missing, f"missing {missing}")

        # Home and CAS: lines of mathematics, compared with the same worked by hand.
        async def worked(typing, view):
            await calc.keys(HOME, ESC, HOME, wait=1)
            if view == "cas":
                await calc.keys(CAS, wait=2)
            await calc.keys(ESC, wait=.5)
            await typing()
            await calc.keys(ENTER, wait=2)
            return await calc.screen()
        for view, text, by_hand in (
                ("home", "(7+5)*(3-1)", [28, 0]),
                ("home", "{1,2,3}", None),
                ("home", '"abc"+"d"', None),
                ("cas", "(x+1)^2", None)):
            async def pasting(text=text):
                await calc.paste(text)
            got = await worked(pasting, view)
            wrong = await worked(lambda: calc.paste(text + "+1"), view)
            await calc.shot(f"{view}-pasted")
            check(f"{view}: {text} is typed, and not something else", not same(got, wrong, BODY))
        # The same sums, once pasted and once by hand, show the same.
        async def by_keys():
            await calc.type("(1+2")      # the PC keyboard, key by key; the ")" is there already
            await calc.press("ArrowRight", .3)
            await calc.type("*3")
        async def by_paste():
            await calc.paste("(1+2)*3")
        pasted, keyed = await worked(by_paste, "home"), await worked(by_keys, "home")
        same_lines = same(pasted, keyed, (0, 184, 320, 208))
        if not same_lines and calc.shots:
            pasted.save(calc.shots / f"{calc.browser}-pasted.png")
            keyed.save(calc.shots / f"{calc.browser}-keyed.png")
        check("pasted text and the same keys give the same last lines", same_lines)

        # Paste starts from a calculator with [Shift] and [Alpha] off, whatever they were
        # before, and leaves them off.
        states = [("Alpha", [ALPHA]), ("Shift", [SHIFT]), ("Alpha lock", [ALPHA, ALPHA]),
                  ("lowercase Alpha", [SHIFT, ALPHA]), ("lowercase lock", [SHIFT, ALPHA, ALPHA]),
                  ("Alpha then Shift", [ALPHA, SHIFT])]
        title = (0, 0, 64, 20)
        entry = (0, 190, 320, 226)

        async def looks_like(reference, region, label):
            """The screen shows `reference` in `region`; the cursor blinks, so look a few times."""
            for _ in range(8):
                now = await calc.screen()
                if same(reference, now, region):
                    return True
                await asyncio.sleep(.2)
            if calc.shots:
                now.save(calc.shots / f"{calc.browser}-differs-{label}.png")
                reference.save(calc.shots / f"{calc.browser}-wanted-{label}.png")
            return False

        async def modifiers_off(label, reference):
            check(f"{label}: Shift and Alpha are off afterwards", same(reference, await calc.screen(), title))

        # the entry line of Home
        await calc.keys(HOME, ESC, HOME, ESC, wait=1)
        await calc.paste("HI")
        await calc.keys(ENTER, wait=1.5)   # the answer does not blink, the entry line's cursor does
        clean = await calc.screen()
        for label, keys in states:
            await calc.keys(ESC, wait=.5)
            await calc.keys(*keys, wait=.6)
            await calc.paste("HI")
            await calc.keys(ENTER, wait=1.5)
            await calc.shot(f"home-{label}")
            check(f"entry line, {label} on: HI is typed as HI", same(clean, await calc.screen(), (0, 190, 320, 212)))
            await modifiers_off(f"entry line, {label}", clean)
        await calc.keys(ESC, wait=.5)
        # the name field of a new program
        async def name_field():
            await calc.keys(HOME, SHIFT, ONE, wait=1.5)
            await calc.touch(80, 228, 1.2)
        await name_field()
        await calc.paste("HI")
        clean = await calc.screen()
        await calc.touch(237, 228, 1.2)   # Cancel
        for label, keys in states:
            await name_field()
            await calc.keys(*keys, wait=.6)
            await calc.paste("HI")
            await calc.shot(f"name-{label}")
            check(f"name field, {label} on: HI is typed as HI", same(clean, await calc.screen(), (0, 22, 320, 90)))
            await modifiers_off(f"name field, {label}", clean)
            await calc.touch(237, 228, 1.2)
        # the program editor
        await calc.keys(HOME, ESC, HOME, wait=1)
        await calc.new_document(ONE, "BA")
        await calc.paste("HI")
        clean = await calc.screen()
        for label, keys in states:
            await calc.keys(19, 19, wait=.5)   # take the two letters out again
            await calc.keys(*keys, wait=.6)
            await calc.paste("HI")
            await calc.shot(f"editor-{label}")
            check(f"program editor, {label} on: HI is typed as HI", await looks_like(clean, (0, 22, 320, 226), f"editor-{label}"))
            await modifiers_off(f"program editor, {label}", clean)
        await calc.keys(HOME, ESC, HOME, wait=1.5)

        # Empty pairs: the closing one the calculator adds must be there before paste moves past it.
        record = shots or Path(tempfile.mkdtemp(prefix="paste-record-"))
        check("program editor: empty brackets and quotes read back as pasted",
              await brackets_once(calc, "CB", record), f"see {record}")
        # At this speed, and with a name this long, a Right Arrow sent soon after a bracket
        # moved two places every time: a busy computer picks such speeds by itself.
        await set_speed(calc, 118)
        slow = [await brackets_once(calc, name, record) for name in ("AAAA", "AAAB")]
        await set_speed(calc, "auto")
        check("program editor: the same on a calculator running at 118 MIPS", all(slow), f"see {record}")

        async def shown(view):
            await calc.keys(HOME, ESC, HOME, wait=1)
            if view == "CAS":
                await calc.keys(CAS, wait=2)
            await calc.keys(ESC, wait=.8)

        async def looks(reference, region):
            for _ in range(8):   # the cursor blinks
                if same(reference, await calc.screen(), region):
                    return True
                await asyncio.sleep(.2)
            return False

        for view in ("Home", "CAS"):
            for text, parts in (("()9", ["(", "9"]), ("{}9", ["{", "9"]), ('""9', ['"', "9"]),
                                ("(())9", ["((", "", "9"])):
                await shown(view)
                await calc.type(parts[0])
                for part in parts[1:]:
                    await calc.press("ArrowRight", .5)
                    await calc.type(part)
                by_hand = await calc.screen()
                await shown(view)
                await calc.paste(text)
                await calc.shot(f"{view}-pair")
                check(f"{view}: {text} is the same pasted and typed", await looks(by_hand, (0, 190, 320, 226)))

        # A call with empty parentheses, of a program that is there.
        await calc.keys(HOME, ESC, HOME, wait=1)
        await calc.new_document(ONE, "CC")
        await calc.keys(12, 12, wait=.5)     # to the line between BEGIN and END
        await calc.paste("RETURN 42;")
        await calc.leave_and_save()
        # In Home the calculator itself answers "CC()" with a Syntax Error, typed by hand
        # too; there the program runs by its name alone.
        for view, call in (("Home", "CC"), ("CAS", "CC()")):
            answers = []
            for text in ("42", call):
                await shown(view)
                await calc.paste(text)
                await calc.keys(ENTER, wait=3)
                await calc.shot(f"{view}-call")
                answers.append(await calc.screen())
            check(f"{view}: {call} runs the program", same(answers[0], answers[1], (230, 186, 320, 212)))

        await long_lines(calc)
        # Stopping: by Esc, and by a second click on the button.
        await stop_by(calc, "Esc", lambda: calc.page.keyboard.press("Escape"))
        await stop_by(calc, "second click", lambda: calc.page.locator("#paste").click())
        await asyncio.sleep(1)

        # The Paste button reads the clipboard itself (or asks for the text).
        await calc.keys(ESC, HOME, ESC, wait=1)
        await calc.page.evaluate("text => navigator.clipboard.writeText(text)", "123")
        await calc.page.locator("#paste").click()
        got = await calc.until("document.getElementById('status').textContent.startsWith('Typed')", 30)
        dialog = await calc.js("document.getElementById('paste-dialog').open")
        if dialog:
            await calc.page.locator("#paste-text").fill("123")
            await calc.page.locator("#paste-type").click()
            got = await calc.until("document.getElementById('status').textContent.startsWith('Typed')", 30)
        check("the Paste button types the clipboard" + (" (through the text box)" if dialog else ""), got)
        check("no page errors", not calc.errors, "; ".join(calc.errors[:3]))
        await calc.context.close()


async def main():
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("browsers", nargs="*", default=["chromium", "firefox"])
    parser.add_argument("--program", type=Path, default=HERE / "test_paste_program.txt")
    parser.add_argument("--shots", type=Path)
    parser.add_argument("--runs", type=int, default=0, help="only the program, this many times")
    parser.add_argument("--busy", type=int, default=0, help="with this many busy processes on the computer")
    parser.add_argument("--brackets", type=int, default=0, help="only the empty brackets, this many times")
    parser.add_argument("--record", type=Path, help="where --brackets writes what differed")
    parser.add_argument("--speed", type=int, help="with the calculator fixed at this many MIPS (--runs, --brackets)")
    limits = parser.add_mutually_exclusive_group()
    limits.add_argument("--timed", action="store_true", help="only what has a time limit; nothing else should run then")
    limits.add_argument("--untimed", action="store_true", help="everything, but no time limit fails: for a run beside other tests")
    arguments = parser.parse_args()
    global JUDGE
    JUDGE = not arguments.untimed
    program = arguments.program.read_text(encoding="utf-8")
    async with async_playwright() as playwright:
        for name in arguments.browsers:
            if arguments.brackets:
                record = arguments.record or Path(tempfile.mkdtemp(prefix="paste-record-"))
                await brackets_many(playwright, name, arguments.brackets, arguments.busy, record, arguments.speed)
                continue
            await session(playwright, name, program, arguments.shots, arguments.runs, arguments.busy, arguments.speed, arguments.timed)
    if FAILURES:
        print(f"{len(FAILURES)} failed")
        sys.exit(1)
    print("all passed")


if __name__ == "__main__":
    asyncio.run(main())
