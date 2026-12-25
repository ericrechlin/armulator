// SPDX-License-Identifier: GPL-2.0-or-later
//! Task 1: the deterministic timer block (`prime_core::timer`) — pure unit
//! tests, no boot, no firmware. The block's time is its own: it advances
//! only when [`TimerBlock::on_step`] is called (once per executed
//! instruction — Task 2 wires that), so verbatim storage, the synthesized
//! TCNTO4, the steps-per-tick ratio and the stop/one-shot freezes are all
//! testable without a machine. The register contract itself: verbatim storage for every write
//! of any width, and one synthesized value — a 32-bit read of `+0x40`.
//!
//! Task 2 adds the integration tests: the block mapped on the bus, ticking
//! with executed instructions on the real fixture (skipped when absent).

mod support;

use prime_core::timer::{
    BASE, TimerBlock, TCON, TCON_AUTO_RELOAD, TCON_MANUAL_UPDATE, TCON_START, TCNTB4, TCNTO4,
    DEFAULT_STEPS_PER_TICK,
};
use support::boot;

/// Latch `reload` into the counter and start it with auto-reload on — the
/// firmware's own sequence (`0x0060_0000` then `0x0050_0000`).
fn arm(t: &mut TimerBlock, reload: u32) {
    t.write32(TCNTB4, reload);
    t.write32(TCON, TCON_AUTO_RELOAD | TCON_MANUAL_UPDATE);
    t.write32(TCON, TCON_AUTO_RELOAD | TCON_START);
}

#[test]
fn write_read_back_is_verbatim() {
    let mut t = TimerBlock::new();
    t.write32(0x00, 0x1234_5678);
    assert_eq!(t.read32(0x00), 0x1234_5678);
    // Bytes at odd offsets read back exactly what was written, at any width.
    t.write8(0x01, 0xab);
    assert_eq!(t.read8(0x01), 0xab);
    t.write16(0x03, 0xbeef);
    assert_eq!(t.read16(0x03), 0xbeef);
    assert_eq!(t.read8(0x03), 0xef);
    assert_eq!(t.read8(0x04), 0xbe);
    // The partial writes merged into the word's storage verbatim.
    assert_eq!(t.read32(0x00), 0xef34_ab78);
}

#[test]
fn tcnto4_reads_are_synthesized_not_storage() {
    let mut t = TimerBlock::new();
    arm(&mut t, 0xa2);
    assert_eq!(t.read32(TCNTO4), 0xa2, "the live counter, latched at start");
    t.write32(TCNTO4, 0xdead_beef);
    assert_ne!(t.read32(TCNTO4), 0xdead_beef,
        "a 32-bit read of +0x40 ignores storage");
    assert_eq!(t.read32(TCNTO4), 0xa2, "it returns the live counter");
    // Only the 32-bit read synthesizes: other widths of +0x40 are storage
    // (timer.c:269-270) — the deliberate asymmetry Task 2's bus keeps.
    assert_eq!(t.read16(TCNTO4), 0xbeef);
    assert_eq!(t.read8(TCNTO4), 0xef);
}

/// Step until the next tick is complete; whether it completed the cycle.
fn tick(t: &mut TimerBlock) -> bool {
    let before = t.ticks();
    loop {
        let completed = t.on_step();
        if t.ticks() != before {
            assert_eq!(t.ticks(), before + 1, "at the boot speed a step is shorter than a tick");
            return completed;
        }
        assert!(!completed);
    }
}

#[test]
fn a_cycle_of_the_firmwares_reload_is_10_ms() {
    // 80 instructions per 80 µs: 10,000 instructions are 10 ms, and 163 ticks.
    let mut t = TimerBlock::new();
    t.set_steps_per_tick(80);
    arm(&mut t, 162); // the firmware's own reload, 0xa2
    for step in 1..10_000u64 {
        assert!(!t.on_step(), "no callback before 10 ms: step {step}");
        assert_eq!(t.ticks(), step * 163 / 10_000);
        assert_eq!(t.read32(TCNTO4) as u64, 162 - t.ticks());
    }
    assert!(t.on_step(), "the cycle completes at 10 ms");
    assert_eq!((t.cycles(), t.ticks()), (1, 163));
    assert_eq!(t.read32(TCNTO4), 162, "auto-reload puts the counter back at the buffer value");
}

