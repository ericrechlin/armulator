// ARM926EJ-S (ARMv5TEJ) interpreter: ARM and Thumb state, banked registers, the
// CP15 registers the firmware touches.  No MMU: the firmware identity-maps everything it uses.
use crate::state::{R, W};

/// What the processor needs from the machine around it: memory, and a note that it is waiting for an interrupt.
pub trait Bus {
    fn read8(&mut self, a: u32) -> u8;
    fn read16(&mut self, a: u32) -> u16;
    fn read32(&mut self, a: u32) -> u32;
    fn write8(&mut self, a: u32, v: u8);
    fn write16(&mut self, a: u32, v: u16);
    fn write32(&mut self, a: u32, v: u32);
    /// The program stopped the clock until the next interrupt (wait for interrupt).
    fn wait_for_interrupt(&mut self) {}
}

pub const MODE_USR: u32 = 0x10;
pub const MODE_FIQ: u32 = 0x11;
pub const MODE_IRQ: u32 = 0x12;
pub const MODE_SVC: u32 = 0x13;
pub const MODE_ABT: u32 = 0x17;
pub const MODE_UND: u32 = 0x1B;
pub const MODE_SYS: u32 = 0x1F;
const F_N: u32 = 1 << 31;
const F_Z: u32 = 1 << 30;
const F_C: u32 = 1 << 29;
const F_V: u32 = 1 << 28;
const T_BIT: u32 = 1 << 5;
const I_BIT: u32 = 1 << 7;

fn bank_of(mode: u32) -> usize {
    match mode & 0x1F {
        MODE_FIQ => 1,
        MODE_IRQ => 2,
        MODE_SVC => 3,
        MODE_ABT => 4,
        MODE_UND => 5,
        _ => 0,
    }
}

pub struct Cpu {
    /// r0..r14 of the current mode. The sixteenth cell is no register: an instruction that names r15 where the
    /// architecture does not allow it (its result is unpredictable there) reads and writes that cell, and the core
    /// goes on, as a processor does. It is not saved.
    pub r: [u32; 16],
    pub pc: u32,      // address of the instruction being executed / to execute
    pub cpsr: u32,
    spsr: [u32; 6],
    bank_sp: [u32; 6],
    bank_lr: [u32; 6],
    fiq_hi: [u32; 5],
    usr_hi: [u32; 5],
    pub cp15_ctrl: u32,
    pub cp15_ttb: u32,
    pub cp15_dac: u32,
    pub cp15_misc: [u32; 16],
    pub wfi: bool,
    pub undef_count: u32,
    pub last_undef: u32,
}

#[inline]
fn add_flags(a: u32, b: u32, c: u32) -> (u32, u32) {
    let s = a as u64 + b as u64 + c as u64;
    let r = s as u32;
    let mut f = r & F_N;
    if r == 0 { f |= F_Z; }
    if s > 0xFFFF_FFFF { f |= F_C; }
    if (!(a ^ b) & (a ^ r)) >> 31 != 0 { f |= F_V; }
    (r, f)
}
#[inline]
fn sub_flags(a: u32, b: u32, c: u32) -> (u32, u32) {
    // a - b - (1 - c)
    add_flags(a, !b, c)
}

impl Cpu {
    pub fn new() -> Cpu {
        Cpu {
            r: [0; 16], pc: 0, cpsr: 0xD3, spsr: [0; 6], bank_sp: [0; 6], bank_lr: [0; 6],
            fiq_hi: [0; 5], usr_hi: [0; 5], cp15_ctrl: 0x0009_0078, cp15_ttb: 0, cp15_dac: 0,
            cp15_misc: [0; 16], wfi: false, undef_count: 0, last_undef: 0,
        }
    }
    pub fn save(&self, w: &mut W) {
        w.words(&self.r[..15]); w.u32(self.pc); w.u32(self.cpsr);
        w.words(&self.spsr); w.words(&self.bank_sp); w.words(&self.bank_lr); w.words(&self.fiq_hi); w.words(&self.usr_hi);
        w.u32(self.cp15_ctrl); w.u32(self.cp15_ttb); w.u32(self.cp15_dac); w.words(&self.cp15_misc);
        w.u8(self.wfi as u8); w.u32(self.undef_count); w.u32(self.last_undef);
    }
    pub fn load(&mut self, r: &mut R) -> Result<(), String> {
        fn fill<const N: usize>(dst: &mut [u32; N], v: Vec<u32>) -> Result<(), String> {
            if v.len() != N { return Err("saved state does not fit".into()); } dst.copy_from_slice(&v); Ok(())
        }
        let mut regs = [0u32; 15]; fill(&mut regs, r.words()?)?; self.r[..15].copy_from_slice(&regs); self.pc = r.u32()?; self.cpsr = r.u32()?;
        fill(&mut self.spsr, r.words()?)?; fill(&mut self.bank_sp, r.words()?)?; fill(&mut self.bank_lr, r.words()?)?;
        fill(&mut self.fiq_hi, r.words()?)?; fill(&mut self.usr_hi, r.words()?)?;
        self.cp15_ctrl = r.u32()?; self.cp15_ttb = r.u32()?; self.cp15_dac = r.u32()?; fill(&mut self.cp15_misc, r.words()?)?;
        self.wfi = r.u8()? != 0; self.undef_count = r.u32()?; self.last_undef = r.u32()?;
        Ok(())
    }
    #[inline] pub fn thumb(&self) -> bool { self.cpsr & T_BIT != 0 }
    pub fn irq_masked(&self) -> bool { self.cpsr & I_BIT != 0 }

