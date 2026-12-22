// SPDX-License-Identifier: GPL-2.0-or-later
//! HP 35s core: a 6502 (Sunplus SPLB31A) running the calculator's firmware image.
//!
//! With the `hp33s` feature it is the HP 33s, which is the same machine around another firmware: the same chip, clock,
//! memory map and glass. What differs is here and in display.rs and memory.rs: two more key columns, C wired to every
//! column, a processor that really stops while the calculator is off, and the firmware's own font and data layout.

pub mod cpu;
pub mod display;
pub mod ffi;
pub mod memory;
#[cfg(feature = "hp33s")]
pub mod memory33s;
use cpu::{Bus, Cpu};

/// The program ROM: 256 KB. The first 16 KB is the fixed bank at 0xC000.
pub const ROM_SIZE: usize = 0x40000;

/// Key matrix columns the firmware scans: ports B bits 1 to 6 and D bits 0 to 4, and on the 33s port B bits 0 and 7.
pub const COLUMNS: usize = if cfg!(feature = "hp33s") { 13 } else { 11 };

/// The start-up text that tells the model's firmware.
const MARKER: &[u8; 6] = if cfg!(feature = "hp33s") { b"33S-OK" } else { b"35S-OK" };

pub struct Machine {
    pub cpu: Cpu,
    pub bus: Mem,
}

/// The processor clock in cycles a second, as this core counts them (standard 6502 cycles). Calibrated against a real
/// 35s: the Calculator Performance Index program (34 operations a loop, thimet.de/CalcCollection/CalcPerformance.html)
/// takes a real 35s 35.9 s for ten loops (tests/benchmark.rs types it in) and the Savage benchmark 629 s (tests/savage.rs;
/// the core is 12 % slow on that one, the two real figures do not fit one clock closer). The clock and the key-scan
/// interrupt below are fitted together, because the interrupt (about 1800 cycles a tick) takes a share of the processor
/// that grows with its rate: 6.0 MHz with 256 ticks a second. The core ran at 16 MHz before, a figure from HP's own
/// emulator, which runs the processor about 2.6 times too fast. The firmware's waits (key scan, auto-repeat, cursor,
/// switch-off) count the two ticks below, which are fixed in real time and so do not move with this.
#[cfg(not(feature = "hp33s"))]
pub const CPU_HZ: u64 = 5_950_000;
/// The 33s's, fitted the same way to the figure for a real one on the same page: 30 loops of that program in 23 s
/// (hp33s/tests/benchmark.rs; the method gives 35.83 s for the 35s's 35.9). The ticks below stay fixed in real time.
#[cfg(feature = "hp33s")]
pub const CPU_HZ: u64 = 17_700_000;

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
    /// Pressed keys by (column, row 0 to 4).
    pub keys: [[bool; 5]; COLUMNS],
    /// The processor is stopped until ON is pressed (the 33s's OFF).
    #[cfg(feature = "hp33s")]
    pub halted: bool,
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
    /// The last non-zero value written to port 0x18 (the firmware writes 0 and then its copy $0F49 each pass).
    pub port18: u8,
    /// What the battery check reads (bit 5 of register 0x39): good unless a test says otherwise.
    pub battery_ok: bool,
    pub hook: Option<Box<dyn FnMut(bool, u16, u8, u64, u16) -> Option<u8>>>,
}

