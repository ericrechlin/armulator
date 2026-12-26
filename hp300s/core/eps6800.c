/* SPDX-License-Identifier: GPL-2.0-or-later */
/* ELAN ePS6800 Product Specification v0.8, sections 7, 8 and 12. */
#include "eps6800.h"
#include <string.h>

enum {
    IND0, FSR0, BSR, IND1, FSR1, BSR1, SP, PCL, PCM, PCH, ACC, TBL, TBM,
    TBH, LCD, STATUS, IND2, FSR2, BSR2,
    CPUCON = 0x20, POST, COL, PAGE, INTSTA, T0, TL0, TH0, CL0, CH0,
    T1, TL1, T2, TL2, LCDCON,
    STROBE = 0x30, PA, PACON, DCRA, WAKE, PAIE, PAIF, PB, PBCON, DCRB
};
enum { C = 1, DC = 2, Z = 4, OV = 8, SLE = 16, SGE = 32, PD = 64, TO = 128 };
enum { FAST = 1, IDLE = 2, GIE = 4, WBK = 128 };

void eps_reset(Eps *s)
{
    memset(s, 0, sizeof(*s));
    s->reg[FSR1] = s->reg[FSR2] = 128;
    s->reg[STATUS] = TO | PD;
    s->reg[CPUCON] = FAST;
    s->reg[POST] = 0x70;
    s->reg[DCRA] = s->reg[DCRB] = 255;
    s->reg[0x3c] = 15;
}

/* The keys connect the active low strobes to input pins. ON has its own
   input on PA7 and can wake the machine when scanning is suspended. */
static unsigned pins(const Eps *s)
{
    const uint8_t *r = s->reg;
    unsigned low = s->matrix[0] & 128;
    unsigned drive = ~(r[DCRB] | r[PB]);
    if (r[STROBE] & 32)
        drive = r[STROBE] & 0x50 ? 127 : 1u << (r[STROBE] & 15);
    for (int i = 0; i < 7; ++i)
        if (drive & (1 << i))
            low |= s->matrix[i];
    return (r[DCRA] & ~low) | (r[PA] & ~r[DCRA]);
}

static void transitions(Eps *s, unsigned before)
{
    unsigned falling = before & ~pins(s);
    s->reg[PAIF] |= falling;
    if (falling & s->reg[WAKE])
        s->asleep = 0;
}

void eps_key(Eps *s, unsigned col, unsigned mask, int down)
{
    if (col >= 7) return;
    unsigned before = pins(s);
    if (down) s->matrix[col] |= mask;
    else s->matrix[col] &= ~mask;
    transitions(s, before);
}

static void push(Eps *s, unsigned dest)
{
    s->reg[SP] -= 2;
    s->stack[(s->reg[SP] >> 1) & 31] = s->pc;
    s->pc = dest;
}

static unsigned reload(const uint8_t *r, int n)
{
    return n == 0 ? r[TL0] + 256u * r[TH0] : r[n == 1 ? TL1 : TL2];
}

static const unsigned control[] = {T0, T1, T2};

/* Timers count down to underflow. The separate 32 kHz oscillator keeps
   timer 1 running in idle. Retain fractional ticks across page frames. */
static void advance(Eps *s, unsigned ticks)
{
    uint8_t *r = s->reg;
    if (s->asleep && !(r[CPUCON] & IDLE)) return;
    s->slow_phase += SLOW_HZ * ticks;
    unsigned slow = s->slow_phase / FAST_HZ;
    s->slow_phase %= FAST_HZ;
    for (int n = 0; n < 3; ++n) {
        unsigned ctrl = r[control[n]];
        if (!(ctrl & 8) || (!n && (ctrl & 32))) continue;
        unsigned shift = (n == 1 ? 2 : 0) + (ctrl & 3) * (n == 2 ? 1 : 2);
        unsigned add = ctrl & 4 && n != 1 ? (s->asleep ? 0 : ticks / 2) : slow;
        s->phase[n] += add;
        unsigned elapsed = s->phase[n] >> shift;
        s->phase[n] &= (1u << shift) - 1;
        if (elapsed > s->counter[n]) {
            unsigned period = reload(r, n) + 1;
            s->counter[n] = period - 1 - (elapsed - s->counter[n] - 1) % period;
            r[INTSTA] |= 1 << n;
            if (n == 1 && (ctrl & 128)) s->asleep = 0;
        } else s->counter[n] -= elapsed;
    }
}

