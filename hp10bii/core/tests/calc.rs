// SPDX-License-Identifier: GPL-2.0-or-later
//! Calculation tests with the user's own firmware image: set FIRMWARE10B to its path (the 114,688-byte application
//! image); without it the tests are skipped.
use core10b::keys::key;
use core10b::Machine;

/// A tap is a finger down for about 120 ms; the pause after it lets the firmware finish.
const HOLD_MS: u64 = 120;
const SETTLE_MS: u64 = 180;

fn boot() -> Option<Machine> {
    let path = std::env::var("FIRMWARE10B").ok()?;
    let mut m = Machine::new();
    m.load_rom(&std::fs::read(path).ok()?).ok()?;
    // the calculator shows "ALL CLEAr" for a while after a power-up, then 0.00
    m.run_ms(2500);
    Some(m)
}
fn tap(m: &mut Machine, k: (usize, usize)) {
    if k == key::ON { m.set_on(true); } else { m.set_key(k.0, k.1, true); }
    m.run_ms(HOLD_MS);
    if k == key::ON { m.set_on(false); } else { m.set_key(k.0, k.1, false); }
    m.run_ms(SETTLE_MS);
}
fn keys(m: &mut Machine, ks: &[(usize, usize)]) { for &k in ks { tap(m, k); } }
fn d(n: usize) -> (usize, usize) { key::DIGITS[n] }
fn number(m: &mut Machine, digits: &str) { for c in digits.chars() { tap(m, if c == '.' { key::POINT } else { d(c as usize - '0' as usize) }); } }
/// The blue shift, then a key.
fn blue(m: &mut Machine, k: (usize, usize)) { tap(m, key::BLUE); tap(m, k); }
/// The orange shift, then a key.
fn orange(m: &mut Machine, k: (usize, usize)) { tap(m, key::ORANGE); tap(m, k); }

macro_rules! machine { () => { match boot() { Some(m) => m, None => { eprintln!("FIRMWARE10B not set: skipped"); return; } } }; }

#[test]
fn shows_zero_after_switching_on() {
    let m = machine!();
    assert_eq!(m.text(), "0.00");
    assert!(m.display().indicators.is_empty());
}

#[test]
fn adds_subtracts_multiplies_and_divides() {
    let mut m = machine!();
    keys(&mut m, &[d(2), key::PLUS, d(3), key::EQUALS]);
    assert_eq!(m.text(), "5.00");
    keys(&mut m, &[key::CLEAR, d(9), key::MINUS, d(4), key::EQUALS]);
    assert_eq!(m.text(), "5.00");
    keys(&mut m, &[key::CLEAR, d(6), key::TIMES, d(7), key::EQUALS]);
    assert_eq!(m.text(), "42.00");
    keys(&mut m, &[key::CLEAR, d(8), d(4), key::DIVIDE, d(4), key::EQUALS]);
    assert_eq!(m.text(), "21.00");
}

#[test]
fn types_numbers_with_separators_and_a_sign() {
    let mut m = machine!();
    number(&mut m, "1234567890");
    // the underscore after the last digit shows the number is still being typed
    assert_eq!(m.text(), "1,234,567,890_");
    keys(&mut m, &[key::CLEAR]);
    number(&mut m, "5");
    tap(&mut m, key::CHANGE_SIGN);
    assert_eq!(m.text(), "-5_");
}

#[test]
fn solves_a_mortgage_payment() {
    // 30 years of monthly payments on 100,000 at 6 percent a year: a payment of 599.55
    let mut m = machine!();
    number(&mut m, "360"); tap(&mut m, key::N);
    number(&mut m, "6"); tap(&mut m, key::I_YR);
    number(&mut m, "100000"); tap(&mut m, key::PV);
    tap(&mut m, key::PMT);
    assert_eq!(m.text(), "-599.55");
}

