# HP 17bII+

Both the standalone page and the web site use the same calculator.
Supply your copy of the HP Virtual Calculator ZIP, its
`Models/17BIII.sml`, the model's memory file or the 256 KiB program
image. The build checks the image by SHA-256. It does not download or run
the simulator.

Use the Rust and Emscripten tools listed in the main README. At the root
of the repository, run

    python3 build.py 17b --rom FILE
    cargo test --manifest-path hp17b/core/Cargo.toml
    python3 hp17b/tests/page_test.py build/17biiplus.html

The last command needs Python Playwright with Chromium and Firefox.
Add `--shots DIR` to keep pictures. To pack the page, use
`python3 hp17b/pack.py` in a full checkout. The resulting
`build/hp17bii-plus-lite.zip` includes the firmware.

## Web site

Build just this model, run the release check or serve the result locally
with the following commands.

    python3 build.py site --models 17b --rom17b FILE
    python3 check.py 17b --rom17b FILE --release
    python3 -m http.server -d build/site

Open <http://localhost:8000/#17biiplus>. The calculator works offline
while the local server supplies the files. To include the other models,
follow the main README for the Prime's files and run
`python3 lite/pack.py --site --rom17b FILE`.

The site remembers one calculator per model at its address. In Settings,
Save state as and Open state exchange `.17bstate` files with Lite.
On the site, Printer opens the HP 82240B. Press F11 or apostrophe
to print a line. The switch controls power and the right button feeds
paper. Click the paper to tear off the roll. Save PNG keeps the printed
dots and Save text keeps the text. Save the roll before changing models
or leaving the page. Paper is separate from calculator memory.
Keyboard labels shows the keys, and About has a short guide and the licenses.

## Hardware

The 17bII+ uses the SPLB31 processor from `hp35s/core`. The adapter
in `core/src/lib.rs` supplies this model's memory and peripherals.
The first 16 KiB of the image map to $c000 through $ffff. Banked memory
runs from $4000 through $bfff, with bank $80 selecting RAM. Nine keyboard
strobes on $3b and $3c feed four returns on port A, plus the separate
ON line. The firmware scans the keys, manages continuous memory and
updates the clock on the half-second interrupt. The processor sleeps
until a key or an enabled interrupt wakes it.

The display has 131 columns in two halves wired in opposite directions.
The page paints LCD RAM directly. The browser checks compare the dots
of the calculator line with the five-column characters in the image.
The site sends the bytes latched for infrared transmission to the 82240B
before the firmware encodes them. Only the site builds the interpreter
and renderer in `site/printer`. Both pages play the beeper using the
timer reloads.

The face generator uses the 30b's drawing primitives and key colors,
the 35s emblem and the project's free fonts. All geometry is drawn.
