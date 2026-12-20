/* SPDX-License-Identifier: GPL-2.0-or-later */
/* Adaptive face descriptions: parser, resolver and np_app integration.
 * Format and stretch rules: doc/native/adaptive-skins-poc.md.
 *
 * The Saturn emulators (Emu71, Emu48, ...) vendor this file and
 * face_raster.c and compile them with NP_FACE_EMBED defined: the format half
 * alone, as far as the "np_app integration" below, which needs the Nonpareil
 * core. What they add to the format is marked Saturn: "matrix", the
 * annunciators and the pressed artwork ("when key") of a dot matrix face,
 * and "compact". */
#include "face.h"
#include "face_raster.h"
#include <ctype.h>
#include <errno.h>
#include <stdatomic.h>
#include <float.h>
#include <limits.h>
#include <math.h>
#include <stdio.h>
#include <stdarg.h>
#include <stdlib.h>
#include <string.h>
/* The other orientation's faceplate painted ahead on a thread (np_paint_ahead). */
#if (defined __ANDROID__ || defined __linux__) && !defined __EMSCRIPTEN__
#define NP_FACE_AHEAD 1
#include <pthread.h>
#include <sys/resource.h>
#include <sys/syscall.h>
#include <unistd.h>
#endif

#define FACE_MAX_FILE (1u << 20)
#define FACE_MAX_ITEMS 4096
#define FACE_MAX_COLORS 128
#define FACE_MAX_TOKENS 128   /* per line: a segment of 60 points (the HP-19C roundel) is 122 */
#define FACE_MAX_DESIGN 4096.0
#define FACE_MAX_FONT (4u << 20)
#define FACE_MAX_COMPACT_GROUPS 64
#define FACE_MAX_KEY_CODE 255


#define FACE_ITEM_PHASE 0
#define FACE_EXACT_STRETCH 0
#define FACE_SHEEN_SSE2 1
#define FACE_GRAIN_LAYOUT_SSE2 1

typedef struct {
  bool active, destination_x;
  double x, y, compact_x, compact_y;
} stretch_anchor;

typedef struct {
  double x, y;
  bool use_x, use_y;
} point_anchor;

typedef struct {
  point_anchor anchor;
  int start, end;
} path_anchor_span;

typedef struct {
  int kind;
  double x, y, w, h, radius, width;
  uint32_t fill, fill2, stroke;
  bool gradient;
  bool horizontal;                   /* Saturn: "gradient C1 C2 horizontal", the gradient runs along x */
  double size, yscale;
  np_face_texture texture;
  int align, bold;
  char *text;
  int when, when_position;           /* np_face_draw's */
  bool when_key;                     /* Saturn, np_face_draw's: "when key CODE STATE", only while */
  int key, key_state;                /* key "key" is pressed (1) or is not (0) */
  int line;                           /* Saturn: the line of a "when key" item, for the cover check */
  int tag;                           /* np_face_draw's */
  int compact_group;
  stretch_anchor stretch;
  bool uniform;                      /* "uniform AX AY": scaled by s about */
  double ux, uy;                     /* the anchor, which follows the layout */
  bool line_anchored;
  point_anchor line_anchor[2];
  np_face_path_vertex *path;         /* "path": its commands */
  int path_count, path_cap;
  path_anchor_span *path_anchors;
  int path_anchor_count, path_anchor_cap;
} face_item;

typedef struct {
  char name[32];
  double dx, dy;
  bool hide;
  int action_line;
} compact_group;

typedef struct { double start, length; int line; } compact_band;

struct np_face {
  bool dense_grain;                    /* resolves and paints at binary64 precision on Win32 */
  bool exact_stretch, precise_layout, stretch_controls;
  double w, h, amin, amax;
  double overlay_scale;               /* .nov design pixels to face units */
  uint32_t background;
  char *font[NP_FACE_WEIGHTS];        /* regular, bold, medium */
  unsigned char *font_data[NP_FACE_WEIGHTS];
  size_t font_size[NP_FACE_WEIGHTS];
  char color_name[FACE_MAX_COLORS][32];
  uint32_t color_value[FACE_MAX_COLORS];
  int colors;
  face_item *items;
  size_t item_count, item_cap;
  int cur_tag;                        /* "tag NAME": the tag of the items that follow */
  stretch_anchor current_stretch;
  int source_width, source_height;  /* rounded KML FacePixels canvas for uniform zoom */
  int keys;
  int key_code[NP_FACE_MAX_KEYS];
  stretch_anchor key_stretch[NP_FACE_MAX_KEYS];
  double key_cover[NP_FACE_MAX_KEYS][4];
  struct { double dx, dy; } key_travel[NP_FACE_MAX_KEYS];
  double kx[NP_FACE_MAX_KEYS], ky[NP_FACE_MAX_KEYS], kw[NP_FACE_MAX_KEYS],
      kh[NP_FACE_MAX_KEYS];
  bool key_down[NP_FACE_MAX_KEYS];   /* Saturn: "when key CODE 1" items draw the key pressed */
  bool has_display;
  bool has_paper, paper_after_print;
  double px, py, pw, ph;                /* "paper X Y W H" */
  struct {
    bool open, present;
    size_t first, end;
    double ax, ay, x, y, w, h, travel, ink;
  } head;
  bool has_paper_button;
  int paper_button_key;                /* key index + 1 for optional pressed artwork */
  double pbx, pby, pbw, pbh;
  double dx, dy, dw, dh;
  double magnify_left, magnify_right, magnify_top, magnify_bottom;
  stretch_anchor magnify_stretch;    /* a display in a stretch-anchor group: its magnification
                                      * bounds keep their shape about the anchor */
  uint32_t lcd_bg, lcd_fg;
  int digits;
  double gx, gy, cw, ch;
  int cols, rows;                    /* Saturn: "matrix COLS ROWS", the dot matrix of the display; 0 with digits */
  bool has_compact;                  /* Saturn: "compact X Y W H", the display and the keyboard without the bezel */
  double cx, cy, cw2, ch2;           /* its rectangle */
  bool compact;                      /* np_face_set_compact(): resolve that rectangle from now on */
  compact_group groups[FACE_MAX_COMPACT_GROUPS + 1]; /* group zero is unmodified */
  int group_count, current_group;
  int key_group[NP_FACE_MAX_KEYS], display_group, ann_group[NP_FACE_MAX_ANN];
  compact_band collapse[2];          /* one band per axis */
  np_face_polygon seg[NP_FACE_MAX_SEGMENTS];
  bool has_seg[NP_FACE_MAX_SEGMENTS];
  int anns;
  int ann_index[NP_FACE_MAX_ANN];
  double ax[NP_FACE_MAX_ANN], ay[NP_FACE_MAX_ANN], aw[NP_FACE_MAX_ANN],
      ah[NP_FACE_MAX_ANN], asz[NP_FACE_MAX_ANN], ayscale[NP_FACE_MAX_ANN];
  char *atext[NP_FACE_MAX_ANN];
  bool abold[NP_FACE_MAX_ANN];       /* Saturn: "annunciator N ... bold": its text is in the bold font */
  int aweight[NP_FACE_MAX_ANN];      /* its weight: regular unless named (bold, medium or book) */
  int sign_segment;                  /* "sign LETTER": 1 + the letter's bit; 0 none */
  int switches;                      /* "switch N X Y W H POSITIONS DEFAULT" */
  int sw_number[NP_FACE_MAX_SWITCHES], sw_positions[NP_FACE_MAX_SWITCHES],
      sw_default[NP_FACE_MAX_SWITCHES];
  double swx[NP_FACE_MAX_SWITCHES], swy[NP_FACE_MAX_SWITCHES], sww[NP_FACE_MAX_SWITCHES],
      swh[NP_FACE_MAX_SWITCHES];
  double sax[NP_FACE_MAX_SWITCHES], say[NP_FACE_MAX_SWITCHES], saw[NP_FACE_MAX_SWITCHES],
      sah[NP_FACE_MAX_SWITCHES];          /* the area repainted per position */
  stretch_anchor switch_stretch[NP_FACE_MAX_SWITCHES];
  /* "switchlabel N P X Y W H": the printed name of switch
   * N's position P, a tap target selecting P. Parsed in file order into this
   * flat list (the switch may follow its labels), and distributed to the
   * switches once the whole face is read. */
  int labels;
  int lbl_n[NP_FACE_MAX_SWITCHES * NP_FACE_MAX_POSITIONS],
      lbl_p[NP_FACE_MAX_SWITCHES * NP_FACE_MAX_POSITIONS];
  double lbl_x[NP_FACE_MAX_SWITCHES * NP_FACE_MAX_POSITIONS],
      lbl_y[NP_FACE_MAX_SWITCHES * NP_FACE_MAX_POSITIONS],
      lbl_w[NP_FACE_MAX_SWITCHES * NP_FACE_MAX_POSITIONS],
      lbl_h[NP_FACE_MAX_SWITCHES * NP_FACE_MAX_POSITIONS];
  stretch_anchor label_stretch[NP_FACE_MAX_SWITCHES * NP_FACE_MAX_POSITIONS];
  bool swl[NP_FACE_MAX_SWITCHES][NP_FACE_MAX_POSITIONS];
  double swlx[NP_FACE_MAX_SWITCHES][NP_FACE_MAX_POSITIONS],
      swly[NP_FACE_MAX_SWITCHES][NP_FACE_MAX_POSITIONS],
      swlw[NP_FACE_MAX_SWITCHES][NP_FACE_MAX_POSITIONS],
      swlh[NP_FACE_MAX_SWITCHES][NP_FACE_MAX_POSITIONS];
  stretch_anchor switch_label_stretch[NP_FACE_MAX_SWITCHES][NP_FACE_MAX_POSITIONS];
};

/* ---- parsing ---------------------------------------------------------- */

/* "regular", "bold" or "medium" as NP_FACE_REGULAR.., or -1. */
static int weight(const char *name) {
  return !strcmp(name, "regular") ? NP_FACE_REGULAR : !strcmp(name, "bold") ? NP_FACE_BOLD
         : !strcmp(name, "medium") ? NP_FACE_MEDIUM : !strcmp(name, "book") ? NP_FACE_BOOK : -1;
}

typedef struct {
  const char *path;
  int line;
  char *error;
  size_t error_size;
} parse_ctx;

static bool fail(parse_ctx *c, const char *format, ...) {
  if (c->error && c->error_size) {
    char message[512];
    va_list ap;
    va_start(ap, format);
    vsnprintf(message, sizeof message, format, ap);
    va_end(ap);
    snprintf(c->error, c->error_size, "%s:%d: %s", c->path, c->line, message);
  }
  return false;
}

/* Split a line into tokens in place. Quoted strings keep their content
 * (no escapes; a quote cannot appear inside a string). Returns -1 on an
 * unterminated string or too many tokens. */
static int tokenize(char *line, char **tok, bool *quoted) {
  int n = 0;
  char *p = line;
  for (;;) {
    while (*p == ' ' || *p == '\t' || *p == '\r')
      p++;
    /* '#' followed by a blank or the line end starts a comment; '#RRGGBB'
     * is a colour token. */
    if (!*p || (*p == '#' && (!p[1] || p[1] == ' ' || p[1] == '\t' || p[1] == '\r')))
      return n;
    if (n == FACE_MAX_TOKENS)
      return -1;
    if (*p == '"') {
      char *end = strchr(p + 1, '"');
      if (!end)
        return -1;
      *end = 0;
      quoted[n] = true;
      tok[n++] = p + 1;
      p = end + 1;
      continue;
    }
    quoted[n] = false;
    tok[n++] = p;
    while (*p && *p != ' ' && *p != '\t' && *p != '\r')
      p++;
    if (*p)
      *p++ = 0;
  }
}

static bool number(const char *s, double lo, double hi, double *out) {
  char *end;
  if (!s || !*s)
    return false;
  double v = strtod(s, &end);
  if (*end || !isfinite(v) || v < lo || v > hi)
    return false;
  *out = v;
  return true;
}

static bool hex_color(const char *s, uint32_t *out) {
  size_t n = strlen(s);
  if (s[0] != '#' || (n != 7 && n != 9))
    return false;
  uint32_t v = 0;
  for (size_t i = 1; i < n; i++) {
    int c = tolower((unsigned char)s[i]), d;
    if (c >= '0' && c <= '9') d = c - '0';
    else if (c >= 'a' && c <= 'f') d = c - 'a' + 10;
    else return false;
    v = v << 4 | (uint32_t)d;
  }
  *out = n == 7 ? 0xff000000u | v : (v >> 8) | (v & 0xffu) << 24; /* #RRGGBBAA */
  return true;
}

static bool color(np_face *f, const char *s, uint32_t *out) {
  if (hex_color(s, out))
    return true;
  for (int i = 0; i < f->colors; i++)
    if (!strcmp(f->color_name[i], s)) {
      *out = f->color_value[i];
      return true;
    }
  return false;
}

static char *dup_text(const char *s) {
  size_t n = strlen(s) + 1;
  char *d = malloc(n);
  if (d)
    memcpy(d, s, n);
  return d;
}

static char *sibling(const char *path, const char *name) {
  if (!*name || strstr(name, "..") || strchr(name, '/') || strchr(name, '\\') ||
      strchr(name, ':'))
    return NULL; /* fonts must sit beside the face file */
  const char *slash = strrchr(path, '/'), *back = strrchr(path, '\\');
  if (back && (!slash || back > slash))
    slash = back;
  size_t dir = slash ? (size_t)(slash - path + 1) : 0;
  char *out = malloc(dir + strlen(name) + 1);
  if (!out)
    return NULL;
  memcpy(out, path, dir);
  strcpy(out + dir, name);
  return out;
}

static face_item *add_item(np_face *f) {
  if (f->item_count == FACE_MAX_ITEMS)
    return NULL;
  if (f->item_count == f->item_cap) {
    size_t cap = f->item_cap ? f->item_cap * 2 : 256;
    face_item *items = realloc(f->items, cap * sizeof *items);
    if (!items)
      return NULL;
    f->items = items;
    f->item_cap = cap;
  }
  face_item *it = &f->items[f->item_count++];
  memset(it, 0, sizeof *it);
  it->tag = f->cur_tag;
  if ((it->tag == NP_FACE_TAG_KEY_LEGEND || it->tag == NP_FACE_TAG_KEY_FRONT) && f->keys)   /* the key it is printed on (no "when key": key_state unused) */
    it->key = f->key_code[f->keys - 1];
  it->compact_group = f->current_group;
  it->stretch = f->current_stretch;
  return it;
}

/* Decimal integers only, with a uint32_t range even on 32-bit hosts. */
static bool texture_uint(const char *s, uint32_t max, uint32_t *out) {
  uint64_t value = 0;
  if (!*s)
    return false;
  for (; *s; s++) {
    if (*s < '0' || *s > '9')
      return false;
    value = value * 10 + (*s - '0');
    if (value > max)
      return false;
  }
  *out = (uint32_t)value;
  return true;
}

/* Bhaskara's sine approximation on [0, 180], rounded to fixed point. */
static int texture_sin(int degrees) {
  int product = degrees * (180 - degrees);
  int denominator = 40500 - product;
  return (16384 * product + denominator / 2) / denominator;
}

/* Light samples in row-major order, one hexadecimal byte per grid point. */
static bool light_grid(parse_ctx *c, np_face_texture *texture, char **t, int n, int *j) {
  uint32_t columns, rows;
  if (*j + 3 >= n || !texture_uint(t[*j + 1], 256, &columns) || columns < 2 ||
      !texture_uint(t[*j + 2], 256, &rows) || rows < 2)
    return fail(c, "light-grid dimensions must be 2..256");
  const char *hex = t[*j + 3];
  size_t size = columns * rows;
  if (strlen(hex) != 2 * size)
    return fail(c, "light-grid needs one hexadecimal byte per sample");
  texture->light = malloc(size);
  if (!texture->light) return fail(c, "out of memory");
  for (size_t k = 0; k < size; k++) {
    char pair[] = {hex[2*k], hex[2*k+1], 0};
    if (!isxdigit((unsigned char)pair[0]) || !isxdigit((unsigned char)pair[1]))
      return fail(c, "invalid light-grid sample");
    texture->light[k] = (unsigned char)strtoul(pair, NULL, 16);
  }
  texture->columns = columns;
  texture->rows = rows;
  *j += 4;
  return true;
}

static bool texture_clause(parse_ctx *c, np_face *f, np_face_texture *texture,
                           char **t, int n, int *i) {
  if (texture->kind || *i + 1 >= n)
    return fail(c, "expected one texture modifier");
  int j = *i + 1;
  if (!strcmp(t[j], "sheen"))
    texture->kind = NP_FACE_TEXTURE_SHEEN;
  else if (!strcmp(t[j], "brushed"))
    texture->kind = NP_FACE_TEXTURE_BRUSHED;
  else if (!strcmp(t[j], "grain"))
    texture->kind = NP_FACE_TEXTURE_GRAIN;
  else
    return fail(c, "unknown texture kind");
  j++;
  if (texture->kind == NP_FACE_TEXTURE_BRUSHED) {
    uint32_t angle;
    if (j >= n || !texture_uint(t[j++], 179, &angle))
      return fail(c, "brushed texture angle must be an integer from 0 to 179");
    texture->nx = -texture_sin((int)angle);
    texture->ny = angle <= 90 ? texture_sin(90 - (int)angle)
                             : -texture_sin((int)angle - 90);
  }
  uint32_t strength, scale;
  if (j + 2 >= n || !texture_uint(t[j], 32, &strength) ||
      !texture_uint(t[j + 1], 32, &scale) ||
      scale < (texture->kind == NP_FACE_TEXTURE_GRAIN ? 4u : 1u) ||
      !texture_uint(t[j + 2], UINT32_MAX, &texture->seed))
    return fail(c, "bad texture strength, scale or seed");
  texture->strength = (int)strength;
  texture->scale = (int)scale;
  j += 3;
  if (texture->kind == NP_FACE_TEXTURE_GRAIN && j < n && t[j][0] >= '0' && t[j][0] <= '9') {
    uint32_t density;
    if (!texture_uint(t[j++], 12, &density))
      return fail(c, "bad grain texture density");
    texture->density = (int)density;
  } else if (texture->kind == NP_FACE_TEXTURE_GRAIN && j < n && !strcmp(t[j], "adaptive")) {
    texture->adaptive_height = -1;
    texture->density = 6;
    j++;
  }
  if (texture->kind == NP_FACE_TEXTURE_SHEEN && j < n && !strcmp(t[j], "signed")) {
    uint32_t density;
    if (++j >= n || !texture_uint(t[j++], 256, &density))
      return fail(c, "signed sheen density must be 0..256");
    texture->signed_sheen = true;
    texture->speckles = density;
    if (j < n && !strcmp(t[j], "fade-height")) {
      uint32_t height;
      if (++j >= n || !texture_uint(t[j++], NP_FACE_MAX_SIZE, &height) || !height)
        return fail(c, "invalid signed sheen fade-height");
      texture->fade_height = (int)height;
    }
    if (j < n && !strcmp(t[j], "light-grid") && !light_grid(c, texture, t, n, &j))
      return false;
  }
  bool metal = texture->kind == NP_FACE_TEXTURE_BRUSHED || texture->kind == NP_FACE_TEXTURE_SHEEN;
  bool explicit_phase = metal && j < n && !strcmp(t[j], "phase");
  if (explicit_phase) {
    if (++j >= n || (strcmp(t[j], "item") && strcmp(t[j], "shared")))
      return fail(c, "texture phase must be item or shared");
    texture->item_phase = !strcmp(t[j++], "item");
  } else {
    texture->item_phase = metal && FACE_ITEM_PHASE && !texture->signed_sheen;
  }
  if (explicit_phase || texture->signed_sheen ||
      (FACE_SHEEN_SSE2 && texture->kind == NP_FACE_TEXTURE_SHEEN))
    f->precise_layout = f->dense_grain = true;
  if (texture->density && FACE_GRAIN_LAYOUT_SSE2)
    f->precise_layout = f->dense_grain = true;
  *i = j;
  return true;
}

