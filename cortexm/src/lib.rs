// SPDX-License-Identifier: GPL-2.0-or-later
//! An ARMv7-M interpreter (Cortex-M3 and Cortex-M4, Thumb and Thumb-2, no floating point, no memory protection unit),
//! with the parts of the core's own register block a program uses: the nested vectored interrupt controller, the system
//! control block, SysTick, and the exception entry and return.  A calculator supplies the memory and the devices as a
//! `Bus`.  Written from the ARMv7-M architecture's published instruction encodings.

/// What the processor needs from the machine around it.
pub trait Bus {
    fn read8(&mut self, a: u32) -> u8;
    fn read16(&mut self, a: u32) -> u16;
    fn read32(&mut self, a: u32) -> u32;
    fn write8(&mut self, a: u32, v: u8);
    fn write16(&mut self, a: u32, v: u16);
    fn write32(&mut self, a: u32, v: u32);
    /// The level of the device interrupt lines: bit n of word n / 32 is interrupt n (exception 16 + n).
    fn irq_lines(&mut self) -> [u32; 3] { [0; 3] }
}

/// The number of device interrupts the interrupt controller implements (three words of them).
pub const IRQS: usize = 96;
/// How many priority bits the chip implements (the upper ones of each byte).
pub const PRIORITY_BITS: u32 = 4;

pub const EXC_RESET: u32 = 1;
pub const EXC_NMI: u32 = 2;
pub const EXC_HARD_FAULT: u32 = 3;
pub const EXC_SVC: u32 = 11;
pub const EXC_PENDSV: u32 = 14;
pub const EXC_SYSTICK: u32 = 15;

fn add_with_carry(a: u32, b: u32, c: bool) -> (u32, bool, bool) {
    let u = a as u64 + b as u64 + c as u64;
    let s = a as i32 as i64 + b as i32 as i64 + c as i64;
    let r = u as u32;
    (r, u >> 32 != 0, s != r as i32 as i64)
}

fn lsl_c(x: u32, n: u32, c: bool) -> (u32, bool) {
    match n { 0 => (x, c), 1..=31 => (x << n, x >> (32 - n) & 1 != 0), 32 => (0, x & 1 != 0), _ => (0, false) }
}
fn lsr_c(x: u32, n: u32, c: bool) -> (u32, bool) {
    match n { 0 => (x, c), 1..=31 => (x >> n, x >> (n - 1) & 1 != 0), 32 => (0, x >> 31 != 0), _ => (0, false) }
}
fn asr_c(x: u32, n: u32, c: bool) -> (u32, bool) {
    match n { 0 => (x, c), 1..=31 => (((x as i32) >> n) as u32, x >> (n - 1) & 1 != 0), _ => (((x as i32) >> 31) as u32, x >> 31 != 0) }
}
fn ror_c(x: u32, n: u32, c: bool) -> (u32, bool) {
    if n == 0 { return (x, c); }
    let m = n & 31;
    let r = x.rotate_right(m);
    (r, r >> 31 != 0)
}
fn rrx_c(x: u32, c: bool) -> (u32, bool) { (x >> 1 | (c as u32) << 31, x & 1 != 0) }

/// A shift by an immediate (the instruction's type and 5-bit amount; ROR with 0 is RRX; LSR and ASR with 0 shift by 32).
fn shift_imm_c(x: u32, ty: u32, imm: u32, c: bool) -> (u32, bool) {
    match ty {
        0 => lsl_c(x, imm, c),
        1 => lsr_c(x, if imm == 0 { 32 } else { imm }, c),
        2 => asr_c(x, if imm == 0 { 32 } else { imm }, c),
        _ => if imm == 0 { rrx_c(x, c) } else { ror_c(x, imm, c) },
    }
}
/// A shift by a register's low byte.
fn shift_reg_c(x: u32, ty: u32, amount: u32, c: bool) -> (u32, bool) {
    match ty { 0 => lsl_c(x, amount, c), 1 => lsr_c(x, amount, c), 2 => asr_c(x, amount, c), _ => ror_c(x, amount, c) }
}

fn thumb_expand_imm_c(imm12: u32, c: bool) -> (u32, bool) {
    let b = imm12 & 0xFF;
    if imm12 >> 10 == 0 {
        let v = match imm12 >> 8 & 3 { 0 => b, 1 => b << 16 | b, 2 => b << 24 | b << 8, _ => b << 24 | b << 16 | b << 8 | b };
        (v, c)
    } else {
        let u = 0x80 | (imm12 & 0x7F);
        let r = u.rotate_right(imm12 >> 7);
        (r, r >> 31 != 0)
    }
}

fn sign_extend(x: u32, bits: u32) -> u32 { (((x << (32 - bits)) as i32) >> (32 - bits)) as u32 }

fn signed_sat(x: i64, bits: u32) -> (u32, bool) {
    let max = (1i64 << (bits - 1)) - 1;
    let min = -(1i64 << (bits - 1));
    if x > max { (max as u32, true) } else if x < min { (min as u32, true) } else { (x as u32, false) }
}
fn unsigned_sat(x: i64, bits: u32) -> (u32, bool) {
    let max = (1i64 << bits) - 1;
    if x > max { (max as u32, true) } else if x < 0 { (0, true) } else { (x as u32, false) }
}

pub struct Cpu {
    /// r0 to r12, the stack pointer in use (r13) and the link register; r15 is `pc`. The sixteenth cell is no register:
    /// an instruction that names r15 where the architecture does not allow it (its result is unpredictable there) reads
    /// and writes that cell, and the core goes on, as a processor does. It is not saved.
    pub r: [u32; 16],
    /// The address of the instruction about to execute.
    pub pc: u32,
    pub n: bool, pub z: bool, pub c: bool, pub v: bool, pub q: bool,
    pub ge: u8,
    /// The if-then state: condition in the high four bits, the mask in the low four.
    pub itstate: u8,
    /// The number of the exception being handled, 0 in thread mode.
    pub ipsr: u32,
    pub msp: u32, pub psp: u32,
    /// CONTROL: bit 1 selects the process stack in thread mode.
    pub control: u32,
    pub primask: bool, pub faultmask: bool, pub basepri: u32,
    pub sleeping: bool,
    /// Processor cycles counted so far.
    pub cycles: u64,
    /// Set when the program does something this core does not implement; the processor then stops.
    pub fault: Option<String>,
    pub undef_count: u32,
    // the nested vectored interrupt controller and the system control block
    nvic_enable: [u32; 3], nvic_pending: [u32; 3], nvic_level: [u32; 3], nvic_prio: [u8; IRQS],
    active: u128,
    exc_stack: Vec<u32>,
    pendsv: bool, systick_pending: bool, nmi_pending: bool, svc_pending: bool,
    /// The address of the instruction being executed (what r15 reads relative to).
    cur: u32,
    excl: Option<u32>,
    pub vtor: u32, aircr_group: u32, ccr: u32, scr: u32, shpr: [u8; 12], shcsr: u32, cfsr: u32, hfsr: u32,
    mmfar: u32, bfar: u32, cpacr: u32,
    st_ctrl: u32, st_load: u32, st_val: u32,
}

impl Cpu {
    pub fn new() -> Cpu {
        Cpu {
            r: [0; 16], pc: 0, n: false, z: false, c: false, v: false, q: false, ge: 0, itstate: 0, ipsr: 0,
            msp: 0, psp: 0, control: 0, primask: false, faultmask: false, basepri: 0, sleeping: false, cycles: 0,
            fault: None, undef_count: 0,
            nvic_enable: [0; 3], nvic_pending: [0; 3], nvic_level: [0; 3], nvic_prio: [0; IRQS], active: 0, exc_stack: Vec::new(),
            pendsv: false, systick_pending: false, nmi_pending: false, svc_pending: false, cur: 0, excl: None,
            vtor: 0, aircr_group: 0, ccr: 0x200, scr: 0, shpr: [0; 12], shcsr: 0, cfsr: 0, hfsr: 0, mmfar: 0, bfar: 0, cpacr: 0,
            st_ctrl: 0, st_load: 0, st_val: 0,
        }
    }

    /// The reset: the stack pointer and the program counter come from the vector table.
    pub fn reset<B: Bus>(&mut self, bus: &mut B) { self.reset_from(bus, 0) }
    /// The reset as if a boot program had set the vector table to `table` and jumped to its reset handler.
    pub fn reset_from<B: Bus>(&mut self, bus: &mut B, table: u32) {
        *self = Cpu { cycles: self.cycles, vtor: table, ..Cpu::new() };
        self.msp = self.ld32(bus, table);
        self.r[13] = self.msp;
        self.pc = self.ld32(bus, table + 4) & !1;
    }

