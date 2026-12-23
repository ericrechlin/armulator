#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-2.0-or-later
"""Every legend on a key's front stretches with the key, as the Voyager keys' do.

    python3 hp30b/tests/stretch_test.py [--30b DIR] [--10b DIR] [--35s DIR]

A pressed key's front is taller, and what is printed on it is stretched the same way (a letter by the text's
yscale, a sign made of paths, lines and rectangles by being drawn stretched). For every key of the 30b, the
30b with its overlay, the 20b, the 10bII+ and the 10bII+'s RPN face this reads the face's own lines and checks
that the key's front legend, drawn pressed, is as much taller than it is at rest as the front is: every text
carries the yscale, and the legend as a whole is 1.095 times as tall.
"""
import argparse
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "hp30b/tools"))
sys.path.insert(0, str(ROOT / "hp10bii/tools"))
import gen_face as G  # noqa: E402
import gen_face_10b  # noqa: E402

sys.path.insert(0, str(ROOT / "hp35s/tools"))
import gen_face_35s  # noqa: E402

STRETCH = 1.095
failures = []


def check(name, good, detail=""):
    print(("ok    " if good else "FAIL  ") + name + (f" — {detail}" if detail and not good else ""))
    if not good:
        failures.append(name)


def legend_items(lines, code, state, colour):
    """(kind, top, bottom, yscale) of the items printed in `colour` on key `code` in `state`, in drawing order"""
    prefix = f"when key {code} {state} "
    items, current = [], None
    for line in lines:
        if line.startswith("path+"):
            words, continued = line.split()[1:], True
        elif line.startswith(prefix):
            words, continued = line[len(prefix):].split(), False
        else:
            current = None if not line.startswith("path+") else current
            continue
        if continued:
            if current is not None:
                current[1].extend(words)
            continue
        kind = words[0]
        if kind == "text" and words[4] == colour:
            y, size = float(words[2]), float(words[3])
            scale = float(words[words.index("yscale") + 1]) if "yscale" in words else 1.0
            items.append([kind, [], (y - .35 * size * scale, y + .35 * size * scale, scale)])
            current = None
        elif kind == "path" and words[1] == colour:
            current = items[-1:] and None
            items.append([kind, words[2:], None])
            current = items[-1]
        elif kind == "line" and words[6] == colour:
            y1, y2 = float(words[2]), float(words[4])
            items.append([kind, [], (min(y1, y2), max(y1, y2), 1.0)])
            current = None
        elif kind in ("rect", "ellipse") and colour in words and (kind == "ellipse" or "fill" in words and words[-1] == colour):
            y, h = float(words[2]), float(words[4])
            items.append([kind, [], (y, y + h, 1.0)])
            current = None
        else:
            current = None
    out = []
    for kind, rest, box in items:
        if kind == "path":
            ys, i, last = [], 0, None
            while i < len(rest):
                n = {"M": 2, "L": 2, "Q": 4, "C": 6}[rest[i]]
                ys += [float(v) for v in rest[i + 2:i + 1 + n:2]]
                i += 1 + n
            box = (min(ys), max(ys), 1.0)
        out.append((kind, *box))
    return out


def check_face(path, colour):
    lines = path.read_text(encoding="utf-8").splitlines()
    codes = sorted({int(l.split()[2]) for l in lines if l.startswith("when key ")})
    tested = 0
    bad = []
    for code in codes:
        rest, down = legend_items(lines, code, 0, colour), legend_items(lines, code, 1, colour)
        if not rest and not down:
            continue
        height = lambda items: max(i[2] for i in items) - min(i[1] for i in items)
        if len(rest) != len(down):
            bad.append((code, f"{len(rest)} items at rest, {len(down)} pressed"))
            continue
        if height(rest) < 1:
            continue
        tested += 1
        unstretched = [k for k, *_ in rest if k == "text"] and any(d[3] < STRETCH - .01 for d in down if d[0] == "text")
        ratio = height(down) / height(rest)
        if unstretched or abs(ratio - STRETCH) > .03:
            bad.append((code, f"pressed legend {ratio:.3f} times as tall, not {STRETCH}"))
    check(f"{path.name}: the front legend of each of the {tested} keys with one stretches with its key", not bad, str(bad[:6]))


def main():
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--30b", dest="d30", type=Path, default=ROOT / "hp30b/faces", help="the folder of the 30b's faces")
    parser.add_argument("--35s", dest="d35", type=Path, default=ROOT / "hp35s/faces", help="the folder of the 35s's face")
    parser.add_argument("--10b", dest="d10", type=Path, default=ROOT / "hp10bii/faces", help="the folder of the 10bII+'s faces")
    arguments = parser.parse_args()
    for name, model in (("30b", "30b"), ("30b-overlay", "30b"), ("20b", "20b")):
        for face in (f"{name}.face", f"{name}-wide.face"):
            check_face(arguments.d30 / face, G.MODELS[model]["blue"])
    for name in ("10b.face", "10b-rpn.face", "10b-wide.face", "10b-rpn-wide.face"):
        check_face(arguments.d10 / name, gen_face_10b.ORANGE)
    for face in sorted(arguments.d35.glob("35s*.face")):
        for colour in (gen_face_35s.cool(gen_face_35s.BLUE), gen_face_35s.cool(gen_face_35s.RED)):
            check_face(face, colour)
    sys.exit(1 if failures else 0)


if __name__ == "__main__":
    main()