/* Optional "name value..." clauses after a rect/ellipse. "uniform AX AY"
 * keeps the shape's proportions when the face is stretched: it scales by the
 * smaller axis scale about the anchor (AX, AY), which maps like any point, as
 * text does about its own anchor. The HP logo's frame, halves and disc take
 * it, so they stay true to the round roundel. */
static bool paint_clauses(parse_ctx *c, np_face *f, face_item *it, char **t,
                          int n, int i, bool allow_radius) {
  bool has_fill = false;
  while (i < n) {
    if (allow_radius && !strcmp(t[i], "radius") && i + 1 < n) {
      if (!number(t[i + 1], 0, FACE_MAX_DESIGN, &it->radius))
        return fail(c, "bad radius");
      i += 2;
    } else if (!strcmp(t[i], "fill") && i + 1 < n) {
      if (!color(f, t[i + 1], &it->fill))
        return fail(c, "unknown fill colour");
      has_fill = true;
      it->gradient = false;
      i += 2;
    } else if (!strcmp(t[i], "gradient") && i + 2 < n) {
      if (!color(f, t[i + 1], &it->fill) || !color(f, t[i + 2], &it->fill2))
        return fail(c, "unknown gradient colour");
      has_fill = true;
      it->gradient = true;
      i += 3;
      /* Saturn: the direction, for a shading that runs sideways; top to bottom without it */
      if (i < n && (!strcmp(t[i], "horizontal") || !strcmp(t[i], "vertical"))) {
        it->horizontal = t[i][0] == 'h';
        i++;
      }
    } else if (!strcmp(t[i], "texture")) {
      if (!texture_clause(c, f, &it->texture, t, n, &i))
        return false;
    } else if (!strcmp(t[i], "uniform") && i + 2 < n && !it->uniform) {
      if (!number(t[i + 1], -FACE_MAX_DESIGN, FACE_MAX_DESIGN, &it->ux) ||
          !number(t[i + 2], -FACE_MAX_DESIGN, FACE_MAX_DESIGN, &it->uy))
        return fail(c, "bad uniform anchor");
      it->uniform = true;
      i += 3;
    } else if (!strcmp(t[i], "stroke") && i + 2 < n) {
      if (!color(f, t[i + 1], &it->stroke) ||
          !number(t[i + 2], 0, FACE_MAX_DESIGN, &it->width))
        return fail(c, "bad stroke");
      i += 3;
    } else
      return fail(c, "unknown clause");
  }
  if (it->texture.kind && !has_fill)
    return fail(c, "texture needs a fill or gradient");
  if (!it->fill && !it->gradient && !it->stroke && !it->texture.kind)
    return fail(c, "shape needs fill, gradient or stroke");
  return true;
}

static bool box4(char **t, double *x, double *y, double *w, double *h) {
  return number(t[0], -FACE_MAX_DESIGN, FACE_MAX_DESIGN, x) &&
         number(t[1], -FACE_MAX_DESIGN, FACE_MAX_DESIGN, y) &&
         number(t[2], 0, FACE_MAX_DESIGN, w) && number(t[3], 0, FACE_MAX_DESIGN, h);
}

static bool parse_point_anchor(char **t, const bool *quoted, point_anchor *anchor) {
  anchor->use_x = strcmp(t[0], "-") != 0;
  anchor->use_y = strcmp(t[1], "-") != 0;
  return !quoted[0] && !quoted[1] &&
         (!anchor->use_x || number(t[0], -FACE_MAX_DESIGN, FACE_MAX_DESIGN, &anchor->x)) &&
         (!anchor->use_y || number(t[1], -FACE_MAX_DESIGN, FACE_MAX_DESIGN, &anchor->y));
}

/* The switch declared as number n, or -1. */
static int switch_index(const np_face *f, int n) {
  for (int i = 0; i < f->switches; i++)
    if (f->sw_number[i] == n)
      return i;
  return -1;
}

/* Saturn: the key declared with code code, or -1. */
static int key_index(const np_face *f, int code) {
  for (int i = 0; i < f->keys; i++)
    if (f->key_code[i] == code)
      return i;
  return -1;
}

/* "M X Y", "L X Y", "Q CX CY X Y" and "C C1X C1Y C2X C2Y X Y" commands from
 * t[i..n) onto path it (traced lettering, filled; the cubic
 * is for SVG paths). The first must be M. */
#define FACE_MAX_PATH 65536
static bool path_commands(parse_ctx *c, face_item *it, char **t, int i, int n) {
  while (i < n) {
    int type = !strcmp(t[i], "M") ? NP_FACE_PATH_MOVE : !strcmp(t[i], "L") ? NP_FACE_PATH_LINE
             : !strcmp(t[i], "Q") ? NP_FACE_PATH_QUAD : !strcmp(t[i], "C") ? NP_FACE_PATH_CUBIC : 0;
    int need = type == NP_FACE_PATH_CUBIC ? 6 : type == NP_FACE_PATH_QUAD ? 4 : 2;
    if (!type || i + need >= n)
      return fail(c, "path takes M X Y, L X Y, Q CX CY X Y and C C1X C1Y C2X C2Y X Y");
    if (!it->path_count && type != NP_FACE_PATH_MOVE)
      return fail(c, "a path starts with M");
    if (it->path_count == it->path_cap) {
      int cap = it->path_cap ? it->path_cap * 2 : 64;
      np_face_path_vertex *p;
      if (cap > FACE_MAX_PATH || !(p = realloc(it->path, (size_t)cap * sizeof *p)))
        return fail(c, "path too long");
      it->path = p;
      it->path_cap = cap;
    }
    np_face_path_vertex *v = &it->path[it->path_count];
    double a[6];
    for (int k = 0; k < need; k++)
      if (!number(t[i + 1 + k], -FACE_MAX_DESIGN, FACE_MAX_DESIGN, &a[k]))
        return fail(c, "bad path coordinate");
    v->type = type;
    v->cx = v->cy = v->cx1 = v->cy1 = 0;
    if (type == NP_FACE_PATH_CUBIC) {
      v->cx = a[0]; v->cy = a[1]; v->cx1 = a[2]; v->cy1 = a[3]; v->x = a[4]; v->y = a[5];
    } else if (type == NP_FACE_PATH_QUAD) {
      v->cx = a[0]; v->cy = a[1]; v->x = a[2]; v->y = a[3];
    } else {
      v->x = a[0]; v->y = a[1];
    }
    it->path_count++;
    i += 1 + need;
  }
  return true;
}

/* An anchor applies to the commands on one source line. */
static bool anchored_path_commands(parse_ctx *c, face_item *it, char **t, bool *q, int i, int n) {
  if (i == n || strcmp(t[i], "anchor"))
    return path_commands(c, it, t, i, n);
  point_anchor anchor = {0};
  if (i + 3 >= n || q[i] || it->uniform || it->stretch.active || it->when_key || it->when ||
      !parse_point_anchor(t + i + 1, q + i + 1, &anchor) || (!anchor.use_x && !anchor.use_y))
    return fail(c, "expected anchor AX AY COMMANDS on a per-axis path");
  int start = it->path_count;
  if (!path_commands(c, it, t, i + 3, n))
    return false;
  if (it->path_anchor_count == it->path_anchor_cap) {
    int cap = it->path_anchor_cap ? it->path_anchor_cap * 2 : 8;
    path_anchor_span *spans = realloc(it->path_anchors, (size_t)cap * sizeof *spans);
    if (!spans)
      return fail(c, "too many path anchors");
    it->path_anchors = spans;
    it->path_anchor_cap = cap;
  }
  it->path_anchors[it->path_anchor_count++] = (path_anchor_span){anchor, start, it->path_count};
  return true;
}

static int group_index(const np_face *f, const char *name) {
  for (int i = 1; i <= f->group_count; i++)
    if (!strcmp(f->groups[i].name, name))
      return i;
  return 0;
}

static bool compact_directive(parse_ctx *c, np_face *f, char **t, bool *q, int n) {
  for (int i = 1; i < n; i++)
    if (q[i])
      return fail(c, "compact directive fields must be unquoted");
  if (!strcmp(t[0], "compact-group") && n == 2) {
    if (!strcmp(t[1], "none")) {
      f->current_group = 0;
      return true;
    }
    if (!*t[1] || strlen(t[1]) >= sizeof f->groups[0].name)
      return fail(c, "bad compact group name");
    for (const unsigned char *p = (const unsigned char *)t[1]; *p; p++)
      if (!isalnum(*p) && *p != '-' && *p != '_')
        return fail(c, "bad compact group name");
    int i = group_index(f, t[1]);
    if (!i) {
      if (f->group_count == FACE_MAX_COMPACT_GROUPS)
        return fail(c, "too many compact groups");
      i = ++f->group_count;
      strcpy(f->groups[i].name, t[1]);
    }
    f->current_group = i;
    return true;
  }
  if (!strcmp(t[0], "compact-collapse") && n == 4) {
    int axis = !strcmp(t[1], "x") ? 0 : !strcmp(t[1], "y") ? 1 : -1;
    double start, length;
    if (axis < 0 || f->collapse[axis].line ||
        !number(t[2], 0, FACE_MAX_DESIGN, &start) ||
        !number(t[3], 0.01, FACE_MAX_DESIGN, &length))
      return fail(c, "compact-collapse x|y START LENGTH (once per axis)");
    f->collapse[axis] = (compact_band){start, length, c->line};
    return true;
  }
  bool hide = !strcmp(t[0], "compact-hide");
  if ((hide && n == 2) || (!strcmp(t[0], "compact-move") && n == 4)) {
    int i = group_index(f, t[1]);
    if (!i)
      return fail(c, "unknown compact group '%s'", t[1]);
    compact_group *g = &f->groups[i];
    if (g->action_line)
      return fail(c, "duplicate compact action for '%s'", t[1]);
    if (!hide && (!number(t[2], -FACE_MAX_DESIGN, FACE_MAX_DESIGN, &g->dx) ||
                  !number(t[3], -FACE_MAX_DESIGN, FACE_MAX_DESIGN, &g->dy)))
      return fail(c, "compact-move NAME DX DY");
    g->hide = hide;
    g->action_line = c->line;
    return true;
  }
  return fail(c, "unknown compact directive or wrong number of fields");
}

/* Decimal coordinates are stored as doubles. Two sums at the same design
 * edge may differ by roundoff, including when x87 spills just one sum. */
static bool edge_exceeds(double edge, double limit) {
  return edge - limit > 4 * DBL_EPSILON * fmax(1.0, fmax(edge, limit));
}

