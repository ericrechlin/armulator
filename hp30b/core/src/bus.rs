//! The AT91SAM7L128 as the calculators use it: 128 KB of flash, 4 KB of RAM, 2 KB of backup RAM and
//! the on-chip peripherals the firmware touches.  The firmware image is the flash; nothing else is needed to start.
//! Register layouts are those of the Atmel AT91SAM7L128 datasheet and header.
use armcpu::cpu::Bus as CpuBus;
use std::collections::{HashMap, HashSet};

pub const FLASH_BASE: u32 = 0x0010_0000;
pub const FLASH_SIZE: usize = 0x2_0000;
pub const RAM_BASE: u32 = 0x0020_0000;
/// The internal SRAM is mirrored through its whole 1 MB window (the firmware's memory test reads it through the mirror).
pub const RAM_SIZE: usize = 0x1000;
pub const BACKUP_BASE: u32 = 0x0030_0000;
pub const BACKUP_SIZE: usize = 0x800;

// Interrupt sources (AIC ids).
pub const ID_SYS: usize = 1;
pub const ID_PIOA: usize = 2;
pub const ID_SLCD: usize = 11;
pub const ID_TC0: usize = 12;

/// One parallel I/O controller.
#[derive(Clone, Default)]
pub struct Pio {
    pub psr: u32, pub osr: u32, pub ifsr: u32, pub ods: u32, pub imr: u32, pub isr: u32,
    pub pusr: u32, pub absr: u32, pub mdsr: u32, pub owsr: u32,
    /// Levels the outside world drives onto input pins.
    pub ext: u32,
    pub last_pdsr: u32,
}
impl Pio {
    pub fn pdsr(&self) -> u32 { (self.ods & self.osr) | (self.ext & !self.osr) }
}

#[derive(Clone, Default)]
pub struct Tc { pub ccr: u32, pub cmr: u32, pub cv: u32, pub ra: u32, pub rb: u32, pub rc: u32, pub sr: u32, pub imr: u32, pub on: bool, pub frac: u64 }

/// The on-chip main oscillator. The firmware's own base processor speed constant is 1,850,000 Hz, which is what it
/// believes this clock runs at, so the emulation uses the same figure.
pub const MAIN_RC_HZ: u64 = 1_850_000;

pub struct Bus {
    pub flash: Vec<u8>,
    pub ram: Vec<u8>,
    pub backup: Vec<u8>,
    /// Peripheral registers that simply hold what was written.
    pub regs: HashMap<u32, u32>,
    pub trace_io: bool,
    seen: HashSet<(u32, bool)>,
    pub faults: u32,
    pub first_fault: Option<(u32, bool)>,
    pub cur_pc: u32,
    /// The processor clock is stopped until an interrupt.
    pub idle: bool,
    /// The supply controller has shut the calculator down: only a wake-up input restarts it.
    pub off: bool,
    pub off_cycle: u64,
    /// After the memory controller's remap command the SRAM answers at address 0 instead of the flash.
    pub remapped: bool,
    /// The program asked the reset controller for a processor reset.
    pub reset_request: bool,
    /// CPU cycles since power-up (one per instruction).
    pub cycles: u64,
    // AIC
    pub aic_smr: [u32; 32], pub aic_svr: [u32; 32], aic_imr: u32, aic_ipr: u32, aic_stack: Vec<(usize, u32)>, aic_cur: u32, aic_isr: u32, aic_spu: u32,
    // clocks
    pmc_scsr: u32, pmc_pcsr: u32, pmc_mor: u32, pmc_pllr: u32, pmc_mckr: u32, pmc_imr: u32,
    // supply and reset
    pub supc_mr: u32, pub supc_wumr: u32, pub supc_wuir: u32, pub supc_sr_wk: u32, pub rstc_type: u32,
    // periodic interval timer
    pit_mr: u32, pit_sr: u32, pit_cnt: u32, pit_next: u64,
    // timer counters
    pub tc: [Tc; 3], #[allow(dead_code)] tc_bmr: u32,
    // I/O ports A, B, C
    pub pio: [Pio; 3],
    // the segment LCD controller
    pub slcd: [u32; 80], slcd_cr: u32, slcd_mr: u32, slcd_frr: u32, slcd_dr: u32, slcd_imr: u32, slcd_isr: u32, slcd_ena: bool, slcd_next: u64,
    // real time clock
    rtc: [u32; 12],
    // analog to digital converter
    pub adc: [u32; 8], adc_chsr: u32, adc_mr: u32, adc_sr: u32, adc_imr: u32,
    // flash controller
    mc_fmr: u32, flash_latch: Vec<(usize, u32)>,
    pub flash_dirty: bool,
    pub lcd_dirty: bool,
    pub watch: Vec<u32>,
    pub tc_scale: u64,
    pub ring: std::collections::VecDeque<(bool, u32, u32, u32)>,
    /// Levels driven onto the pins from outside (keys); a pressed key pulls its pin low.
    pub pins: [u32; 3],
    /// Keys held down: one bit per row for each column.
    pub keys: [u32; 7],
    /// Extra pins treated as key rows (for probing the wiring).
    pub probe_pins: u32,
    pub on_key: bool,
    slck_base: u64, slck_cyc: u64, slck_prev_sec: u64,
}

