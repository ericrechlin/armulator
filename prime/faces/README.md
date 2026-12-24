# HP Prime faces

Adaptive `.face` faceplates for the HP Prime, drawn entirely from shapes and type (no pictures).

| File | What it is |
| --- | --- |
| `prime.face` | portrait, 1156 by 2461 design units |
| `prime-wide.face` | landscape, 2311 by 1334: the black part left, the metal part right |
| Compact | each face also names a `compact` view: the display and the keys without the case, the top line with the logo, most of the space under the keys and, in portrait, under the screen, in landscape right of it (see `PORT_COMPACT` and `LAND_COMPACT` in `tools/gen.py`) |
| `PrimeJost-*.ttf` | subsets of Jost with the calculator's letter shapes (see `FONTS.md`), at weights 410, 500 and 660 |
| `OFL.txt`, `FONTS.md` | Jost's license (SIL Open Font License 1.1) and where the fonts come from; ship them with the fonts |

The faces and fonts are generated. Edit the scripts in `tools/`, then run:

    python3 -B tools/gen.py tools/measure.json path/to/Jost[wght].ttf .

It needs Python 3, fontTools and the variable font `Jost[wght].ttf`.

| Script | What it does |
| --- | --- |
| `gen.py` | writes the faces and the fonts |
| `legends.py` | where each key is and what is printed on it |
| `symbols.py` | the symbols Jost does not have, as outlines |
| `jost.py` | Jost at a weight, with the letter shapes the calculator has |
| `measure.py` | reads colors and legend positions from the reference picture into `measure.json` |
| `render.c` | test renderer: a face at any size, with keys held; `--compact` for the Compact view |

The reference picture is not kept here; `measure.json` holds everything the generator needs from it.

Key codes are those of the page's keys table (0 to 50). The display box is 960 by 720 design units
for the 320 by 240 screen.
