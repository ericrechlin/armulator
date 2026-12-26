/* SPDX-License-Identifier: GPL-2.0-or-later */
/* One WebAssembly instance per calculator. Only the CPU, never the ROM,
   belongs to a state file. */
#include "eps6800.h"
#include <string.h>

static uint16_t rom[65536];
static Eps cpu;

uint16_t *reset(void)
{
    eps_reset(&cpu);
    return rom;
}

void key(unsigned column, unsigned mask, int down)
{
    /* Avoid a key edge in the timer interrupt or just before it. In
       either case the firmware can clear the edge before scanning.
       Wait for the input to be enabled in the first half of an idle
       timer period. ON in deep sleep must get through immediately. */
    if (down) {
        for (unsigned t = 0; t < FAST_HZ / 2 && !cpu.fault;) {
            if (cpu.asleep && !(cpu.reg[0x20] & 2)) break;
            if (cpu.asleep && (cpu.reg[0x35] & mask) &&
                2 * cpu.counter[1] >= cpu.reg[0x2b]) break;
            t += eps_step(&cpu, rom);
        }
    }
    eps_key(&cpu, column, mask, down);
}

int run(unsigned ticks)
{
    eps_run(&cpu, rom, ticks);
    if (cpu.fault) return -1;
    return cpu.asleep && !(cpu.reg[0x20] & 2);
}

const uint8_t *display(void)
{
    /* The images can resume scanning and updating the glass after ON
       without reasserting LCDON. Blank in deep sleep or on BLANK. */
    if (cpu.asleep && !(cpu.reg[0x20] & 2)) return 0;
    return (cpu.reg[0x2e] & 0x40) ? 0 : cpu.lcd[0];
}

Eps *state(void)
{
    return &cpu;
}

unsigned length(void)
{
    return sizeof(cpu);
}

/* Validate the fields which address arrays even after a file checksum
   succeeds. Loads take place in a new instance before installation. */
int restore(void)
{
    if (cpu.reg[2] >= 64 || cpu.reg[5] >= 64 || cpu.reg[18] >= 64 ||
        cpu.reg[4] < 128 || cpu.reg[17] < 128 || cpu.reg[13] > 1 ||
        cpu.asleep > 1 || cpu.fault || cpu.repeat > 256 ||
        cpu.slow_phase >= FAST_HZ) return 0;
    memset(cpu.matrix, 0, sizeof(cpu.matrix));
    return 1;
}
