//! The time in the title bar follows the clock the page sets, at once.

mod support;
use prime_core::{feed::Fnv64, svc, Soc, Vfs};
use support::{boot, workspace, SERIAL};

/// A 100 MIPS calculator, about what a browser manages.
const STEPS_PER_TICK: u32 = 8_000;

fn run(soc: &mut Soc, ms: u64) {
    soc.run(ms * 1000 * STEPS_PER_TICK as u64 / 80);
}

/// The title bar's clock, at the right of the first rows of the screen.
fn clock(soc: &Soc) -> u64 {
    let lcd = svc::active_lcd(&soc.cpu).expect("the firmware set up its screen");
    let start = (lcd.buffer_va - soc.cpu.bus.base) as usize;
    let mut hash = Fnv64::new();
    for row in 0..14 {
        let at = start + (row * 320 + 262) * 4;
        hash.write(&soc.cpu.bus.ram[at..at + 50 * 4]);
    }
    hash.finish()
}

#[test]
fn a_jump_of_the_clock_shows_in_the_title_bar_within_a_second() {
    let _guard = SERIAL.lock().unwrap_or_else(|e| e.into_inner());
    svc::reset();
    let Some(mut soc) = boot() else { return };
    soc.cpu.bus.timer.set_steps_per_tick(STEPS_PER_TICK);
    svc::attach_workspace(Vfs::from_dir(&workspace()).unwrap());
    support::finish_first_run(&mut soc, STEPS_PER_TICK);
    // 2026-12-16 10:00:00 and 10:00:30, then three hours later.
    svc::set_clock(&soc.cpu, 1_797_415_200);
    run(&mut soc, 4_000);
    svc::set_clock(&soc.cpu, 1_797_415_200 + 4);
    run(&mut soc, 1_000);
    let morning = clock(&soc);

    // A correction of under two seconds is nothing to show or to wake up for.
    svc::set_clock(&soc.cpu, 1_797_415_200 + 5);
    assert_eq!(svc::queued_input(), 0);

    svc::set_clock(&soc.cpu, 1_797_415_200 + 3 * 3600);
    assert_eq!(svc::queued_input(), 1);
    run(&mut soc, 1_000);
    assert_ne!(clock(&soc), morning, "the title bar shows 13:00, not 10:00");
}
