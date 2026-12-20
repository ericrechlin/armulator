# 39gII web emulator

A browser emulator for the HP 39gII graphing calculator. It runs HP's own firmware on an emulated
ARM926EJ-S with the few STMP3770 devices the firmware needs, in Rust compiled to WebAssembly, in one offline HTML page.

**HP's firmware is not part of this repository and never will be.** You load your own `firmware.sb`
(the calculator's official update file); the page keeps it on your device only.

## Status

Boots HP's firmware to the language list and Home and runs the calculator: calculations, the Function, Solve and other apps,
graphing, programs, lists, derivatives and integrals, the integer functions (`isprime`, `ifactor`, `igcd`, ...), a data drive for
programs and variables, and settings and memory that survive a reload. It was checked against HP's own Windows simulator.
Not done yet: sound (it is not known where the firmware drives a beeper), the real-time clock, the backlight.
See `docs/DESIGN.md`.

The page keeps the firmware and the calculator's memory on your device only if you tick the box; the contrast
(hold ON/C and press + or -) is kept on the device too.

## How it works

`firmware.sb` has three sections; one of them (the low-level C library, the ThreadX kernel entry code and the
driver helpers) is encrypted and is not used. `runtime/` is our own open-source replacement for that part, written
from the firmware's observed behavior, the i.MX23/STMP37xx documentation and open-source ThreadX; it is built
with `arm-linux-gnueabi-gcc` and the binary is checked in (`core/runtime/`). `core/` is the CPU and device
emulator. `page/` is the web page. `tools/harness/` is a slower Python reference (Unicorn) used to check the Rust core
instruction by instruction.

## Build

    make runtime   # only if you change runtime/
    make page      # dist/39gii.html; needs Emscripten for the faceplate renderer (emcc on PATH, or EMCC=...)
    FIRMWARE=/path/to/firmware.sb make test

`make page EMBED_FIRMWARE=/path/to/firmware.sb` puts a firmware into the built page, which then starts on its own
("Load another firmware" under the calculator still takes a different one). The firmware is HP's: build such a page only
if you may pass it on, and never commit it.

## Licenses

Core, runtime, faceplate and tools: GPL 2 or later (`licenses/GPL-2.0.txt`). Page: MIT (`licenses/MIT.txt`). Fonts:
SIL OFL 1.1. See `NOTICE`.