    fn handler_mode(&self) -> bool { self.ipsr != 0 }
    fn spsel(&self) -> bool { self.control & 2 != 0 && !self.handler_mode() }
    pub fn xpsr(&self) -> u32 {
        (self.n as u32) << 31 | (self.z as u32) << 30 | (self.c as u32) << 29 | (self.v as u32) << 28 | (self.q as u32) << 27
            | ((self.itstate & 3) as u32) << 25 | ((self.itstate >> 2) as u32) << 10 | 1 << 24 | (self.ge as u32) << 16 | self.ipsr
    }
    fn set_apsr(&mut self, x: u32) {
        self.n = x >> 31 != 0; self.z = x >> 30 & 1 != 0; self.c = x >> 29 & 1 != 0; self.v = x >> 28 & 1 != 0; self.q = x >> 27 & 1 != 0;
        self.ge = (x >> 16 & 15) as u8;
    }
    fn set_stack_in_use(&mut self, process: bool) {
        // r[13] is the pointer in use: save it where it belongs, then take the other one
        if self.spsel() { self.psp = self.r[13]; } else { self.msp = self.r[13]; }
        self.control = self.control & !2 | (process as u32) << 1;
        self.r[13] = if self.spsel() { self.psp } else { self.msp };
    }

    // ------------------------------------------------------------------ memory
    fn scs_region(a: u32) -> bool { a >> 12 == 0xE000E || a >> 12 == 0xE0000 || a >> 12 == 0xE0001 || a >> 12 == 0xE0002 }
    fn bitband(a: u32) -> Option<(u32, u32)> {
        if a >> 24 == 0x22 { Some((0x2000_0000 + ((a & 0x00FF_FFFF) >> 5 & !3), (a >> 2) & 7 | ((a & 0x00FF_FFFF) >> 5 & 3) * 8 )) }
        else if a >> 24 == 0x42 { Some((0x4000_0000 + ((a & 0x00FF_FFFF) >> 5 & !3), (a >> 2) & 7 | ((a & 0x00FF_FFFF) >> 5 & 3) * 8 )) }
        else { None }
    }
    pub fn ld32<B: Bus>(&mut self, bus: &mut B, a: u32) -> u32 {
        if Self::scs_region(a) { return self.scs_read(a); }
        if let Some((word, bit)) = Self::bitband(a) { return bus.read32(word) >> bit & 1; }
        if a & 3 != 0 {
            return self.ld16(bus, a) as u32 | (self.ld16(bus, a.wrapping_add(2)) as u32) << 16;
        }
        bus.read32(a)
    }
    pub fn ld16<B: Bus>(&mut self, bus: &mut B, a: u32) -> u16 {
        if Self::scs_region(a) { return (self.scs_read(a & !3) >> (a & 2) * 8) as u16; }
        if a & 1 != 0 { return bus.read8(a) as u16 | (bus.read8(a.wrapping_add(1)) as u16) << 8; }
        bus.read16(a)
    }
    pub fn ld8<B: Bus>(&mut self, bus: &mut B, a: u32) -> u8 {
        if Self::scs_region(a) { return (self.scs_read(a & !3) >> (a & 3) * 8) as u8; }
        bus.read8(a)
    }
    pub fn st32<B: Bus>(&mut self, bus: &mut B, a: u32, v: u32) {
        if Self::scs_region(a) { self.scs_write(a, v); return; }
        if let Some((word, bit)) = Self::bitband(a) {
            let old = bus.read32(word);
            bus.write32(word, old & !(1 << bit) | (v & 1) << bit);
            return;
        }
        if a & 3 != 0 { self.st16(bus, a, v as u16); self.st16(bus, a.wrapping_add(2), (v >> 16) as u16); return; }
        bus.write32(a, v)
    }
    pub fn st16<B: Bus>(&mut self, bus: &mut B, a: u32, v: u16) {
        if Self::scs_region(a) { self.scs_write(a & !3, (v as u32) << (a & 2) * 8); return; }
        if a & 1 != 0 { bus.write8(a, v as u8); bus.write8(a.wrapping_add(1), (v >> 8) as u8); return; }
        bus.write16(a, v)
    }
    pub fn st8<B: Bus>(&mut self, bus: &mut B, a: u32, v: u8) {
        if Self::scs_region(a) { self.scs_write(a & !3, (v as u32) << (a & 3) * 8); return; }
        bus.write8(a, v)
    }

    /// Debugging: which device interrupts are enabled and which priority they have.
    pub fn nvic_enabled(&self) -> ([u32; 3], Vec<(usize, u8)>) {
        let mut v = Vec::new();
        for i in 0..IRQS { if self.nvic_enable[i / 32] >> (i % 32) & 1 != 0 { v.push((i, self.nvic_prio[i])); } }
        (self.nvic_enable, v)
    }

    // ------------------------------------------------------------------ the core's own registers
    fn scs_read(&mut self, a: u32) -> u32 {
        match a {
            0xE000_E010 => { let v = self.st_ctrl; self.st_ctrl &= !(1 << 16); v }
            0xE000_E014 => self.st_load,
            0xE000_E018 => self.st_val,
            0xE000_E01C => 0x4000_0000 | 9374, // no reference clock, no skew; the ten-millisecond count is not meant to be exact
            0xE000_E004 => 1, // interrupt controller type: up to 64 lines in the first block
            0xE000_E100..=0xE000_E10B => self.nvic_enable[(a - 0xE000_E100) as usize / 4],
            0xE000_E180..=0xE000_E18B => self.nvic_enable[(a - 0xE000_E180) as usize / 4],
            0xE000_E200..=0xE000_E20B => self.nvic_pending[(a - 0xE000_E200) as usize / 4] | self.nvic_level[(a - 0xE000_E200) as usize / 4] & self.nvic_enable[(a - 0xE000_E200) as usize / 4],
            0xE000_E280..=0xE000_E28B => self.nvic_pending[(a - 0xE000_E280) as usize / 4],
            0xE000_E300..=0xE000_E30B => { let w = (a - 0xE000_E300) as usize / 4; (self.active >> (32 * w)) as u32 }
            0xE000_E400..=0xE000_E45F => { let i = (a - 0xE000_E400) as usize; (0..4).fold(0, |x, k| x | (self.nvic_prio.get(i + k).copied().unwrap_or(0) as u32) << (8 * k)) }
            0xE000_ED00 => 0x410F_C240, // Cortex-M4 r0p0
            0xE000_ED04 => (self.pendsv as u32) << 28 | (self.systick_pending as u32) << 26 | self.highest_pending().map_or(0, |(n, _)| n << 12) | self.ipsr,
            0xE000_ED08 => self.vtor,
            0xE000_ED0C => 0xFA05_0000 | self.aircr_group << 8,
            0xE000_ED10 => self.scr,
            0xE000_ED14 => self.ccr,
            0xE000_ED18 | 0xE000_ED1C | 0xE000_ED20 => { let i = (a - 0xE000_ED18) as usize; (0..4).fold(0, |x, k| x | (self.shpr[i + k] as u32) << (8 * k)) }
            0xE000_ED24 => self.shcsr,
            0xE000_ED28 => self.cfsr,
            0xE000_ED2C => self.hfsr,
            0xE000_ED34 => self.mmfar,
            0xE000_ED38 => self.bfar,
            0xE000_ED88 => self.cpacr,
            0xE000_ED40 => 0x0000_0030, 0xE000_ED44 => 0x0000_0200, 0xE000_ED48 => 0x0000_0011, 0xE000_ED4C => 0x0000_0000, // processor features
            0xE000_ED50 => 0x0000_0000, 0xE000_ED54 => 0x0000_0000, 0xE000_ED58 => 0x0000_0000, 0xE000_ED5C => 0x0000_0000,
            _ => 0,
        }
    }
    fn scs_write(&mut self, a: u32, v: u32) {
        match a {
            0xE000_E010 => self.st_ctrl = self.st_ctrl & (1 << 16) | v & 7,
            0xE000_E014 => self.st_load = v & 0xFF_FFFF,
            0xE000_E018 => { self.st_val = 0; self.st_ctrl &= !(1 << 16); }
            0xE000_E100..=0xE000_E10B => { if std::env::var_os("NVICLOG").is_some() { eprintln!("ISER{} |= {:08x} at pc {:08x}", (a - 0xE000_E100) / 4, v, self.cur); } self.nvic_enable[(a - 0xE000_E100) as usize / 4] |= v }
            0xE000_E180..=0xE000_E18B => self.nvic_enable[(a - 0xE000_E180) as usize / 4] &= !v,
            0xE000_E200..=0xE000_E20B => self.nvic_pending[(a - 0xE000_E200) as usize / 4] |= v,
            0xE000_E280..=0xE000_E28B => self.nvic_pending[(a - 0xE000_E280) as usize / 4] &= !v,
            0xE000_E400..=0xE000_E45F => {
                let i = (a - 0xE000_E400) as usize;
                for k in 0..4 { if i + k < IRQS { self.nvic_prio[i + k] = (v >> (8 * k)) as u8 & (0xFF << (8 - PRIORITY_BITS)) as u8; } }
            }
            0xE000_ED04 => {
                if v >> 28 & 1 != 0 { self.pendsv = true; }
                if v >> 27 & 1 != 0 { self.pendsv = false; }
                if v >> 26 & 1 != 0 { self.systick_pending = true; }
                if v >> 25 & 1 != 0 { self.systick_pending = false; }
                if v >> 31 & 1 != 0 { self.nmi_pending = true; }
            }
            0xE000_ED08 => self.vtor = v & !0x7F,
            0xE000_ED0C => if v >> 16 == 0x05FA { self.aircr_group = v >> 8 & 7; },
            0xE000_ED10 => self.scr = v,
            0xE000_ED14 => self.ccr = v,
            0xE000_ED18 | 0xE000_ED1C | 0xE000_ED20 => {
                let i = (a - 0xE000_ED18) as usize;
                for k in 0..4 { self.shpr[i + k] = (v >> (8 * k)) as u8 & (0xFF << (8 - PRIORITY_BITS)) as u8; }
            }
            0xE000_ED24 => self.shcsr = v,
            0xE000_ED28 => self.cfsr &= !v,
            0xE000_ED2C => self.hfsr &= !v,
            0xE000_ED88 => self.cpacr = v,
            _ => {}
        }
    }

