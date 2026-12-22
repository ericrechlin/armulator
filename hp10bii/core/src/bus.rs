// SPDX-License-Identifier: GPL-2.0-or-later
//! The memory map and the peripherals.
use std::collections::BTreeMap;

pub const FLASH_SIZE: usize = 512 * 1024;
/// Where the application starts in the flash; the boot loader below it is not part of the image.
pub const APP_BASE: u32 = 0x4000;
pub const RAM_SIZE: usize = 64 * 1024;

pub struct Bus {
    pub flash: Vec<u8>,
    pub ram: Vec<u8>,
    pub cycles: u64,
    /// Exploration: every peripheral register touched, with the number of reads and writes and the last value written.
    pub touched: BTreeMap<u32, (u64, u64, u32)>,
    pub regs: BTreeMap<u32, u32>,
    pub log_io: bool,
    /// Exploration: report writes to RAM words in this range, with the program counter (set by the machine).
    pub watch: Option<(u32, u32)>,
    pub pc: u32,
    pub io_log: Vec<String>,
    pub io_log_max: usize,
    pub io_log_from: u64,
    pub ast: Ast,
    pub gpio: Gpio,
    pub adc: Adc,
}

/// The SAM4L's asynchronous timer: a counter on the 32 kHz clock that the firmware uses for its time base and wake-ups.
#[derive(Default)]
pub struct Ast { pub cr: u32, pub cv: u32, pub sr: u32, pub imr: u32, pub wer: u32, pub ar0: u32, pub ar1: u32, pub pir0: u32, pub pir1: u32, pub clock: u32, acc: f64 }


/// Keyboard matrix: eight columns the firmware drives low one at a time, five rows it reads with pull-ups.
/// Pins are named like the firmware names them: port number (0 = A, 1 = B, 2 = C) and bit.
pub const COLUMN_PINS: [(usize, u32); 8] = [(2, 0), (2, 1), (2, 2), (1, 2), (1, 3), (1, 4), (1, 5), (2, 7)];
pub const ROW_PINS: [(usize, u32); 5] = [(0, 7), (2, 3), (2, 4), (2, 5), (2, 6)];
/// The ON key is wired straight to a pin of its own (pulled low when pressed).
pub const ON_PIN: (usize, u32) = (1, 1);

/// The three GPIO ports (SAM4L: 0x200 bytes each from 0x400E1000), with the keys pressed on them.
pub struct Gpio {
    pub reg: [[u32; 0x80]; 3],
    pub keys: [[bool; 5]; 8],
    pub on: bool,
    pub level: [u32; 3],
}

impl Gpio {
    fn new() -> Gpio { let mut g = Gpio { reg: [[0; 0x80]; 3], keys: [[false; 5]; 8], on: false, level: [!0; 3] }; g.level = g.levels(); g }
    fn r(&self, p: usize, off: u32) -> u32 { self.reg[p][(off / 4) as usize] }
    /// What each pin reads: the driven value for an output, else a pulled-up line that a pressed key pulls down.
    fn levels(&self) -> [u32; 3] {
        let mut out = [0u32; 3];
        for p in 0..3 {
            let oder = self.r(p, 0x40); let ovr = self.r(p, 0x50);
            out[p] = (oder & ovr) | !oder;
        }
        let col_low = |c: usize| { let (p, b) = COLUMN_PINS[c]; self.r(p, 0x40) >> b & 1 != 0 && self.r(p, 0x50) >> b & 1 == 0 };
        for c in 0..8 { for r in 0..5 { if self.keys[c][r] && col_low(c) { let (p, b) = ROW_PINS[r]; out[p] &= !(1 << b); } } }
        if self.on { out[ON_PIN.0] &= !(1 << ON_PIN.1); }
        out
    }
    pub fn read(&self, a: u32) -> u32 {
        let p = ((a - 0x400E_1000) / 0x200) as usize; let off = (a - 0x400E_1000) % 0x200;
        if p >= 3 { return 0; }
        match off & !3 { 0x60 => self.levels()[p], o => self.r(p, o & !0xF) }
    }
    pub fn write(&mut self, a: u32, v: u32) {
        let p = ((a - 0x400E_1000) / 0x200) as usize; let off = (a - 0x400E_1000) % 0x200 & !3;
        if p >= 3 { return; }
        let base = (off & !0xF) as usize / 4; let old = self.reg[p][base];
        self.reg[p][base] = match off & 0xC { 0 => v, 4 => old | v, 8 => old & !v, _ => old ^ v };
        if base == 0x34 { /* IFR: write-1-to-clear lives at +8 */ }
        self.refresh();
    }
    /// Look for a change of any pin that the firmware wants to hear about and raise its flag.
    pub fn refresh(&mut self) {
        let now = self.levels();
        for p in 0..3 {
            let changed = now[p] ^ self.level[p];
            if changed != 0 {
                let ier = self.r(p, 0x90); let m0 = self.r(p, 0xA0); let m1 = self.r(p, 0xB0);
                for b in 0..32 {
                    if changed >> b & 1 == 0 || ier >> b & 1 == 0 { continue; }
                    let rising = now[p] >> b & 1 != 0;
                    let mode = (m1 >> b & 1) << 1 | (m0 >> b & 1);
                    if mode == 0 || (mode == 1 && rising) || (mode == 2 && !rising) { self.reg[p][0xD0 / 4] |= 1 << b; }
                }
            }
        }
        self.level = now;
    }
    pub fn irq_lines(&self) -> [u32; 3] {
        let mut l = [0u32; 3];
        for p in 0..3 {
            let pend = self.r(p, 0xD0) & self.r(p, 0x90);
            for g in 0..4 { if pend >> (g * 8) & 0xFF != 0 { let irq = 25 + p * 4 + g; l[irq / 32] |= 1 << (irq % 32); } }
        }
        l
    }
}