fn reg_idx(a: u32, base: u32) -> usize { ((a - base) >> 2) as usize }

impl Bus {
    pub fn new() -> Bus {
        let mut b = Bus {
            flash: vec![0xFF; FLASH_SIZE], ram: vec![0; RAM_SIZE], backup: vec![0; BACKUP_SIZE],
            regs: HashMap::new(), trace_io: false, seen: Default::default(), faults: 0, first_fault: None, cur_pc: 0,
            idle: false, off: false, off_cycle: 0, remapped: false, reset_request: false, cycles: 0,
            aic_smr: [0; 32], aic_svr: [0; 32], aic_imr: 0, aic_ipr: 0, aic_stack: Vec::new(), aic_cur: 0, aic_isr: 0, aic_spu: 0,
            pmc_scsr: 1, pmc_pcsr: 0, pmc_mor: 0, pmc_pllr: 0, pmc_mckr: 0, pmc_imr: 0,
            supc_mr: 0, supc_wumr: 0, supc_wuir: 0, supc_sr_wk: 0, rstc_type: 0,
            pit_mr: 0xFFFFF, pit_sr: 0, pit_cnt: 0, pit_next: 0,
            tc: Default::default(), tc_bmr: 0, pio: Default::default(),
            slcd: [0; 80], slcd_cr: 0, slcd_mr: 0, slcd_frr: 0, slcd_dr: 0, slcd_imr: 0, slcd_isr: 0, slcd_ena: false, slcd_next: 0,
            rtc: [0; 12], adc: [0x3FF; 8], adc_chsr: 0, adc_mr: 0, adc_sr: 0, adc_imr: 0,
            mc_fmr: 0, flash_latch: Vec::new(), flash_dirty: false, lcd_dirty: false, watch: Vec::new(), tc_scale: 1, ring: Default::default(), pins: [!0; 3], keys: [0; 7], probe_pins: 0, on_key: false, slck_base: 0, slck_cyc: 0, slck_prev_sec: 0,
        };
        b.rtc[2] = 0x0012_0000; b.rtc[3] = 0x2025_0101; // time and calendar registers (BCD)
        b
    }
    fn fault(&mut self, a: u32, write: bool) {
        self.faults += 1;
        if self.first_fault.is_none() { self.first_fault = Some((a, write)); }
    }

    // ---- clocks -------------------------------------------------------------------------------------------
    /// The master clock in hertz as the program has set it up.
    pub fn mck(&self) -> u64 {
        let slow = 32768u64;
        let main = MAIN_RC_HZ; // the on-chip main oscillator is running from reset; nothing ever stops it
        let pll = {
            let mul = ((self.pmc_pllr >> 16) & 0x7FF) as u64; let div = (self.pmc_pllr & 0xFF) as u64;
            if div == 0 { 0 } else { slow * (mul + 1) / div }
        };
        let src = match self.pmc_mckr & 3 { 0 => slow, 1 => main.max(slow), _ => pll.max(slow) };
        (src >> ((self.pmc_mckr >> 2) & 7).min(6)).max(1)
    }
    /// Slow clock ticks (32768 Hz) since power-up.
    pub fn slck(&self) -> u64 { self.slck_base + (self.cycles - self.slck_cyc) * 32768 / self.mck() }
    fn rebase_clock(&mut self) { self.slck_base = self.slck(); self.slck_cyc = self.cycles; }

