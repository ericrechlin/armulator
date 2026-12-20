# HP 10bII+ core

An emulator core for HP's 10bII+ financial calculator with the RPN firmware: an ARM Cortex-M4 (the shared `cortexm`
crate: Thumb and Thumb-2, the interrupt controller, SysTick, no floating point) with the peripherals of an Atmel
SAM4L-class microcontroller around it, written from the chip's published register layout.  The firmware image is not
part of this repository: the tests and the host tool take the path of the user's copy, and
`python3 hp30b/tools/fetch_rom.py 10b OUT.bin` (the one fetch script for all three models) downloads it
(https://www.hpcalc.org/details/9880) and checks its SHA-256.

    cd core
    cargo build --release
    FIRMWARE10B=/path/to/10b.bin cargo test --release
    EVENTS=1500:key:7:1:1,1620:key:7:1:0 RUN_MS=2500 target/release/run10b /path/to/10b.bin

`run10b` is an exploration tool: it runs the image, presses and releases keys at given emulated milliseconds
(`EVENTS=ms:key:COLUMN:ROW:1|0` and `ms:on:1|0`), and prints what the display shows, the peripheral registers touched
and, with `IOLOG=n`, `TRACE=n`, `HOT=1` and `DUMPRAM=file`, what the firmware did.

## The image

The file is the application only, linked to start at 0x4000 of the flash; HP's boot loader (not in the image) fills the
first 16 KB.  Its first words are the vector table (stack pointer 0x20002000, reset vector 0x18189).  The model keeps
a stand-in for the boot loader's table at address 0 (the firmware reads a word there while it stops the watchdog).

## What is modelled

| peripheral | where | what it does here |
| --- | --- | --- |
| LCD controller | 0x40080000 | the firmware writes the segment image to its data registers (DRL/DRH of four COM lines from 0x40080014); `display.rs` reads them back |
| GPIO ports A, B, C | 0x400E1000, 0x200 apart | pin states with set/clear/toggle registers; the keyboard matrix; pin-change interrupts (IRQ 25 to 36) |
| asynchronous timer | 0x400F0800 | a counter on the 32 kHz clock; alarm interrupt (IRQ 39) every 25 ticks of the firmware's key-scan period; the processor sleeps (WFI) between |
| ADC interface | 0x40038000 | the battery measurement the firmware starts on every key-scan round; result 0xC00 (about 3.0 V); interrupt IRQ 69 |
| clocks, power, watchdog, flash controller | 0x400E0000, 0x400F0000 to 0x400F0C00, 0x400A0000 | accepted and answered the way the firmware needs to leave its start-up waits (`bus.rs`) |

The processor is taken to run at 4 MHz (the constant the firmware itself uses); while it sleeps `Machine::run` lets
emulated time pass up to the next timer event.

## The display

Thirteen cells (`display::CELLS`): the sign, then twelve characters from the left.  Each character has nine segments in
the order a, f, b, g, e, c, d, decimal point, comma tail; the sign is one bar.  `Machine::display()` gives one nine-bit
mask per cell and the other lit segments as (COM line, bit) pairs; `Machine::text()` reads them as text
(`1,234,567,890_`, `-599.55`, `ALL CLEAr`).  The firmware fills the cells from the left; it does not right-align.

The indicators found so far (COM line, bit; found by pressing keys and watching which bit appears):
(0,1) blue shift, (0,0) orange shift, (0,5) INV, (0,9) RAD, (0,22) SEMI, (0,29) INPUT, (0,12) and (0,15) (shown by
orange MAR and blue INPUT, the Beg/End and D.MY keys).  The firmware addresses the other indicators with the ids
0x43, 0x73, 0x83, 0xa3, 0xb3, 0xd3, 0xe3 (COM 3, bits 4, 7, 8, 10, 11, 13, 14) and 0xf0, 0x120, 0x1a0 (COM 0, bits
15, 18, 26); their names are not settled.

## The keyboard

Eight columns driven low one at a time (port C bits 0, 1, 2, 7, port B bits 2 to 5), five rows read with pull-ups (port
A bit 7, port C bits 3 to 6).  The matrix column is the row of keys on the keyboard counted from the one under the
display; the matrix row is the place in it from the left.  The ON key sits at column 7, row 0 and also has a pin of its own
(port B bit 1), which `Machine::set_on` pulls low.  `data/keys-10bii.tsv` lists every key with its blue and orange
legends; `keys::key` names the ones the tests use.  A key takes about 25 ms to be seen (the scan period); the tests hold
it 120 ms.

The firmware starts powered on: a copyright message, "ALL CLEAr" at about one second, `0.00` at about 1.4 s.

## What the calculator holds

`memory::report` reads the stack, the memory registers, the financial values and the calculation mode out of the RAM, in
the same line format as the 30b's.  The numbers are eight-byte objects: an exponent byte, then seven bytes of packed
decimal read from the top byte down: a sign nibble (0 plus, 9 minus) and thirteen digits, the leading one first.  The
places were found by typing known values and watching what changed:

| | address |
| --- | --- |
| X (the calculation register) | 0x20000580 |
| Y, Z, T of the RPN stack | 0x20002008, 8 bytes apart |
| registers 0 to 9 | 0x200005F8, 8 bytes apart |
| N, I/YR, PV, PMT, FV, P/YR | 0x200006B8, 8 bytes apart |
| calculation mode (0 Chain, 1 Algebraic, 2 RPN) | byte 0x200001A0 |

Only in RPN mode is the stack a stack.  The number being typed is kept elsewhere until it is entered.

## Not done yet

* The payment timing (Begin/End), the statistics, cash-flow lists and bond/depreciation values are not in the report.
* Saving and restoring the calculator's contents between visits (the 30b saves its backup RAM): the 10bII+ keeps
  everything in the SRAM together with the processor's state, so a snapshot of both would be needed.
* OFF: the firmware's power-off (orange ON) is not modelled further than what it does to the display.
* Names for some indicators (see above).
