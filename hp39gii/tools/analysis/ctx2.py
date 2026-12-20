#!/usr/bin/env python3
"""show call sites with more context: ctx2.py IMAGE BASE N BEFORE AFTER ADDR..."""
import struct, sys
from capstone import *
img=open(sys.argv[1],'rb').read(); B=int(sys.argv[2],16); N=int(sys.argv[3]); BF=int(sys.argv[4]); AF=int(sys.argv[5])
md=Cs(CS_ARCH_ARM,CS_MODE_THUMB)
h=struct.unpack('<%dH'%(len(img)//2),img[:len(img)//2*2])
sites={}
for i in range(len(h)-1):
    a,b=h[i],h[i+1]
    if a&0xF800==0xF000 and b&0xE800 in (0xE800,0xF800):
        off=((a&0x7FF)<<12)|((b&0x7FF)<<1)
        if off&0x400000: off-=0x800000
        t=(B+i*2+4+off)&0xFFFFFFFF
        if b&0xF800==0xE800: t&=~3
        sites.setdefault(t,[]).append(i*2)
for t in sys.argv[6:]:
    t=int(t,16); L=sites.get(t,[]); print('==',hex(t),len(L),'calls')
    step=max(1,len(L)//N)
    for s in L[::step][:N]:
        lo=max(0,s-2*BF)
        ins=list(md.disasm(img[lo:s+4+2*AF],B+lo))
        print('  @%x: '%(B+s)+' ; '.join(f'{i.mnemonic} {i.op_str}' for i in ins))