#[test]
fn shows_the_indicators_of_the_shift_keys() {
    let mut m = machine!();
    tap(&mut m, key::BLUE);
    assert_eq!(m.display().indicators, vec![(0, 1)]);
    tap(&mut m, key::CLEAR);
    tap(&mut m, key::ORANGE);
    assert_eq!(m.display().indicators, vec![(0, 0)]);
    tap(&mut m, key::CLEAR);
    // INPUT lights its own indicator
    tap(&mut m, key::INPUT);
    assert_eq!(m.display().indicators, vec![(0, 29)]);
    // blue Rad/Deg switches RAD on
    keys(&mut m, &[key::CLEAR]);
    blue(&mut m, key::PLUS);
    assert!(m.display().indicators.contains(&(0, 9)));
}

#[test]
fn rpn_mode_has_a_stack() {
    let mut m = machine!();
    blue(&mut m, key::ON);
    blue(&mut m, key::ON);
    keys(&mut m, &[d(2), key::INPUT, d(3), key::PLUS]);
    assert_eq!(m.text(), "5.00");
    keys(&mut m, &[d(4), key::TIMES]);
    assert_eq!(m.text(), "20.00");
}

#[test]
fn shows_its_messages_while_starting() {
    let Some(path) = std::env::var("FIRMWARE10B").ok() else { eprintln!("FIRMWARE10B not set: skipped"); return; };
    let mut m = Machine::new();
    m.load_rom(&std::fs::read(path).unwrap()).unwrap();
    m.run_ms(300);
    assert_eq!(m.text(), "C0Pr HP 2010");
    m.run_ms(900);
    assert_eq!(m.text(), "ALL CLEAr");
    let _ = orange;
}

#[test]
fn orange_on_switches_off_and_on_wakes() {
    let mut m = machine!();
    number(&mut m, "5");
    assert_eq!(m.text(), "5_");
    // orange shift, then ON: the glass goes dark and the timer stops, so the processor sleeps until ON
    tap(&mut m, key::ORANGE);
    tap(&mut m, key::ON);
    m.run_ms(500);
    assert_eq!(m.text(), "");
    assert!(m.display().indicators.is_empty());
    assert!(m.cpu.sleeping);
    // time passing and keys do nothing while it is off
    m.run_ms(3000);
    tap(&mut m, d(7));
    assert_eq!(m.text(), "");
    // ON wakes it: the glass comes back, and the calculator works again
    tap(&mut m, key::ON);
    m.run_ms(500);
    // what was on the display is kept
    assert_eq!(m.text(), "5");
    keys(&mut m, &[key::CLEAR, d(3), key::PLUS, d(4), key::EQUALS]);
    assert_eq!(m.text(), "7.00");
}

fn lit(m: &Machine) -> Vec<&'static str> { let mut v = m.display().lit(); v.sort(); v }

#[test]
fn names_the_indicators_the_way_the_glass_prints_them() {
    // each of these was compared with HP's virtual calculator; settings stay lit, so every case starts afresh
    let mut m = machine!();
    blue(&mut m, key::MU);
    assert_eq!(lit(&m), vec!["360"]);
    blue(&mut m, key::PLUS);
    assert_eq!(lit(&m), vec!["360", "RAD"]);
    let mut m = machine!();
    orange(&mut m, key::FV);
    assert_eq!(lit(&m), vec!["AMORT", "PER"]);
    for part in ["PRIN", "INT", "BAL"] {
        tap(&mut m, key::EQUALS);
        assert_eq!(lit(&m), vec!["AMORT", part]);
    }
    let mut m = machine!();
    tap(&mut m, key::CFJ);
    assert_eq!(lit(&m), vec!["CF", "CFLO"]);
    let mut m = machine!();
    orange(&mut m, d(7)); // statistics with no data: ERROR STAT
    assert_eq!(lit(&m), vec!["ERROR", "STAT"]);
    let mut m = machine!();
    orange(&mut m, key::PMT);
    assert_eq!(lit(&m), vec!["ERROR", "TVM"]);
}

#[test]
fn reads_the_error_messages() {
    // HP's virtual calculator prints "no Solution" (an S looks like a 5 on seven segments) and "Error J0" for 1 / 0
    let mut m = machine!();
    orange(&mut m, key::PMT);
    tap(&mut m, key::CLEAR);
    for k in [key::N, key::PMT] { tap(&mut m, k); }
    assert!(m.text().starts_with("no 5oluti"), "{}", m.text());
}

