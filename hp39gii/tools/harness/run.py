#!/usr/bin/env python3
"""Reference harness: run the clear-text firmware image (hvmi) together with our replacement of the
missing low-level code (core/runtime/runtime.bin) in Unicorn, and log what the firmware needs next.
Also the oracle for the Rust core (see tests/compare.sh).
usage: run.py HVMI.BIN [--max N] [--regs] [--lenient] [--watch HEX]..."""
import argparse, json, os
from unicorn import *
from unicorn.arm_const import *

BASE = 0xE8000
HOST_AT = 0x700000
LOW = (0x1000, BASE)
ap = argparse.ArgumentParser()
ap.add_argument('image'); ap.add_argument('--max', type=int, default=50_000_000)
ap.add_argument('--regs', action='store_true'); ap.add_argument('--lenient', action='store_true')
ap.add_argument('--watch', action='append', default=[]); ap.add_argument('--quiet', action='store_true')
ap.add_argument('--trace-inj', type=int, default=0); ap.add_argument('--pctrace', help='LO:HI[:N] print executed addresses in range'); ap.add_argument('--wwatch', help='LO:HI report writes'); ap.add_argument('--lcd', type=int, default=0); ap.add_argument('--lcdpix', action='store_true'); ap.add_argument('--on-at', type=int, default=-1); ap.add_argument('--on-for', type=int, default=30); ap.add_argument('--png'); ap.add_argument('--itrace', type=int, default=0); ap.add_argument('--trace-chunks', action='store_true'); ap.add_argument('--frames', help='directory: save a PNG of the firmware bitmap each time it changes (checked every 5 ticks)'); ap.add_argument('--keys', help='TICK:CODE,... key codes delivered to the application at the given virtual ticks'); ap.add_argument('--fbhash', action='store_true'); ap.add_argument('--fbpng', help='save the firmware framebuffer (screen object +0x10, 86 bytes of 3 pixels per row) as PNG'); ap.add_argument('--wpages', action='store_true', help='histogram of memory writes by 4 KB page, with the most frequent writer'); ap.add_argument('--focus', action='store_true', help='experiment: make the screen view the focused view'); ap.add_argument('--peek', action='append', default=[], help='PC:REG:LEN print LEN bytes at register REG when PC executes'); ap.add_argument('--cov', help='FILE: write every executed block address in the readable image'); ap.add_argument('--key', help='CODE@CALL inject a key code at the Nth key wait'); ap.add_argument('--nandlog', action='store_true'); ap.add_argument('--log', action='store_true'); ap.add_argument('--dump', action='append', default=[]); ap.add_argument('--threads', action='store_true'); ap.add_argument('--trace-calls', action='store_true'); ap.add_argument('--dump-va', action='append', default=[])
a = ap.parse_args()
here = os.path.dirname(os.path.abspath(__file__))
rt = os.path.join(here, '..', '..', 'core', 'runtime')
host = open(os.path.join(rt, 'runtime.bin'), 'rb').read()
redirects = {}
for _l in open(os.path.join(rt, 'redirects.txt')):
    _l = _l.split('#')[0].split()
    if len(_l) >= 2: redirects[int(_l[0], 16)] = int(_l[1], 16)
cfg = {'entry': 0x700000, 'symbols': {}}

uc = Uc(UC_ARCH_ARM, UC_MODE_ARM)
uc.ctl_set_cpu_model(UC_CPU_ARM_926)
uc.mem_map(0, 0x4000000)
uc.mem_write(BASE, open(a.image, 'rb').read())
uc.mem_write(HOST_AT, host)
if a.key:
    kc, kn = a.key.split('@'); uc.mem_write(0x1EFE000, int(kc,0).to_bytes(4,'little') + int(kn,0).to_bytes(4,'little') + (1 if a.focus else 0).to_bytes(4,'little'))
uc.mem_map(0x40000000, 0x2000000)
uc.mem_map(0x80000000, 0xC0000); uc.mem_map(0x800C0000, 0x10000); uc.mem_map(0x800D0000, 0x30000)
uc.mem_map(0xFFFF0000, 0x10000)

