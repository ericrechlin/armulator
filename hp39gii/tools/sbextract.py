#!/usr/bin/env python3
"""sbextract.py FIRMWARE.SB OUTDIR : write the clear-text sections of an SB 1.x bootstream (hvmi.bin, rsrc.bin).
Only reads data; nothing in the file is executed.  Run with python3 -I."""
import struct, sys
from pathlib import Path
data = Path(sys.argv[1]).read_bytes()
if data[20:24] != b"STMP": sys.exit("not an SB image")
header_blocks, sections = struct.unpack_from("<HH", data, 24 + 1 + 1 + 2 + 4 + 4 + 4 + 2 + 2)
out = Path(sys.argv[2]); out.mkdir(parents=True, exist_ok=True)
for i in range(sections):
    sid, off, size, flags = struct.unpack_from("<4sIII", data, header_blocks * 16 + i * 16)
    name = sid[::-1].decode("ascii", "replace")
    print(name, off * 16, size * 16, "clear" if flags & 2 else "encrypted")
    if flags & 2: (out / f"{name}.bin").write_bytes(data[off * 16:(off + size) * 16])
