// SPDX-License-Identifier: GPL-2.0-or-later
//! Whatever word the processor meets as an instruction, the core goes on: a program gone wrong and a damaged saved
//! state run into data, and a core that panics takes the calculator's memory with it.
use armcpu::cpu::{Bus, Cpu};

struct Ram(Vec<u8>);
impl Bus for Ram {
    fn read8(&mut self, a: u32) -> u8 { self.0[a as usize & 0xFFFF] }
    fn read16(&mut self, a: u32) -> u16 { self.read8(a) as u16 | (self.read8(a.wrapping_add(1)) as u16) << 8 }
    fn read32(&mut self, a: u32) -> u32 { self.read16(a) as u32 | (self.read16(a.wrapping_add(2)) as u32) << 16 }
    fn write8(&mut self, a: u32, v: u8) { self.0[a as usize & 0xFFFF] = v; }
    fn write16(&mut self, a: u32, v: u16) { self.write8(a, v as u8); self.write8(a.wrapping_add(1), (v >> 8) as u8); }
    fn write32(&mut self, a: u32, v: u32) { self.write16(a, v as u16); self.write16(a.wrapping_add(2), (v >> 16) as u16); }
}
fn random(s: &mut u64) -> u32 { *s ^= *s << 13; *s ^= *s >> 7; *s ^= *s << 17; (*s >> 16) as u32 }

/// One instruction in a fresh processor whose registers hold what `s` gives.
fn step(word: u32, mode: u32, s: &mut u64) -> Cpu {
    let mut memory = Ram(vec![0; 0x10000]);
    let mut cpu = Cpu::new();
    cpu.set_cpsr(mode);
    for r in &mut cpu.r[..15] { *r = random(s); }
    cpu.pc = 0x100;
    memory.write32(0x100, word);
    cpu.step(&mut memory);
    cpu
}

#[test]
fn no_word_stops_the_core() {
    let mut s = 0x1234_5678_9abc_def1;
    for n in 0..400_000 {
        let word = random(&mut s);
        let mode = [0x10, 0x11, 0x12, 0x13, 0x17, 0x1B, 0x1F][n % 7] | (random(&mut s) & 0xF000_0000) | if n & 8 != 0 { 0x20 } else { 0 };
        step(word, mode, &mut s);
    }
}

#[test]
fn an_instruction_that_may_not_name_r15_does_not_change_the_other_registers() {
    // umull r15, r15, r1, r3: unpredictable; here the product goes nowhere
    let (mut s, mut same) = (7, 7);
    let cpu = step(0xE08F_F391, 0xD3, &mut s);
    let before: Vec<u32> = (0..15).map(|_| random(&mut same)).collect();
    assert_eq!(cpu.r[..15], before[..]);
    assert_eq!(cpu.pc, 0x104);
}

#[test]
fn a_double_word_store_from_r15_does_not_stop_the_core() {
    // strd r15, [r1]: there is no register after r15
    let mut s = 7;
    assert_eq!(step(0xE1C1_F0F0, 0xD3, &mut s).pc, 0x104);
}
