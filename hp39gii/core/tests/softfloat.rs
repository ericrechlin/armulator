//! The CPU model against the firmware's own double-precision routines (needs FIRMWARE; skipped otherwise).
use core39::Machine;

fn boot() -> Option<Machine> {
    let p = std::env::var("FIRMWARE").ok()?;
    let mut m = Machine::new();
    m.load_firmware(&std::fs::read(p).ok()?).ok()?;
    Some(m)
}

/// Call the ARM routine at `f` with two doubles (r0:r1, r2:r3); returns the double in r0:r1.
fn call(m: &mut Machine, f: u32, a: f64, b: f64) -> f64 {
    let (a, b) = (a.to_bits(), b.to_bits());
    m.bus.write32(0x1000, 0xEAFF_FFFE);                // b .   (the return point)
    m.cpu.cpsr = 0x13 | 0xC0;                          // supervisor, ARM state, interrupts off
    m.cpu.r[0] = a as u32; m.cpu.r[1] = (a >> 32) as u32;
    m.cpu.r[2] = b as u32; m.cpu.r[3] = (b >> 32) as u32;
    m.cpu.r[13] = 0x20000; m.cpu.r[14] = 0x1000;
    m.cpu.pc = f;
    for _ in 0..2000 { if m.cpu.pc == 0x1000 { break; } let bus = &mut m.bus; m.cpu.step(bus); }
    assert_eq!(m.cpu.pc, 0x1000, "routine did not return");
    f64::from_bits(m.cpu.r[0] as u64 | (m.cpu.r[1] as u64) << 32)
}

#[test]
fn double_multiply_matches_the_host() {
    let Some(mut m) = boot() else { eprintln!("FIRMWARE not set: skipped"); return; };
    let f = 0xF1DF8;
    let mut bad = vec![];
    let mut cases = vec![(3.5, 1.0), (3.0, 1.0), (1.0, 3.5), (2.5, 2.5), (0.1, 0.2), (-3.5, 2.0), (1e300, 1e10), (3.0, 0.0), (5.0, 1.0), (8.0, 1.0)];
    let mut s = 0x1234_5678_9abc_def0u64;
    for _ in 0..300 { s ^= s << 13; s ^= s >> 7; s ^= s << 17; let a = f64::from_bits(s & 0x3FFF_FFFF_FFFF_FFFF | 0x3000_0000_0000_0000); s ^= s << 13; s ^= s >> 7; s ^= s << 17; let b = f64::from_bits(s & 0x3FFF_FFFF_FFFF_FFFF | 0x3000_0000_0000_0000); cases.push((a, b)); }
    for (a, b) in cases { let r = call(&mut m, f, a, b); if r.to_bits() != (a * b).to_bits() { bad.push((a, b, r, a * b)); } }
    assert!(bad.is_empty(), "{} wrong, first {:?}", bad.len(), &bad[..bad.len().min(4)]);
}

fn call_t(m: &mut Machine, f: u32, thumb: bool, regs: [u32; 4]) -> [u32; 4] {
    m.bus.write32(0x1000, 0xEAFF_FFFE);
    m.bus.write16(0x1010, 0xE7FE);                     // b . (Thumb return point)
    m.cpu.cpsr = 0x13 | 0xC0;
    m.cpu.r[..4].copy_from_slice(&regs);
    m.cpu.r[13] = 0x20000; m.cpu.r[14] = if thumb { 0x1011 } else { 0x1000 };
    m.cpu.cpsr |= if thumb { 0x20 } else { 0 };
    m.cpu.pc = f;
    let ret = if thumb { 0x1010 } else { 0x1000 };
    for _ in 0..5000 { if m.cpu.pc == ret { break; } let bus = &mut m.bus; m.cpu.step(bus); }
    [m.cpu.r[0], m.cpu.r[1], m.cpu.r[2], m.cpu.r[3]]
}

#[test]
fn double_add_sub_div_match_the_host() {
    let Some(mut m) = boot() else { return; };
    // 0x3DA55C: add (ARM), 0x3D9F38: reverse subtract, 0x3DA2E4: divide (Thumb entries that switch to ARM code)
    let mut bad = vec![];
    let mut s = 0x9e37_79b9_7f4a_7c15u64;
    let mut cases: Vec<(f64, f64)> = vec![(3.5, 1.0), (3.0, 1.0), (1.0, 3.0), (1e-3, 7.0), (123456789.0, 0.5), (-2.5, 2.5), (0.0, 5.0), (5.0, 0.0), (3.0, 4.0)];
    for _ in 0..400 { s ^= s << 13; s ^= s >> 7; s ^= s << 17; let a = f64::from_bits(s & 0x3FFF_FFFF_FFFF_FFFF | 0x3000_0000_0000_0000); s ^= s << 13; s ^= s >> 7; s ^= s << 17; let b = f64::from_bits(s & 0x3FFF_FFFF_FFFF_FFFF | 0x3000_0000_0000_0000); cases.push((a, b)); cases.push((a, -b)); }
    for &(a, b) in &cases {
        let (x, y) = (a.to_bits(), b.to_bits());
        let regs = [x as u32, (x >> 32) as u32, y as u32, (y >> 32) as u32];
        let g = |r: [u32; 4]| f64::from_bits(r[0] as u64 | (r[1] as u64) << 32);
        let add = g(call_t(&mut m, 0x3DA55C, false, regs));
        if add.to_bits() != (a + b).to_bits() { bad.push(("add", a, b, add, a + b)); }
        let rsub = g(call_t(&mut m, 0x3D9F38, true, regs));
        if rsub.to_bits() != (b - a).to_bits() { bad.push(("rsub", a, b, rsub, b - a)); }
        let div = g(call_t(&mut m, 0x3DA2E4, true, regs));
        // the firmware's divide is not always correctly rounded (rare 1-ulp differences are its own algorithm)
        if (div.to_bits() as i64 - (a / b).to_bits() as i64).abs() > 1 { bad.push(("div", a, b, div, a / b)); }
    }
    assert!(bad.is_empty(), "{} wrong, first {:?}", bad.len(), &bad[..bad.len().min(6)]);
}
