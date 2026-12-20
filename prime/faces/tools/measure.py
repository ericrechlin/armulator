#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-2.0-or-later
"""Measure the reference picture for the generator: key colors and every legend's ink box.

    python3 measure.py PICTURE.png OUT.json

The picture is not ours and is not kept here; the JSON is. Run again only if the
picture or legends.py changes.
"""
import json
import sys

import numpy as np
from PIL import Image

from legends import KEYS, cap_box, split_of

rgba = np.array(Image.open(sys.argv[1]).convert('RGBA')).astype(float)
pic = rgba[..., :3]
lum = pic @ [0.299, 0.587, 0.114]


def med(x, y, r=2):
    return np.median(pic[y - r:y + r + 1, x - r:x + r + 1].reshape(-1, 3), 0)


def hexc(c):
    return '#' + ''.join(f'{int(round(v)):02x}' for v in c)


# Ink colors: the core of the printed strokes, sampled from the picture.
def core(box, target, keep=0.25):
    x0, y0, x1, y1 = box
    a = pic[y0:y1, x0:x1].reshape(-1, 3)
    d = np.linalg.norm(a - np.array(target), axis=1)
    return np.median(a[d <= np.quantile(d, 0.02) + 12], 0)


def inks(zone_bg, candidates, region):
    """alpha maps, one per candidate ink, each pixel given to the ink that explains it best"""
    alphas, errors = [], []
    for ink in candidates:
        v = ink - zone_bg
        a = np.clip((region - zone_bg) @ v / max(1.0, v @ v), 0, 1)
        alphas.append(a)
        errors.append(np.linalg.norm(region - (zone_bg + a[..., None] * v), axis=2))
    best = np.argmin(np.stack(errors), axis=0)
    return [np.where((best == i) & (errors[i] < 70), a, 0) for i, a in enumerate(alphas)]


def ink_box(alpha, x0, y0):
    """the ink's box, edges refined to a fraction of a pixel by the outermost coverage"""
    ys, xs = np.where(alpha > 0.5)
    if not len(xs):
        return None
    a, b, c, d = xs.min(), ys.min(), xs.max(), ys.max()

    def frac(line):
        return float(np.clip(line.max(initial=0), 0, 1))
    left = a - (frac(alpha[b:d + 1, a - 1]) if a > 0 else 0)
    right = c + 1 + (frac(alpha[b:d + 1, c + 1]) if c + 1 < alpha.shape[1] else 0)
    top = b - (frac(alpha[b - 1, a:c + 1]) if b > 0 else 0)
    bottom = d + 1 + (frac(alpha[d + 1, a:c + 1]) if d + 1 < alpha.shape[0] else 0)
    area = float(alpha[max(0, b - 1):d + 2, max(0, a - 1):c + 2].sum())
    return [round(float(v), 2) for v in (x0 + left, y0 + top, x0 + right, y0 + bottom, area)]


INK = {
    'white': np.array((250., 250., 250.)), 'black': np.array((12., 12., 12.)),
    'sky': np.array((90., 168., 208.)), 'blue': np.array((0., 62., 164.)),
    'orange': np.array((232., 118., 36.)), 'rust': np.array((160., 80., 24.)),
}