R = lambda n: uc.reg_read(UC_ARM_REG_R0 + n)
rd = lambda addr, n=4: int.from_bytes(uc.mem_read(addr, n), 'little')

mmio = {0x8001C310: 0x00000000, 0x80064000: 0xFE000000, 0x80040020: 0x00000001, 0x80040030: 0x00000003, 0x8005C010: 0xF0000000, 0x800440B0: 0x0, 0x8000C0B0: 0x80000000, 0x80008070: 0x0, 0x800440D0: 500 << 16}  # battery monitor: 4.0 V in 8 mV steps
#   # RTC STAT: RTC, alarm, watchdog and 32 kHz crystal present; 
_x = {0x800440B0: 0x0}      # power block register read by the ON key handler: bit 1 = ON key down
from nandsim import Nand, Soc
class RegView:
    def __init__(self, base): self.base = base
    def get(self, off, d=0): return mmio.get(self.base + off, d)
    def __getitem__(self, off): return mmio.get(self.base + off, 0)
    def __setitem__(self, off, v): mmio[self.base + off] = v & 0xFFFFFFFF
nand = Nand(log=a.nandlog)
soc = Soc(lambda ad: rd(ad), None, lambda ad, n: bytes(uc.mem_read(ad, n)), lambda ad, d: uc.mem_write(ad, bytes(d)), nand, trace=a.nandlog)
apbh_view = RegView(0x80004000)
def reg_default(base): return 0xC0000000 if (base & 0x1FFF) == 0 else 0
def on_reg(uc, access, addr, size, value, ud):
    pc = uc.reg_read(UC_ARM_REG_PC)
    base = addr & ~0xF; kind = (addr & 0xC) >> 2        # 0 value, 1 SET, 2 CLR, 3 TOG
    cur = mmio.get(base, reg_default(base))
    if access == UC_MEM_WRITE:
        v = value & 0xFFFFFFFF
        new = (v, cur | v, cur & ~v, cur ^ v)[kind] if size == 4 else v
        if (base & 0x1FFF) == 0 and new & 0x80000000: new |= 0x40000000     # soft reset gates the clock itself
        mmio[base] = new & 0xFFFFFFFF
        if 0x80004000 <= base < 0x80005000: soc.apbh_write(base - 0x80004000, v, apbh_view)
        if base == 0x80080140: mmio[base] &= ~2         # USB controller reset completes at once
        if a.regs: print(f'  W {addr:#x} <- {v:#x} => {base:#x} = {mmio[base]:#x} (pc {pc:#x})')
    else:
        if a.regs: print(f'  R {addr:#x} -> {cur:#x} (pc {pc:#x})')
        uc.mem_write(addr, cur.to_bytes(4, 'little'))
uc.hook_add(UC_HOOK_MEM_READ | UC_HOOK_MEM_WRITE, on_reg, begin=0x80000000, end=0x800BFFFF)
uc.hook_add(UC_HOOK_MEM_READ | UC_HOOK_MEM_WRITE, on_reg, begin=0x800D0000, end=0x800FFFFF)

sym = cfg['symbols']
def cstr(p):
    out = b''
    while p and len(out) < 40:
        c = bytes(uc.mem_read(p, 1))
        if c == b'\0': break
        out += c; p += 1
    return out.decode('latin1')
seen = {}
def _dma_start_wait():
    soc.start_chain(0, R(0), apbh_view)
    return 0
