// SPDX-License-Identifier: GPL-2.0-or-later
//! The points and the commas of the glass. Each cell has a point and a tail that makes it a comma (two segments, see
//! `Machine::comma`). HP's emulator (compared under Wine) shows 1234567.89 as 1,234,567.8900 (radix point with digit
//! grouping), 1.234.567,8900 (radix comma with grouping), 1234567.8900 and 1234567,8900 (without grouping); the DISPLAY menu
//! chooses: 5 point, 6 comma, 7 grouping on, 8 off. With the user's own firmware (CORE35S_ROM); skipped without it.
use core35s::Machine;

const SEC: u64 = core35s::CPU_HZ;
fn tap(m: &mut Machine, k: (usize, usize)) { m.set_key(k.0, k.1, true); m.run(SEC / 16); m.set_key(k.0, k.1, false); m.run(SEC / 2); }
fn digit(c: char) -> (usize, usize) { match c { '1'=>(9,4),'2'=>(9,3),'3'=>(9,1),'4'=>(8,3),'5'=>(7,1),'6'=>(8,1),'7'=>(7,3),'8'=>(6,1),'9'=>(6,2),'0'=>(10,4),'.'=>(10,3), _ => panic!() } }
fn machine() -> Option<Machine> {
    let p = std::env::var("CORE35S_ROM").ok()?;
    let mut m = Machine::new(core35s::rom_from_image(&std::fs::read(p).ok()?).ok()?);
    m.run(7 * SEC); tap(&mut m, (0, 0)); m.run(3 * SEC);
    Some(m)
}
fn display(m: &mut Machine, item: char) { tap(m, (7, 4)); tap(m, (0, 3)); tap(m, digit(item)); }
fn enter_number(m: &mut Machine) {
    for c in "1234567.89".chars() { tap(m, digit(c)); }
    tap(m, (5, 4));
    m.run(SEC);
}
/// "p" for a point, "c" for a comma, "." for none, per cell.
fn marks(m: &Machine, line: usize) -> String {
    (0..14).map(|c| if m.comma(line, c) { 'c' } else if m.radix(line, c) { 'p' } else { '.' }).collect()
}
fn check(radix: char, grouping: char, text: &str, line: &str) {
    let Some(mut m) = machine() else { return };
    display(&mut m, radix);
    display(&mut m, grouping);
    enter_number(&mut m);
    for l in 0..2 { assert_eq!(m.text(l), text, "line {l}"); assert_eq!(marks(&m, l), line, "line {l}"); }
}

#[test]
fn the_firmware_starts_with_a_point_and_grouping() {
    let Some(mut m) = machine() else { return };
    enter_number(&mut m);
    assert_eq!(m.text(1), "1,234,567.8900");
    assert_eq!(marks(&m, 1), "c..c..p.......");
}
#[test]
fn radix_point_with_grouping() { check('5', '7', "1,234,567.8900", "c..c..p......."); }
#[test]
fn radix_comma_with_grouping() { check('6', '7', "1.234.567,8900", "p..p..c......."); }
#[test]
fn radix_point_without_grouping() { check('5', '8', "1234567.8900", "......p......."); }
#[test]
fn radix_comma_without_grouping() { check('6', '8', "1234567,8900", "......c......."); }

#[test]
fn the_tail_is_its_own_segment_next_to_the_point() {
    let Some(mut m) = machine() else { return };
    enter_number(&mut m);
    // the commas after the first and the fourth cell: point at pixel columns 4 and 19, tail at 5 and 20, on both lines
    for (cell, x) in [(0usize, 4usize), (3, 19)] {
        for row in [0usize, 15] {
            let (b1, k1) = core35s::display::column(x);
            let (b2, k2) = core35s::display::column(x + 1);
            assert!(m.bus.ram[0x3e00 + row * 16 + b1] & k1 != 0 && m.bus.ram[0x3e00 + row * 16 + b2] & k2 != 0, "cell {cell} row {row}");
        }
    }
    // and they come back to the page as 14 + 14 point flags and 14 + 14 tail flags after the dots and annunciators
    assert_eq!(core35s::ffi::core35s_display_len(), 70 * 14 + 30 + 56);
}
