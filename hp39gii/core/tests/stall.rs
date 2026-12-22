// SPDX-License-Identifier: GPL-2.0-or-later
//! The machine must hand control back however its memory looks: the page can only show, save or reset a calculator
//! whose core returns. Needs no firmware.
use core39::Machine;
use std::sync::mpsc::channel;
use std::time::Duration;

/// A call into the low-level part that is answered outside the processor returns to the caller's address. With a
/// return address that is itself such a call (a damaged saved state can hold one), every return is the next call.
#[test]
fn a_library_call_that_returns_into_itself_does_not_hold_the_machine() {
    let (done, wait) = channel();
    std::thread::spawn(move || {
        let mut m = Machine::new();
        m.cpu.pc = 0x2000;
        m.cpu.r[14] = 0x2000;
        m.run(50_000);
        done.send((m.executed, m.ticks())).ok();
    });
    let (executed, _) = wait.recv_timeout(Duration::from_secs(20)).expect("run() comes back");
    assert!(executed >= 50_000);
}

/// The page asks for "run until tick n" with the 32 bits of the tick counter it can read. The counter has more: after
/// 497 days of the calculator's time (saved states carry the time along) it is past 32 bits, and must go on counting.
#[test]
fn the_calculator_runs_on_when_the_tick_counter_passes_32_bits() {
    for start in [(1u64 << 32) - 3, (1 << 32) + 1000, (1 << 31) - 3, 77] {
        let mut m = Machine::new();
        m.chunk = 5000;
        m.bus.ticks = start;
        let seen = m.ticks() as u32;                     // what core39_ticks gives the page
        m.run_slice(seen.wrapping_add(10), u32::MAX);
        assert_eq!(m.ticks(), start + 10, "from tick {start}");
        m.run_slice(seen.wrapping_add(10), u32::MAX);
        assert_eq!(m.ticks(), start + 10, "nothing more to run");
        // and the budget of instructions ends a slice early
        m.run_slice(seen.wrapping_add(1000), 100_000);
        assert!(m.ticks() < start + 1000);
    }
}
