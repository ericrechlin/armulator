// SPDX-License-Identifier: GPL-2.0-or-later
//! An NMOS 6502 with decimal mode (the 35s's chip core), written from the published instruction set.
//! It counts the usual cycles per instruction; undocumented opcodes stop the processor (`fault`).

/// What the processor sees of the machine.
pub trait Bus {
    fn read(&mut self, addr: u16) -> u8;
    fn write(&mut self, addr: u16, value: u8);
}

#[derive(Clone, Debug, Default)]
pub struct Cpu {
    pub a: u8, pub x: u8, pub y: u8, pub sp: u8, pub pc: u16,
    pub c: bool, pub z: bool, pub i: bool, pub d: bool, pub v: bool, pub n: bool,
    pub cycles: u64,
    /// The opcode and address of an instruction that is not documented (the processor stops there).
    pub fault: Option<(u8, u16)>,
}

impl Cpu {
    pub fn new() -> Cpu { Cpu { sp: 0xfd, i: true, ..Cpu::default() } }
    fn r16<B: Bus>(&self, bus: &mut B, a: u16) -> u16 { bus.read(a) as u16 | (bus.read(a.wrapping_add(1)) as u16) << 8 }
    pub fn reset<B: Bus>(&mut self, bus: &mut B) { self.pc = self.r16(bus, 0xfffc); self.i = true; self.sp = 0xfd; self.cycles += 7; }
    pub fn flags(&self, brk: bool) -> u8 {
        self.c as u8 | (self.z as u8) << 1 | (self.i as u8) << 2 | (self.d as u8) << 3 | (brk as u8) << 4 | 0x20 | (self.v as u8) << 6 | (self.n as u8) << 7
    }
    pub fn set_flags(&mut self, p: u8) { self.c = p & 1 != 0; self.z = p & 2 != 0; self.i = p & 4 != 0; self.d = p & 8 != 0; self.v = p & 0x40 != 0; self.n = p & 0x80 != 0; }
    fn push<B: Bus>(&mut self, bus: &mut B, v: u8) { bus.write(0x100 + self.sp as u16, v); self.sp = self.sp.wrapping_sub(1); }
    fn pull<B: Bus>(&mut self, bus: &mut B) -> u8 { self.sp = self.sp.wrapping_add(1); bus.read(0x100 + self.sp as u16) }
    fn nz(&mut self, v: u8) -> u8 { self.z = v == 0; self.n = v & 0x80 != 0; v }
    /// Take the interrupt: push the return address and flags, jump through the vector.
    pub fn interrupt<B: Bus>(&mut self, bus: &mut B, vector: u16, brk: bool) {
        let pc = self.pc;
        self.push(bus, (pc >> 8) as u8); self.push(bus, pc as u8);
        let p = self.flags(brk); self.push(bus, p);
        self.i = true; self.d = false; self.pc = self.r16(bus, vector); self.cycles += 7;
    }
    fn adc(&mut self, m: u8) {
        if self.d {
            let mut lo = (self.a & 15) as u16 + (m & 15) as u16 + self.c as u16;
            let bin = self.a as u16 + m as u16 + self.c as u16;
            self.z = bin & 255 == 0;
            if lo > 9 { lo += 6; }
            let mut hi = (self.a >> 4) as u16 + (m >> 4) as u16 + (lo > 15) as u16;
            self.n = hi & 8 != 0;
            self.v = (!(self.a ^ m) & (self.a ^ ((hi << 4) as u8)) & 0x80) != 0;
            if hi > 9 { hi += 6; }
            self.c = hi > 15;
            self.a = (((hi << 4) | (lo & 15)) & 255) as u8;
        } else {
            let r = self.a as u16 + m as u16 + self.c as u16;
            self.v = (!(self.a ^ m) & (self.a ^ r as u8) & 0x80) != 0;
            self.c = r > 255; self.a = self.nz(r as u8);
        }
    }
    fn sbc(&mut self, m: u8) {
        if self.d {
            let borrow = !self.c as i16;
            let bin = self.a as i16 - m as i16 - borrow;
            let mut lo = (self.a & 15) as i16 - (m & 15) as i16 - borrow;
            let mut hi = (self.a >> 4) as i16 - (m >> 4) as i16;
            self.v = ((self.a ^ m) & (self.a ^ bin as u8) & 0x80) != 0;
            if lo < 0 { lo -= 6; hi -= 1; }
            if hi < 0 { hi -= 6; }
            self.c = bin >= 0;
            self.nz(bin as u8);
            self.a = (((hi << 4) | (lo & 15)) & 255) as u8;
        } else { self.adc(m ^ 255); }
    }
    fn cmp(&mut self, r: u8, m: u8) { self.c = r >= m; self.nz(r.wrapping_sub(m)); }

