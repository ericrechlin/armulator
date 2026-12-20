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

## Licensing

Everything here was written for this project from the chip's register descriptions and by watching the emulated
calculator; no code from HP or from the chip vendor is included.  The core is GPL 2 or later like the rest of the
repository, and nothing in it ties it to that license: it could move to a more permissive one.
