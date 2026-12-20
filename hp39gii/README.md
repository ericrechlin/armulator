# 39gII web emulator

A browser emulator for the HP 39gII graphing calculator. It runs HP's own firmware on an emulated
ARM926EJ-S with the few STMP3770 devices the firmware needs, in Rust compiled to WebAssembly, in one offline HTML page.

**HP's firmware is not part of this repository and never will be.** The build fetches it from HP's Connectivity
Kit on hpcalc.org and puts it into the page (see the top README). Another `firmware.sb` can be loaded in Settings.

## Status

Boots HP's firmware to the language list and Home and runs the calculator: calculations, the Function, Solve and other apps,
graphing, programs, lists, derivatives and integrals, the integer functions (`isprime`, `ifactor`, `igcd`, ...), a data drive for
programs and variables, and settings and memory that survive a reload. It was checked against HP's own Windows simulator.
Not done yet: sound (it is not known where the firmware drives a beeper). See `docs/DESIGN.md`.

Paste (the toolbar button or Ctrl+V) types the clipboard's text as key presses, for instance a program into the
program editor: letters, digits, the rest of ASCII, Latin-1, π and √. ≤, ≥ and ≠ go in as <=, >= and <>. Anything
else (other scripts and symbols, emoji) has no way in and is named in the message afterwards. Settings has the
speed: Automatic (as fast as this computer manages, up to the calculator's 80 MHz) or a fixed number of MIPS.

The page saves the calculator's memory by itself and keeps it, and the firmware you gave it, on your device.
Settings has Save State As, Open State, New Calculator and Load Another firmware. The contrast (hold ON/C and
press + or -, or Ctrl with + or -) is kept too.

## Keyboard

Digits, `+ - * /`, `.`, `( )`, `,`, Enter, Backspace and the arrow keys work as printed. A to Z press the keys
that carry those letters (press ALPHA first to type them). Space and `=` are +, `^` is x^y. F1 to F6 are the
soft keys; F7 to F12 are Symb, Plot, Num, Home, Apps and Views, as are Insert (Symb), Home (Plot), Page Up (Num),
Delete (Home), End (Apps) and Page Down (Views). Tab is SHIFT, the backtick is ALPHA, the backslash is (-), Esc
or Ctrl+Z is ON/C. `; : [ ] { } !` type those characters. Holding an arrow or Backspace repeats it.

## How it works

`firmware.sb` has three sections; one of them (the low-level C library, the ThreadX kernel entry code and the
driver helpers) is encrypted and is not used. `runtime/` is our own open-source replacement for that part, written
from the firmware's observed behavior, the i.MX23/STMP37xx documentation and open-source ThreadX; it is built
with `arm-linux-gnueabi-gcc` and the binary is checked in (`core/runtime/`). `core/` is the CPU and device
emulator. `page/` is what the shared page (`../lite`) needs to know about this model. `tools/harness/` is a slower Python reference (Unicorn) used to check the Rust core
instruction by instruction.

## Build and test

At the top of the repository:

    python3 build.py 39gii                                  # build/39gii.html, HP's firmware inside
    python3 build.py 39gii --firmware /path/to/firmware.sb  # the same, offline
    python3 build.py 39gii --no-firmware                    # build/39gii-nofw.html asks for it; for the tests
    python3 hp39gii/tests/page_test.py --firmware /path/to/firmware.sb

The firmware is HP's: pass a page with it on only if you may, and never commit the firmware.
Here, `make runtime` (only after changing `runtime/`) and `FIRMWARE=/path/to/firmware.sb make test`.

## Licenses

GPL 2 or later (`licenses/GPL-2.0.txt`). Fonts: SIL OFL 1.1. See `NOTICE`.