pyfuncs = {0x25642: _dma_start_wait}
def on_low(uc, addr, size, ud):
    pf = pyfuncs.get(addr)
    if pf is not None:
        uc.reg_write(UC_ARM_REG_R0, pf() & 0xFFFFFFFF); uc.reg_write(UC_ARM_REG_PC, uc.reg_read(UC_ARM_REG_LR)); return
    t = redirects.get(addr)
    if t is not None:
        if a.trace_calls: print(f'  call {addr:#x} lr={uc.reg_read(UC_ARM_REG_LR):#x} r0-3={R(0):#x} {R(1):#x} {R(2):#x} {R(3):#x}')
        uc.reg_write(UC_ARM_REG_PC, t); return
    lr = uc.reg_read(UC_ARM_REG_LR)
    if a.lenient:
        seen[addr] = seen.get(addr, 0) + 1
        if seen[addr] == 1 or 0xA38C in (R(0), R(1), R(2), R(3)):
            nm = ''
            for k in (0, 1, 2):
                v = R(k)
                if 0x1000 <= v < 0x2000000:
                    t = cstr(v)
                    if len(t) >= 4 and all(32 <= ord(ch) < 127 for ch in t): nm += f' "{t}"@r{k}'
            for k in (0, 1, 2, 3):
                v = R(k)
                if 0x1000 <= v < 0x4000000 and v % 4 == 0:
                    try:
                        m = rd(v)
                        tag = {0x51554555: 'QUEUE', 0x53454D41: 'SEMA', 0x4D555445: 'MUTEX', 0x54485244: 'THREAD', 0x45564E54: 'EVENT'}.get(m)
                        if tag: nm += f' {tag}@r{k}'
                    except Exception: pass
            print(f'  stub {addr:#x} from {lr:#x} r0-3 {R(0):#x} {R(1):#x} {R(2):#x} {R(3):#x}{nm}')
        uc.reg_write(UC_ARM_REG_R0, 0); uc.reg_write(UC_ARM_REG_PC, lr); return
    print(f'UNKNOWN missing-code address {addr:#x} from lr={lr:#x} r0-7 {[hex(R(i)) for i in range(8)]} sp={uc.reg_read(UC_ARM_REG_SP):#x}')
    uc.emu_stop()
uc.hook_add(UC_HOOK_CODE, on_low, begin=LOW[0], end=LOW[1] - 1)
for _pk in a.peek:
    _pp, _rr, _ll = _pk.split(':'); _pp = int(_pp, 16); _rr = int(_rr); _ll = int(_ll, 0)
    uc.hook_add(UC_HOOK_CODE, (lambda rr, ll: (lambda u, ad, sz, ud: print('  peek %#x r%d=%#x' % (ad, rr, R(rr)), bytes(u.mem_read(R(rr), ll)).hex(' ', 4))))(_rr, _ll), begin=_pp, end=_pp)
if a.wpages:
    from collections import Counter, defaultdict
    wp = Counter(); wpc = defaultdict(Counter)
    def _wph(u, acc, ad, sz, val, ud):
        wp[ad >> 12] += 1; wpc[ad >> 12][u.reg_read(UC_ARM_REG_PC)] += 1
    uc.hook_add(UC_HOOK_MEM_WRITE, _wph, begin=0x2000, end=0xfffffff)
if a.cov:
    covset = []
    uc.hook_add(UC_HOOK_BLOCK, lambda u, ad, sz, ud: covset.append(ad), begin=0xE8000, end=0x6B9000)
for _ad in redirects:
    if _ad >= LOW[1]: uc.hook_add(UC_HOOK_CODE, on_low, begin=_ad, end=_ad)       # patches inside the readable image

def on_watch(uc, addr, size, ud):
    sp = uc.reg_read(UC_ARM_REG_SP)
    print(f'watch {addr:#x} lr={uc.reg_read(UC_ARM_REG_LR):#x} r0-7={[hex(R(i)) for i in range(8)]} stack={[hex(rd(sp+4*i)) for i in range(6)]}')
for w_ in a.watch:
    ad = int(w_, 16); uc.hook_add(UC_HOOK_CODE, on_watch, begin=ad, end=ad)

def _logger(uc, addr, size, ud):
    sp_ = R(1)
    try:
        txt = bytes(uc.mem_read(sp_, 80)).split(b'\0')[0].decode('latin1')
    except Exception: txt = '?'
    print(f'  LOG[{R(0):#x}] {txt!r} {R(2):#x} {R(3):#x} lr={uc.reg_read(UC_ARM_REG_LR):#x}')
if a.log:
    uc.hook_add(UC_HOOK_CODE, _logger, begin=0xf5eda, end=0xf5eda)
