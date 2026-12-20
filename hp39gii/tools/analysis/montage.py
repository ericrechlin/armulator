#!/usr/bin/env python3
"""montage.py OUTPREFIX CODE:PNG ... : tile 3x-scaled emulator PNGs (downsampled to 1x) with the code printed in the corner"""
import sys, struct, zlib
D = {'0':'111101101101111','1':'010110010010111','2':'111001111100111','3':'111001111001111','4':'101101111001001','5':'111100111001111','6':'111100111101111','7':'111001001001001','8':'111101111101111','9':'111101111001111'}
def load(p):
    d = open(p, 'rb').read(); i = 8; idat = b''
    while i < len(d):
        n, = struct.unpack('>I', d[i:i+4]); t = d[i+4:i+8]
        if t == b'IHDR': w, h = struct.unpack('>II', d[i+8:i+16])
        if t == b'IDAT': idat += d[i+8:i+8+n]
        i += 12 + n
    raw = zlib.decompress(idat); st = w + 1
    rows = [raw[y*st+1:(y+1)*st] for y in range(h)]
    return [[rows[y][x] for x in range(0, w, 3)] for y in range(0, h, 3)]
out, items = sys.argv[1], sys.argv[2:]
cols, per = 2, 20
for part in range(0, len(items), per):
    tiles = items[part:part+per]; rows = (len(tiles) + cols - 1) // cols
    W, H = cols * 262, rows * 131; img = [[128] * W for _ in range(H)]
    for n, it in enumerate(tiles):
        code, path = it.split(':'); t = load(path); ox, oy = (n % cols) * 262, (n // cols) * 131
        for y, r in enumerate(t):
            for x, v in enumerate(r): img[oy+y][ox+x] = v
        for k, ch in enumerate(code):
            for yy in range(5):
                for xx in range(3):
                    if D[ch][yy*3+xx] == '1':
                        for sy in range(2):
                            for sx in range(2): img[oy+2+yy*2+sy][ox+2+k*8+xx*2+sx] = 255 if k >= 0 and False else 0
    raw = b''.join(b'\0' + bytes(r) for r in img)
    def ch_(t, c): return struct.pack('>I', len(c)) + t + c + struct.pack('>I', zlib.crc32(t + c))
    open('%s%d.png' % (out, part // per), 'wb').write(b'\x89PNG\r\n\x1a\n' + ch_(b'IHDR', struct.pack('>IIBBBBB', W, H, 8, 0, 0, 0, 0)) + ch_(b'IDAT', zlib.compress(raw)) + ch_(b'IEND', b''))