static bool statement(parse_ctx *c, np_face *f, char **t, bool *q, int n,
                      bool *have_version, bool *have_size) {
  const char *k = t[0];
  if (q[0])
    return fail(c, "statement keyword expected");
  if (f->current_group && (!strcmp(k, "switch") || !strcmp(k, "switchlabel") ||
      !strcmp(k, "paper") || !strcmp(k, "paperbutton") ||
      (!strcmp(k, "when") && n >= 2 && strcmp(t[1], "key"))))
    return fail(c, "this statement cannot belong to a compact group");
  if (*have_size && !strcmp(k, "switch") && (n == 8 || n == 13)) {
    double num, positions, def;
    int i = f->switches;
    if (i == NP_FACE_MAX_SWITCHES || !number(t[1], 0, NP_FACE_MAX_SWITCHES - 1, &num) ||
        num != floor(num) || !box4(t + 2, &f->swx[i], &f->swy[i], &f->sww[i], &f->swh[i]) ||
        f->sww[i] < 2 || f->swh[i] < 2 || !number(t[6], 2, NP_FACE_MAX_POSITIONS, &positions) ||
        positions != floor(positions) || !number(t[7], 0, positions - 1, &def) || def != floor(def) ||
        (n == 13 && (strcmp(t[8], "area") || !box4(t + 9, &f->sax[i], &f->say[i], &f->saw[i], &f->sah[i]))))
      return fail(c, "switch N X Y W H POSITIONS DEFAULT [area X Y W H]");
    if (n == 8) {                       /* the area is the box */
      f->sax[i] = f->swx[i]; f->say[i] = f->swy[i]; f->saw[i] = f->sww[i]; f->sah[i] = f->swh[i];
    }
    if (switch_index(f, (int)num) >= 0)
      return fail(c, "duplicate switch");
    if (f->swx[i] < 0 || f->swy[i] < 0 || edge_exceeds(f->swx[i] + f->sww[i], f->w) ||
        edge_exceeds(f->swy[i] + f->swh[i], f->h) || f->sax[i] < 0 || f->say[i] < 0 ||
        edge_exceeds(f->sax[i] + f->saw[i], f->w) || edge_exceeds(f->say[i] + f->sah[i], f->h))
      return fail(c, "switch outside the face");
    if (f->sax[i] > f->swx[i] || f->say[i] > f->swy[i] || edge_exceeds(f->swx[i] + f->sww[i], f->sax[i] + f->saw[i]) ||
        edge_exceeds(f->swy[i] + f->swh[i], f->say[i] + f->sah[i]))
      return fail(c, "a switch's area must hold its box");
    f->sw_number[i] = (int)num;
    f->sw_positions[i] = (int)positions;
    f->sw_default[i] = (int)def;
    if (f->stretch_controls)
      f->switch_stretch[i] = f->current_stretch;
    f->switches++;
    return true;
  }
  if (*have_size && !strcmp(k, "switchlabel") && n == 7) {
    double num, pos;
    int at = f->labels;
    if (at == NP_FACE_MAX_SWITCHES * NP_FACE_MAX_POSITIONS)
      return fail(c, "too many switchlabel statements");
    if (!number(t[1], 0, NP_FACE_MAX_SWITCHES - 1, &num) || num != floor(num) ||
        !number(t[2], 0, NP_FACE_MAX_POSITIONS - 1, &pos) || pos != floor(pos))
      return fail(c, "switchlabel N P X Y W H");
    if (!box4(t + 3, &f->lbl_x[at], &f->lbl_y[at], &f->lbl_w[at], &f->lbl_h[at]) ||
        f->lbl_w[at] < 1 || f->lbl_h[at] < 1)
      return fail(c, "switchlabel N P X Y W H");
    if (f->lbl_x[at] < 0 || f->lbl_y[at] < 0 ||
        f->lbl_x[at] + f->lbl_w[at] > f->w || f->lbl_y[at] + f->lbl_h[at] > f->h)
      return fail(c, "switchlabel outside the face");
    f->lbl_n[at] = (int)num;
    f->lbl_p[at] = (int)pos;
    if (f->stretch_controls)
      f->label_stretch[at] = f->current_stretch;
    f->labels++;
    return true;
  }
  if (*have_size && !strcmp(k, "when") && n >= 6 && !strcmp(t[1], "key")) {
    /* Saturn: "when key CODE STATE item": the item is drawn only while key CODE
     * is pressed (STATE 1) or is not (0). The key must be declared first, with
     * a cover that holds the item: that is checked at the end of np_face_load,
     * when the fonts are there to measure text. */
    double code, pos;
    int i = number(t[2], -FACE_MAX_KEY_CODE, FACE_MAX_KEY_CODE, &code) && code == floor(code)
                ? key_index(f, (int)code) : -1;
    if (i < 0)
      return fail(c, "when key CODE STATE: key CODE must be declared first");
    if (!number(t[3], 0, 1, &pos) || pos != floor(pos))
      return fail(c, "when key CODE STATE: STATE is 0 (up) or 1 (down)");
    if (q[4] || (strcmp(t[4], "rect") && strcmp(t[4], "ellipse") && strcmp(t[4], "line") &&
                 strcmp(t[4], "text") && strcmp(t[4], "path")))
      return fail(c, "when key takes a rect, ellipse, line, text or path");
    if (!f->key_cover[i][2])
      return fail(c, "a key with a when key item needs cover X Y W H");
    size_t before = f->item_count;
    if (!statement(c, f, t + 4, q + 4, n - 4, have_version, have_size))
      return false;
    if (f->item_count != before + 1)
      return fail(c, "when key takes one drawing statement");
    face_item *it = &f->items[before];
    if (it->line_anchored || it->path_anchor_count)
      return fail(c, "point anchors require unconditional artwork");
    if (it->compact_group && it->compact_group != f->key_group[i])
      return fail(c, "when key artwork must use its key's compact group");
    it->compact_group = f->key_group[i];
    if (f->key_stretch[i].active)
      it->stretch = f->key_stretch[i];
    it->when_key = true;
    it->key = (int)code;
    it->key_state = (int)pos;
    if (pos == 1)
      f->key_down[i] = true;
    it->line = c->line;
    return true;
  }
  if (*have_size && !strcmp(k, "when") && n >= 4) {
    double num, pos;
    int i = number(t[1], 0, NP_FACE_MAX_SWITCHES - 1, &num) && num == floor(num)
                ? switch_index(f, (int)num) : -1;
    if (i < 0)
      return fail(c, "when N P: switch N must be declared first");
    if (!number(t[2], 0, f->sw_positions[i] - 1, &pos) || pos != floor(pos))
      return fail(c, "when N P: no such position");
    if (q[3] || (strcmp(t[3], "rect") && strcmp(t[3], "ellipse") && strcmp(t[3], "line")))
      return fail(c, "when N P takes a rect, ellipse or line");
    size_t before = f->item_count;
    if (!statement(c, f, t + 3, q + 3, n - 3, have_version, have_size))
      return false;
    if (f->item_count != before + 1)
      return fail(c, "when N P takes one drawing statement");
    face_item *it = &f->items[before];
    if (it->line_anchored)
      return fail(c, "line anchors require an unconditional line");
    /* Only the switch's area is repainted when it moves: the item must lie in it. */
    double x0 = it->w < 0 ? it->x + it->w : it->x, x1 = it->w < 0 ? it->x : it->x + it->w;
    double y0 = it->h < 0 ? it->y + it->h : it->y, y1 = it->h < 0 ? it->y : it->y + it->h;
    double pad = it->kind == NP_FACE_LINE ? it->width / 2 : 0;
    if (x0 - pad < f->sax[i] || y0 - pad < f->say[i] || x1 + pad > f->sax[i] + f->saw[i] ||
        y1 + pad > f->say[i] + f->sah[i])
      return fail(c, "a when item must lie inside its switch's area");
    it->when = (int)num + 1;
    it->when_position = (int)pos;
    if (f->switch_stretch[i].active)
      it->stretch = f->switch_stretch[i];
    return true;
  }
  if (!*have_version) {
    if (strcmp(k, "face") || n != 2 || strcmp(t[1], "1"))
      return fail(c, "first statement must be: face 1");
    *have_version = true;
    return true;
  }
  if (!strcmp(k, "size") && n == 3) {
    if (*have_size || !number(t[1], 16, FACE_MAX_DESIGN, &f->w) ||
        !number(t[2], 16, FACE_MAX_DESIGN, &f->h))
      return fail(c, "bad or duplicate size");
    *have_size = true;
    return true;
  }
  if (!*have_size)
    return fail(c, "size must follow face 1");
  if (!strncmp(k, "compact-", 8))
    return compact_directive(c, f, t, q, n);
  if (!strcmp(k, "overlay-scale") && n == 2) {
    if (f->overlay_scale || !number(t[1], 0.1, 10, &f->overlay_scale))
      return fail(c, "bad or duplicate overlay scale");
    return true;
  }
  if (!strcmp(k, "aspect")) {
    if (n == 2 && !strcmp(t[1], "free")) {
      f->amin = 0;
      f->amax = HUGE_VAL;
      return true;
    }
    if (n != 3)
      return fail(c, "aspect MIN MAX or aspect free");
    if (!number(t[1], 0.1, 10, &f->amin) || !number(t[2], f->amin, 10, &f->amax) ||
        f->amin > 1 || f->amax < 1)
      return fail(c, "aspect must be MIN <= 1 <= MAX");
    return true;
  }
  if (!strcmp(k, "color") && n == 3) {
    if (f->colors == FACE_MAX_COLORS || strlen(t[1]) >= 32 || t[1][0] == '#')
      return fail(c, "bad colour name or too many colours");
    for (int i = 0; i < f->colors; i++)
      if (!strcmp(f->color_name[i], t[1]))
        return fail(c, "duplicate colour name");
    if (!hex_color(t[2], &f->color_value[f->colors]))
      return fail(c, "colour must be #RRGGBB or #RRGGBBAA");
    strcpy(f->color_name[f->colors++], t[1]);
    return true;
  }
  if (!strcmp(k, "background") && n == 2)
    return color(f, t[1], &f->background) ? true : fail(c, "unknown colour");
  if (!strcmp(k, "matrix") && n == 3) {
    /* Saturn: the display is a dot matrix of COLS x ROWS dots that fills the
     * display rectangle; a dot takes W / COLS x H / ROWS design pixels, whole
     * numbers (the Zoomxy of a Saturn KML). */
    double cols, rows;
    if (f->cols || !f->has_display || !number(t[1], 1, 1024, &cols) || cols != floor(cols) ||
        !number(t[2], 1, 1024, &rows) || rows != floor(rows))
      return fail(c, "matrix COLS ROWS (once, after display)");
    if (fmod(f->dw, cols) != 0 || fmod(f->dh, rows) != 0 || f->dw / cols < 1 || f->dh / rows < 1)
      return fail(c, "matrix COLS ROWS must divide the display into whole pixels");
    f->cols = (int)cols;
    f->rows = (int)rows;
    return true;
  }
  if (!strcmp(k, "compact") && n == 5) {
    /* Saturn: the view without the bezel: this rectangle, the display and the
     * keyboard. np_face_set_compact() resolves it in place of the whole face. */
    if (f->has_compact || !box4(t + 1, &f->cx, &f->cy, &f->cw2, &f->ch2) || f->cw2 < 16 || f->ch2 < 16)
      return fail(c, "compact X Y W H (once)");
    if (f->cx < 0 || f->cy < 0 || f->cx + f->cw2 > f->w || f->cy + f->ch2 > f->h)
      return fail(c, "compact outside the face");
    f->has_compact = true;
    return true;
  }
  if (!strcmp(k, "font") && n == 3 && q[2]) {
    int w = weight(t[1]);
    if (w < 0)
      return fail(c, "font must be regular, bold, medium or book");
    if (f->font[w])
      return fail(c, "duplicate font");
    if (!(f->font[w] = sibling(c->path, t[2])))
      return fail(c, "font must be a plain file name beside the face");
    return true;
  }
  if (!strcmp(k, "stretch-rounding")) {
    if (n != 2 || q[1] || (strcmp(t[1], "natural") && strcmp(t[1], "exact")))
      return fail(c, "stretch-rounding natural or exact");
    f->exact_stretch = !strcmp(t[1], "exact");
    return true;
  }
  if (!strcmp(k, "stretch-controls") && n == 1) {
    f->stretch_controls = true;
    return true;
  }
  if (!strcmp(k, "stretch-anchor")) {
    stretch_anchor *anchor = &f->current_stretch;
    if (n == 2 && !q[1] && !strcmp(t[1], "none")) {
      anchor->active = false;
      return true;
    }
    if (n < 3 || q[1] || q[2] ||
        !number(t[1], -FACE_MAX_DESIGN, FACE_MAX_DESIGN, &anchor->x) ||
        !number(t[2], -FACE_MAX_DESIGN, FACE_MAX_DESIGN, &anchor->y))
      return fail(c, "expected stretch-anchor X Y or stretch-anchor none");
    anchor->active = true;
    anchor->compact_x = anchor->x;
    anchor->compact_y = anchor->y;
    anchor->destination_x = false;
    if (n == 3) return true;
    if (n == 5 && !q[3] && !strcmp(t[3], "compact-x")) {
      anchor->destination_x = true;
    } else if (n != 6 || q[3] || strcmp(t[3], "compact") || q[5] ||
               !number(t[5], -FACE_MAX_DESIGN, FACE_MAX_DESIGN, &anchor->compact_y)) {
      return fail(c, "expected stretch-anchor X Y [compact X Y or compact-x X]");
    }
    if (q[4] || !number(t[4], -FACE_MAX_DESIGN, FACE_MAX_DESIGN, &anchor->compact_x))
      return fail(c, "expected a compact coordinate after stretch-anchor X Y");
    return true;
  }
  if (!strcmp(k, "tag") && n == 2) {
    static const char *const names[] = {"none", "frame", "panel", "legend", "display-frame", "overlay-up",
                                        "overlay-down", "key-legend", "wordmark", "key-front"};
    for (size_t i = 0; i < sizeof names / sizeof names[0]; i++)
      if (!strcmp(t[1], names[i])) {
        f->cur_tag = i;
        return true;
      }
    return fail(c, "unknown face tag");
  }
  if ((!strcmp(k, "rect") || !strcmp(k, "ellipse")) && n >= 5) {
    face_item *it = add_item(f);
    if (!it)
      return fail(c, "too many items");
    it->kind = k[0] == 'r' ? NP_FACE_RECT : NP_FACE_ELLIPSE;
    if (!box4(t + 1, &it->x, &it->y, &it->w, &it->h))
      return fail(c, "bad rectangle");
    return paint_clauses(c, f, it, t, n, 5, it->kind == NP_FACE_RECT);
  }
  /* "path COLOUR [texture ...] [uniform AX AY] CMD...", continued by "path+ CMD..." lines
   * (a line holds 64 tokens): a filled outline, nonzero winding. */
  if (!strcmp(k, "path") && n >= 2) {
    face_item *it = add_item(f);
    if (!it)
      return fail(c, "too many items");
    it->kind = NP_FACE_PATH;
#ifdef NP_FACE_ALPHA_SURROUND
    /* The HP-01 draws its silhouette by masking its rectangular stock. */
    if (!strcmp(t[1], "letterbox"))
      it->fill = NP_FACE_CUTOUT;
    else
#endif
    if (!color(f, t[1], &it->fill))
      return fail(c, "unknown path colour");
    int i = 2;
    if (i < n && !strcmp(t[i], "texture") && !texture_clause(c, f, &it->texture, t, n, &i))
      return false;
    if (i < n && !strcmp(t[i], "uniform")) {
      if (i + 2 >= n || !number(t[i + 1], -FACE_MAX_DESIGN, FACE_MAX_DESIGN, &it->ux) ||
          !number(t[i + 2], -FACE_MAX_DESIGN, FACE_MAX_DESIGN, &it->uy))
        return fail(c, "bad uniform anchor");
      it->uniform = true;
      i += 3;
    }
    return anchored_path_commands(c, it, t, q, i, n);
  }
  if (!strcmp(k, "path+") && n >= 2) {
    face_item *it = f->item_count ? &f->items[f->item_count - 1] : NULL;
    if (!it || it->kind != NP_FACE_PATH)
      return fail(c, "path+ continues a path");
    if (f->current_group && f->current_group != it->compact_group)
      return fail(c, "path+ must use the path's compact group");
    return anchored_path_commands(c, it, t, q, 1, n);
  }
  if (!strcmp(k, "line") && (n == 7 || n == 10 || n == 12)) {
    face_item *it = add_item(f);
    double x1, y1, x2, y2;
    if (!it)
      return fail(c, "too many items");
    it->kind = NP_FACE_LINE;
    if (!number(t[1], -FACE_MAX_DESIGN, FACE_MAX_DESIGN, &x1) ||
        !number(t[2], -FACE_MAX_DESIGN, FACE_MAX_DESIGN, &y1) ||
        !number(t[3], -FACE_MAX_DESIGN, FACE_MAX_DESIGN, &x2) ||
        !number(t[4], -FACE_MAX_DESIGN, FACE_MAX_DESIGN, &y2) ||
        !number(t[5], 0.01, 256, &it->width) || !color(f, t[6], &it->fill))
      return fail(c, "line X1 Y1 X2 Y2 WIDTH COLOUR [uniform AX AY]");
    it->x = x1; it->y = y1; it->w = x2 - x1; it->h = y2 - y1;
    if (n == 10) {      /* traced script keeps its shape */
      if (strcmp(t[7], "uniform") ||
          !number(t[8], -FACE_MAX_DESIGN, FACE_MAX_DESIGN, &it->ux) ||
          !number(t[9], -FACE_MAX_DESIGN, FACE_MAX_DESIGN, &it->uy))
        return fail(c, "line X1 Y1 X2 Y2 WIDTH COLOUR [uniform AX AY]");
      it->uniform = true;
    } else if (n == 12) {
      if (q[7] || strcmp(t[7], "anchors") || it->stretch.active ||
          !parse_point_anchor(t + 8, q + 8, &it->line_anchor[0]) ||
          !parse_point_anchor(t + 10, q + 10, &it->line_anchor[1]))
        return fail(c, "expected line X1 Y1 X2 Y2 WIDTH COLOUR anchors AX1 AY1 AX2 AY2");
      it->line_anchored = true;
    }
    return true;
  }
  if (!strcmp(k, "text") && n >= 7 && n <= 13 && q[n - 1]) {
    face_item *it = add_item(f);
    if (!it)
      return fail(c, "too many items");
    it->kind = NP_FACE_TEXT;
    if (!number(t[1], -FACE_MAX_DESIGN, FACE_MAX_DESIGN, &it->x) ||
        !number(t[2], -FACE_MAX_DESIGN, FACE_MAX_DESIGN, &it->y) ||
        !number(t[3], 1, 512, &it->size) || !color(f, t[4], &it->fill))
      return fail(c, "text X Y SIZE COLOUR ALIGN [bold|medium] [yscale FACTOR] [uniform AX AY] \"TEXT\"");
    if (!strcmp(t[5], "left")) it->align = NP_FACE_ALIGN_LEFT;
    else if (!strcmp(t[5], "center")) it->align = NP_FACE_ALIGN_CENTER;
    else if (!strcmp(t[5], "right")) it->align = NP_FACE_ALIGN_RIGHT;
    else return fail(c, "align must be left, center or right");
    int i = 6;
    it->bold = NP_FACE_REGULAR;
    if (i < n - 1 && weight(t[i]) >= 1)
      it->bold = weight(t[i++]);
    it->yscale = 1;
    if (i < n - 1 && !strcmp(t[i], "yscale")) {
      if (i + 1 >= n - 1 || !number(t[i + 1], 0.25, 4, &it->yscale))
        return fail(c, "bad text yscale (expected 0.25 to 4)");
      i += 2;
    }
    if (i < n - 1 && !strcmp(t[i], "uniform")) {
      /* The anchor (X, Y) is placed at s about (AX, AY), which maps like a
       * point: the pieces of one legend, sharing (AX, AY), keep their
       * spacing at any stretch. */
      if (i + 2 >= n - 1 || !number(t[i + 1], -FACE_MAX_DESIGN, FACE_MAX_DESIGN, &it->ux) ||
          !number(t[i + 2], -FACE_MAX_DESIGN, FACE_MAX_DESIGN, &it->uy))
        return fail(c, "bad uniform anchor");
      it->uniform = true;
      i += 3;
    }
    if (i != n - 1)
      return fail(c, "expected optional weight, yscale, and uniform clauses in that order");
    if (!*t[n - 1] || strlen(t[n - 1]) > 256 || !(it->text = dup_text(t[n - 1])))
      return fail(c, "text must be 1-256 bytes");
    return true;
  }
  if (!strcmp(k, "key")) {
    double code;
    if (f->keys == NP_FACE_MAX_KEYS)
      return fail(c, "too many keys");
    int i = f->keys;
    double *shade = f->key_cover[i];
    f->key_travel[i].dy = -5; /* A pressed cap moves up by default. */
    if ((n != 6 && n != 11 && n != 13 && n != 14) ||
        !number(t[1], -FACE_MAX_KEY_CODE, FACE_MAX_KEY_CODE, &code) || code != floor(code) ||
        !box4(t + 2, &f->kx[i], &f->ky[i], &f->kw[i], &f->kh[i]) ||
        f->kw[i] < 1 || f->kh[i] < 1 ||
        (n >= 11 && (strcmp(t[6], "cover") ||
                     !box4(t + 7, shade, shade + 1, shade + 2, shade + 3) ||
                     shade[2] < 1 || shade[3] < 1)) ||
        (n >= 13 && (strcmp(t[11], "travel") ||
                     !number(t[n - 1], -FACE_MAX_DESIGN, FACE_MAX_DESIGN, &f->key_travel[i].dy))) ||
        (n == 14 && !number(t[12], -FACE_MAX_DESIGN, FACE_MAX_DESIGN, &f->key_travel[i].dx)))
      return fail(c, "key CODE X Y W H [cover X Y W H [travel [DX] DY]]");
    for (int j = 0; j < i; j++)
      if (f->key_code[j] == (int)code)
        return fail(c, "duplicate key code");
    f->key_group[i] = f->current_group;
    if (f->stretch_controls)
      f->key_stretch[i] = f->current_stretch;
    f->key_code[i] = (int)code;
    f->keys++;
    return true;
  }
  if (!strcmp(k, "paper") && (n == 5 || n == 6)) {
    if (f->has_paper || !box4(t + 1, &f->px, &f->py, &f->pw, &f->ph) ||
        f->pw < 8 || f->ph < 8 || (n == 6 && strcmp(t[5], "after-print")))
      return fail(c, "paper X Y W H [after-print] (once)");
    f->has_paper = true;
    f->paper_after_print = n == 6;
    return true;
  }
  if (!strcmp(k, "printhead")) {
    if (n == 2 && !strcmp(t[1], "end") && f->head.open && f->head.first < f->item_count) {
      f->head.open = false;
      f->head.end = f->item_count;
      return true;
    }
    if (n != 9 || f->head.present ||
        !number(t[1], 0, FACE_MAX_DESIGN, &f->head.ax) ||
        !number(t[2], 0, FACE_MAX_DESIGN, &f->head.ay) ||
        !box4(t + 3, &f->head.x, &f->head.y, &f->head.w, &f->head.h) ||
        !number(t[7], 1, FACE_MAX_DESIGN, &f->head.travel) ||
        !number(t[8], 0, FACE_MAX_DESIGN, &f->head.ink))
      return fail(c, "printhead AX AY X Y W H TRAVEL INK_BOTTOM ... printhead end (once)");
    f->head.present = f->head.open = true;
    f->head.first = f->item_count;
    return true;
  }
  if (!strcmp(k, "paperbutton")) {
    if (f->has_paper_button)
      return fail(c, "duplicate paperbutton");
    if (n == 3 && !strcmp(t[1], "key")) {
      double code;
      int i = number(t[2], -FACE_MAX_KEY_CODE, FACE_MAX_KEY_CODE, &code) && code == floor(code)
                ? key_index(f, (int)code) : -1;
      if (q[1] || q[2] || i < 0 || f->key_group[i])
        return fail(c, "paperbutton key CODE requires a declared key outside compact groups");
      f->paper_button_key = i + 1;
      f->pbx = f->kx[i]; f->pby = f->ky[i];
      f->pbw = f->kw[i]; f->pbh = f->kh[i];
    } else if (n != 5 || !box4(t + 1, &f->pbx, &f->pby, &f->pbw, &f->pbh) ||
               f->pbw < 2 || f->pbh < 2) {
      return fail(c, "paperbutton X Y W H or paperbutton key CODE");
    }
    f->has_paper_button = true;
    return true;
  }
  if (!strcmp(k, "display") && (n == 7 || n == 9 || n == 11)) {
    if (f->has_display || !box4(t + 1, &f->dx, &f->dy, &f->dw, &f->dh) ||
        f->dw < 8 || f->dh < 8 || !color(f, t[5], &f->lcd_bg) ||
        !color(f, t[6], &f->lcd_fg))
      return fail(c, "display X Y W H BG FG (once)");
    f->magnify_left = f->dx;
    f->magnify_right = f->dx + f->dw;
    if (n >= 9 &&
        (!number(t[7], 0, FACE_MAX_DESIGN, &f->magnify_top) ||
         !number(t[8], 1, FACE_MAX_DESIGN, &f->magnify_bottom)))
      return fail(c, "display magnification bounds: TOP BOTTOM");
    if (n == 11 &&
        (!number(t[9], 0, FACE_MAX_DESIGN, &f->magnify_left) ||
         !number(t[10], 1, FACE_MAX_DESIGN, &f->magnify_right)))
      return fail(c, "display magnification bounds: TOP BOTTOM LEFT RIGHT");
    f->display_group = f->current_group;
    f->magnify_stretch = f->current_stretch;
    f->has_display = true;
    return true;
  }
  if (!strcmp(k, "digits") && n == 6) {
    double count;
    if (f->digits || !number(t[1], 1, 15, &count) || count != floor(count) ||
        !number(t[2], -FACE_MAX_DESIGN, FACE_MAX_DESIGN, &f->gx) ||
        !number(t[3], -FACE_MAX_DESIGN, FACE_MAX_DESIGN, &f->gy) ||
        !number(t[4], 2, 512, &f->cw) || !number(t[5], 2, 512, &f->ch))
      return fail(c, "digits COUNT X Y CELLW CELLH (once)");
    f->digits = (int)count;
    return true;
  }
  if (!strcmp(k, "segment") && n >= 8 && (n - 2) % 2 == 0) {
    if (strlen(t[1]) != 1 || t[1][0] < 'a' || t[1][0] >= 'a' + NP_FACE_MAX_SEGMENTS)
      return fail(c, "segment letter a-q");
    int bit = t[1][0] - 'a';
    np_face_polygon *p = &f->seg[bit];
    if (f->has_seg[bit] || (n - 2) / 2 > NP_FACE_MAX_POINTS)
      return fail(c, "duplicate segment or too many points");
    p->count = (n - 2) / 2;
    for (int i = 0; i < p->count; i++)
      if (!number(t[2 + 2 * i], -512, 512, &p->x[i]) ||
          !number(t[3 + 2 * i], -512, 512, &p->y[i]))
        return fail(c, "bad segment point");
    f->has_seg[bit] = true;
    return true;
  }
  /* "sign LETTER": the leftmost digit cell draws its segment g as the segment
   * LETTER, declared before it: the Voyagers' minus sign, a shape of its own, there only. */
  if (!strcmp(k, "sign") && n == 2) {
    if (f->sign_segment || strlen(t[1]) != 1 || t[1][0] < 'a' || t[1][0] >= 'a' + NP_FACE_MAX_SEGMENTS ||
        t[1][0] == 'g' || !f->has_seg[t[1][0] - 'a'])
      return fail(c, "sign LETTER (once, a segment other than g, after its segment line)");
    f->sign_segment = t[1][0] - 'a' + 1;
    return true;
  }
  /* "hole LETTER x y ...": a ring cut from the segment LETTER (after its "segment" line), filled
   * even-odd with the outline (the HP-19C roundel's counters). Old faces have none. */
  if (!strcmp(k, "hole") && n >= 8 && (n - 2) % 2 == 0) {
    if (strlen(t[1]) != 1 || t[1][0] < 'a' || t[1][0] >= 'a' + NP_FACE_MAX_SEGMENTS)
      return fail(c, "hole letter a-q");
    int bit = t[1][0] - 'a';
    np_face_polygon *p = &f->seg[bit];
    if (!f->has_seg[bit] || p->holes == NP_FACE_MAX_HOLES || (n - 2) / 2 > NP_FACE_MAX_POINTS)
      return fail(c, "hole needs its segment first, at most NP_FACE_MAX_HOLES holes, and too many points");
    int h = p->holes, m = (n - 2) / 2;
    p->hole_count[h] = m;
    for (int i = 0; i < m; i++)
      if (!number(t[2 + 2 * i], -512, 512, &p->hole_x[h][i]) ||
          !number(t[3 + 2 * i], -512, 512, &p->hole_y[h][i]))
        return fail(c, "bad hole point");
    p->holes++;
    return true;
  }
  if (!strcmp(k, "annunciator") && n >= 8 && q[n - 1]) {
    double index;
    int i = f->anns;
    /* Saturn: an optional weight before the text ("annunciator N ... bold
     * "TEXT""): the annunciators of a Saturn calculator are LCD segments, drawn
     * heavier than print. N is 0..NP_FACE_MAX_ANN here; its range by the kind of
     * face is checked at the end of np_face_load. */
    if (i == NP_FACE_MAX_ANN || !number(t[1], 0, NP_FACE_MAX_ANN, &index) ||
        index != floor(index) ||
        !box4(t + 2, &f->ax[i], &f->ay[i], &f->aw[i], &f->ah[i]) ||
        !number(t[6], 1, 256, &f->asz[i]))
      return fail(c, "annunciator N X Y W H SIZE [bold|medium|book] [yscale FACTOR] \"TEXT\"");
    int field = 7;
    /* A weight before the text: Saturn's bold; the Voyagers' book. */
    f->aweight[i] = field < n - 1 ? weight(t[field]) : -1;
    if (f->aweight[i] >= 0)
      field++;
    else
      f->aweight[i] = NP_FACE_REGULAR;
    f->abold[i] = f->aweight[i] == NP_FACE_BOLD;
    f->ayscale[i] = 1;
    if (field < n - 1 && !strcmp(t[field], "yscale")) {
      if (field + 1 >= n - 1 || !number(t[field + 1], 0.25, 4, &f->ayscale[i]))
        return fail(c, "bad annunciator yscale (expected 0.25 to 4)");
      field += 2;
    }
    if (field != n - 1)
      return fail(c, "annunciator N X Y W H SIZE [bold|medium|book] [yscale FACTOR] \"TEXT\"");
    for (int j = 0; j < i; j++)
      if (f->ann_index[j] == (int)index)
        return fail(c, "duplicate annunciator");
    if (!*t[n - 1] || strlen(t[n - 1]) > 32 || !(f->atext[i] = dup_text(t[n - 1])))
      return fail(c, "annunciator text must be 1-32 bytes");
    f->ann_group[i] = f->current_group;
    f->ann_index[i] = (int)index;
    f->anns++;
    return true;
  }
  return fail(c, "unknown statement or wrong number of fields");
}

