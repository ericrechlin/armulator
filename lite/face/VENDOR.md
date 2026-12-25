# Face renderer

`face.c`, `face.h`, `face_raster.c`, `face_raster.h`, `face_font_validate.h`, `face_compat.h`
and `strict_assert.h` are the faceplate renderer from the Nonpareil+ project,
taken on 2026-12-21, shortly before Nonpareil+ 1.0, and cut down to what a page
needs by `../tools/vendor_face.py`. `bridge.c` is the pages' use of it.

The same files of Nonpareil+ 1.0, cut down in the same way, differ in this only:
with `NP_LITE_CORE` defined they leave out turned text, items that move with a
pressed key and the full error messages; and `face_compat.h` defines its names for
`snprintf` and `vsnprintf` further down. The tests here define `NP_LITE_CORE`, and
the HP 33s face has turned text and moving items: a newer copy needs that changed first.

`../third_party/stb/` is Sean Barrett's stb_truetype.