if a.pctrace:
    _p = a.pctrace.split(':'); _lo, _hi = int(_p[0], 16), int(_p[1], 16); _n = [int(_p[2]) if len(_p) > 2 else 400]
    def on_pct(uc, addr, size, ud):
        if _n[0] > 0:
            _n[0] -= 1; print(f'pc {addr:#x}  r0={R(0):#x} r1={R(1):#x} r2={R(2):#x} r3={R(3):#x} r4={R(4):#x} r5={R(5):#x} r6={R(6):#x} r7={R(7):#x} lr={uc.reg_read(UC_ARM_REG_LR):#x}')
    uc.hook_add(UC_HOOK_CODE, on_pct, begin=_lo, end=_hi)
if a.wwatch:
    _w = a.wwatch.split(':'); _wl, _wh = int(_w[0], 16), int(_w[1], 16); _wn = [30]
    def on_ww(uc, access, addr, size, value, ud):
        if _wn[0] > 0:
            _wn[0] -= 1; print(f'write {addr:#x} size {size} <- {value & 0xFFFFFFFF:#x} pc={uc.reg_read(UC_ARM_REG_PC):#x} lr={uc.reg_read(UC_ARM_REG_LR):#x}')
    uc.hook_add(UC_HOOK_MEM_WRITE, on_ww, begin=_wl, end=_wh)
if a.itrace:
    _ITR = [UC_ARM_REG_R0, UC_ARM_REG_R1, UC_ARM_REG_R2, UC_ARM_REG_R3, UC_ARM_REG_R4, UC_ARM_REG_R5, UC_ARM_REG_R6, UC_ARM_REG_R7, UC_ARM_REG_R8, UC_ARM_REG_R9, UC_ARM_REG_R10, UC_ARM_REG_R11, UC_ARM_REG_R12, UC_ARM_REG_SP, UC_ARM_REG_LR]
    _it = [a.itrace]
    def on_it(u, ad, sz, ud):
        if _it[0] > 0:
            _it[0] -= 1
            print('I %x %s %x' % (ad, ' '.join('%x' % u.reg_read(r) for r in _ITR), u.reg_read(UC_ARM_REG_CPSR) & 0xF00000DF))
    uc.hook_add(UC_HOOK_CODE, on_it, begin=0, end=0xFFFFFFFF)
def on_intr(uc, intno, ud):
    print(f'EXCEPTION {intno} at pc={uc.reg_read(UC_ARM_REG_PC):#x} lr={uc.reg_read(UC_ARM_REG_LR):#x} sp={uc.reg_read(UC_ARM_REG_SP):#x} cpsr={uc.reg_read(UC_ARM_REG_CPSR):#x} r0-5={[hex(R(i)) for i in range(6)]}')
    uc.emu_stop()
uc.hook_add(UC_HOOK_INTR, on_intr)
def on_bad(uc, access, addr, size, value, ud):
    print(f'BAD memory access type {access} at {addr:#x} size {size} pc={uc.reg_read(UC_ARM_REG_PC):#x} lr={uc.reg_read(UC_ARM_REG_LR):#x}')
    return False
uc.hook_add(UC_HOOK_MEM_READ_UNMAPPED | UC_HOOK_MEM_WRITE_UNMAPPED | UC_HOOK_MEM_FETCH_UNMAPPED, on_bad)

# emulator control device: 0x800F0000 read = a tick is pending (clears it); 0x800F0004 read = wake me at the next tick
dev = {'tick_pending': 0, 'force': False, 'ticks': 0}
lcd = {'cmds': [], 'data': 0, 'log': [], 'fb': [[0] * 258 for _ in range(136)], 'cmd': 0, 'params': [], 'x0': 0, 'x1': 85, 'y0': 0, 'y1': 135, 'x': 0, 'y': 0, 'writes': 0}
def lcd_cmd(c):
    lcd['cmd'] = c; lcd['params'] = []
    if c == 0x2C: lcd['x'], lcd['y'] = lcd['x0'], lcd['y0']