static void interrupt(Eps *s)
{
    uint8_t *r = s->reg;
    if (!(r[CPUCON] & GIE) || s->repeat) return;
    if (r[PAIF] & r[PAIE]) {
        push(s, 2);
    } else {
        unsigned enabled = ((r[T0] & 16) >> 4) | ((r[T1] & 16) >> 3) | ((r[T2] & 16) >> 2);
        if (!(r[INTSTA] & enabled)) return;
        push(s, 8);
    }
    r[CPUCON] &= ~GIE;
}

/* Resolve the address once, including read/modify/write operations.
   The post-update is done once per operand. */
static unsigned address(Eps *s, unsigned a)
{
    uint8_t *r = s->reg;
    unsigned b = r[BSR];
    if (a == IND0) {
        a = r[FSR0];
        if (r[POST] & 1) r[FSR0] += r[POST] & 16 ? 1 : -1;
    } else if (a == IND1 || a == IND2) {
        unsigned bit = a == IND1 ? 2 : 8;
        unsigned ptr = a == IND1 ? FSR1 : FSR2;
        unsigned pos = (r[ptr + 1] << 7) | (r[ptr] & 127);
        if (r[POST] & bit) {
            unsigned next = pos + (r[POST] & (bit << 4) ? 1 : -1);
            r[ptr] = next | 128;
            r[ptr + 1] = (next >> 7) & 63;
        }
        return 128 + pos;
    }
    if (a == LCD) {
        unsigned col = r[COL];
        if (r[POST] & 4) r[COL] += r[POST] & 64 ? 1 : -1;
        return 0x3000 + (r[PAGE] & 3) * 256 + col;
    }
    if (a >= 128) return a + 128 * b;
    if (a >= 0x24 && a <= 0x3f && (r[CPUCON] & WBK)) return 0x4000 + a - 0x24;
    return a;
}

static unsigned load(const Eps *s, unsigned a)
{
    if (a >= 0x4000) return s->extra[a - 0x4000];
    if (a >= 0x3000) return (a & 255) < COLS ? s->lcd[(a >> 8) & 3][a & 255] : 0;
    if (a >= 128) return s->bank[a - 128];
    switch (a) {
    case PA: return pins(s);
    case PCL: return s->pc & 255;
    case PCM: return s->pc >> 8;
    case CL0: return s->counter[0] & 255;
    case CH0: return s->counter[0] >> 8;
    default: return s->reg[a];
    }
}

static void store(Eps *s, unsigned a, uint8_t v)
{
    uint8_t *r = s->reg;
    if (a >= 0x4000) { s->extra[a - 0x4000] = v; return; }
    if (a >= 0x3000) {
        if ((a & 255) < COLS) s->lcd[(a >> 8) & 3][a & 255] = v;
        return;
    }
    if (a >= 128) { s->bank[a - 128] = v; return; }
    switch (a) {
    case PCL: s->pc = (s->pc & 0xff00) | v; return;
    case PCM: s->pc = (s->pc & 255) | (v << 8); return;
    case PCH: return;
    case TBH: v &= 1; break;
    case BSR: case BSR1: case BSR2: v &= 63; break;
    case FSR1: case FSR2: v |= 128; break;
    case STATUS: v = (v & 63) | (r[STATUS] & (TO | PD)); break;
    case PA: case PB: case DCRA: case DCRB: case STROBE: {
        unsigned before = pins(s);
        r[a] = v;
        transitions(s, before);
        return;
    }
    case T0: case T1: case T2:
        if (v & ~r[a] & 8) {
            int n = a == T0 ? 0 : a == T1 ? 1 : 2;
            s->counter[n] = reload(r, n);
            s->phase[n] = 0;
        }
        break;
    }
    r[a] = v;
}

static void flags(Eps *s, unsigned mask, unsigned value)
{
    s->reg[STATUS] = (s->reg[STATUS] & ~mask) | (value & mask);
}

static unsigned zero(Eps *s, unsigned v)
{
    flags(s, Z, (uint8_t)v ? 0 : Z);
    return v;
}

/* SUB A,r also subtracts the accumulator FROM the other operand.
   In both binary and decimal arithmetic C means no borrow. */
