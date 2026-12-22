// SPDX-License-Identifier: GPL-2.0-or-later
//! The replacement kernel's thread switch with a tick on every instruction of it. A tick makes the timer thread ready,
//! which preempts: the interrupted thread's registers are saved on the stack in use. In the middle of a switch that was
//! the scheduler's stack, and the thread later went on from whatever was there by then. Needs no firmware.
use core39::Machine;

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
/// Call a routine of the runtime with interrupts off; the fifth argument and up go on the stack.
fn call(m: &mut Machine, f: u32, args: &[u32]) {
    m.bus.write32(0x1000, 0xEAFF_FFFE);                // b .   (the return point)
    m.cpu.set_cpsr(0xD3);
    m.cpu.r[13] = 0x2_0000; m.cpu.r[14] = 0x1000;
    for (i, &v) in args.iter().enumerate() { if i < 4 { m.cpu.r[i] = v } else { m.bus.write32(0x2_0000 + 4 * (i as u32 - 4), v) } }
    m.cpu.branch_ex(target(f));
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

fn thread(m: &mut Machine, (tcb, low, high): (u32, u32, u32), priority: u32, entry: u32) {
    for (offset, value) in [(0, 0x5448_5244), (0x0C, low), (0x10, high - 1), (0x14, high - low), (0x30, priority), (0x48, entry)] { m.bus.write32(tcb + offset, value); }
    call(m, STACK_BUILD, &[tcb, 0]);
}
/// A machine with a worker that gives up the processor again and again, and a timer due at every tick.
fn machine() -> Machine {
    let mut m = Machine::new();
    for (i, word) in [0xE59F_3004, 0xE12F_FF33, 0xEAFF_FFFC, target(YIELD)].into_iter().enumerate() { m.bus.write32(CODE + 4 * i as u32, word); }   // 1: ldr r3, =yield; blx r3; b 1b
    m.bus.write32(CODE + 0x20, 0xE12F_FF1E);           // bx lr: what the timer does
    m.bus.write32(0x38, IRQ_ENTRY);                    // the vector the core takes interrupts by
    thread(&mut m, WORKER, 20, CODE);
    thread(&mut m, TIMER, 4, TIMER_THREAD);
    call(&mut m, TIMER_CREATE, &[0x60_0200, 0, CODE + 0x20, 0, 1, 1, 1]);
    m.cpu.set_cpsr(0x13);                              // interrupts on, as the firmware's start-up comes here
    m.cpu.r[13] = 0x1F0_0000;
    m.cpu.branch_ex(target(SCHEDULE));
    (m.chunk, m.tick_insns) = (1, u64::MAX);           // ticks come when the test says so, after any instruction
    m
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
fn a_tick_on_any_instruction_of_the_first_thread_switch_saves_the_right_stack() {
    let first = to_the_top(&mut machine(), "start");   // scheduler, timer thread, scheduler, worker
    assert!((100..5000).contains(&first), "{first}");
    for k in 0..=first {
        let what = format!("a tick {k} instructions after the scheduler's start");
        let mut m = machine();
        for _ in 0..k { step(&mut m, &what); }
        m.bus.tick_pending = true;
        for _ in 0..3 { to_the_top(&mut m, &what); }
    }
}

#[test]
fn a_tick_on_any_instruction_of_a_thread_switch_saves_the_right_stack() {
    let mut m = machine();
    to_the_top(&mut m, "start");
    let round = to_the_top(&mut m, "one round");       // worker, scheduler, worker
    assert!((50..1000).contains(&round), "{round}");
    let before = m.irqs;
    for k in 0..=round {
        let what = format!("a tick {k} instructions into the switch");
        for _ in 0..k { step(&mut m, &what); }
        m.bus.tick_pending = true;
        to_the_top(&mut m, &what); to_the_top(&mut m, &what);
    }
    assert_eq!(m.irqs - before, round as u64 + 1, "every tick was taken");
}

#[test]
fn a_second_tick_on_any_instruction_after_the_first_saves_the_right_stack() {
    let mut m = machine();
    to_the_top(&mut m, "start");
    m.bus.tick_pending = true;
    let round = to_the_top(&mut m, "one tick");        // interrupt, scheduler, timer thread, scheduler, worker
    assert!((500..20_000).contains(&round), "{round}");
    for k in 1..=round {
        let what = format!("a second tick {k} instructions after the first");
        m.bus.tick_pending = true;
        for _ in 0..k { step(&mut m, &what); }
        m.bus.tick_pending = true;
        to_the_top(&mut m, &what); to_the_top(&mut m, &what);
    }
}
