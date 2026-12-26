/* SPDX-License-Identifier: GPL-2.0-or-later */
#ifndef EPS6800_H
#define EPS6800_H
#include <stdint.h>

/* ELAN ePS6800, RISC II. The frequency of the fast RC oscillator depends
   on the external resistor. Budget one million oscillator ticks a second. */
enum { FAST_HZ = 1000000, SLOW_HZ = 32768, COLS = 98, PAGES = 4 };

typedef struct {
    uint16_t pc, stack[32], repeat;
    uint8_t reg[128], bank[8192], extra[28], lcd[PAGES][COLS];
    uint8_t matrix[7], asleep, fault;
    uint16_t counter[3];
    uint32_t phase[3], slow_phase;
} Eps;

void eps_reset(Eps *cpu);
void eps_key(Eps *cpu, unsigned column, unsigned mask, int down);
int eps_step(Eps *cpu, const uint16_t *rom);
void eps_run(Eps *cpu, const uint16_t *rom, unsigned ticks);
#endif
