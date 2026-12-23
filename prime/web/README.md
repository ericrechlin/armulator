# The emulator's JavaScript

`machine.js` loads the WebAssembly build and translates hot ARM code;
`calculator-runtime.js` is the calculator around it: keys, touch, speed, clock
and USB. `build.py` puts both into `prime.html`.

The checks run in Node after `tools/build-web.sh`:

    node web/jit-check.mjs
    node web/calculator-check.mjs
    node web/usb-check.mjs
    node web/link-check.mjs
    node web/files-check.mjs
    node web/link-proof.mjs
    node web/scan-proof.mjs

`link.js` is the other end of the USB cable: the page can send programs,
notes, apps, lists and matrices into the running calculator, take them back,
list what is there, and take a screenshot or a whole backup:

    const link = new Link(calculator);
    await link.open();
    await link.sendFile({ type: TYPES.program, name: 'HELLO', data });   // data: Uint8Array
    const file = await link.receiveFile(TYPES.program, 'HELLO');         // { type, name, data, crcOk } or null
    const files = await link.list();                                     // [{ type, name, size }]

Nothing in it advances the calculator; the frame loop must keep running while
a promise is pending. Programs and notes are UTF-16 text (`encodeText`,
`decodeText`); the calculator adds one UTF-16 NUL at the end when it saves a
program it edited, and `receiveFile` returns the bytes as the calculator has
them. Lists and matrices are binary; take one from the calculator to see its
form. A request for a single file is sometimes not answered by the firmware,
so `receiveFile` then searches a backup. `link-check.mjs` needs no HP files
(it runs against a stand-in for the calculator); `link-proof.mjs` runs the
real firmware: a `.hpprgm` is sent in, opened in the Program Catalog, run,
changed on the calculator, run again and received back, byte for byte.
See `third_party/libhpcalcs/` for where the message layout comes from.

`files.js` is what the page does with files around that: it reads what a person
drops or chooses (text in UTF-16, UTF-8 or Windows-1252, the calculator's own
file container, ZIP archives and folders), says what each file is and what name
it will have, and makes the files for Save. It needs no calculator.
`files-check.mjs` runs it, with ZIP archives made by Python's `zipfile` and
containers made to the layout seen in files from the web; no file of HP is in
the repository.

The calculator's own container (`7c 61 8a b2` first) is what a `.hpprgm`, `.hpnote`
or `.hpapp` found on the web is, and what the calculator keeps on its drive. It does
not take that over the cable: a program in it is stored as a few bytes of
nothing (tried), so the text in it (after the tag `85 00 80 00`, four zero
bytes, a byte count and the tag `9b 00 c0 00`) is taken out and sent as UTF-16
text. For Save the file on the drive is used when its text is the text that came
over the cable. This is from looking at such files and at the calculator's drive, not
from documentation.

An app goes over the cable as one message of three parts, each with its length
in front (four bytes, big endian): the app's own file (`.hpapp`, the calculator's
container), the app's note as UTF-16 text with the end mark, and the app's program
the same way, in that order. Found by comparing what the calculator sends for an
app with what it keeps in `C\DATA\NAME.hpappdir\` (the three parts become
`NAME.hpapp`, `NAME.hpappnote`, `NAME.hpappprgm`). The calculator numbers the app
itself and may rewrite its own part. Every further part is one more file in the
app's folder: the file's name as UTF-16 with an end mark, then the file's bytes
(tried with `.py` code, pictures, `.hpappvars`, a 150 KB file, a name in Chinese).
That is how the code of a Python app, its icon (the library shows `icon.png`), its
pictures and its variables arrive. A name with a folder in it (`sub/x.txt`) makes
the folder but not the file, so files in subfolders of an app folder are lost; the
page says so. The calculator writes the folder to its drive after the message is
in, a big app takes several seconds, and a file sent meanwhile can fail; the page
waits until the drive shows every file at its size before it sends the next one
and before it says the app is stored.

A CAS program with a decimal number in it used to stop the emulated calculator a few
seconds after it was stored (the fault "left the image"). The firmware's scanner builds
its callback with `ldr r3, [pc, #n]` and `add r3, pc` on a halfword that is not word
aligned; the emulator read PC in that `add` rounded down to a word, so the callback was
two bytes short. `add rd, pc` reads the address of the instruction plus 4, rounded only
by the literal forms. `scan-proof.mjs` runs such a program of our own against the firmware.

`bench.mjs` measures speed.

## The ABI the checks and the page use

See the comments in `crates/prime-wasm/src/lib.rs`.