    // ------------------------------------------------------------------ exceptions
    fn exc_priority(&self, n: u32) -> i32 {
        match n {
            1 => -3, 2 => -2, 3 => -1,
            4..=6 => self.shpr[(n - 4) as usize] as i32,
            11 => self.shpr[7] as i32,
            12 => self.shpr[8] as i32,
            14 => self.shpr[10] as i32,
            15 => self.shpr[11] as i32,
            16..=111 => self.nvic_prio[(n - 16) as usize] as i32,
            _ => 256,
        }
    }
    fn group(&self, p: i32) -> i32 { if p < 0 { p } else { p >> (self.aircr_group + 1) } }
    /// The priority the processor runs at now (lower is more urgent), 256 for thread mode with nothing masked.
    fn execution_priority(&self) -> i32 {
        let mut p = self.exc_stack.last().map_or(256, |&n| self.exc_priority(n));
        if self.primask && p > 0 { p = 0; }
        if self.faultmask && p > -1 { p = -1; }
        if self.basepri != 0 && (self.basepri as i32) < p { p = self.basepri as i32; }
        p
    }
    /// The most urgent pending exception that is enabled, with its priority.
    fn highest_pending(&self) -> Option<(u32, i32)> {
        let mut best: Option<(u32, i32)> = None;
        let mut offer = |n: u32, p: i32| if best.map_or(true, |(bn, bp)| p < bp || p == bp && n < bn) { best = Some((n, p)); };
        if self.nmi_pending { offer(EXC_NMI, -2); }
        if self.svc_pending { offer(EXC_SVC, self.exc_priority(EXC_SVC)); }
        if self.pendsv { offer(EXC_PENDSV, self.exc_priority(EXC_PENDSV)); }
        if self.systick_pending { offer(EXC_SYSTICK, self.exc_priority(EXC_SYSTICK)); }
        for w in 0..3 {
            let mut bits = (self.nvic_pending[w] | self.nvic_level[w]) & self.nvic_enable[w];
            while bits != 0 {
                let b = bits.trailing_zeros(); bits &= bits - 1;
                let i = w as u32 * 32 + b;
                if (i as usize) < IRQS { offer(16 + i, self.nvic_prio[i as usize] as i32); }
            }
        }
        best
    }
    fn take_pending<B: Bus>(&mut self, bus: &mut B) -> bool {
        let Some((n, p)) = self.highest_pending() else { return false };
        let exec = self.execution_priority();
        if !(self.group(p) < self.group(exec) || p < 0 && p < exec) { return false; }
        match n {
            EXC_NMI => self.nmi_pending = false,
            EXC_SVC => self.svc_pending = false,
            EXC_PENDSV => self.pendsv = false,
            EXC_SYSTICK => self.systick_pending = false,
            _ => { let i = (n - 16) as usize; self.nvic_pending[i / 32] &= !(1 << (i % 32)); }
        }
        self.enter_exception(bus, n);
        true
    }
    fn enter_exception<B: Bus>(&mut self, bus: &mut B, n: u32) {
        let return_pc = self.pc;
        self.push_frame(bus, return_pc);
        self.enter_vector(bus, n);
    }
    fn push_frame<B: Bus>(&mut self, bus: &mut B, return_pc: u32) {
        let mut sp = self.r[13];
        let pad = self.ccr & 0x200 != 0 && sp & 4 != 0;
        sp = (sp - 32) & if self.ccr & 0x200 != 0 { !7 } else { !3 };
        let xpsr = self.xpsr() | (pad as u32) << 9;
        let frame = [self.r[0], self.r[1], self.r[2], self.r[3], self.r[12], self.r[14], return_pc, xpsr];
        for (i, w) in frame.iter().enumerate() { self.st32(bus, sp + 4 * i as u32, *w); }
        self.r[13] = sp;
    }
    fn enter_vector<B: Bus>(&mut self, bus: &mut B, n: u32) {
        let lr = if self.handler_mode() { 0xFFFF_FFF1 } else if self.spsel() { 0xFFFF_FFFD } else { 0xFFFF_FFF9 };
        // the handler runs on the main stack
        if self.spsel() { self.psp = self.r[13]; self.r[13] = self.msp; } else if !self.handler_mode() { self.msp = self.r[13]; }
        self.r[14] = lr;
        self.ipsr = n;
        self.itstate = 0;
        self.active |= 1 << n;
        self.exc_stack.push(n);
        self.sleeping = false;
        let vector = self.ld32(bus, self.vtor.wrapping_add(4 * n));
        self.pc = vector & !1;
        self.cycles += 12;
    }
    fn exception_return<B: Bus>(&mut self, bus: &mut B, value: u32) {
        let to_handler = value & 0xF == 1;
        let to_process = value & 0xF == 0xD;
        let returning = self.ipsr;
        self.active &= !(1u128 << returning);
        if let Some(i) = self.exc_stack.iter().rposition(|&e| e == returning) { self.exc_stack.remove(i); }
        // Handlers use the live main stack. A POP can advance it after a nested return.
        let mut sp = if to_process { self.psp } else { self.r[13] };
        let mut frame = [0u32; 8];
        for (i, w) in frame.iter_mut().enumerate() { *w = self.ld32(bus, sp + 4 * i as u32); }
        let xpsr = frame[7];
        sp = sp.wrapping_add(32);
        if self.ccr & 0x200 != 0 && xpsr >> 9 & 1 != 0 { sp = sp.wrapping_add(4); }
        if to_process { self.msp = self.r[13]; self.psp = sp; } else { self.msp = sp; }
        self.r[0] = frame[0]; self.r[1] = frame[1]; self.r[2] = frame[2]; self.r[3] = frame[3];
        self.r[12] = frame[4]; self.r[14] = frame[5];
        self.pc = frame[6] & !1;
        self.set_apsr(xpsr);
        self.ipsr = if to_handler { xpsr & 0x1FF } else { 0 };
        self.itstate = ((xpsr >> 25 & 3) | (xpsr >> 10 & 0x3F) << 2) as u8;
        self.control = self.control & !2 | (to_process as u32) << 1;
        self.r[13] = sp;
        self.cycles += 10;
    }

    // ------------------------------------------------------------------ SysTick
    fn advance_systick(&mut self, cycles: u32) {
        if self.st_ctrl & 1 == 0 { return; }
        let ticks = if self.st_ctrl & 4 != 0 { cycles } else { 0 };
        let mut left = ticks;
        while left > 0 {
            if self.st_val == 0 {
                self.st_val = self.st_load;
                if self.st_load == 0 { return; }
                left -= 1;
                continue;
            }
            if left >= self.st_val {
                left -= self.st_val; self.st_val = 0;
                self.st_ctrl |= 1 << 16;
                if self.st_ctrl & 2 != 0 { self.systick_pending = true; }
                if self.st_load == 0 { return; }
            } else { self.st_val -= left; left = 0; }
        }
    }

    // ------------------------------------------------------------------ the instruction step
    #[inline] fn in_it(&self) -> bool { self.itstate & 0xF != 0 }
    fn cond_passed(&self, cond: u32) -> bool {
        let r = match cond >> 1 {
            0 => self.z, 1 => self.c, 2 => self.n, 3 => self.v,
            4 => self.c && !self.z, 5 => self.n == self.v, 6 => !self.z && self.n == self.v, _ => true,
        };
        if cond & 1 != 0 && cond != 15 { !r } else { r }
    }
    fn it_advance(&mut self) {
        if self.itstate & 7 == 0 { self.itstate = 0; } else { self.itstate = self.itstate & 0xE0 | (self.itstate << 1) & 0x1F; }
    }
    /// Reads of r15 give the address of the instruction plus four.
    #[inline] fn rr(&self, n: u32) -> u32 { if n == 15 { self.cur.wrapping_add(4) } else { self.r[n as usize] } }
    /// A write to a register other than the program counter.
    #[inline] fn wr(&mut self, n: u32, v: u32) { self.r[n as usize] = v; }
    /// A branch to `v` (bit 0 would select the instruction set; there is only Thumb), or an exception return.
    fn branch<B: Bus>(&mut self, bus: &mut B, v: u32) {
        if v >> 4 == 0x0FFF_FFFF && self.handler_mode() { self.exception_return(bus, v); } else { self.pc = v & !1; }
    }
    fn set_nz(&mut self, v: u32) { self.n = v >> 31 != 0; self.z = v == 0; }
    fn undefined(&mut self, why: &str, hw1: u16, hw2: u16) {
        self.undef_count += 1;
        if self.fault.is_none() {
            self.fault = Some(format!("{why} at {:#010x}: {:04x} {:04x}", self.pc, hw1, hw2));
        }
    }

