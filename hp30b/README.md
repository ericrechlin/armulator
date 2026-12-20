# HP 30b / HP 20b core

An emulator core for HP's 30b and 20b business calculators: an ARM7TDMI processor (the shared `armcpu` crate) with the
Atmel AT91SAM7L128's peripherals around it, written from the chip's published register layout.  The calculator's own
ROM image is not part of this repository: the tests and the host tool take the path of the user's copy.

    cd core
    cargo build --release
    FIRMWARE30B=/path/to/HP30B.bin FIRMWARE20B=/path/to/20b.bin cargo test --release
    target/release/run30b /path/to/HP30B.bin --script=0:on,1500000:off,8000000:k.5.2,8900000:u.5.2

`run30b` presses and releases keys at given processor cycles and prints what the display shows.

How it behaves, as far as it matters to a page:

* The processor sleeps when nothing is going on, with the display still lit; pressing a key (or ON) wakes it, and the
  waking key counts as the first key.  `Machine::run` keeps time while it sleeps.
* `Machine::display()` gives the dot matrix, the fifteen seven-bar digits, the decimal points and separators and the
  annunciators; `Machine::set_key(column, row, down)` and `Machine::set_on(down)` are the input; `keys::key` names the
  keys found so far.
* The backup RAM (`Machine::bus.backup`) is what the calculator keeps while it is off; a page that wants to keep the
  calculator's contents between visits saves and restores it.

## What the calculator holds

`memory::report` reads the stack, the memory registers, the financial values and the calculation mode out of the backup
RAM. The numbers are eight-byte objects: an exponent byte, then seven bytes of packed decimal read from the top byte
down: a sign nibble (0 plus, 9 minus) and thirteen digits, the leading one first. The places were found by typing known
values and watching what changed, on each model:

| | HP 30b | HP 20b |
| --- | --- | --- |
| stack X, Y, Z, T (RPN) | 0x460, 8 bytes apart | 0x1B0, 8 bytes apart |
| registers 0 to 9 | 0x480, 8 bytes apart | 0x1D0, 8 bytes apart |
| N, I/YR, PV, PMT, FV, P/YR | 0x4D8, 8 bytes apart | 0x548, 8 bytes apart |
| calculation mode (0 Chain, 1 Algebraic, 2 RPN) | byte 0x92 | byte 0x9A |
| payments at the beginning | bit 0x20 of byte 9 | the same |

The report finds the model by the payments per year (12 after a power-up), which each model stores at its own place.
The 30b's programs are not read yet: the program menu could not be reached with the keys on the emulated ROM.

## Licensing

Everything here was written for this project from the chip's register descriptions and by watching the emulated
calculator; no code from HP or from the chip vendor is included.  The core is GPL 2 or later like the rest of the
repository, and nothing in it ties it to that license: it could move to a more permissive one.
