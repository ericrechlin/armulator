// SPDX-License-Identifier: GPL-2.0-or-later
//! Keys typed while the firmware is still opening a screen reach that screen,
//! not the one under it.

mod support;
use prime_core::{feed::Fnv64, svc, Soc, Vfs};
use support::{boot, workspace, SERIAL};

const KEY_ESC: u16 = 1;
const KEY_VARS: u16 = 65;
const KEY_SHIFT: u16 = 139;
const KEY_PLUS: u16 = 185;
const KEY_ON: u16 = 131;

/// A 100 MIPS calculator, about what a browser manages.
const STEPS_PER_TICK: u32 = 8_000;

fn run(soc: &mut Soc, ms: u64) {
    soc.run(ms * 1000 * STEPS_PER_TICK as u64 / 80);
}

fn key(soc: &mut Soc, code: u16, down: bool, then_ms: u64) {
    assert!(svc::queue_key_event(code, down));
    run(soc, then_ms);
}

fn press(soc: &mut Soc, code: u16, then_ms: u64) {
    key(soc, code, true, 100);
    key(soc, code, false, then_ms);
}

/// The screen below the title bar, whose clock moves.
fn screen(soc: &Soc) -> u64 {
    let lcd = svc::active_lcd(&soc.cpu).expect("the firmware set up its screen");
    let start = (lcd.buffer_va - soc.cpu.bus.base) as usize;
    let mut hash = Fnv64::new();
    hash.write(&soc.cpu.bus.ram[start + 20 * 320 * 4..start + 320 * 240 * 4]);
    hash.finish()
}

fn home_screen() -> Option<Soc> {
    svc::reset();
    let mut soc = boot()?;
    soc.cpu.bus.timer.set_steps_per_tick(STEPS_PER_TICK);
    svc::attach_workspace(Vfs::from_dir(&workspace()).unwrap());
    support::finish_first_run(&mut soc, STEPS_PER_TICK);
    run(&mut soc, 1_000);
    Some(soc)
}

/// Shift, Vars opens the character table, which takes most of a second to
/// draw. A key typed meanwhile used to leave it on the screen, deaf to Esc.
#[test]
fn a_key_typed_while_the_character_table_opens_does_not_hang_it() {
    let _guard = SERIAL.lock().unwrap_or_else(|e| e.into_inner());
    let Some(mut soc) = home_screen() else { return };
    let home = screen(&soc);

    press(&mut soc, KEY_SHIFT, 100);
    press(&mut soc, KEY_VARS, 100);
    assert_eq!(screen(&soc), home, "the table is not drawn yet");
    press(&mut soc, KEY_PLUS, 3_000);
    assert_ne!(screen(&soc), home, "the table is open");
    press(&mut soc, KEY_ESC, 3_000);
    assert_eq!(screen(&soc), home, "Esc closes it");
    press(&mut soc, KEY_PLUS, 1_000);
    assert_ne!(screen(&soc), home, "and Home takes keys again");
}

/// On stops a runaway program, so it cannot wait for a busy calculator.
#[test]
fn a_busy_calculator_still_takes_on_at_once() {
    let _guard = SERIAL.lock().unwrap_or_else(|e| e.into_inner());
    let Some(mut soc) = home_screen() else { return };
    press(&mut soc, KEY_SHIFT, 100);
    press(&mut soc, KEY_VARS, 100); // busy drawing the table from here
    key(&mut soc, KEY_PLUS, true, 20);
    assert_eq!(svc::queued_input(), 1, "another key waits");
    key(&mut soc, KEY_ON, true, 20);
    assert_eq!(svc::queued_input(), 0, "On does not, nor what was ahead of it");
}
