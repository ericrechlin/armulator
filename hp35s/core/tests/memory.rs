// SPDX-License-Identifier: GPL-2.0-or-later
//! The report of stack, variables, statistics and settings, with the user's own firmware image (CORE35S_ROM; skipped
//! without it).
use core35s::display::*;
use core35s::memory::report;
use core35s::Machine;

const SEC: u64 = core35s::CPU_HZ;
const ENTER: (usize, usize) = (5, 4);
const CHS: (usize, usize) = (6, 3);
const DOT: (usize, usize) = (10, 3);
const EEX: (usize, usize) = (5, 1);
const YELLOW: (usize, usize) = (7, 4);
const BLUE: (usize, usize) = (8, 4);
const STO: (usize, usize) = (3, 4);
const MODE: (usize, usize) = (2, 1);

fn digit(c: char) -> (usize, usize) {
    match c { '0' => (10, 4), '1' => (9, 4), '2' => (9, 3), '3' => (9, 1), '4' => (8, 3), '5' => (7, 1), '6' => (8, 1), '7' => (7, 3), '8' => (6, 1), '9' => (6, 2), _ => panic!() }
}
fn machine() -> Option<Machine> {
    let p = std::env::var("CORE35S_ROM").ok()?;
    let mut m = Machine::new(core35s::rom_from_image(&std::fs::read(p).ok()?).ok()?);
    run(&mut m, 7 * SEC); tap(&mut m, (0, 0)); run(&mut m, 3 * SEC);
    Some(m)
}
fn run(m: &mut Machine, cycles: u64) { m.run(cycles); }
fn tap(m: &mut Machine, k: (usize, usize)) { m.set_key(k.0, k.1, true); run(m, SEC / 2); m.set_key(k.0, k.1, false); run(m, SEC); }
/// Type a number: digits, '.', '-' (CHS after the digits), 'e' (EEX) and enter it.
fn enter(m: &mut Machine, text: &str) {
    for ch in text.chars() {
        match ch { '.' => tap(m, DOT), '-' => tap(m, CHS), 'e' => tap(m, EEX), 'E' => tap(m, ENTER), d => tap(m, digit(d)) }
    }
}
fn get(r: &str, section: &str, name: &str) -> String {
    r.lines().filter_map(|l| { let f: Vec<&str> = l.split('\t').collect(); (f.len() == 3 && f[0] == section && f[1] == name).then(|| f[2].to_string()) }).next().unwrap_or_default()
}

#[test]
fn stack_and_last_x() {
    let Some(mut m) = machine() else { return };
    enter(&mut m, "1.5E20E300.25-E4000E");
    run(&mut m, 2 * SEC);
    let r = report(&m);
    assert_eq!((get(&r, "stack", "X").as_str(), get(&r, "stack", "Y").as_str(), get(&r, "stack", "Z").as_str(), get(&r, "stack", "T").as_str()),
        ("4000", "4000", "-300.25", "20"));
    let mut m = machine().unwrap();
    enter(&mut m, "2E7");
    tap(&mut m, (10, 2));
    run(&mut m, 3 * SEC);
    let r = report(&m);
    assert_eq!((get(&r, "stack", "X").as_str(), get(&r, "stack", "Last x").as_str()), ("9", "7"));
}

#[test]
fn numbers_with_exponents() {
    let Some(mut m) = machine() else { return };
    enter(&mut m, "1.23456789012e5E");
    enter(&mut m, "4.5e-7");
    tap(&mut m, ENTER);
    run(&mut m, 2 * SEC);
    let r = report(&m);
    assert_eq!((get(&r, "stack", "X").as_str(), get(&r, "stack", "Y").as_str()), ("0.00000045", "0.00000045"));
    assert_eq!(get(&r, "stack", "Z"), "123456.789012");
}

#[test]
fn variables_hold_their_values() {
    let Some(mut m) = machine() else { return };
    enter(&mut m, "7E");
    for letter in [(2, 4), (1, 4), (1, 3)] { tap(&mut m, BLUE); tap(&mut m, STO); tap(&mut m, letter); }
    enter(&mut m, "1.59-E"); // -1.59 into Z
    tap(&mut m, BLUE); tap(&mut m, STO); tap(&mut m, (9, 1));
    run(&mut m, 2 * SEC);
    let r = report(&m);
    assert_eq!((get(&r, "register", "A").as_str(), get(&r, "register", "B").as_str(), get(&r, "register", "C").as_str(), get(&r, "register", "Z").as_str()), ("7", "7", "7", "-1.59"));
    assert_eq!(get(&r, "register", "D"), "0");
}

#[test]
fn statistics_sums() {
    let Some(mut m) = machine() else { return };
    for (y, x) in [("3", "10"), ("4", "20")] { enter(&mut m, y); tap(&mut m, ENTER); enter(&mut m, x); tap(&mut m, (10, 1)); }
    run(&mut m, 2 * SEC);
    let r = report(&m);
    let g = |n: &str| get(&r, "statistics", n);
    assert_eq!((g("n").as_str(), g("Σx").as_str(), g("Σy").as_str(), g("Σx²").as_str(), g("Σy²").as_str(), g("Σxy").as_str()), ("2", "30", "7", "500", "25", "110"));
}

#[test]
fn modes_and_flags() {
    let Some(mut m) = machine() else { return };
    let r = report(&m);
    assert_eq!((get(&r, "state", "Mode").as_str(), get(&r, "state", "Angle").as_str(), get(&r, "state", "Base").as_str()), ("RPN", "Degrees", "DEC"));
    tap(&mut m, MODE); tap(&mut m, digit('2'));
    assert_eq!(get(&report(&m), "state", "Angle"), "Radians");
    tap(&mut m, MODE); tap(&mut m, digit('3'));
    assert_eq!(get(&report(&m), "state", "Angle"), "Grads");
    tap(&mut m, MODE); tap(&mut m, digit('4'));
    assert_eq!(get(&report(&m), "state", "Mode"), "Algebraic");
    tap(&mut m, BLUE); tap(&mut m, digit('1')); tap(&mut m, digit('2'));
    assert_eq!(get(&report(&m), "state", "Base"), "HEX");
    tap(&mut m, YELLOW); tap(&mut m, (0, 4)); tap(&mut m, digit('1')); tap(&mut m, digit('3'));
    assert_eq!((get(&report(&m), "flag", "3").as_str(), get(&report(&m), "flag", "2").as_str()), ("1", "0"));
    let _ = ANN_RPN;
}

#[test]
fn display_format() {
    let Some(mut m) = machine() else { return };
    assert_eq!(get(&report(&m), "state", "Display"), "FIX 4");
    // DISPLAY is yellow and the left arrow; then the menu: 1 FIX, 2 SCI, 3 ENG, 4 ALL, and the number of digits
    for (menu, digits, want) in [('1', Some('2'), "FIX 2"), ('1', Some('7'), "FIX 7"), ('2', Some('3'), "SCI 3"), ('3', Some('2'), "ENG 2"), ('4', None, "ALL")] {
        tap(&mut m, YELLOW); tap(&mut m, (0, 3)); tap(&mut m, digit(menu));
        if let Some(d) = digits { tap(&mut m, digit(d)); }
        assert_eq!(get(&report(&m), "state", "Display"), want);
    }
}
