# hp35s core (work in progress)

A 6502 core plus the SPLB31A peripherals needed to run the HP 35s firmware (not included; the
firmware image is never committed). GPL-2.0-or-later.

Status: boots to the start screen (MEMORY CLEAR until a key, as in HP's emulator), enters numbers, does arithmetic
(`3 ENTER 4 +` shows 7.0000), OFF (yellow, C) and wake, state save/load, C interface. The key table is complete except
two positions and the decimal point (`data/keys-35s.tsv`). The report for Stack and Registers is `core35s_memory`
(`core/src/memory.rs`). Annunciators named: shifts, ALG/RPN, EQN, RAD/GRAD, PRGM, HEX/OCT/BIN, HYP, flags 0 to 4, busy,
A..Z, the arrows, the more-text-left/right marks, the error triangle and (inferred) the low battery; three are still
unnamed and never lit (27, 28, 29 of the firmware's table). The report also gives the display format (FIX/SCI/ENG/ALL).

Compared against HP's emulator (run under Wine in Docker, no network, validation only): the boot
screen, the digit, arithmetic, trig, SQRT, 1/x, x<>y, R-down, CHS, Sigma+, y^x keys and the two
shifts.

    CORE35S_ROM=/path/to/rom.bin cargo test --release     # skipped without the ROM
    cargo run --release --bin run35s -- ROM.bin 50000000  # exploration tool

## The page

    python3 build.py 35s                      # build/35s.html, with the firmware fetched from hpcalc.org inside
    python3 build.py 35s --firmware FILE      # the same from a copy you have (offline)
    python3 build.py 35s --no-firmware        # build/35s-nofw.html, which asks for the file
    python3 hp35s/tests/page_test.py --firmware FILE

The firmware is HP's 35s Virtual Calculator installer (hpcalc.org/details/9899), read in Python by `tools/fetch_firmware.py` (never run) and kept in `~/.cache/armulator`; the repository holds none. FILE is the 256 KB program image, a simulator's memory file or its model file (`35s.sml`); `tools/firmware.py` reads
them. The page starts the core, runs about 20 million cycles (the firmware then waits at MEMORY CLEAR for the
first key, as on the calculator), draws the 70 by 14 dots and the annunciators on a canvas of its own, keeps the calculator between visits
and in state files, and has a speed slider (the real clock is the core's `core35s_clock`). `faces/35s.face` is written by `tools/gen_face_35s.py`; the key numbers are the face's reading order (R/S 0 to + 38, then up, left, right, down 39 to 42; `data/keys-face.tsv`).
The glass is drawn to the dimension drawing of the calculator: a window of 388 by 132 units (three times that on the canvas), the annunciators in one row along the top in the drawing's order, two tall dot lines of 14 cells, the up and down arrows at the right end of the upper line, the more-left and more-right arrows at the two ends between the lines, the small B box (the busy mark) at the left of the upper line, and the radix point as a dot after the digit. The page has a Stack and Registers panel from `core35s_memory`.

The speed: the core's clock is 5.95 MHz (6.0 with the key-scan interrupt of 256 a second) in this core's cycle counts. A real 35s needs 35.9 s for ten loops of the
Calculator Performance Index program (thimet.de/CalcCollection/CalcPerformance.html; 34 operations a loop, result
0.264577); the core needed 13.78 s at the 16 MHz this README used to give (calibrated against HP's emulator with one
calculation, 69!), so HP's emulator runs about 2.6 times faster than the real calculator, and at 5.95 MHz the core takes
35.9 s (`tests/benchmark.rs` types the program in and times it). The key latency, the 0.5 s cursor and the ten-minute
switch-off come from the firmware's own ticks, fixed in real time. One published figure from one unit is the basis, so
"real calculator" speed is good to about 10 %.

Complex numbers in the Stack and Registers report (`core35s_memory`): a complex value is written as the calculator shows it,
`3+4i` / `3-4.5i` when it is set to rectangular, `5∠53.1301023542` (the angle in the angle mode, twelve digits) when it is set
to polar, and the `state` line `Complex` says `Rectangular` or `Polar` (DISPLAY menu, page 4: the right item is polar). Real
values stay plain. The stack, Last x and the variables all carry complex values; the statistics registers are always real.
A complex LAST x whose imaginary part is exactly zero reads as a real number (its flag byte is not always set).
