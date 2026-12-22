// SPDX-License-Identifier: GPL-2.0-or-later
//! Snapshots that are not what `Machine::save` writes: a damaged file must be refused or put right, never stall the
//! page. These need no firmware: the machine runs a ROM of one endless loop.
use core35s::{Machine, ROM_SIZE, TICK_PERIOD};
use std::sync::mpsc::channel;
use std::time::Duration;

/// Where the snapshot keeps the machine's cycle count and its two next ticks.
const CYCLES: usize = 36;
const NEXT_TICK: [usize; 2] = [44, 52];

fn machine() -> Machine {
    let mut rom = vec![0xea; ROM_SIZE];
    rom[..3].copy_from_slice(&[0x4c, 0x00, 0xc0]);       // at 0xC000: JMP $C000
    rom[0x3ffc..0x3ffe].copy_from_slice(&[0x00, 0xc0]);  // the reset vector
    let mut m = Machine::new(rom);
    m.run(1000);
    m
}
fn put(state: &mut [u8], at: usize, value: u64) { state[at..at + 8].copy_from_slice(&value.to_le_bytes()); }

/// Run `work` on a thread of its own; None if it has not come back after ten seconds.
fn within_ten_seconds<T: Send + 'static>(work: impl FnOnce() -> T + Send + 'static) -> Option<T> {
    let (done, wait) = channel();
    std::thread::spawn(move || { done.send(work()).ok(); });
    wait.recv_timeout(Duration::from_secs(10)).ok()
}

#[test]
fn ticks_that_are_long_overdue_are_caught_up_at_once() {
    // The 33s's processor stops while it is off and its clock runs on; a snapshot can say the same of either model.
    // However far behind the ticks are, they are one flag each, not a loop over every tick that was missed.
    let mut state = machine().save();
    let now = 1u64 << 60;
    put(&mut state, CYCLES, now);
    let result = within_ten_seconds(move || {
        let mut m = machine();
        assert!(m.load(&state));
        m.run(1000);
        (m.bus.cycles, m.bus.next_tick, m.bus.irq_flags)
    });
    let (cycles, next_tick, flags) = result.expect("the machine runs on at once");
    assert!(cycles >= now + 1000);
    assert_eq!(flags & 0x24, 0x24, "both ticks are flagged");
    for n in 0..2 {
        assert!(next_tick[n] > cycles && next_tick[n] <= cycles + TICK_PERIOD[n], "tick {n} is the next one after now");
    }
}

#[test]
fn a_tick_further_away_than_its_period_is_brought_back() {
    // Such a snapshot would leave the calculator without its key scan: it would never answer a key again.
    let mut state = machine().save();
    for at in NEXT_TICK { put(&mut state, at, 1 << 61); }
    let mut m = machine();
    assert!(m.load(&state));
    for n in 0..2 { assert!(m.bus.next_tick[n] <= m.bus.cycles + TICK_PERIOD[n]); }
    m.run(TICK_PERIOD[0] + 100);
    assert_eq!(m.bus.irq_flags & 0x24, 0x24);
}

#[test]
fn a_cycle_count_out_of_this_world_is_refused() {
    let good = machine().save();
    let mut m = machine();
    for at in [CYCLES - 8, CYCLES] {
        let mut state = good.clone();
        put(&mut state, at, u64::MAX - 5);
        assert!(!m.load(&state));
    }
    assert!(m.load(&good), "a refused snapshot leaves the machine as it was");
}
