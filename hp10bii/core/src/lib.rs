// SPDX-License-Identifier: GPL-2.0-or-later
//! HP 10bII+ emulator core: an ARM Cortex-M4 (the shared `cortexm` crate) with the peripherals of an Atmel SAM4L-class
//! microcontroller around it, written from the chip's published register layout.  The calculator's own firmware image
//! is not part of this repository: the tests and the host tool take the path of the user's copy.
pub mod bus;
pub mod display;
pub mod ffi;
pub mod keys;
pub mod memory;
pub use cortexm::Cpu;
use bus::Bus;
use cortexm::Bus as _;

pub struct Machine {
    pub cpu: Cpu,
    pub bus: Bus,
}

impl Default for Machine { fn default() -> Self { Machine::new() } }

impl Machine {
    pub fn new() -> Machine { Machine { cpu: Cpu::new(), bus: Bus::new() } }
    /// Put the firmware image in the flash above the boot loader and start it.  The image is the application only:
    /// it begins with its vector table, whose reset vector must point into itself.
    pub fn load_rom(&mut self, rom: &[u8]) -> Result<(), String> {
        let base = bus::APP_BASE as usize;
        if rom.len() < 1024 || base + rom.len() > bus::FLASH_SIZE { return Err("not a firmware image of this calculator (size)".into()); }
        let word = |i: usize| u32::from_le_bytes(rom[i..i + 4].try_into().unwrap());
        let (sp, reset) = (word(0), word(4));
        let inside = |a: u32| a as usize >= base && (a as usize) < base + rom.len();
        if sp >> 28 != 2 || reset & 1 == 0 || !inside(reset & !1) { return Err("not a firmware image of this calculator (vector table)".into()); }
        self.bus.flash[base..base + rom.len()].copy_from_slice(rom);
        self.cpu.reset_from(&mut self.bus, bus::APP_BASE);
        Ok(())
    }
    /// Emulated milliseconds since power-up (the processor runs at 4 MHz in this model).
    pub fn elapsed_ms(&self) -> u64 { (self.bus.cycles as f64 / (bus::CPU_HZ / 1000.0)) as u64 }
    /// Press or release the key at a column and row of the matrix (`keys::key` names them).
    pub fn set_key(&mut self, col: usize, row: usize, down: bool) { self.bus.gpio.keys[col][row] = down; self.bus.gpio.refresh(); }
    /// Press or release the ON key.
    pub fn set_on(&mut self, down: bool) { self.bus.gpio.on = down; self.bus.gpio.refresh(); }
    /// What the glass shows now.
    pub fn display(&self) -> display::Display { display::Display::read(&self.bus) }
    /// The display as text.
    pub fn text(&self) -> String { display::text(&self.bus) }
    /// Run `n` instructions, or the equivalent time while the processor sleeps.
    pub fn run(&mut self, n: u64) {
        for _ in 0..n {
            if self.cpu.sleeping && self.cpu.fault.is_none() && self.bus.irq_lines().iter().all(|&w| w == 0) {
                // asleep with nothing pending: let time pass until the timer's next event
                match self.bus.ast.next_event() { Some(c) => { self.bus.advance(c.min(u32::MAX as u64) as u32); self.cpu.cycles += c; } None => { self.bus.advance(10_000); } }
            }
            self.bus.pc = self.cpu.pc;
            let c = self.cpu.step(&mut self.bus);
            self.bus.advance(c);
            if self.cpu.fault.is_some() { break; }
        }
    }
    /// Run for `ms` milliseconds of emulated time.
    pub fn run_ms(&mut self, ms: u64) {
        let end = self.elapsed_ms() + ms;
        while self.elapsed_ms() < end && self.cpu.fault.is_none() { self.run(1000); }
    }
}
