// SPDX-License-Identifier: GPL-2.0-or-later
//! The minus sign and the exponent on the glass, as HP's emulator draws them (compared under Wine): the sign of a negative
//! number is a small raised bar IN the first cell of its line and the digits follow in the next cell, a number with an
//! exponent shows E, the exponent's sign (the same bar) and its digits in the cells after the mantissa, and the glass has
//! no segments outside the 70x14 dots and the 30 annunciators. (Eric's drawing puts the sign in a margin left of the
//! first cell and a 15th position at the right; neither the firmware nor HP's emulator has them.)
use core35s::display::column;
use core35s::Machine;

const SEC: u64 = core35s::CPU_HZ;
const BAR: [u8; 5] = [0, 32, 32, 32, 32];

fn tap(m: &mut Machine, k: (usize, usize)) { m.set_key(k.0, k.1, true); m.run(SEC / 16); m.set_key(k.0, k.1, false); m.run(SEC / 2); }
fn machine() -> Option<Machine> {
    let p = std::env::var("CORE35S_ROM").ok()?;
    let mut m = Machine::new(core35s::rom_from_image(&std::fs::read(p).ok()?).ok()?);
    m.run(7 * SEC); tap(&mut m, (0, 0)); m.run(3 * SEC);
    Some(m)
}
fn no_segment_outside_the_dots(m: &Machine) {
    let mapped: std::collections::HashSet<_> = (0..70).map(column).collect();
    for row in 1..=14usize {
        for b in 0..16usize {
            let v = m.bus.ram[0x3e00 + row * 16 + b];
            for bit in 0..8 { let mask = 1u8 << bit; assert!(v & mask == 0 || mapped.contains(&(b, mask)), "row {row} byte {b} mask {mask:#x}"); }
        }
    }
    for row in [0usize, 15] { for b in 9..16 { assert_eq!(m.bus.ram[0x3e00 + row * 16 + b], 0, "annunciator row {row} byte {b}"); } }
}

#[test]
fn a_negative_number_has_its_sign_in_the_first_cell_and_its_digits_after_it() {
    let Some(mut m) = machine() else { return };
    tap(&mut m, (8, 3)); tap(&mut m, (6, 3)); // 4 +/-
    m.run(SEC);
    assert_eq!(m.cell_columns(1, 0), BAR, "the sign: one bar, second row of the cell");
    assert_eq!(m.char_at(1, 1), '4');
    assert_eq!(m.char_at(1, 2), ' ');
    no_segment_outside_the_dots(&m);
    tap(&mut m, (5, 4)); // ENTER: both lines show -4.0000
    m.run(SEC);
    for line in 0..2 { assert_eq!(m.cell_columns(line, 0), BAR, "line {line}"); assert_eq!(m.char_at(line, 1), '4'); assert!(m.radix(line, 1)); }
    no_segment_outside_the_dots(&m);
}

#[test]
fn an_exponent_shows_e_its_sign_and_its_digits_after_the_mantissa() {
    let Some(mut m) = machine() else { return };
    for k in [(9, 4), (10, 3), (7, 1), (5, 1), (9, 3), (10, 4), (6, 3), (5, 4)] { tap(&mut m, k); } // 1.5 E 20 +/- ENTER
    m.run(SEC);
    assert_eq!(m.char_at(1, 0), '1');
    assert_eq!(m.char_at(1, 1), '5');
    assert_eq!(m.cell_columns(1, 5), [62, 42, 42, 34, 0], "E");
    assert_eq!(m.cell_columns(1, 6), BAR, "the exponent's sign is the same bar");
    assert_eq!((m.char_at(1, 7), m.char_at(1, 8), m.char_at(1, 9)), ('2', '0', ' '));
    no_segment_outside_the_dots(&m);
}

#[test]
fn a_twelve_digit_negative_number_runs_out_of_cells_as_it_does_in_hp_s_emulator() {
    let Some(mut m) = machine() else { return };
    // DISPLAY ALL, then -1.23456789012E-20: sign, 12 digits and E fill the 14 cells; the exponent is behind the arrows
    for k in [(7, 4), (0, 3), (8, 3)] { tap(&mut m, k); }
    for k in [(9, 4), (10, 3), (9, 3), (9, 1), (8, 3), (7, 1), (8, 1), (7, 3), (6, 1), (6, 2), (10, 4), (9, 4), (9, 3), (5, 1), (9, 3), (10, 4), (6, 3), (5, 4), (6, 3)] { tap(&mut m, k); }
    m.run(SEC);
    assert_eq!(m.cell_columns(1, 0), BAR);
    assert_eq!(m.char_at(1, 1), '1');
    assert_eq!(m.cell_columns(0, 12), [62, 42, 42, 34, 0], "E ends line 1 at cell 12, then the three dots of 'more to the right'");
    no_segment_outside_the_dots(&m);
}
