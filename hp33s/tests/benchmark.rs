// SPDX-License-Identifier: GPL-2.0-or-later
//! Speed against a real 33s: thimet.de/CalcCollection/CalcPerformance.html lists 23 s for 30 loops of its Calculator
//! Performance Index program (34 operations; a loop is one call of LBL A, which goes round ten times; result 0.264577).
//! The program is typed in as that page gives it, with a label C that calls LBL A thirty times. The core runs at the
//! 35s's calibrated clock, which this figure says is too slow for the 33s: the test checks the result and prints the time,
//! and holds it only to what the core does today, so that a change of clock is noticed.
mod common;
use common::*;

/// What the core takes, in seconds of its own time.
const MEASURED: f64 = 73.0;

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
    println!("30 loops: {seconds:.1} s of the calculator's time (a real 33s: 23 s)");
    assert_eq!(m.text(1), "0.0000");
    assert!((seconds / MEASURED - 1.0).abs() < 0.05, "{seconds:.1} s; the core took {MEASURED} s");
}