#[test]
fn the_self_test_shows_the_firmware_version() {
    // hold ON, press PMT, release both: the self-test menu; + twice reaches the checksum, = shows the version
    let mut m = machine!();
    m.set_on(true); m.run_ms(100);
    m.set_key(key::PMT.0, key::PMT.1, true); m.run_ms(200);
    m.set_key(key::PMT.0, key::PMT.1, false); m.run_ms(100);
    m.set_on(false); m.run_ms(1000);
    assert_eq!(m.text(), "1 5crEEn");
    keys(&mut m, &[key::PLUS, key::PLUS]);
    assert!(m.text().starts_with("3 Ch"), "{}", m.text()); // "3 ChEcKSuM"
    tap(&mut m, key::EQUALS);
    assert_eq!(m.text(), "167.167"); // firmware A7A7 (0xA7 twice); the standard firmware shows 181.181
    keys(&mut m, &[key::CLEAR, key::CLEAR]);
    assert_eq!(m.text(), "0.00");
}

/// Enters the self-test and starts item 8 (USB): the firmware's own screen is up a second later.
fn start_the_usb_test(m: &mut Machine) -> String {
    m.set_on(true); m.run_ms(100);
    m.set_key(key::PMT.0, key::PMT.1, true); m.run_ms(200);
    m.set_key(key::PMT.0, key::PMT.1, false); m.run_ms(100);
    m.set_on(false); m.run_ms(1000);
    for _ in 0..7 { tap(m, key::PLUS); }
    let item = m.text();
    assert!(item.starts_with("8 "), "{item}");   // "8 USb"
    tap(m, key::EQUALS);
    m.run_ms(1000);
    item
}

#[test]
fn the_usb_test_gets_its_clocks_and_waits_for_the_computer() {
    use cortexm::Bus as _;
    let mut m = machine!();
    let item = start_the_usb_test(&mut m);
    assert_ne!(m.text(), item, "the test shows its own screen");
    // the crystal and the loop are ready (the firmware freezes the USB clock again once it has seen it usable)
    assert_eq!(m.bus.read32(0x400E_0814) & 0x41, 0x41);
    // the three waits are over: the firmware is in its wait for commands from a computer (the loop that reads the receive buffer)
    let mut inside = 0;
    for _ in 0..20 { m.run_ms(37); if (0x18E16..0x18F14).contains(&m.cpu.pc) || (0xC1B4..0xC200).contains(&m.cpu.pc) { inside += 1; } }
    assert!(inside >= 10, "the firmware is in its wait for the computer in {inside} of 20 samples (pc {:x})", m.cpu.pc);
}

/// Takes about a minute (880 s of emulated time), so it is not run with the others:
/// `FIRMWARE10B=... cargo test --release --test calc -- --ignored usb_test_without_a_cable`
#[test]
#[ignore = "slow: the firmware waits about 880 s for a computer"]
fn the_usb_test_without_a_cable_comes_back_to_the_menu() {
    // item 8 starts the unit's link to a computer: it starts the crystal, the phase-locked loop and the USB clock (and waits for
    // each to be ready), then waits for commands from the host, and with none it gives up after a long while
    let mut m = machine!();
    m.set_on(true); m.run_ms(100);
    m.set_key(key::PMT.0, key::PMT.1, true); m.run_ms(200);
    m.set_key(key::PMT.0, key::PMT.1, false); m.run_ms(100);
    m.set_on(false); m.run_ms(1000);
    for _ in 0..7 { tap(&mut m, key::PLUS); }
    let item = m.text();
    assert!(item.starts_with("8 "), "{item}");   // "8 USb"
    tap(&mut m, key::EQUALS);
    m.run_ms(1000);
    assert_ne!(m.text(), item, "the test shows its own screen");
    let start = m.elapsed_ms();
    let mut back = false;
    for _ in 0..1500 {
        m.run_ms(1000);
        if m.text() == item { back = true; break; }
    }
    assert!(back, "after {} s the menu has not come back: {}", (m.elapsed_ms() - start) / 1000, m.text());
    keys(&mut m, &[key::CLEAR, key::CLEAR]);
    assert_eq!(m.text(), "0.00");
}