/// The SAM4L's ADC interface: the firmware starts a conversion of the battery voltage on every key-scan round.
#[derive(Default)]
pub struct Adc { pub cr: u32, pub sr: u32, pub imr: u32, pub lcv: u32 }
impl Adc {
    fn read(&self, off: u32) -> u32 {
        match off { 0x08 => self.sr | if self.cr & 0x100 != 0 { 1 << 24 } else { 0 }, 0x2C => self.lcv, 0x38 => self.imr, 0x04 => 0, _ => 0 }
    }
    fn write(&mut self, off: u32, v: u32) {
        match off {
            0x00 => { if v & 0x100 != 0 { self.cr |= 0x100; } if v & 0x200 != 0 { self.cr &= !0x100; } if v & 8 != 0 && self.cr & 0x100 != 0 { self.sr |= 1; } }
            0x0C => self.sr &= !v, 0x30 => self.imr |= v, 0x34 => self.imr &= !v,
            _ => {}
        }
    }
}

/// CPU clock the model assumes (the firmware's own constant for it is 4 MHz).
pub const CPU_HZ: f64 = 4_000_000.0;
const AST_SR_ALARM0: u32 = 1 << 8;
const AST_SR_PER0: u32 = 1 << 16;

impl Ast {
    fn period(&self) -> f64 { CPU_HZ / 32768.0 * (1u64 << ((self.cr >> 16 & 31) + 1)) as f64 }
    fn enabled(&self) -> bool { self.cr & 1 != 0 }
    pub fn advance(&mut self, cycles: u32) {
        if !self.enabled() { return; }
        self.acc += cycles as f64;
        let p = self.period();
        while self.acc >= p {
            self.acc -= p;
            self.cv = self.cv.wrapping_add(1);
            if self.cv == self.ar0 { self.sr |= AST_SR_ALARM0; if self.cr & 0x100 != 0 { self.cv = 0; } }
            let pe = 1u32 << (((self.pir0 & 31) + 1).min(31));
            if self.cv & (pe - 1) == 0 && self.pir0 != 0 { self.sr |= AST_SR_PER0; }
        }
    }
    /// Cycles until the next event that can raise an interrupt, if the timer will ever raise one.
    pub fn next_event(&self) -> Option<u64> {
        if !self.enabled() || self.imr & AST_SR_ALARM0 == 0 { return None; }
        let ticks = self.ar0.wrapping_sub(self.cv).max(1) as f64;
        Some(((ticks * self.period()) - self.acc).max(1.0) as u64)
    }
    fn read(&self, off: u32) -> u32 {
        match off {
            0x00 => self.cr, 0x04 => self.cv, 0x08 => self.sr | 1 << 25 | 1 << 29, 0x18 => self.imr, 0x1C => self.wer,
            0x20 => self.ar0, 0x24 => self.ar1, 0x30 => self.pir0, 0x34 => self.pir1, 0x40 => self.clock, _ => 0,
        }
    }
    fn write(&mut self, off: u32, v: u32) {
        match off {
            0x00 => { if v & 0x2 != 0 { self.cv = 0; self.acc = 0.0; } self.cr = v & !0x2; }
            0x04 => self.cv = v, 0x0C => self.sr &= !v, 0x10 => self.imr |= v, 0x14 => self.imr &= !v,
            0x1C => self.wer = v, 0x20 => self.ar0 = v, 0x24 => self.ar1 = v, 0x30 => self.pir0 = v, 0x34 => self.pir1 = v, 0x40 => self.clock = v,
            _ => {}
        }
    }
}

