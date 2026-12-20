# Design

## What runs

You load HP's `firmware.sb`. The core:

1. Reads the SB 1.1 container (`core/src/lib.rs`, `parse_sb`). One section is encrypted and is not used; the
   clear-text application section (`hvmi`, linked at 0xE8000) is loaded unchanged.
2. Loads our own open-source runtime (`runtime/`, built into `core/runtime/runtime.bin`) at 0x700000. It stands in
   for what the encrypted section provided: C library helpers, a small ThreadX-compatible kernel working on the
   firmware's own thread and queue structures (cooperative scheduling plus interrupt preemption, 100 Hz tick),
   exception vectors, and the SDK's driver helpers.
3. Redirects about 75 functions at fixed firmware addresses to our implementations (`core/runtime/redirects.txt`).
   The firmware image itself is never modified: the core checks the address before each instruction fetch. Any
   other call into the unreadable low-level range returns 0 and is counted.
4. Interprets an ARM926EJ-S (ARMv5TEJ, ARM and Thumb, banked registers, the CP15 registers the firmware reads).
   There is no MMU: the firmware identity-maps everything it uses, apart from the high vector page, which it maps
   onto physical address 0.

## Devices (register level, STMP3770 / i.MX23 family)

- Register window 0x80000000..0x800FFFFF with the SET/CLR/TOG aliases, soft reset and clock-gate behavior.
- Interrupt controller and a fixed 100 Hz virtual tick (one per million instructions, or earlier when the firmware idles).
- APBH DMA chains with GPMI and a NAND chip model. Only the chip ID probe is needed today.
- Battery monitor (fixed 4.0 V), power/clock/RTC presence bits, USB reset bit.
- Keypad: a register that returns the next logical key code (`data/keys.tsv`).
- Screen: not modelled as hardware. The firmware keeps its picture in a bitmap (a pointer in its screen object);
  the core reads that bitmap: 127 rows, 86 bytes per row, three 2-bit pixels per byte, 256 columns shown.

## Page

`page/index.template.html` plus `tools/build-page.py` produce one offline HTML file with the WebAssembly core
embedded. The page asks for `firmware.sb` (optionally remembered in the browser's own storage), runs the core
in step with real time, draws the bitmap and sends key presses.

## Checks

- `core/tests/boot.rs`: boots the user's firmware to the language list, presses OK, types a digit; deterministic re-run.
- `tests/compare.sh`: compares the Rust core with a Unicorn reference run instruction by instruction.
- `tests/page_test.py`: the same in Chromium and Firefox through the real page.

## Open points

- Storage: the NAND media driver needs per-chip tables from the encrypted section; it is bypassed, so there is no
  file system yet (programs, variables and notes cannot be saved), and settings do not survive a reload.
- Not yet checked: graphing, the CAS, sound, contrast and backlight, the real-time clock, key repeat.
- About 280 library entry points in the encrypted section are not identified; the ones that matter are found by running.
