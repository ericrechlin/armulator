# Fonts

`PrimeJost-Regular.ttf`, `-Medium.ttf` and `-Bold.ttf` are made from **Jost** 3.710 by Owen Earl (indestructible
type*), https://github.com/indestructible-type/Jost. They are the fonts of our HP Prime emulator's faceplate, with
the same letter shapes, subset here to the characters this page needs.

- Copyright 2020 The Jost Project Authors
- License: SIL Open Font License 1.1, in `OFL.txt`. Jost declares no Reserved Font Name.
- Source: `Jost[wght].ttf` from the `google/fonts` repository, directory `ofl/jost`, SHA-256
  `6343b70971000b04c5d401c96ae08ce371086135e999d5e1e1413039c0213076`

Changes, made by `tools/face/jost.py` and `tools/face/gen.py`: the variable font instanced at weights 410, 500 and
660; the single-story "a"; a "u" without a spur; a "1" with a level flag; flat tips on A M N V W v w and the left of
the 4; shorter tails on 6 and 9; subset to printable ASCII and a few signs; renamed "Prime Jost".

The legends on the faceplate itself are drawn as outlines from the same font (and from the `light` weight 350 for
the model name), so they need no font at run time.
