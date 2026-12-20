#!/usr/bin/env python3
"""disassemble Thumb or ARM from an image: dis.py IMAGE BASE START END [arm]"""
import sys
from capstone import *
img=open(sys.argv[1],'rb').read(); B=int(sys.argv[2],16); s=int(sys.argv[3],16); e=int(sys.argv[4],16)
md=Cs(CS_ARCH_ARM, CS_MODE_ARM if len(sys.argv)>5 else CS_MODE_THUMB)
for i in md.disasm(img[s-B:e-B],s): print(hex(i.address),i.mnemonic,i.op_str)
