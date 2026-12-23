# SPDX-License-Identifier: GPL-2.0-or-later
"""The last step of every face's generator: the pieces of a sign that touch become one path.

    python3 lite/tools/joined.py FILE.face ...       (each file is rewritten; one that is done stays as it is)

Two shapes that only touch leave a line between them, as each covers the pixels there in part. One path has no such
line, as the engine fills whatever its contours enclose together (nonzero winding): so they all have to run the same
way round.
"""
import sys
from math import cos, hypot, radians, sin

SMALL = .16         # of the face's width: a sign's pieces are no larger
NEAR = .4           # units of the face: closer than this, two pieces touch
THIN = 2.6          # units: half the width of a line whose round ends need no curves
ROUND = .5523       # a quarter of a circle as one cubic curve


def number(value):
    return "%g" % (round(value, 1) or 0)


class Shape:
    """One drawing line of a face, with its contours: lists of steps ('M' or 'L', point) and ('Q' or 'C', points...)."""

    def __init__(self, prefix, words):
        self.prefix, self.kind, self.color, self.anchor, self.contours = prefix, words[0], None, "", []
        if any(word in words for word in ("texture", "gradient", "stroke")):
            return
        if "uniform" in words:
            at = words.index("uniform")
            self.anchor = " " + " ".join(words[at:at + 3])
            words = words[:at] + words[at + 3:]
        if self.kind == "path" and words[2] == "M":
            self.color = words[1]
            self.add(words[2:])
        elif self.kind == "line" and len(words) == 7:
            self.color = words[6]
            self.stroke(*map(float, words[1:6]))
        elif self.kind == "ellipse" and len(words) == 7 and words[5] == "fill":
            self.color = words[6]
            x, y, w, h = map(float, words[1:5])
            self.box(x, y, w, h, w / 2, h / 2)
        elif self.kind == "rect" and words[-2] == "fill" and len(words) in (7, 9):
            self.color = words[-1]
            x, y, w, h = map(float, words[1:5])
            r = min(float(words[6]), w / 2, h / 2) if len(words) == 9 else 0
            self.box(x, y, w, h, r, r)

    def add(self, words):
        """a path's commands, also those of its next lines"""
        at = 0
        while at < len(words):
            count = {"M": 2, "L": 2, "Q": 4, "C": 6}[words[at]]
            values = [float(word) for word in words[at + 1:at + 1 + count]]
            if words[at] == "M":
                self.contours.append([])
            self.contours[-1].append((words[at], *zip(values[::2], values[1::2])))
            at += 1 + count

    def box(self, x, y, w, h, rx, ry):
        if not rx or not ry:
            self.contours = [[("M", (x, y)), ("L", (x + w, y)), ("L", (x + w, y + h)), ("L", (x, y + h))]]
            return
        kx, ky, right, bottom = rx * (1 - ROUND), ry * (1 - ROUND), x + w, y + h
        steps = [("M", (x + rx, y)), ("L", (right - rx, y)), ("C", (right - kx, y), (right, y + ky), (right, y + ry)),
                 ("L", (right, bottom - ry)), ("C", (right, bottom - ky), (right - kx, bottom), (right - rx, bottom)),
                 ("L", (x + rx, bottom)), ("C", (x + kx, bottom), (x, bottom - ky), (x, bottom - ry)),
                 ("L", (x, y + ry)), ("C", (x, y + ky), (x + kx, y), (x + rx, y))]
        self.contours = [[step for before, step in zip([None, *steps], steps) if step[0] != "L" or step[1] != before[-1]]]

    def stroke(self, x0, y0, x1, y1, width):
        """a line has round ends; those of a thin one as a few straight pieces, as nobody sees the difference"""
        length, r = hypot(x1 - x0, y1 - y0), width / 2
        ax, ay = ((x1 - x0) / length * r, (y1 - y0) / length * r) if length else (r, 0)
        steps = []
        for x, y, ax, ay in ((x1, y1, ax, ay), (x0, y0, -ax, -ay)):         # from one side round the end to the other
            bx, by, k = -ay, ax, ROUND
            steps.append(("L", (x - bx, y - by)))
            if r <= THIN:
                for turn in (-45, 0, 45):
                    c, s = cos(radians(turn)), sin(radians(turn))
                    steps.append(("L", (x + ax * c + bx * s, y + ay * c + by * s)))
                steps.append(("L", (x + bx, y + by)))
                continue
            steps.append(("C", (x - bx + ax * k, y - by + ay * k), (x + ax - bx * k, y + ay - by * k), (x + ax, y + ay)))
            steps.append(("C", (x + ax + bx * k, y + ay + by * k), (x + bx + ax * k, y + by + ay * k), (x + bx, y + by)))
        self.contours = [[("M", steps[0][1]), *steps[1:]]]

    def outlines(self):
        """the contours as polygons"""
        out = []
        for contour in self.contours:
            points = []
            for _, *step in contour:
                if len(step) == 1:
                    points.append(step[0])
                    continue
                hull = [points[-1], *step]
                for part in range(1, 9):
                    t, row = part / 8, hull
                    while len(row) > 1:
                        row = [((1 - t) * a[0] + t * b[0], (1 - t) * a[1] + t * b[1]) for a, b in zip(row, row[1:])]
                    points.append(row[0])
            out.append(points)
        return out

    def bounds(self):
        xs, ys = zip(*(point for outline in self.outlines() for point in outline))
        return min(xs), min(ys), max(xs), max(ys)

    def clockwise(self):
        """the contours, turned round if the shape as a whole runs the other way"""
        area = sum(a[0] * b[1] - b[0] * a[1] for outline in self.outlines() for a, b in zip(outline, outline[1:] + outline[:1]))
        if area >= 0:
            return self.contours
        out = []
        for contour in self.contours:
            ends = [step[-1] for step in contour]
            turned = [("M", ends[-1])]
            for (kind, *points), to in zip(reversed(contour[1:]), reversed(ends[:-1])):
                turned.append((kind, *reversed(points[:-1]), to))
            out.append(turned)
        return out