def lcd_data(v):
    c = lcd['cmd']
    if c == 0x2C:
        x, y = lcd['x'], lcd['y']
        if 0 <= y < 136 and 0 <= x < 86:
            lcd['fb'][y][3 * x] = (v >> 4) & 3; lcd['fb'][y][3 * x + 1] = (v >> 2) & 3; lcd['fb'][y][3 * x + 2] = v & 3
        lcd['writes'] += 1
        if lcd['writes'] > 11008 and a.lcdpix: print(f'  pix x={x} y={y} v={v:#x}')
        lcd['x'] += 1
        if lcd['x'] > lcd['x1']: lcd['x'] = lcd['x0']; lcd['y'] += 1
        if lcd['y'] > lcd['y1']: lcd['y'] = lcd['y0']
    else:
        lcd['params'].append(v & 0xFF)
        pr = lcd['params']
        if c == 0x2A and len(pr) == 4: lcd['x0'], lcd['x1'] = (pr[0] << 8) | pr[1], (pr[2] << 8) | pr[3]
        if c == 0x2B and len(pr) == 4: lcd['y0'], lcd['y1'] = (pr[0] << 8) | pr[1], (pr[2] << 8) | pr[3]
def on_dev(uc, access, addr, size, value, ud):
    if access == UC_MEM_WRITE and 0x800F0100 <= addr <= 0x800F0104:
        v = value & 0xFFFFFFFF
        if addr == 0x800F0100: lcd['log'].append(('C', v)); lcd_cmd(v)
        else:
            lcd_data(v)
            lcd['data'] += 1
            lcd.setdefault('vals', []).append(v)
            if lcd['log'] and lcd['log'][-1][0] == 'D': lcd['log'][-1] = ('D', lcd['log'][-1][1] + 1)
            else: lcd['log'].append(('D', 1))
            lcd.setdefault('runs', []).append(len(lcd['vals']) - 1) if lcd['log'][-1][1] == 1 else None
        return
    if access != UC_MEM_READ: return
    if addr == 0x800F0000:
        uc.mem_write(addr, dev['tick_pending'].to_bytes(4, 'little')); dev['tick_pending'] = 0
    elif addr == 0x800F0004:
        dev['force'] = True
    elif addr == 0x800F0020:
        _k = 0
        if keyq and keyq[0][0] <= dev['ticks']: _k = keyq.pop(0)[1] | 0x100
        uc.mem_write(addr, _k.to_bytes(4, 'little'))
keyq = sorted((int(t), int(c, 0)) for t, c in (x.split(':') for x in a.keys.split(','))) if a.keys else []
uc.hook_add(UC_HOOK_MEM_READ | UC_HOOK_MEM_WRITE, on_dev, begin=0x800F0000, end=0x800F01FF)

def save_png(path, fb, scale=3):
    import zlib, struct
    h = len(fb); w = len(fb[0]); pal = [255, 170, 85, 0]
    raw = bytearray()
    for row in fb:
        line = bytearray()
        for v in row: line += bytes([pal[v]]) * scale
        for _ in range(scale): raw += b'\0' + line
    def chunk(t, d): c = struct.pack('>I', len(d)) + t + d; return c + struct.pack('>I', zlib.crc32(t + d))
    png = b'\x89PNG\r\n\x1a\n' + chunk(b'IHDR', struct.pack('>IIBBBBB', w * scale, h * scale, 8, 0, 0, 0, 0)) + chunk(b'IDAT', zlib.compress(bytes(raw))) + chunk(b'IEND', b'')
    open(path, 'wb').write(png)
import os, hashlib
_last = [None]; _n = [0]
def frame_check():
    G = rd(0x91A8)
    if not G: return
    fb = rd(G + 0x10)
    if not fb: return
    raw = bytes(uc.mem_read(fb, 86 * 127)); h = hashlib.md5(raw).digest()
    if h == _last[0]: return
    _last[0] = h; os.makedirs(a.frames, exist_ok=True)
    rows = [[v for b in raw[y*86:(y+1)*86] for v in ((b >> 4) & 3, (b >> 2) & 3, b & 3)] for y in range(127)]
    save_png('%s/f%04d_t%d.png' % (a.frames, _n[0], dev['ticks']), rows, 1); _n[0] += 1