#[test]
fn an_hour_is_360000_cycles_at_any_speed() {
    for speed in [1u32, 7, 80, 93, 800, 5333, 32_000] {
        let mut t = TimerBlock::new();
        t.set_steps_per_tick(speed);
        arm(&mut t, 162);
        // An hour is 45,000,000 times 80 µs.
        let mut left = 45_000_000 * speed as u64;
        while left > 0 {
            left -= t.skip(left);
            if left > 0 {
                t.on_step();
                left -= 1;
            }
        }
        assert_eq!((t.cycles(), t.ticks()), (360_000, 163 * 360_000), "at {speed}");
    }
}

#[test]
fn a_change_of_speed_keeps_the_time() {
    // At any count, just before a tick completes: the rest of it is not more than a tick at the new speed.
    for (from, to) in [(5333u32, 800u32), (32_000, 800), (800, 5333), (93, 1)] {
        for passed in 0..=162u64 {
            let mut t = TimerBlock::new();
            t.set_steps_per_tick(from);
            arm(&mut t, 162);
            let end_of_tick = (from as u64 * 125 * (passed + 1) - 1) / 163;
            for _ in 0..end_of_tick {
                t.on_step();
            }
            assert_eq!(t.ticks(), passed);
            t.set_steps_per_tick(to);
            // The next ten cycles, 100 ms, by skips and steps in turn.
            let mut left = to as u64 * 1250;
            while left > 0 {
                left -= t.skip(left.min(1000));
                assert!(t.read32(TCNTO4) <= 162, "{from} to {to} after {passed}: {}", t.read32(TCNTO4));
                if left > 0 {
                    t.on_step();
                    left -= 1;
                }
            }
            assert!((10..=11).contains(&t.cycles()), "{from} to {to} after {passed}: {} cycles", t.cycles());
        }
    }
    // Ten minutes with a change every 4 ms.
    let speeds = [32_000u32, 800, 5333, 93, 1600, 8000, 801];
    let mut t = TimerBlock::new();
    arm(&mut t, 162);
    for i in 0..150_000 {
        let speed = speeds[i % speeds.len()];
        t.set_steps_per_tick(speed);
        let mut left = speed as u64 * 50;
        while left > 0 {
            left -= t.skip(left);
            if left > 0 {
                t.on_step();
                left -= 1;
            }
        }
    }
    assert!((59_998..=60_000).contains(&t.cycles()), "{} cycles in ten minutes", t.cycles());
}

#[test]
fn passing_and_skipping_are_the_same_as_stepping() {
    for speed in [1u32, 2, 3, 80, 93, 801] {
        let make = || {
            let mut t = TimerBlock::new();
            t.set_steps_per_tick(speed);
            arm(&mut t, 5);
            t
        };
        let (mut stepped, mut passed, mut skipped) = (make(), make(), make());
        let state = |t: &TimerBlock| (t.ticks(), t.cycles(), t.read32(TCNTO4));
        let mut at = 0u64;
        for size in (1..2_000u64).map(|i| i * 37 % 211 + 1) {
            for _ in 0..size {
                stepped.on_step();
            }
            let mut left = size;
            while left > 0 {
                let n = passed.room(left);
                passed.pass(n, true);
                left -= n;
                if left > 0 {
                    passed.on_step();
                    left -= 1;
                }
            }
            left = size;
            while left > 0 {
                left -= skipped.skip(left);
                if left > 0 {
                    skipped.on_step();
                    left -= 1;
                }
            }
            at += size;
            assert_eq!(state(&passed), state(&stepped), "speed {speed}, step {at}: room and pass");
            assert_eq!(state(&skipped), state(&stepped), "speed {speed}, step {at}: skip");
        }
        assert!(stepped.cycles() > 3);
    }
}