    /// Execute one instruction; returns its cycles.
    pub fn step<B: Bus>(&mut self, bus: &mut B) -> u32 {
        let start = self.cycles;
        let pc0 = self.pc;
        let o = bus.read(pc0); self.pc = pc0.wrapping_add(1);
        macro_rules! b { () => {{ let v = bus.read(self.pc); self.pc = self.pc.wrapping_add(1); v }}; }
        macro_rules! w { () => {{ let lo = b!() as u16; let hi = b!() as u16; hi << 8 | lo }}; }
        let (cc, bbb, aaa) = (o & 3, o >> 2 & 7, o >> 5);
        let mut cyc: u32 = 2;
        // branches
        if o & 0x1f == 0x10 {
            let t = b!() as i8;
            let flag = [self.n, self.v, self.c, self.z][(o >> 6) as usize];
            if flag == (o >> 5 & 1 != 0) {
                let old = self.pc; self.pc = self.pc.wrapping_add(t as u16);
                cyc += 1 + ((old ^ self.pc) & 0xff00 != 0) as u32;
            }
            self.cycles += cyc as u64; return cyc;
        }
        match o {
            0x00 => { self.pc = self.pc.wrapping_add(1); self.interrupt(bus, 0xfffe, true); return (self.cycles - start) as u32; }
            0x20 => { let a = w!(); let r = self.pc.wrapping_sub(1); self.push(bus, (r >> 8) as u8); self.push(bus, r as u8); self.pc = a; cyc = 6; }
            0x40 => { let p = self.pull(bus); self.set_flags(p); let lo = self.pull(bus) as u16; let hi = self.pull(bus) as u16; self.pc = hi << 8 | lo; cyc = 6; }
            0x60 => { let lo = self.pull(bus) as u16; let hi = self.pull(bus) as u16; self.pc = (hi << 8 | lo).wrapping_add(1); cyc = 6; }
            0x4c => { self.pc = w!(); cyc = 3; }
            0x6c => { let a = w!(); let lo = bus.read(a) as u16; let hi = bus.read((a & 0xff00) | (a.wrapping_add(1) & 0xff)) as u16; self.pc = hi << 8 | lo; cyc = 5; }
            0x08 => { let p = self.flags(true); self.push(bus, p); cyc = 3; }
            0x28 => { let p = self.pull(bus); self.set_flags(p); cyc = 4; }
            0x48 => { let a = self.a; self.push(bus, a); cyc = 3; }
            0x68 => { let v = self.pull(bus); self.a = self.nz(v); cyc = 4; }
            0x18 => self.c = false, 0x38 => self.c = true, 0x58 => self.i = false, 0x78 => self.i = true,
            0xb8 => self.v = false, 0xd8 => self.d = false, 0xf8 => self.d = true,
            0x88 => { self.y = self.nz(self.y.wrapping_sub(1)); } 0xc8 => { self.y = self.nz(self.y.wrapping_add(1)); }
            0xca => { self.x = self.nz(self.x.wrapping_sub(1)); } 0xe8 => { self.x = self.nz(self.x.wrapping_add(1)); }
            0x8a => { self.a = self.nz(self.x); } 0x98 => { self.a = self.nz(self.y); }
            0xaa => { self.x = self.nz(self.a); } 0xa8 => { self.y = self.nz(self.a); }
            0x9a => self.sp = self.x, 0xba => { self.x = self.nz(self.sp); }
            0xea => {}
            _ => {
                match cc {
                    1 => {
                        // memory address (None = immediate)
                        let (ad, c0): (Option<u16>, u32) = match bbb {
                            0 => { let z = b!().wrapping_add(self.x); (Some(bus.read(z as u16) as u16 | (bus.read(z.wrapping_add(1) as u16) as u16) << 8), 6) }
                            1 => (Some(b!() as u16), 3),
                            2 => (None, 2),
                            3 => (Some(w!()), 4),
                            4 => { let z = b!(); let base = bus.read(z as u16) as u16 | (bus.read(z.wrapping_add(1) as u16) as u16) << 8; (Some(base.wrapping_add(self.y as u16)), 5 + ((base ^ base.wrapping_add(self.y as u16)) & 0xff00 != 0 && aaa != 4) as u32) }
                            5 => (Some(b!().wrapping_add(self.x) as u16), 4),
                            6 => { let base = w!(); (Some(base.wrapping_add(self.y as u16)), 4 + ((base ^ base.wrapping_add(self.y as u16)) & 0xff00 != 0 || aaa == 4) as u32) }
                            _ => { let base = w!(); (Some(base.wrapping_add(self.x as u16)), 4 + ((base ^ base.wrapping_add(self.x as u16)) & 0xff00 != 0 || aaa == 4) as u32) }
                        };
                        cyc = c0 + (aaa == 4 && matches!(bbb, 0 | 4) as bool) as u32 * 0;
                        if aaa == 4 {
                            if bbb == 2 { self.fault = Some((o, pc0)); self.pc = pc0; return 0; }
                            bus.write(ad.unwrap(), self.a);
                        } else {
                            let m = match ad { Some(a) => bus.read(a), None => b!() };
                            match aaa { 0 => { self.a = self.nz(self.a | m); } 1 => { self.a = self.nz(self.a & m); } 2 => { self.a = self.nz(self.a ^ m); }
                                3 => self.adc(m), 5 => { self.a = self.nz(m); } 6 => self.cmp(self.a, m), _ => self.sbc(m) }
                        }
                    }
                    2 => {
                        let acc = bbb == 2 && aaa < 4;
                        let ad: Option<u16> = match bbb {
                            0 => None,
                            1 => { cyc = if aaa < 4 || aaa > 5 { 5 } else { 3 }; Some(b!() as u16) }
                            2 => None,
                            3 => { cyc = if aaa < 4 || aaa > 5 { 6 } else { 4 }; Some(w!()) }
                            5 => { cyc = if aaa < 4 || aaa > 5 { 6 } else { 4 }; let r = if aaa == 4 || aaa == 5 { self.y } else { self.x }; Some(b!().wrapping_add(r) as u16) }
                            7 => { let r = if aaa == 4 || aaa == 5 { self.y } else { self.x }; let base = w!(); cyc = if aaa < 4 || aaa > 5 { 7 } else { 4 + (aaa == 5 && (base ^ base.wrapping_add(r as u16)) & 0xff00 != 0) as u32 }; Some(base.wrapping_add(r as u16)) }
                            _ => { self.fault = Some((o, pc0)); self.pc = pc0; return 0; }
                        };
                        if bbb == 0 && aaa != 5 { self.fault = Some((o, pc0)); self.pc = pc0; return 0; }
                        match aaa {
                            4 => { if bbb == 2 || bbb == 0 { self.fault = Some((o, pc0)); self.pc = pc0; return 0; } bus.write(ad.unwrap(), self.x); }
                            5 => { let m = match ad { Some(a) => bus.read(a), None => b!() }; self.x = self.nz(m); }
                            _ => {
                                if bbb == 2 && aaa >= 6 { self.fault = Some((o, pc0)); self.pc = pc0; return 0; }
                                let m = if acc { self.a } else { bus.read(ad.unwrap()) };
                                let r = match aaa {
                                    0 => { self.c = m & 0x80 != 0; m << 1 }
                                    1 => { let c = self.c as u8; self.c = m & 0x80 != 0; m << 1 | c }
                                    2 => { self.c = m & 1 != 0; m >> 1 }
                                    3 => { let c = self.c as u8; self.c = m & 1 != 0; m >> 1 | c << 7 }
                                    6 => m.wrapping_sub(1),
                                    _ => m.wrapping_add(1),
                                };
                                let r = self.nz(r);
                                if acc { self.a = r; cyc = 2; } else { bus.write(ad.unwrap(), r); }
                            }
                        }
                    }
                    0 => {
                        let ad: Option<u16> = match bbb {
                            0 => None,
                            1 => { cyc = 3; Some(b!() as u16) }
                            3 => { cyc = 4; Some(w!()) }
                            5 => { cyc = 4; Some(b!().wrapping_add(self.x) as u16) }
                            7 => { let base = w!(); cyc = 4 + ((base ^ base.wrapping_add(self.x as u16)) & 0xff00 != 0) as u32; Some(base.wrapping_add(self.x as u16)) }
                            _ => { self.fault = Some((o, pc0)); self.pc = pc0; return 0; }
                        };
                        match aaa {
                            1 if bbb == 1 || bbb == 3 => { let m = bus.read(ad.unwrap()); self.z = self.a & m == 0; self.n = m & 0x80 != 0; self.v = m & 0x40 != 0; }
                            4 if bbb != 0 && bbb != 7 => { bus.write(ad.unwrap(), self.y); }
                            5 => { let m = match ad { Some(a) => bus.read(a), None => b!() }; self.y = self.nz(m); }
                            6 if bbb != 5 && bbb != 7 => { let m = match ad { Some(a) => bus.read(a), None => b!() }; self.cmp(self.y, m); }
                            7 if bbb != 5 && bbb != 7 => { let m = match ad { Some(a) => bus.read(a), None => b!() }; self.cmp(self.x, m); }
                            _ => { self.fault = Some((o, pc0)); self.pc = pc0; return 0; }
                        }
                    }
                    _ => { self.fault = Some((o, pc0)); self.pc = pc0; return 0; }
                }
            }
        }
        self.cycles += cyc as u64;
        cyc
    }
}