    /// With no external interrupt asserted, can the host advance straight to its next
    /// peripheral event? A running processor-clock SysTick or a pending exception needs a step.
    pub fn can_skip_sleep(&self) -> bool {
        self.sleeping && self.fault.is_none() && self.st_ctrl & 5 != 5 && self.highest_pending().is_none()
    }

    /// Run one instruction (or take one exception, or idle one cycle while asleep).  Returns the processor cycles used.
    pub fn step<B: Bus>(&mut self, bus: &mut B) -> u32 {
        if self.fault.is_some() { return 1; }
        self.nvic_level = bus.irq_lines();
        if self.sleeping {
            // wake for anything that is pending and enabled, whatever the masks say
            if self.highest_pending().is_none() { self.cycles += 1; self.advance_systick(1); return 1; }
            self.sleeping = false;
        }
        let before = self.cycles;
        if self.take_pending(bus) {
            let used = (self.cycles - before) as u32;
            self.advance_systick(used);
            return used;
        }
        let pc = self.pc;
        self.cur = pc;
        let hw1 = self.ld16(bus, pc);
        let mut cost = 1u32;
        let in_it_before = self.in_it();
        let mut is_it = false;
        // the condition of an instruction inside an if-then block
        let run = if in_it_before { self.cond_passed((self.itstate >> 4) as u32) } else { true };
        if hw1 >> 11 >= 0b11101 {
            let hw2 = self.ld16(bus, pc.wrapping_add(2));
            self.pc = pc.wrapping_add(4);
            // `self.pc` now holds the address of the next instruction; PC-relative reads use `pc`
            if run { cost = self.exec32(bus, pc, hw1, hw2); }
        } else {
            self.pc = pc.wrapping_add(2);
            if run || hw1 & 0xFF00 == 0xBF00 && hw1 & 0xF != 0 {
                let (c, it) = self.exec16(bus, pc, hw1, run);
                cost = c; is_it = it;
            }
        }
        if in_it_before && !is_it { self.it_advance(); }
        self.cycles += cost as u64;
        // An exception return also spends cycles unstacking the interrupted context.
        let used = (self.cycles - before) as u32;
        self.advance_systick(used);
        used
    }

    // ------------------------------------------------------------------ 16-bit instructions
    fn exec16<B: Bus>(&mut self, bus: &mut B, pc: u32, hw: u16, run: bool) -> (u32, bool) {
        let h = hw as u32;
        let in_it = self.in_it();
        let mut cost = 1;
        let mut is_it = false;
        let rd = h & 7;
        let rn3 = h >> 3 & 7;
        let rm3 = h >> 6 & 7;
        match h >> 11 {
            0..=2 => { // LSL, LSR, ASR immediate
                if !run { return (1, false); }
                let imm = h >> 6 & 31;
                let (v, c) = shift_imm_c(self.r[rn3 as usize], h >> 11, imm, self.c);
                self.wr(rd, v);
                if !in_it { self.set_nz(v); self.c = c; }
            }
            3 => { // ADD, SUB register or 3-bit immediate
                let a = self.r[rn3 as usize];
                let b = if h & 0x400 != 0 { rm3 } else { self.r[rm3 as usize] };
                let (r, cy, ov) = if h & 0x200 != 0 { add_with_carry(a, !b, true) } else { add_with_carry(a, b, false) };
                self.wr(rd, r);
                if !in_it { self.n = r >> 31 != 0; self.z = r == 0; self.c = cy; self.v = ov; }
            }
            4..=7 => { // MOV, CMP, ADD, SUB with an 8-bit immediate
                let r = h >> 8 & 7; let imm = h & 0xFF;
                match h >> 11 & 3 {
                    0 => { self.wr(r, imm); if !in_it { self.set_nz(imm); } }
                    1 => { let a = self.r[r as usize]; let (x, cy, ov) = add_with_carry(a, !imm, true); self.n = x >> 31 != 0; self.z = x == 0; self.c = cy; self.v = ov; }
                    2 => { let a = self.r[r as usize]; let (x, cy, ov) = add_with_carry(a, imm, false); self.wr(r, x); if !in_it { self.n = x >> 31 != 0; self.z = x == 0; self.c = cy; self.v = ov; } }
                    _ => { let a = self.r[r as usize]; let (x, cy, ov) = add_with_carry(a, !imm, true); self.wr(r, x); if !in_it { self.n = x >> 31 != 0; self.z = x == 0; self.c = cy; self.v = ov; } }
                }
            }
            8 => {
                if h & 0x400 == 0 { // data processing, register
                    let op = h >> 6 & 15;
                    let a = self.r[rd as usize]; let b = self.r[rn3 as usize];
                    let setf = !in_it;
                    #[allow(unused_assignments)]
                    let mut res = Some(0u32);
                    match op {
                        0 => { let r = a & b; if setf { self.set_nz(r); } res = Some(r); }
                        1 => { let r = a ^ b; if setf { self.set_nz(r); } res = Some(r); }
                        2 | 3 | 4 | 7 => {
                            let ty = match op { 2 => 0, 3 => 1, 4 => 2, _ => 3 };
                            let (r, c) = shift_reg_c(a, ty, b & 0xFF, self.c);
                            if setf { self.set_nz(r); self.c = c; } res = Some(r);
                        }
                        5 => { let (r, cy, ov) = add_with_carry(a, b, self.c); if setf { self.n = r >> 31 != 0; self.z = r == 0; self.c = cy; self.v = ov; } res = Some(r); }
                        6 => { let (r, cy, ov) = add_with_carry(a, !b, self.c); if setf { self.n = r >> 31 != 0; self.z = r == 0; self.c = cy; self.v = ov; } res = Some(r); }
                        8 => { let r = a & b; self.set_nz(r); res = None; }
                        9 => { let (r, cy, ov) = add_with_carry(!b, 0, true); if setf { self.n = r >> 31 != 0; self.z = r == 0; self.c = cy; self.v = ov; } res = Some(r); }
                        10 => { let (r, cy, ov) = add_with_carry(a, !b, true); self.n = r >> 31 != 0; self.z = r == 0; self.c = cy; self.v = ov; res = None; }
                        11 => { let (r, cy, ov) = add_with_carry(a, b, false); self.n = r >> 31 != 0; self.z = r == 0; self.c = cy; self.v = ov; res = None; }
                        12 => { let r = a | b; if setf { self.set_nz(r); } res = Some(r); }
                        13 => { let r = b.wrapping_mul(a); if setf { self.set_nz(r); } res = Some(r); }
                        14 => { let r = a & !b; if setf { self.set_nz(r); } res = Some(r); }
                        _ => { let r = !b; if setf { self.set_nz(r); } res = Some(r); }
                    }
                    if let Some(r) = res { self.wr(rd, r); }
                } else { // special data and branch/exchange
                    let rdn = (h & 7) | (h >> 4 & 8);
                    let rm = h >> 3 & 15;
                    match h >> 8 & 3 {
                        0 => { let r = self.rr(rdn).wrapping_add(self.rr(rm)); if rdn == 15 { self.branch(bus, r); cost = 3; } else { self.wr(rdn, r); } }
                        1 => { let (r, cy, ov) = add_with_carry(self.rr(rdn), !self.rr(rm), true); self.n = r >> 31 != 0; self.z = r == 0; self.c = cy; self.v = ov; }
                        2 => { let r = self.rr(rm); if rdn == 15 { self.branch(bus, r); cost = 3; } else { self.wr(rdn, r); } }
                        _ => {
                            let target = self.rr(rm);
                            if h & 0x80 != 0 { self.r[14] = self.pc | 1; }
                            self.branch(bus, target); cost = 3;
                        }
                    }
                }
            }
            9 => { // LDR literal
                let a = (pc.wrapping_add(4) & !3).wrapping_add((h & 0xFF) << 2);
                let v = self.ld32(bus, a); self.wr(h >> 8 & 7, v); cost = 2;
            }
            10 | 11 => { // load and store, register offset
                let a = self.r[rn3 as usize].wrapping_add(self.r[rm3 as usize]);
                let t = rd as usize;
                match h >> 9 & 7 {
                    0 => { let v = self.r[t]; self.st32(bus, a, v); }
                    1 => { let v = self.r[t] as u16; self.st16(bus, a, v); }
                    2 => { let v = self.r[t] as u8; self.st8(bus, a, v); }
                    3 => { self.r[t] = self.ld8(bus, a) as i8 as i32 as u32; }
                    4 => { self.r[t] = self.ld32(bus, a); }
                    5 => { self.r[t] = self.ld16(bus, a) as u32; }
                    6 => { self.r[t] = self.ld8(bus, a) as u32; }
                    _ => { self.r[t] = self.ld16(bus, a) as i16 as i32 as u32; }
                }
                cost = 2;
            }
            12..=15 => { // load and store, 5-bit immediate offset
                let imm = h >> 6 & 31; let t = rd as usize; let base = self.r[rn3 as usize];
                match h >> 11 {
                    12 => { let v = self.r[t]; self.st32(bus, base.wrapping_add(imm << 2), v); }
                    13 => { self.r[t] = self.ld32(bus, base.wrapping_add(imm << 2)); }
                    14 => { let v = self.r[t] as u8; self.st8(bus, base.wrapping_add(imm), v); }
                    _ => { self.r[t] = self.ld8(bus, base.wrapping_add(imm)) as u32; }
                }
                cost = 2;
            }
            16 => { let imm = h >> 6 & 31; let v = self.r[rd as usize] as u16; let a = self.r[rn3 as usize].wrapping_add(imm << 1); self.st16(bus, a, v); cost = 2; }
            17 => { let imm = h >> 6 & 31; let a = self.r[rn3 as usize].wrapping_add(imm << 1); self.r[rd as usize] = self.ld16(bus, a) as u32; cost = 2; }
            18 => { let a = self.r[13].wrapping_add((h & 0xFF) << 2); let v = self.r[(h >> 8 & 7) as usize]; self.st32(bus, a, v); cost = 2; }
            19 => { let a = self.r[13].wrapping_add((h & 0xFF) << 2); self.r[(h >> 8 & 7) as usize] = self.ld32(bus, a); cost = 2; }
            20 => { let v = (pc.wrapping_add(4) & !3).wrapping_add((h & 0xFF) << 2); self.wr(h >> 8 & 7, v); }
            21 => { let v = self.r[13].wrapping_add((h & 0xFF) << 2); self.wr(h >> 8 & 7, v); }
            22 | 23 => { // miscellaneous
                match h >> 8 & 0xF {
                    0 => { // ADD or SUB sp, immediate
                        let imm = (h & 0x7F) << 2;
                        self.r[13] = if h & 0x80 != 0 { self.r[13].wrapping_sub(imm) } else { self.r[13].wrapping_add(imm) };
                    }
                    1 | 3 | 9 | 11 => { // CBZ, CBNZ
                        let imm = (h >> 9 & 1) << 6 | (h >> 3 & 31) << 1;
                        let zero = self.r[rd as usize] == 0;
                        if zero != (h & 0x800 != 0) { self.pc = pc.wrapping_add(4).wrapping_add(imm); cost = 3; }
                    }
                    2 => { // SXTH, SXTB, UXTH, UXTB
                        let x = self.r[rn3 as usize];
                        self.wr(rd, match h >> 6 & 3 { 0 => x as i16 as i32 as u32, 1 => x as i8 as i32 as u32, 2 => x & 0xFFFF, _ => x & 0xFF });
                    }
                    4 | 5 => { // PUSH
                        let list = (h & 0xFF) | (h >> 8 & 1) << 14;
                        let n = list.count_ones();
                        let mut a = self.r[13].wrapping_sub(4 * n);
                        self.r[13] = a;
                        for i in 0..15 { if list >> i & 1 != 0 { let v = self.r[i]; self.st32(bus, a, v); a = a.wrapping_add(4); } }
                        cost = 1 + n;
                    }
                    6 => { // CPS
                        if h & 0xFFE8 == 0xB660 {
                            let disable = h & 0x10 != 0;
                            if h & 2 != 0 { self.primask = disable; }
                            if h & 1 != 0 { self.faultmask = disable; }
                        } else { self.undefined("unknown 16-bit instruction", hw, 0); }
                    }
                    10 => { // REV, REV16, REVSH
                        let x = self.r[rn3 as usize];
                        self.wr(rd, match h >> 6 & 3 { 0 => x.swap_bytes(), 1 => (x & 0xFF00_FF00) >> 8 | (x & 0x00FF_00FF) << 8, 3 => (x as u16).swap_bytes() as i16 as i32 as u32, _ => 0 });
                    }
                    12 | 13 => { // POP
                        let list = (h & 0xFF) | (h >> 8 & 1) << 15;
                        let mut a = self.r[13];
                        let n = list.count_ones();
                        let mut target = None;
                        for i in 0..16 {
                            if list >> i & 1 != 0 { let v = self.ld32(bus, a); a = a.wrapping_add(4); if i == 15 { target = Some(v); } else { self.r[i] = v; } }
                        }
                        self.r[13] = a;
                        cost = 1 + n;
                        if let Some(t) = target { self.branch(bus, t); cost += 2; }
                    }
                    14 => { /* BKPT: ignored */ }
                    15 => { // IT and hints
                        let mask = h & 0xF;
                        if mask != 0 { self.itstate = (h & 0xFF) as u8; is_it = true; }
                        else {
                            match h >> 4 & 15 {
                                3 => { self.sleeping = true; }   // WFI
                                _ => {}                          // NOP, YIELD, WFE, SEV
                            }
                        }
                    }
                    _ => self.undefined("unknown 16-bit instruction", hw, 0),
                }
            }
            24 => { // STMIA
                let rn = h >> 8 & 7; let list = h & 0xFF; let mut a = self.r[rn as usize];
                for i in 0..8 { if list >> i & 1 != 0 { let v = self.r[i]; self.st32(bus, a, v); a = a.wrapping_add(4); } }
                self.r[rn as usize] = a; cost = 1 + list.count_ones();
            }
            25 => { // LDMIA
                let rn = h >> 8 & 7; let list = h & 0xFF; let mut a = self.r[rn as usize];
                for i in 0..8 { if list >> i & 1 != 0 { let v = self.ld32(bus, a); self.r[i] = v; a = a.wrapping_add(4); } }
                if list >> rn & 1 == 0 { self.r[rn as usize] = a; }
                cost = 1 + list.count_ones();
            }
            26 | 27 => { // conditional branch, UDF, SVC
                let cond = h >> 8 & 15;
                if cond == 15 {
                    // SVC: pend the exception; it is taken before the next instruction
                    self.pend_svc();
                } else if cond == 14 { self.undefined("UDF", hw, 0); }
                else if self.cond_passed(cond) {
                    let off = sign_extend((h & 0xFF) << 1, 9);
                    self.pc = pc.wrapping_add(4).wrapping_add(off); cost = 3;
                }
            }
            28 => { let off = sign_extend((h & 0x7FF) << 1, 12); self.pc = pc.wrapping_add(4).wrapping_add(off); cost = 3; }
            _ => self.undefined("unknown 16-bit instruction", hw, 0),
        }
        (cost, is_it)
    }
    fn pend_svc(&mut self) { self.svc_pending = true; }
}