    // ---- interrupts ---------------------------------------------------------------------------------------
    fn sys_line(&self) -> bool {
        (self.pit_sr & 1 != 0 && self.pit_mr & (1 << 25) != 0) || (self.pmc_imr & self.pmc_sr() != 0)
            || (self.rtc[6] & self.rtc[10] & 0x1F != 0)
    }
    fn lines(&self) -> u32 {
        let mut l = 0u32;
        if self.sys_line() { l |= 1 << ID_SYS; }
        for (i, p) in self.pio.iter().enumerate() { if p.isr & p.imr != 0 { l |= 1 << (ID_PIOA + i); } }
        if self.slcd_isr & self.slcd_imr != 0 { l |= 1 << ID_SLCD; }
        for (i, t) in self.tc.iter().enumerate() { if t.sr & t.imr & 0xFF != 0 { l |= 1 << (ID_TC0 + i); } }
        if self.adc_sr & self.adc_imr != 0 { l |= 1 << 15; }
        l
    }
    fn aic_active(&self) -> bool { !self.aic_stack.is_empty() }
    fn aic_cur_prio(&self) -> u32 { if self.aic_active() { self.aic_cur } else { 0 } }
    /// Is the interrupt line to the processor (nIRQ) active?
    pub fn irq_pending(&self) -> bool {
        let pend = (self.lines() | self.aic_ipr) & self.aic_imr;
        if pend == 0 { return false; }
        let cur = self.aic_cur_prio();
        let busy = self.aic_active();
        (0..32).any(|i| pend >> i & 1 != 0 && ((self.aic_smr[i] & 7) > cur || !busy))
    }
    fn aic_read_ivr(&mut self) -> u32 {
        let pend = (self.lines() | self.aic_ipr) & self.aic_imr;
        let cur = self.aic_cur_prio(); let busy = self.aic_active();
        let mut best: Option<(u32, usize)> = None;
        for i in 0..32 {
            if pend >> i & 1 != 0 { let p = self.aic_smr[i] & 7; if (p > cur || !busy) && best.map_or(true, |(bp, _)| p > bp) { best = Some((p, i)); } }
        }
        match best {
            None => self.aic_spu,
            Some((p, i)) => {
                // an edge triggered source is cleared when it is taken
                if (self.aic_smr[i] >> 5) & 3 != 0 { self.aic_ipr &= !(1 << i); }
                if self.trace_io { eprintln!("irq source {} svr {:x} (pit_sr {:x} pio_c isr {:x} imr {:x} rtc_sr {:x})", i, self.aic_svr[i], self.pit_sr, self.pio[2].isr, self.pio[2].imr, self.rtc[6]); }
                self.aic_stack.push((i, self.aic_cur)); self.aic_cur = p; self.aic_isr = i as u32;
                self.aic_svr[i]
            }
        }
    }

    // ---- time ---------------------------------------------------------------------------------------------
    /// Bring the timers up to `self.cycles`; call after advancing it.
    pub fn advance(&mut self, from: u64) {
        let now = self.cycles;
        // periodic interval timer: counts MCK/16
        if self.pit_mr & (1 << 24) != 0 {
            let period = ((self.pit_mr & 0xFFFFF) as u64 + 1) * 16;
            if self.pit_next == 0 { self.pit_next = from + period; }
            while now >= self.pit_next { self.pit_sr |= 1; self.pit_cnt = (self.pit_cnt + 1) & 0xFFF; self.pit_next += period; }
        }
        // timer counters
        let dt = now - from; let mck = self.mck(); let self_scale = self.tc_scale;
        for i in 0..3 {
            let t = &mut self.tc[i];
            if !t.on { continue; }
            let div: u64 = match t.cmr & 7 { 0 => 2, 1 => 8, 2 => 32, 3 => 128, _ => 0 } * self_scale;
            let n = if div == 0 { // slow clock: dt cycles / mck * 32768
                t.frac += dt * 32768; let n = t.frac / mck; t.frac %= mck; n
            } else { t.frac += dt; let n = t.frac / div; t.frac %= div; n };
            let t = &mut self.tc[i];
            if n == 0 { continue; }
            let mut cv = t.cv as u64 + n;
            let cpctrg = t.cmr & (1 << 14) != 0;
            if t.rc != 0 && (t.cv as u64) < t.rc as u64 && cv >= t.rc as u64 { t.sr |= 1 << 4; if cpctrg { cv = (cv - t.rc as u64) % (t.rc as u64).max(1); } }
            else if t.rc != 0 && cpctrg && cv > t.rc as u64 { t.sr |= 1 << 4; cv = (cv - t.rc as u64 - 1) % (t.rc as u64 + 1); }
            if cv > 0xFFFF { t.sr |= 1; cv &= 0xFFFF; }
            t.cv = cv as u32;
        }
        // segment LCD controller: one end-of-frame event per frame
        if self.slcd_ena {
            let presc = 8u64 << (self.slcd_frr & 7); let div = ((self.slcd_frr >> 8) & 7) as u64 + 1;
            let slck_per_frame = (presc * div * (((self.slcd_mr & 15) + 1) as u64)).max(1);
            let period = (slck_per_frame * mck / 32768).max(1);
            if self.slcd_next == 0 { self.slcd_next = from + period; }
            while now >= self.slcd_next { self.slcd_isr |= 3; self.slcd_next += period; }
        }
        // real time clock: one second every 32768 slow clock ticks
        if self.rtc[2] != 0 || self.rtc[3] != 0 {
            let s = self.slck() / 32768; let was = (self.slck_prev_sec).min(s);
            if s > was { self.rtc[6] |= 1 << 2; self.slck_prev_sec = s; }
        }
    }
    fn pmc_sr(&self) -> u32 {
        let mut v = 1 | (1 << 3) | (1 << 8) | (1 << 9) | (1 << 10); // main selected, master clock ready, programmable clocks ready
        if self.pmc_pllr & 0x7FF_0000 != 0 { v |= 1 << 1; }       // PLL locked
        v
    }