/// Periods of the two interrupt sources, in cycles (IRQ flag bits 2 and 5). Bit 2 is the time base the cursor blinks
/// on and the ten minutes to the automatic switch-off are counted in: HP's emulator toggles the cursor every 0.5 s
/// (measured), so 2 Hz. Bit 5 is the firmware's key scan and the clock of its short waits (key debounce, the delay
/// before and between the repeats of a held key). Its rate is a fit: 128 Hz made a key held under 30 ms invisible and a
/// held backspace start after 0.67 s and delete four digits a second; 1024 Hz (fitted to HP's emulator) started the repeat
/// after 0.12 s and deleted thirteen a second, much sooner and faster than a real 35s (reported by Eric). At 256 Hz a 10 ms
/// tap is seen, a digit shows within 35 ms, a held backspace deletes one at once, repeats after about 0.5 s and then
/// six or seven a second, and the interrupt costs 6 % of the processor (25 % at 1024 Hz, which no firmware would spend).
pub const TICK_PERIOD: [u64; 2] = [CPU_HZ / 2, CPU_HZ / 256];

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
                for c in 0..COLUMNS {
                    let low = match c { 0..=5 => b >> (c + 1) & 1 == 0, 6..=10 => d >> (c - 6) & 1 == 0, 11 => b & 1 == 0, _ => b & 0x80 == 0 };
                    if low { for r in 0..5 { if self.keys[c][r] { v &= !(1 << r); } } }
                }
                v
            }
            0x18 => (self.ram[0x18] & 0xfe) | self.keys.iter().any(|c| c[0]) as u8,
            // the battery check: the firmware writes 0x8D / 0x8B and reads bit 5; 0 makes it count down to a low-battery
            // event, so report a good battery
            0x39 => if self.battery_ok { self.ram[0x39] | 0x20 } else { self.ram[0x39] & !0x20 },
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
            0x18 => { if v != 0 { self.port18 = v; } self.ram[0x18] = v; return; }
            // The interrupt service routine acknowledges the source it handled by writing its bit to register 2 and
            // writes the enable mask (0x24) back to register 1 when it is done. A flag that came while it ran must stay.
            0x01 => { self.irq_enable = v; self.ram[1] = v; return; }
            0x02 => { self.irq_flags &= !v; self.ram[2] = v; return; }
            // Register 4 written 7 stops the processor. In its idle loop any key or tick starts it again (running on is
            // the same, only busier). Before switching off the firmware leaves register 8, the rows that wake it, at ON's
            // alone, and on waking turns the glass on only if ON is down: so here it has to stop.
            #[cfg(feature = "hp33s")]
            0x04 => { self.ram[4] = v; if v == 7 && self.ram[8] == 1 { self.halted = true; } return; }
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
        let mut m = Machine { cpu: Cpu::new(), bus: Mem { rom, store: vec![0; 0x10000], store_ptr: 0, store_latch: 0, irq_flags: 0, irq_enable: 0, next_tick: TICK_PERIOD, keys: [[false; 5]; COLUMNS], #[cfg(feature = "hp33s")] halted: false, ram: vec![0; 0x4000], bank: 0, cur_pc: 0, rom_watch: None, rom_hits: vec![], cycles: 0, log: vec![], log_max: 0, reg_reads: [0; 0x40], port18: 3, battery_ok: true, hook: None } };
        m.cpu.reset(&mut m.bus);
        m
    }
    pub fn set_key(&mut self, col: usize, row: usize, down: bool) { self.bus.keys[col][row] = down; }
    pub fn step(&mut self) {
        #[cfg(feature = "hp33s")]
        if self.bus.halted {
            if self.bus.keys.iter().any(|c| c[0]) { self.bus.halted = false; } else { self.bus.cycles += 16; return; }
        }
        self.bus.cur_pc = self.cpu.pc;
        let c = self.cpu.step(&mut self.bus); self.bus.cycles += c as u64;
        for (n, bit) in [(0usize, 0x04u8), (1, 0x20)] {
            // However many ticks were missed (the 33s's clock runs on while its processor is stopped), they are one
            // flag: go straight to the first tick after now instead of counting them one by one.
            let next = self.bus.next_tick[n];
            if self.bus.cycles >= next {
                self.bus.irq_flags |= bit;
                self.bus.next_tick[n] = next + ((self.bus.cycles - next) / TICK_PERIOD[n] + 1) * TICK_PERIOD[n];
            }
        }
        if self.bus.irq_flags & self.bus.irq_enable != 0 && !self.cpu.i { self.cpu.interrupt(&mut self.bus, 0xfffe, false); self.bus.cycles += 7; }
    }
}

/// Why a firmware image is refused.
#[derive(Debug, PartialEq)]
pub enum RomError { Size, NotThe35s }

/// The image as the page gets it: the 256 KB program ROM, or the 0x43FC0 bytes of the simulator's memory file (a zeroed
/// address space first); both are accepted. It must be the model's firmware (it carries its own start-up text).
pub fn rom_from_image(image: &[u8]) -> Result<Vec<u8>, RomError> {
    let rom = match image.len() {
        ROM_SIZE => image,
        n if n == ROM_SIZE + 0x3fc0 => &image[0x3fc0..],
        _ => return Err(RomError::Size),
    };
    if !rom.windows(6).any(|w| w == MARKER) || rom[0x3ffc..0x3ffe] != [0x00, 0xc8] {
        return Err(RomError::NotThe35s);
    }
    Ok(rom.to_vec())
}

fn fnv(data: &[u8]) -> u64 { data.iter().fold(0xcbf29ce484222325u64, |h, &b| (h ^ b as u64).wrapping_mul(0x100000001b3)) }

/// More cycles than a snapshot can hold: 2^62, which is thousands of years of this clock.
const MAX_CYCLES: u64 = 1 << 62;

const SNAP_MAGIC: &[u8; 8] = if cfg!(feature = "hp33s") { b"H33SSAV1" } else { b"H35SSAV1" };

