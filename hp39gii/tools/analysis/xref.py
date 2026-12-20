#!/usr/bin/env python3
"""Find 32-bit literals (absolute addresses) in an image and show the code that loads them.
usage: xref.py IMAGE BASE ADDRESS [ADDRESS...]   (all hex)"""
import struct, sys
from capstone import Cs, CS_ARCH_ARM, CS_MODE_THUMB
img = open(sys.argv[1], 'rb').read(); base = int(sys.argv[2], 16)
md = Cs(CS_ARCH_ARM, CS_MODE_THUMB)
for a in sys.argv[3:]:
    want = struct.pack('<I', int(a, 16))
    i = img.find(want)
    while i >= 0:
        if i % 4 == 0:
            lit = base + i
            # Thumb ldr rN,[pc,#imm]: 0x4800|rd<<8|imm8 ; pc=(addr+4)&~3
            for back in range(0, 1024, 2):
                at = i - back
                if at < 0: break
                h = struct.unpack_from('<H', img, at)[0]
                if h & 0xF800 == 0x4800:
                    pc = ((base + at + 4) & ~3) + (h & 0xFF) * 4
                    if pc == lit:
                        print(f'literal {a} at {lit:#x} loaded by ldr at {base+at:#x} (r{(h>>8)&7})')
                        # show 12 halfwords around
                        for ins in md.disasm(img[max(0, at-24):at+16], base + max(0, at-24)):
                            print('   ', hex(ins.address), ins.mnemonic, ins.op_str)
        i = img.find(want, i + 1)
