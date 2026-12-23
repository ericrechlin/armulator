# SPDX-License-Identifier: GPL-2.0-or-later
"""The long edges of the landscape faces are even curves.

A landscape face that takes over the upright one's sides also takes over where the upright case changes its plane, and
squeezed to its own height that is a jitter in the edge. So this walks along both long sides of each large shape of the
case, and along the 35s's silver lines, and looks at the direction: it may change only evenly, without a step or a kink,
and it may not turn back (the 33s's silver has a waist, which is one bend in and one out again).

    python3 lite/tests/edges_test.py [--faces FACE ...]
"""
import argparse
import math
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
TAKES = {"M": 2, "L": 2, "Q": 4, "C": 6}
STEP = 2                # face units (about half a screen pixel) between two looks at the direction
REACH = 6               # steps before and after a place over which its direction is taken
KINK = 1.2              # degrees by which the bend may differ from the bend REACH steps on
BACK = .5               # degrees of bend that count as a bend
LARGE = .75             # a side of the case is at least this part of the face's height
SIDE = .08              # and lies in this part of the face's width
CORNER = .16            # the part of the edge at each end that may belong to a round corner
WAIST = {"33s-wide": 2}     # bends of another direction that belong to the shape


def outlines(face):
    """(group, color, contour) of each path; a contour is its points, curves in fine pieces"""
    group, paths = "", []
    for line in face.read_text(encoding="utf-8").splitlines():
        words = line.split()
        if words[:1] == ["compact-group"]:
            group = words[1]
        elif words[:1] == ["path"]:
            paths.append((group, words[1], words[2:]))
        elif words[:1] == ["path+"]:
            paths[-1][2].extend(words[1:])
    for group, color, words in paths:
        points, at = [], 0
        while at < len(words):
            command = words[at]
            at += 1
            if command not in TAKES:
                continue
            values = [float(word) for word in words[at:at + TAKES[command]]]
            at += TAKES[command]
            hull = list(zip(values[::2], values[1::2]))
            if command == "M":
                if points:
                    yield group, color, points
                points = hull
                continue
            hull = [points[-1], *hull]
            pieces = 1 if command == "L" else 200
            for piece in range(1, pieces + 1):
                row, t = hull, piece / pieces
                while len(row) > 1:
                    row = [((1 - t) * a + t * c, (1 - t) * b + t * d) for (a, b), (c, d) in zip(row, row[1:])]
                points.append(row[0])
        if points:
            yield group, color, points


def sides(points, width, height):
    """the stretches of a contour that run down or up the face at its left or right end"""
    points = [p for p, q in zip(points, points[1:] + [None]) if p != q]
    if len(points) < 3:
        return
    near = lambda p: p[0] < SIDE * width or p[0] > (1 - SIDE) * width
    run = []
    turned = points + points            # a side may begin before the contour does
    found = set()
    for p, q in zip(turned, turned[1:] + [None]):
        if q and near(p) and near(q) and abs(q[1] - p[1]) >= .35 * abs(q[0] - p[0]) and (len(run) < 2 or (q[1] > p[1]) == (run[-1][1] > run[-2][1])):
            run = run or [p]
            run.append(q)
            continue
        if run and abs(run[-1][1] - run[0][1]) > LARGE * height and (run[0], run[-1]) not in found:
            found.add((run[0], run[-1]))
            yield run
        run = []


def evenly(run):
    """points along the line, STEP apart"""
    out, left = [run[0]], STEP
    for (x0, y0), (x1, y1) in zip(run, run[1:]):
        length, done = math.hypot(x1 - x0, y1 - y0), 0
        while length - done >= left:
            done += left
            left = STEP
            out.append((x0 + (x1 - x0) * done / length, y0 + (y1 - y0) * done / length))
        left -= length - done
    return out


def bends(points):
    """at each place, by how many degrees the line turns there"""
    out = []
    for before, here, after in zip(points, points[REACH:], points[2 * REACH:]):
        turn = math.atan2(after[0] - here[0], after[1] - here[1]) - math.atan2(here[0] - before[0], here[1] - before[1])
        out.append((math.degrees((turn + math.pi) % (2 * math.pi) - math.pi), here[1]))
    return out


def look(face):
    lines = [line.split() for line in face.read_text(encoding="utf-8").splitlines()]
    width, height = next([float(v) for v in line[1:3]] for line in lines if line[:1] == ["size"])
    compact = next(float(line[3]) for line in lines if line[:1] == ["compact"])
    # a side that is a rectangle's is straight
    count, bad, most = sum(line[:1] == ["rect"] and float(line[4]) > LARGE * height for line in lines), [], 0
    for group, color, points in outlines(face):
        for run in sides(points, width, height):
            if group == "plate" and all(not 0 <= x <= compact for x, _ in run):
                continue                # Compact's plate reaches past Compact's picture: this edge is never seen
            count += 1
            turns = bends(evenly(run))
            top, foot = sorted((run[0][1], run[-1][1]))
            room = CORNER * (foot - top)
            middle = [turn for turn in turns if top + room < turn[1] < foot - room]
            jump, row = max((abs(a[0] - b[0]), a[1]) for a, b in zip(middle, middle[REACH:]))
            ways = [turn > 0 for turn, _ in turns if abs(turn) > BACK]
            back = sum(a != b for a, b in zip(ways, ways[1:]))
            most = max(most, jump)
            if jump > KINK or back > WAIST.get(face.stem, 0):
                bad.append(f"        {group} {color} from {run[0][0]:.0f} {run[0][1]:.0f}: a kink of {jump:.1f} degrees at height {row:.0f}, turns back {back} times")
    good = count > 0 and not bad
    print(f"{'ok  ' if good else 'FAIL'}  {face.name}: {count} large shapes' edges, the largest change of the bend {most:.2f} degrees", *bad, sep="\n")
    return good


def main():
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--faces", nargs="*", type=Path)
    faces = parser.parse_args().faces or sorted(ROOT.glob("*/faces/*-wide.face"))
    failed = [face.name for face in faces if not look(face)]
    print(f"\n{len(failed)} failed" if failed or not faces else "\nall passed")
    sys.exit(bool(failed) or not faces)


if __name__ == "__main__":
    main()
