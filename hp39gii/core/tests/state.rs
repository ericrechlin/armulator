// SPDX-License-Identifier: GPL-2.0-or-later
//! A saved state holds the runtime it was saved with, so it must go on with the redirects into that runtime, not
//! with those of the build that reads it. Needs no firmware.
use core39::Machine;

const LOOP: u32 = 0xEAFF_FFFE;            // b .

/// The redirect with the lowest address in a redirects.txt (the first one in a saved state): (address in the
/// firmware, function of the runtime). And how many there are.
fn first(text: &str) -> (u32, u32) {
    let line = |l: &str| { let mut w = l.split_whitespace().map(|w| u32::from_str_radix(w, 16).unwrap()); (w.next().unwrap(), w.next().unwrap()) };
    text.lines().filter(|l| !l.starts_with('#') && !l.trim().is_empty()).map(line).min().unwrap()
}
/// Where the redirects start in a saved state: after their count, with the lowest address first.
fn table_in(state: &[u8], count: usize, call: u32) -> usize {
    let start: Vec<u8> = [(count as u32).to_le_bytes(), call.to_le_bytes()].concat();
    state.windows(8).rposition(|w| w == &start[..]).expect("a saved state has its redirects") + 4
}
fn count(text: &str) -> usize { text.lines().filter(|l| !l.starts_with('#') && !l.trim().is_empty()).count() }
/// Where the processor is after a call of the firmware address `call`.
fn lands(m: &mut Machine, call: u32) -> u32 {
    m.cpu.set_cpsr(0xD3);
    m.cpu.pc = call;
    m.chunk = 100;
    m.run(100);
    m.cpu.pc
}

#[test]
fn a_saved_state_goes_on_with_its_own_redirects() {
    let (call, _) = first(include_str!("../runtime/redirects.txt"));
    let mut m = Machine::new();
    m.bus.write32(0x60_0000, LOOP);
    let mut state = m.save_state();
    // As a build with another runtime saved it: the first redirect (they are in order of address) goes elsewhere.
    let count = count(include_str!("../runtime/redirects.txt"));
    let table = table_in(&state, count, call);
    state[table + 4..table + 8].copy_from_slice(&0x60_0000u32.to_le_bytes());
    let mut other = Machine::new();
    other.load_state(&state).unwrap();
    assert_eq!(lands(&mut other, call), 0x60_0000);
    // and it saves them again
    let again = other.save_state();
    assert_eq!(again[table..table + 8 * count], state[table..table + 8 * count]);
    // A new calculator in the same core is not touched by that.
    let mut fresh = Machine::new();
    fresh.bus.write32(0x60_0000, LOOP);
    assert_ne!(lands(&mut fresh, call), 0x60_0000);
}

#[test]
fn a_state_saved_before_states_had_redirects_goes_on_with_those_of_its_time() {
    let (call, target) = first(include_str!("../runtime/redirects-1.txt"));
    let mut m = Machine::new();
    m.bus.write32(target & !3, LOOP);          // stands for the function of the runtime of that time
    let state = m.save_state();
    let count = count(include_str!("../runtime/redirects.txt"));
    let old = &state[..table_in(&state, count, first(include_str!("../runtime/redirects.txt")).0) - 4];
    let mut other = Machine::new();
    other.load_state(old).unwrap();
    assert_eq!(lands(&mut other, call), target & !3);
}

#[test]
fn a_cut_off_end_is_refused() {
    let state = Machine::new().save_state();
    let mut m = Machine::new();
    let (count, call) = (count(include_str!("../runtime/redirects.txt")), first(include_str!("../runtime/redirects.txt")).0);
    let table = table_in(&state, count, call);
    for end in [state.len() - 5, table + 8 * count + 2, table + 8 * count - 5, table - 2] { assert!(m.load_state(&state[..end]).is_err(), "{}", state.len() - end); }
    assert!(m.load_state(&state[..table + 8 * count]).is_ok(), "as saved before states had the transfers");
    assert!(m.load_state(&state).is_ok());
}

#[test]
fn memory_that_was_empty_when_saved_is_empty_again() {
    // Also where this build's runtime has something: the saved runtime may be a shorter one, with its own variables there.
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
