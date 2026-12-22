# Face renderer

`face.c`, `face.h`, `face_raster.c`, `face_raster.h`, `face_font_validate.h`, `face_compat.h`
and `strict_assert.h` are the faceplate renderer from the Nonpareil+ project,
at the revision in `nonpareil-revision`, cut down to what a page
needs by `../tools/vendor_face.py`. `bridge.c` is the pages' use of it.
`../third_party/stb/` is Sean Barrett's stb_truetype.