CHUNK = 20000
TICK_INSNS = 1000000
executed = 0; since_tick = 0; injected = 0
uc.reg_write(UC_ARM_REG_CPSR, 0xD3)
pc = cfg['entry']
try:
    while executed < a.max:
        cpsr = uc.reg_read(UC_ARM_REG_CPSR)
        if dev['force'] or since_tick >= TICK_INSNS:
            dev['tick_pending'] = 1; dev['force'] = False; since_tick = 0; dev['ticks'] += 1
            if a.frames and dev['ticks'] % 5 == 0: frame_check()
            if a.on_at >= 0:
                mmio[0x800440B0] = 2 if a.on_at <= dev['ticks'] < a.on_at + a.on_for else 0
        if dev['tick_pending'] and not cpsr & 0x80 and pc >= 0x1000 and 0x1000 <= rd(0x38) < 0xE8000:
            cur = uc.reg_read(UC_ARM_REG_PC)
            uc.reg_write(UC_ARM_REG_CPSR, (cpsr & ~0x3F) | 0x92)      # IRQ mode, ARM state, IRQ off
            uc.reg_write(UC_ARM_REG_SPSR, cpsr)
            uc.reg_write(UC_ARM_REG_LR, (cur + 4) & 0xFFFFFFFF)
            pc = rd(0x38); injected += 1                       # the vector at 0x18 loads its target from 0x38
        uc.emu_start(pc, 0, count=CHUNK)
        executed += CHUNK; since_tick += CHUNK
        if a.trace_chunks:
            print('%x %x %x %x %x %x %x %x %x %x' % (uc.reg_read(UC_ARM_REG_PC), uc.reg_read(UC_ARM_REG_CPSR), R(0), R(1), R(2), R(3), R(4), uc.reg_read(UC_ARM_REG_SP), uc.reg_read(UC_ARM_REG_LR), executed))
        if injected and injected < 2 and a.regs is False and executed < 4000000 + 0: pass
        if a.trace_inj and injected: print('after chunk pc', hex(uc.reg_read(UC_ARM_REG_PC)), 'cpsr', hex(uc.reg_read(UC_ARM_REG_CPSR))); a.trace_inj -= 1
        cpsr = uc.reg_read(UC_ARM_REG_CPSR)
        pc = uc.reg_read(UC_ARM_REG_PC) | (1 if cpsr & 0x20 else 0)
except UcError as e:
    print('stopped:', e, 'pc =', hex(uc.reg_read(UC_ARM_REG_PC)), 'lr =', hex(uc.reg_read(UC_ARM_REG_LR)))
print(f'ticks delivered {injected}, instructions {executed}')
if 'timers' in sym:
    for i in range(128):
        b = sym['timers'] + 28 * i; k, kind, exp, rs, fn, inp, act = [rd(b + 4 * j) for j in range(7)]
        if kind == 2: print(f'app timer {k:#x} fn {fn:#x} input {inp:#x} expiry {exp} resched {rs} active {act}')
if 'isr_fn' in sym:
    print('registered ISRs:', [(i, hex(rd(sym['isr_fn'] + 4 * i)), hex(rd(sym['isr_arg'] + 4 * i))) for i in range(64) if rd(sym['isr_fn'] + 4 * i)])
    print('enabled IRQs:', [i for i in range(64) if mmio.get(0x80000120 + 0x10 * i, 0) & 4])
if a.lenient: print('stub call counts:', sorted(((n, hex(ad)) for ad, n in seen.items()), reverse=True)[:14])
if a.png:
    save_png(a.png, lcd['fb']); print('screen saved to', a.png, 'writes', lcd['writes'])
if a.lcd:
    from collections import Counter
    hist = Counter(lcd.get('vals', [])); print('LCD value histogram:', sorted(hist.items())[:40])
    out = []
    for k, v in lcd['log'][:a.lcd]: out.append(f'C{v:02x}' if k == 'C' else f'D*{v}')
    print('LCD:', ' '.join(out), '... total data words', lcd['data'])
    # parameters of each command: print the data values following the first occurrences of 2A/2B/2C
    vals = lcd.get('vals', []); pos = 0; seen = {}
    for k, v in lcd['log']:
        if k == 'D':
            seen_cmd = last
            if seen.get(seen_cmd, 0) < 3 and v < 50: print(f'  cmd {seen_cmd:02x} params', [hex(x) for x in vals[pos:pos + v]]); seen[seen_cmd] = seen.get(seen_cmd, 0) + 1
            elif seen.get(seen_cmd, 0) < 3: print(f'  cmd {seen_cmd:02x} data first', [hex(x) for x in vals[pos:pos + 24]], 'count', v); seen[seen_cmd] = seen.get(seen_cmd, 0) + 1
            pos += v
        else: last = v
