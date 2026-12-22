#!/bin/sh
# Builds the open-source runtime that stands in for the part of HP's firmware that is encrypted
# in firmware.sb.  Needs arm-linux-gnueabi-gcc and binutils.  Output: ../core/runtime/runtime.bin
# (loaded at 0x700000) and ../core/runtime/redirects.txt (address in the firmware -> our function).
# A saved state holds the runtime it was saved with and the redirects into it, and goes on running that one, so a
# rebuild does not disturb it. (The one exception is ../core/src/repair.rs.) What a runtime asks of the core (the device registers it uses) must keep working.
# ../core/runtime/redirects-1.txt is for states saved before they held their redirects: leave it as it is.
set -e
cd "$(dirname "$0")"
mkdir -p build
CC=arm-linux-gnueabi-gcc
CF="-O2 -march=armv5te -mthumb-interwork -ffreestanding -fno-pic -fno-builtin -fno-stack-protector -Wall"
$CC -c $CF start.S -o build/start.o
for f in lib kernel fs; do $CC -c $CF $f.c -o build/$f.o; done
LIBGCC=$($CC -print-libgcc-file-name)
# library functions named in redirects.txt (lines starting with __) must be pulled out of libgcc
USYMS=$(awk '!/^#/ && $2 ~ /^__/ {printf "-u %s ", $2}' redirects.txt)
arm-linux-gnueabi-ld --no-warn-rwx-segments -z noexecstack -T link.ld $USYMS -o build/runtime.elf build/start.o build/lib.o build/kernel.o build/fs.o $LIBGCC -Map build/runtime.map
arm-linux-gnueabi-objcopy -O binary build/runtime.elf ../core/runtime/runtime.bin
python3 - <<'PY'
import subprocess
syms = {}
for line in subprocess.run(['arm-linux-gnueabi-nm', 'build/runtime.elf'], capture_output=True, text=True).stdout.splitlines():
    p = line.split()
    if len(p) == 3: syms[p[2]] = int(p[0], 16)
out = ['# address target  (code at <address> in the unreadable low-level part, or inside the image, is replaced by <target>; bit 0 = Thumb)']
for line in open('redirects.txt'):
    line = line.split('#')[0].split()
    if len(line) >= 2: out.append('%x %x' % (int(line[0], 16), syms[line[1]]))
open('../core/runtime/redirects.txt', 'w').write('\n'.join(out) + '\n')
print('runtime.bin', len(open('../core/runtime/runtime.bin', 'rb').read()), 'bytes;', len(out) - 1, 'redirects; entry', hex(syms['host_start']))
assert syms['host_start'] == 0x700000
PY
