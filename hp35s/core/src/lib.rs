// SPDX-License-Identifier: GPL-2.0-or-later
//! HP 35s core: a 6502 (Sunplus SPLB31A) running the calculator's firmware image.

pub mod cpu;
pub mod display;
use cpu::{Bus, Cpu};

/// The program ROM: 256 KB. The first 16 KB is the fixed bank at 0xC000.
pub const ROM_SIZE: usize = 0x40000;

pub struct Machine {
    pub cpu: Cpu,
    pub bus: Mem,
}

/// The processor clock in cycles a second (to be calibrated against HP's calculator).
pub const CPU_HZ: u64 = 3_000_000;

pub struct Mem {
    pub rom: Vec<u8>,
    /// The external 32 KB (64 KB addressable) serial memory that holds programs and variables, with its pointer and
    /// the byte shifted in for the next read.
    pub store: Vec<u8>,
    pub store_ptr: u16,
    pub store_latch: u8,
    /// IRQ flags (register 0x01) and the next cycle of each tick source.
    pub irq_flags: u8,
    pub irq_enable: u8,
    pub next_tick: [u64; 2],
    /// Pressed keys by (column 0 to 10, row 0 to 4).
    pub keys: [[bool; 5]; 11],
    /// 0x0000 to 0x3FFF: registers, RAM, LCD RAM.
    pub ram: Vec<u8>,
    pub bank: usize,
    pub cur_pc: u16,
    pub rom_watch: Option<(usize, usize)>,
    pub rom_hits: Vec<(u64, u16)>,
    pub cycles: u64,
    pub log: Vec<String>,
    pub log_max: usize,
    pub reg_reads: [u64; 0x40],
    pub hook: Option<Box<dyn FnMut(bool, u16, u8, u64, u16) -> Option<u8>>>,
}

/// Periods of the two interrupt sources, in cycles (IRQ flag bits 2 and 5). Bit 2 is the time base the cursor blinks on:
/// HP's emulator toggles the cursor every 0.5 s (measured), so 2 Hz. Bit 5 (the key scan) at 128 Hz is a guess.
pub const TICK_PERIOD: [u64; 2] = [CPU_HZ / 2, CPU_HZ / 128];

impl Bus for Mem {
    fn read(&mut self, a: u16) -> u8 {
        match a {
            0x30 => {
                // the serial memory's data register: a read returns the byte shifted in earlier and starts the next
                let v = self.store_latch;
                if self.ram[0x34] & 0x40 == 0 { self.store_ptr = self.store_ptr.wrapping_add(1); self.store_latch = self.store[self.store_ptr as usize]; }
                v
            }
            0x35 => self.ram[0x35] & 0x7f,
            0x08 => {
                // port A reads the five key rows (low = pressed) of the columns driven low on ports B (bits 1 to 6) and D (bits 0 to 4)
                let (b, d) = (self.ram[0x0a], self.ram[0x09]);
                let mut v = 0xffu8;
                for c in 0..11 {
                    let low = if c < 6 { b >> (c + 1) & 1 == 0 } else { d >> (c - 6) & 1 == 0 };
                    if low { for r in 0..5 { if self.keys[c][r] { v &= !(1 << r); } } }
                }
                v
            }
            0x01 => self.irq_flags,
            0..=0x3fff => {
                let mut v = self.ram[a as usize];
                if let Some(h) = self.hook.as_mut() { if let Some(x) = h(false, a, 0, self.cycles, self.cur_pc) { v = x; } }
                if a < 0x40 { self.reg_reads[a as usize] += 1; }
                v
            }
            0x4000..=0xbfff => {
                let off = (self.ram[0] as usize & 7) * 0x8000 + (a as usize - 0x4000);
                if let Some((lo, hi)) = self.rom_watch { if off >= lo && off < hi && self.rom_hits.len() < 50 { self.rom_hits.push((self.cycles, a)); } }
                self.rom.get(off).copied().unwrap_or(0xff)
            }
            _ => self.rom[a as usize - 0xc000],
        }
    }
    fn write(&mut self, a: u16, v: u8) {
        match a {
            0x30 => { self.store_ptr = self.store_ptr.wrapping_add(1); self.store[self.store_ptr as usize] = v; self.ram[0x30] = v; return; }
            0x31 => { self.ram[0x31] = v; self.store_ptr = self.store_ptr & 0xff00 | v as u16; return; }
            0x32 => { self.ram[0x32] = v; self.store_ptr = self.store_ptr & 0xff | (v as u16) << 8; return; }
            0x01 => { self.irq_enable = v; self.irq_flags = 0; self.ram[1] = v; return; }
            _ => {}
        }
        if a < 0x4000 {
            if let Some(h) = self.hook.as_mut() { h(true, a, v, self.cycles, self.cur_pc); }
            self.ram[a as usize] = v;
        }
    }
}

impl Machine {
    pub fn new(rom: Vec<u8>) -> Machine {
        let mut m = Machine { cpu: Cpu::new(), bus: Mem { rom, store: vec![0; 0x10000], store_ptr: 0, store_latch: 0, irq_flags: 0, irq_enable: 0, next_tick: TICK_PERIOD, keys: [[false; 5]; 11], ram: vec![0; 0x4000], bank: 0, cur_pc: 0, rom_watch: None, rom_hits: vec![], cycles: 0, log: vec![], log_max: 0, reg_reads: [0; 0x40], hook: None } };
        m.cpu.reset(&mut m.bus);
        m
    }
    pub fn set_key(&mut self, col: usize, row: usize, down: bool) { self.bus.keys[col][row] = down; }
    pub fn step(&mut self) {
        self.bus.cur_pc = self.cpu.pc;
        let c = self.cpu.step(&mut self.bus); self.bus.cycles += c as u64;
        for (n, bit) in [(0usize, 0x04u8), (1, 0x20)] {
            while self.bus.cycles >= self.bus.next_tick[n] { self.bus.irq_flags |= bit; self.bus.next_tick[n] += TICK_PERIOD[n]; }
        }
        if self.bus.irq_flags & self.bus.irq_enable != 0 && !self.cpu.i { self.cpu.interrupt(&mut self.bus, 0xfffe, false); self.bus.cycles += 7; }
    }
}