    // ---- peripheral register access -----------------------------------------------------------------------
    fn periph_read(&mut self, a: u32) -> u32 {
        let v = self.periph_read_inner(a);
        if self.trace_io { self.ring.push_back((false, a, v, self.cur_pc)); if self.ring.len() > 400 { self.ring.pop_front(); } }
        if self.trace_io && self.seen.insert((a, false)) { eprintln!("io read  {:08x} -> {:08x} (pc {:x})", a, v, self.cur_pc); }
        v
    }
    fn periph_write(&mut self, a: u32, v: u32) {
        if self.trace_io && self.seen.insert((a, true)) { eprintln!("io write {:08x} <- {:08x} (pc {:x})", a, v, self.cur_pc); }
        if self.trace_io { self.ring.push_back((true, a, v, self.cur_pc)); if self.ring.len() > 400 { self.ring.pop_front(); } }
        self.periph_write_inner(a, v);
    }
    fn periph_read_inner(&mut self, a: u32) -> u32 {
        match a {
            // AIC
            0xFFFF_F000..=0xFFFF_F07C => self.aic_smr[reg_idx(a, 0xFFFF_F000)],
            0xFFFF_F080..=0xFFFF_F0FC => self.aic_svr[reg_idx(a, 0xFFFF_F080)],
            0xFFFF_F100 => self.aic_read_ivr(),
            0xFFFF_F104 => self.aic_spu,
            0xFFFF_F108 => self.aic_isr,
            0xFFFF_F10C => self.lines() & self.aic_imr | self.aic_ipr,
            0xFFFF_F110 => self.aic_imr,
            0xFFFF_F114 => self.irq_pending() as u32,
            // PIO A, B, C
            0xFFFF_F400..=0xFFFF_F4FF => self.pio_read(0, a & 0xFF),
            0xFFFF_F600..=0xFFFF_F6FF => self.pio_read(1, a & 0xFF),
            0xFFFF_F800..=0xFFFF_F8FF => self.pio_read(2, a & 0xFF),
            // PMC
            0xFFFF_FC08 => self.pmc_scsr,
            0xFFFF_FC18 => self.pmc_pcsr,
            0xFFFF_FC20 => self.pmc_mor,
            0xFFFF_FC24 => 0x0001_0000 | 0x3D09,                  // main clock ready, 15625 clocks of 32768 Hz
            0xFFFF_FC28 => self.pmc_pllr,
            0xFFFF_FC30 => self.pmc_mckr,
            0xFFFF_FC68 => self.pmc_sr(),
            0xFFFF_FC6C => self.pmc_imr,
            // reset controller and supply controller
            0xFFFF_FD04 => self.rstc_type << 8 | (1 << 16),
            0xFFFF_FD14 | 0xFFFF_FD18 => self.regs.get(&a).copied().unwrap_or(0),
            0xFFFF_FD24 => {            // the status bits follow what the mode register asked for
                let m = self.supc_mr;
                (((m >> 4) & 3 != 0) as u32) << 8 | (((m >> 17) & 1)) << 9 | (((m >> 18) & 1)) << 10 | (((m >> 19) & 1)) << 11 | ((!self.on_key) as u32) << 12 | self.supc_sr_wk
            }
            // periodic interval timer
            0xFFFF_FD48 => { let v = self.pit_sr; self.pit_sr = 0; v }
            0xFFFF_FD4C => { let v = self.pit_value(); self.pit_sr = 0; self.pit_cnt = 0; v }
            0xFFFF_FD50 => self.pit_value(),
            // watchdog status: never expired
            0xFFFF_FD58 => 0,
            // real time clock
            0xFFFF_FD60..=0xFFFF_FD8C => { let i = reg_idx(a, 0xFFFF_FD60); if i < 12 { self.rtc[i] } else { 0 } }
            // memory controller and flash
            0xFFFF_FF60 => self.mc_fmr,
            0xFFFF_FF68 => 1,                                         // flash ready
            // timer counters
            0xFFFA_0000..=0xFFFA_00BF => self.tc_read(a),
            // segment LCD controller
            0xFFFB_4000 => self.slcd_cr, 0xFFFB_4004 => self.slcd_mr, 0xFFFB_4008 => self.slcd_frr, 0xFFFB_400C => self.slcd_dr,
            0xFFFB_4010 => self.slcd_ena as u32, 0xFFFB_4028 => self.slcd_imr, 0xFFFB_402C => { let v = self.slcd_isr; self.slcd_isr = 0; v }
            0xFFFB_4200..=0xFFFB_433C => self.slcd[reg_idx(a, 0xFFFB_4200)],
            // analog to digital converter
            0xFFFD_8010 => self.adc_chsr, 0xFFFD_8018 => self.adc_chsr,
            0xFFFD_801C => (self.adc_chsr & 0xFF) | (1 << 24),
            0xFFFD_8020 => self.adc[0],
            0xFFFD_802C => self.adc_imr,
            0xFFFD_8030..=0xFFFD_804C => self.adc[reg_idx(a, 0xFFFD_8030)],
            _ => self.regs.get(&a).copied().unwrap_or(0),
        }
    }
    fn pit_value(&self) -> u32 {
        let period = ((self.pit_mr & 0xFFFFF) as u64 + 1) * 16;
        let into = if self.pit_next > self.cycles { period - (self.pit_next - self.cycles).min(period) } else { 0 };
        ((into / 16) as u32 & 0xFFFFF) | (self.pit_cnt << 20)
    }
    fn periph_write_inner(&mut self, a: u32, v: u32) {
        match a {
            0xFFFF_F000..=0xFFFF_F07C => self.aic_smr[reg_idx(a, 0xFFFF_F000)] = v,
            0xFFFF_F080..=0xFFFF_F0FC => self.aic_svr[reg_idx(a, 0xFFFF_F080)] = v,
            0xFFFF_F120 => self.aic_imr |= v,
            0xFFFF_F124 => self.aic_imr &= !v,
            0xFFFF_F128 => self.aic_ipr &= !v,
            0xFFFF_F12C => self.aic_ipr |= v,
            0xFFFF_F130 => { if let Some((_, prev)) = self.aic_stack.pop() { self.aic_cur = prev; self.aic_isr = self.aic_stack.last().map_or(0, |x| x.0 as u32); } }
            0xFFFF_F134 => self.aic_spu = v,
            0xFFFF_F400..=0xFFFF_F4FF => self.pio_write(0, a & 0xFF, v),
            0xFFFF_F600..=0xFFFF_F6FF => self.pio_write(1, a & 0xFF, v),
            0xFFFF_F800..=0xFFFF_F8FF => self.pio_write(2, a & 0xFF, v),
            0xFFFF_FC00 => { self.pmc_scsr |= v; }
            0xFFFF_FC04 => { if v & 1 != 0 { self.idle = true; } self.pmc_scsr &= !v; }
            0xFFFF_FC10 => self.pmc_pcsr |= v,
            0xFFFF_FC14 => self.pmc_pcsr &= !v,
            0xFFFF_FC20 => { self.rebase_clock(); self.pmc_mor = v; }
            0xFFFF_FC28 => { self.rebase_clock(); self.pmc_pllr = v; }
            0xFFFF_FC30 => { self.rebase_clock(); self.pmc_mckr = v; }
            0xFFFF_FC60 => self.pmc_imr |= v,
            0xFFFF_FC64 => self.pmc_imr &= !v,
            // reset controller: a processor reset command with the right key
            0xFFFF_FD00 => { if v >> 24 == 0xA5 && v & 1 != 0 { self.reset_request = true; } }
            // supply controller: shut down
            0xFFFF_FD10 => { if v >> 24 == 0xA5 && v & 5 != 0 { self.off = true; self.off_cycle = self.cycles; } }
            0xFFFF_FD14 | 0xFFFF_FD18 => { self.regs.insert(a, v); if a == 0xFFFF_FD18 { self.supc_mr = v; } }
            0xFFFF_FD1C => self.supc_wumr = v,
            0xFFFF_FD20 => self.supc_wuir = v,
            0xFFFF_FD44 => { self.pit_mr = v; self.pit_next = 0; }
            0xFFFF_FD60..=0xFFFF_FD8C => { let i = reg_idx(a, 0xFFFF_FD60); if i < 12 { self.rtc_write(i, v); } }
            0xFFFF_FF00 => { if v & 1 != 0 { self.remapped = !self.remapped; } }          // remap command: swap the SRAM and the flash at 0
            0xFFFF_FF60 => self.mc_fmr = v,
            0xFFFF_FF64 => self.flash_command(v),
            0xFFFA_0000..=0xFFFA_00BF => self.tc_write(a, v),
            0xFFFB_4000 => {
                self.slcd_cr = v;
                if v & 8 != 0 { self.slcd_ena = false; self.slcd_imr = 0; self.slcd_isr = 0; }
                if v & 1 != 0 && !self.slcd_ena { self.slcd_ena = true; self.slcd_next = 0; }
                if v & 2 != 0 && self.slcd_ena { self.slcd_ena = false; self.slcd_isr |= 4; }
            }
            0xFFFB_4020 => self.slcd_imr |= v, 0xFFFB_4024 => self.slcd_imr &= !v, 0xFFFB_4004 => self.slcd_mr = v, 0xFFFB_4008 => self.slcd_frr = v, 0xFFFB_400C => self.slcd_dr = v,
            0xFFFB_4200..=0xFFFB_433C => { let i = reg_idx(a, 0xFFFB_4200); if self.slcd[i] != v { self.slcd[i] = v; self.lcd_dirty = true; } }
            0xFFFD_8000 => { if v & 2 != 0 { self.adc_sr |= 0x1FF; } }
            0xFFFD_8010 => self.adc_chsr |= v,
            0xFFFD_8014 => self.adc_chsr &= !v,
            0xFFFD_8024 => self.adc_imr |= v,
            0xFFFD_8028 => self.adc_imr &= !v,
            _ => { self.regs.insert(a, v); }
        }
    }
    fn rtc_write(&mut self, i: usize, v: u32) {
        match i {
            0 => {}                                     // control: the program sets time and calendar directly
            6 => {}
            7 => self.rtc[6] &= !v,                     // status clear command
            8 => self.rtc[10] |= v,
            9 => self.rtc[10] &= !v,
            _ => self.rtc[i] = v,
        }
    }
    fn tc_read(&mut self, a: u32) -> u32 {
        if a >= 0xFFFA_00C0 { return 0; }
        let ch = ((a - 0xFFFA_0000) / 0x40) as usize; let off = (a - 0xFFFA_0000) % 0x40;
        let t = &mut self.tc[ch];
        match off {
            0x04 => t.cmr, 0x10 => t.cv, 0x14 => t.ra, 0x18 => t.rb, 0x1C => t.rc,
            0x20 => { let v = t.sr | if t.on { 1 << 16 } else { 0 }; t.sr = 0; v }
            0x2C => t.imr,
            _ => 0,
        }
    }
    fn tc_write(&mut self, a: u32, v: u32) {
        let ch = ((a - 0xFFFA_0000) / 0x40) as usize; let off = (a - 0xFFFA_0000) % 0x40;
        if ch > 2 { return; }
        let t = &mut self.tc[ch];
        match off {
            0x00 => { if v & 1 != 0 { t.on = true; } if v & 2 != 0 { t.on = false; } if v & 4 != 0 { t.cv = 0; t.frac = 0; if t.cmr != 0 || true { t.on = t.on || v & 1 != 0; } } }
            0x04 => t.cmr = v,
            0x14 => t.ra = v, 0x18 => t.rb = v, 0x1C => t.rc = v,
            0x24 => t.imr |= v, 0x28 => t.imr &= !v,
            _ => {}
        }
    }
    fn pio_read(&mut self, p: usize, off: u32) -> u32 {
        let c = &mut self.pio[p];
        match off {
            0x08 => c.psr, 0x18 => c.osr, 0x28 => c.ifsr, 0x38 => c.ods, 0x3C => c.pdsr(),
            0x48 => c.imr, 0x4C => { let v = c.isr; c.isr = 0; v }
            0x58 => c.mdsr, 0x68 => !c.pusr, 0x78 => c.absr, 0xA8 => c.owsr,
            _ => 0,
        }
    }
    fn pio_write(&mut self, p: usize, off: u32, v: u32) {
        let c = &mut self.pio[p];
        match off {
            0x00 => c.psr |= v, 0x04 => c.psr &= !v,
            0x10 => c.osr |= v, 0x14 => c.osr &= !v,
            0x20 => c.ifsr |= v, 0x24 => c.ifsr &= !v,
            0x30 => c.ods |= v, 0x34 => c.ods &= !v,
            0x40 => c.imr |= v, 0x44 => c.imr &= !v,
            0x50 => c.mdsr |= v, 0x54 => c.mdsr &= !v,
            0x60 => c.pusr |= v, 0x64 => c.pusr &= !v,        // pull-up disable / enable (pusr holds the disabled lines)
            0x70 => c.absr &= !v, 0x74 => c.absr |= v,
            0xA0 => c.owsr |= v, 0xA4 => c.owsr &= !v,
            _ => {}
        }
        self.pio_changed(p);
    }
    /// Re-read the pins: the keyboard matrix connects an output driven low to an input.
    pub fn aic_report(&self) -> String { let mut o = format!("imr {:08x} ipr {:08x} lines {:08x}\n", self.aic_imr, self.aic_ipr, self.lines()); for i in 0..32 { if self.aic_svr[i] != 0x11eb1c && self.aic_svr[i] != 0 || self.aic_imr >> i & 1 != 0 { o += &format!("  src {:2} smr {:02x} svr {:08x} {}\n", i, self.aic_smr[i], self.aic_svr[i], if self.aic_imr >> i & 1 != 0 { "ENABLED" } else { "" }); } } o }
    pub fn pio_changed(&mut self, _p: usize) {
        let ext = self.matrix_inputs();
        for i in 0..3 {
            self.pio[i].ext = ext[i];
            let now = self.pio[i].pdsr();
            let ch = now ^ self.pio[i].last_pdsr;
            self.pio[i].isr |= ch; self.pio[i].last_pdsr = now;
        }
    }
    /// After a processor reset: take over what the reset does not touch (flash, backup RAM, supply controller,
    /// real-time clock, the clock count and the keys) from the bus as it was before.
    pub fn adopt_always_on(&mut self, old: Bus) {
        let slow_now = old.slck();
        self.flash = old.flash; self.backup = old.backup; self.trace_io = old.trace_io;
        self.keys = old.keys; self.on_key = old.on_key; self.supc_sr_wk = old.supc_sr_wk; self.cycles = old.cycles;
        self.supc_mr = old.supc_mr; self.supc_wumr = old.supc_wumr; self.supc_wuir = old.supc_wuir; self.regs = old.regs;
        // the slow clock keeps counting through a reset, but the processor clock setting does not survive it
        self.rtc = old.rtc; self.slck_base = slow_now; self.slck_cyc = old.cycles; self.slck_prev_sec = old.slck_prev_sec;
        self.tc_scale = old.tc_scale; self.watch = old.watch;
    }
    /// Whether the LCD controller is switched on.
    pub fn slcd_enabled(&self) -> bool { self.slcd_ena }
    /// What the keyboard does to the input pins (filled in by the board; see keys.rs).
    pub fn matrix_inputs(&self) -> [u32; 3] { crate::keys::inputs(self) }

