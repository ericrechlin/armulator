/* SPDX-License-Identifier: GPL-2.0-or-later */
/* Small programs written for the ePS6800, independent of calculator firmware. */
#include "../core/eps6800.h"
#include <assert.h>
#include <stdio.h>

static Eps s;
static uint16_t code[65536];
#define R s.reg
#define A R[10]
#define FLAGS R[15]

static void step(unsigned word)
{
    code[s.pc] = word;
    eps_step(&s, code);
    assert(!s.fault);
}

static void arithmetic(void)
{
    eps_reset(&s);
    step(0x4e60); step(0x4a70);
    assert(A == 0xd0 && (FLAGS & 63) == 0x28);
    step(0x4e02); step(0x4c01);
    assert(A == 255 && (FLAGS & 63) == 16);
    step(0x4b00);
    assert(A == 255 && !(FLAGS & 1));
    step(0x4a01);
    assert(A == 0 && (FLAGS & 63) == 55);
    step(0x4d00);
    assert(A == 0 && (FLAGS & 7) == 7);
    R[72] = 0x59; A = 0x40;
    step(0x1448);
    assert(A == 0 && (FLAGS & 7) == 7);
    A = 0x60;
    step(0x1a48);
    assert(A == 0x99 && !(FLAGS & 1));
    step(0x0d48);
    assert(R[72] == 0xb2 && !(FLAGS & 1));
    step(0x0c48); assert(A == 0x64 && (FLAGS & 1));
    step(0x2248); assert(A == 0xd9 && (FLAGS & 1));
    step(0x2348); assert(A == 0x65 && (FLAGS & 1));
    step(0x4645); step(0x4510); assert(!A && (FLAGS & 4));
    step(0x4455); step(0x090a); assert(A == 0xaa && !(FLAGS & 4));
}

static void nibbles(void)
{
    eps_reset(&s);
    A = 0x45; R[71] = 0x12;
    step(0x0147); assert(A == 0x42 && R[71] == 0x51);
    step(0x4f47); assert(A == 0x45 && R[71] == 0x12);
    step(0x5247); assert(A == 0x42 && R[71] == 0x15);
    step(0x5347); assert(A == 0x41 && R[71] == 0x25);
    step(0x5447); assert(A == 0x25 && R[71] == 0x41);
    step(0x2847); step(0x2647); assert(R[71] == 0x55);
    step(0x2947); assert(A == 5);
    step(0x0f0a); assert(A == 0x50);
    step(0x2a0a); assert(A == 5);
}

static void branches(void)
{
    eps_reset(&s);
    code[1] = 0xba17;
    step(0x30); assert(s.pc == 0xba17 && R[6] == 254);
    step(0xe174); assert(s.pc == 0xa174);
    step(0x3abc); assert(s.pc == 0xabc);
    for (int i = 0; i < 3; i++) step(0x2bfe);
    assert(s.pc == 2 && !R[6]);
    s.pc = 0x6fe; A = 3;
    step(0x1107); assert(s.pc == 0x702);
    code[0x703] = 0xff0;
    step(0x4903); assert(s.pc == 0xff0);
    step(0x7445); step(0x7b45); step(0x6c45);
    assert(R[69] == 8);
    code[0xff4] = 0x802;
    step(0x6345); assert(s.pc == 0x802);
    code[0x803] = 0x802;
    for (int i = 0; i < 8; i++) step(0x5145);
    assert(!R[69] && s.pc == 0x804);
}

static void memory(void)
{
    /* Two ways of reaching the same field in a table of seven-byte
       records. The nineteenth starts at offset 126 in the bank. */
    eps_reset(&s);
    R[4] = 0xfe; R[5] = 22;
    step(0x1d04); step(0x1d04);
    assert(R[4] == 0x80 && R[5] == 23);
    step(0x1f04);
    assert(R[4] == 0xff && R[5] == 22);
    R[4] = 0x80;
    step(0x4e07);
    for (int i = 0; i < 19; i++) step(0x1104);
    assert(R[4] == 0x85 && R[5] == 23);
    R[17] = 0xff; R[18] = 63;
    step(0x1d11);
    assert(R[17] == 0x80 && !R[18]);
    step(0x1711);
    assert(R[17] == 0xf9 && R[18] == 63);

    eps_reset(&s);
    step(0x4303); step(0x4e55); step(0x21ff);
    step(0x4eff); step(0x2101); step(0x2104);
    step(0x4e33); step(0x2121);
    step(0x8300); /* IND1 <- IND0, both advance, only FSR1 carries */
    assert(R[1] == 0 && R[2] == 3 && R[4] == 128 && R[5] == 1 && s.bank[127] == 85);
    step(0x6d21); step(0x1d03);
    assert(R[4] == 255 && !R[5] && s.bank[128] == 1);
    step(0x4201); step(0x4101); step(0x40ff);
    code[0x80ff] = 0x1987; code[0x8100] = 0x1234;
    step(0x2d0a); assert(A == 0x19);
    step(0x2e0a); assert(A == 0x34 && R[11] == 255 && R[12] == 1);
    step(0x4e01); step(0x2f0a); assert(A == 0x34 && R[11] == 255);
    step(0x7720); step(0x2131); step(0x2031); assert(A == 0x34);
    step(0x6f20); step(0x2031); assert(A == 255);
    step(0x4e44); step(0x2121);
    step(0x7123); step(0x4e03); step(0x270a);
    for (int i = 0; i < 3; i++) step(0x210e);
    assert(s.lcd[2][0] == 3 && s.lcd[2][2] == 3 && R[34] == 3 && !s.repeat);
}

static void wake(void)
{
    eps_reset(&s);
    R[0x35] = R[0x34] = 128;
    step(0x7220); step(2); assert(s.asleep);
    eps_key(&s, 3, 32, 1); assert(s.asleep);
    eps_key(&s, 0, 128, 1); assert(!s.asleep);
    code[2] = 0x2436;
    code[3] = 0x2bff;
    s.pc = 50;
    eps_step(&s, code); assert(s.pc == 3 && !(R[0x20] & 4));
    eps_step(&s, code); assert(s.pc == 50 && (R[0x20] & 4));
    eps_key(&s, 0, 128, 0);
    R[0x39] = 0xf7;
    step(0x2031); assert(A == 0xdf);
    R[0x39] = 0xff;
    step(0x2031); assert(A == 255);
    R[0x2b] = 3; A = 0x98; step(0x212a);
    assert(s.counter[1] == 3);
    step(0x7120); step(2);
    assert(s.asleep);
    code[8] = 0x6924; code[9] = 0x2bff;
    eps_run(&s, code, 550);
    assert(!s.asleep && !(R[0x24] & 2) && !R[6]);
}

int main(void)
{
    arithmetic(); nibbles(); branches(); memory(); wake();
    puts("ePS6800 arithmetic, nibble operations, branches, memory, LCD, keys and interrupts passed");
}
