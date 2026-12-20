# Fonts

`PrimeJost-Regular.ttf`, `PrimeJost-Medium.ttf` and `PrimeJost-Bold.ttf` are made from **Jost** 3.710,
by Owen Earl (indestructible type*), https://github.com/indestructible-type/Jost

- Copyright 2020 The Jost Project Authors (https://github.com/indestructible-type)
- License: SIL Open Font License 1.1, in `OFL.txt`. Jost declares no Reserved Font Name.
- Source: `Jost[wght].ttf` from the `google/fonts` repository, directory `ofl/jost`, SHA-256
  `6343b70971000b04c5d401c96ae08ce371086135e999d5e1e1413039c0213076`

Changes, made by `tools/gen.py`: the variable font instanced at weights 410, 500 and 660; the
single-story "a" (`a.alt`) put at U+0061; the "u" redrawn without its spur, as the calculator prints
it (the glyph's own curved left half and its mirror image, at the same advance); subset to the
characters the faces print, without layout features; renamed "Prime Jost", keeping Jost's copyright
and license records. The outlines a face draws itself come from the same changed font.

Also redrawn to the calculator's shapes, each at its old advance and at every weight:

- "1": a stem and a level flag with a square end, in place of the sloping flag
- "A", "M", "N", "V", "W", "v", "w": flat tips where Jost's run out to points
- "4": the left corner of the triangle cut upright
- "6", "9": a shorter tail

The "1" in the "x⁻¹" symbol is not from the font: it is a serif figure drawn in `tools/symbols.py`.
