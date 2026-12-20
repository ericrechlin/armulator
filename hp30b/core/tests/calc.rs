//! Calculation test with the user's own ROM image: set FIRMWARE30B=<path to the 128 KB image>; skipped when unset.
use core30b::keys::key;
use core30b::Machine;

const HOLD: u64 = 900_000;
const SETTLE: u64 = 2_500_000;

fn boot() -> Option<Machine> {
    let path = std::env::var("FIRMWARE30B").ok()?;
    let mut m = Machine::new();
    m.load_rom(&std::fs::read(path).ok()?).ok()?;
    // switch on: hold ON until the display is up, then let go (the calculator then sleeps until a key is pressed)
    m.set_on(true);
    m.run(1_500_000);
    m.set_on(false);
    m.run(SETTLE);
    Some(m)
}
fn tap(m: &mut Machine, k: (usize, usize)) {
    m.set_key(k.0, k.1, true);
    m.run(HOLD);
    m.set_key(k.0, k.1, false);
    m.run(SETTLE);
}
fn type_keys(m: &mut Machine, keys: &[(usize, usize)]) { for &k in keys { tap(m, k); } }
fn d(n: usize) -> (usize, usize) { key::DIGITS[n] }

#[test]
fn shows_zero_after_switching_on() {
    let Some(m) = boot() else { eprintln!("FIRMWARE30B not set: skipped"); return; };
    let shown = m.display();
    assert!(shown.on);
    assert_eq!(shown.number(), "0.00");
}

#[test]
fn adds_subtracts_multiplies_and_divides() {
    let Some(mut m) = boot() else { eprintln!("FIRMWARE30B not set: skipped"); return; };
    type_keys(&mut m, &[d(2), key::PLUS, d(3), key::ENTER]);
    assert_eq!(m.display().number(), "5.00");
    type_keys(&mut m, &[d(9), key::MINUS, d(4), key::ENTER]);
    assert_eq!(m.display().number(), "5.00");
    type_keys(&mut m, &[d(6), key::TIMES, d(7), key::ENTER]);
    assert_eq!(m.display().number(), "42.00");
    type_keys(&mut m, &[d(7), key::DIVIDE, d(2), key::ENTER]);
    assert_eq!(m.display().number(), "3.50");
}

#[test]
fn digits_appear_as_typed() {
    let Some(mut m) = boot() else { eprintln!("FIRMWARE30B not set: skipped"); return; };
    type_keys(&mut m, &[d(1), d(2), d(3)]);
    assert_eq!(m.display().number(), "123");
}

/// The calculation mode is a byte of the backup RAM (0 algebraic, 2 RPN); the key sequence that reaches it through
/// the calculator's mode menu is not known yet, so the test sets the byte, as restoring a saved calculator would.
#[test]
fn rpn_mode_adds_with_enter() {
    let Some(mut m) = boot() else { eprintln!("FIRMWARE30B not set: skipped"); return; };
    m.bus.backup[0x92] = 2;
    type_keys(&mut m, &[d(2), key::ENTER, d(3), key::PLUS]);
    let shown = m.display();
    assert_eq!(shown.number(), "5.00");
    assert!(shown.annunciator("RPN"));
}
