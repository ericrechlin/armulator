// SPDX-License-Identifier: GPL-2.0-or-later
//! A saved state with one of the published runtimes whose thread switch can hang (see preempt.rs) is mended when it is
//! loaded: the three instructions of the switch and nothing else, and only when that is safe. Needs no firmware.
use core39::Machine;

/// The published runtimes (each stands for the tests up to the next one) and their redirects: our own code, built from
/// ../../runtime as it was then, nothing of HP's.
const PUBLISHED: [(&str, &[u8], &str); 6] = [
    ("build 2", include_bytes!("runtimes/build-2.bin"), include_str!("../runtime/published/build-2.txt")),
    ("build 3", include_bytes!("runtimes/build-3.bin"), include_str!("../runtime/published/build-3.txt")),
    ("build 4", include_bytes!("runtimes/build-4.bin"), include_str!("../runtime/published/build-4.txt")),
    ("build 5", include_bytes!("runtimes/build-5.bin"), include_str!("../runtime/published/build-5.txt")),
    ("build 9", include_bytes!("runtimes/build-9.bin"), include_str!("../runtime/published/build-9.txt")),
    ("build 11", include_bytes!("runtimes/build-11.bin"), include_str!("../runtime/redirects-1.txt")),
];
const RUNTIME: usize = 0x70_0000;
const SWITCH: std::ops::Range<usize> = 0x70_0150..0x70_015C;       // what is replaced
const MENDED: [u8; 12] = [0xD3, 0xF0, 0x21, 0xE3, 0x00, 0xD0, 0x80, 0xE5, 0x01, 0xD0, 0xA0, 0xE1];

/// Where that runtime answers a call the firmware makes to `f`.
fn target(text: &str, f: u32) -> u32 {
    for l in text.lines() {
        let mut it = l.split('#').next().unwrap().split_whitespace();
        if let (Some(a), Some(t)) = (it.next(), it.next()) {
            if u32::from_str_radix(a, 16).unwrap() == f { return u32::from_str_radix(t, 16).unwrap(); }
        }
    }
    panic!("no redirect at {f:x}");
}
/// Call a routine of the runtime with interrupts off; the fifth argument and up go on the stack.
fn call(m: &mut Machine, text: &str, f: u32, args: &[u32]) {
    m.bus.write32(0x1000, 0xEAFF_FFFE);                // b .   (the return point)
    m.cpu.set_cpsr(0xD3);
    m.cpu.r[13] = 0x2_0000; m.cpu.r[14] = 0x1000;
    for (i, &v) in args.iter().enumerate() { if i < 4 { m.cpu.r[i] = v } else { m.bus.write32(0x2_0000 + 4 * (i as u32 - 4), v) } }
    m.cpu.branch_ex(target(text, f));
    for _ in 0..20_000 { if m.cpu.pc == 0x1000 { return; } let bus = &mut m.bus; m.cpu.step(bus); }
    panic!("the call of {f:x} did not return");
}
const SCHEDULE: u32 = 0x27E18;                         // never returns
const STACK_BUILD: u32 = 0x27EBC;                      // (thread, shell)
const YIELD: u32 = 0x27DC8;
const TIMER_CREATE: u32 = 0x27788;                     // (timer, name, function, input, first, again, active)
const TIMER_THREAD: u32 = 0x2814D;                     // the timer thread's entry, by which the kernel knows it
const IRQ_ENTRY: u32 = 0x2EAA0;
const CODE: u32 = 0x10_0000;
/// The two threads: control block and stack (its first byte and the one after its last).
const WORKER: (u32, u32, u32) = (0x60_0000, 0x61_0000, 0x61_1000);
const TIMER: (u32, u32, u32) = (0x60_0100, 0x62_0000, 0x62_1000);