/* Saturn: an item's bounds in design units: its box, a line's grown by half
 * its width, a path's over its vertices and controls, and a text's: its
 * advance and an em around its anchor. */
static void item_bounds(const np_face *f, const face_item *it, double *x0, double *y0,
                        double *x1, double *y1) {
  if (it->kind == NP_FACE_TEXT) {
    double w = np_face_text_width(f, it->text, it->size);
    *x0 = it->x - w * (it->align == NP_FACE_ALIGN_CENTER ? 0.5 : it->align == NP_FACE_ALIGN_RIGHT ? 1 : 0);
    *x1 = *x0 + w;
    *y0 = it->y - it->size * it->yscale;
    *y1 = it->y + it->size * it->yscale;
  } else if (it->kind == NP_FACE_PATH) {
    *x0 = *y0 = 1e30;
    *x1 = *y1 = -1e30;
    for (int i = 0; i < it->path_count; i++) {
      const np_face_path_vertex *p = &it->path[i];
      /* a line has no control point: the vertex carries 0 there, as the rasteriser reads it */
      double xs[3] = {p->x, p->type >= NP_FACE_PATH_QUAD ? p->cx : p->x, p->type == NP_FACE_PATH_CUBIC ? p->cx1 : p->x};
      double ys[3] = {p->y, p->type >= NP_FACE_PATH_QUAD ? p->cy : p->y, p->type == NP_FACE_PATH_CUBIC ? p->cy1 : p->y};
      for (int k = 0; k < 3; k++) {
        *x0 = fmin(*x0, xs[k]); *y0 = fmin(*y0, ys[k]);
        *x1 = fmax(*x1, xs[k]); *y1 = fmax(*y1, ys[k]);
      }
    }
  } else {
    double pad = it->kind == NP_FACE_LINE ? it->width / 2 : 0;
    *x0 = (it->w < 0 ? it->x + it->w : it->x) - pad;
    *y0 = (it->h < 0 ? it->y + it->h : it->y) - pad;
    *x1 = (it->w < 0 ? it->x : it->x + it->w) + pad;
    *y1 = (it->h < 0 ? it->y : it->y + it->h) + pad;
  }
}

static bool compact_box(parse_ctx *c, const np_face *f, int group, const char *element,
                        double x, double y, double w, double h, bool must_fit) {
  const compact_group *g = &f->groups[group];
  x += g->dx;
  y += g->dy;
  if (g->action_line)
    c->line = g->action_line;
  if (g->hide)
    return fail(c, "compact-hide cannot hide %s", element);
  if (must_fit && (x < f->cx || y < f->cy || x + w > f->cx + f->cw2 || y + h > f->cy + f->ch2))
    return fail(c, "%s lies outside the compact rectangle", element);
  const double starts[] = {x, y}, ends[] = {x + w, y + h};
  for (int axis = 0; axis < 2; axis++) {
    const compact_band *b = &f->collapse[axis];
    if (b->line && starts[axis] < b->start + b->length && ends[axis] > b->start) {
      c->line = b->line;
      return fail(c, "compact-collapse intersects %s", element);
    }
  }
  return true;
}

static bool validate_compact(parse_ctx *c, const np_face *f) {
  int end_line = c->line;
  if (!f->has_compact && (f->group_count || f->collapse[0].line || f->collapse[1].line))
    return fail(c, "compact directives require compact X Y W H");
  if (!f->has_compact)
    return true;
  const double start[] = {f->cx, f->cy}, length[] = {f->cw2, f->ch2};
  for (int axis = 0; axis < 2; axis++) {
    const compact_band *b = &f->collapse[axis];
    if (b->line && (b->start < start[axis] || b->start + b->length > start[axis] + length[axis] ||
                   length[axis] - b->length < NP_FACE_MIN_SIZE)) {
      c->line = b->line;
      return fail(c, "compact-collapse must lie inside the crop and leave at least %d pixels", NP_FACE_MIN_SIZE);
    }
  }
  #define BOX(group, name, x, y, w, h, fit) \
    do { \
      c->line = end_line; \
      if (!compact_box(c, f, group, name, x, y, w, h, fit)) return false; \
    } while (0)
  BOX(f->display_group, "the display", f->dx, f->dy, f->dw, f->dh, true);
  for (int i = 0; i < f->keys; i++) {
    BOX(f->key_group[i], "a key", f->kx[i], f->ky[i], f->kw[i], f->kh[i], true);
    const double *cover = f->key_cover[i];
    if (cover[2])
      BOX(f->key_group[i], "a key cover", cover[0], cover[1], cover[2], cover[3], false);
  }
  for (int i = 0; i < f->anns; i++) {
    if (f->digits && f->ann_group[i]) {
      c->line = end_line;
      return fail(c, "digit-display annunciators follow the display's compact group");
    }
    int group = f->digits ? f->display_group : f->ann_group[i];
    BOX(group, "an annunciator", f->ax[i], f->ay[i], f->aw[i], f->ah[i], false);
  }
  if (f->magnify_bottom)
    BOX(f->display_group, "the magnified display", f->magnify_left, f->magnify_top,
        f->magnify_right - f->magnify_left, f->magnify_bottom - f->magnify_top, false);
  if (f->has_paper)
    BOX(0, "the paper", f->px, f->py, f->pw, f->ph, false);
  if (f->has_paper_button)
    BOX(0, "the paper button", f->pbx, f->pby, f->pbw, f->pbh, false);
  for (int i = 0; i < f->switches; i++)
    BOX(0, "a switch area", f->sax[i], f->say[i], f->saw[i], f->sah[i], false);
  for (int i = 0; i < f->labels; i++)
    BOX(0, "a switch label", f->lbl_x[i], f->lbl_y[i], f->lbl_w[i], f->lbl_h[i], false);
  #undef BOX
  c->line = end_line;
  return true;
}

/* A whole file of at most max bytes, NUL-terminated; NULL with *too_large set when it is longer.
   The buffer is the file's size, not the limit's: a read of the limit (1 MB for a face, 4 MB for
   each of its fonts) cost Windows, and Wine far more, the whole buffer each time, and Choose
   Calculator reads every face. */
static unsigned char *read_whole(FILE *in, size_t max, size_t *size, bool *too_large) {
  *size = 0;
  *too_large = false;
  long length = -1;
  if (fseek(in, 0, SEEK_END) == 0) {
    length = ftell(in);
    if (fseek(in, 0, SEEK_SET) != 0)
      return NULL;
  }
  if (length >= 0 && (unsigned long)length > max) {
    *too_large = true;
    return NULL;
  }
  size_t cap = (length >= 0 ? (size_t)length : max) + 1;
  unsigned char *buf = malloc(cap);
  if (!buf)
    return NULL;
  size_t n = fread(buf, 1, cap, in);
  if (n == cap && cap <= max) { /* it grew since: the rest, to the limit */
    unsigned char *more = realloc(buf, max + 1);
    if (!more) {
      free(buf);
      return NULL;
    }
    buf = more;
    n += fread(buf + n, 1, max + 1 - n, in);
  }
  if (n > max) {
    free(buf);
    *too_large = true;
    return NULL;
  }
  buf[n] = 0;
  *size = n;
  return buf;
}

static bool read_font(const char *path, unsigned char **data, size_t *size) {
  FILE *in = fopen(path, "rb");
  if (!in)
    return false;
  size_t n;
  bool too_large;
  unsigned char *buf = read_whole(in, FACE_MAX_FONT, &n, &too_large);
  fclose(in);
  if (!buf || n < 12) {
    free(buf);
    return false;
  }
  *data = buf;
  *size = n;
  return true;
}

np_face *np_face_load(const char *path, char *error, size_t error_size) {
  parse_ctx c = {path ? path : "(null)", 0, error, error_size};
  if (error && error_size)
    error[0] = 0;
  if (!path) {
    fail(&c, "no path");
    return NULL;
  }
  FILE *in = fopen(path, "rb");
  if (!in) {
    fail(&c, "cannot open face");
    return NULL;
  }
  size_t size;
  bool too_large;
  char *text = (char *)read_whole(in, FACE_MAX_FILE, &size, &too_large);
  fclose(in);
  np_face *f = text ? calloc(1, sizeof *f) : NULL;
  if (!f) {
    free(text);
    fail(&c, too_large ? "face file too large" : "out of memory");
    return NULL;
  }
  f->exact_stretch = FACE_EXACT_STRETCH;
  f->amin = f->amax = 1;
  bool have_version = false, have_size = false, ok = true;
  char *line = text;
  while (ok && line && *line) {
    char *next = strchr(line, '\n');
    if (next)
      *next++ = 0;
    c.line++;
    char *tok[FACE_MAX_TOKENS];
    bool quoted[FACE_MAX_TOKENS];
    int n = tokenize(line, tok, quoted);
    if (n < 0)
      ok = fail(&c, "unterminated string or too many fields");
    else if (n)
      ok = statement(&c, f, tok, quoted, n, &have_version, &have_size);
    line = next;
  }
  free(text);
  if (ok && !have_size)
    ok = fail(&c, "missing face 1 / size");
  /* A dot matrix face may have no keys: the HP-75C's Large Screen, collapsed, whose
     keyboard is the computer's, typed straight to the calculator (np_key_identity). */
  if (ok && (!f->has_display || !(f->digits || f->cols) || (!f->keys && !f->cols)))
    ok = fail(&c, "a face needs display, digits and at least one key");
  if (ok && f->cols && f->digits)
    ok = fail(&c, "a face has a dot matrix or digits, not both");
  /* Saturn: the annunciators of a dot matrix face are numbered as the KML's
   * "Annunciator N" blocks are, from 1; a face with digits keeps 0..NP_FACE_MAX_ANN - 1. */
  for (int i = 0; ok && i < f->anns; i++)
    if (f->ann_index[i] < (f->cols ? 1 : 0) || f->ann_index[i] > NP_FACE_MAX_ANN - (f->cols ? 0 : 1))
      ok = fail(&c, f->cols ? "the annunciators of a dot matrix face are numbered as a KML's are, from 1"
                             : "annunciator N X Y W H SIZE \"TEXT\": N is 0..63");
  if (ok && !f->font[0])
    ok = fail(&c, "a face needs a regular font");
  for (int i = 0; ok && i < f->keys; i++) {
    if (f->kx[i] < 0 || f->ky[i] < 0 || f->kx[i] + f->kw[i] > f->w ||
        f->ky[i] + f->kh[i] > f->h)
      ok = fail(&c, "key outside the face");
    const double *shade = f->key_cover[i];
    if (shade[0] < 0 || shade[1] < 0 || shade[0] + shade[2] > f->w || shade[1] + shade[3] > f->h)
      ok = fail(&c, "key cover outside the face");
  }
  if (ok && (f->dx < 0 || f->dy < 0 || f->dx + f->dw > f->w || f->dy + f->dh > f->h))
    ok = fail(&c, "display outside the face");
  if (ok)
    ok = validate_compact(&c, f);
  if (ok && f->magnify_bottom &&
      (f->magnify_left > f->dx || f->magnify_right < f->dx + f->dw ||
       f->magnify_right > f->w || f->magnify_top > f->dy ||
       f->magnify_bottom < f->dy + f->dh || f->magnify_bottom > f->h || f->anns))
    ok = fail(&c, "magnification bounds must contain the display and require no annunciators");
  if (ok && f->has_paper && (f->px < 0 || f->py < 0 || f->px + f->pw > f->w || f->py + f->ph > f->h))
    ok = fail(&c, "paper outside the face");
  if (ok && f->head.present) {
    /* A printing face may have a compact crop, which moves the
     * head with the paper, but no compact groups or bands, which could part
     * them. */
    if (f->head.open || !f->has_paper ||
        (f->has_compact && (f->group_count || f->collapse[0].line || f->collapse[1].line)) ||
        f->head.w < 2 || f->head.h < 2 || f->head.x < 0 || f->head.y < 0 ||
        f->head.x + f->head.w + f->head.travel > f->w ||
        f->head.y + f->head.h > f->h ||
        f->head.ax < f->head.x || f->head.ax > f->head.x + f->head.w ||
        f->head.ay < f->head.y || f->head.ay > f->head.y + f->head.h ||
        f->head.ax < f->px || f->head.ax + f->head.travel > f->px + f->pw ||
        f->head.ink <= f->py + f->ph || f->head.ink > f->head.y + f->head.h)
      ok = fail(&c, "printhead requires a closed group, a cover inside the face, and paper above the ink");
    for (size_t i = f->head.first; ok && i < f->head.end; i++) {
      const face_item *item = &f->items[i];
      if ((item->kind != NP_FACE_RECT && item->kind != NP_FACE_ELLIPSE) ||
          item->when || item->when_key || item->uniform ||
          !item->stretch.active || item->stretch.x != f->head.ax || item->stretch.y != f->head.ay ||
          item->x < f->head.x + 1 || item->y < f->head.y + 1 ||
          item->x + item->w > f->head.x + f->head.w - 1 ||
          item->y + item->h > f->head.y + f->head.h - 1)
        ok = fail(&c, "printhead needs static shapes within the cover that share its stretch-anchor");
    }
  }
  if (ok && f->has_paper_button &&
           (f->pbx < 0 || f->pby < 0 || f->pbx + f->pbw > f->w || f->pby + f->pbh > f->h))
    ok = fail(&c, "paperbutton outside the face");
  /* The labels, once every switch and key is known: each belongs to a
   * declared switch, selects one of its positions, may not repeat, and may
   * not take the knob's, another switch's or a key's click. */
  for (int l = 0; ok && l < f->labels; l++) {
    int i = switch_index(f, f->lbl_n[l]);
    if (i < 0)
      ok = fail(&c, "switchlabel N P: no such switch");
    else if (f->lbl_p[l] >= f->sw_positions[i])
      ok = fail(&c, "switchlabel N P: no such position");
    else if (f->swl[i][f->lbl_p[l]])
      ok = fail(&c, "switchlabel N P: duplicate");
    else {
      f->swl[i][f->lbl_p[l]] = true;
      f->swlx[i][f->lbl_p[l]] = f->lbl_x[l];
      f->swly[i][f->lbl_p[l]] = f->lbl_y[l];
      f->swlw[i][f->lbl_p[l]] = f->lbl_w[l];
      f->swlh[i][f->lbl_p[l]] = f->lbl_h[l];
      f->switch_label_stretch[i][f->lbl_p[l]] = f->label_stretch[l];
      double lx = f->lbl_x[l], ly = f->lbl_y[l], lw = f->lbl_w[l], lh = f->lbl_h[l];
      if (lx < f->swx[i] + f->sww[i] && f->swx[i] < lx + lw &&
          ly < f->swy[i] + f->swh[i] && f->swy[i] < ly + lh)
        ok = fail(&c, "switchlabel overlaps the switch");
      for (int j = 0; j < f->keys; j++)
        if (lx < f->kx[j] + f->kw[j] && f->kx[j] < lx + lw &&
            ly < f->ky[j] + f->kh[j] && f->ky[j] < ly + lh)
          ok = fail(&c, "switchlabel overlaps a key");
      for (int j = 0; j < f->switches; j++)
        if (j != i && lx < f->swx[j] + f->sww[j] && f->swx[j] < lx + lw &&
            ly < f->swy[j] + f->swh[j] && f->swy[j] < ly + lh)
          ok = fail(&c, "switchlabel overlaps another switch");
    }
  }
  /* Every label target must select exactly one position. */
  for (int a = 0; ok && a < f->labels; a++)
    for (int b = a + 1; ok && b < f->labels; b++)
      if (f->lbl_x[a] < f->lbl_x[b] + f->lbl_w[b] &&
          f->lbl_x[b] < f->lbl_x[a] + f->lbl_w[a] &&
          f->lbl_y[a] < f->lbl_y[b] + f->lbl_h[b] &&
          f->lbl_y[b] < f->lbl_y[a] + f->lbl_h[a])
        ok = fail(&c, "switch labels overlap");
  if (ok && f->digits &&
           (f->gx < f->dx || f->gy < f->dy || edge_exceeds(f->gx + f->digits * f->cw, f->dx + f->dw) ||
            edge_exceeds(f->gy + f->ch, f->dy + f->dh)))
    ok = fail(&c, "digits outside the display");
  for (int i = 0; ok && i < NP_FACE_WEIGHTS; i++)
    if (f->font[i] && !read_font(f->font[i], &f->font_data[i], &f->font_size[i]))
      ok = fail(&c, "cannot read font file");
  if (ok && !np_face_fonts_valid(f, error, error_size))
    ok = false;
  /* The repaint cover holds the artwork in both key states, including travel. */
  for (size_t i = 0; ok && i < f->item_count; i++) {
    const face_item *it = &f->items[i];
    double x0, y0, x1, y1;
    if (!it->when_key)
      continue;
    item_bounds(f, it, &x0, &y0, &x1, &y1);
    int k = key_index(f, it->key);
    const double *cover = f->key_cover[k];
    if (it->key_state) {
      x0 += f->key_travel[k].dx;
      x1 += f->key_travel[k].dx;
      y0 += f->key_travel[k].dy;
      y1 += f->key_travel[k].dy;
    }
    if (x0 < cover[0] || y0 < cover[1] || x1 > cover[0] + cover[2] || y1 > cover[1] + cover[3]) {
      c.line = it->line;
      ok = fail(&c, "when key item of key %d lies outside its cover (%.0f %.0f %.0f %.0f within %.0f %.0f %.0f %.0f)",
                it->key, x0, y0, x1, y1, cover[0], cover[1], cover[0] + cover[2], cover[1] + cover[3]);
    }
  }
  if (!ok) {
    np_face_free(f);
    return NULL;
  }
  return f;
}

