// SPDX-License-Identifier: GPL-2.0-or-later
//! The report of stack, variables, statistics and settings, and the saved state.
mod common;
use common::*;
use core35s::memory33s::report;

fn get(r: &str, section: &str, name: &str) -> String {
    r.lines().filter_map(|l| { let f: Vec<&str> = l.split('\t').collect(); (f.len() == 3 && f[0] == section && f[1] == name).then(|| f[2].to_string()) }).next().unwrap_or_default()
}
fn stack(r: &str) -> [String; 4] { ["X", "Y", "Z", "T"].map(|n| get(r, "stack", n)) }

#[test]
fn stack_and_last_x() {
    let Some(mut m) = rpn() else { return };
    press(&mut m, "1 ENTER 2 . 5 ENTER 3 CHS ENTER 4 E 2 0 CHS");
    press(&mut m, "ENTER");
    let r = report(&m);
    assert_eq!(stack(&r), ["4e-20", "4e-20", "-3", "2.5"].map(String::from));
    press(&mut m, "C 9 +");
    let r = report(&m);
    assert_eq!(get(&r, "stack", "Last x"), "9");
}

#[test]
fn variables_statistics_and_settings() {
    let Some(mut m) = rpn() else { return };
    press(&mut m, "1 . 5 STO EXP 2 STO LN 3 CHS STO 0 4 STO . 5 STO 3");
    press(&mut m, "ENTER 7 ENTER 9 SP 1 1 ENTER 1 3 SP");
    let r = report(&m);
    for (name, value) in [("A", "1.5"), ("B", "2"), ("C", "0"), ("Y", "5"), ("Z", "-3"), ("i", "4")] {
        assert_eq!(get(&r, "register", name), value, "{name}");
    }
    for (name, value) in [("n", "2"), ("Σx", "22"), ("Σy", "18"), ("Σx²", "250"), ("Σy²", "170"), ("Σxy", "206")] {
        assert_eq!(get(&r, "statistics", name), value, "{name}");
    }
    assert_eq!((get(&r, "state", "Mode"), get(&r, "state", "Angle"), get(&r, "state", "Base"), get(&r, "state", "Display")),
        ("RPN".into(), "Degrees".into(), "DEC".into(), "FIX 4".into()));
    press(&mut m, "C DISPLAY 2 5 MODES 2 R * 1 3");
    let r = report(&m);
    assert_eq!((get(&r, "state", "Angle"), get(&r, "state", "Display"), get(&r, "flag", "3"), get(&r, "flag", "2")),
        ("Radians".into(), "SCI 5".into(), "1".into(), "0".into()));
    press(&mut m, "C DISPLAY 4 MODES 3 L * 2");
    let r = report(&m);
    assert_eq!((get(&r, "state", "Angle"), get(&r, "state", "Display"), get(&r, "state", "Base")), ("Grads".into(), "ALL".into(), "HEX".into()));
}

#[test]
fn a_saved_state_comes_back_also_from_off() {
    let Some(mut m) = rpn() else { return };
    press(&mut m, "4 2 STO EXP L C");
    m.run(2 * SEC);
    let saved = m.save();
    let mut n = machine().unwrap();
    assert!(n.load(&saved));
    n.run(SEC);
    assert!(n.off());
    press(&mut n, "C");
    assert_eq!(n.text(1), "42.0000");
    assert_eq!(get(&report(&n), "register", "A"), "42");
    assert!(!n.load(&saved[..saved.len() - 1]));
}