    pub fn set_cpsr(&mut self, new: u32) {
        let old_mode = self.cpsr & 0x1F;
        let new_mode = new & 0x1F;
        if old_mode != new_mode { self.switch_mode(old_mode, new_mode); }
        self.cpsr = new;
    }
    fn switch_mode(&mut self, old: u32, new: u32) {
        let (ob, nb) = (bank_of(old), bank_of(new));
        if ob == nb { return; }
        self.bank_sp[ob] = self.r[13];
        self.bank_lr[ob] = self.r[14];
        if ob == 1 { self.fiq_hi.copy_from_slice(&self.r[8..13]); self.r[8..13].copy_from_slice(&self.usr_hi); }
        if nb == 1 { self.usr_hi.copy_from_slice(&self.r[8..13]); self.r[8..13].copy_from_slice(&self.fiq_hi); }
        self.r[13] = self.bank_sp[nb];
        self.r[14] = self.bank_lr[nb];
    }
    fn spsr_get(&self) -> u32 { let b = bank_of(self.cpsr); if b == 0 { self.cpsr } else { self.spsr[b] } }
    fn spsr_set(&mut self, v: u32) { let b = bank_of(self.cpsr); if b != 0 { self.spsr[b] = v; } }
    fn restore_spsr(&mut self) { let s = self.spsr_get(); self.set_cpsr(s); }

    /// Enter an exception: mode, vector offset, value for LR.
    pub fn exception(&mut self, mode: u32, vec: u32, lr: u32) {
        let old = self.cpsr;
        let nb = bank_of(mode);
        self.set_cpsr((old & !0x3F) | mode | I_BIT);
        self.spsr[nb] = old;
        self.r[14] = lr;
        self.pc = 0xFFFF_0000 + vec;
    }
    /// Take the interrupt the way the harness does: straight to the handler address.
    pub fn irq_to(&mut self, target: u32) {
        let old = self.cpsr;
        let ret = self.pc.wrapping_add(4);
        self.set_cpsr((old & !0x3F) | MODE_IRQ | I_BIT);
        self.spsr[2] = old;
        self.r[14] = ret;
        self.branch_ex(target);
    }