void np_face_free(np_face *f) {
  if (!f)
    return;
  for (size_t i = 0; i < f->item_count; i++) {
    free(f->items[i].text);
    free(f->items[i].path);
    free(f->items[i].path_anchors);
    free(f->items[i].texture.light);
  }
  free(f->items);
  for (int i = 0; i < NP_FACE_WEIGHTS; i++) {
    free(f->font[i]);
    free(f->font_data[i]);
  }
  for (int i = 0; i < f->anns; i++)
    free(f->atext[i]);
  free(f);
}

int np_face_design_width(const np_face *f) { return f ? (int)lround(f->compact ? f->cw2 - f->collapse[0].length : f->w) : 0; }
int np_face_design_height(const np_face *f) { return f ? (int)lround(f->compact ? f->ch2 - f->collapse[1].length : f->h) : 0; }
int np_face_whole_width(const np_face *f) { return f ? (int)lround(f->w) : 0; }
int np_face_whole_height(const np_face *f) { return f ? (int)lround(f->h) : 0; }
/* A weight the face has no font for falls back to regular (medium: the Voyagers'
 * shift legends). */
static int font_slot(const np_face *f, int w) {
  return f && w > 0 && w < NP_FACE_WEIGHTS && f->font[w] ? w : NP_FACE_REGULAR;
}

const unsigned char *np_face_font_data(const np_face *f, int bold, size_t *size) {
  int i = font_slot(f, bold);
  if (size)
    *size = f ? f->font_size[i] : 0;
  return f ? f->font_data[i] : NULL;
}

/* Entry i of the face's strings: drawing items (\"\" for non-text), then
 * annunciators; NULL past the end. Used to validate glyph coverage. */
const char *np_face_text(const np_face *f, size_t i, int *bold) {
  if (bold)
    *bold = 0;
  if (!f || i >= f->item_count + (size_t)f->anns)
    return NULL;
  if (i >= f->item_count)
    return f->atext[i - f->item_count];
  if (f->items[i].kind != NP_FACE_TEXT)
    return "";
  if (bold)
    *bold = f->items[i].bold;
  return f->items[i].text;
}

const char *np_face_font(const np_face *f, int bold) {
  return !f ? NULL : f->font[font_slot(f, bold)];
}

int np_face_key_count(const np_face *face) {
  return face ? face->keys : 0;
}

bool np_face_key(const np_face *face, int k, int *code, bool *has_down) {
  if (!face || k < 0 || k >= face->keys)
    return false;
  if (code)
    *code = face->key_code[k];
  if (has_down)
    *has_down = face->key_down[k];
  return true;
}

bool np_face_matrix(const np_face *face, int *cols, int *rows) {
  if (!face || !face->cols)
    return false;
  if (cols)
    *cols = face->cols;
  if (rows)
    *rows = face->rows;
  return true;
}

bool np_face_has_compact(const np_face *face) {
  return face && face->has_compact;
}

void np_face_set_compact(np_face *face, bool on) {
  if (face && face->has_compact && face->compact != on) {
    face->compact = on;
    face->source_width = face->source_height = 0;
  }
}

void np_face_set_source_size(np_face *face, int width, int height) {
  face->source_width = width;
  face->source_height = height;
}

bool np_face_compatible(const np_face *a, const np_face *b, char *error, size_t error_size) {
  const char *why = NULL;
  if (!a || !b)
    why = "missing face";
  else if (a->keys != b->keys)
    why = "the faces have different numbers of keys";
  else if (a->anns != b->anns)
    why = "the faces have different numbers of annunciators";
  else if (a->digits != b->digits)
    why = "the faces have different digit counts";
  else if (a->cols != b->cols || a->rows != b->rows)
    why = "the faces have different dot matrices";
  else if (a->has_paper != b->has_paper)
    why = "one face has paper and the other not";
  else if (a->has_paper_button != b->has_paper_button)
    why = "one face has a paper button and the other not";
  else if (!!a->paper_button_key != !!b->paper_button_key ||
           (a->paper_button_key &&
            a->key_code[a->paper_button_key - 1] != b->key_code[b->paper_button_key - 1]))
    why = "the faces have different paper button keys";
  for (int i = 0; !why && i < a->keys; i++) {
    bool found = false;
    for (int j = 0; j < b->keys && !found; j++)
      found = a->key_code[i] == b->key_code[j];
    if (!found)
      why = "the faces have different key codes";
  }
  for (int i = 0; !why && i < a->anns; i++) {
    bool found = false;
    for (int j = 0; j < b->anns && !found; j++)
      found = a->ann_index[i] == b->ann_index[j];
    if (!found)
      why = "the faces have different annunciators";
  }
  for (int bit = 0; !why && bit < NP_FACE_MAX_SEGMENTS; bit++)
    if (a->has_seg[bit] != b->has_seg[bit])
      why = "the faces have different segments";
  if (!why && a->sign_segment != b->sign_segment)
    why = "the faces have different signs";
  if (!why && a->switches != b->switches)
    why = "the faces have different numbers of switches";
  for (int i = 0; !why && i < a->switches; i++) {
    int j = switch_index(b, a->sw_number[i]);
    if (j < 0 || a->sw_positions[i] != b->sw_positions[j] || a->sw_default[i] != b->sw_default[j])
      why = "the faces have different switches";
    /* The twin faces lay their labels out differently (portrait beside the
     * switch, landscape wherever its strip goes), but the same positions
     * must be reachable by their printed names in both. */
    for (int p = 0; !why && p < NP_FACE_MAX_POSITIONS; p++)
      if (a->swl[i][p] != b->swl[j][p])
        why = "one face has switch labels the other lacks";
  }
  if (why && error && error_size)
    snprintf(error, error_size, "%s", why);
  return !why;
}


static bool landscape(const np_face *f) { return f->w >= f->h; }
const np_face *np_face_pick(const np_face *current, const np_face *other, int width,
                            int height) {
  if (!current || !other || width <= 0 || height <= 0 || width == height ||
      landscape(current) == landscape(other))
    return current;
  return (width > height) == landscape(current) ? current : other;
}

/* ---- resolving ------------------------------------------------------- */

typedef struct { double sx, sy, s, ox, oy; bool stretched; } xform;
static double X(const xform *t, double x) { return t->ox + x * t->sx; }
static double Y(const xform *t, double y) { return t->oy + y * t->sy; }
/* Stretched box: both edges map, so adjacent boxes stay adjacent. */
static np_face_box stretched(const xform *t, double x, double y, double w, double h) {
  int x0 = (int)lround(X(t, x)), y0 = (int)lround(Y(t, y));
  int x1 = (int)lround(X(t, x + w)), y1 = (int)lround(Y(t, y + h));
  return (np_face_box){x0, y0, x1 - x0, y1 - y0};
}

/* A single zoom can round the two viewport dimensions in opposite directions.
 * The intervals [(width-.5)/w, (width+.5)/w] and the analogous height
 * interval must overlap for a uniform zoom of this source to be possible. */
static bool rounded_uniform_size(double w, double h, int width, int height) {
  return w > 0 && h > 0 && 2 * fabs(width * h - height * w) <= w + h;
}

static bool glyph_design_box(const np_face *f, double box[4]);

/* Register the signed LCD's artwork as one group. The design already fits
 * its opening. When the face stretches, preserve the scan's side margins
 * and share the remaining vertical clearance between the two edges. */
static xform lcd_xform(const np_face *f, const xform *display) {
  (void)f; /* segment displays only, which this page has none of */
  return *display;
}

/* The design mapped onto a raster: each axis stretches to the raster within
 * the face's aspect limits, and the face is centred in what is left. */
static bool resolve_xform(const np_face *f, int width, int height, xform *t) {
  if (!f || width < NP_FACE_MIN_SIZE || height < NP_FACE_MIN_SIZE ||
      width > NP_FACE_MAX_SIZE || height > NP_FACE_MAX_SIZE)
    return false;
  /* Saturn: the compact rectangle takes the place of the whole face */
  double x0 = f->compact ? f->cx : 0, y0 = f->compact ? f->cy : 0;
  double w = f->compact ? f->cw2 - f->collapse[0].length : f->w, h = f->compact ? f->ch2 - f->collapse[1].length : f->h;
  t->sx = width / w;
  t->sy = height / h;
  if (t->sx / t->sy > f->amax)
    t->sx = t->sy * f->amax;          /* too wide: letterbox left/right */
  else if (t->sx / t->sy < f->amin)
    t->sy = t->sx / f->amin;          /* too tall: letterbox top/bottom */
  t->stretched = t->sx != t->sy && (f->exact_stretch || (!rounded_uniform_size(w, h, width, height) &&
                 !rounded_uniform_size(f->source_width, f->source_height, width, height)));
  t->s = t->sx < t->sy ? t->sx : t->sy;
  t->ox = (width - w * t->sx) / 2 - x0 * t->sx;
  t->oy = (height - h * t->sy) / 2 - y0 * t->sy;
  return true;
}
/* The crop transform also positions artwork before bands are spliced out.
 * A validated geometry box lies entirely on one side of each band. */
static xform compact_xform(const np_face *f, const xform *base, int group, double x, double y) {
  xform t = *base;
  if (f->compact) {
    const compact_group *g = &f->groups[group];
    t.ox += g->dx * t.sx;
    t.oy += g->dy * t.sy;
    if (x + g->dx >= f->collapse[0].start + f->collapse[0].length)
      t.ox -= f->collapse[0].length * t.sx;
    if (y + g->dy >= f->collapse[1].start + f->collapse[1].length)
      t.oy -= f->collapse[1].length * t.sy;
  }
  return t;
}

static np_face_box resolved_box(const np_face *f, const xform *base, int group,
                                double x, double y, double w, double h) {
  xform t = compact_xform(f, base, group, x, y);
  return stretched(&t, x, y, w, h);
}

/* Move the anchor with the case, then use the smaller scale around it. */
static xform control_xform(const np_face *f, const xform *base, int group,
                           const stretch_anchor *anchor, double x, double y) {
  xform t = compact_xform(f, base, group, x, y);
  if (t.stretched && anchor->active) {
    x = anchor->x;
    y = anchor->y;
    if (f->compact) {
      x = anchor->compact_x - (anchor->destination_x ? f->groups[group].dx : 0);
      y = anchor->compact_y;
    }
    t.ox = X(&t, x) - x * t.s;
    t.oy = Y(&t, y) - y * t.s;
    t.sx = t.sy = t.s;
  }
  return t;
}

/* Offset from the ordinary per-axis position, in target pixels. */
static double anchor_delta(double p, double anchor, double axis_scale, double s) {
  return (anchor - p) * (axis_scale - s);
}

static void anchor_path_point(const xform *t, const point_anchor *anchor, double *x, double *y) {
  if (anchor->use_x)
    *x += anchor_delta(*x, anchor->x, t->sx, t->s) / t->sx;
  if (anchor->use_y)
    *y += anchor_delta(*y, anchor->y, t->sy, t->s) / t->sy;
}

/* Keep the path's raster transform and shared texture phase. Adjust only the
 * vertices that follow rigid neighbors. */
static void anchor_path(const face_item *it, const xform *t, np_face_path_vertex *vertices) {
  memcpy(vertices, it->path, (size_t)it->path_count * sizeof *vertices);
  for (int i = 0; i < it->path_anchor_count; i++) {
    const path_anchor_span *span = &it->path_anchors[i];
    for (int j = span->start; j < span->end; j++) {
      np_face_path_vertex *v = &vertices[j];
      anchor_path_point(t, &span->anchor, &v->x, &v->y);
      if (v->type >= NP_FACE_PATH_QUAD)
        anchor_path_point(t, &span->anchor, &v->cx, &v->cy);
      if (v->type == NP_FACE_PATH_CUBIC)
        anchor_path_point(t, &span->anchor, &v->cx1, &v->cy1);
    }
  }
}

/* Each annunciator box holds its text's ink (the PRGM and USER of the 41, and the g of
 * the Voyagers, were cut off at many ratios). Sideways a box grows about
 * its centre by the whole pixels its ink overhangs (touching boxes, G and RAD, may then
 * overlap by those pixels: the paint keeps the greater coverage, so the text shows
 * whole). Downwards every box grows by one common amount, so that boxes of one height
 * stay on one baseline. */
static void hold_annunciator_ink(const np_face *f, np_face_layout *L) {
  for (int i = 0; i < f->anns; i++) {
    np_face_box ink;
    if (!np_face_annunciator_ink(f, L, i, &ink) || ink.w == 0)
      continue;
    np_face_box *b = &L->ann[i];
    double cx = b->x + b->w / 2.0;
    double over_x = fmax(cx - ink.x, ink.x + ink.w - cx) - b->w / 2.0;
    int ex = over_x > 0 ? (int)ceil(over_x) : 0;
    b->x -= ex;
    b->w += 2 * ex;
  }
  int grow_y = 0;
  for (int i = 0; i < f->anns; i++) {
    np_face_box ink;
    if (!np_face_annunciator_ink(f, L, i, &ink) || ink.w == 0)
      continue;
    np_face_box *b = &L->ann[i];
    double cy = b->y + b->h / 2.0;
    double over_y = fmax(cy - ink.y, ink.y + ink.h - cy) - b->h / 2.0;
    if (over_y > 0 && (int)ceil(over_y) > grow_y)
      grow_y = (int)ceil(over_y);
  }
  for (int i = 0; i < f->anns; i++) {
    L->ann[i].y -= grow_y;
    L->ann[i].h += 2 * grow_y;
  }
}

/* Saturn: the annunciators of a dot matrix face, where the face has them
 * (beside or in the glass), placed like keys. Below NP_FACE_ANN_MIN_PX their
 * text, and the boxes with it, grow by one common factor about their centres,
 * as those of a digit face do; then each box grows to hold its text's ink, as
 * hold_annunciator_ink() has it. */
