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
    EVENTS=1500:key:7:1:1,1620:key:7:1:0 RUN_MS=2500 ../../target/release/run10b /path/to/10b.bin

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

The indicators (`display::INDICATORS`, `Display::lit()`, and `data/indicators.tsv` with what lights each): the two shifts,
INV, RAD, BEG, D.MY, 360, SEMI, PEND, INPUT; the AMORT frame with PER, PRIN, INT, BAL; CFLO with CF and N; X and Y;
and the ERROR frame with TVM, FULL, STAT and FUNC.  Not found: the battery symbol (the firmware's low-battery path
lights nothing in this model; the ADC reading only decides whether it runs) and the STAT frame title above X and Y
(never lit, in HP's calculator either).

## The glass on the page

The page draws the glass from outlines in `page/glass.js`: every segment of the twelve digit cells, the sign, the points and
comma tails, and each word, frame and mark of the indicators, as paths in the pixels of a 1400 by 373 picture of the glass with
everything lit. `tools/trace_glass.py` makes the file from that picture (it is not in this repository): it finds each dark piece,
follows its edge at the grey level half way between ink and paper, and keeps a polygon within 0.3 picture pixels of it. No pixel
of the picture is kept. The tool's `--evidence DIR` also draws the polygons over the picture and reports the largest distance
between an outline of ours and the picture's (0.56 picture pixels, the rest of a pixel's own roughness). The page puts the outlines
in the middle of its glass at one scale in both directions.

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

## Time

`Machine::run(n)` runs n processor cycles (`core10b_clock()` = 4,000,000 of them make a second) whether the processor
runs or waits for an interrupt; while it waits, time passes up to the timer's next event or the end of the budget.
`run_ms(ms)` is the same in milliseconds, and `elapsed_ms()` counts them since the power-up.

## Off and on

Orange shift, then ON, is OFF.  The firmware then stops the timer (so there is no more key scan), parks every pin, writes
4 to the LCD controller's configuration register (it holds 0x22000000 while the calculator is on), waits for ON to be
released and goes to sleep (wait for interrupt).  The LCD data registers keep their contents, so the model calls the glass
dark when the configuration's high byte is zero: `display()` then has no lit cell and no indicator and `text()` is
empty.  What the page treats as "0.5 s of dark glass is off" is exactly that.  Nothing but ON wakes it: keys are not
looked at while the timer is stopped.  The ON pin (`Machine::set_on(true)`) ends the wait; the firmware then checks the
pin, brings the glass and the timer back and carries on with what the display held (a number typed before OFF is
still there).  The firmware starts powered on, so a fresh machine needs no ON.

## State

`Machine::save()` is a snapshot of the processor, the SRAM and the peripherals (not the firmware image, which is
checked by a checksum stored in it); `Machine::load(&state)` puts one back into a machine started from the same image and
returns false, leaving the machine alone, for anything else.  A restored machine goes on exactly as the saved one (the
tests compare the two byte for byte after the same keys).  The wasm interface has `core10b_save`, `core10b_saved_len`
and, with the snapshot in the buffer from `core10b_input`, `core10b_load` (call it after `core10b_start`).

## Compared with HP's virtual calculator

HP's Virtual Calculator for the 10bII+ (Windows program; given by the issue's author, never part of this repository)
was run only under Wine in a Docker container with no network, and its glass was read from screenshots.  Both machines
were started afresh (C ALL) before each sequence and compared by what the glass shows:

* Boot: 0.00 after the start-up messages (the messages "C0Pr HP 2010" and "ALL CLEAr" were seen only in this core; HP's
  program was captured after them).
* Alignment: HP's glass shows 5.00 at the left, like this core (the firmware fills the cells from the left).
* 2 + 3 = 5.00, 6 x 7 = 42.00, 360 N, 6 I/YR, 100000 PV, PMT = -599.55, typing 1234567890 (`1,234,567,890_`), 5 +/-
  (`-5_`), 5 + (PEND).  All the same.
* Indicators, lit one by one and compared: blue and orange shift, INV, RAD, BEG, D.MY, 360, SEMI, PEND, INPUT, AMORT
  with PER / PRIN / INT / BAL (the screens read `1-12`, then 0.00), CFLO with CF and N (`CF 0`, `CFn 0`), X, Y, STAT,
  ERROR with STAT / TVM / FUNC / FULL.  All the same bits, listed in `data/indicators.tsv`.
* Messages: `no Solution` for PMT with everything zero and `Error J0` (HP's `Error JO` with a cut-off letter) for
  1 / 0, with ERROR FUNC and PEND; this core reads the S as a 5 and the other glyphs as in `display::glyph`.
* Chain and Algebraic: 2 + 3 x 4 = gives 20.00 in Chain and 14.00 in Algebraic (blue ON switches), in both.
* Not compared: RPN steps (HP's calculator has Chain and Algebraic only; RPN exists only in the modified firmware
  used here, so it is checked by the core's own tests), the battery symbol, the statistics and cash-flow numbers beyond the ones above, dates, bonds.
* Differences seen: none in the cases above.

## The report

`memory::report` (and `core10b_memory`) has the sections stack (RPN only), state (Mode, Last result), register 0 to 9,
financial (N, I/YR, PV, PMT, FV, P/YR), setting (Payments Begin/End, Angle, Date format, Days, Coupons: the five settings
the glass shows as BEG, RAD, D.MY, 360, SEMI), statistics (n, Σx, Σx², Σy, Σy², Σxy) and cashflow (CF0, then CF1... as
`amount xCOUNT`).  Where each lives was found by typing known values and diffing the SRAM, and each is tested the same way:
statistics 0x7b0 + 8 per item (data 1,2 / 3,5 / 4,9 gives 3, 8, 26, 16, 110, 53); the cash-flow list 0x1c0, sixteen bytes
an entry, amount then count, with the index of the last entry at 0x1a2 (0xff when empty; 45 entries fit, the 46th gives
ERROR FULL); the setting flags 0x149 bit 7 (360), 0x14a bits 2, 6, 0 (BEG, SEMI, D.MY) and 0x19f (1 degrees, 0 radians).

## Self-test

Hold ON, press PMT, release both: the display shows `1 ScrEEn`.  + twice reaches `3 ChEcKSuM`; = shows the firmware
version, `167.167` for this image (A7A7) (the standard firmware shows 181.181); C twice leaves.  Tested in `calc.rs`.

Item 8, USB, starts the link to a computer: the firmware starts the crystal oscillator, the phase-locked loop and the USB
clock and waits for each (the core reports each ready once it is enabled, and the USB clock usable once it is not frozen), then
waits for commands from a computer in a receive buffer; with no cable it gives up after a counter of about 117 million passes,
which at the 4 MHz the core assumes is about 880 seconds (14 minutes), and shows the menu item again.  The display shows its own
screen meanwhile and the keys do nothing: nothing in that loop reads them.  Tested in `calc.rs`: a quick test that the clocks come
ready and the firmware reaches its wait for the computer, and, marked `#[ignore]` because it takes about a minute, one that waits
for the menu to come back (`cargo test --release --test calc -- --ignored usb_test_without_a_cable`).

## Not done yet

* Bond, depreciation, breakeven, percent-change and date-calculation values are not in the report.
