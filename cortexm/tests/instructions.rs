// SPDX-License-Identifier: GPL-2.0-or-later
//! A few Thumb and Thumb-2 instructions on a bare machine: a flat memory and no devices.
use cortexm::{Bus, Cpu};

struct Flat(Vec<u8>);
impl Bus for Flat {
    fn read8(&mut self, a: u32) -> u8 { self.0.get(a as usize).copied().unwrap_or(0) }
    fn read16(&mut self, a: u32) -> u16 { self.read8(a) as u16 | (self.read8(a + 1) as u16) << 8 }
    fn read32(&mut self, a: u32) -> u32 { self.read16(a) as u32 | (self.read16(a + 2) as u32) << 16 }
    fn write8(&mut self, a: u32, v: u8) { if let Some(b) = self.0.get_mut(a as usize) { *b = v; } }
    fn write16(&mut self, a: u32, v: u16) { self.write8(a, v as u8); self.write8(a + 1, (v >> 8) as u8); }
    fn write32(&mut self, a: u32, v: u32) { self.write16(a, v as u16); self.write16(a + 2, (v >> 16) as u16); }
}

/// Run halfwords placed at 0x100 (the vector table is at 0) for a number of steps.
fn run(code: &[u16], steps: usize) -> Cpu {
    let mut mem = Flat(vec![0; 0x1000]);
    mem.write32(0, 0x800);
    mem.write32(4, 0x101);
    for (i, &h) in code.iter().enumerate() { mem.write16(0x100 + 2 * i as u32, h); }
    let mut cpu = Cpu::new();
    cpu.reset_from(&mut mem, 0);
    for _ in 0..steps { cpu.step(&mut mem); }
    assert!(cpu.fault.is_none(), "{:?}", cpu.fault);
    cpu
}

#[test]
fn reset_takes_the_stack_and_the_entry_from_the_table() {
    let cpu = run(&[], 0);
    assert_eq!(cpu.r[13], 0x800);
    assert_eq!(cpu.pc, 0x100);
}

#[test]
fn moves_adds_and_sets_flags() {
    // movs r0,#200 ; movs r1,#100 ; adds r2,r0,r1 ; subs r3,r1,r0
    let cpu = run(&[0x20C8, 0x2164, 0x1842, 0x1A0B], 4);
    assert_eq!(cpu.r[2], 300);
    assert_eq!(cpu.r[3], (100u32).wrapping_sub(200));
    assert!(cpu.n && !cpu.z && !cpu.c);
}

#[test]
fn thumb2_wide_moves_and_division() {
    // movw r0,#0x1234 ; movt r0,#0x5678 ; movs r1,#10 ; udiv r2,r0,r1
    let cpu = run(&[0xF241, 0x2034, 0xF2C5, 0x6078, 0x210A, 0xFBB0, 0xF2F1], 4);
    assert_eq!(cpu.r[0], 0x5678_1234);
    assert_eq!(cpu.r[2], 0x5678_1234 / 10);
}

#[test]
fn a_loop_counts_down() {
    // movs r0,#5 ; movs r1,#0 ; adds r1,r1,#2 ; subs r0,r0,#1 ; bne back to the adds
    let cpu = run(&[0x2005, 0x2100, 0x3102, 0x3801, 0xD1FC], 2 + 3 * 5);
    assert_eq!(cpu.r[1], 10);
    assert_eq!(cpu.r[0], 0);
}

#[test]
fn stores_and_loads_through_memory() {
    // movs r0,#0x80 ; lsls r0,r0,#4 (0x800) ; movs r1,#0x5a ; str r1,[r0,#4] ; ldr r2,[r0,#4]
    let cpu = run(&[0x2080, 0x0100, 0x215A, 0x6041, 0x6842], 5);
    assert_eq!(cpu.r[2], 0x5A);
}
