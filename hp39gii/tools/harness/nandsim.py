"""Storage hardware for the exploration harness: NAND chip, GPMI, ECC8 and the APBH DMA engine.

Register layouts follow the i.MX23 / STMP37xx reference manual (cross-checked with Rockbox's generated
register headers and the Linux mxs-dma and gpmi-nand drivers); behaviour is only as detailed as the firmware needs.
"""
import struct

PAGE = 2048; SPARE = 64; RAW = PAGE + SPARE; PPB = 64

class Nand:
    ID = bytes([0xEC, 0xD3, 0x51, 0x95, 0x58])      # Samsung 8 Gbit, 2 KiB pages
    def __init__(s, blocks=8192, log=False):
        s.pages = {}; s.blocks = blocks; s.log = log
        s.mode = None; s.addr = []; s.col = 0; s.row = 0; s.buf = bytearray(RAW); s.out = b''; s.opos = 0
        s.cmd0 = None; s.prog = None
    def raw(s, row):
        return s.pages.get(row) or bytearray(b'\xFF' * RAW)
    def cmd(s, c):
        if s.log: print(f'    NAND cmd {c:#x}')
        if c == 0xFF: s.mode = None; s.addr = []; return
        if c in (0x00, 0x80, 0x60, 0x90, 0x05, 0x85): s.cmd0 = c; s.addr = []; s.mode = None; s.out_for(c); return
        if c == 0x30:
            s.row = s.row_of(); s.col = s.col_of(); s.buf = bytearray(s.raw(s.row)); s.out = bytes(s.buf); s.opos = s.col; s.mode = 'data'; return
        if c == 0xE0:
            if len(s.addr) >= 2: s.opos = s.addr[0] | (s.addr[1] << 8)
            s.mode = 'data'; return
        if c == 0x70: s.out = bytes([0xE0]); s.opos = 0; s.mode = 'status'; return
        if c == 0x10:                                                       # program commit
            if s.prog is not None:
                row, col, data = s.prog; pg = s.raw(row); pg[col:col + len(data)] = bytes(a & b for a, b in zip(pg[col:col + len(data)], data)) if False else data
                s.pages[row] = pg; s.prog = None
            return
        if c == 0xD0:                                                       # erase commit
            blk = (s.addr[0] | (s.addr[1] << 8) | (s.addr[2] << 16)) // PPB if len(s.addr) >= 3 else 0
            for r in range(blk * PPB, blk * PPB + PPB): s.pages.pop(r, None)
            return
    def out_for(s, c):
        if c == 0x90: s.out = Nand.ID; s.opos = 0
    def col_of(s): return s.addr[0] | (s.addr[1] << 8) if len(s.addr) >= 2 else 0
    def row_of(s): return (s.addr[2] | (s.addr[3] << 8) | (s.addr[4] << 16)) if len(s.addr) >= 5 else 0
    def addr_byte(s, b):
        s.addr.append(b)
        if s.cmd0 == 0x90: s.out = Nand.ID; s.opos = 0; s.mode = 'data'
        if s.cmd0 == 0x80 and len(s.addr) == 5: s.prog = [s.row_of(), s.col_of(), bytearray()]
    def data_in(s, data):
        if s.cmd0 in (0x80, 0x85) and s.prog is not None: s.prog[2] += bytes(data)
    def data_out(s, n):
        o = s.out[s.opos:s.opos + n]; s.opos += n
        return o + b'\xFF' * (n - len(o))