#[test]
fn a_stopped_timer_freezes() {
    let mut t = TimerBlock::new();
    arm(&mut t, 10);
    for _ in 0..3 {
        tick(&mut t);
    }
    assert_eq!(t.read32(TCNTO4), 7);
    t.write32(TCON, TCON_AUTO_RELOAD); // start bit cleared
    for _ in 0..50 {
        assert!(!t.on_step(), "a stopped timer does not fire");
    }
    assert_eq!(t.ticks(), 3, "a stopped timer does not advance");
    assert_eq!(t.read32(TCNTO4), 7, "TCNTO4 reads back the frozen counter");
}

#[test]
fn one_shot_mode_stops_at_cycle_end() {
    let mut t = TimerBlock::new();
    t.write32(TCNTB4, 2);
    t.write32(TCON, TCON_MANUAL_UPDATE); // latch, auto-reload off
    t.write32(TCON, TCON_START); // start, auto-reload off
    assert!(!tick(&mut t)); // 2 -> 1
    assert!(!tick(&mut t)); // 1 -> 0
    assert!(tick(&mut t), "counter at 0 with no reload: the one cycle fires");
    assert_eq!(t.cycles(), 1);
    assert_eq!(t.ticks(), 3);
    assert_eq!(t.read32(TCNTO4), 0);
    for _ in 0..1_000 {
        assert!(!t.on_step(), "the timer is stopped after its one cycle");
    }
    assert_eq!(t.cycles(), 1);
    assert_eq!(t.ticks(), 3, "no further cycle fires");
}

#[test]
fn manual_update_latches_the_buffer() {
    let mut t = TimerBlock::new();
    t.write32(TCNTB4, 5);
    assert_eq!(t.read32(TCNTO4), 0, "a bare TCNTB4 write does not move the counter");
    t.write32(TCON, TCON_MANUAL_UPDATE);
    assert_eq!(t.read32(TCNTO4), 5, "manual update latches TCNTB4 into the counter");
    t.write32(TCON, TCON_START);
    for _ in 0..5 {
        tick(&mut t);
    }
    assert_eq!(t.read32(TCNTO4), 0, "the counter counted down from the latched 5");
    assert!(tick(&mut t), "the cycle completes exactly where the latch said");
    assert_eq!(t.cycles(), 1);
}

#[test]
fn the_ratio_is_honoured() {
    let mut t = TimerBlock::new();
    assert_eq!(t.steps_per_tick(), DEFAULT_STEPS_PER_TICK);
    t.set_steps_per_tick(1);
    assert_eq!(t.steps_per_tick(), 1);
    arm(&mut t, 162);
    for step in 1..=125u64 {
        // One instruction per 80 µs: 125 of them are 10 ms.
        assert_eq!(t.on_step(), step == 125, "step {step}");
        assert_eq!(t.ticks(), step * 163 / 125);
    }
    assert_eq!(t.cycles(), 1);
    // A zero ratio would stop the clock while claiming to run — refused.
    let refused = std::panic::catch_unwind(std::panic::AssertUnwindSafe(|| {
        t.set_steps_per_tick(0);
    }));
    assert!(refused.is_err(), "set_steps_per_tick(0) panics");
}

// ---- Task 2 integration: the block on the bus, time with instructions ----

/// The firmware's own timer bring-up writes, measured on this fixture:
/// TCNTB4 = 0xa2,
/// then TCON 0x0060_0000 (auto-reload + manual update), then 0x0050_0000
/// (auto-reload + start).
fn arm_through_the_bus(soc: &mut prime_core::Soc) {
    soc.cpu.bus.write32(BASE + TCNTB4, 0xa2);
    soc.cpu.bus.write32(BASE + TCON, 0x0060_0000);
    soc.cpu.bus.write32(BASE + TCON, 0x0050_0000);
}

#[test]
fn the_firmwares_timer_writes_read_back() {
    let Some(mut soc) = boot() else { return };
    arm_through_the_bus(&mut soc);
    // TCON reads back the last write verbatim — the RMW contract the
    // firmware's own `ldr/bic/orr/str` sequence at 0x306c3060 depends on.
    assert_eq!(soc.cpu.bus.read32(BASE + TCON), 0x0050_0000);
    assert_eq!(soc.cpu.bus.read32(BASE + TCNTB4), 0xa2);
}