static uint8_t arithmetic(Eps *s, unsigned op, int x)
{
    int a = s->reg[ACC], sub = op >= 0x16, decimal = op == 0x14 || op == 0x1a;
    int cin = op == 0x10 || op == 0x16 ? sub : s->reg[STATUS] & C;
    int y = sub ? -a - 1 : a;
    int val = x + y + cin;
    int lo = (x & 15) + (y & 15) + cin;
    int carry = sub ? val >= 0 : val > 255;
    int half = lo > 15, f = 0;
    if (decimal) {
        if (!sub) {
            half = lo > 9;
            if (half) val += 6;
            carry = val > 0x99;
            if (carry) val += 0x60;
        } else {
            if (!half) val -= 6;
            if (!carry) val -= 0x60;
        }
    } else {
        int sign = (int8_t)x + (int8_t)y + cin;
        if (sign < -128 || sign > 127) f |= OV;
        if (sign >= 0) f |= SGE;
        if (sign <= 0) f |= SLE;
    }
    flags(s, decimal ? 7 : 63, f | (carry ? C : 0) | (half ? DC : 0) | ((uint8_t)val ? 0 : Z));
    return val;
}

static void table(Eps *s, const uint16_t *rom, unsigned op, unsigned a)
{
    uint8_t *r = s->reg;
    unsigned pos = (r[TBH] << 16) | (r[TBM] << 8) | r[TBL];
    if (op == 0x2f) pos += r[ACC];
    unsigned byte = rom[(pos >> 1) & 65535] >> (8 * (pos & 1));
    if (op == 0x2d || op == 0x2e) {
        pos += op == 0x2d ? 1 : -1;
        r[TBL] = pos;
        r[TBM] = pos >> 8;
        r[TBH] = (pos >> 16) & 1;
    }
    store(s, a, byte);
}