// ---------------------------------------------------------------------------------------------- 32-bit instructions
impl Cpu {
    /// Result of a data-processing operation by its four-bit code; `None` for the codes that are not operations.
    /// `rd_is_pc_s` marks the compare forms (TST, TEQ, CMN, CMP): the result is only used for the flags.
    fn dp_op(&mut self, op: u32, a: u32, b: u32, s: bool, carry: bool, rn_is_pc: bool) -> Option<(u32, bool)> {
        // returns (result, writes_flags_done)
        let logical = |cpu: &mut Cpu, r: u32| { if s { cpu.set_nz(r); cpu.c = carry; } r };
        match op {
            0 => Some((logical(self, a & b), true)),
            1 => Some((logical(self, a & !b), true)),
            2 => { let r = if rn_is_pc { b } else { a | b }; Some((logical(self, r), true)) }
            3 => { let r = if rn_is_pc { !b } else { a | !b }; Some((logical(self, r), true)) }
            4 => Some((logical(self, a ^ b), true)),
            8 => { let (r, cy, ov) = add_with_carry(a, b, false); if s { self.n = r >> 31 != 0; self.z = r == 0; self.c = cy; self.v = ov; } Some((r, true)) }
            10 => { let (r, cy, ov) = add_with_carry(a, b, self.c); if s { self.n = r >> 31 != 0; self.z = r == 0; self.c = cy; self.v = ov; } Some((r, true)) }
            11 => { let (r, cy, ov) = add_with_carry(a, !b, self.c); if s { self.n = r >> 31 != 0; self.z = r == 0; self.c = cy; self.v = ov; } Some((r, true)) }
            13 => { let (r, cy, ov) = add_with_carry(a, !b, true); if s { self.n = r >> 31 != 0; self.z = r == 0; self.c = cy; self.v = ov; } Some((r, true)) }
            14 => { let (r, cy, ov) = add_with_carry(b, !a, true); if s { self.n = r >> 31 != 0; self.z = r == 0; self.c = cy; self.v = ov; } Some((r, true)) }
            _ => None,
        }
    }

