// SPDX-License-Identifier: GPL-2.0-or-later
//! A saved state goes on as the calculator it was taken from, and one that has frozen says so, so that the page does not
//! store it. The tests with the firmware need FIRMWARE and fail without it.
#[path = "../../../lite/tests/firmware.rs"]
mod firmware;
use core39::Machine;

/// A calculator waiting for keys in Home.
fn started() -> Machine {
    let mut m = empty();
    m.press(4, 1600); m.press(4, 1800);
    m.run_to_tick(2200);
    assert!(m.sound() && m.bus.faults == 0, "it starts");
    m
}
fn empty() -> Machine {
    let mut m = Machine::new();
    firmware::taken("FIRMWARE", m.load_firmware(&firmware::image("FIRMWARE")));
    m.fast_idle = true;
    m
}
fn opened(state: &[u8]) -> Machine { let mut m = empty(); m.load_state(state).unwrap(); m }
/// The pictures after each of a few keys, all taken and without a memory fault.
fn keys(m: &mut Machine, what: &str) -> Vec<u64> {
    let faults = m.bus.faults;
    let pictures: Vec<u64> = [32u8, 45, 33, 50, 5, 6, 11, 32].iter().map(|&key| {
        let t = m.ticks();
        m.press(key, t + 1);
        m.run_to_tick(t + 60);
        assert!(m.sound() && !m.busy() && m.bus.keyq.is_empty() && m.bus.faults == faults, "{what}: key {key}");
        m.frame_hash().unwrap()
    }).collect();
    assert!(pictures.windows(2).filter(|w| w[0] != w[1]).count() >= 4, "{what}: the keys show");
    pictures
}

#[test]
fn a_saved_calculator_opens_and_takes_keys_as_before() {
    let mut m = started();
    let state = m.save_state();
    let mut other = opened(&state);
    assert_eq!(keys(&mut other, "opened"), keys(&mut m, "the one it was saved from"));
    // and what it saves then opens as well
    assert_eq!(keys(&mut opened(&other.save_state()), "opened again"), keys(&mut m, "still the first"));
}

#[test]
fn a_calculator_at_work_is_worth_saving_and_a_lost_one_is_not() {
    let first = started();
    let mut m = opened(&first.save_state());
    assert!(!m.sound(), "nothing has run yet");
    let t = m.ticks(); m.run_to_tick(t + 3);
    assert!(m.sound());
    // the processor in empty memory with its interrupts off, as a hang leaves it
    let mut lost = opened(&m.save_state());
    lost.run_to_tick(t + 6);
    lost.cpu.set_cpsr(0xD3); lost.cpu.pc = 0x100; lost.cpu.r[13] = 0; lost.cpu.r[14] = 0;
    lost.run_to_tick(t + 12);
    assert!(!lost.sound());
    lost.run_to_tick(t + 300);
    assert!(!lost.sound() && lost.busy());
    lost.press(32, t + 301); lost.run_to_tick(t + 310);
    assert!(!lost.warm_reset() || lost.ticks() < t + 6, "the state to go back to is not one of the lost calculator");
}

#[test]
fn a_cut_off_end_is_refused() {
    let state = Machine::new().save_state();
    let mut m = Machine::new();
    for cut in [1, 5, 20, 60] { assert!(m.load_state(&state[..state.len() - cut]).is_err(), "{cut}"); }
    assert!(m.load_state(&state).is_ok());
}

#[test]
fn memory_that_was_empty_when_saved_is_empty_again() {
    // Also where a new calculator has something, the runtime's pages among them.
    let page = 0x70_1000..0x70_2000;
    let mut m = Machine::new();
    assert!(m.bus.ram[page.clone()].iter().any(|&b| b != 0), "the runtime reaches into this page");
    m.bus.ram[page.clone()].fill(0);
    let state = m.save_state();
    let mut other = Machine::new();
    other.load_state(&state).unwrap();
    assert!(other.bus.ram[page].iter().all(|&b| b == 0));
    assert!(other.bus.ram == m.bus.ram);
}