impl Machine {
    /// A snapshot: processor, RAM (with the LCD RAM), the serial memory and the peripherals' state. It names the firmware
    /// image it was made with.
    pub fn save(&self) -> Vec<u8> {
        let (c, b) = (&self.cpu, &self.bus);
        let mut o = Vec::with_capacity(0x14100);
        o.extend_from_slice(SNAP_MAGIC);
        o.extend_from_slice(&fnv(&b.rom).to_le_bytes());
        o.extend_from_slice(&[c.a, c.x, c.y, c.sp, c.c as u8, c.z as u8, c.i as u8, c.d as u8, c.v as u8, c.n as u8]);
        o.extend_from_slice(&c.pc.to_le_bytes());
        o.extend_from_slice(&c.cycles.to_le_bytes());
        o.extend_from_slice(&b.cycles.to_le_bytes());
        o.extend_from_slice(&b.next_tick[0].to_le_bytes());
        o.extend_from_slice(&b.next_tick[1].to_le_bytes());
        o.extend_from_slice(&[b.irq_flags, b.irq_enable, b.store_latch, b.bank as u8, b.port18]);
        o.extend_from_slice(&b.store_ptr.to_le_bytes());
        for col in &b.keys { for &k in col { o.push(k as u8); } }
        o.extend_from_slice(&b.ram);
        o.extend_from_slice(&b.store);
        #[cfg(feature = "hp33s")]
        o.push(b.halted as u8);
        o
    }
    /// Put a snapshot back: false (and the machine untouched) unless it is one of this firmware's.
    pub fn load(&mut self, s: &[u8]) -> bool {
        let head = 8 + 8 + 10 + 2 + 8 * 4 + 5 + 2 + 5 * COLUMNS;
        let tail = cfg!(feature = "hp33s") as usize;
        if s.len() != head + 0x4000 + 0x10000 + tail || &s[..8] != SNAP_MAGIC || s[8..16] != fnv(&self.bus.rom).to_le_bytes() { return false; }
        let u64_at = |i: usize| u64::from_le_bytes(s[i..i + 8].try_into().unwrap());
        // A cycle count no calculator reaches (thousands of years) is a damaged file, and would overflow the clock.
        if u64_at(28) >= MAX_CYCLES || u64_at(36) >= MAX_CYCLES { return false; }
        let mut i = 16;
        let f = &s[i..i + 10]; i += 10;
        let (c, b) = (&mut self.cpu, &mut self.bus);
        c.a = f[0]; c.x = f[1]; c.y = f[2]; c.sp = f[3];
        c.c = f[4] != 0; c.z = f[5] != 0; c.i = f[6] != 0; c.d = f[7] != 0; c.v = f[8] != 0; c.n = f[9] != 0;
        c.pc = u16::from_le_bytes([s[i], s[i + 1]]); i += 2;
        c.cycles = u64_at(i); i += 8;
        b.cycles = u64_at(i); i += 8;
        // a tick is never further away than its period: one that is would leave the calculator without its key scan
        b.next_tick = [u64_at(i).min(b.cycles + TICK_PERIOD[0]), u64_at(i + 8).min(b.cycles + TICK_PERIOD[1])]; i += 16;
        b.irq_flags = s[i]; b.irq_enable = s[i + 1]; b.store_latch = s[i + 2]; b.bank = s[i + 3] as usize; b.port18 = s[i + 4]; i += 5;
        b.store_ptr = u16::from_le_bytes([s[i], s[i + 1]]); i += 2;
        for col in 0..COLUMNS { for row in 0..5 { b.keys[col][row] = s[i] != 0; i += 1; } }
        b.ram.copy_from_slice(&s[i..i + 0x4000]); i += 0x4000;
        b.store.copy_from_slice(&s[i..i + 0x10000]);
        #[cfg(feature = "hp33s")]
        { b.halted = s[i + 0x10000] != 0; }
        c.fault = None;
        true
    }
    /// Run `n` processor cycles of emulated time.
    pub fn run(&mut self, n: u64) {
        let end = self.bus.cycles + n;
        while self.bus.cycles < end && self.cpu.fault.is_none() { self.step(); }
    }
    /// The C key (the ON key), which the firmware reads on every column's row 0.
    pub fn set_on(&mut self, down: bool) {
        // the 35s's firmware is content with C in one column; the 33s has it wired to all
        let columns = if cfg!(feature = "hp33s") { COLUMNS } else { 1 };
        for c in &mut self.bus.keys[..columns] { c[0] = down; }
    }
    /// Emulated milliseconds since power-up.
    pub fn elapsed_ms(&self) -> u64 { self.bus.cycles * 1000 / CPU_HZ }
}
