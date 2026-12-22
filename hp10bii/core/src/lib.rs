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

const STATE_MAGIC: &[u8] = b"10S1";
/// The checksums (`image_sum`) of the two versions of the firmware with RPN that the page came with: EDED at first, now
/// A7A7. A7A7 is EDED plus a USB transfer in one menu: what the calculator keeps lies where it lay, and the new part
/// starts its own memory by itself. So a calculator saved with EDED goes on with A7A7.
const EDED: u64 = 0x8ac2_452f_761c_f607;
const A7A7: u64 = 0x0701_b49b_13d7_f92b;
/// Where EDED has instructions that A7A7 has other ones over: a calculator stopped before one of these cannot go on.
const EDED_ONLY: [u32; 3] = [0x517c, 0x5180, 0x5184];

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
    pub fn set_on(&mut self, down: bool) {
        self.bus.gpio.on = down;
        self.bus.gpio.refresh();
        // the ON pin is a wake-up source: it ends a wait for interrupt even where nothing is enabled to be taken
        if down { self.cpu.sleeping = false; }
    }
    /// What the glass shows now.
    pub fn display(&self) -> display::Display { display::Display::read(&self.bus) }
    /// The display as text.
    pub fn text(&self) -> String { display::text(&self.bus) }
    /// A snapshot of the calculator: the processor, the RAM and the peripherals (not the firmware image, which the page
    /// loads first).  The calculator keeps its contents (numbers, registers, mode, whether it is off) across a restore.
    pub fn save(&self) -> Vec<u8> {
        let mut o = cortexm::Out(Vec::new());
        o.0.extend(STATE_MAGIC);
        o.u64(self.image_sum());
        self.cpu.save(&mut o);
        self.bus.save(&mut o);
        o.0
    }
    /// Put a snapshot back: false (and the machine untouched) when it is not one of this model's, or was taken with
    /// another firmware image (but see `EDED`).
    pub fn load(&mut self, state: &[u8]) -> bool {
        let mut i = cortexm::In(state);
        if i.bytes_n(4) != Some(STATE_MAGIC) { return false; }
        let (Some(saved), own) = (i.u64(), self.image_sum()) else { return false };
        let earlier = saved == EDED && own == A7A7;
        if saved != own && !earlier { return false; }
        let (mut cpu, mut bus) = (Cpu::new(), Bus::new());
        bus.flash.copy_from_slice(&self.bus.flash);
        if cpu.load(&mut i).is_none() || bus.load(&mut i).is_none() || !i.0.is_empty() { return false; }
        if earlier && stopped_in(&cpu, &bus, &EDED_ONLY) { return false; }
        self.cpu = cpu;
        self.bus = bus;
        true
    }
    /// A checksum of the firmware image in the flash.
    fn image_sum(&self) -> u64 {
        self.bus.flash.iter().fold(0xcbf2_9ce4_8422_2325u64, |h, &b| (h ^ b as u64).wrapping_mul(0x0000_0100_0000_01b3))
    }
    /// Run for `cycles` processor cycles of emulated time.  While the processor waits for an interrupt, time passes
    /// up to the next event of the timer (or the end of the budget): the calculator sleeps most of the time.
    pub fn run(&mut self, cycles: u64) {
        let mut left = cycles as i64;
        while left > 0 {
            if self.cpu.sleeping && self.cpu.fault.is_none() && self.bus.irq_lines().iter().all(|&w| w == 0) {
                let skip = self.bus.ast.next_event().unwrap_or(left as u64).min(left as u64).max(1);
                self.bus.advance(skip.min(u32::MAX as u64) as u32);
                self.cpu.cycles += skip;
                left -= skip as i64;
                continue;
            }
            self.bus.pc = self.cpu.pc;
            let c = self.cpu.step(&mut self.bus);
            self.bus.advance(c);
            left -= c.max(1) as i64;
            if self.cpu.fault.is_some() { break; }
        }
    }
    /// Run for `ms` milliseconds of emulated time.
    pub fn run_ms(&mut self, ms: u64) {
        let end = self.elapsed_ms() + ms;
        while self.elapsed_ms() < end && self.cpu.fault.is_none() { self.run(4000); }
    }
}

/// Whether the processor is at one of these addresses, or comes back to one by what is on its stack.
fn stopped_in(cpu: &Cpu, bus: &Bus, places: &[u32]) -> bool {
    let top = u32::from_le_bytes(bus.flash[bus::APP_BASE as usize..][..4].try_into().unwrap());
    let stack = (cpu.r[13] & !3..top).step_by(4).filter_map(|a| {
        let at = (a as usize).checked_sub(0x2000_0000)?;
        Some(u32::from_le_bytes(bus.ram.get(at..at + 4)?.try_into().unwrap()))
    });
    stack.chain([cpu.pc, cpu.r[14]]).any(|a| places.contains(&(a & !1)))
}
