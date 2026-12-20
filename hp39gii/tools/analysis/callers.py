#!/usr/bin/env python3
"""List Thumb BL/BLX call sites that target an address. usage: callers.py IMAGE BASE ADDR [depth]"""
import struct, sys, collections
img = open(sys.argv[1], 'rb').read(); base = int(sys.argv[2], 16)
h = struct.unpack('<%dH' % (len(img)//2), img[:len(img)//2*2])
calls = collections.defaultdict(list)
for i in range(len(h)-1):
    a, b = h[i], h[i+1]
    if a & 0xF800 == 0xF000 and b & 0xE800 in (0xE800, 0xF800):
        off = ((a & 0x7FF) << 12) | ((b & 0x7FF) << 1)
        if off & 0x400000: off -= 0x800000
        t = (base + i*2 + 4 + off) & 0xFFFFFFFF
        if b & 0xF800 == 0xE800: t &= ~3
        calls[t].append(base + i*2)
def func_start(addr):
    # walk back to a push containing lr (Thumb) -- heuristic
    o = addr - base
    while o > 0:
        v = struct.unpack_from('<H', img, o)[0]
        if v & 0xFE00 == 0xB400 and v & 0x100: return base + o
        o -= 2
    return None
want = int(sys.argv[3], 16); depth = int(sys.argv[4]) if len(sys.argv) > 4 else 1
seen = set()
def walk(t, d, ind):
    for s in calls.get(t, [])[:12]:
        f = func_start(s)
        print(' '*ind + f'{t:#x} <- call at {s:#x} in func {f:#x}' if f else ' '*ind + f'{t:#x} <- {s:#x}')
        if f and d > 1 and f not in seen:
            seen.add(f); walk(f, d-1, ind+2)
walk(want, depth, 0)
