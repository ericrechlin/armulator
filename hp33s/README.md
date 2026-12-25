# HP 33s

The HP 33s is the machine of the 35s (Sunplus SPLB31A, 6502) around another firmware, so it shares the 35s's core
(`hp35s/core`, built with the `hp33s` feature), page code and build. The firmware (HP's) is not included: the
build fetches it from <https://www.hpcalc.org/details/9900>, or takes a copy you have.

    python3 build.py 33s [--rom33s FILE]    # build/33s.html, with the firmware inside
    python3 build.py 33s --no-firmware      # build/33s-nofw.html, which asks for the file
    python3 check.py 33s [--rom33s FILE]

FILE is the 256 KB program image, a simulator's memory file or its model file (`Models/33S/A06.sml`).

What differs from the 35s:
- Keys: two more matrix columns (port B bits 0 and 7); `data/keys-33s.tsv`.
- OFF stops the processor (register 4) until ON is pressed.
- Font: seven row bytes a glyph at 0x5E62, in the firmware's own order.
- The minus sign of each line is a segment of its own, left of the first character.
- It starts in ALG mode at 0, with no MEMORY CLEAR message.
- Reset in the page's Settings switches the calculator off and on with its own keys (a running program is stopped by the
  C of it), so everything stored is kept. The User's Guide resets by holding C and pressing LN; on this core the firmware
  takes those keys as ENTER, so they are not used.

Compared with HP's emulator (Wine in Docker, no network, validation only): start, ALG and RPN arithmetic, negative
numbers and exponents, square root, HEX, the DISPLAY and MODES menus, a program, SOLVE, integration, and held keys (the
arrows repeat; backspace takes back one digit a press).

Speed: the core's 33s clock is 17.7 MHz, fitted to the figure for a real 33s on the Calculator Performance Index page
(thimet.de/CalcCollection/CalcPerformance.html): 30 loops of its program in 23 s (`tests/benchmark.rs`; the same method
gives 35.83 s for the 35s's 35.9). The key scan, the cursor and the switch-off after ten minutes run on the firmware's
own ticks, fixed in real time. `PSE` holds the display for 0.3 s, where the User's Guide says about a second
(`tests/timing.rs`).

Computer keyboard: digits, `. + - * /`, Enter, Backspace and the arrows as printed; Esc and Del are C; backtick is the
left shift and Tab the right. A letter presses the key that carries it (A e^x, B LN, ... Z 0). Space is R/S, `:` R-down,
`[` RCL, `]` STO, `;` Σ+, `\` 1/x; `(` `)` `=` are the right shift with +/-, E and backspace, `!` the left shift with 1/x.
Home is ENG, Page Up MODES, End SOLVE, Page Down DISPLAY and Insert XEQ.