    #[inline] fn rd(&self, n: u32, pc_off: u32) -> u32 { if n == 15 { self.pc.wrapping_add(pc_off) } else { self.r[n as usize] } }
    #[inline] fn cond(&self, c: u32) -> bool {
        let f = self.cpsr;
        let (n, z, cy, v) = (f & F_N != 0, f & F_Z != 0, f & F_C != 0, f & F_V != 0);
        match c {
            0 => z, 1 => !z, 2 => cy, 3 => !cy, 4 => n, 5 => !n, 6 => v, 7 => !v,
            8 => cy && !z, 9 => !cy || z, 10 => n == v, 11 => n != v,
            12 => !z && n == v, 13 => z || n != v, _ => true,
        }
    }
    /// Branch and exchange: bit 0 selects Thumb.
    pub fn branch_ex(&mut self, t: u32) {
        if t & 1 != 0 { self.cpsr |= T_BIT; self.pc = t & !1; } else { self.cpsr &= !T_BIT; self.pc = t & !3; }
    }
    /// Jump keeping the current state (ARM: word aligned).
    #[inline] fn jump(&mut self, t: u32) { self.pc = if self.thumb() { t & !1 } else { t & !3 }; }
    /// Write to a register; writing r15 branches (interworking only where `ex`).
    #[inline] fn wr(&mut self, n: u32, v: u32) { if n == 15 { self.jump(v) } else { self.r[n as usize] = v } }

    pub fn step<B: Bus>(&mut self, bus: &mut B) {
        if self.thumb() { self.step_thumb(bus) } else { self.step_arm(bus) }
    }

    // ------------------------------------------------------------------ ARM
    fn shift_imm(&self, v: u32, ty: u32, amt: u32) -> (u32, bool) {
        let c = self.cpsr & F_C != 0;
        match ty {
            0 => if amt == 0 { (v, c) } else { (v << amt, (v >> (32 - amt)) & 1 != 0) },
            1 => if amt == 0 { (0, v >> 31 != 0) } else { (v >> amt, (v >> (amt - 1)) & 1 != 0) },
            2 => if amt == 0 { (((v as i32) >> 31) as u32, v >> 31 != 0) } else { (((v as i32) >> amt) as u32, (v >> (amt - 1)) & 1 != 0) },
            _ => if amt == 0 { ((v >> 1) | ((c as u32) << 31), v & 1 != 0) } else { (v.rotate_right(amt), (v >> (amt - 1)) & 1 != 0) },
        }
    }
    fn shift_reg(&self, v: u32, ty: u32, amt: u32) -> (u32, bool) {
        let c = self.cpsr & F_C != 0;
        let a = amt & 0xFF;
        if a == 0 { return (v, c); }
        match ty {
            0 => if a < 32 { (v << a, (v >> (32 - a)) & 1 != 0) } else if a == 32 { (0, v & 1 != 0) } else { (0, false) },
            1 => if a < 32 { (v >> a, (v >> (a - 1)) & 1 != 0) } else if a == 32 { (0, v >> 31 != 0) } else { (0, false) },
            2 => if a < 32 { (((v as i32) >> a) as u32, (v >> (a - 1)) & 1 != 0) } else { (((v as i32) >> 31) as u32, v >> 31 != 0) },
            _ => { let r = a & 31; if r == 0 { (v, v >> 31 != 0) } else { (v.rotate_right(r), (v >> (r - 1)) & 1 != 0) } }
        }
    }
    #[inline] fn set_nz(&mut self, r: u32) { self.cpsr = (self.cpsr & !(F_N | F_Z)) | (r & F_N) | if r == 0 { F_Z } else { 0 }; }

    fn dp(&mut self, op: u32, s: bool, rd: u32, a: u32, b: u32, shc: bool) {
        let cin = (self.cpsr & F_C != 0) as u32;
        let (res, fl, logical): (u32, u32, bool) = match op {
            0 | 8 => (a & b, 0, true),
            1 | 9 => (a ^ b, 0, true),
            2 | 10 => { let (r, f) = sub_flags(a, b, 1); (r, f, false) }
            3 => { let (r, f) = sub_flags(b, a, 1); (r, f, false) }
            4 | 11 => { let (r, f) = add_flags(a, b, 0); (r, f, false) }
            5 => { let (r, f) = add_flags(a, b, cin); (r, f, false) }
            6 => { let (r, f) = sub_flags(a, b, cin); (r, f, false) }
            7 => { let (r, f) = sub_flags(b, a, cin); (r, f, false) }
            12 => (a | b, 0, true),
            13 => (b, 0, true),
            14 => (a & !b, 0, true),
            _ => (!b, 0, true),
        };
        let test = (8..=11).contains(&op);
        if s || test {
            if rd == 15 && !test { self.restore_spsr_keep(res); return; }
            if logical { self.set_nz(res); self.cpsr = (self.cpsr & !F_C) | if shc { F_C } else { 0 }; }
            else { self.cpsr = (self.cpsr & 0x0FFF_FFFF) | fl; }
        }
        if !test { self.wr(rd, res); }
    }
    fn restore_spsr_keep(&mut self, res: u32) { self.restore_spsr(); self.jump(res); }

    fn step_arm<B: Bus>(&mut self, bus: &mut B) {
        let pc = self.pc;
        let i = bus.read32(pc);
        let cond = i >> 28;
        self.pc = pc.wrapping_add(4);               // next instruction; reads of r15 use pc+8
        if cond == 0xF {
            let p8 = pc.wrapping_add(8);
            if (i >> 25) & 7 == 5 {                 // BLX immediate
                let off = (((i << 8) as i32) >> 6) as u32 | ((i >> 23) & 2);
                self.r[14] = pc.wrapping_add(4);
                self.branch_ex(p8.wrapping_add(off) | 1);
            }
            return;                                 // PLD and the rest: no effect
        }
        if !self.cond(cond) { return; }
        match (i >> 25) & 7 {
            0 => {
                if i & 0x90 == 0x90 {
                    if i & 0x60 == 0 { self.arm_mul_swp(i, bus); } else { self.arm_halfword(i, pc, bus); }
                } else if i & 0x0190_0000 == 0x0100_0000 {
                    self.arm_misc(i, pc, bus);
                } else {
                    self.arm_dp_reg(i, pc);
                }
            }
            1 => {
                if i & 0x01B0_0000 == 0x0120_0000 { let imm = (i & 0xFF).rotate_right(((i >> 8) & 0xF) * 2); self.arm_msr_val(i, imm); return; }
                if i & 0x0190_0000 == 0x0100_0000 { return; }
                let imm = (i & 0xFF).rotate_right(((i >> 8) & 0xF) * 2);
                let shc = if (i >> 8) & 0xF == 0 { self.cpsr & F_C != 0 } else { imm >> 31 != 0 };
                let rn = (i >> 16) & 15;
                let a = self.rd(rn, 4);
                self.dp((i >> 21) & 15, i & (1 << 20) != 0, (i >> 12) & 15, a, imm, shc);
            }
            2 | 3 => self.arm_ldst(i, pc, bus),
            4 => self.arm_block(i, pc, bus),
            5 => {
                let off = (((i << 8) as i32) >> 6) as u32;
                if i & (1 << 24) != 0 { self.r[14] = pc.wrapping_add(4); }
                self.pc = pc.wrapping_add(8).wrapping_add(off);
            }
            6 => {}                                  // LDC/STC: no coprocessors besides CP15
            _ => {
                if i & (1 << 24) != 0 {              // SWI
                    self.exception(MODE_SVC, 0x08, pc.wrapping_add(4));
                } else if (i >> 8) & 15 == 15 && i & 0x10 != 0 {
                    self.cp15(i, bus);
                }
            }
        }
    }
    fn arm_dp_reg(&mut self, i: u32, _pc: u32) {
        let rm = i & 15; let ty = (i >> 5) & 3; let rn = (i >> 16) & 15;
        let (b, shc, a);
        if i & 0x10 == 0 {
            let amt = (i >> 7) & 31;
            let v = self.rd(rm, 4);
            let (r, c) = self.shift_imm(v, ty, amt);
            b = r; shc = c; a = self.rd(rn, 4);
        } else {
            let v = self.rd(rm, 8);
            let amt = self.r[((i >> 8) & 15) as usize];
            let (r, c) = self.shift_reg(v, ty, amt);
            b = r; shc = c; a = self.rd(rn, 8);
        }
        self.dp((i >> 21) & 15, i & (1 << 20) != 0, (i >> 12) & 15, a, b, shc);
    }
    fn arm_msr_val(&mut self, i: u32, v: u32) {
        let mut mask = 0u32;
        if i & (1 << 19) != 0 { mask |= 0xFF00_0000; }
        if i & (1 << 18) != 0 { mask |= 0x00FF_0000; }
        if i & (1 << 17) != 0 { mask |= 0x0000_FF00; }
        if i & (1 << 16) != 0 { mask |= 0x0000_00FF; }
        if i & (1 << 22) != 0 {
            let old = self.spsr_get();
            self.spsr_set((old & !mask) | (v & mask));
        } else {
            if self.cpsr & 0x1F == MODE_USR { mask &= 0xFF00_0000; }
            mask &= !T_BIT;
            let n = (self.cpsr & !mask) | (v & mask);
            self.set_cpsr(n);
        }
    }
    fn arm_misc<B: Bus>(&mut self, i: u32, pc: u32, bus: &mut B) {
        let _ = bus;
        let top = i & 0x0FF0_0000;
        let lo = i & 0xF0;
        if lo == 0 {
            if i & 0x0FBF_0FFF == 0x010F_0000 {                       // MRS
                let v = if i & (1 << 22) != 0 { self.spsr_get() } else { self.cpsr };
                self.wr((i >> 12) & 15, v);
            } else if i & 0x0FB0_0FF0 == 0x0120_0000 {                // MSR reg
                let v = self.rd(i & 15, 4);
                self.arm_msr_val(i, v);
            }
            return;
        }
        match lo {
            0x10 => {
                if top == 0x0120_0000 && i & 0x000F_FF00 == 0x000F_FF00 { let t = self.rd(i & 15, 4); self.branch_ex(t); }       // BX
                else if top == 0x0160_0000 { let v = self.rd(i & 15, 4); self.wr((i >> 12) & 15, v.leading_zeros()); }              // CLZ
            }
            0x30 => { if top == 0x0120_0000 { let t = self.rd(i & 15, 4); self.r[14] = pc.wrapping_add(4); self.branch_ex(t); } }  // BLX reg
            0x70 => { if top == 0x0120_0000 { self.exception(MODE_ABT, 0x0C, pc.wrapping_add(4)); } }                           // BKPT: prefetch abort
            0x50 => {                                                                                                             // QADD QSUB QDADD QDSUB
                let m = self.rd(i & 15, 4) as i32; let n = self.rd((i >> 16) & 15, 4) as i32;
                let mut q = false;
                let sat = |x: i64, q: &mut bool| -> i32 { if x > i32::MAX as i64 { *q = true; i32::MAX } else if x < i32::MIN as i64 { *q = true; i32::MIN } else { x as i32 } };
                let r = match (i >> 21) & 3 {
                    0 => sat(m as i64 + n as i64, &mut q),
                    1 => sat(m as i64 - n as i64, &mut q),
                    2 => { let d = sat(n as i64 * 2, &mut q); sat(m as i64 + d as i64, &mut q) }
                    _ => { let d = sat(n as i64 * 2, &mut q); sat(m as i64 - d as i64, &mut q) }
                };
                if q { self.cpsr |= 1 << 27; }
                self.wr((i >> 12) & 15, r as u32);
            }
            _ => {
                if i & 0x0F90_0090 == 0x0100_0080 {                      // SMLAxy SMLAWy SMULWy SMLALxy SMULxy
                    let rm = self.rd(i & 15, 4); let rs = self.rd((i >> 8) & 15, 4);
                    let rn_acc = self.rd((i >> 12) & 15, 4);
                    let x = i & 0x20 != 0; let y = i & 0x40 != 0;
                    let half = |v: u32, hi: bool| -> i32 { if hi { (v >> 16) as i16 as i32 } else { v as i16 as i32 } };
                    let rd = (i >> 16) & 15;
                    match (i >> 21) & 3 {
                        0 => { let p = half(rm, x) * half(rs, y); let r = p as i64 + rn_acc as i32 as i64; if r != r as i32 as i64 { self.cpsr |= 1 << 27; } self.wr(rd, r as u32); }
                        1 => { let p = ((rm as i32 as i64) * (half(rs, y) as i64)) >> 16;
                               if !x { let r = p + rn_acc as i32 as i64; if r != r as i32 as i64 { self.cpsr |= 1 << 27; } self.wr(rd, r as u32); }
                               else { self.wr(rd, p as u32); } }
                        2 => { let p = (half(rm, x) * half(rs, y)) as i64; let rdlo = (i >> 12) & 15;
                               let acc = ((self.r[rd as usize] as u64) << 32 | self.r[rdlo as usize] as u64) as i64;
                               let r = acc.wrapping_add(p); self.r[rdlo as usize] = r as u32; self.r[rd as usize] = (r >> 32) as u32; }
                        _ => { let p = half(rm, x) * half(rs, y); self.wr(rd, p as u32); }
                    }
                } else {
                    self.undef(pc);
                }
            }
        }
    }
    fn undef(&mut self, pc: u32) {
        self.undef_count += 1; self.last_undef = pc;
        self.exception(MODE_UND, 0x04, pc.wrapping_add(4));
    }
    fn arm_mul_swp<B: Bus>(&mut self, i: u32, bus: &mut B) {
        if i & 0x0100_0000 != 0 {                                         // SWP/SWPB
            let rn = self.r[((i >> 16) & 15) as usize]; let rm = self.rd(i & 15, 4);
            if i & (1 << 22) != 0 { let o = bus.read8(rn); bus.write8(rn, rm as u8); self.wr((i >> 12) & 15, o as u32); }
            else { let o = bus.read32(rn & !3).rotate_right((rn & 3) * 8); bus.write32(rn & !3, rm); self.wr((i >> 12) & 15, o); }
            return;
        }
        let rm = self.rd(i & 15, 4) as u64; let rs = self.rd((i >> 8) & 15, 4) as u64;
        let s = i & (1 << 20) != 0;
        let rd = (i >> 16) & 15; let rn = (i >> 12) & 15;
        match (i >> 21) & 7 {
            0 => { let r = (rm * rs) as u32; if s { self.set_nz(r); } self.wr(rd, r); }
            1 => { let r = (rm * rs).wrapping_add(self.rd(rn, 4) as u64) as u32; if s { self.set_nz(r); } self.wr(rd, r); }
            4 | 5 | 6 | 7 => {
                let signed = i & (1 << 22) != 0; let acc = i & (1 << 21) != 0;
                let p: u64 = if signed { ((rm as u32 as i32 as i64) * (rs as u32 as i32 as i64)) as u64 } else { rm * rs };
                let p = if acc { p.wrapping_add(((self.r[rd as usize] as u64) << 32) | self.r[rn as usize] as u64) } else { p };
                self.r[rn as usize] = p as u32; self.r[rd as usize] = (p >> 32) as u32;
                if s { self.cpsr = (self.cpsr & !(F_N | F_Z)) | if p == 0 { F_Z } else { 0 } | ((p >> 63) as u32) << 31; }
            }
            _ => {}
        }
    }
    fn arm_halfword<B: Bus>(&mut self, i: u32, pc: u32, bus: &mut B) {
        let rn = (i >> 16) & 15; let rd = (i >> 12) & 15;
        let off = if i & (1 << 22) != 0 { ((i >> 4) & 0xF0) | (i & 0xF) } else { self.rd(i & 15, 4) };
        let p = i & (1 << 24) != 0; let u = i & (1 << 23) != 0; let w = i & (1 << 21) != 0; let l = i & (1 << 20) != 0;
        let base = self.rd(rn, 4);
        let off_addr = if u { base.wrapping_add(off) } else { base.wrapping_sub(off) };
        let addr = if p { off_addr } else { base };
        let sh = (i >> 5) & 3;
        if l {
            let v = match sh {
                1 => bus.read16(addr & !1) as u32,
                2 => bus.read8(addr) as i8 as i32 as u32,
                _ => bus.read16(addr & !1) as i16 as i32 as u32,
            };
            if !p || w { if rn != rd { self.r[rn as usize] = off_addr; } }
            self.wr(rd, v);
        } else if sh == 1 {
            let v = self.rd(rd, 4) as u16;
            bus.write16(addr & !1, v);
            if !p || w { self.r[rn as usize] = off_addr; }
        } else {
            // LDRD (sh==2) / STRD (sh==3)
            if sh == 2 {
                let a = addr & !3; let lo = bus.read32(a); let hi = bus.read32(a + 4);
                if !p || w { self.r[rn as usize] = off_addr; }
                self.r[rd as usize] = lo; if rd + 1 < 15 { self.r[(rd + 1) as usize] = hi; }
            } else {
                // (r15 has no register after it: unpredictable, and here r15 again)
                let a = addr & !3; let lo = self.rd(rd, 4); let hi = self.rd((rd + 1).min(15), 4);
                bus.write32(a, lo); bus.write32(a + 4, hi);
                if !p || w { self.r[rn as usize] = off_addr; }
            }
        }
        let _ = pc;
    }
    fn arm_ldst<B: Bus>(&mut self, i: u32, pc: u32, bus: &mut B) {
        let _ = pc;
        if i & (1 << 25) != 0 && i & 0x10 != 0 { self.undef(pc); return; }
        let rn = (i >> 16) & 15; let rd = (i >> 12) & 15;
        let p = i & (1 << 24) != 0; let u = i & (1 << 23) != 0; let b = i & (1 << 22) != 0; let w = i & (1 << 21) != 0; let l = i & (1 << 20) != 0;
        let off = if i & (1 << 25) == 0 { i & 0xFFF } else {
            let v = self.rd(i & 15, 4);
            self.shift_imm(v, (i >> 5) & 3, (i >> 7) & 31).0
        };
        let base = self.rd(rn, 4);
        let off_addr = if u { base.wrapping_add(off) } else { base.wrapping_sub(off) };
        let addr = if p { off_addr } else { base };
        if l {
            let v = if b { bus.read8(addr) as u32 } else { bus.read32(addr & !3).rotate_right((addr & 3) * 8) };
            if !p || w { if rn != rd { self.r[rn as usize] = off_addr; } }
            if rd == 15 { self.branch_ex(v); } else { self.r[rd as usize] = v; }
        } else {
            let v = self.rd(rd, 4);
            if b { bus.write8(addr, v as u8); } else { bus.write32(addr & !3, v); }
            if !p || w { self.r[rn as usize] = off_addr; }
        }
    }
    fn arm_block<B: Bus>(&mut self, i: u32, pc: u32, bus: &mut B) {
        let rn = (i >> 16) & 15; let list = i & 0xFFFF;
        let p = i & (1 << 24) != 0; let u = i & (1 << 23) != 0; let s = i & (1 << 22) != 0; let w = i & (1 << 21) != 0; let l = i & (1 << 20) != 0;
        let n = list.count_ones();
        let base = self.r[rn as usize];
        let start = if u { if p { base.wrapping_add(4) } else { base } } else if p { base.wrapping_sub(4 * n) } else { base.wrapping_sub(4 * n).wrapping_add(4) };
        let wb = if u { base.wrapping_add(4 * n) } else { base.wrapping_sub(4 * n) };
        let user_bank = s && !(l && list & 0x8000 != 0);
        let mut addr = start & !3;
        let saved_mode = self.cpsr;
        if user_bank { let c = (self.cpsr & !0x1F) | MODE_USR; self.set_cpsr(c); }
        if l {
            if w && !user_bank { self.r[rn as usize] = wb; }
            for k in 0..16u32 {
                if list & (1 << k) != 0 {
                    let v = bus.read32(addr); addr = addr.wrapping_add(4);
                    if k == 15 { if s { self.restore_spsr(); self.jump(v); } else { self.branch_ex(v); } } else { self.r[k as usize] = v; }
                }
            }
        } else {
            let first = list.trailing_zeros();
            for k in 0..16u32 {
                if list & (1 << k) != 0 {
                    let v = if k == 15 { pc.wrapping_add(8) } else if k == rn && w && k != first { wb } else { self.r[k as usize] };
                    bus.write32(addr, v); addr = addr.wrapping_add(4);
                }
            }
            if w && !user_bank { self.r[rn as usize] = wb; }
        }
        if user_bank { self.set_cpsr(saved_mode); }
        let _ = saved_mode;
    }
    fn cp15<B: Bus>(&mut self, i: u32, bus: &mut B) {
        let l = i & (1 << 20) != 0; let rd = (i >> 12) & 15;
        let op1 = (i >> 21) & 7; let crn = (i >> 16) & 15; let crm = i & 15; let op2 = (i >> 5) & 7;
        let _ = op1;
        if l {
            let v: u32 = match (crn, crm, op2) {
                (0, 0, 0) => 0x4106_9265,
                (0, 0, 1) => 0x1D11_2152,
                (1, 0, 0) => self.cp15_ctrl,
                (2, 0, 0) => self.cp15_ttb,
                (3, 0, 0) => self.cp15_dac,
                (7, 14, 3) | (7, 10, 3) => 0x4000_0000,      // test and clean: nothing dirty -> Z set
                _ => self.cp15_misc[(crn & 15) as usize],
            };
            if rd == 15 { self.cpsr = (self.cpsr & 0x0FFF_FFFF) | (v & 0xF000_0000); } else { self.r[rd as usize] = v; }
        } else {
            let v = self.rd(rd, 4);
            match (crn, crm, op2) {
                (1, 0, 0) => self.cp15_ctrl = v,
                (2, 0, 0) => self.cp15_ttb = v,
                (3, 0, 0) => self.cp15_dac = v,
                (7, 0, 4) => { self.wfi = true; bus.wait_for_interrupt(); }
                (7, _, _) => {}
                _ => self.cp15_misc[(crn & 15) as usize] = v,
            }
        }
    }

    // ---------------------------------------------------------------- Thumb
    fn step_thumb<B: Bus>(&mut self, bus: &mut B) {
        let pc = self.pc;
        let i = bus.read16(pc) as u32;
        let p4 = pc.wrapping_add(4);
        self.pc = pc.wrapping_add(2);
        let rl = |s: &Cpu, n: u32| s.r[n as usize];
        match i >> 11 {
            0 | 1 | 2 => {                                        // shift by immediate
                let (rd, rs, amt) = (i & 7, (i >> 3) & 7, (i >> 6) & 31);
                let ty = i >> 11;
                let v = rl(self, rs);
                let (r, c) = self.shift_imm(v, ty, amt);
                self.r[rd as usize] = r; self.set_nz(r); self.cpsr = (self.cpsr & !F_C) | if c { F_C } else { 0 };
            }
            3 => {                                                // add/sub
                let (rd, rs) = (i & 7, (i >> 3) & 7);
                let b = if i & 0x400 != 0 { (i >> 6) & 7 } else { rl(self, (i >> 6) & 7) };
                let a = rl(self, rs);
                let (r, f) = if i & 0x200 != 0 { sub_flags(a, b, 1) } else { add_flags(a, b, 0) };
                self.r[rd as usize] = r; self.cpsr = (self.cpsr & 0x0FFF_FFFF) | f;
            }
            4 => { let rd = (i >> 8) & 7; self.r[rd as usize] = i & 0xFF; let v = i & 0xFF; self.set_nz(v); }
            5 => { let rd = ((i >> 8) & 7) as usize; let (_, f) = sub_flags(self.r[rd], i & 0xFF, 1); self.cpsr = (self.cpsr & 0x0FFF_FFFF) | f; }
            6 => { let rd = ((i >> 8) & 7) as usize; let (r, f) = add_flags(self.r[rd], i & 0xFF, 0); self.r[rd] = r; self.cpsr = (self.cpsr & 0x0FFF_FFFF) | f; }
            7 => { let rd = ((i >> 8) & 7) as usize; let (r, f) = sub_flags(self.r[rd], i & 0xFF, 1); self.r[rd] = r; self.cpsr = (self.cpsr & 0x0FFF_FFFF) | f; }
            8 => {
                if i & 0x400 == 0 { self.thumb_alu(i); }
                else {                                            // hi register ops / BX
                    let rd = (i & 7) | ((i >> 4) & 8); let rs = (i >> 3) & 15;
                    let sv = if rs == 15 { p4 } else { self.r[rs as usize] };
                    match (i >> 8) & 3 {
                        0 => { let a = if rd == 15 { p4 } else { self.r[rd as usize] }; let r = a.wrapping_add(sv); if rd == 15 { self.pc = r & !1; } else { self.r[rd as usize] = r; } }
                        1 => { let a = if rd == 15 { p4 } else { self.r[rd as usize] }; let (_, f) = sub_flags(a, sv, 1); self.cpsr = (self.cpsr & 0x0FFF_FFFF) | f; }
                        2 => { if rd == 15 { self.pc = sv & !1; } else { self.r[rd as usize] = sv; } }
                        _ => {
                            if i & 0x80 != 0 { self.r[14] = pc.wrapping_add(2) | 1; }     // BLX reg
                            self.branch_ex(sv);
                        }
                    }
                }
            }
            9 => { let rd = ((i >> 8) & 7) as usize; let a = (p4 & !3).wrapping_add((i & 0xFF) << 2); self.r[rd] = bus.read32(a); }
            10 | 11 => {                                          // load/store register offset
                let rd = (i & 7) as usize; let a = self.r[((i >> 3) & 7) as usize].wrapping_add(self.r[((i >> 6) & 7) as usize]);
                match (i >> 9) & 7 {
                    0 => bus.write32(a & !3, self.r[rd]),
                    1 => bus.write16(a & !1, self.r[rd] as u16),
                    2 => bus.write8(a, self.r[rd] as u8),
                    3 => self.r[rd] = bus.read8(a) as i8 as i32 as u32,
                    4 => self.r[rd] = bus.read32(a & !3).rotate_right((a & 3) * 8),
                    5 => self.r[rd] = bus.read16(a & !1) as u32,
                    6 => self.r[rd] = bus.read8(a) as u32,
                    _ => self.r[rd] = bus.read16(a & !1) as i16 as i32 as u32,
                }
            }
            12 | 13 | 14 | 15 | 16 | 17 => {
                let rd = (i & 7) as usize; let rb = self.r[((i >> 3) & 7) as usize]; let imm = (i >> 6) & 31;
                match i >> 11 {
                    12 => bus.write32(rb.wrapping_add(imm << 2) & !3, self.r[rd]),
                    13 => { let a = rb.wrapping_add(imm << 2); self.r[rd] = bus.read32(a & !3).rotate_right((a & 3) * 8); }
                    14 => bus.write8(rb.wrapping_add(imm), self.r[rd] as u8),
                    15 => self.r[rd] = bus.read8(rb.wrapping_add(imm)) as u32,
                    16 => bus.write16(rb.wrapping_add(imm << 1) & !1, self.r[rd] as u16),
                    _ => self.r[rd] = bus.read16(rb.wrapping_add(imm << 1) & !1) as u32,
                }
            }
            18 => { let a = self.r[13].wrapping_add((i & 0xFF) << 2); bus.write32(a & !3, self.r[((i >> 8) & 7) as usize]); }
            19 => { let a = self.r[13].wrapping_add((i & 0xFF) << 2); self.r[((i >> 8) & 7) as usize] = bus.read32(a & !3).rotate_right((a & 3) * 8); }
            20 => { self.r[((i >> 8) & 7) as usize] = (p4 & !3).wrapping_add((i & 0xFF) << 2); }
            21 => { self.r[((i >> 8) & 7) as usize] = self.r[13].wrapping_add((i & 0xFF) << 2); }
            22 | 23 => {
                match (i >> 8) & 0xF {
                    0 => { if i & 0x80 != 0 { self.r[13] = self.r[13].wrapping_sub((i & 0x7F) << 2); } else { self.r[13] = self.r[13].wrapping_add((i & 0x7F) << 2); } }
                    4 | 5 => {                                    // PUSH
                        let list = (i & 0xFF) | if i & 0x100 != 0 { 0x4000 } else { 0 };
                        let n = list.count_ones(); let mut a = self.r[13].wrapping_sub(4 * n); self.r[13] = a;
                        for k in 0..15 { if list & (1 << k) != 0 { bus.write32(a, self.r[k]); a = a.wrapping_add(4); } }
                    }
                    12 | 13 => {                                  // POP
                        let mut a = self.r[13];
                        for k in 0..8 { if i & (1 << k) != 0 { self.r[k] = bus.read32(a); a = a.wrapping_add(4); } }
                        if i & 0x100 != 0 { let v = bus.read32(a); a = a.wrapping_add(4); self.r[13] = a; self.branch_ex(v); } else { self.r[13] = a; }
                    }
                    14 => { self.exception(MODE_ABT, 0x0C, pc.wrapping_add(4)); }   // BKPT
                    _ => { self.undef(pc); }
                }
            }
            24 | 25 => {                                          // STMIA / LDMIA
                let rb = ((i >> 8) & 7) as usize; let mut a = self.r[rb] & !3; let list = i & 0xFF;
                if i & 0x800 == 0 {
                    let first = list.trailing_zeros();
                    for k in 0..8u32 { if list & (1 << k) != 0 { let v = if k as usize == rb && k != first { self.r[rb].wrapping_add(4 * list.count_ones()) } else { self.r[k as usize] }; bus.write32(a, v); a = a.wrapping_add(4); } }
                    self.r[rb] = a;
                } else {
                    for k in 0..8u32 { if list & (1 << k) != 0 { self.r[k as usize] = bus.read32(a); a = a.wrapping_add(4); } }
                    if list & (1 << rb) == 0 { self.r[rb] = a; }
                }
            }
            26 | 27 => {                                          // conditional branch / SWI
                let c = (i >> 8) & 15;
                if c == 15 { self.exception(MODE_SVC, 0x08, pc.wrapping_add(2)); }
                else if c == 14 { self.undef(pc); }
                else if self.cond(c) { let off = ((i as i8) as i32 as u32) << 1; self.pc = p4.wrapping_add(off); }
            }
            28 => { let off = (((i << 21) as i32) >> 20) as u32; self.pc = p4.wrapping_add(off); }
            29 => {                                               // BLX suffix
                let t = self.r[14].wrapping_add((i & 0x7FF) << 1) & !3;
                self.r[14] = pc.wrapping_add(2) | 1;
                self.cpsr &= !T_BIT; self.pc = t;
            }
            30 => { let off = (((i << 21) as i32) >> 9) as u32; self.r[14] = p4.wrapping_add(off); }
            _ => {                                                // 31: BL suffix
                let t = self.r[14].wrapping_add((i & 0x7FF) << 1);
                self.r[14] = pc.wrapping_add(2) | 1;
                self.pc = t & !1;
            }
        }
    }
    fn thumb_alu(&mut self, i: u32) {
        let rd = (i & 7) as usize; let rs = ((i >> 3) & 7) as usize;
        let a = self.r[rd]; let b = self.r[rs];
        let cin = (self.cpsr & F_C != 0) as u32;
        let set = |s: &mut Cpu, r: u32| { s.r[rd] = r; s.set_nz(r); };
        match (i >> 6) & 15 {
            0 => set(self, a & b), 1 => set(self, a ^ b),
            2 => { let (r, c) = self.shift_reg(a, 0, b); set(self, r); self.cpsr = (self.cpsr & !F_C) | if c { F_C } else { 0 }; }
            3 => { let (r, c) = self.shift_reg(a, 1, b); set(self, r); self.cpsr = (self.cpsr & !F_C) | if c { F_C } else { 0 }; }
            4 => { let (r, c) = self.shift_reg(a, 2, b); set(self, r); self.cpsr = (self.cpsr & !F_C) | if c { F_C } else { 0 }; }
            5 => { let (r, f) = add_flags(a, b, cin); self.r[rd] = r; self.cpsr = (self.cpsr & 0x0FFF_FFFF) | f; }
            6 => { let (r, f) = sub_flags(a, b, cin); self.r[rd] = r; self.cpsr = (self.cpsr & 0x0FFF_FFFF) | f; }
            7 => { let (r, c) = self.shift_reg(a, 3, b); set(self, r); self.cpsr = (self.cpsr & !F_C) | if c { F_C } else { 0 }; }
            8 => { let r = a & b; self.set_nz(r); }
            9 => { let (r, f) = sub_flags(0, b, 1); self.r[rd] = r; self.cpsr = (self.cpsr & 0x0FFF_FFFF) | f; }
            10 => { let (_, f) = sub_flags(a, b, 1); self.cpsr = (self.cpsr & 0x0FFF_FFFF) | f; }
            11 => { let (_, f) = add_flags(a, b, 0); self.cpsr = (self.cpsr & 0x0FFF_FFFF) | f; }
            12 => set(self, a | b),
            13 => set(self, a.wrapping_mul(b)),
            14 => set(self, a & !b),
            _ => set(self, !b),
        }
    }
}
