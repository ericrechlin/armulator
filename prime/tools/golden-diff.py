#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-2.0-or-later
"""Show the screens the golden test saw, and how they differ from reference pictures.

    python3 tools/golden-diff.py [--actual DIR] [--reference DIR] [--out DIR]

The golden test (crates/prime-core/tests/golden.rs) compares screens by hash, so the
repository holds no pictures. When a screen differs, the test saves what it got as
`NAME.bgrx` in target/golden-actual/ (or $PRIME_GOLDEN_OUT). This tool writes each
as `NAME.png` in --out (default: next to them). With --reference DIR, a folder of
`NAME.bgrx` files someone recorded earlier, it also says how many pixels differ and
where, and writes `NAME-diff.png`: reference, actual and the difference side by side.
Only the standard library is used. The title bar (top 20 rows, where the clock
moves) is ignored in the counts, as in the test.
"""
import argparse
import struct
import sys
import zlib
from pathlib import Path

W, H, TITLE = 320, 240, 20
ROOT = Path(__file__).resolve().parent.parent


def png(width, height, rgb):
    rows = b"".join(b"\0" + rgb[y * width * 3:(y + 1) * width * 3] for y in range(height))

    def chunk(kind, data):
        body = kind + data
        return struct.pack(">I", len(data)) + body + struct.pack(">I", zlib.crc32(body))
    return (b"\x89PNG\r\n\x1a\n" + chunk(b"IHDR", struct.pack(">IIBBBBB", width, height, 8, 2, 0, 0, 0))
            + chunk(b"IDAT", zlib.compress(rows, 9)) + chunk(b"IEND", b""))


def to_rgb(bgrx):
    out = bytearray(W * H * 3)
    out[0::3], out[1::3], out[2::3] = bgrx[2::4], bgrx[1::4], bgrx[0::4]
    return bytes(out)


def load(path):
    data = path.read_bytes()
    if len(data) != W * H * 4:
        sys.exit(f"{path}: {len(data)} bytes, expected {W * H * 4}")
    return data


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--actual", type=Path, default=ROOT / "target/golden-actual")
    ap.add_argument("--reference", type=Path)
    ap.add_argument("--out", type=Path)
    args = ap.parse_args()
    shots = sorted(args.actual.glob("*.bgrx"))
    if not shots:
        sys.exit(f"no screens in {args.actual}: run the golden test first")
    out = args.out or args.actual
    out.mkdir(parents=True, exist_ok=True)
    for path in shots:
        name = path.stem
        actual = load(path)
        (out / f"{name}.png").write_bytes(png(W, H, to_rgb(actual)))
        line = f"{name}: {out / (name + '.png')}"
        ref_path = args.reference / f"{name}.bgrx" if args.reference else None
        if ref_path and ref_path.is_file():
            ref = load(ref_path)
            diff = [i for i in range(TITLE * W, W * H) if actual[4 * i:4 * i + 3] != ref[4 * i:4 * i + 3]]
            if diff:
                xs, ys = [i % W for i in diff], [i // W for i in diff]
                line += f"; {len(diff)} pixels differ, x {min(xs)}..{max(xs)}, y {min(ys)}..{max(ys)}"
            else:
                line += "; same as the reference below the title bar"
            side = bytearray()
            a, r = to_rgb(actual), to_rgb(ref)
            d = bytearray(W * H * 3)
            for i in diff:
                d[3 * i:3 * i + 3] = b"\xff\x00\x00"
            for y in range(H):
                for part in (r, a, bytes(d)):
                    side += part[y * W * 3:(y + 1) * W * 3]
            (out / f"{name}-diff.png").write_bytes(png(3 * W, H, bytes(side)))
        print(line)


main()