def within(point, outlines):
    x, y, turns = *point, 0
    for outline in outlines:
        for (ax, ay), (bx, by) in zip(outline, outline[1:] + outline[:1]):
            if (ay <= y) != (by <= y) and x < ax + (y - ay) / (by - ay) * (bx - ax):
                turns += 1 if by > ay else -1
    return turns != 0


def close(a, b):
    """whether the outlines of `a` come up to the shape of `b`"""
    for outline in a:
        for (ax, ay), (bx, by) in zip(outline, outline[1:] + outline[:1]):
            steps = max(1, int(hypot(bx - ax, by - ay)))
            for step in range(steps):
                x, y = ax + (bx - ax) * step / steps, ay + (by - ay) * step / steps
                if within((x, y), b):
                    return True
                for other in b:
                    for (cx, cy), (dx, dy) in zip(other, other[1:] + other[:1]):
                        along = (dx - cx) ** 2 + (dy - cy) ** 2
                        t = max(0, min(1, ((x - cx) * (dx - cx) + (y - cy) * (dy - cy)) / along)) if along else 0
                        if hypot(cx + t * (dx - cx) - x, cy + t * (dy - cy) - y) < NEAR:
                            return True
    return False


def touch(a, b):
    (ax, ay, bx, by), (cx, cy, dx, dy) = a.bounds(), b.bounds()
    if ax > dx + NEAR or cx > bx + NEAR or ay > dy + NEAR or cy > by + NEAR:
        return False
    first, second = a.outlines(), b.outlines()
    return close(first, second) or close(second, first)


def path(shapes):
    rows, row = [], []
    for contour in (contour for shape in shapes for contour in shape.clockwise()):
        for kind, *points in contour:
            words = [kind, *(number(value) for point in points for value in point)]
            if len(row) + len(words) > 48:
                rows, row = [*rows, row], []
            row += words
    first = shapes[0]
    head = f"{first.prefix}path {first.color}{first.anchor}"
    return "\n".join(f"{'path+' if at else head} {' '.join(words)}" for at, words in enumerate([*rows, row]))


def joined(text):
    """A face file's text with every sign's touching pieces in one path."""
    items = []          # [text of the item, its shape or None]
    size = 0
    for line in text.splitlines():
        words = line.split()
        if words and words[0] == "path+":
            items[-1][0] += "\n" + line
            if items[-1][1] and items[-1][1].color:
                items[-1][1].add(words[1:])
            continue
        if words and words[0] == "size":
            size = min(map(float, words[1:3]))
        skip = 4 if words[:2] == ["when", "key"] else 2 if words[:1] == ["cap"] else 0
        kind = words[skip] if len(words) > skip else ""
        shape = Shape(" ".join(words[:skip]) + " " * bool(skip), words[skip:]) if kind in ("path", "line", "rect", "ellipse") else None
        items.append([line, shape, kind])

    def join(run):
        groups = []     # of places in items
        for at in run:
            near = [group for group in groups if any(touch(items[at][1], items[other][1]) for other in group)]
            groups = [group for group in groups if group not in near] + [[*sum(near, []), at]]
        for group in groups:
            # (rectangles alone cross each other or are laid side by side on purpose, on the same pixels)
            if len(group) > 1 and any(items[at][1].kind != "rect" for at in group):
                group.sort()
                items[group[0]][0] = path([items[at][1] for at in group])
                for at in group[1:]:
                    items[at][0] = None

    run = []
    for at, (_, shape, kind) in enumerate(items):
        if kind == "text":
            continue                # letters lie beside the pieces, not between them
        if shape and shape.color:
            left, top, right, bottom = shape.bounds()
            small = max(right - left, bottom - top) < SMALL * size and len(shape.color) == 7
        if not (shape and shape.color and small):
            join(run)
            run = []
            continue
        if run and any(getattr(items[run[0]][1], name) != getattr(shape, name) for name in ("prefix", "color", "anchor")):
            join(run)
            run = []
        run.append(at)
    join(run)
    return "\n".join(item[0] for item in items if item[0] is not None) + "\n"


if __name__ == "__main__":
    for name in sys.argv[1:]:
        with open(name, encoding="utf-8") as file:
            before = file.read()
        after = joined(before)
        if after != before:
            with open(name, "w", encoding="utf-8", newline="\n") as file:
                file.write(after)
