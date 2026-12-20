// SPDX-License-Identifier: GPL-2.0-or-later
//! The page sets the calculator's clock to the computer's time.

mod support;

use prime_core::svc;
use support::{boot, call, scratch, SERIAL};

const GET_SYS_TIME: u32 = 0x100a5;

#[test]
fn the_guest_reads_the_time_the_host_set_and_it_runs_on() {
    let _serial = SERIAL.lock().unwrap_or_else(|held| held.into_inner());
    let Some(mut soc) = boot() else { return };
    svc::reset();
    soc.run(1_000_000);
    // 2026-12-16 12:34:56, a Wednesday.
    svc::set_clock(&soc.cpu, 1_797_424_496);
    let buf = scratch(&soc, 1);
    let read = |soc: &mut prime_core::Soc| {
        call(soc, GET_SYS_TIME, [buf, 0, 0, 0]);
        // year, month, weekday, day, hour, minute, second
        core::array::from_fn::<u16, 7, _>(|i| soc.cpu.bus.read16(buf + 2 * i as u32) as u16)
    };
    assert_eq!(read(&mut soc), [2026, 12, 3, 16, 12, 34, 56]);
    soc.cpu.instructions += 5_000_000; // 5 s at the boot speed
    let later = read(&mut soc);
    assert_eq!(later[..6], [2026, 12, 3, 16, 12, 35]);
    assert!((1..=2).contains(&later[6]), "{later:?}");
}