impl Bus {
    pub fn new() -> Bus {
        let mut flash = vec![0xFF; FLASH_SIZE];
        // What the boot loader in the first 16 KB leaves for the application to read: its own vector table starts with
        // the stack pointer.  (The firmware waits for a bit of the word at address 0 to clear after it stops the
        // watchdog, a read of what it believes is a register.)
        flash[..4].copy_from_slice(&0x2000_8000u32.to_le_bytes());
        Bus { flash, ram: vec![0; RAM_SIZE], cycles: 0, touched: BTreeMap::new(), regs: BTreeMap::new(), log_io: false, watch: None, pc: 0, io_log: Vec::new(), io_log_max: 0, io_log_from: 0, ast: Ast::default(), gpio: Gpio::new(), adc: Adc { lcv: 0xC00, ..Adc::default() } }
    }
    pub fn advance(&mut self, cycles: u32) { self.cycles += cycles as u64; self.ast.advance(cycles); }
    /// The system control interface's clock status (PCLKSR): a crystal oscillator is ready (bit 0) and the phase-locked loop is
    /// locked (bit 6) once the firmware has enabled it. (The USB test starts oscillator 0 and the loop and waits for each; on
    /// the unit that takes a few milliseconds.)
    fn scif_status(&self) -> u32 {
        let on = |a: u32| self.regs.get(&a).copied().unwrap_or(0) & 1;
        on(0x400E_0820) | on(0x400E_0824) << 6
    }
    /// The USB controller's status (USBSTA): its clock is usable (bit 14) whenever the firmware has not frozen it (USBCON bit 14).
    /// No cable is ever plugged in: VBUS (bit 9) and the other events stay clear.
    fn usbc_status(&self) -> u32 {
        let con = self.regs.get(&0x400A_5800).copied().unwrap_or(0);
        if con & 1 << 14 == 0 { 1 << 14 } else { 0 }
    }
    fn io_read(&mut self, a: u32) -> u32 {
        let v = self.io_read_value(a);
        if self.cycles >= self.io_log_from && self.io_log.len() < self.io_log_max { self.io_log.push(format!("{:8} R {:08x} = {:08x}   pc {:08x}", self.cycles, a, v, self.pc)); }
        v
    }
    fn io_read_value(&mut self, a: u32) -> u32 {
        let e = self.touched.entry(a & !3).or_insert((0, 0, 0)); e.0 += 1;
        let v = match a & !3 {
            0x400A_0008 => 1, // flash controller status: ready
            0x400F_0C08 => 0x3, // watchdog status: clear done
            0x400F_0414 => 0x7FF, // backup system clocks: 32 kHz oscillator ready
            0x400E_0814 => self.scif_status(),
            0x400A_5804 => self.usbc_status(),
            0x400F_0800..=0x400F_08FF => self.ast.read(a & 0xFF),
            0x400E_1000..=0x400E_15FF => self.gpio.read(a),
            0x4008_000C => 0x10, // LCD controller status
            0x4003_8000..=0x4003_8FFF => self.adc.read(a & 0xFC),
            _ => self.regs.get(&(a & !3)).copied().unwrap_or(0),
        };
        v
    }
    fn io_write(&mut self, a: u32, v: u32) {
        if self.cycles >= self.io_log_from && self.io_log.len() < self.io_log_max { self.io_log.push(format!("{:8} W {:08x} = {:08x}   pc {:08x}", self.cycles, a, v, self.pc)); }
        let e = self.touched.entry(a & !3).or_insert((0, 0, 0)); e.1 += 1; e.2 = v;
        self.regs.insert(a & !3, v);
        if (0x400F_0800..=0x400F_08FF).contains(&a) { self.ast.write(a & 0xFC, v); }
        if (0x400E_1000..=0x400E_15FF).contains(&a) { self.gpio.write(a & !3, v); }
        if (0x4003_8000..=0x4003_8FFF).contains(&a) { self.adc.write(a & 0xFC, v); }
    }
}