    fn exec32<B: Bus>(&mut self, bus: &mut B, pc: u32, hw1: u16, hw2: u16) -> u32 {
        let a = hw1 as u32; let b = hw2 as u32;
        let mut cost = 1u32;
        let rn = a & 15;
        match a >> 11 & 3 {
            1 => { // 11101
                if a >> 9 & 3 == 0 {
                    if a & 0x40 == 0 {
                        // load and store multiple
                        let list = b & 0xFFFF;
                        let w = a >> 5 & 1 != 0; let l = a >> 4 & 1 != 0;
                        let n = list.count_ones();
                        let base = self.rr(rn);
                        let opc = a >> 7 & 3;
                        if opc != 1 && opc != 2 { self.undefined("SRS/RFE", hw1, hw2); return 1; }
                        let mut addr = if opc == 1 { base } else { base.wrapping_sub(4 * n) };
                        let mut target = None;
                        for i in 0..16 {
                            if list >> i & 1 == 0 { continue; }
                            if l { let v = self.ld32(bus, addr); if i == 15 { target = Some(v); } else { self.r[i] = v; } }
                            else { let v = if i == 15 { pc.wrapping_add(4) } else { self.r[i] }; self.st32(bus, addr, v); }
                            addr = addr.wrapping_add(4);
                        }
                        if w && !(l && list >> rn & 1 != 0) { self.r[rn as usize] = if opc == 1 { base.wrapping_add(4 * n) } else { base.wrapping_sub(4 * n) }; }
                        cost = 1 + n;
                        if let Some(t) = target { self.branch(bus, t); cost += 2; }
                    } else {
                        let p = a >> 8 & 1 != 0; let u = a >> 7 & 1 != 0; let w = a >> 5 & 1 != 0; let l = a >> 4 & 1 != 0;
                        let rt = b >> 12; let rt2 = b >> 8 & 15; let imm8 = b & 0xFF;
                        if !p && !u && !w {
                            // STREX, LDREX
                            let addr = self.rr(rn).wrapping_add(imm8 << 2);
                            if l { let v = self.ld32(bus, addr); self.r[rt as usize] = v; self.excl = Some(addr); }
                            else if self.excl.is_some() { let v = self.r[rt as usize]; self.st32(bus, addr, v); self.r[rt2 as usize] = 0; self.excl = None; }
                            else { self.r[rt2 as usize] = 1; }
                            cost = 2;
                        } else if !p && u && !w {
                            let op3 = b >> 4 & 15;
                            if l && op3 <= 1 {
                                // TBB, TBH
                                let rm = b & 15;
                                let base = self.rr(rn);
                                let off = if op3 == 0 { let x = self.rr(rm); self.ld8(bus, base.wrapping_add(x)) as u32 } else { let x = self.rr(rm); self.ld16(bus, base.wrapping_add(x << 1)) as u32 };
                                self.pc = pc.wrapping_add(4).wrapping_add(off << 1);
                                cost = 4;
                            } else if op3 == 4 || op3 == 5 {
                                let addr = self.rr(rn);
                                if l {
                                    let v = if op3 == 4 { self.ld8(bus, addr) as u32 } else { self.ld16(bus, addr) as u32 };
                                    self.r[rt as usize] = v; self.excl = Some(addr);
                                } else if self.excl.is_some() {
                                    let v = self.r[rt as usize];
                                    if op3 == 4 { self.st8(bus, addr, v as u8); } else { self.st16(bus, addr, v as u16); }
                                    self.r[(b & 15) as usize] = 0; self.excl = None;
                                } else { self.r[(b & 15) as usize] = 1; }
                                cost = 2;
                            } else { self.undefined("unknown exclusive", hw1, hw2); }
                        } else {
                            // LDRD, STRD
                            let base = if rn == 15 { pc.wrapping_add(4) & !3 } else { self.r[rn as usize] };
                            let off = imm8 << 2;
                            let offset_addr = if u { base.wrapping_add(off) } else { base.wrapping_sub(off) };
                            let addr = if p { offset_addr } else { base };
                            if l {
                                let v1 = self.ld32(bus, addr); let v2 = self.ld32(bus, addr.wrapping_add(4));
                                self.r[rt as usize] = v1; self.r[rt2 as usize] = v2;
                            } else {
                                let (v1, v2) = (self.r[rt as usize], self.r[rt2 as usize]);
                                self.st32(bus, addr, v1); self.st32(bus, addr.wrapping_add(4), v2);
                            }
                            if w { self.r[rn as usize] = offset_addr; }
                            cost = 3;
                        }
                    }
                } else if a >> 9 & 3 == 1 {
                    // data processing, shifted register
                    let op = a >> 5 & 15; let s = a >> 4 & 1 != 0;
                    let imm5 = (b >> 12 & 7) << 2 | b >> 6 & 3;
                    let rd = b >> 8 & 15; let rm = b & 15; let ty = b >> 4 & 3;
                    let (op2, carry) = shift_imm_c(self.rr(rm), ty, imm5, self.c);
                    if op == 6 {
                        // PKHBT, PKHTB
                        let x = self.rr(rn);
                        let r = if b >> 5 & 1 == 0 { (op2 & 0xFFFF_0000) | (x & 0xFFFF) } else { let y = if imm5 == 0 { ((self.rr(rm) as i32) >> 31) as u32 } else { op2 }; (x & 0xFFFF_0000) | (y & 0xFFFF) };
                        let r = if b >> 5 & 1 == 0 { (x & 0xFFFF) | (op2 & 0xFFFF_0000) } else { r };
                        self.wr(rd, r);
                        return 1;
                    }
                    let compare = rd == 15 && s && matches!(op, 0 | 4 | 8 | 13);
                    let x = self.rr(rn);
                    match self.dp_op(op, x, op2, s, carry, rn == 15 && matches!(op, 2 | 3)) {
                        Some((r, _)) => { if !compare { if rd == 15 { self.undefined("write to pc by data processing", hw1, hw2); } else { self.wr(rd, r); } } }
                        None => self.undefined("unknown data processing", hw1, hw2),
                    }
                } else {
                    self.undefined("coprocessor instruction", hw1, hw2);
                }
            }
            2 => { // 11110
                if b & 0x8000 == 0 {
                    let i = a >> 10 & 1; let imm3 = b >> 12 & 7; let rd = b >> 8 & 15; let imm8 = b & 0xFF;
                    if a >> 9 & 1 == 0 {
                        // data processing, modified immediate
                        let op = a >> 5 & 15; let s = a >> 4 & 1 != 0;
                        let (imm, carry) = thumb_expand_imm_c(i << 11 | imm3 << 8 | imm8, self.c);
                        let compare = rd == 15 && s && matches!(op, 0 | 4 | 8 | 13);
                        let x = self.rr(rn);
                        match self.dp_op(op, x, imm, s, carry, rn == 15 && matches!(op, 2 | 3)) {
                            Some((r, _)) => { if !compare { if rd == 15 { self.undefined("write to pc by data processing", hw1, hw2); } else { self.wr(rd, r); } } }
                            None => self.undefined("unknown data processing", hw1, hw2),
                        }
                    } else {
                        // plain binary immediate
                        let op = a >> 4 & 31;
                        let imm12 = i << 11 | imm3 << 8 | imm8;
                        let lsb = imm3 << 2 | (b >> 6 & 3);
                        match op {
                            0 => { let base = if rn == 15 { pc.wrapping_add(4) & !3 } else { self.r[rn as usize] }; self.wr(rd, base.wrapping_add(imm12)); }
                            10 => { let base = if rn == 15 { pc.wrapping_add(4) & !3 } else { self.r[rn as usize] }; self.wr(rd, base.wrapping_sub(imm12)); }
                            4 => { let imm16 = (a & 15) << 12 | imm12; self.wr(rd, imm16); }
                            12 => { let imm16 = (a & 15) << 12 | imm12; let old = self.r[rd as usize]; self.wr(rd, old & 0xFFFF | imm16 << 16); }
                            16 | 18 | 24 | 26 => {
                                let unsigned = op >= 24; let sh = op >> 1 & 1;
                                let (x, _) = shift_imm_c(self.rr(rn), if sh == 1 { 2 } else { 0 }, lsb, false);
                                let bits = (b & 31) + if unsigned { 0 } else { 1 };
                                let (r, sat) = if unsigned { unsigned_sat(x as i32 as i64, bits) } else { signed_sat(x as i32 as i64, bits) };
                                if sat { self.q = true; }
                                self.wr(rd, r);
                            }
                            20 | 28 => {
                                let width = (b & 31) + 1;
                                if lsb + width > 32 { self.undefined("bad bit field", hw1, hw2); return 1; }
                                let x = self.rr(rn) >> lsb;
                                let mask = if width == 32 { !0 } else { (1u32 << width) - 1 };
                                let r = x & mask;
                                self.wr(rd, if op == 20 { sign_extend(r, width) } else { r });
                            }
                            22 => {
                                let msb = b & 31;
                                if msb < lsb { self.undefined("bad bit field", hw1, hw2); return 1; }
                                let width = msb - lsb + 1;
                                let mask = (if width == 32 { !0u32 } else { (1u32 << width) - 1 }) << lsb;
                                let src = if rn == 15 { 0 } else { self.r[rn as usize] };
                                let old = self.r[rd as usize];
                                self.wr(rd, old & !mask | (src << lsb) & mask);
                            }
                            _ => self.undefined("unknown plain immediate", hw1, hw2),
                        }
                    }
                } else {
                    // branches and miscellaneous control
                    let s = a >> 10 & 1; let j1 = b >> 13 & 1; let j2 = b >> 11 & 1; let imm11 = b & 0x7FF;
                    let t4 = || -> u32 {
                        let i1 = !(j1 ^ s) & 1; let i2 = !(j2 ^ s) & 1;
                        sign_extend(s << 24 | i1 << 23 | i2 << 22 | (a & 0x3FF) << 12 | imm11 << 1, 25)
                    };
                    if b & 0x5000 == 0 {
                        let cond = a >> 6 & 15;
                        if cond < 14 {
                            if self.cond_passed(cond) {
                                let off = sign_extend(s << 20 | j2 << 19 | j1 << 18 | (a & 0x3F) << 12 | imm11 << 1, 21);
                                self.pc = pc.wrapping_add(4).wrapping_add(off); cost = 3;
                            }
                        } else if a & 0xFFF0 == 0xF380 && b >> 12 == 8 {
                            // MSR
                            let v = self.rr(rn); let sysm = b & 0xFF;
                            self.msr(sysm, v);
                        } else if a == 0xF3EF && b >> 12 == 8 {
                            // MRS
                            let rd = b >> 8 & 15; let sysm = b & 0xFF;
                            let v = self.mrs(sysm); self.wr(rd, v);
                        } else if a == 0xF3AF && b >> 8 == 0x80 {
                            if b & 0xFF == 3 { self.sleeping = true; }
                        } else if a == 0xF3BF && b >> 8 == 0x8F {
                            if b & 0xF0 == 0x20 { self.excl = None; }
                        } else { self.undefined("unknown miscellaneous control", hw1, hw2); }
                    } else if b & 0x5000 == 0x1000 {
                        self.pc = pc.wrapping_add(4).wrapping_add(t4()); cost = 3;
                    } else if b & 0x5000 == 0x5000 {
                        self.r[14] = self.pc | 1;
                        self.pc = pc.wrapping_add(4).wrapping_add(t4()); cost = 3;
                    } else { self.undefined("unknown branch", hw1, hw2); }
                }
            }
            _ => { // 11111
                match a >> 9 {
                    0x7C => {
                        // single data item loads and stores
                        let size = a >> 5 & 3; let l = a >> 4 & 1 != 0; let signed = a >> 8 & 1 != 0;
                        let rt = b >> 12;
                        let (addr, wback): (u32, Option<u32>) = if rn == 15 && l {
                            let base = pc.wrapping_add(4) & !3;
                            (if a >> 7 & 1 != 0 { base.wrapping_add(b & 0xFFF) } else { base.wrapping_sub(b & 0xFFF) }, None)
                        } else if a >> 7 & 1 != 0 {
                            (self.rr(rn).wrapping_add(b & 0xFFF), None)
                        } else if b >> 11 & 1 != 0 {
                            let p = b >> 10 & 1 != 0; let u = b >> 9 & 1 != 0; let w = b >> 8 & 1 != 0; let imm8 = b & 0xFF;
                            let base = self.rr(rn);
                            let off = if u { base.wrapping_add(imm8) } else { base.wrapping_sub(imm8) };
                            (if p { off } else { base }, if w || !p { Some(off) } else { None })
                        } else if b >> 6 & 0x3F == 0 {
                            (self.rr(rn).wrapping_add(self.rr(b & 15) << (b >> 4 & 3)), None)
                        } else { self.undefined("unknown load/store", hw1, hw2); return 1; };
                        if l {
                            if rt == 15 && size != 2 { return 1; } // PLD, PLI hints
                            let v = match (size, signed) {
                                (0, false) => self.ld8(bus, addr) as u32,
                                (0, true) => self.ld8(bus, addr) as i8 as i32 as u32,
                                (1, false) => self.ld16(bus, addr) as u32,
                                (1, true) => self.ld16(bus, addr) as i16 as i32 as u32,
                                _ => self.ld32(bus, addr),
                            };
                            if let Some(w) = wback { self.r[rn as usize] = w; }
                            if rt == 15 { self.branch(bus, v); cost = 4; } else { self.r[rt as usize] = v; cost = 2; }
                        } else {
                            let v = self.rr(rt);
                            match size { 0 => self.st8(bus, addr, v as u8), 1 => self.st16(bus, addr, v as u16), _ => self.st32(bus, addr, v) }
                            if let Some(w) = wback { self.r[rn as usize] = w; }
                            cost = 2;
                        }
                    }
                    0x7D => {
                        // data processing, register (shifts, extends, miscellaneous) and the multiplies
                        if a & 0x100 == 0 {
                            let op1 = a >> 4 & 15; let rd = b >> 8 & 15; let op2 = b >> 4 & 15; let rm = b & 15;
                            if b >> 12 != 0xF { self.undefined("unknown register operation", hw1, hw2); return 1; }
                            if op1 & 8 == 0 {
                                if op2 == 0 {
                                    let ty = op1 >> 1 & 3; let s = op1 & 1 != 0;
                                    let (r, c) = shift_reg_c(self.rr(rn), ty, self.rr(rm) & 0xFF, self.c);
                                    if s { self.set_nz(r); self.c = c; }
                                    self.wr(rd, r);
                                } else if op2 & 8 != 0 {
                                    let rot = (op2 & 3) * 8;
                                    let x = self.rr(rm).rotate_right(rot);
                                    let add = if rn == 15 { 0 } else { self.r[rn as usize] };
                                    let r = match op1 {
                                        0 => (x as i16 as i32 as u32).wrapping_add(add),
                                        1 => (x & 0xFFFF).wrapping_add(add),
                                        4 => (x as i8 as i32 as u32).wrapping_add(add),
                                        5 => (x & 0xFF).wrapping_add(add),
                                        2 | 3 => {
                                            let lo = if op1 == 2 { x as i8 as i32 as u32 & 0xFFFF } else { x & 0xFF };
                                            let hi = if op1 == 2 { (x >> 16) as i8 as i32 as u32 & 0xFFFF } else { x >> 16 & 0xFF };
                                            ((hi.wrapping_add(add >> 16)) & 0xFFFF) << 16 | (lo.wrapping_add(add)) & 0xFFFF
                                        }
                                        _ => { self.undefined("unknown extend", hw1, hw2); return 1; }
                                    };
                                    self.wr(rd, r);
                                } else { self.undefined("parallel arithmetic", hw1, hw2); }
                            } else if op2 & 0xC == 8 {
                                let m = self.rr(rm);
                                match (op1 & 7, op2 & 3) {
                                    (0, 0) | (0, 1) | (0, 2) | (0, 3) => {
                                        // QADD, QDADD, QSUB, QDSUB (operand order: Rm, Rn)
                                        let x = m as i32 as i64; let y = self.rr(rn) as i32 as i64;
                                        let (y, s1) = if op2 & 1 != 0 { let (v, s) = signed_sat(2 * y, 32); (v as i32 as i64, s) } else { (y, false) };
                                        let (r, s2) = signed_sat(if op2 & 2 != 0 { x - y } else { x + y }, 32);
                                        if s1 || s2 { self.q = true; }
                                        self.wr(rd, r);
                                    }
                                    (1, 0) => self.wr(rd, m.swap_bytes()),
                                    (1, 1) => self.wr(rd, (m & 0xFF00_FF00) >> 8 | (m & 0x00FF_00FF) << 8),
                                    (1, 2) => self.wr(rd, m.reverse_bits()),
                                    (1, 3) => self.wr(rd, (m as u16).swap_bytes() as i16 as i32 as u32),
                                    (2, 0) => { // SEL
                                        let (x, y) = (self.rr(rn), m); let mut r = 0;
                                        for k in 0..4 { r |= (if self.ge >> k & 1 != 0 { x } else { y }) & (0xFF << (8 * k)); }
                                        self.wr(rd, r);
                                    }
                                    (3, 0) => self.wr(rd, m.leading_zeros()),
                                    _ => self.undefined("unknown miscellaneous operation", hw1, hw2),
                                }
                            } else { self.undefined("unknown register operation", hw1, hw2); }
                        } else if a & 0x80 == 0 {
                            // multiply, multiply accumulate, absolute difference
                            let op1 = a >> 4 & 7; let op2 = b >> 4 & 3; let ra = b >> 12; let rd = b >> 8 & 15; let rm = b & 15;
                            let (x, y) = (self.rr(rn), self.rr(rm));
                            match (op1, op2) {
                                (0, 0) => { let acc = if ra == 15 { 0 } else { self.r[ra as usize] }; self.wr(rd, x.wrapping_mul(y).wrapping_add(acc)); }
                                (0, 1) => { let acc = self.rr(ra); self.wr(rd, acc.wrapping_sub(x.wrapping_mul(y))); }
                                (1, _) => { // SMULxy, SMLAxy
                                    let hx = if op2 & 2 != 0 { (x >> 16) as i16 } else { x as i16 } as i32;
                                    let hy = if op2 & 1 != 0 { (y >> 16) as i16 } else { y as i16 } as i32;
                                    let p = (hx * hy) as i64 + if ra == 15 { 0 } else { self.r[ra as usize] as i32 as i64 };
                                    if p != p as i32 as i64 { self.q = true; }
                                    self.wr(rd, p as u32);
                                }
                                (3, _) => { // SMULWy, SMLAWy
                                    let hy = if op2 & 1 != 0 { (y >> 16) as i16 } else { y as i16 } as i64;
                                    let p = ((x as i32 as i64 * hy) >> 16) + if ra == 15 { 0 } else { self.r[ra as usize] as i32 as i64 };
                                    if p != p as i32 as i64 { self.q = true; }
                                    self.wr(rd, p as u32);
                                }
                                (5, 0) | (5, 1) => { // SMMUL, SMMLA (op2 bit 0 rounds)
                                    let acc = if ra == 15 { 0 } else { (self.r[ra as usize] as i32 as i64) << 32 };
                                    let p = x as i32 as i64 * y as i32 as i64 + acc + if op2 & 1 != 0 { 0x8000_0000 } else { 0 };
                                    self.wr(rd, (p >> 32) as u32);
                                }
                                (6, 0) | (6, 1) => { // SMMLS
                                    let acc = (self.rr(ra) as i32 as i64) << 32;
                                    let p = acc - x as i32 as i64 * y as i32 as i64 + if op2 & 1 != 0 { 0x8000_0000 } else { 0 };
                                    self.wr(rd, (p >> 32) as u32);
                                }
                                _ => self.undefined("unknown multiply", hw1, hw2),
                            }
                            cost = 2;
                        } else {
                            // long multiply and divide
                            let op1 = a >> 4 & 7; let op2 = b >> 4 & 15;
                            let rdlo = b >> 12; let rdhi = b >> 8 & 15; let rm = b & 15;
                            let (x, y) = (self.rr(rn), self.rr(rm));
                            match (op1, op2) {
                                (0, 0) => { let p = x as i32 as i64 * y as i32 as i64; self.r[rdlo as usize] = p as u32; self.r[rdhi as usize] = (p >> 32) as u32; cost = 2; }
                                (2, 0) => { let p = x as u64 * y as u64; self.r[rdlo as usize] = p as u32; self.r[rdhi as usize] = (p >> 32) as u32; cost = 2; }
                                (4, 0) => {
                                    let acc = (self.r[rdhi as usize] as u64) << 32 | self.r[rdlo as usize] as u64;
                                    let p = (x as i32 as i64 * y as i32 as i64).wrapping_add(acc as i64) as u64;
                                    self.r[rdlo as usize] = p as u32; self.r[rdhi as usize] = (p >> 32) as u32; cost = 2;
                                }
                                (6, 0) => {
                                    let acc = (self.r[rdhi as usize] as u64) << 32 | self.r[rdlo as usize] as u64;
                                    let p = (x as u64 * y as u64).wrapping_add(acc);
                                    self.r[rdlo as usize] = p as u32; self.r[rdhi as usize] = (p >> 32) as u32; cost = 2;
                                }
                                (6, 6) => {
                                    let p = x as u64 * y as u64 + self.r[rdlo as usize] as u64 + self.r[rdhi as usize] as u64;
                                    self.r[rdlo as usize] = p as u32; self.r[rdhi as usize] = (p >> 32) as u32; cost = 2;
                                }
                                (1, 15) => { let r = if y == 0 { 0 } else { (x as i32).wrapping_div(y as i32) as u32 }; self.wr(b >> 8 & 15, r); cost = 6; }
                                (3, 15) => { let r = if y == 0 { 0 } else { x / y }; self.wr(b >> 8 & 15, r); cost = 6; }
                                _ => self.undefined("unknown long multiply", hw1, hw2),
                            }
                        }
                    }
                    _ => self.undefined("coprocessor instruction", hw1, hw2),
                }
            }
        }
        cost
    }