class Soc:
    """APBH DMA + GPMI + ECC8 glued to the CPU memory and the interrupt model."""
    def __init__(s, rd, wr, mem_read, mem_write, nand, trace=False):
        s.rd = rd; s.wr = wr; s.mr = mem_read; s.mw = mem_write; s.nand = nand; s.trace = trace
        s.apbh = {}; s.gpmi = {}; s.sema = [0] * 8; s.irq_ch = 0; s.irq_en = 0
        s.pending_irqs = set()
    def p(s, *a):
        if s.trace: print(*a)
    # ----- APBH -----
    def apbh_chan(s, off):
        if off < 0x40: return None
        n, r = divmod(off - 0x40, 0x70); return (n, r) if n < 8 else None
    def apbh_write(s, off, val, regs):
        if off == 0:
            rst = (val >> 16) & 0xFF
            if rst:
                regs[0x0] &= ~(0xFF << 16)
                for n in range(8):
                    if rst >> n & 1: s.sema[n] = 0
            return
        c = s.apbh_chan(off)
        if c and c[1] == 0x40:                                                   # SEMA increment
            n = c[0]; s.sema[n] += val & 0xFF
            regs[off & ~0xF] = (regs.get(off & ~0xF, 0) & ~0xFF0000) | (s.sema[n] << 16)
            s.run_chain(n, regs)
    def start_chain(s, n, ptr, regs):
        s.sema[n] = 1
        regs[0x40 + 0x70 * n + 0x10] = ptr
        s.run_chain(n, regs)
    def run_chain(s, n, regs):
        base = 0x40 + 0x70 * n
        ptr = regs.get(base + 0x10, 0)                                               # NXTCMDAR
        guard = 0
        while s.sema[n] > 0 and guard < 64:
            guard += 1
            nxt, cmd, buf = s.rd(ptr), s.rd(ptr + 4), s.rd(ptr + 8)
            words = (cmd >> 12) & 0xF; count = cmd >> 16; kind = cmd & 3
            pio = [s.rd(ptr + 12 + 4 * i) for i in range(words)]
            s.p(f'  APBH ch{n} desc@{ptr:#x} next={nxt:#x} cmd={cmd:#x} (kind {kind} count {count} words {words} chain {cmd >> 2 & 1} irq {cmd >> 3 & 1} sema {cmd >> 6 & 1}) buf={buf:#x} pio={[hex(x) for x in pio]}')
            regs[base] = ptr
            s.execute(kind, count, buf, pio)
            if cmd >> 6 & 1: s.sema[n] -= 1
            if cmd >> 3 & 1:
                regs[0x10] = regs.get(0x10, 0) | (1 << n)
            ptr = nxt
            regs[base + 0x10] = ptr
            if not (cmd >> 2 & 1) and s.sema[n] == 0: break
        regs[(0x40 + 0x70 * n + 0x40) & ~0xF] = s.sema[n] << 16
        s.update_irq(regs)
    def update_irq(s, regs):
        ctrl1 = regs.get(0x10, 0)
        s.pending_irqs.discard('apbh')
        if ctrl1 & (ctrl1 >> 8) & 0xFF: s.pending_irqs.add('apbh')
    # ----- GPMI + ECC8 -----
    def execute(s, kind, count, buf, pio):
        for i, v in enumerate(pio[:6]): s.gpmi[i * 0x10] = v
        ctrl0 = s.gpmi.get(0, 0)
        mode = (ctrl0 >> 24) & 3; asel = (ctrl0 >> 17) & 3; xfer = ctrl0 & 0xFFFF
        ecc = s.gpmi.get(0x20, 0); ecc_on = ecc >> 12 & 1; ecc_cmd = ecc >> 13 & 3; mask = ecc & 0x1FF
        if not pio:                                     # no PIO words: plain data move without a GPMI command
            return
        if mode == 0:                                   # WRITE
            if ecc_on:
                payload = s.gpmi.get(0x40, 0); aux = s.gpmi.get(0x50, 0)
                data = b''.join(s.mr(payload + 512 * i, 512) for i in range(8) if mask >> i & 1) + (s.mr(aux, s.aux_len(ecc, xfer)) if mask >> 8 & 1 else b'')
                s.p(f'    GPMI ECC encode write {len(data)} bytes mask {mask:#x}')
                s.nand.data_in(data)
            else:
                data = s.mr(buf, count) if kind == 2 else b''
                if asel == 1:
                    for b in data: s.nand.cmd(b)
                elif asel == 2:
                    for b in data: s.nand.addr_byte(b)
                else: s.nand.data_in(data)
                s.p(f'    GPMI write sel={asel} {data[:16].hex()}')
        elif mode == 1:                                 # READ
            if ecc_on:
                payload = s.gpmi.get(0x40, 0); aux = s.gpmi.get(0x50, 0)
                blocks = [i for i in range(8) if mask >> i & 1]
                raw = s.nand.data_out(xfer)
                pos = 0
                for i in blocks:
                    s.mw(payload + 512 * i, raw[pos:pos + 512]); pos += 512
                if mask >> 8 & 1: s.mw(aux, raw[pos:pos + s.aux_len(ecc, xfer)])
                s.p(f'    GPMI ECC decode read {xfer} mask {mask:#x}')
            else:
                data = s.nand.data_out(xfer)
                if kind == 1: s.mw(buf, data)
                s.p(f'    GPMI read {xfer} -> {data[:16].hex()}')
        elif mode == 2:                                 # READ_AND_COMPARE
            cmp_ = s.gpmi.get(0x10, 0); got = s.nand.data_out(1)[0]
            ok = (got & (cmp_ >> 16)) == (cmp_ & 0xFFFF & (cmp_ >> 16))
            s.p(f'    GPMI compare got {got:#x} cmp {cmp_:#x} ok {ok}')
            s.gpmi[0xB0] = 0 if ok else 1
        # WAIT_FOR_READY: instantaneous
    def aux_len(s, ecc, xfer): return max(0, xfer - 2048) if xfer > 2048 else 19
