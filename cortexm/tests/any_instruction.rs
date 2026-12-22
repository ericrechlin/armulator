// SPDX-License-Identifier: GPL-2.0-or-later
//! Whatever halfwords the processor meets as an instruction, the core goes on (or stops with a fault it reports): a
//! program gone wrong and a damaged saved state run into data, and a core that panics takes the calculator's memory
//! with it.
use cortexm::{Bus, Cpu};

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

#[test]
fn no_word_stops_the_core() {
    let mut s = 0x1234_5678_9abc_def1;
    let mut memory = Ram(vec![0; 0x10000]);
    for _ in 0..400_000 {
        let mut cpu = Cpu::new();
        for r in &mut cpu.r[..15] { *r = random(&mut s); }
        cpu.pc = 0x100;
        memory.write32(0x100, random(&mut s));
        cpu.step(&mut memory);
    }
}

#[test]
fn the_last_interrupt_priorities_can_be_read_at_any_address() {
    // ldr r0, [r1] at the last bytes of the priority registers: the word reaches past them
    for address in 0xE000_E45C..=0xE000_E45Fu32 {
        let mut memory = Ram(vec![0; 0x10000]);
        let mut cpu = Cpu::new();
        cpu.pc = 0x100;
        cpu.r[1] = address;
        memory.write16(0x100, 0x6808);
        cpu.step(&mut memory);
    }
}
