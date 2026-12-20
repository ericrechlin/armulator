#!/usr/bin/env python3
"""Find every BL/BLX call site to the given targets by scanning all halfword positions (robust against data in the code).
usage: bl_scan.py IMAGE BASE TARGET [TARGET ...]   (targets in hex)"""
import struct, sys
img = open(sys.argv[1], 'rb').read(); B = int(sys.argv[2], 16); T = set(int(x, 16) for x in sys.argv[3:])
res = {t: [] for t in T}
for off in range(0, len(img) - 4, 2):
    h1, h2 = struct.unpack_from('<HH', img, off)
    if (h1 & 0xF800) == 0xF000 and (h2 & 0xD000) in (0xD000, 0xC000):
        s = (h1 >> 10) & 1; j1 = (h2 >> 13) & 1; j2 = (h2 >> 11) & 1
        i1 = ~(j1 ^ s) & 1; i2 = ~(j2 ^ s) & 1
        imm = (s << 24) | (i1 << 23) | (i2 << 22) | ((h1 & 0x3FF) << 12) | ((h2 & 0x7FF) << 1)
        if s: imm -= 1 << 25
        t = (B + off + 4 + imm) & 0xFFFFFFFF
        if (h2 & 0x1000) == 0: t &= ~3
        if t in T: res[t].append(B + off)
for t in sorted(res): print(hex(t), ' '.join(hex(x) for x in res[t]))