static void resolve_matrix_annunciators(const np_face *f, const xform *base, np_face_layout *L) {
  double smallest = 1e9, grow = 1;
  int grow_y = 0;
  for (int i = 0; i < f->anns; i++)
    if (f->asz[i] < smallest)
      smallest = f->asz[i];
  if (f->anns && smallest * base->s < NP_FACE_ANN_MIN_PX)
    grow = NP_FACE_ANN_MIN_PX / (smallest * base->s);
  for (int i = 0; i < f->anns; i++) {
    xform mapped = compact_xform(f, base, f->ann_group[i], f->ax[i], f->ay[i]);
    const xform *t = &mapped;
    np_face_box b = stretched(t, f->ax[i], f->ay[i], f->aw[i], f->ah[i]);
    double cx = X(t, f->ax[i] + f->aw[i] / 2), cy = Y(t, f->ay[i] + f->ah[i] / 2);
    int w = (int)lround(b.w * grow), h = (int)lround(b.h * grow);
    L->ann_index[i] = f->ann_index[i];
    L->ann_bold[i] = f->abold[i];
    L->ann_weight[i] = f->aweight[i];
    L->ann[i] = (np_face_box){(int)lround(cx) - w / 2 - L->display.x,
                              (int)lround(cy) - h / 2 - L->display.y, w, h};
    L->ann_size[i] = f->asz[i] * t->s * grow;
    L->ann_yscale[i] = f->ayscale[i];
    L->ann_text[i] = f->atext[i];
  }
  for (int i = 0; i < f->anns; i++) {
    np_face_box ink;
    if (!np_face_annunciator_ink_around(f, L, i, &ink) || ink.w == 0)
      continue;
    np_face_box *b = &L->ann[i];
    double cx = b->x + b->w / 2.0, cy = b->y + b->h / 2.0;
    double over_x = fmax(cx - ink.x, ink.x + ink.w - cx) - b->w / 2.0;
    double over_y = fmax(cy - ink.y, ink.y + ink.h - cy) - b->h / 2.0;
    int ex = over_x > 0 ? (int)ceil(over_x) : 0;
    b->x -= ex;
    b->w += 2 * ex;
    if (over_y > 0 && (int)ceil(over_y) > grow_y)
      grow_y = (int)ceil(over_y);
  }
  for (int i = 0; i < f->anns; i++) {
    L->ann[i].y -= grow_y;
    L->ann[i].h += 2 * grow_y;
  }
}

bool np_face_resolve(const np_face *f, int width, int height, np_face_layout *L) {
#ifdef NP_FACE_WIN32_DISPATCH
  extern __typeof__(np_face_resolve) np_face_resolve_sse2;
  if (f && f->precise_layout && __builtin_cpu_supports("sse2"))
    return np_face_resolve_sse2(f, width, height, L);
#endif
  if (!L)
    return false;
  memset(L, 0, sizeof *L);
  xform t;
  if (!resolve_xform(f, width, height, &t))
    return false;
  L->width = width;
  L->compact = f->compact;
  L->dense_grain = f->dense_grain;
  L->height = height;
  L->sx = t.sx; L->sy = t.sy; L->s = t.s; L->ox = t.ox; L->oy = t.oy;
  L->overlay_scale = t.s * (f->overlay_scale ? f->overlay_scale : 1);
  L->background = f->background ? f->background : 0xff000000u;
  if (f->compact) {
    L->compact_clip = stretched(&t, f->cx, f->cy,
                                f->cw2 - f->collapse[0].length, f->ch2 - f->collapse[1].length);
    L->seam_x = (int)lround(X(&t, f->collapse[0].start));
    L->seam_y = (int)lround(Y(&t, f->collapse[1].start));
    L->cut_x = f->collapse[0].length * t.sx;
    L->cut_y = f->collapse[1].length * t.sy;
  }
  L->key_count = f->keys;
  for (int i = 0; i < f->keys; i++) {
    L->key_code[i] = f->key_code[i];
    int group = f->key_group[i];
    const stretch_anchor *anchor = &f->key_stretch[i];
    xform key = control_xform(f, &t, group, anchor, f->kx[i], f->ky[i]);
    L->key[i] = stretched(&key, f->kx[i], f->ky[i], f->kw[i], f->kh[i]);
    const double *shade = f->key_cover[i];
    if (shade[2]) {
      xform box = control_xform(f, &t, group, anchor, shade[0], shade[1]);
      /* Rounded artwork still covers fractions of the edge pixels. */
      int x0 = (int)floor(X(&box, shade[0])), y0 = (int)floor(Y(&box, shade[1]));
      int x1 = (int)ceil(X(&box, shade[0] + shade[2])), y1 = (int)ceil(Y(&box, shade[1] + shade[3]));
      /* The classic painter shades a one-pixel margin around the whole well. */
      if (x0 > 0) --x0;
      if (y0 > 0) --y0;
      if (x1 < width) ++x1;
      if (y1 < height) ++y1;
      L->key_cover[i] = (np_face_box){x0, y0, x1 - x0, y1 - y0};
    }
  }
  xform display = compact_xform(f, &t, f->display_group, f->dx, f->dy);
  L->display = stretched(&display, f->dx, f->dy, f->dw, f->dh);
  if (f->cols && f->amin == 0) {
    /* The glass stretches, but matrix characters keep their proportions. */
    int w = (int)lround(f->dw * t.s), h = (int)lround(f->dh * t.s);
    if (w > L->display.w) w = L->display.w;
    if (h > L->display.h) h = L->display.h;
    L->dm_matrix = (np_face_box){L->display.x + (L->display.w - w) / 2,
                                L->display.y + (L->display.h - h) / 2, w, h};
  }
  if (f->magnify_bottom && f->magnify_stretch.active && t.stretched) {
    double ax = f->magnify_stretch.x, ay = f->magnify_stretch.y;
    int x0 = (int)lround(X(&display, ax) + (f->magnify_left - ax) * t.s);
    int y0 = (int)lround(Y(&display, ay) + (f->magnify_top - ay) * t.s);
    L->magnified_glass = (np_face_box){x0, y0,
        (int)lround(X(&display, ax) + (f->magnify_right - ax) * t.s) - x0,
        (int)lround(Y(&display, ay) + (f->magnify_bottom - ay) * t.s) - y0};
  } else if (f->magnify_bottom)
    L->magnified_glass = resolved_box(f, &t, f->display_group, f->magnify_left, f->magnify_top,
                                   f->magnify_right - f->magnify_left,
                                   f->magnify_bottom - f->magnify_top);
  L->has_paper = f->has_paper;
  L->paper_after_print = f->paper_after_print;
  if (f->has_paper) {
    L->paper = resolved_box(f, &t, 0, f->px, f->py, f->pw, f->ph);
    /* Compact may crop the top of the paper (a Topcat's). The paper is the part that shows:
       it keeps its bottom, the print line, and the printer and the paper renderer stay in view. */
    if (f->compact) {
      np_face_box v = L->compact_clip;
      int x0 = L->paper.x > v.x ? L->paper.x : v.x, y0 = L->paper.y > v.y ? L->paper.y : v.y;
      int x1 = L->paper.x + L->paper.w < v.x + v.w ? L->paper.x + L->paper.w : v.x + v.w;
      int y1 = L->paper.y + L->paper.h < v.y + v.h ? L->paper.y + L->paper.h : v.y + v.h;
      L->paper = (np_face_box){x0, y0, x1 > x0 ? x1 - x0 : 0, y1 > y0 ? y1 - y0 : 0};
    }
  }
  if (f->head.present) {
    double ax = X(&t, f->head.ax), ay = Y(&t, f->head.ay);
    int left = (int)floor(ax + (f->head.x - f->head.ax) * t.s);
    int top = (int)floor(ay + (f->head.y - f->head.ay) * t.s);
    int right = (int)ceil(ax + (f->head.x + f->head.w - f->head.ax) * t.s);
    int bottom = (int)ceil(ay + (f->head.y + f->head.h - f->head.ay) * t.s);
    int ink_x = (int)lround(ax);
    int travel = (int)lround(X(&t, f->head.ax + f->head.travel)) - ink_x;
    double ink = ay + (f->head.ink - f->head.ay) * t.s;
    L->printhead = (np_face_printhead){
      .tile = {left, top, right - left, bottom - top},
      .ink_x = ink_x, .travel = travel, .ink_bottom = ink, .pitch = f->head.travel * t.s / 168.0,
      .first = f->head.first, .end = f->head.end,
    };
    int x = left < L->paper.x ? left : L->paper.x;
    int r = right + travel > L->paper.x + L->paper.w ? right + travel : L->paper.x + L->paper.w;
    int b = bottom > ink ? bottom : (int)ceil(ink);
    L->printhead.cover = (np_face_box){x, L->paper.y, r - x, b - L->paper.y};
  }
  L->has_paper_button = f->has_paper_button;
  L->paper_button_key = f->paper_button_key;
  if (L->paper_button_key)
    L->paper_button = L->key[L->paper_button_key - 1];
  else if (f->has_paper_button)
    L->paper_button = resolved_box(f, &t, 0, f->pbx, f->pby, f->pbw, f->pbh);
  L->lcd_bg = f->lcd_bg;
  L->lcd_fg = f->lcd_fg;
  /* The digit block keeps its proportions (it is text-like): uniform cells,
   * centred where the design block's centre maps. */
  L->digit_count = f->digits;
  L->cell_w = f->cw;
  L->cell_h = f->ch;
  /* Round cells down so the block never outgrows the stretched glass. */
  int cw = (int)floor(f->cw * t.s + 1e-9), ch = (int)floor(f->ch * t.s + 1e-9);
  if (f->digits && (cw < 2 || ch < 2))
    return false;
  double cx = X(&display, f->gx + f->digits * f->cw / 2), cy = Y(&display, f->gy + f->ch / 2);
  int gx = (int)lround(cx - f->digits * cw / 2.0), gy = (int)lround(cy - ch / 2.0);
  if (gx < L->display.x) gx = L->display.x;
  if (gy < L->display.y) gy = L->display.y;
  double ann_x = gx, ann_y = gy, lcd_scale = t.s;
  int span = (f->digits - 1) * cw;
  if (f->sign_segment && f->digits > 1) {
    /* Round the advance across the full row, then spread the quantization
     * between cells. The chart's pixel bounds leave the ink at its exact
     * uniform scale, and the labels use the same fractional origin. */
    xform lcd = lcd_xform(f, &display);
    lcd_scale = lcd.s;
    double pitch = f->cw * lcd_scale, cell_height = f->ch * lcd_scale;
    ann_x = X(&lcd, f->gx);
    ann_y = Y(&lcd, f->gy);
    gx = (int)floor(ann_x);
    gy = (int)floor(ann_y);
    cw = (int)ceil(ann_x + pitch) - gx;
    ch = (int)ceil(ann_y + cell_height) - gy;
    L->cell_w = cw / lcd_scale;
    L->cell_h = ch / lcd_scale;
    L->cell_x0 = (gx - ann_x) / lcd_scale;
    L->cell_y0 = (gy - ann_y) / lcd_scale;
    span = L->digit_span = (int)lround((f->digits - 1) * pitch);
    L->digit_pitch = span / (f->digits - 1);
  }
  L->digits = (np_face_box){gx, gy, cw, ch};
  if (f->digits && (gx + span + cw > L->display.x + L->display.w ||
                    gy + ch > L->display.y + L->display.h))
    return false;
  /* Annunciators keep their place relative to the digits. Below
   * NP_FACE_ANN_MIN_PX their text, and the boxes with it, grow by one common
   * factor (thin strokes are unreadable at small sizes), so boxes of one
   * height stay on one baseline. Boxes that touch (the 15C's G and RAD read
   * GRAD) grow together about their group's centre, others about their own,
   * and no further than keeps 2 design pixels between neighbours. Grown boxes stay
   * inside the glass. */
  L->ann_count = f->anns;
  double grow = 1e9, smallest = 1e9, centre[NP_FACE_MAX_ANN];
#define SAME_LINE(i, j) (f->ay[j] < f->ay[i] + f->ah[i] && f->ay[i] < f->ay[j] + f->ah[j])
  for (int i = 0; i < f->anns; i++) {
    double lo = f->ax[i], hi = f->ax[i] + f->aw[i];
    for (bool more = true; more;) {   /* extend over touching neighbours */
      more = false;
      for (int j = 0; j < f->anns; j++)
        if (j != i && SAME_LINE(i, j) &&
            ((fabs(f->ax[j] + f->aw[j] - lo) < 1 && f->ax[j] < lo) ||
             (fabs(f->ax[j] - hi) < 1 && f->ax[j] + f->aw[j] > hi))) {
          lo = fmin(lo, f->ax[j]);
          hi = fmax(hi, f->ax[j] + f->aw[j]);
          more = true;
        }
    }
    centre[i] = (lo + hi) / 2;
    if (f->asz[i] < smallest) smallest = f->asz[i];
  }
  for (int i = 0; i < f->anns; i++)
    for (int j = 0; j < f->anns; j++)
      if (j != i && SAME_LINE(i, j) && f->ax[j] >= f->ax[i] + f->aw[i] + 1) {
        /* The gap between i's right edge and j's left edge, centre[j] -
         * centre[i] - k * grow, keeps at least 2 design pixels (less if the
         * face drew less). */
        double k = (f->ax[i] + f->aw[i] - centre[i]) - (f->ax[j] - centre[j]);
        double keep = fmin(2, f->ax[j] - f->ax[i] - f->aw[i]);
        if (k > 0 && (centre[j] - centre[i] - keep) / k < grow)
          grow = (centre[j] - centre[i] - keep) / k;
      }
#undef SAME_LINE
  if (f->anns) {
    double want = smallest * lcd_scale < NP_FACE_ANN_MIN_PX ? NP_FACE_ANN_MIN_PX / (smallest * lcd_scale) : 1;
    grow = fmax(1, fmin(grow, want));
  }
  for (int i = 0; i < f->anns; i++) {
    double size = f->asz[i] * lcd_scale;
    double w = f->aw[i] * lcd_scale * grow, h = f->ah[i] * lcd_scale * grow;
    double ax = ann_x + (centre[i] - f->gx + (f->ax[i] - centre[i]) * grow) * lcd_scale;
    double ay = ann_y + (f->ay[i] + f->ah[i] / 2 - f->gy) * lcd_scale - h / 2;
    if (ay + h > L->display.y + L->display.h)
      ay = L->display.y + L->display.h - h;
    if (ax < L->display.x)
      ax = L->display.x;
    if (ax + w > L->display.x + L->display.w)
      ax = L->display.x + L->display.w - w;
    int x0 = (int)lround(ax), y0 = (int)lround(ay);
    int x1 = (int)lround(ax + w), y1 = (int)lround(ay + h);
    L->ann_index[i] = f->ann_index[i];
    L->ann_bold[i] = f->abold[i];
    L->ann_weight[i] = f->aweight[i];
    L->ann[i] = (np_face_box){x0 - L->display.x, y0 - L->display.y, x1 - x0, y1 - y0};
    L->ann_size[i] = size * grow;
    L->ann_yscale[i] = f->ayscale[i];
    L->ann_text[i] = f->atext[i];
  }
  /* Each box holds its text's ink: hold_annunciator_ink. */
  hold_annunciator_ink(f, L);
  /* Saturn: a dot matrix face has no digit block. Its annunciators are placed like
   * keys, where the face has them, beside or in the glass, in place of the above. */
  if (!f->digits)
    resolve_matrix_annunciators(f, &t, L);
  for (int b = 0; b < NP_FACE_MAX_SEGMENTS; b++)
    L->segment[b] = f->has_seg[b] ? &f->seg[b] : NULL;
  L->sign_segment = f->sign_segment;
  L->switch_count = f->switches;
  for (int i = 0; i < f->switches; i++) {
    L->switch_number[i] = f->sw_number[i];
    const stretch_anchor *anchor = &f->switch_stretch[i];
    xform control = control_xform(f, &t, 0, anchor, f->swx[i], f->swy[i]);
    xform area = control_xform(f, &t, 0, anchor, f->sax[i], f->say[i]);
    L->switch_box[i] = stretched(&control, f->swx[i], f->swy[i], f->sww[i], f->swh[i]);
    L->switch_area[i] = stretched(&area, f->sax[i], f->say[i], f->saw[i], f->sah[i]);
    L->switch_positions[i] = f->sw_positions[i];
    L->switch_default[i] = f->sw_default[i];
    for (int p = 0; p < NP_FACE_MAX_POSITIONS; p++) {
      L->switch_has_label[i][p] = f->swl[i][p];
      if (f->swl[i][p]) {
        xform label = control_xform(f, &t, 0, &f->switch_label_stretch[i][p],
                                    f->swlx[i][p], f->swly[i][p]);
        L->switch_label[i][p] = stretched(&label, f->swlx[i][p], f->swly[i][p],
                                        f->swlw[i][p], f->swlh[i][p]);
      }
    }
    L->position[f->sw_number[i]] = f->sw_default[i];
  }
  L->draw = f->item_count ? calloc(f->item_count, sizeof *L->draw) : NULL;
  if (f->item_count && !L->draw) {
    memset(L, 0, sizeof *L);
    return false;
  }
  size_t path_vertices = 0;
  if (t.stretched)
    for (size_t i = 0; i < f->item_count; i++)
      if (f->items[i].path_anchor_count)
        path_vertices += f->items[i].path_count;
  np_face_path_vertex *vertices = NULL;
  if (path_vertices) {
    vertices = calloc(path_vertices, sizeof *vertices);
    if (!vertices) {
      np_face_layout_free(L);
      return false;
    }
    L->stretch_path_memory = vertices;
  }
  for (size_t i = 0; i < f->item_count; i++) {
    const face_item *it = &f->items[i];
    const compact_group *g = &f->groups[f->compact ? it->compact_group : 0];
    if (g->hide)
      continue;
    np_face_draw *d = &L->draw[L->draw_count++];
    xform item = t;
    item.ox += g->dx * t.sx;
    item.oy += g->dy * t.sy;
    double dx = 0, dy = 0;
    if (it->when_key && it->key_state) {
      int k = key_index(f, it->key);
      bool anchored = t.stretched && f->key_stretch[k].active;
      dx = f->key_travel[k].dx * (anchored ? t.s : t.sx);
      dy = f->key_travel[k].dy * (anchored ? t.s : t.sy);
    }
    d->kind = it->kind;
    d->gradient = it->gradient;
    d->horizontal = it->horizontal;
    d->texture = it->texture;
    if (d->texture.item_phase)
      d->texture.seed ^= ((uint32_t)i + 1u) * 0x9e3779b1u;
    if (it->texture.density) L->dense_grain = true;
    if (d->texture.adaptive_height || d->texture.fade_height) {
      np_face_box bounds = f->compact ? L->compact_clip : stretched(&t, 0, 0, f->w, f->h);
      if (d->texture.adaptive_height)
        d->texture.adaptive_height = bounds.h > 0 ? bounds.h : 1;
      if (d->texture.fade_height && bounds.h < d->texture.fade_height) {
        /* Fixed-point smoothstep of rendered face height, shared by frame and key tiles. */
        unsigned u = 256u * (unsigned)bounds.h / (unsigned)d->texture.fade_height;
        unsigned gain = (u * u * (768u - 2u * u) + 32768u) >> 16;
        d->texture.strength = (d->texture.strength * gain + 128u) >> 8;
        d->texture.speckles = (d->texture.speckles * gain + 128u) >> 8;
      }
      d->texture.origin_x = bounds.x;
      d->texture.origin_y = bounds.y;
    }
    d->fill = it->fill; d->fill2 = it->fill2; d->stroke = it->stroke;
    d->radius = it->radius * t.s;
    d->width = it->width * t.s;
    d->align = it->align; d->bold = it->bold; d->text = it->text;
    d->when = it->when; d->when_position = it->when_position;
    /* Keep the authored transform (and its rounding) at the natural aspect.
     * Only on a non-uniform layout do all members share the stretch anchor. */
    bool grouped = it->stretch.active && t.stretched;
    bool uniform = grouped || it->uniform;
    double ux = grouped ? it->stretch.x : it->ux, uy = grouped ? it->stretch.y : it->uy;
    if (grouped && f->compact) {
      ux = it->stretch.compact_x - (it->stretch.destination_x ? g->dx : 0);
      uy = it->stretch.compact_y;
    }
    d->uniform = uniform;
    d->legend_anchor = it->kind == NP_FACE_TEXT && it->uniform;
    d->anchor_x = d->legend_anchor ? it->ux : 0;
    d->anchor_y = d->legend_anchor ? it->uy : 0;
    d->tag = it->tag;
    d->when_key = it->when_key; d->key = it->key; d->key_state = it->key_state;
    if (it->kind == NP_FACE_PATH) {   /* its vertices map as the clause says */
      d->path = it->path;
      if (t.stretched && it->path_anchor_count) {
        anchor_path(it, &item, vertices);
        d->path = vertices;
        vertices += it->path_count;
      }
      d->path_count = it->path_count;
      d->psx = uniform ? t.s : t.sx;
      d->psy = uniform ? t.s : t.sy;
      d->px = (uniform ? X(&item, ux) - ux * t.s : item.ox) + dx;
      d->py = (uniform ? Y(&item, uy) - uy * t.s : item.oy) + dy;
    } else if (it->kind == NP_FACE_TEXT) {
      d->x = (uniform ? X(&item, ux) + (it->x - ux) * t.s : X(&item, it->x)) + dx;
      d->y = (uniform ? Y(&item, uy) + (it->y - uy) * t.s : Y(&item, it->y)) + dy;
      d->size = it->size * t.s;
      d->yscale = it->yscale;
    } else if (uniform) {       /* about its anchor, like text */
      d->x = X(&item, ux) + (it->x - ux) * t.s + dx;
      d->y = Y(&item, uy) + (it->y - uy) * t.s + dy;
      d->w = it->w * t.s;
      d->h = it->h * t.s;
    } else {                        /* shapes and lines stretch per axis */
      d->x = X(&item, it->x) + dx;
      d->y = Y(&item, it->y) + dy;
      d->w = it->w * t.sx;
      d->h = it->h * t.sy;
      if (t.stretched && it->line_anchored) {
        const point_anchor *a = it->line_anchor;
        double ax = a[0].use_x ? anchor_delta(it->x, a[0].x, t.sx, t.s) : 0;
        double ay = a[0].use_y ? anchor_delta(it->y, a[0].y, t.sy, t.s) : 0;
        double bx = a[1].use_x ? anchor_delta(it->x + it->w, a[1].x, t.sx, t.s) : 0;
        double by = a[1].use_y ? anchor_delta(it->y + it->h, a[1].y, t.sy, t.s) : 0;
        d->x += ax;
        d->y += ay;
        d->w += bx - ax;
        d->h += by - ay;
      }
    }
  }
  return true;
}

