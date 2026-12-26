# HP SmartCalc 300s and HP 300s+

Each calculator runs its own firmware on an emulated ELAN ePS6800 (8-bit RISC II).
Supply the ROM from HP's Virtual Calculator. No HP software is in this repository.

## Processor

The C core follows ELAN's [ePS6800 Product Specification, version 0.8, 18 August 2009](https://datasheet.datasheetarchive.com/originals/library/Datasheets-SW9/DSASW00163660.pdf).
Section 7 covers the CPU, file registers, bank windows, stack and interrupt vectors,
section 8 the counters, pins and LCD, and section 12 the instruction encodings.
The identification comes from the program image. The physical chip marking
is unknown.

Each four bytes of the supplied file hold one word, most significant nibble first.
At word addresses 0, 2 and 8 are long jumps to initialization, Port A and timer
handlers. The three reserved vectors contain returns from interrupt. The entry
point clears the stack pointer and sets up the LCD and Port A at the addresses
in the ePS6800 register map. Table reads select the low byte first within a word.
The LCD uses 96 columns and 31 rows of dots. Common 31 drives the indicators.

Two details were inferred from running the firmware.

* The bank carry described for the indirect registers also applies when
  advancing FSR1 and FSR2 directly. For example the Math display uses both
  ways to index the same seven-byte records across a bank boundary.
* After OFF and ON the calculator writes the display again with the LCDON
  bit still clear. The page shows the LCD memory while awake, obeys BLANK
  and extinguishes the display in deep sleep.

To check the processor without a ROM, from the top of the source tree run

    cc -std=c11 -O2 -Wall -Wextra -Werror hp300s/core/eps6800.c hp300s/tests/instructions.c -o test-eps
    ./test-eps

The fast RC clock is estimated at 1 MHz. Analog startup delays, the watchdog and
external event counting are outside the calculator model. For a key press
the page waits up to half a simulated second for an enabled input during
the first half of an idle timer period. This avoids losing an edge when
the firmware refreshes the display. ON wakes the calculator directly.

## Lite page

From the top of the source tree, with Python 3 and Emscripten on the path, run

    python3 build.py 300s --rom SmartCalc300s.rom
    python3 hp300s/pack.py

For the 300s+ use its own Virtual Calculator image and select the model when packing.

    python3 build.py 300splus --rom HP_300s+.rom
    python3 hp300s/pack.py --model 300splus

Open `build/300s.html` or `build/300splus.html`, or unpack the corresponding
`hp-300s-lite.zip` or `hp-300splus-lite.zip` from `build`. The build reads
only the program image. The offline page includes it. Keep the image and
the build products out of source control.

The keyboard wiring follows the OutIn pairs in the Virtual Calculator's KML.
Codes 0 through 45 follow the rows of physical keys, then up, left, right
and down. The emblem on the case is not a physical key.
The generators use the same face drawing tools and single-story Jost as
the other models. To regenerate the drawings, install fontTools and run

    python3 -B hp300s/tools/gen_face_300s.py
    python3 -B hp300s/tools/gen_face_300splus.py

With Playwright, Chromium and Firefox installed, run the offline tests on
the ZIPs directly.

    python3 hp300s/tests/page_test.py build/hp-300s-lite.zip
    python3 hp300s/tests/page_test.py build/hp-300splus-lite.zip --model 300splus --other build/hp-300s-lite.zip

The tests use examples from the HP SmartCalc 300s User's Guide and the
expression shown in the SmartCalc photo. The supplied 300s program has an EQN
entry at MODE 3 and TABLE at MODE 4. The printed guide lists TABLE at MODE 3.

The supplied 300s+ image offers only linear systems in two or three
unknowns under EQN (MODE 3).

HP, Hewlett-Packard and their logos are trademarks of HP Inc or Hewlett Packard Enterprise Company.
