//! The replacement runtime's page-frame allocator (needs FIRMWARE; skipped otherwise): frames that are given back
//! are handed out again, runs never overlap, and the pool runs dry instead of reaching into the firmware image.
use core39::Machine;

fn boot() -> Option<Machine> {
    let p = std::env::var("FIRMWARE").ok()?;
    let mut m = Machine::new();
    m.load_firmware(&std::fs::read(p).ok()?).ok()?;
    Some(m)
}

/// Where the runtime answers a call the firmware makes to `f`.
fn target(f: u32) -> u32 {
    for l in include_str!("../runtime/redirects.txt").lines() {
        let mut it = l.split('#').next().unwrap().split_whitespace();
        if let (Some(a), Some(t)) = (it.next(), it.next()) {
            if u32::from_str_radix(a, 16).unwrap() == f { return u32::from_str_radix(t, 16).unwrap(); }
        }
    }
    panic!("no redirect at {f:x}");
}

/// Call the routine the firmware reaches at `f` (the runtime answers there) with r0..r3.
fn call(m: &mut Machine, f: u32, regs: [u32; 4]) -> u32 {
    m.bus.write32(0x1000, 0xEAFF_FFFE);                // b .   (the return point)
    m.cpu.cpsr = 0x13 | 0xC0;                          // supervisor, ARM state, interrupts off
    m.cpu.r[..4].copy_from_slice(&regs);
    m.cpu.r[13] = 0x20000; m.cpu.r[14] = 0x1000;
    m.cpu.branch_ex(target(f));
    for _ in 0..20000 { if m.cpu.pc == 0x1000 { break; } let bus = &mut m.bus; m.cpu.step(bus); }
    assert_eq!(m.cpu.pc, 0x1000, "routine did not return");
    m.cpu.r[0]
}
const ALLOC: u32 = 0x29E64;                            // (u32 *index, count, class, mode); mode 1 = physical frames
const FREE: u32 = 0x2B850;                             // (class, index, count)
const OUT: u32 = 0x2000;

fn frames(m: &mut Machine, count: u32, cls: u32) -> Option<u32> {
    let r = call(m, ALLOC, [OUT, count, cls, 1]);
    if r != 0 { return None; }
    Some(m.bus.read32(OUT))
}

#[test]
fn freed_frames_are_used_again_and_runs_never_overlap() {
    let Some(mut m) = boot() else { eprintln!("FIRMWARE not set: skipped"); return; };
    let a = frames(&mut m, 10, 0).expect("ten frames");
    let b = frames(&mut m, 5, 0).expect("five more");
    assert!(b >= a + 10 || b + 5 <= a, "the two runs overlap: {a} and {b}");
    call(&mut m, FREE, [0, a, 10, 0]);
    let c = frames(&mut m, 10, 0).expect("ten again");
    assert_eq!(c, a, "the freed run is the first fit");
    // a hole too small for the request is skipped, not overrun
    call(&mut m, FREE, [0, a, 3, 0]);
    let d = frames(&mut m, 4, 0).expect("four");
    assert!(d >= a + 10 || d + 4 <= a, "four frames did not fit in the three-frame hole: {d}");
    let e = frames(&mut m, 3, 0).expect("three");
    assert_eq!(e, a, "the hole of three is reused");
}

#[test]
fn the_pool_runs_dry_and_recovers_when_frames_come_back() {
    let Some(mut m) = boot() else { return; };
    let mut got = vec![];
    while let Some(i) = frames(&mut m, 1, 0) { got.push(i); assert!(got.len() <= 4096, "no end to the pool"); }
    // region 0's frames are the RAM below the firmware image (0x35000..0xE8000)
    assert_eq!(got.len(), (0xE8000 - 0x35000) / 0x1000);
    let mut s = got.clone(); s.sort(); s.dedup();
    assert_eq!(s.len(), got.len(), "a frame was handed out twice");
    call(&mut m, FREE, [0, got[7], 1, 0]);
    assert_eq!(frames(&mut m, 1, 0), Some(got[7]), "the one frame that came back is the one given out");
    assert_eq!(frames(&mut m, 1, 0), None);
    // the second class is separate
    assert!(frames(&mut m, 1, 1).is_some());
}