bool np_face_colour(const np_face *face, const char *name, uint32_t *out) {
  if (!face || !name || !out) return false;
  for (int i = 0; i < face->colors; i++)
    if (!strcmp(face->color_name[i], name)) { *out = face->color_value[i]; return true; }
  return false;
}
/* ---- Panamatik guise (np_face_apply_guise) ----------------------------- */

/* An item's extent in resolved pixels; a text's is its anchor. */
static void item_extent(const np_face_draw *d, double box[4]) {
  box[0] = box[1] = DBL_MAX;
  box[2] = box[3] = -DBL_MAX;
#define GUISE_POINT(px_, py_) do { double x_ = (px_), y_ = (py_); \
    box[0] = fmin(box[0], x_); box[1] = fmin(box[1], y_); box[2] = fmax(box[2], x_); box[3] = fmax(box[3], y_); } while (0)
  switch (d->kind) {
  case NP_FACE_RECT:
  case NP_FACE_ELLIPSE:
  case NP_FACE_LINE:
    GUISE_POINT(d->x, d->y);
    GUISE_POINT(d->x + d->w, d->y + d->h);
    break;
  case NP_FACE_PATH:
    for (int i = 0; i < d->path_count; i++) {
      const np_face_path_vertex *v = &d->path[i];
      GUISE_POINT(d->px + v->x * d->psx, d->py + v->y * d->psy);
      if (v->type == NP_FACE_PATH_QUAD || v->type == NP_FACE_PATH_CUBIC)
        GUISE_POINT(d->px + v->cx * d->psx, d->py + v->cy * d->psy);
      if (v->type == NP_FACE_PATH_CUBIC)
        GUISE_POINT(d->px + v->cx1 * d->psx, d->py + v->cy1 * d->psy);
    }
    break;
  default:
    GUISE_POINT(d->x, d->y);
  }
#undef GUISE_POINT
}

static bool extent_inside(const double e[4], np_face_box b, double slack) {
  return e[0] >= b.x - slack && e[1] >= b.y - slack && e[2] <= b.x + b.w + slack && e[3] <= b.y + b.h + slack;
}

static np_face_box key_area(const np_face_layout *L, int i) {
  return L->key_cover[i].w > 0 && L->key_cover[i].h > 0 ? L->key_cover[i] : L->key[i];
}

/* The keyboard: every key's cover. */
/* An item's extent with a text's ink (item_extent has its cap-height centre only): from its
   ascenders and superscripts to its descenders, about half an em either way. */
static void ink_extent(const np_face_draw *d, double e[4]) {
  item_extent(d, e);
  if (d->kind == NP_FACE_TEXT) {
    e[1] -= 0.5 * d->size;
    e[3] += 0.5 * d->size;
  }
}

/* A row-shifted guest's legend under a key (the HP-67's, between the covers): the key whose cover
   ends just above the text, the nearest across (the gold half of a pair can start left of its
   key's cover); -1 for none. A legend is a text, or a path drawn as one: anchored like a text
   ("uniform"), as the HP-67's arrows and its blue f are. */
static int legend_under(const np_face_layout *G, const np_face_draw *d) {
  if ((d->kind != NP_FACE_TEXT && !(d->kind == NP_FACE_PATH && d->uniform)) || d->tag == NP_FACE_TAG_FRAME ||
      d->when || d->when_key)
    return -1;
  double e[4];
  item_extent(d, e);
  double cx = (e[0] + e[2]) / 2;
  int best = -1;
  double nearest = DBL_MAX;
  for (int i = 0; i < G->key_count; i++) {
    np_face_box b = key_area(G, i);
    double below = e[1] - (b.y + b.h);
    double across = cx < b.x ? b.x - cx : cx > b.x + b.w ? cx - (b.x + b.w) : 0;
    if (below < -2 || below > 0.25 * b.h || e[3] - e[1] > 0.35 * b.h || across > 0.5 * b.w)
      continue;
    if (below + across < nearest) {
      nearest = below + across;
      best = i;
    }
  }
  return best;
}

static np_face_box keyboard(const np_face_layout *L) {
  double x0 = DBL_MAX, y0 = DBL_MAX, x1 = -DBL_MAX, y1 = -DBL_MAX;
  for (int i = 0; i < L->key_count; i++) {
    np_face_box b = key_area(L, i);
    x0 = fmin(x0, b.x);
    y0 = fmin(y0, b.y);
    x1 = fmax(x1, b.x + b.w);
    y1 = fmax(y1, b.y + b.h);
  }
  return (np_face_box){(int)x0, (int)y0, (int)(x1 - x0), (int)(y1 - y0)};
}

/* The cover (by layout key index) an item lies in; KEYBOARD_LEGEND for a legend across keys
   (the CLEAR bracket): low, in the keyboard, on no cover; -1 for anything else. */
enum { KEYBOARD_LEGEND = NP_FACE_MAX_KEYS };
/* On a slide switch: its box, the area it repaints, or a position's printed label. */
static bool on_switch(const np_face_layout *L, const double e[4]) {
  for (int k = 0; k < L->switch_count; k++) {
    int number = L->switch_number[k];
    if (extent_inside(e, L->switch_box[k], 2) || extent_inside(e, L->switch_area[k], 2))
      return true;
    for (int p = 0; number >= 0 && number < NP_FACE_MAX_SWITCHES && p < NP_FACE_MAX_POSITIONS; p++)
      if (L->switch_has_label[number][p] && extent_inside(e, L->switch_label[number][p], 2))
        return true;
  }
  return false;
}

static int item_key(const np_face_layout *L, np_face_box board, const np_face_draw *d) {
  double e[4];
  /* Shapes get a pixel and a half for rounding at a cover's edge. A text goes by its ink, which
     is all inside its key's cover: a legend between two keys has its cap-height centre inside the
     next cover on a small window, whose covers round outwards (the 67's b and d, 4 design units
     over its second row). */
  ink_extent(d, e);
  for (int i = 0; i < L->key_count; i++)
    if (extent_inside(e, key_area(L, i), d->kind == NP_FACE_TEXT ? 0.5 : 1.5))
      return i;
  item_extent(d, e);
  if (on_switch(L, e))   /* a landscape keyboard reaches up to the switches: theirs stay */
    return -1;
  if ((d->tag == NP_FACE_TAG_NONE || d->tag == NP_FACE_TAG_LEGEND) && extent_inside(e, board, 1) &&
      e[3] - e[1] < 0.35 * key_area(L, 0).h)
    return KEYBOARD_LEGEND;
  return -1;
}

/* item_key for item k of L, with a legend's runs together: a run on no key and
   not in the keyboard (the 1 of the 37E's 1/x, the superscript x of its y^x, raised above the
   others, past the top row's covers on a large window) goes where another run of its legend,
   sharing its "uniform" anchor, goes: on its key, else with the keyboard's legends. */
static int legend_key(const np_face_layout *L, np_face_box board, size_t k) {
  const np_face_draw *d = &L->draw[k];
  int key = item_key(L, board, d);
  if (key >= 0 || !d->legend_anchor)
    return key;
  for (size_t m = 0; m < L->draw_count; m++) {
    const np_face_draw *o = &L->draw[m];
    if (m == k || !o->legend_anchor || o->anchor_x != d->anchor_x || o->anchor_y != d->anchor_y ||
        o->when != d->when || o->when_position != d->when_position || o->when_key != d->when_key ||
        o->key != d->key || o->key_state != d->key_state)
      continue;
    int other = item_key(L, board, o);
    if (other >= 0 && (key < 0 || other != KEYBOARD_LEGEND))
      key = other;
    if (key >= 0 && key != KEYBOARD_LEGEND)
      break;
  }
  return key;
}

/* An untagged item right of the display frame and within its height, on no key or switch. */
static bool beside_display(const np_face_layout *L, np_face_box board, const np_face_draw *d, const double frame[4]) {
  double e[4];
  item_extent(d, e);
  return d->tag == NP_FACE_TAG_NONE && e[1] >= frame[1] - 2 && e[3] <= frame[3] + 2 && e[0] >= frame[2] - 1 &&
         item_key(L, board, d) < 0;
}

static int compare_span(const void *a, const void *b) {
  double x = ((const double *)a)[0], y = ((const double *)b)[0];
  return (x > y) - (x < y);
}

/* A guest item moved from its key (from) to the host's (to): positions per axis, sizes by the
 * smaller scale, so a legend keeps its proportions. */
static np_face_draw fit_item(np_face_draw d, np_face_box from, np_face_box to) {
  double sx = (double)to.w / from.w, sy = (double)to.h / from.h, s = fmin(sx, sy);
  double ox = to.x - from.x * sx, oy = to.y - from.y * sy;
  if (d.kind == NP_FACE_TEXT) {
    d.x = ox + d.x * sx;
    d.y = oy + d.y * sy;
    d.size *= s;
  } else if (d.kind == NP_FACE_PATH) {
    d.px = ox + d.px * sx;
    d.py = oy + d.py * sy;
    d.psx *= sx;
    d.psy *= sy;
  } else {
    d.x = ox + d.x * sx;
    d.y = oy + d.y * sy;
    d.w *= sx;
    d.h *= sy;
    d.radius *= s;
  }
  d.width *= s;
  return d;
}

/* The label under the keys: its em size, and its least distance from the legends above it, as
   parts of the room between the covers and the nameplate. */
