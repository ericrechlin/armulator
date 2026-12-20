//! HP 30b / HP 20b emulator core: an ARM7TDMI with the AT91SAM7L128 peripherals around it.
pub mod bus;
pub mod display;
#[cfg(target_arch = "wasm32")]
mod ffi;
pub mod keys;
pub mod layout;
pub mod memory;
use keys::ROW_PIN;
pub use armcpu::{cpu, state};
use bus::Bus;
use cpu::Cpu;

pub struct Machine {
    pub cpu: Cpu,
    pub bus: Bus,
    pub executed: u64,
    rom: Vec<u8>,
    /// Key events the machine feeds itself right after a power-on (see `set_on`), as (cycle, column, row, down).
    /// How many software resets the program has asked for.
    pub resets: u32,
}

impl Machine {
    pub fn new() -> Machine { Machine { cpu: Cpu::new(), bus: Bus::new(), executed: 0, rom: Vec::new(), resets: 0 } }
    /// The user's firmware image: the 128 KB flash.  Starts the calculator the way a battery insertion does.
    pub fn load_rom(&mut self, rom: &[u8]) -> Result<(), String> {
        if rom.len() != bus::FLASH_SIZE { return Err(format!("the firmware image must be {} bytes", bus::FLASH_SIZE)); }
        self.bus.flash.copy_from_slice(rom);
        self.rom = rom.to_vec();
        self.reset(0);
        Ok(())
    }
    /// A reset of the processor and the peripherals; the backup RAM keeps its contents.  `kind`: 0 power-up, 1 wake-up.
    pub fn reset(&mut self, kind: u32) {
        let (flash, backup, trace, rtc) = (std::mem::take(&mut self.bus.flash), std::mem::take(&mut self.bus.backup), self.bus.trace_io, ());
        let _ = rtc;
        let watch = std::mem::take(&mut self.bus.watch);
        self.bus = Bus::new();
        self.bus.watch = watch;
        self.bus.flash = flash; self.bus.backup = backup; self.bus.trace_io = trace;
        self.bus.rstc_type = kind;
        if kind == 0 { self.bus.backup.iter_mut().for_each(|b| *b = 0); }
        self.cpu = Cpu::new();
        self.cpu.set_cpsr(0xD3);
        self.cpu.pc = 0;
    }
    /// Wake the processor from its sleep: a reset of the wake-up kind, with the wake-up status the supply
    /// controller would show (`status` is its force-wake-up and wake-up bits).
    fn wake(&mut self, status: u32) {
        let kind = if self.bus.backup.iter().any(|&b| b != 0) { 1 } else { 0 };
        let old = std::mem::replace(&mut self.bus, Bus::new());
        self.reset(kind);
        self.bus.adopt_always_on(old);
        self.bus.supc_sr_wk = status;
    }
    /// Emulated milliseconds since power-up. The 32,768 Hz slow clock counts real time whatever the processor clock is
    /// doing (the firmware changes that between 1.85 MHz and tens of MHz), so this is the time base for a page.
    pub fn elapsed_ms(&self) -> u64 { self.bus.slck() * 1000 / 32768 }
    /// Run for `ms` milliseconds of emulated time.
    pub fn run_ms(&mut self, ms: u64) {
        let end = self.elapsed_ms() + ms;
        while self.elapsed_ms() < end { self.run(1000); }
    }
    /// What the glass shows now.
    pub fn display(&self) -> display::Display { display::Display::decode(&self.bus.slcd, self.bus.slcd_enabled()) }
    /// Press or release the ON key.  Pressing it while the calculator sleeps wakes it.
    pub fn set_on(&mut self, down: bool) {
        if down {
            let was_off = self.bus.off;
            self.bus.on_key = true;
            if was_off { self.wake(1); }
        } else {
            self.bus.on_key = false;
        }
        self.bus.pio_changed(2);
    }
    /// Press or release the key at a column and row of the matrix.  Pressing one while the calculator sleeps wakes it only
    /// if the firmware armed that row's wake-up input (inputs 7 to 12 of the supply controller) before it went to sleep:
    /// it does for the sleep with the display still lit (wake-up input register 0x1F80), but not after a real switch-off
    /// (register 0), when only ON wakes the processor.  A key held while switched off is then simply there when ON wakes
    /// it, and the first keyboard scan sees both; that is how the test menu is entered (PMT held, then ON).
    pub fn set_key(&mut self, col: usize, row: usize, down: bool) {
        // ON/CE is the key of the matrix and the force-wake-up line at once: pressing it wakes the calculator whatever the
        // row inputs are set to.
        if (col, row) == crate::keys::key::CLEAR { self.set_on(down); }
        let was_off = self.bus.off;
        let armed = self.bus.supc_wuir >> (7 + row) & 1 != 0;
        self.set_pin_key(col, ROW_PIN[row] as usize, down);
        if down && was_off && armed { self.wake(1 << 1 | 1 << (16 + 7 + row)); self.set_pin_key(col, ROW_PIN[row] as usize, true); }
    }
    /// Press or release a key by the port C pin it pulls low (for finding out how a keyboard is wired).
    pub fn set_pin_key(&mut self, col: usize, pin: usize, down: bool) {
        if down { self.bus.keys[col] |= 1 << pin } else { self.bus.keys[col] &= !(1 << pin) }
        self.bus.pio_changed(2);
    }
    /// Run `n` instructions (or the equivalent time while the processor sleeps).
    pub fn run(&mut self, n: u64) {
        let mut left = n;
        while left > 0 {
            if self.bus.off { self.bus.cycles += left; return; }
            let chunk = left.min(256);
            let from = self.bus.cycles;
            if self.bus.idle {
                if self.bus.irq_pending() { self.bus.idle = false; } else { self.bus.cycles += chunk; self.bus.advance(from); left -= chunk; continue; }
            }
            for _ in 0..chunk {
                if self.bus.irq_pending() && !self.cpu.irq_masked() {
                    self.cpu.irq_to(0x18);
                    self.bus.idle = false;
                }
                self.bus.cur_pc = self.cpu.pc;
                let from_pc = self.cpu.pc;
                self.cpu.step(&mut self.bus);
                // A taken branch refills the pipeline: about two more clocks than a straight-line instruction.
                let step = if self.cpu.thumb() { 2 } else { 4 };
                let extra = if self.cpu.pc.wrapping_sub(from_pc) != step { 2 } else { 0 };
                if self.bus.reset_request {
                    // a processor reset leaves the supply controller, the clock and the keys as they are
                    let old = std::mem::replace(&mut self.bus, Bus::new());
                    self.resets += 1;
                    self.reset(3);
                    self.bus.adopt_always_on(old);
                    break;
                }
                self.bus.cycles += 1 + extra;
                self.executed += 1;
                if self.bus.idle || self.bus.off { break; }
            }
            self.bus.advance(from);
            left -= chunk;
        }
    }
}
