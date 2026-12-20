/* SPDX-License-Identifier: GPL-2.0-or-later */
/* Test renderer: paint a .face at W x H, optionally with keys held, to a PAM file.
 *   render [--compact] FACE W H OUT.pam [KEYCODE...]     (W H 0 0: the design size; Compact view)
 * Build with the face engine: -DNP_FACE_EMBED -DNP_LITE_CORE face.c face_raster.c -lm -lpthread */
#include "face.h"
#include "face_raster.h"
#include <stdio.h>
#include <stdlib.h>
#include <string.h>

int main(int argc, char **argv) {
  char error[512] = "";
  int compact = argc > 1 && !strcmp(argv[1], "--compact");
  if (compact) { argv++; argc--; }
  if (argc < 5) return 2;
  np_face *face = np_face_load(argv[1], error, sizeof error);
  if (!face) { fprintf(stderr, "%s\n", error); return 1; }
  if (compact) {
    if (!np_face_has_compact(face)) { fprintf(stderr, "the face has no compact view\n"); return 1; }
    np_face_set_compact(face, true);
  }
  int w = atoi(argv[2]), h = atoi(argv[3]);
  if (!w) w = np_face_design_width(face);
  if (!h) h = np_face_design_height(face);
  np_face_layout L;
  if (!np_face_resolve(face, w, h, &L)) { fprintf(stderr, "resolve failed\n"); return 1; }
  uint32_t *px = malloc((size_t)w * h * 4);
  if (!px || !np_face_paint(face, &L, px)) { fprintf(stderr, "paint failed\n"); return 1; }
  for (int a = 5; a < argc; a++) {
    int code = atoi(argv[a]), i = 0;
    while (i < L.key_count && L.key_code[i] != code) i++;
    if (i == L.key_count) { fprintf(stderr, "no key %d\n", code); return 1; }
    np_face_box b = L.key_cover[i];
    uint32_t *art = malloc((size_t)b.w * b.h * 4);
    if (!art || !np_face_paint_key(face, &L, code, b, art)) { fprintf(stderr, "key %d\n", code); return 1; }
    for (int y = 0; y < b.h; y++)
      for (int x = 0; x < b.w; x++)
        if (b.x + x >= 0 && b.y + y >= 0 && b.x + x < w && b.y + y < h)
          px[(size_t)(b.y + y) * w + b.x + x] = art[(size_t)y * b.w + x];
    free(art);
  }
  FILE *f = fopen(argv[4], "wb");
  if (!f) return 1;
  fprintf(f, "P7\nWIDTH %d\nHEIGHT %d\nDEPTH 4\nMAXVAL 255\nTUPLTYPE RGB_ALPHA\nENDHDR\n", w, h);
  for (size_t p = 0; p < (size_t)w * h; p++) {
    unsigned char c[4] = {px[p] >> 16, px[p] >> 8, px[p], px[p] >> 24};
    fwrite(c, 1, 4, f);
  }
  return fclose(f) != 0;
}