fn thread(m: &mut Machine, text: &str, (tcb, low, high): (u32, u32, u32), priority: u32, entry: u32) {
    for (offset, value) in [(0, 0x5448_5244), (0x0C, low), (0x10, high - 1), (0x14, high - low), (0x30, priority), (0x48, entry)] { m.bus.write32(tcb + offset, value); }
    call(m, text, STACK_BUILD, &[tcb, 0]);
}
/// The redirects in a redirects.txt, in order of address.
fn redirects(text: &str) -> Vec<u8> {
    let mut all: Vec<Vec<u32>> = text.lines().filter(|l| !l.starts_with('#') && !l.trim().is_empty()).map(|l| l.split_whitespace().map(|w| u32::from_str_radix(w, 16).unwrap()).collect()).collect();
    all.sort();
    [vec![all.len() as u32], all.concat()].concat().iter().flat_map(|w| w.to_le_bytes()).collect()
}
/// A state of this build with those of an old runtime in place of its own.
fn with_redirects(state: &[u8], text: &str) -> Vec<u8> {
    let own = redirects(include_str!("../runtime/redirects.txt"));
    let at = state.windows(own.len()).rposition(|w| w == &own[..]).expect("a saved state has its redirects");
    [&state[..at], &redirects(text), &state[at + own.len()..]].concat()
}
/// A machine with an old runtime, a worker that gives up the processor again and again, and a timer due at every tick,
/// as it is once the calculator has been idle: the scheduler has its interrupts off.
fn machine(runtime: &[u8], text: &str) -> Machine {
    let mut m = Machine::new();
    m.bus.ram[RUNTIME..RUNTIME + 0x1_0000].fill(0);
    m.bus.ram[RUNTIME..RUNTIME + runtime.len()].copy_from_slice(runtime);
    m.load_state(&with_redirects(&m.save_state(), text)).unwrap();
    m.bus.ram[SWITCH].copy_from_slice(&runtime[SWITCH.start - RUNTIME..SWITCH.end - RUNTIME]);      // not mended yet
    for (i, word) in [0xE59F_3004, 0xE12F_FF33, 0xEAFF_FFFC, target(text, YIELD)].into_iter().enumerate() { m.bus.write32(CODE + 4 * i as u32, word); }   // 1: ldr r3, =yield; blx r3; b 1b
    m.bus.write32(CODE + 0x20, 0xE12F_FF1E);           // bx lr: what the timer does
    m.bus.write32(0x38, target(text, IRQ_ENTRY) & !3);
    thread(&mut m, text, WORKER, 20, CODE);
    thread(&mut m, text, TIMER, 4, TIMER_THREAD);
    call(&mut m, text, TIMER_CREATE, &[0x60_0200, 0, CODE + 0x20, 0, 1, 1, 1]);
    m.cpu.set_cpsr(0xD3);
    m.cpu.r[13] = 0x1F0_0000;
    m.cpu.branch_ex(target(text, SCHEDULE));
    ticks_by_hand(&mut m);
    to_the_top(&mut m, "start");
    m
}
/// Ticks come when the test says so, after any instruction.
fn ticks_by_hand(m: &mut Machine) { (m.chunk, m.tick_insns) = (1, u64::MAX); }
fn loaded(state: &[u8]) -> Machine { let mut m = Machine::new(); m.load_state(state).unwrap(); ticks_by_hand(&mut m); m }
/// Loading changed the switch and nothing else in the memory.
fn mended(m: &Machine, before: &Machine) -> bool {
    let (now, old) = (&m.bus.ram, &before.bus.ram);
    assert!(now[..SWITCH.start] == old[..SWITCH.start] && now[SWITCH.end..] == old[SWITCH.end..], "something else in the memory changed");
    assert!((m.cpu.r, m.cpu.pc, m.cpu.cpsr) == (before.cpu.r, before.cpu.pc, before.cpu.cpsr), "a register changed");
    if now[SWITCH] == old[SWITCH] { return false; }
    assert_eq!(now[SWITCH], MENDED);
    true
}
/// One instruction; afterwards both threads' saved stack pointers must lie in their own stacks.
fn step(m: &mut Machine, what: &str) {
    let at = m.cpu.pc;
    m.run(1);
    for (name, (tcb, low, high)) in [("worker", WORKER), ("timer thread", TIMER)] {
        let sp = m.bus.read32(tcb + 8);
        assert!((low..high).contains(&sp), "{what}: at {at:x} the {name} was saved with the stack {sp:x}, its own is {low:x} to {high:x}");
    }
}
/// Go on until the worker is at the top of its loop again (after at least one instruction); the number of instructions.
fn to_the_top(m: &mut Machine, what: &str) -> u32 {
    for n in 1..50_000 {
        step(m, what);
        if m.cpu.pc == CODE { assert!(m.cpu.r[13] <= WORKER.2 && m.cpu.r[13] > WORKER.2 - 0x20, "{what}: the worker goes on with the stack {:x}", m.cpu.r[13]); return n; }
    }
    panic!("{what}: the worker does not come back");
}

