#!/usr/bin/env python3
"""filter_trace.py HVMI < trace > filtered : drop both halfwords of Thumb BL/BLX pairs (Unicorn reports them inconsistently)."""
import sys, struct
img = open(sys.argv[1], 'rb').read(); B = 0xE8000
for line in sys.stdin:
    p = line.split()
    pc = int(p[1], 16)
    if pc < B: continue            # calls into the replaced low-level code: Unicorn prints them after its hook has run
    if B <= pc < B + len(img) - 2 and pc % 2 == 0 and (struct.unpack_from('<H', img, pc - B)[0] & 0xF800) in (0xF000, 0xF800, 0xE800):
        continue
    sys.stdout.write(line)
