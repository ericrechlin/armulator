# HP 30b / HP 20b core

An emulator core for HP's 30b and 20b business calculators: an ARM7TDMI processor (the shared `armcpu` crate) with the
Atmel AT91SAM7L128's peripherals around it, written from the chip's published register layout.  The calculator's own
ROM image is not part of this repository: the tests and the host tool take the path of the user's copy.

    cd core
    cargo build --release
    FIRMWARE30B=/path/to/HP30B.bin FIRMWARE20B=/path/to/20b.bin cargo test --release
    ../../target/release/run30b /path/to/HP30B.bin --script=0:on,1500000:off,8000000:k.5.2,8900000:u.5.2

`run30b` presses and releases keys at given processor cycles and prints what the display shows.

How it behaves, as far as it matters to a page:

* The processor sleeps when nothing is going on, with the display still lit; pressing a key (or ON) wakes it, and the
  waking key counts as the first key.  `Machine::run` keeps time while it sleeps.  After a real switch-off (shift, then
  ON/C) the display is blank and only ON wakes it: the firmware arms the keyboard rows as wake-up inputs only for the
  sleep with the display lit.
* The test menu (Tst Screen, Tst Keyboard, SW Version, ...) opens from the switched-off state: hold PMT, press and
  release ON, then release PMT.  The firmware's key decoder takes PMT and ON as a chord only when both are new in the same
  keyboard scan, which is the first scan after ON wakes it with PMT already down.  It then runs a memory test over 6 KB
  from 0x2FF000, so the 4 KB of SRAM is mirrored through its whole 1 MB window and the backup RAM follows it.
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
Only in RPN mode is the stack a stack: in Chain and Algebraic modes the first of its four slots holds the last result
and the others are unused, so the report gives `Last result` there instead. (While a calculation is pending the
operands are kept elsewhere, from 0x3F0 on; the report does not read them.)

The 30b's programs sit in the backup RAM too. Ten end positions of two bytes each (little-endian, counted from the
program area) start at 0x6C8, and the program area starts at 0x6DD, the programs one after another. A program that has
been opened begins with a byte for the key assigned to it (0x9D: none), then one byte per step. A step byte is a key
code, the key's column times six plus its row: the key pressed on its own is that code, after shift it is the code plus
42, and while shift is held (the programming instructions) the code plus 84. After Gto, Gto if true, Gto if false, Lbl
and Call comes the label number (0 to 99) as one byte; after DSE, ISG and Disp one byte for the digit they take; Message
is followed by its text and a zero byte. The step names are the ones the calculator's own step display shows: `?=`,
`?<>`-style comparisons (not equal, less or equal, greater or equal drawn as the real symbols), `Gto`, `GT`, `GF`,
`Lbl`, `Stop`, `Disp`, `R/S`, `DSE`, `ISG`, `Call`, `RTN`, `Message`, and Black-Scholes on the Bond key. HP's list also
names Debug and Solve; no key produced either on this firmware, so a step with a code nothing is known for shows as
`?` and the code in hex.

The programming keys only work when the firmware finds pin 9 of port C following pin 8 (it drives one and reads the
other, a wire on the board), which the core models.

## Licensing

Everything here was written for this project from the chip's register descriptions and by watching the emulated
calculator; no code from HP or from the chip vendor is included.  The core is GPL 2 or later like the rest of the
repository, and nothing in it ties it to that license: it could move to a more permissive one.
