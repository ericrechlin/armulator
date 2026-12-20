# The faceplate

`39gii.face` is a text description of the calculator, drawn by `face.c` and `face_raster.c` at the window's own
resolution: the faceplate renderer of our other calculator emulators, as our HP Prime page uses it (GPL 2 or
later; the license line in each file says so). `bridge.c` is the page's use of it. `../third_party/stb/` is Sean
Barrett's stb_truetype.

Do not edit `39gii.face`: change `tools/face/gen.py` and run `make face JOST=/path/to/Jost[wght].ttf`. The numbers in
it are measurements of a photograph of the calculator; the photograph is not part of this repository.
`tools/face/roundel.py` and `symbols.py` are shared with the HP Prime faceplate.