impl cortexm::Bus for Bus {
    fn irq_lines(&mut self) -> [u32; 3] { let mut l = self.gpio.irq_lines(); if self.ast.sr & self.ast.imr & AST_SR_ALARM0 != 0 { l[1] |= 1 << 7; } if self.adc.sr & self.adc.imr != 0 { l[2] |= 1 << 5; } l }
    fn read8(&mut self, a: u32) -> u8 { (self.read32(a & !3) >> (a & 3) * 8) as u8 }
    fn read16(&mut self, a: u32) -> u16 { (self.read32(a & !3) >> (a & 2) * 8) as u16 }
    fn read32(&mut self, a: u32) -> u32 {
        match a >> 28 {
            0 => { let i = a as usize & !3; if i + 4 <= FLASH_SIZE { u32::from_le_bytes(self.flash[i..i + 4].try_into().unwrap()) } else { 0 } }
            2 => { let i = (a as usize & 0x0FFF_FFFF) & !3; if i + 4 <= RAM_SIZE { u32::from_le_bytes(self.ram[i..i + 4].try_into().unwrap()) } else { 0 } }
            4 => self.io_read(a),
            _ => 0,
        }
    }
    fn write8(&mut self, a: u32, v: u8) { let s = (a & 3) * 8; let w = self.read32(a & !3); self.write32(a & !3, w & !(0xFF << s) | (v as u32) << s); }
    fn write16(&mut self, a: u32, v: u16) { let s = (a & 2) * 8; let w = self.read32(a & !3); self.write32(a & !3, w & !(0xFFFF << s) | (v as u32) << s); }
    fn write32(&mut self, a: u32, v: u32) {
        match a >> 28 {
            2 => {
                let i = (a as usize & 0x0FFF_FFFF) & !3;
                if let Some((lo, hi)) = self.watch { if a >= lo && a < hi { eprintln!("write {a:08x} = {v:08x} at pc {:08x}", self.pc); } }
                if i + 4 <= RAM_SIZE { self.ram[i..i + 4].copy_from_slice(&v.to_le_bytes()); }
            }
            4 => self.io_write(a, v),
            _ => {}
        }
    }
}

use cortexm::{In, Out};

impl Bus {
    /// Everything that is not the firmware image: the state a snapshot keeps.
    pub fn save(&self, o: &mut Out) {
        o.bytes(&self.ram);
        o.u32(self.regs.len() as u32);
        for (&a, &v) in &self.regs { o.u32(a); o.u32(v); }
        o.u64(self.cycles); o.u32(self.pc);
        for p in 0..3 { for &w in &self.gpio.reg[p] { o.u32(w); } o.u32(self.gpio.level[p]); }
        for c in 0..8 { for r in 0..5 { o.bool(self.gpio.keys[c][r]); } }
        o.bool(self.gpio.on);
        let a = &self.ast;
        for v in [a.cr, a.cv, a.sr, a.imr, a.wer, a.ar0, a.ar1, a.pir0, a.pir1, a.clock] { o.u32(v); }
        o.u64(a.acc.to_bits());
        for v in [self.adc.cr, self.adc.sr, self.adc.imr, self.adc.lcv] { o.u32(v); }
    }
    pub fn load(&mut self, i: &mut In) -> Option<()> {
        let ram = i.bytes()?; if ram.len() != self.ram.len() { return None; }
        self.ram.copy_from_slice(ram);
        let n = i.u32()? as usize; if n > 100_000 { return None; }
        self.regs.clear();
        for _ in 0..n { let (a, v) = (i.u32()?, i.u32()?); self.regs.insert(a, v); }
        self.cycles = i.u64()?; self.pc = i.u32()?;
        for p in 0..3 { for w in self.gpio.reg[p].iter_mut() { *w = i.u32()?; } self.gpio.level[p] = i.u32()?; }
        for c in 0..8 { for r in 0..5 { self.gpio.keys[c][r] = i.bool()?; } }
        self.gpio.on = i.bool()?;
        let a = &mut self.ast;
        for v in [&mut a.cr, &mut a.cv, &mut a.sr, &mut a.imr, &mut a.wer, &mut a.ar0, &mut a.ar1, &mut a.pir0, &mut a.pir1, &mut a.clock] { *v = i.u32()?; }
        a.acc = f64::from_bits(i.u64()?);
        // The fraction of a timer period that has passed: never negative or not a number, and a whole period or more
        // only in a damaged file, where the timer would count it down one period at a time (for ever, if it is infinite).
        if !(a.acc >= 0.0 && a.acc.is_finite()) { return None; }
        if a.acc >= a.period() { a.acc %= a.period(); }
        for v in [&mut self.adc.cr, &mut self.adc.sr, &mut self.adc.imr, &mut self.adc.lcv] { *v = i.u32()?; }
        self.touched.clear();
        Some(())
    }
}
