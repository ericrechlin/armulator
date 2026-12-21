// SPDX-License-Identifier: GPL-2.0-or-later
//! One test per annunciator name: what lights it, found by comparing with HP's emulator (CORE35S_ROM; skipped without it).
use core35s::display::*;
use core35s::Machine;

const SEC: u64 = core35s::CPU_HZ;
const YEL: (usize, usize) = (7, 4);
const BLU: (usize, usize) = (8, 4);
const MODE: (usize, usize) = (2, 1);
const D1: (usize, usize) = (9, 4);
const D2: (usize, usize) = (9, 3);
const D3: (usize, usize) = (9, 1);
const D4: (usize, usize) = (8, 3);
const D5: (usize, usize) = (7, 1);

fn machine() -> Option<Machine> {
    let p = std::env::var("CORE35S_ROM").ok()?;
    let mut m = Machine::new(core35s::rom_from_image(&std::fs::read(p).ok()?).ok()?);
    m.run(7 * SEC); tap(&mut m, (0, 0)); m.run(3 * SEC);
    Some(m)
}
fn tap(m: &mut Machine, k: (usize, usize)) { m.set_key(k.0, k.1, true); m.run(SEC / 16); m.set_key(k.0, k.1, false); m.run(SEC); }
fn lit(m: &Machine) -> Vec<usize> { m.annunciators() }

#[test]
fn rpn_and_alg() {
    let Some(mut m) = machine() else { return };
    assert_eq!(lit(&m), vec![ANN_RPN]);
    tap(&mut m, MODE); tap(&mut m, D4);
    assert_eq!(lit(&m), vec![ANN_ALG]);
    tap(&mut m, MODE); tap(&mut m, D5);
    assert_eq!(lit(&m), vec![ANN_RPN]);
}

#[test]
fn rad_and_grad() {
    let Some(mut m) = machine() else { return };
    tap(&mut m, MODE); tap(&mut m, D2);
    assert_eq!(lit(&m), vec![ANN_RPN, ANN_RAD]);
    tap(&mut m, MODE); tap(&mut m, D3); // GRAD is the G and the RAD segments together
    assert_eq!(lit(&m), vec![ANN_RPN, ANN_GRAD_G, ANN_RAD]);
    tap(&mut m, MODE); tap(&mut m, D1);
    assert_eq!(lit(&m), vec![ANN_RPN]);
}

#[test]
fn shift_marks() {
    let Some(mut m) = machine() else { return };
    tap(&mut m, YEL);
    assert_eq!(lit(&m), vec![ANN_YELLOW, ANN_RPN]);
    tap(&mut m, YEL);
    tap(&mut m, BLU);
    assert_eq!(lit(&m), vec![ANN_BLUE, ANN_RPN]);
}

#[test]
fn prgm_eqn_alpha_and_hyp() {
    let Some(mut m) = machine() else { return };
    tap(&mut m, BLU); tap(&mut m, (2, 4)); // PRGM
    assert!(m.annunciator(ANN_PRGM));
    tap(&mut m, (0, 0));
    tap(&mut m, (6, 4)); // EQN
    assert!(m.annunciator(ANN_EQN));
    tap(&mut m, (0, 0)); tap(&mut m, (0, 0));
    tap(&mut m, (1, 4)); // GTO waits for a letter
    assert!(m.annunciator(ANN_ALPHA));
    tap(&mut m, (0, 0));
    tap(&mut m, YEL); tap(&mut m, (4, 4)); // HYP
    assert!(m.annunciator(ANN_HYP));
    tap(&mut m, (0, 0));
}

#[test]
fn error_triangle() {
    let Some(mut m) = machine() else { return };
    tap(&mut m, D1); tap(&mut m, (5, 4)); tap(&mut m, (10, 4)); tap(&mut m, (7, 2)); // 1 ENTER 0 divide
    assert_eq!(m.text(1), "DIVIDE BY 0");
    assert!(m.annunciator(ANN_ERROR));
}

