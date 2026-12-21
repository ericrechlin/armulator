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