    fn mrs(&self, sysm: u32) -> u32 {
        match sysm {
            0 => self.xpsr() & 0xF80F_0000,
            1 => self.xpsr() & 0xF800_01FF & 0xF800_0000 | self.xpsr() & 0x1FF,
            2 | 3 => if sysm == 3 { self.xpsr() } else { self.xpsr() & 0xFF00_FFFF },
            5 => self.ipsr,
            6 | 7 => self.xpsr() & 0x0700_FC00 | 1 << 24,
            8 => if self.spsel() { self.msp } else { self.r[13] },
            9 => if self.spsel() { self.r[13] } else { self.psp },
            16 => self.primask as u32,
            17 | 18 => self.basepri,
            19 => self.faultmask as u32,
            20 => self.control,
            _ => 0,
        }
    }
    fn msr(&mut self, sysm: u32, v: u32) {
        match sysm {
            0..=3 => self.set_apsr(v),
            8 => { if self.spsel() { self.msp = v; } else { self.r[13] = v; } }
            9 => { if self.spsel() { self.r[13] = v; } else { self.psp = v; } }
            16 => self.primask = v & 1 != 0,
            17 => self.basepri = v & 0xFF,
            18 => { let v = v & 0xFF; if v != 0 && (self.basepri == 0 || v < self.basepri) { self.basepri = v; } }
            19 => self.faultmask = v & 1 != 0,
            20 => {
                if !self.handler_mode() { let spsel = v & 2 != 0; self.set_stack_in_use(spsel); }
                self.control = self.control & !1 | v & 1;
            }
            _ => {}
        }
    }
}