if uc.reg_read(UC_ARM_REG_PC) & ~1 == sym.get('raise', 0) & ~1:
    sp_ = uc.reg_read(UC_ARM_REG_SP); ws = [rd(sp_ + 4 * i) for i in range(64)]
    print('ABORT (raise) callers on stack:', [hex(w) for w in ws if 0xE8000 <= w < 0x6B8000 and w & 1][:8])
print('pc', hex(uc.reg_read(UC_ARM_REG_PC)), 'lr', hex(uc.reg_read(UC_ARM_REG_LR)), 'sp', hex(uc.reg_read(UC_ARM_REG_SP)), 'regs', [hex(R(i)) for i in range(13)])
if 'worker_log_n' in sym:
    wn = rd(sym['worker_log_n']); print('worker messages:', [hex(rd(sym['worker_log'] + 4*i)) for i in range(wn)])
if 'nthreads' in sym:
    n = rd(sym['nthreads'])
    print(f'threads ({n}), current {rd(sym["current_thread"]):#x}:')
    for i in range(n):
        t = rd(sym['threads'] + 4 * i)
        bo = rd(sym['blocked_on'] + 4 * i) if 'blocked_on' in sym else 0
        print(f'  {t:#x} {cstr(rd(t + 0x2c)):28s} prio {rd(t + 0x30):3d} state {rd(t + 0x34)} sp {rd(t + 8):#x} waits on {bo:#x}')
for d in a.dump:
    ad, ln = (int(x, 16) for x in d.split(':'))
    print(f'mem {ad:#x}:', ' '.join(f'{rd(ad + 4*i):08x}' for i in range(ln // 4)))
for v in a.dump_va:
    va = int(v, 16); l1 = rd(0x800c0000 + 4 * (va >> 20))
    l2 = rd((l1 & 0xFFFFFC00) + 4 * ((va >> 12) & 0xFF)) if l1 & 3 == 1 else None
    print(f'VA {va:#x}: L1 {l1:#x} L2 {None if l2 is None else hex(l2)}')
print('debug: vec38', hex(rd(0x38)), 'cpsr', hex(uc.reg_read(UC_ARM_REG_CPSR)), 'ticks', dev['ticks'], 'pending', dev['tick_pending'])

if a.cov:
    open(a.cov, 'w').write('\n'.join('%x' % x for x in dict.fromkeys(covset)))

if a.wpages:
    for pg, n in wp.most_common(12): print('wpage %#x writes %d top pc %s' % (pg << 12, n, [(hex(k), v) for k, v in wpc[pg].most_common(2)]))

if a.fbpng:
    _G = rd(0x91A8); _fb = rd(_G + 0x10); _h = rd(_G + 0x0C) or 127
    _rows = []
    for _y in range(127):
        _r = bytes(uc.mem_read(_fb + _y * 86, 86))
        _rows.append([v for b in _r for v in ((b >> 4) & 3, (b >> 2) & 3, b & 3)])
    save_png(a.fbpng, [r + [0] * (258 - len(r)) for r in _rows]) if False else save_png(a.fbpng, _rows)
    print('framebuffer at', hex(_fb), 'saved to', a.fbpng)

if a.fbhash:
    import hashlib
    _G = rd(0x91A8); _fb = rd(_G + 0x10)
    _h = 0xcbf29ce484222325
    for _b in bytes(uc.mem_read(_fb, 86 * 127)): _h = ((_h ^ _b) * 0x100000001b3) & 0xFFFFFFFFFFFFFFFF
    print('fbhash %x' % _h)