#[test]
fn a_state_of_every_published_runtime_is_mended_and_takes_a_tick_anywhere() {
    for (name, runtime, text) in PUBLISHED {
        println!("{name}");
        let before = machine(runtime, text);
        let mut m = loaded(&before.save_state());
        assert!(mended(&m, &before), "{name}");
        let round = to_the_top(&mut m, name);
        for k in 0..=round {
            let what = format!("{name}, a tick {k} instructions into the switch");
            for _ in 0..k { step(&mut m, &what); }
            m.bus.tick_pending = true;
            to_the_top(&mut m, &what); to_the_top(&mut m, &what);
        }
        // saved and loaded again, it stays as it is
        assert!(!mended(&loaded(&m.save_state()), &m), "{name}");
    }
}

#[test]
fn a_state_caught_in_the_switch_is_left_alone_and_anywhere_else_it_is_mended() {
    let (_, runtime, text) = PUBLISHED[5];
    let mut m = machine(runtime, text);
    let round = to_the_top(&mut m, "one round");
    let (mut inside, mut outside) = (0, 0);
    for k in 0..round {
        let what = format!("saved {k} instructions into the round");
        let pc = m.cpu.pc as usize;
        let mut other = loaded(&m.save_state());
        let caught = (SWITCH.start..=SWITCH.end).contains(&pc);
        assert_eq!(mended(&other, &m), !caught, "{what}, at {pc:x}");
        if caught { inside += 1 } else { outside += 1 }
        to_the_top(&mut other, &what); to_the_top(&mut other, &what);
        step(&mut m, &what);
    }
    assert!(inside == 8 && outside > 40, "{inside} {outside}");       // two switches of four instructions
}

#[test]
fn a_state_in_which_a_thread_goes_back_into_the_switch_is_left_alone() {
    let (_, runtime, text) = PUBLISHED[5];
    for address in SWITCH.step_by(4) {
        let mut m = machine(runtime, text);
        let sp = m.bus.read32(TIMER.0 + 8);
        m.bus.write32(sp + 0x20, address as u32);
        assert!(!mended(&loaded(&m.save_state()), &m), "{address:x}");
        // the same in a register, also one of another mode
        let mut m = machine(runtime, text);
        m.cpu.set_cpsr(0xD2); m.cpu.r[14] = address as u32 + 4; m.cpu.set_cpsr(0xD3);
        assert!(!mended(&loaded(&m.save_state()), &m), "{address:x} in the interrupt mode's lr");
    }
}

#[test]
fn a_runtime_with_a_changed_byte_is_left_alone() {
    for (name, runtime, text) in PUBLISHED {
        println!("{name}");
        for at in [0, SWITCH.start - RUNTIME - 1, SWITCH.end - RUNTIME, runtime.len() / 2, runtime.len() - 17] {
            let mut m = machine(runtime, text);
            m.bus.ram[RUNTIME + at] ^= 1;
            assert!(!mended(&loaded(&m.save_state()), &m), "{name}, byte {at:x}");
        }
        // its variables follow the code and do change
        let mut m = machine(runtime, text);
        m.bus.ram[RUNTIME + runtime.len() - 16] ^= 1;
        assert!(mended(&loaded(&m.save_state()), &m), "{name}");
    }
}

#[test]
fn todays_runtime_is_left_alone() {
    let m = Machine::new();
    assert!(!mended(&loaded(&m.save_state()), &m));
}