#[test]
fn bases() {
    let Some(mut m) = machine() else { return };
    for (key, ann) in [(D2, ANN_HEX), (D3, ANN_OCT), (D4, ANN_BIN)] {
        tap(&mut m, BLU); tap(&mut m, D1); tap(&mut m, key);
        assert_eq!(lit(&m), vec![ANN_RPN, ann]);
    }
    tap(&mut m, BLU); tap(&mut m, D1); tap(&mut m, D1);
    assert_eq!(lit(&m), vec![ANN_RPN]);
}

#[test]
fn flags_zero_to_four() {
    let Some(mut m) = machine() else { return };
    for (i, key) in [(10, 4), (9, 4), (9, 3), (9, 1), (8, 3)].into_iter().enumerate() {
        tap(&mut m, YEL); tap(&mut m, (0, 4)); tap(&mut m, D1); tap(&mut m, key); // FLAGS, SF, n
        assert!(m.annunciator(ANN_FLAG[i]), "flag {i}");
    }
    tap(&mut m, YEL); tap(&mut m, (0, 4)); tap(&mut m, D2); tap(&mut m, D2); // CF 2
    assert!(!m.annunciator(ANN_FLAG[2]) && m.annunciator(ANN_FLAG[3]));
}

#[test]
fn arrows_in_menus_and_lists() {
    let Some(mut m) = machine() else { return };
    tap(&mut m, BLU); tap(&mut m, D1); // the BASE menu has more below
    assert!(ANN_DOWN.iter().all(|&a| m.annunciator(a)) && !ANN_UP.iter().any(|&a| m.annunciator(a)));
    tap(&mut m, (0, 0));
    tap(&mut m, (6, 4)); // the equation list: both ways
    assert!(ANN_DOWN.iter().chain(ANN_UP.iter()).all(|&a| m.annunciator(a)));
}

#[test]
fn busy_during_a_long_calculation() {
    let Some(mut m) = machine() else { return };
    for k in [(8, 1), (6, 2), BLU] { tap(&mut m, k); } // 69 and the blue shift
    m.set_key(10, 1, true); // factorial: Σ+ with blue; it starts when the key is let go
    m.run(SEC / 2);
    m.set_key(10, 1, false);
    let mut seen = false;
    for _ in 0..200 { m.run(SEC / 100); seen |= m.annunciator(ANN_BUSY); }
    assert!(seen);
    m.run(2 * SEC);
    assert!(!m.annunciator(ANN_BUSY));
}

#[test]
fn low_battery() {
    let Some(mut m) = machine() else { return };
    assert!(!m.annunciator(ANN_BATTERY));
    m.bus.battery_ok = false;
    let mut seen = false; // it flashes
    for _ in 0..240 { m.run(SEC / 4); seen |= m.annunciator(ANN_BATTERY); }
    assert!(seen);
}

#[test]
fn more_text_left_and_right() {
    let Some(mut m) = machine() else { return };
    tap(&mut m, (6, 4)); tap(&mut m, (0, 1)); // EQN, then the new-equation line
    let digits = [(9, 4), (9, 3), (9, 1), (8, 3), (7, 1), (8, 1), (7, 3), (6, 1), (6, 2), (10, 4)];
    for k in digits.iter().chain(digits.iter()).chain(digits[..8].iter()) { tap(&mut m, *k); } // 28 characters
    assert!(m.annunciator(ANN_MORE_LEFT) && !m.annunciator(ANN_MORE_RIGHT));
    for _ in 0..20 { tap(&mut m, (0, 3)); } // the cursor back into the middle: more on both sides
    assert!(m.annunciator(ANN_MORE_LEFT) && m.annunciator(ANN_MORE_RIGHT));
    for _ in 0..8 { tap(&mut m, (0, 3)); } // and to the start
    assert!(!m.annunciator(ANN_MORE_LEFT) && m.annunciator(ANN_MORE_RIGHT));
}
