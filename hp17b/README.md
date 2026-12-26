# HP 17bII+ Lite

The single-file version builds separately from the other calculators and
the web site. Supply your copy of the HP Virtual Calculator ZIP, its
`Models/17BIII.sml`, the model's memory file or the 256 KiB program
image. The build checks the image by SHA-256. It does not download or run
the simulator.

Use the Rust and Emscripten tools listed in the main README. At the root
of the repository, run

    python3 build.py 17b --rom FILE
    cargo test --manifest-path hp17b/core/Cargo.toml
    python3 hp17b/tests/page_test.py build/17b.html

The last command needs Python Playwright with Chromium and Firefox.
Add `--shots DIR` to keep pictures. To pack the page, use
`python3 hp17b/pack.py` in a full checkout. The resulting
`build/hp17bii-plus-lite.zip` includes the firmware.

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
The printer receives the bytes latched for infrared transmission,
before the firmware encodes them. The beeper approximates the square
wave from the timer reloads.

The face generator uses the 30b's drawing primitives and key colors,
the 35s emblem and the project's free fonts. All geometry is drawn.
