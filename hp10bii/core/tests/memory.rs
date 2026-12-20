// SPDX-License-Identifier: GPL-2.0-or-later
//! The report of stack, registers and financial values, with the user's own firmware image (FIRMWARE10B).
use core10b::keys::key;
use core10b::memory::report;
use core10b::Machine;

fn boot() -> Option<Machine> {
    let path = std::env::var("FIRMWARE10B").ok()?;
    let mut m = Machine::new();
    m.load_rom(&std::fs::read(path).ok()?).ok()?;
    m.run_ms(2500);
    Some(m)
}
fn tap(m: &mut Machine, k: (usize, usize)) { m.set_key(k.0, k.1, true); m.run_ms(120); m.set_key(k.0, k.1, false); m.run_ms(180); }
fn number(m: &mut Machine, digits: &str) { for c in digits.chars() { tap(m, if c == '.' { key::POINT } else { key::DIGITS[c as usize - '0' as usize] }); } }
fn line(report: &str, section: &str, name: &str) -> String {
    report.lines().filter_map(|l| { let f: Vec<&str> = l.split('\t').collect(); (f.len() == 3 && f[0] == section && f[1] == name).then(|| f[2].to_string()) }).next().unwrap_or_default()
}

#[test]
fn reports_financial_values_registers_and_mode() {
    let Some(mut m) = boot() else { eprintln!("FIRMWARE10B not set: skipped"); return; };
    for (digits, k) in [("360", key::N), ("6", key::I_YR), ("100000", key::PV)] { number(&mut m, digits); tap(&mut m, k); }
    tap(&mut m, key::PMT);
    number(&mut m, "5000"); tap(&mut m, key::FV);
    let r = report(&m);
    assert_eq!(line(&r, "financial", "N"), "360");
    assert_eq!(line(&r, "financial", "I/YR"), "6");
    assert_eq!(line(&r, "financial", "PV"), "100000");
    assert!(line(&r, "financial", "PMT").starts_with("-599.55"), "{r}");
    assert_eq!(line(&r, "financial", "FV"), "5000");
    assert_eq!(line(&r, "financial", "P/YR"), "12");
    assert_eq!(line(&r, "state", "Mode"), "Chain");
    // store 12 in register 3: orange shift, then RCL is STO
    number(&mut m, "12");
    tap(&mut m, key::ORANGE); tap(&mut m, key::RCL); number(&mut m, "3");
    assert_eq!(line(&report(&m), "register", "3"), "12");
    assert_eq!(line(&report(&m), "register", "0"), "0");
}

#[test]
fn reports_the_rpn_stack() {
    let Some(mut m) = boot() else { eprintln!("FIRMWARE10B not set: skipped"); return; };
    for _ in 0..2 { tap(&mut m, key::BLUE); tap(&mut m, key::ON); }
    for (n, digits) in ["1", "2", "3"].iter().enumerate() { number(&mut m, digits); if n < 2 { tap(&mut m, key::INPUT); } }
    number(&mut m, "");
    tap(&mut m, key::INPUT);
    let r = report(&m);
    assert_eq!(line(&r, "state", "Mode"), "RPN");
    assert_eq!(line(&r, "stack", "X"), "3");
    assert_eq!(line(&r, "stack", "Y"), "3");
    assert_eq!(line(&r, "stack", "Z"), "2");
    assert_eq!(line(&r, "stack", "T"), "1");
}