/// A little-endian writer and reader for saving a machine's state.
pub struct Out(pub Vec<u8>);
impl Out {
    pub fn u8(&mut self, v: u8) { self.0.push(v); }
    pub fn u32(&mut self, v: u32) { self.0.extend(v.to_le_bytes()); }
    pub fn u64(&mut self, v: u64) { self.0.extend(v.to_le_bytes()); }
    pub fn bool(&mut self, v: bool) { self.0.push(v as u8); }
    pub fn bytes(&mut self, v: &[u8]) { self.u32(v.len() as u32); self.0.extend(v); }
}
pub struct In<'a>(pub &'a [u8]);
impl In<'_> {
    pub fn bytes_n(&mut self, n: usize) -> Option<&[u8]> { if self.0.len() < n { return None; } let (a, b) = self.0.split_at(n); self.0 = b; Some(a) }
    pub fn u8(&mut self) -> Option<u8> { Some(self.bytes_n(1)?[0]) }
    pub fn u32(&mut self) -> Option<u32> { Some(u32::from_le_bytes(self.bytes_n(4)?.try_into().ok()?)) }
    pub fn u64(&mut self) -> Option<u64> { Some(u64::from_le_bytes(self.bytes_n(8)?.try_into().ok()?)) }
    pub fn bool(&mut self) -> Option<bool> { Some(self.u8()? != 0) }
    pub fn bytes(&mut self) -> Option<&[u8]> { let n = self.u32()? as usize; self.bytes_n(n) }
}

impl Cpu {
    /// The processor's state for a snapshot (not a processor that has stopped on something unimplemented).
    pub fn save(&self, o: &mut Out) {
        for &x in &self.r[..15] { o.u32(x); }
        o.u32(self.pc);
        for b in [self.n, self.z, self.c, self.v, self.q, self.primask, self.faultmask, self.sleeping, self.pendsv, self.systick_pending, self.nmi_pending, self.svc_pending] { o.bool(b); }
        o.u8(self.ge); o.u8(self.itstate); o.u32(self.ipsr); o.u32(self.msp); o.u32(self.psp); o.u32(self.control); o.u32(self.basepri); o.u64(self.cycles);
        for w in self.nvic_enable.iter().chain(&self.nvic_pending).chain(&self.nvic_level) { o.u32(*w); }
        for &p in &self.nvic_prio { o.u8(p); }
        o.u64(self.active as u64); o.u64((self.active >> 64) as u64);
        o.u32(self.exc_stack.len() as u32); for &x in &self.exc_stack { o.u32(x); }
        o.u32(self.cur); o.u32(self.excl.map_or(0, |a| a | 1));
        for v in [self.vtor, self.aircr_group, self.ccr, self.scr, self.shcsr, self.cfsr, self.hfsr, self.mmfar, self.bfar, self.cpacr, self.st_ctrl, self.st_load, self.st_val] { o.u32(v); }
        o.bytes(&self.shpr);
    }
    pub fn load(&mut self, i: &mut In) -> Option<()> {
        let mut c = Cpu::new();
        for x in c.r[..15].iter_mut() { *x = i.u32()?; }
        c.pc = i.u32()?;
        c.n = i.bool()?; c.z = i.bool()?; c.c = i.bool()?; c.v = i.bool()?; c.q = i.bool()?; c.primask = i.bool()?; c.faultmask = i.bool()?; c.sleeping = i.bool()?;
        c.pendsv = i.bool()?; c.systick_pending = i.bool()?; c.nmi_pending = i.bool()?; c.svc_pending = i.bool()?;
        c.ge = i.u8()?; c.itstate = i.u8()?; c.ipsr = i.u32()?; c.msp = i.u32()?; c.psp = i.u32()?; c.control = i.u32()?; c.basepri = i.u32()?; c.cycles = i.u64()?;
        for w in c.nvic_enable.iter_mut().chain(c.nvic_pending.iter_mut()).chain(c.nvic_level.iter_mut()) { *w = i.u32()?; }
        for p in c.nvic_prio.iter_mut() { *p = i.u8()?; }
        let (lo, hi) = (i.u64()?, i.u64()?); c.active = lo as u128 | (hi as u128) << 64;
        let n = i.u32()? as usize; if n > 64 { return None; } for _ in 0..n { c.exc_stack.push(i.u32()?); }
        c.cur = i.u32()?; let e = i.u32()?; c.excl = if e == 0 { None } else { Some(e & !1) };
        c.vtor = i.u32()?; c.aircr_group = i.u32()?; c.ccr = i.u32()?; c.scr = i.u32()?; c.shcsr = i.u32()?; c.cfsr = i.u32()?; c.hfsr = i.u32()?;
        c.mmfar = i.u32()?; c.bfar = i.u32()?; c.cpacr = i.u32()?; c.st_ctrl = i.u32()?; c.st_load = i.u32()?; c.st_val = i.u32()?;
        let s = i.bytes()?; if s.len() != 12 { return None; } c.shpr.copy_from_slice(s);
        *self = c;
        Some(())
    }
}
