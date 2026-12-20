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

#[test]
fn reports_the_settings() {
    let Some(mut m) = boot() else { eprintln!("FIRMWARE10B not set: skipped"); return; };
    let r = report(&m);
    for (n, v) in [("Payments", "End"), ("Angle", "Degrees"), ("Date format", "M.DY"), ("Days", "Actual"), ("Coupons", "Annual")] {
        assert_eq!(line(&r, "setting", n), v, "{r}");
    }
    tap(&mut m, key::ORANGE); tap(&mut m, key::MAR);
    tap(&mut m, key::BLUE); tap(&mut m, key::PLUS);
    tap(&mut m, key::BLUE); tap(&mut m, key::INPUT);
    tap(&mut m, key::BLUE); tap(&mut m, key::MU);
    tap(&mut m, key::BLUE); tap(&mut m, key::CST);
    let r = report(&m);
    for (n, v) in [("Payments", "Begin"), ("Angle", "Radians"), ("Date format", "D.MY"), ("Days", "360"), ("Coupons", "Semi")] {
        assert_eq!(line(&r, "setting", n), v, "{r}");
    }
    // each key switches back
    tap(&mut m, key::ORANGE); tap(&mut m, key::MAR);
    assert_eq!(line(&report(&m), "setting", "Payments"), "End");
}

#[test]
fn reports_the_statistics() {
    let Some(mut m) = boot() else { eprintln!("FIRMWARE10B not set: skipped"); return; };
    assert_eq!(line(&report(&m), "statistics", "n"), "0");
    for (x, y) in [("1", "2"), ("3", "5"), ("4", "9")] {
        number(&mut m, x); tap(&mut m, key::INPUT); number(&mut m, y); tap(&mut m, key::SIGMA_PLUS);
    }
    let r = report(&m);
    for (n, v) in [("n", "3"), ("Σx", "8"), ("Σx²", "26"), ("Σy", "16"), ("Σy²", "110"), ("Σxy", "53")] {
        assert_eq!(line(&r, "statistics", n), v, "{r}");
    }
}

#[test]
fn reports_the_cash_flow_list() {
    let Some(mut m) = boot() else { eprintln!("FIRMWARE10B not set: skipped"); return; };
    assert!(!report(&m).contains("cashflow"));
    number(&mut m, "1000"); tap(&mut m, key::CHANGE_SIGN); tap(&mut m, key::CFJ);
    assert_eq!(line(&report(&m), "cashflow", "CF0"), "-1000");
    number(&mut m, "300"); tap(&mut m, key::CFJ);
    number(&mut m, "400"); tap(&mut m, key::CFJ);
    number(&mut m, "2"); tap(&mut m, key::ORANGE); tap(&mut m, key::CFJ); // Nj: the last flow occurs twice
    number(&mut m, "555"); tap(&mut m, key::CFJ);
    let r = report(&m);
    assert_eq!(line(&r, "cashflow", "CF1"), "300 x1", "{r}");
    assert_eq!(line(&r, "cashflow", "CF2"), "400 x2", "{r}");
    assert_eq!(line(&r, "cashflow", "CF3"), "555 x1", "{r}");
    assert!(!r.contains("CF4"), "{r}");
}
