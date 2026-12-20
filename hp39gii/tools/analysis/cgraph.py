#!/usr/bin/env python3
"""Upward call-graph search over a Thumb image: cgraph.py IMAGE BASE TARGET [maxdepth]
Callers are the functions (nearest preceding 'push {..., lr}') that contain a BL/BLX to the target."""
import struct, sys, collections
img = open(sys.argv[1], 'rb').read(); B = int(sys.argv[2], 16); tgt = int(sys.argv[3], 16); depth = int(sys.argv[4]) if len(sys.argv) > 4 else 6
n = len(img)
starts = []
for off in range(0, n - 2, 2):
    h = struct.unpack_from('<H', img, off)[0]
    if (h & 0xFE00) == 0xB400 and h & 0x100: starts.append(B + off)          # push {..., lr}
import bisect
calls = collections.defaultdict(set)      # target -> caller function starts
for off in range(0, n - 4, 2):
    h1, h2 = struct.unpack_from('<HH', img, off)
    if (h1 & 0xF800) == 0xF000 and (h2 & 0xC000) == 0xC000 and (h2 & 0x1000 or True) and (h2 & 0xD000) in (0xD000, 0xC000):
        s = (h1 >> 10) & 1; i1 = (h2 >> 13) & 1; i2 = (h2 >> 11) & 1
        j1 = (~(i1 ^ s)) & 1; j2 = (~(i2 ^ s)) & 1
        imm = (s << 24) | (j1 << 23) | (j2 << 22) | ((h1 & 0x3FF) << 12) | ((h2 & 0x7FF) << 1)
        if s: imm -= 1 << 25
        t = (B + off + 4 + imm) & 0xFFFFFFFF
        if not h2 & 0x1000: t &= ~3
        i = bisect.bisect_right(starts, B + off) - 1
        if i >= 0: calls[t].add(starts[i])
seen = {tgt}; frontier = [tgt]
for d in range(depth):
    nxt = []
    for t in frontier:
        cs = calls.get(t, ())
        if not cs and d > 0: print('  ' * d + f'{t:#x}  (root: no direct callers)')
        for c in sorted(cs):
            if c in seen: continue
            seen.add(c); nxt.append(c); print('  ' * (d + 1) + f'{c:#x} calls {t:#x}')
    frontier = nxt
