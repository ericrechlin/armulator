//! Calculation tests with the user's own ROM images: set FIRMWARE30B and FIRMWARE20B to the paths of the 128 KB
//! images; a model whose variable is unset is skipped.
use core30b::keys::key;
use core30b::Machine;

/// A tap: held for less than the firmware's auto-repeat delay (about 450,000 cycles), then a pause to let it settle.
const HOLD: u64 = 200_000;
const SETTLE: u64 = 2_500_000;

/// The model under test: the environment variable naming its ROM image, and where its calculation mode is kept in
/// the backup RAM (0 algebraic, 2 RPN).
struct Model { var: &'static str, mode_byte: usize }
const HP30B: Model = Model { var: "FIRMWARE30B", mode_byte: 0x92 };
const HP20B: Model = Model { var: "FIRMWARE20B", mode_byte: 0x9a };

fn boot(model: &Model) -> Option<Machine> {
    let path = std::env::var(model.var).ok()?;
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

fn shows_zero_after_switching_on(model: &Model) {
    let Some(m) = boot(model) else { eprintln!("{} not set: skipped", model.var); return; };
    let shown = m.display();
    assert!(shown.on);
    assert_eq!(shown.number(), "0.00");
}

fn adds_subtracts_multiplies_and_divides(model: &Model) {
    let Some(mut m) = boot(model) else { eprintln!("{} not set: skipped", model.var); return; };
    type_keys(&mut m, &[d(2), key::PLUS, d(3), key::ENTER]);
    assert_eq!(m.display().number(), "5.00");
    type_keys(&mut m, &[d(9), key::MINUS, d(4), key::ENTER]);
    assert_eq!(m.display().number(), "5.00");
    type_keys(&mut m, &[d(6), key::TIMES, d(7), key::ENTER]);
    assert_eq!(m.display().number(), "42.00");
    type_keys(&mut m, &[d(7), key::DIVIDE, d(2), key::ENTER]);
    assert_eq!(m.display().number(), "3.50");
}

fn digits_appear_as_typed(model: &Model) {
    let Some(mut m) = boot(model) else { eprintln!("{} not set: skipped", model.var); return; };
    type_keys(&mut m, &[d(1), d(2), d(3)]);
    assert_eq!(m.display().number(), "123");
}

/// Restoring a saved calculator that was in RPN mode: the mode is a byte of the backup RAM.
fn rpn_mode_adds_with_enter(model: &Model) {
    let Some(mut m) = boot(model) else { eprintln!("{} not set: skipped", model.var); return; };
    m.bus.backup[model.mode_byte] = 2;
    type_keys(&mut m, &[d(2), key::ENTER, d(3), key::PLUS]);
    let shown = m.display();
    assert_eq!(shown.number(), "5.00");
    assert!(shown.annunciator("RPN"));
}

/// The user's guide's key sequence: shift and "(" (Mode), five presses of the down arrow to the calculation mode,
/// INPUT twice (Chain, Algebraic, RPN), ON/CE to leave the menu.
fn rpn_mode_by_keys(model: &Model) {
    let Some(mut m) = boot(model) else { eprintln!("{} not set: skipped", model.var); return; };
    type_keys(&mut m, &[key::SHIFT, key::MODE]);
    assert_eq!(m.display().number(), "2.00", "the mode menu opens at FIX=2");
    type_keys(&mut m, &[key::DOWN, key::DOWN, key::DOWN, key::DOWN, key::DOWN, key::INPUT, key::INPUT, key::CLEAR]);
    assert!(m.display().annunciator("RPN"));
    type_keys(&mut m, &[d(2), key::ENTER, d(3), key::PLUS]);
    assert_eq!(m.display().number(), "5.00");
    assert_eq!(m.bus.backup[model.mode_byte], 2);
}

#[test]
fn hp30b_shows_zero_after_switching_on() { shows_zero_after_switching_on(&HP30B); }
#[test]
fn hp20b_shows_zero_after_switching_on() { shows_zero_after_switching_on(&HP20B); }

#[test]
fn hp30b_adds_subtracts_multiplies_and_divides() { adds_subtracts_multiplies_and_divides(&HP30B); }
#[test]
fn hp20b_adds_subtracts_multiplies_and_divides() { adds_subtracts_multiplies_and_divides(&HP20B); }

#[test]
fn hp30b_digits_appear_as_typed() { digits_appear_as_typed(&HP30B); }
#[test]
fn hp20b_digits_appear_as_typed() { digits_appear_as_typed(&HP20B); }

#[test]
fn hp30b_rpn_mode_adds_with_enter() { rpn_mode_adds_with_enter(&HP30B); }
#[test]
fn hp20b_rpn_mode_adds_with_enter() { rpn_mode_adds_with_enter(&HP20B); }
#[test]
fn hp30b_rpn_mode_by_keys() { rpn_mode_by_keys(&HP30B); }
#[test]
fn hp20b_rpn_mode_by_keys() { rpn_mode_by_keys(&HP20B); }
