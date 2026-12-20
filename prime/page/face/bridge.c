/* SPDX-License-Identifier: GPL-2.0-or-later */
/* The page's use of the adaptive face renderer: load a face from the module's
 * file system, resolve it at a size, paint it and paint its keys pressed. */
#include <emscripten/emscripten.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>

#include "face.h"
#include "face_raster.h"

static np_face *face;
static np_face_layout layout;
static uint32_t *pixels, *tile;
static char error[256];

/* Premultiplied ARGB words to the RGBA bytes a canvas takes. */
static void to_rgba(uint32_t *p, size_t n) {
  for (size_t i = 0; i < n; ++i) {
    uint32_t c = p[i], a = c >> 24, r = c >> 16 & 255, g = c >> 8 & 255, b = c & 255;
    if (a && a < 255) {
      r = r * 255 / a; g = g * 255 / a; b = b * 255 / a;
      if (r > 255) r = 255;
      if (g > 255) g = 255;
      if (b > 255) b = 255;
    }
    p[i] = a << 24 | b << 16 | g << 8 | r;
  }
}

EMSCRIPTEN_KEEPALIVE const char *pf_error(void) { return error; }

EMSCRIPTEN_KEEPALIVE int pf_load(const char *path) {
  np_face *next = np_face_load(path, error, sizeof error);
  if (!next) return 0;
  np_face_layout_free(&layout);
  np_face_free(face);
  face = next;
  return 1;
}

EMSCRIPTEN_KEEPALIVE int pf_has_compact(void) { return np_face_has_compact(face); }
EMSCRIPTEN_KEEPALIVE void pf_set_compact(int on) { np_face_set_compact(face, on); }
EMSCRIPTEN_KEEPALIVE int pf_design_width(void) { return np_face_design_width(face); }
EMSCRIPTEN_KEEPALIVE int pf_design_height(void) { return np_face_design_height(face); }

EMSCRIPTEN_KEEPALIVE int pf_resolve(int width, int height) {
  np_face_layout_free(&layout);
  if (!np_face_resolve(face, width, height, &layout)) return 0;
  uint32_t *p = realloc(pixels, (size_t)width * height * 4);
  if (!p) return 0;
  pixels = p;
  if (!np_face_paint(face, &layout, pixels)) return 0;
  to_rgba(pixels, (size_t)width * height);
  return 1;
}
EMSCRIPTEN_KEEPALIVE uint32_t *pf_pixels(void) { return pixels; }

EMSCRIPTEN_KEEPALIVE int pf_key_count(void) { return layout.key_count; }
EMSCRIPTEN_KEEPALIVE int pf_key_code(int i) { return layout.key_code[i]; }

/* x, y, w, h of key i's box (0), its repaint cover (1) or the display (2). */
EMSCRIPTEN_KEEPALIVE const int *pf_box(int which, int i) {
  static int out[4];
  np_face_box box = which == 2 ? layout.display : layout.key[i];
  if (which == 1 && layout.key_cover[i].w > 0) box = layout.key_cover[i];
  out[0] = box.x; out[1] = box.y; out[2] = box.w; out[3] = box.h;
  return out;
}

/* Key i's cover painted with the key down, or 0 when the face draws no
 * pressed state for it. */
EMSCRIPTEN_KEEPALIVE uint32_t *pf_pressed(int i) {
  int code;
  bool has_down = false;
  for (int k = 0; k < np_face_key_count(face); ++k)
    if (np_face_key(face, k, &code, &has_down) && code == layout.key_code[i]) break;
  if (!has_down) return NULL;
  np_face_box box = layout.key_cover[i].w > 0 ? layout.key_cover[i] : layout.key[i];
  uint32_t *p = realloc(tile, (size_t)box.w * box.h * 4);
  if (!p) return NULL;
  tile = p;
  if (!np_face_paint_key(face, &layout, layout.key_code[i], box, tile)) return NULL;
  to_rgba(tile, (size_t)box.w * box.h);
  return tile;
}