static int execute(Eps *s, const uint16_t *rom)
{
    unsigned w = rom[s->pc++], op = w >> 8, k = w & 255;
    uint8_t *r = s->reg;
    unsigned acc = r[ACC], carry = r[STATUS] & C;
    if (op >= 0xc0) {
        unsigned dest = (s->pc & 0xe000) | (w & 8191);
        if (op >= 0xe0) push(s, dest);
        else s->pc = dest;
        return 1;
    }
    if (op >= 0x80) {
        unsigned p = op & 31;
        unsigned src = address(s, op < 0xa0 ? k : p);
        unsigned dst = address(s, op < 0xa0 ? p : k);
        store(s, dst, load(s, src));
        return dst == PCL ? 2 : 1;
    }
    if (op >= 0x58) {
        unsigned a = address(s, k), x = load(s, a), bit = 1u << (op & 7);
        if (op < 0x68) {
            unsigned dest = rom[s->pc++];
            if (!!(x & bit) == (op >= 0x60)) s->pc = dest;
            return 2;
        }
        store(s, a, op < 0x70 ? x & ~bit : op < 0x78 ? x | bit : x ^ bit);
        return 1;
    }
    if (op >= 0x30 && op < 0x40) {
        push(s, w & 4095);
        return 1;
    }
    if (!op) {
        switch (w) {
        case 0: break;
        case 1: r[STATUS] |= PD | TO; break;
        case 2: s->asleep = 1; r[STATUS] &= ~PD; break;
        case 0x20: s->pc = rom[s->pc]; return 2;
        case 0x30: {
            unsigned dest = rom[s->pc++];
            push(s, dest);
            return 2;
        }
        default: s->fault = 1; break;
        }
        return 1;
    }
    if (op == 0x2b) {
        if (k < 254) { s->fault = 1; return 1; }
        s->pc = s->stack[(r[SP] >> 1) & 31];
        r[SP] += 2;
        if (k == 255) r[CPUCON] |= GIE;
        return 1;
    }

    int immediate = op >= 0x40 && op < 0x4f;
    unsigned a = immediate ? ACC : address(s, k);
    unsigned x = immediate ? k : load(s, a);
    if ((op >= 0x47 && op <= 0x49) || op >= 0x55) {
        unsigned dest = rom[s->pc++];
        if ((op == 0x47 || op == 0x55) ? acc >= x :
            (op == 0x48 || op == 0x56) ? acc <= x : acc == x) s->pc = dest;
        return 2;
    }
    if (op >= 0x2c && op <= 0x2f) {
        table(s, rom, op, a);
        return 2;
    }
    unsigned dst = (op & 1) && !immediate ? a : ACC;
    unsigned value;
    switch (op) {
    case 0x02: case 0x03: case 0x44: value = zero(s, x | acc); break;
    case 0x04: case 0x05: case 0x45: value = zero(s, x & acc); break;
    case 0x06: case 0x07: case 0x46: value = zero(s, x ^ acc); break;
    case 0x08: case 0x09: value = zero(s, ~x); break;
    case 0x0a: case 0x0b: case 0x22:
        value = (x >> 1) | (carry << 7);
        if (op != 0x22) flags(s, C, x & 1);
        break;
    case 0x0c: case 0x0d: case 0x23:
        value = (x << 1) | carry;
        if (op != 0x23) flags(s, C, x >> 7);
        else dst = ACC;
        break;
    case 0x0e: case 0x0f: value = (x << 4) | (x >> 4); break;
    case 0x10: case 0x11: case 0x12: case 0x13: case 0x14: case 0x15:
    case 0x16: case 0x17: case 0x18: case 0x19: case 0x1a: case 0x1b:
        value = arithmetic(s, op & ~1u, x);
        if (op <= 0x13 && (r[STATUS] & C)) {
            if (dst == PCL) s->pc += 256;
            if (dst == TBL) ++r[TBM];
        }
        break;
    case 0x1c: case 0x1d: case 0x1e: case 0x1f:
        value = zero(s, x + (op < 0x1e ? 1 : -1));
        flags(s, C, op < 0x1e ? x == 255 : x != 0);
        break;
    case 0x20: value = zero(s, x); break;
    case 0x21: value = acc; break;
    case 0x24: dst = a; value = zero(s, 0); break;
    case 0x25: zero(s, x); return 1;
    case 0x27: s->repeat = x ? x : 256; return 1;
    case 0x29: dst = ACC; value = x & 15; break;
    case 0x2a: value = x >> 4; break;
    case 0x40: case 0x41: case 0x42: case 0x43:
        dst = op == 0x43 ? BSR : TBL + op - 0x40;
        value = k;
        break;
    case 0x4a: case 0x4b: case 0x4c: case 0x4d:
        value = arithmetic(s, op <= 0x4b ? 0x10 + 2 * (op & 1) : 0x16 + 2 * (op & 1), k);
        break;
    case 0x4e: value = k; break;
    case 0x50: case 0x51: {
        unsigned dest = rom[s->pc++];
        store(s, dst, x - 1);
        if (x != 1) s->pc = dest;
        return 2;
    }
    case 0x54: r[ACC] = x; dst = a; value = acc; break;
    case 0x01: case 0x4f: case 0x26: case 0x28: case 0x52: case 0x53: {
        int high = op == 0x4f || op == 0x28 || op == 0x53;
        if (op != 0x26 && op != 0x28)
            r[ACC] = (acc & 240) | (high ? x >> 4 : x & 15);
        dst = a;
        if (op == 0x01) value = (x >> 4) | (acc << 4);
        else if (op == 0x4f) value = (x << 4) | (acc & 15);
        else value = high ? (x & 15) | (acc << 4) : (x & 240) | (acc & 15);
        break;
    }
    default: s->fault = 1; return 1;
    }
    /* FSR1 and FSR2 are the low seven bits of banked pointers. Direct
       pointer arithmetic must reach the same byte as stepping INDF.
       In particular the firmware walks a table with repeated ADDs and
       indexes fields with INC, crossing a bank within a record. */
    if (dst == FSR1 || dst == FSR2) {
        int delta = 0;
        if (op == 0x11 || op == 0x13) delta = acc + (op == 0x13 && carry);
        if (op == 0x17 || op == 0x19) delta = -(int)acc - (op == 0x19 && !carry);
        if (op == 0x1d) delta = 1;
        if (op == 0x1f) delta = -1;
        unsigned pos = ((r[dst + 1] << 7) | (x & 127)) + delta;
        r[dst + 1] = (pos >> 7) & 63;
    }
    store(s, dst, value);
    return dst == PCL ? 2 : 1;
}

int eps_step(Eps *s, const uint16_t *rom)
{
    if (s->asleep) {
        advance(s, 32);
        return 32;
    }
    interrupt(s);
    unsigned start = s->pc;
    int repeated = s->repeat != 0;
    int cycles = execute(s, rom);
    if (repeated && s->repeat && --s->repeat) s->pc = start;
    int ticks = cycles * (s->reg[CPUCON] & FAST ? 2 : 61);
    advance(s, ticks);
    return ticks;
}

void eps_run(Eps *s, const uint16_t *rom, unsigned ticks)
{
    unsigned count = 0;
    while (count < ticks && !s->fault) {
        if (s->asleep && !(s->reg[CPUCON] & IDLE)) break;
        count += eps_step(s, rom);
    }
}
