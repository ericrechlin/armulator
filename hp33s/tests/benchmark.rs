// SPDX-License-Identifier: GPL-2.0-or-later
//! Speed against a real 33s: thimet.de/CalcCollection/CalcPerformance.html lists 23 s for 30 loops of its Calculator
//! Performance Index program (34 operations; a loop is one call of LBL A, which goes round ten times; result 0.264577).
//! The program is typed in as that page gives it, with a label C that calls LBL A thirty times. The core's 33s clock
//! is fitted to this figure; the same method on the 35s core gives 35.83 s for the page's 35.9 s.
mod common;
use common::*;

/// The page's figure for a real 33s.
const REAL_SECONDS: f64 = 23.0;

#[test]
fn thirty_loops_of_the_performance_index_program() {
    let Some(mut m) = rpn() else { return };
    press(&mut m, "L RS");
    press(&mut m, "L + EXP  1 0  STO EXP");
    press(&mut m, "L + LN  1 +  4 . 5 6 7 E 4 CHS -  7 0 +  6 9 -  7 *  1 1 /  RCL EXP 1 -  STO EXP  R / 1  L XEQ LN");
    press(&mut m, "RDN L LN SIN SQRT SQRT R +");
    press(&mut m, "L + POW  XEQ EXP  RCL POW 1 -  STO POW  R / 1  L XEQ POW  R +");
    press(&mut m, "C 3 0 STO POW");
    press(&mut m, "XEQ");
    hold(&mut m, "POW", true);
    m.run(SEC / 10);
    hold(&mut m, "POW", false);
    let start = m.bus.cycles;
    // RUNNING goes when the program has ended: the result in Y, the used-up count in X
    while m.text(0) != "0.2646" { m.run(SEC / 20); assert!(m.bus.cycles - start < 300 * SEC, "still running: {:?}", lines(&m)); }
    let seconds = (m.bus.cycles - start) as f64 / SEC as f64;
    println!("30 loops: {seconds:.1} s of the calculator's time (a real 33s: {REAL_SECONDS} s)");
    assert_eq!(m.text(1), "0.0000");
    assert!((seconds / REAL_SECONDS - 1.0).abs() < 0.05, "{seconds:.1} s against {REAL_SECONDS} s");
}
