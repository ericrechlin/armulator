// SPDX-License-Identifier: GPL-2.0-or-later
//! The firmware on the core: start-up, arithmetic in both modes, off and on, a program, solve, integration, number
//! bases and statistics.
mod common;
use common::*;
use core35s::display::*;

#[test]
fn boots_to_zero_in_algebraic_mode() {
    let Some(m) = machine() else { return };
    assert_eq!(lines(&m), ("".into(), "0.0000".into()));
    assert!(m.annunciator(ANN_ALG) && !m.annunciator(ANN_RPN));
}

#[test]
fn algebraic_and_rpn_arithmetic() {
    let Some(mut m) = machine() else { return };
    press(&mut m, "7 + 8 ENTER");
    assert_eq!(lines(&m), ("7+8=".into(), "15.0000".into()));
    press(&mut m, "C L XRT");
    assert!(m.annunciator(ANN_RPN));
    press(&mut m, "3 ENTER 4 +");
    assert_eq!(m.text(1), "7.0000");
    press(&mut m, "2 1 SQRT");
    assert_eq!(m.text(1), "4.5826");
    press(&mut m, "2 1 CHS SQ");
    assert_eq!(m.text(1), "441.0000");
}

#[test]
fn negative_numbers_and_exponents_read_with_their_signs() {
    let Some(mut m) = rpn() else { return };
    press(&mut m, "4 CHS ENTER");
    assert_eq!(lines(&m), ("-4.0000".into(), "-4.0000".into()));
    press(&mut m, "3");
    assert_eq!(lines(&m), ("-4.0000".into(), "3_".into()));
    press(&mut m, "C 1 . 5 E 2 0 CHS ENTER");
    assert_eq!(m.text(1), "1.5000E-20");
}

#[test]
fn off_blanks_and_only_c_wakes_it_with_the_entry_kept() {
    let Some(mut m) = rpn() else { return };
    press(&mut m, "8 L C");
    m.run(2 * SEC);
    assert!(m.off());
    assert_eq!(lines(&m), ("".into(), "".into()));
    press(&mut m, "5 ENTER");
    assert!(m.off());
    press(&mut m, "C");
    assert!(!m.off());
    assert_eq!(m.text(1), "8_", "the number still being typed");
    press(&mut m, "R C");
    assert!(m.off(), "the other shift switches off too");
}

#[test]
fn a_program_solve_and_integration() {
    let Some(mut m) = rpn() else { return };
    // LBL F; INPUT X; RCL X; x squared; 4; -; RTN
    press(&mut m, "L RS L + SQ L 0 2 RCL 2 SQ 4 - R +");
    assert!(m.annunciator(ANN_PRGM));
    assert_eq!(lines(&m), ("F0006 -".into(), "F0007 RTN".into()));
    press(&mut m, "C R XEQ SQ SOLVE 2");
    m.run(5 * SEC);
    assert_eq!(lines(&m), ("X=".into(), "2.0000".into()));
    press(&mut m, "C 0 ENTER 2 R EXP 2");
    m.run(20 * SEC);
    assert_eq!(lines(&m), ("∫=".into(), "-5.3333".into()));
}

#[test]
fn number_bases() {
    let Some(mut m) = rpn() else { return };
    press(&mut m, "1 0 0 L * 2");
    assert!(m.annunciator(ANN_HEX));
    assert_eq!(m.text(1).trim(), "64");
    press(&mut m, "L * 3");
    assert!(m.annunciator(ANN_OCT));
    assert_eq!(m.text(1).trim(), "144");
    press(&mut m, "L * 4");
    assert!(m.annunciator(ANN_BIN));
    assert_eq!(m.text(1).trim(), "1100100");
    press(&mut m, "L * 1");
    assert_eq!(m.text(1), "100.0000");
}