#define LABEL_SIZE 0.34
#define LABEL_GAP 0.04
bool np_face_apply_guise(const np_face_guise *g, np_face_layout *L) {
  if (!g || !L || L->key_count < 1)
    return false;
  /* Under the keys: from the bottom of the lowest cover to the nameplate (the first frame item
     below the keys), across the keyboard. */
  double keys_bottom = 0, left = DBL_MAX, right = -DBL_MAX;
  for (int i = 0; i < L->key_count; i++) {
    np_face_box b = key_area(L, i);
    keys_bottom = fmax(keys_bottom, b.y + b.h);
    left = fmin(left, b.x);
    right = fmax(right, b.x + b.w);
  }
  double plate = DBL_MAX, caps = 0;
  for (size_t i = 0; i < L->draw_count; i++) {
    double e[4];
    item_extent(&L->draw[i], e);
    if (L->draw[i].tag == NP_FACE_TAG_FRAME && e[1] >= keys_bottom - 1)
      plate = fmin(plate, e[1]);
  }
  bool nameplate = plate < DBL_MAX;   /* the Woodstock faces tag theirs; the Spice faces have no room */
  if (!nameplate)
    plate = keys_bottom;
  for (int i = 0; i < L->key_count; i++)
    caps = fmax(caps, L->key[i].y + L->key[i].h);
  const char *label = g->label && *g->label && g->label_font ? g->label : NULL;
  bool under = nameplate && plate - keys_bottom >= 0.03 * L->height;
  /* Below the bottom row's caps (an emblem may reach up beside their legends), on no cover. */
  np_face_box band = {(int)floor(left), (int)ceil(caps), (int)ceil(right - left), (int)floor(plate - caps)};
  np_face_box board = keyboard(L), guest_board = {0};
  double emblem_top = DBL_MAX, emblem_bottom = -DBL_MAX;
  /* Beside the display, when there is no room under the keys (the landscape Woodstock faces): the
     column between the display frame and the badge, where the 25C and 29C have their Continuous
     Memory script. The untagged items there, in clusters along x: the last is the badge, any
     before it the script. */
  double frame[4] = {DBL_MAX, DBL_MAX, -DBL_MAX, -DBL_MAX};
  for (size_t i = 0; i < L->draw_count; i++)
    if (L->draw[i].tag == NP_FACE_TAG_DISPLAY_FRAME) {
      double e[4];
      item_extent(&L->draw[i], e);
      frame[0] = fmin(frame[0], e[0]);
      frame[1] = fmin(frame[1], e[1]);
      frame[2] = fmax(frame[2], e[2]);
      frame[3] = fmax(frame[3], e[3]);
    }
  if (L->display.w > 0 && L->display.h > 0)   /* the glass and its bezel, where no tag says so: */
    for (size_t i = 0; i < L->draw_count; i++) {   /* what holds the display, about its height */
      double e[4];
      item_extent(&L->draw[i], e);
      if (L->draw[i].kind == NP_FACE_TEXT || e[0] > L->display.x + 1 || e[1] > L->display.y + 1 ||
          e[2] < L->display.x + L->display.w - 1 || e[3] < L->display.y + L->display.h - 1 ||
          e[3] - e[1] > 2 * L->display.h || e[2] - e[0] > 0.9 * L->width)
        continue;
      frame[0] = fmin(frame[0], e[0]);
      frame[1] = fmin(frame[1], e[1]);
      frame[2] = fmax(frame[2], e[2]);
      frame[3] = fmax(frame[3], e[3]);
    }
  bool column = false;
  double script_from = DBL_MAX, script_to = -DBL_MAX, badge = L->width;
  if (label && !under && frame[0] <= frame[2]) {
    double (*span)[2] = L->draw_count ? malloc(L->draw_count * sizeof *span) : NULL;
    size_t spans = 0;
    for (size_t i = 0; span && i < L->draw_count; i++) {
      double e[4];
      item_extent(&L->draw[i], e);
      if (beside_display(L, board, &L->draw[i], frame))
        span[spans][0] = e[0], span[spans++][1] = e[2];
    }
    if (spans)
      qsort(span, spans, sizeof *span, compare_span);
    double from = DBL_MAX, to = -DBL_MAX, gap = 0.012 * L->width;
    for (size_t i = 0; i <= spans; i++) {
      if (i < spans && from != DBL_MAX && span[i][0] <= to + gap) {
        to = fmax(to, span[i][1]);
        continue;
      }
      if (i < spans && from != DBL_MAX) {   /* a cluster with another after it: the script */
        script_from = fmin(script_from, from);
        script_to = fmax(script_to, to);
      }
      if (i < spans) {
        from = span[i][0];
        to = span[i][1];
      }
    }
    free(span);
    if (from != DBL_MAX)
      badge = from;
    column = badge - frame[2] >= 0.1 * L->width;
  }

  np_face_layout G = {0};
  int guest_key[NP_FACE_MAX_KEYS];
  for (int i = 0; i < L->key_count; i++)
    guest_key[i] = -1;
  if (g->guest) {
    int w = (int)lround(np_face_design_width(g->guest) * L->s), h = (int)lround(np_face_design_height(g->guest) * L->s);
    if (w < NP_FACE_MIN_SIZE || h < NP_FACE_MIN_SIZE) {
      w = np_face_design_width(g->guest);
      h = np_face_design_height(g->guest);
    }
    if (!np_face_resolve(g->guest, w, h, &G))
      return false;
    for (int i = 0; i < L->key_count; i++)
      for (int j = 0; j < G.key_count; j++)
        if (G.key_code[j] == L->key_code[i] + 10 * g->row_shift && G.key[j].w > 0 && G.key[j].h > 0)
          guest_key[i] = j;
    guest_board = keyboard(&G);
    if (g->row_shift) {               /* the guest's keyboard is the rows the host's keys take */
      double x0 = DBL_MAX, y0 = DBL_MAX, x1 = -DBL_MAX, y1 = -DBL_MAX;
      for (int i = 0; i < L->key_count; i++)
        if (guest_key[i] >= 0) {
          np_face_box b = key_area(&G, guest_key[i]);
          x0 = fmin(x0, b.x);
          y0 = fmin(y0, b.y);
          x1 = fmax(x1, b.x + b.w);
          y1 = fmax(y1, b.y + b.h);
        }
      if (x0 < x1)
        guest_board = (np_face_box){(int)x0, (int)y0, (int)(x1 - x0), (int)(y1 - y0)};
    }
  }
  /* The guest's items, by the host key they go to. */
  size_t guests = 0, vertices = 0;
  int *guest_to = G.draw_count ? malloc(G.draw_count * sizeof *guest_to) : NULL;
  bool *beneath = G.draw_count ? calloc(G.draw_count, sizeof *beneath) : NULL;   /* a legend under its key */
  if (G.draw_count && (!guest_to || !beneath)) {
    free(guest_to);
    free(beneath);
    np_face_layout_free(&G);
    return false;
  }
  /* With a row shift, the style of the letters above the host's top row: a legend under the
     guest's first top-row key (the 67's "a"). */
  np_face_draw letter_style = {0};
  for (size_t k = 0; k < G.draw_count; k++) {
    int j = legend_key(&G, guest_board, k);
    if (g->row_shift && (j < 0 || j == KEYBOARD_LEGEND)) {
      /* Under a key: with it (gone with the guest's top row); else not shown. */
      j = legend_under(&G, &G.draw[k]);
      beneath[k] = j >= 0;
      if (j >= 0 && G.key_code[j] == 11 && !letter_style.text && G.draw[k].kind == NP_FACE_TEXT &&
          G.draw[k].bold == NP_FACE_REGULAR)
        letter_style = G.draw[k];
    }
    guest_to[k] = j == KEYBOARD_LEGEND ? KEYBOARD_LEGEND : -1;
    if (j == KEYBOARD_LEGEND) {
      guests++;
      vertices += G.draw[k].kind == NP_FACE_PATH ? (size_t)G.draw[k].path_count : 0;
    }
    for (int i = 0; j >= 0 && j < KEYBOARD_LEGEND && i < L->key_count; i++)
      if (guest_key[i] == j) {
        guest_to[k] = i;
        guests++;
        vertices += G.draw[k].kind == NP_FACE_PATH ? (size_t)G.draw[k].path_count : 0;
      }
  }
  /* The letters above the host's top row (row_shift): where the row's own legends above the keys
     were (their cap-height centre), else midway between each key's cover top and the key. */
  size_t letters = g->guest && g->row_shift && g->top_letters && letter_style.text ? strlen(g->top_letters) : 0;
  int top_row = INT_MAX;
  double letter_y[NP_FACE_MAX_KEYS];
  for (int i = 0; i < L->key_count; i++) {
    top_row = L->key_code[i] / 10 < top_row ? L->key_code[i] / 10 : top_row;
    np_face_box c = key_area(L, i);
    letter_y[i] = (c.y + L->key[i].y) / 2.0;
  }
  for (size_t k = L->draw_count; letters && k-- > 0;) {   /* the first such legend wins */
    const np_face_draw *d = &L->draw[k];
    int i = d->kind == NP_FACE_TEXT ? item_key(L, board, d) : -1;
    double e[4];
    item_extent(d, e);
    if (i >= 0 && i < KEYBOARD_LEGEND && e[3] <= L->key[i].y + 1)
      letter_y[i] = d->y;
  }
  /* One line across the row: where the row's own legends are (the 25C has none over f and g). */
  double row_y = DBL_MAX;
  for (size_t k = 0; letters && k < L->draw_count; k++) {
    const np_face_draw *d = &L->draw[k];
    int i = d->kind == NP_FACE_TEXT ? item_key(L, board, d) : -1;
    double e[4];
    item_extent(d, e);
    if (i >= 0 && i < KEYBOARD_LEGEND && L->key_code[i] / 10 == top_row && e[3] <= L->key[i].y + 1)
      row_y = fmin(row_y, d->y);
  }
  for (int i = 0; row_y < DBL_MAX && i < L->key_count; i++)
    if (L->key_code[i] / 10 == top_row)
      letter_y[i] = row_y;
  /* Two label lines beside the display, and the letters: the vertex memory carries their text. */
  size_t label_copy = label && column ? strlen(label) + 1 : 0;
  size_t bytes = vertices * sizeof(np_face_path_vertex) + label_copy + 2 * letters;
  size_t most = L->draw_count + guests + 2 + letters;
  np_face_draw *draw = malloc(most * sizeof *draw);
  int *under_key = malloc(most * sizeof *under_key);   /* the host key a drawn legend is under, else -1 */
  np_face_path_vertex *memory = bytes ? malloc(bytes) : NULL;
  if (!draw || !under_key || (bytes && !memory)) {
    free(draw);
    free(under_key);
    free(memory);
    free(guest_to);
    free(beneath);
    np_face_layout_free(&G);
    return false;
  }
  size_t n = 0, used = 0;
  bool placed = false;
  uint32_t ink = 0;
  for (size_t i = 0; i <= L->draw_count; i++) {
    bool end = i == L->draw_count;
    const np_face_draw *d = end ? NULL : &L->draw[i];
    int key = end ? -1 : legend_key(L, board, i);
    bool replaced = key == KEYBOARD_LEGEND ? g->guest != NULL : key >= 0 && guest_key[key] >= 0;
    double e[4] = {0};
    if (d)
      item_extent(d, e);
    bool emblem = d && label && under && d->tag != NP_FACE_TAG_FRAME && key < 0 && extent_inside(e, band, 1);
    if (d && label && column && script_from <= script_to && e[0] >= script_from - 1 && e[2] <= script_to + 1 &&
        beside_display(L, board, d, frame))
      emblem = true;   /* the Continuous Memory script beside the display */
    if (emblem) {
      if (!ink && (d->kind == NP_FACE_PATH || d->kind == NP_FACE_TEXT))
        ink = d->fill;
      emblem_top = fmin(emblem_top, e[1]);
      emblem_bottom = fmax(emblem_bottom, e[3]);
    }
    if ((replaced || end) && !placed) { /* the guest's key artwork, where the host's began */
      placed = true;
      for (size_t k = 0; k < G.draw_count; k++) {
        if (guest_to[k] < 0 || beneath[k])   /* a legend under its key: over the host's items, below */
          continue;
        np_face_draw t = guest_to[k] == KEYBOARD_LEGEND ? fit_item(G.draw[k], guest_board, board)
                                                        : fit_item(G.draw[k], G.key[guest_key[guest_to[k]]], L->key[guest_to[k]]);
        /* A key's pressed and resting art ("when key CODE 1|0", the pivot press) and its legends
           answer to the host's key: the HP-67E's are the 67's key one row down, another code. */
        if (guest_to[k] != KEYBOARD_LEGEND && (t.when_key || t.tag == NP_FACE_TAG_KEY_LEGEND ||
                                               t.tag == NP_FACE_TAG_KEY_FRONT))
          t.key = L->key_code[guest_to[k]];
        if (t.kind == NP_FACE_TEXT && !t.font)
          t.font = np_face_font_data(g->guest, t.bold, NULL);
        if (t.kind == NP_FACE_PATH) {
          memcpy(memory + used, t.path, (size_t)t.path_count * sizeof *memory);
          t.path = memory + used;
          used += (size_t)t.path_count;
        }
        under_key[n] = -1;
        draw[n++] = t;
      }
      char *letter = (char *)(memory + vertices) + label_copy;
      for (int i = 0; letters && i < L->key_count; i++) {
        int col = L->key_code[i] % 10;
        if (L->key_code[i] / 10 != top_row || col < 1 || (size_t)col > letters || guest_key[i] < 0)
          continue;
        np_face_box from = G.key[guest_key[i]], to = L->key[i];
        np_face_draw t = letter_style;
        letter[0] = g->top_letters[col - 1];
        letter[1] = 0;
        t.text = letter;
        letter += 2;
        t.align = NP_FACE_ALIGN_CENTER;
        t.x = to.x + to.w / 2.0;
        t.y = letter_y[i];
        t.size *= fmin((double)to.w / from.w, (double)to.h / from.h);
        if (!t.font)
          t.font = np_face_font_data(g->guest, NP_FACE_REGULAR, NULL);
        under_key[n] = -1;
        draw[n++] = t;
      }
    }
    if (d && !replaced && !emblem) {
      under_key[n] = -1;
      draw[n++] = *d;
    }
  }
  for (size_t k = 0; k < G.draw_count; k++)
    if (guest_to[k] >= 0 && guest_to[k] < KEYBOARD_LEGEND && beneath[k]) {
      np_face_draw t = fit_item(G.draw[k], G.key[guest_key[guest_to[k]]], L->key[guest_to[k]]);
      if (t.kind == NP_FACE_TEXT && !t.font)
        t.font = np_face_font_data(g->guest, t.bold, NULL);
      if (t.kind == NP_FACE_PATH) {   /* the guest's layout is freed below */
        memcpy(memory + used, t.path, (size_t)t.path_count * sizeof *memory);
        t.path = memory + used;
        used += (size_t)t.path_count;
      }
      under_key[n] = guest_to[k];
      draw[n++] = t;
    }
  free(guest_to);
  free(beneath);
  np_face_layout_free(&G);
  /* The legends under a key, fitted from the guest, go where the host has room: between the keys
     and what is under them (the next keys, the nameplate's frame), a key row's together, centred
     there when they would reach it, and smaller only when they cannot fit (the landscape
     Woodstock faces). */
  for (int i = 0; g->row_shift && i < L->key_count; i++) {
    int row = L->key_code[i] / 10;
    bool first = true;
    for (int j = 0; j < i; j++)
      first = first && L->key_code[j] / 10 != row;
    if (!first)
      continue;
    double top = DBL_MAX, bottom = -DBL_MAX, key_bottom = -DBL_MAX, floor_y = DBL_MAX;
    for (int r = i; r < L->key_count; r++) {
      if (L->key_code[r] / 10 != row)
        continue;
      double kb = L->key[r].y + L->key[r].h, x0 = L->key[r].x, x1 = L->key[r].x + L->key[r].w;
      key_bottom = fmax(key_bottom, kb);
      for (size_t k = 0; k < n; k++) {
        double e[4];
        item_extent(&draw[k], e);
        if (under_key[k] == r) {
          double ink[4];
          ink_extent(&draw[k], ink);
          top = fmin(top, ink[1]);
          bottom = fmax(bottom, ink[3]);
        }
        if (draw[k].tag == NP_FACE_TAG_FRAME && e[1] >= kb - 1 && e[0] < x1 && e[2] > x0)
          floor_y = fmin(floor_y, e[1]);
      }
      for (int j = 0; j < L->key_count; j++)
        if (L->key[j].y >= kb && L->key[j].x < x1 && L->key[j].x + L->key[j].w > x0)
          floor_y = fmin(floor_y, L->key[j].y);
    }
    if (top > bottom || floor_y == DBL_MAX)
      continue;
    double margin = 0.12 * (floor_y - key_bottom);
    if (bottom <= floor_y - margin)
      continue;
    double room = floor_y - margin - (key_bottom + margin);
    double f = room < bottom - top ? fmax(room, 1) / (bottom - top) : 1;
    double centre = (key_bottom + floor_y) / 2, middle = (top + bottom) / 2;
    for (size_t k = 0; k < n; k++)
      if (under_key[k] >= 0 && L->key_code[under_key[k]] / 10 == row) {
        np_face_draw *d = &draw[k];
        if (d->kind == NP_FACE_PATH) {   /* about its box's centre, as a text about its anchor */
          double e[4];
          item_extent(d, e);
          double cx = (e[0] + e[2]) / 2, cy = (e[1] + e[3]) / 2, to = centre + (cy - middle) * f;
          d->px = cx + (d->px - cx) * f;
          d->py = to + (d->py - cy) * f;
          d->psx *= f;
          d->psy *= f;
        } else {
          d->y = centre + (d->y - middle) * f;
          d->size *= f;
        }
      }
  }
  free(under_key);
  if (label) {
    np_face_draw t = {.kind = NP_FACE_TEXT, .align = NP_FACE_ALIGN_CENTER, .text = label, .font = g->label_font,
                      .fill = ink ? ink : 0xffd5d0c8u};
    size_t length = strlen(label);
    if (under) {
      /* Where the emblem was, or midway between the covers and the nameplate. */
      double top = emblem_top < emblem_bottom ? emblem_top : keys_bottom;
      double bottom = emblem_top < emblem_bottom ? emblem_bottom : plate;
      /* Clear of the legends under the bottom row's caps (the HP-67's): below their ink. */
      double legends = -DBL_MAX;
      for (size_t k = 0; k < n; k++) {
        double e[4];
        item_extent(&draw[k], e);
        if ((draw[k].kind == NP_FACE_TEXT || (draw[k].kind == NP_FACE_PATH && draw[k].uniform)) &&
            draw[k].tag != NP_FACE_TAG_FRAME && e[1] >= caps - 1 &&
            e[3] < plate && e[0] < right && e[2] > left) {
          double ink[4];
          ink_extent(&draw[k], ink);
          legends = fmax(legends, ink[3]);
        }
      }
      double room = plate - keys_bottom;
      if (legends > -DBL_MAX) {
        /* Down to the case under them: the first piece across the keyboard that reaches past the
           nameplate's top (the 25C's and 29C's dark strip), else the nameplate. */
        double floor_y = plate;
        for (size_t k = 0; k < n; k++) {
          double e[4];
          item_extent(&draw[k], e);
          if (draw[k].kind != NP_FACE_TEXT && e[1] > legends && e[1] < floor_y && e[3] > plate &&
              e[2] - e[0] >= 0.5 * (right - left) && e[0] < right && e[2] > left)
            floor_y = e[1];
        }
        top = legends + LABEL_GAP * room;
        bottom = floor_y - LABEL_GAP * room;
      }
      t.x = (left + right) / 2;
      t.y = (top + bottom) / 2;
      /* Its capitals (0.72 em in Heros) take at most 85% of the band. */
      t.size = fmin(fmin(room * LABEL_SIZE, (bottom - top) * 0.85 / 0.72), (right - left) * 0.85 / (0.62 * length));
    } else if (column) {
      /* Beside the display, on two lines as the script ("Panamatik" over the model's name). */
      char *copy = (char *)(memory + vertices);
      strcpy(copy, label);
      char *second = strchr(copy, ' ');
      double cx = (frame[2] + badge) / 2, cy = (frame[1] + frame[3]) / 2, w = badge - frame[2], h = frame[3] - frame[1];
      if (second) {
        *second++ = 0;
        size_t longest = strlen(copy) > strlen(second) ? strlen(copy) : strlen(second);
        t.size = fmin(h * 0.2, w * 0.85 / (0.62 * longest));
        np_face_draw first = t;
        first.text = copy;
        first.x = cx;
        first.y = cy - 0.62 * t.size;
        draw[n++] = first;
        t.text = second;
        t.y = cy + 0.62 * t.size;
      } else {
        t.text = copy;
        t.size = fmin(h * 0.3, w * 0.85 / (0.62 * length));
        t.y = cy;
      }
      t.x = cx;
    } else if (L->switch_count >= 1) {
      /* Above the top key row, under the slide switches (the Spice faces), in their labels' ink. */
      double top = 0, bottom = board.y;
      for (int k = 0; k < L->switch_count; k++) {
        int number = L->switch_number[k];
        top = fmax(top, L->switch_box[k].y + L->switch_box[k].h);
        for (int p = 0; number >= 0 && number < NP_FACE_MAX_SWITCHES && p < NP_FACE_MAX_POSITIONS; p++)
          if (L->switch_has_label[number][p]) {
            np_face_box b = L->switch_label[number][p];
            top = fmax(top, b.y + b.h);
            for (size_t k2 = 0; !ink && k2 < n; k2++)
              if (draw[k2].kind == NP_FACE_TEXT && draw[k2].x >= b.x && draw[k2].x <= b.x + b.w &&
                  draw[k2].y >= b.y && draw[k2].y <= b.y + b.h && (draw[k2].fill >> 24) == 0xff)
                ink = draw[k2].fill;
          }
      }
      if (bottom - top >= 0.012 * L->height) {
        t.x = (left + right) / 2;
        t.y = (top + bottom) / 2;
        t.size = fmin((bottom - top) * 0.62, (right - left) * 0.85 / (0.62 * length));
      } else if (frame[0] <= frame[2]) {
        /* No room there either (a landscape Spice face, its switches beside the keys): above the
           switches' fascia, under the display, across the switches. */
        double from = DBL_MAX, to = -DBL_MAX, fascia = DBL_MAX;
        for (int k2 = 0; k2 < L->switch_count; k2++) {
          np_face_box b = L->switch_box[k2];
          from = fmin(from, b.x);
          to = fmax(to, b.x + b.w);
          fascia = fmin(fascia, b.y);
          int number = L->switch_number[k2];
          for (int p = 0; number >= 0 && number < NP_FACE_MAX_SWITCHES && p < NP_FACE_MAX_POSITIONS; p++)
            if (L->switch_has_label[number][p]) {
              np_face_box c = L->switch_label[number][p];
              from = fmin(from, c.x);
              to = fmax(to, c.x + c.w);
              fascia = fmin(fascia, c.y);
            }
        }
        for (size_t k2 = 0; k2 < n; k2++) {   /* a strip the switches sit in */
          double e[4];
          item_extent(&draw[k2], e);
          if (draw[k2].kind != NP_FACE_TEXT && e[1] < fascia && e[1] >= frame[3] && e[0] <= from && e[2] >= to)
            fascia = e[1];
        }
        bool clear = fascia - frame[3] >= 0.03 * L->height;
        for (int k2 = 0; clear && k2 < L->key_count; k2++) {
          np_face_box b = key_area(L, k2);
          clear = b.x >= to || b.x + b.w <= from || b.y >= fascia || b.y + b.h <= frame[3];
        }
        if (clear) {
          t.x = (from + to) / 2;
          t.y = (frame[3] + fascia) / 2;
          t.size = fmin((fascia - frame[3]) * 0.42, (to - from) * 0.85 / (0.62 * length));
        }
      }
    }
    if (t.size > 0)
      draw[n++] = t;
  }
  free(L->draw);
  free(L->guise_memory);
  L->draw = draw;
  L->draw_count = n;
  L->guise_memory = memory;
  return true;
}

void np_face_layout_free(np_face_layout *L) {
  if (!L)
    return;
  free(L->draw);
  free(L->stretch_path_memory);
  free(L->overlay_memory);
  free(L->guise_memory);
  free(L->keymap_memory);
  memset(L, 0, sizeof *L);
}

