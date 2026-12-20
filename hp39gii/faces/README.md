# The faceplate

`39gii.face` (upright) and `39gii-wide.face` (landscape, the keypad beside the screen) are text descriptions of the calculator, drawn by `face.c` and `face_raster.c` at the window's own
resolution (`../../lite/face/`, shared by all models; GPL 2 or later, as the license line in each file says).

Do not edit them: change `tools/face/gen.py` and run `make face JOST=/path/to/Jost[wght].ttf`. The numbers in
it are measurements of a photograph of the calculator; the photograph is not part of this repository.
`tools/face/roundel.py` and `symbols.py` are shared with the HP Prime faceplate.
