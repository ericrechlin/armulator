# Golden screens and the service trace

Recorded with HP's firmware (the file `tools/fetch-hp-files.py` unpacks) and HP's disk files.
The repository holds only a SHA-256 for each screen (`hashes.tsv`), not the pictures: they are HP's screens.

## Screens

`scenarios.seq` holds the key sequences; each `shot NAME` line is one screen. The test
`crates/prime-core/tests/golden.rs` replays every scenario, hashes the 320x240
framebuffer below the title bar (the top 20 rows hold the clock, which moves) and
compares the hash with the line for that name in `hashes.tsv`. The scenarios start
from an empty `C:` (`boot fresh`), so the firmware asks its first-run questions.

```
cargo test --offline --release -p prime-core --test golden
PRIME_GOLDEN_ONLY=g05-plot-menu cargo test ... --test golden    # one scenario
```

When a screen differs, the test names it and writes what came out as `NAME.bgrx`
(blue, green, red, unused; 4 bytes per pixel) in `target/golden-actual/`, or in
`$PRIME_GOLDEN_OUT`, which also receives every screen that matched. To look at a
difference, run `python3 tools/golden-diff.py`: it writes a PNG of each saved
screen, and with `--reference DIR` (earlier `NAME.bgrx` files, if you kept some) it
counts the differing pixels and draws them.

Never run it with `PRIME_GOLDEN_WRITE=1` unless a screen is meant to change: that
rewrites `hashes.tsv` from what the firmware drew now.

A run is deterministic: replaying twice gives identical bytes. The speed is 800
steps per 80 µs tick; time in the file is emulated milliseconds.

| shot | what it shows |
| --- | --- |
| g01-language | first-run language list (a fresh calculator) |
| g02-home | English home screen after the first-run questions |
| g03-cas-2d | CAS entry and result with a fraction, a square root and an exponent |
| g04-plot | Function app, `X^2` plotted |
| g05-plot-menu | the plot with its menu open over it |
| g06-chars | the Characters table (Shift + Vars) |
| g07-symbolic-view | the symbolic view of the Function app |
| g08-library | application library |
| g09-dialog-reset | the "reset this app?" dialog over the library |
| g10-history-end | Home history after 16 entries, newest at the bottom |
| g11-history-up4 | the same, selection moved up 4 |
| g12-history-up14 | selection moved up 14 (the list has scrolled) |
| g13-history-top | selection at the oldest entry still kept |
| g14-settings | Home settings |
| g15-dialog-error | the plot after `X^2` is entered in the symbolic view (same picture as g04; the name is from an earlier recording, which started in another app and showed an "Invalid object" error) |

Key names in the sequences: `apps symb up help esc home plot left right view cas
num down menu vars toolbox template xttn frac bksp pow sin cos tan ln log square
chs paren comma enter eex 7 8 9 div alpha 4 5 6 mul shift 1 2 3 minus on 0 dot
space plus`, in the order of the calculator's keys, with firmware key codes in
`golden.rs`. `touch X Y` taps a screen position (320x240), `drag` moves a
finger.

## What the firmware really calls

`service-trace.tsv`: every service the firmware called in these 15 scenarios
(54 services, about 112,000 calls): the number, the name (from the public SDK
list), how often, the distinct argument values or kinds of value for `r0..r3`,
and the distinct return values. "RAM address" means a pointer into guest RAM.

`service-trace-details.txt`: for thread creation, library loading, device
opening and device requests, the actual names, request numbers, sizes and the
first bytes of each answer, with how many times each happened.

`service-trace-survey.tsv`: the same table for a wider run (the first twelve
applications opened, then Symbolic, Plot, Num, View, Menu, Toolbox, Help, Vars
and Esc in each; `survey-scenarios.seq`). It has the same 54 services.

**None of the screen-drawing services (`_BitBlt`, `__fillrect`, `FillRect`,
`SetPixel`, `GetPixel`, `ClearScreen`, `SetDrawArea`, `CreateVirtualLCD`,
`SetActiveLCD`, `SetDCObject` and the rest) was called in any run.** The firmware
draws into the real screen's pixels itself and only asks for the screen once
(`GetActiveLCD`, 27 calls at boot).