out = {}
for key in KEYS:
    x0, y0, x1, y1 = cap_box(key)
    split = split_of(key)
    black = key['kind'] != 'metal'
    rec = dict(
        top=[hexc(med(x0 + 4, y0 + 7, 1)), hexc(med(x0 + 4, split - 6, 1))],
        front=[hexc(med(x0 + 6, split + 7)), hexc(med(x0 + 6, y1 - 8))],
        edge_top=hexc(med(x0 + 12, y0, 0)), side_l=hexc(med(x0 + 1, split - 9, 0)),
        side_r=hexc(med(x1 - 2, split - 9, 0)), well=[hexc(med(key['well'][0] + 3, y0 + 3, 1)),
                                                     hexc(med(key['well'][0] + 3, y1 - 3, 1))],
        legends={})
    face = key.get('face', 'black')
    topink = 'white' if black or face in ('dark', 'orange', 'blue') else 'black'
    for zone in ('top', 'blue', 'orange'):
        if zone == 'top':
            zy0, zy1 = y0 + 4, split - 2
            names = [topink]
        else:
            zy0, zy1 = split + 3, y1 - 1
            names = ['sky'] if black else ['blue', 'orange', 'rust']
        found = []
        for legend in key[zone]:
            xa, xb = (legend[2], legend[3]) if len(legend) > 2 else (x0 + 5, x1 - 5)
            region = pic[zy0:zy1, xa:xb]
            bg = np.median(region.reshape(-1, 3), 0)
            if zone == 'top':
                bg = np.median(np.concatenate([region[:, :3], region[:, -3:]], 1).reshape(-1, 3), 0)
            maps = inks(bg, [INK[n] for n in names], region)
            if zone == 'blue' and not black:
                alpha = maps[0]
            elif zone == 'orange':
                alpha = maps[1] + maps[2]
                if len(legend) <= 2:
                    cut = max(0, int((x0 + x1) // 2 + 12 - xa))
                    alpha[:, :cut] = 0
            else:
                alpha = maps[0]
            if zone == 'blue' and not black and len(legend) <= 2 and key['orange']:
                pass
            box = ink_box(alpha, xa, zy0)
            ink = None
            if box:
                strong = region[alpha > 0.85]
                if len(strong):
                    ink = hexc(np.median(strong, 0))
            found.append(dict(box=box, ink=ink))
        rec['legends'][zone] = found
    out[key['code']] = rec


# ---- the case ----------------------------------------------------------
def silhouette(x_from, step):
    return next((x for x in (range(0, 1118) if step > 0 else range(1117, -1, -1))
                 if rgba[x_from, x, 3] > 127), None)


rows = sorted(set(list(range(0, 70, 3)) + list(range(70, 2100, 70)) + list(range(2100, 2381, 6))
                  + [1253, 2350, 2360, 2370, 2376, 2380]))
out['outline'] = [[y, silhouette(y, 1), silhouette(y, -1) + 1] for y in rows]

# the dark line round the metal plate: searched inward along rays from the plate's middle
line = []
for deg in list(range(90, 271, 3)):
    a = np.radians(deg)
    dx, dy = np.sin(a), -np.cos(a)            # 180 deg: straight down
    cx, cy = 559.0, 1900.0
    far = 0
    while True:
        x, y = int(round(cx + dx * far)), int(round(cy + dy * far))
        if not (0 <= x < 1118 and 0 <= y < 2381) or rgba[y, x, 3] < 128:
            break
        far += 1
    # inward from the silhouette: the first dark pixel
    for r in range(far - 1, far - 60, -1):
        x, y = int(round(cx + dx * r)), int(round(cy + dy * r))
        if lum[y, x] < 75:
            line.append([round(cx + dx * r, 1), round(cy + dy * r, 1)])
            break
out['plate_line'] = line

# the chrome rim outside that line: its width and two colors, point by point
path = [[1091.2, float(y)] for y in range(1256, 1900, 80)] + line + \
    [[26.0, float(y)] for y in range(1816, 1250, -80)]
rim = []
for i, p in enumerate(path):
    a, b = path[max(0, i - 1)], path[min(len(path) - 1, i + 1)]
    length = np.hypot(b[0] - a[0], b[1] - a[1])
    nx, ny = (b[1] - a[1]) / length, -(b[0] - a[0]) / length

    def at(d):
        x, y = int(round(p[0] + nx * d)), int(round(p[1] + ny * d))
        inside = 0 <= x < 1118 and 0 <= y < 2381 and rgba[y, x, 3] > 127
        return pic[y, x] if inside else None

    width = next((d for d in range(1, 60) if at(d) is None), 60)

    def color(lo, hi):
        found = [c for c in (at(d) for d in range(lo, max(lo + 1, hi))) if c is not None]
        return hexc(np.median(found, 0)) if found else '#000000'

    mid = color(2, 6) if width >= 11 else color(2, max(3, width // 2))
    bright = color(9, min(width - 2, 23)) if width >= 11 else color(width // 2, width - 1)
    rim.append([p[0], p[1], round(float(nx), 3), round(float(ny), 3), width, mid, bright])
out['rim'] = rim

# the plate's own brightness down its length, between and beside the keys
wells = [k['well'] for k in KEYS if k['kind'] == 'metal']
# always the same columns, those no key stands in: otherwise the light across the plate would
# show up as bands down it
gutters = [x for x in range(36, 1082) if not any(wx - 3 <= x <= wx + ww + 3 for wx, wy, ww, wh in wells)]
rows = list(range(1258, 2372, 8))
samples = []
for y in rows:
    xs = [x for x in gutters if rgba[y, x, 3] > 127 and lum[y, x] > 60]
    if y > 2250:                     # the plate narrows: take its middle
        xs = [x for x in xs if 300 < x < 820] or [x for x in range(300, 820) if rgba[y, x, 3] > 127 and lum[y, x] > 60]
    samples.append(np.median(pic[max(0, y - 3):y + 4, xs], axis=(0, 1)))
samples = np.array(samples, float)


def blurred(values, weights):
    """a moving average down the rows that leaves the ends' slopes as they are"""
    n = len(weights) // 2
    padded = np.pad(values, ((n, n), (0, 0)), mode='reflect', reflect_type='odd')
    weights = weights / weights.sum()
    return np.stack([np.convolve(padded[:, k], weights, 'valid') for k in range(values.shape[1])], axis=1)


# Between the keys the metal brightens and darkens once for every row: that is the keys' shading,
# not the plate's light, so average it away over one row (136 px). Below the keys keep the detail.
fine = blurred(samples, np.exp(-0.5 * (np.arange(-4, 5) / 1.5) ** 2))
level = blurred(fine, np.ones(17))
share = np.clip((2090 - np.array(rows)) / 100, 0, 1)[:, None]
profile = [[y, hexc(c)] for y, c in zip(rows, np.clip(level * share + fine * (1 - share), 0, 255))]
out['plate_profile'] = profile

# the round button's sheen by angle (clockwise from the top), and its lip
def ring(radius, deg):
    a = np.radians(deg)
    return med(int(round(558.75 + radius * np.sin(a))), int(round(1097 - radius * np.cos(a))), 3)


out['dpad'] = [hexc((ring(45, d) + 2 * ring(75, d) + ring(100, d)) / 4) for d in range(0, 360, 5)]
out['dpad_lip'] = [hexc(ring(119, d)) for d in range(0, 360, 5)]
def bright_box(x0, y0, x1, y1, limit):
    ys, xs = np.nonzero(lum[y0:y1, x0:x1] > limit)
    return [int(x0 + xs.min()), int(y0 + ys.min()), int(x0 + xs.max() + 1), int(y0 + ys.max() + 1)]


out['title'] = bright_box(70, 45, 700, 112, 110)
out['roundel'] = bright_box(945, 30, 1045, 122, 110)
out['ticks'] = [hexc(med(558, 1010, 0)), hexc(med(472, 1096, 0)), hexc(med(645, 1096, 0))]
json.dump(out, open(sys.argv[2], 'w'), indent=None, separators=(',', ':'))
for key in KEYS:
    r = out[key['code']]
    for zone in ('top', 'blue', 'orange'):
        for legend, f in zip(key[zone], r['legends'][zone]):
            b = f['box']
            print(key['code'], key['name'], zone, legend[1],
                  'MISSING' if not b else f'x {b[0]}..{b[2]} y {b[1]}..{b[3]}', f['ink'])