    fn flash_command(&mut self, v: u32) {
        if v >> 24 != 0x5A { return; }
        let cmd = v & 0xF; let page = ((v >> 8) & 0x3FF) as usize;
        match cmd {
            1 => { for &(o, w) in &self.flash_latch.clone() { let at = page * 256 + o; if at + 4 <= FLASH_SIZE { let old = u32::from_le_bytes(self.flash[at..at + 4].try_into().unwrap()); self.flash[at..at + 4].copy_from_slice(&(old & w).to_le_bytes()); } } self.flash_latch.clear(); self.flash_dirty = true; }
            8 => { self.flash.iter_mut().for_each(|b| *b = 0xFF); self.flash_dirty = true; }      // erase all
            _ => {}
        }
    }

    // ---- memory -------------------------------------------------------------------------------------------
    fn word(&mut self, a: u32) -> u32 {
        match a {
            0x0000_0000..=0x0000_0FFF if self.remapped => u32::from_le_bytes(self.ram[a as usize..a as usize + 4].try_into().unwrap()),
            0x0000_0000..=0x0001_FFFF => u32::from_le_bytes(self.flash[a as usize..a as usize + 4].try_into().unwrap()),
            0x0010_0000..=0x0011_FFFF => { let o = (a - FLASH_BASE) as usize; u32::from_le_bytes(self.flash[o..o + 4].try_into().unwrap()) }
            0x0020_0000..=0x002F_FFFF => { let o = (a - RAM_BASE) as usize % RAM_SIZE; u32::from_le_bytes(self.ram[o..o + 4].try_into().unwrap()) }
            0x0030_0000..=0x0030_07FF => { let o = (a - BACKUP_BASE) as usize; u32::from_le_bytes(self.backup[o..o + 4].try_into().unwrap()) }
            0xFFFA_0000..=0xFFFF_FFFF => self.periph_read(a),
            _ => { self.fault(a, false); 0 }
        }
    }
    fn set_word(&mut self, a: u32, v: u32) {
        if !self.watch.is_empty() && self.watch.contains(&(a & !3)) { eprintln!("watch {:08x} <- {:08x} pc {:x} cyc {}", a, v, self.cur_pc, self.cycles); }
        match a {
            0x0000_0000..=0x0000_0FFF if self.remapped => { let o = a as usize; self.ram[o..o + 4].copy_from_slice(&v.to_le_bytes()); }
            0x0010_0000..=0x0011_FFFF => self.flash_latch.push(((a - FLASH_BASE) as usize & 0xFF, v)),
            0x0020_0000..=0x002F_FFFF => { let o = (a - RAM_BASE) as usize % RAM_SIZE; self.ram[o..o + 4].copy_from_slice(&v.to_le_bytes()); }
            0x0030_0000..=0x0030_07FF => { let o = (a - BACKUP_BASE) as usize; self.backup[o..o + 4].copy_from_slice(&v.to_le_bytes()); }
            0xFFFA_0000..=0xFFFF_FFFF => self.periph_write(a, v),
            _ => self.fault(a, true),
        }
    }
}

