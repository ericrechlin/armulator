# hp35s core (work in progress)

A 6502 core plus the SPLB31A peripherals needed to run the HP 35s firmware (not included; the
firmware image is never committed). GPL-2.0-or-later.

Status: boots to the start screen, enters numbers, does arithmetic (`3 ENTER 4 +` gives 7).
Not done yet: full key table (`data/keys-35s.tsv` lists confirmed and still ambiguous positions),
ON/OFF/wake, annunciator names, timing calibration (`CPU_HZ` is a guess), state save/load,
FFI and the Stack and Registers report.

Compared against HP's emulator (run under Wine in Docker, no network, validation only): the boot
screen, the digit, arithmetic, trig, SQRT, 1/x, x<>y, R-down, CHS, Sigma+, y^x keys and the two
shifts.

    CORE35S_ROM=/path/to/rom.bin cargo test --release     # skipped without the ROM
    cargo run --release --bin run35s -- ROM.bin 50000000  # exploration tool

## The page

    python3 build.py 35s --firmware FILE      # build/35s.html, with the firmware inside
    python3 build.py 35s --no-firmware        # build/35s-nofw.html, which asks for the file
    python3 hp35s/tests/page_test.py --firmware FILE

FILE is the 256 KB program image, a simulator's memory file or its model file (`35s.sml`); `tools/firmware.py` reads
them. The page starts the core, runs about 20 million cycles and taps C (the firmware waits at MEMORY CLEAR until
then), draws the 70 by 14 dots and the annunciators on a canvas of its own, keeps the calculator between visits
and in state files, and has a speed slider (the real clock is the core's `core35s_clock`). `faces/35s.face` is written by `tools/gen_face_35s.py`; the key numbers are the face's reading order (R/S 0 to + 38, then up, left, right, down 39 to 42; `data/keys-face.tsv`).
The annunciators the core has not named yet are not drawn.

The speed: the core's clock of 3 MHz is a guess and has not been calibrated against a real calculator, so the
slider's "real calculator" setting, the blink and the automatic switch-off (about ten minutes) may run a little fast
or slow until it is.