#[test]
fn the_block_is_no_longer_unmapped() {
    let Some(mut soc) = boot() else { return };
    // P3: `GetActiveLCD` hands out a zeroed 320x240x4 pane (~300 KB) during
    // early bring-up, which adds ~307,237 zeroing instructions before the
    // timer config runs (bringing the third timer write from step 81,808 to
    // step 389,045). 450,000 steps covers the full bring-up sequence cleanly.
    let report = soc.run(450_000);
    assert!(report.unmapped.iter().all(|a| !(BASE..BASE + 0x44).contains(a)),
        "the timer block is a mapped device now: {:?}", report.unmapped);
    // The traffic is still recorded: the firmware's real timer config shows
    // up in the device-write log and the first-touch log.
    assert_eq!(report.device_writes.len(), 3, "the bring-up's three writes");
    // The three writes and their order; the instruction addresses are not
    // pinned, so they are only required to lie in its code.
    let writes: Vec<_> = report
        .device_writes
        .iter()
        .map(|&(addr, size, pc, value)| (addr, size, pc, value))
        .collect();
    let values: Vec<(u32, u32)> = writes.iter().map(|w| (w.0, w.3)).collect();
    assert_eq!(
        values,
        [(BASE + TCNTB4, 0xa2), (BASE + TCON, 0x0060_0000), (BASE + TCON, 0x0050_0000)],
        "the bring-up's three writes, in order: {writes:?}"
    );
    for &(_, size, pc, _) in &writes {
        assert_eq!(size, 4);
        assert!((0x3060_0000..0x3100_0000).contains(&pc), "written by firmware code, pc 0x{pc:08x}");
    }
    assert!(
        report.first_mmio.iter().any(|t| t.addr == BASE + TCNTB4 && t.write && t.pc == writes[0].2),
        "the first timer touch is still recorded: {:?}",
        report.first_mmio
    );
}

#[test]
fn ticks_advance_with_executed_instructions() {
    // Armed before the run: 10,000 steps at the boot speed are 10 ms, the
    // 163-tick cycle of reload 0xa2 — one cycle completes on the last step.
    let Some(mut soc) = boot() else { return };
    soc.cpu.bus.timer.set_steps_per_tick(80);
    arm_through_the_bus(&mut soc);
    let report = soc.run(10_000);
    assert_eq!(report.steps, 10_000, "the run ends on the budget, not a fault");
    assert_eq!(report.ticks, 163, "one full counter cycle of ticks");
    assert!(report.timer_pending >= 1, "one cycle completed and is pending");
    // The start bit never set: time never starts. The firmware arms the
    // timer later than this budget (measured: no MMIO at 10,000 steps), so
    // the report's zero is the block's own, not the firmware's.
    let Some(mut soc) = boot() else { return };
    soc.cpu.bus.timer.set_steps_per_tick(80);
    let report = soc.run(10_000);
    assert_eq!(report.ticks, 0, "with the start bit never set, no tick elapses");
    assert_eq!(report.timer_pending, 0);
}

/// The firmware's millisecond counter, which TICKS and TEVAL show, runs with the
/// clock that `GetSysTime` and the sleeps use: 0x306073c8 adds 10 to it at each
/// callback.
#[test]
fn the_firmwares_milliseconds_are_the_clocks() {
    const MILLISECONDS: u32 = 0x30d6_9dc0;
    let _serial = support::SERIAL.lock().unwrap_or_else(|held| held.into_inner());
    prime_core::svc::reset();
    let Some(mut soc) = boot() else { return };
    let read = |soc: &mut prime_core::Soc| {
        (soc.cpu.bus.read32(MILLISECONDS) as i64, prime_core::svc::clock_ms(&soc.cpu) as i64)
    };
    soc.run(5_000_000);
    let (counted, clock) = read(&mut soc);
    soc.run(20_000_000);
    let (counted_later, clock_later) = read(&mut soc);
    let (counted, clock) = (counted_later - counted, clock_later - clock);
    assert!(clock >= 19_000, "{clock} ms passed");
    assert!((counted - clock).abs() <= 20, "the firmware counted {counted} ms in {clock} ms");
}