impl CpuBus for Bus {
    fn read8(&mut self, a: u32) -> u8 { (self.word(a & !3) >> ((a & 3) * 8)) as u8 }
    fn read16(&mut self, a: u32) -> u16 { (self.word(a & !3) >> ((a & 2) * 8)) as u16 }
    fn read32(&mut self, a: u32) -> u32 { self.word(a & !3).rotate_right((a & 3) * 8) }
    fn write8(&mut self, a: u32, v: u8) {
        if a >= 0xFFFA_0000 { let s = (a & 3) * 8; let w = (self.regs.get(&(a & !3)).copied().unwrap_or(0) & !(0xFF << s)) | ((v as u32) << s); self.set_word(a & !3, w); return; }
        let w = self.word(a & !3); let s = (a & 3) * 8;
        self.set_word(a & !3, (w & !(0xFF << s)) | ((v as u32) << s));
    }
    fn write16(&mut self, a: u32, v: u16) {
        let w = if a >= 0xFFFA_0000 { 0 } else { self.word(a & !3) }; let s = (a & 2) * 8;
        self.set_word(a & !3, if a >= 0xFFFA_0000 { v as u32 } else { (w & !(0xFFFF << s)) | ((v as u32) << s) });
    }
    fn write32(&mut self, a: u32, v: u32) { self.set_word(a & !3, v) }
    fn wait_for_interrupt(&mut self) { self.idle = true; }
}