/// The drive is told a sector and a buffer, then the command. The page saves between any two instructions, and what
/// it saves is what the calculator goes on from when the page is opened again.
#[test]
fn a_drive_transfer_that_was_under_way_when_saved_goes_to_its_sector() {
    const DRIVE: u32 = 0x800F_0200;       // sector, buffer, command (1 read, 2 write), status
    let (from, to, sector) = (0x10_0000, 0x11_0000, 5);
    let read = |m: &mut Machine, sector: u32| {
        m.bus.write32(DRIVE, sector); m.bus.write32(DRIVE + 4, to); m.bus.write32(DRIVE + 8, 1);
        (m.bus.read32(to), m.bus.read32(to + 508))
    };
    let mut m = Machine::new();
    m.bus.write32(from, 0x1234_5678); m.bus.write32(from + 508, 0x9ABC_DEF0);
    let first_sector = read(&mut m, 0);
    m.bus.write32(DRIVE, sector); m.bus.write32(DRIVE + 4, from);
    let state = m.save_state();
    let mut other = Machine::new();
    other.load_state(&state).unwrap();
    other.bus.write32(DRIVE + 8, 2);
    assert_eq!(read(&mut other, sector), (0x1234_5678, 0x9ABC_DEF0));
    assert_eq!(read(&mut other, 0), first_sector, "and not to the first sector of the drive");
}

// A one-instruction image suffices to test the input and reset paths without firmware.
fn at_tick(tick: u64) -> Machine {
    let mut m = Machine::new();
    m.load_image(&0xe1a0_0000u32.to_le_bytes()); // MOV r0,r0
    m.cpu.pc = core39::IMAGE_BASE;
    m.bus.ticks = tick;
    m.bus.last_idle = tick;
    m.chunk = 1;
    m
}

#[test]
fn reset_after_load_uses_only_the_new_calculator() {
    let mut a = at_tick(2100);
    a.bus.write32(0x10000, 111);
    a.key_press_hold(50);
    a.key_release(50);
    assert!(a.load_state(b"bad").is_err());
    assert!(a.warm_reset(), "a refused load keeps the checkpoint");
    let mut b = at_tick(100);
    b.bus.write32(0x10000, 222);
    a.load_state(&b.save_state()).unwrap();
    assert!(!a.warm_reset(), "the old checkpoint must be gone");
    a.key_press_hold(50);
    a.bus.write32(0x10000, 333);
    for _ in 0..2 {
        assert!(a.warm_reset());
        assert_eq!((a.ticks(), a.bus.read32(0x10000)), (100, 222));
    }
}

fn up_on_next_tick(m: &mut Machine) -> bool {
    m.bus.force = true;
    m.run(1);
    m.bus.read32(core39::KEY_STATE) & (1 << 9) != 0
}

#[test]
fn key_holds_resume_with_the_saved_clock() {
    let mut m = at_tick(200);
    m.bus.last_idle = 50;
    m.key_press_hold(9);
    m.key_release(9);
    m.press_for(9, 215, 20);
    let snapshot = m.save_state();
    let mut n = at_tick(0);
    n.load_state(&snapshot).unwrap();
    for tick in 201..=236 {
        let live = up_on_next_tick(&mut m);
        assert_eq!(live, tick < 210 || (215..235).contains(&tick), "{tick}");
        assert_eq!(up_on_next_tick(&mut n), live, "{tick}");
    }
    assert!(n.load_state(&snapshot[..snapshot.len() - 1]).is_err());
    assert_eq!(n.ticks(), 236);
}

#[test]
fn reset_drops_later_taps_and_physical_keys() {
    let mut m = at_tick(100);
    m.key_press_hold(50);
    m.key_release(50);
    m.bus.ticks = 2100;
    m.key_press_hold(9);
    m.key_release(9);
    m.key_press_hold(11);
    m.press_for(9, 2202, 30);
    m.bus.ticks = 2200;
    assert!(!up_on_next_tick(&mut m));
    assert!(m.warm_reset());
    assert!(!up_on_next_tick(&mut m));
    assert_eq!(m.key_down, 0);
    m.bus.ticks = 2201;
    assert!(!up_on_next_tick(&mut m));
}

#[test]
fn key_holds_do_not_stick_on_a_physical_key_or_an_older_save() {
    let mut m = at_tick(200);
    m.key_press_hold(9);
    assert!(up_on_next_tick(&mut m));
    let mut state = m.save_state();
    m.load_state(&state).unwrap();
    assert_eq!(m.bus.read32(core39::KEY_STATE), 0);
    assert!(!up_on_next_tick(&mut m));
    // Version 1.0 ends just before the hold deadlines and the scheduled hold count.
    state[3] = 2;
    state.truncate(state.len() - 64 * 8 - 4);
    m.hold_key(9, 30);
    m.load_state(&state).unwrap();
    assert!(!up_on_next_tick(&mut m));
}
