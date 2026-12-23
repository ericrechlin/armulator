// SPDX-License-Identifier: GPL-2.0-or-later
//! The core's speed against a real 35s: the Calculator Performance Index program (thimet.de/CalcCollection/
//! CalcPerformance.html, 34 operations a loop, ten loops) takes a real 35s 35.9 s. The program is typed in with the keys
//! (PRGM, LBL A ... RTN, then a wrapper LBL C that calls it ten times), so it costs what a user's program costs.
//! With the user's own firmware (CORE35S_ROM); fails without it.
#[path = "../../../lite/tests/firmware.rs"]
mod firmware;
use core35s::Machine;

const SEC: u64 = core35s::CPU_HZ;
const REAL_SECONDS: f64 = 35.9;

fn key(n: &str) -> (usize, usize) {
    match n { "1"=>(9,4),"2"=>(9,3),"3"=>(9,1),"4"=>(8,3),"5"=>(7,1),"6"=>(8,1),"7"=>(7,3),"8"=>(6,1),"9"=>(6,2),"0"=>(10,4),"."=>(10,3),
        "enter"=>(5,4),"chs"=>(6,3),"C"=>(0,0),"Y"=>(7,4),"B"=>(8,4),"mode"=>(2,1),"E"=>(5,1),"+"=>(10,2),"-"=>(9,2),"x"=>(8,2),"/"=>(7,2),
        "rs"=>(2,4),"gto"=>(1,4),"xeq"=>(1,3),"rcl"=>(3,4),"rdn"=>(2,3),"yx"=>(2,2),"sin"=>(4,4),"sqrt"=>(4,1), _ => panic!("{n}") }
}
fn tap(m: &mut Machine, k: &str) { let k = key(k); m.set_key(k.0, k.1, true); m.run(SEC / 16); m.set_key(k.0, k.1, false); m.run(SEC / 4); }

/// The keys of LBL A (the 34 operations: ten times add, subtract, multiply, divide ..., then log, sin, sqrt, sqrt), of the
/// wrapper LBL C, and of running it ten times. Letters are the keys R/S (A), GTO (B), XEQ (C); x<>0? is blue MODE, 1.
const PROGRAM: &str = "B rs B xeq rs 1 0 B rcl rs B xeq gto 1 + 4 . 5 6 7 E 4 chs - 7 0 + 6 9 - 7 x 1 1 / rcl rs 1 - B rcl rs B mode 1 gto gto enter rdn Y yx sin sqrt sqrt Y xeq";
const WRAPPER: &str = "B xeq xeq xeq rs enter rcl xeq 1 - B rcl xeq B mode 1 gto xeq enter Y xeq";
const RUN_TEN: &str = "B rs 1 0 B rcl xeq xeq xeq enter";

#[test]
fn ten_loops_of_the_performance_index_program_take_as_long_as_on_a_real_35s() {
    let mut m = Machine::new(firmware::taken("CORE35S_ROM", core35s::rom_from_image(&firmware::image("CORE35S_ROM"))));
    m.run(7 * SEC); tap(&mut m, "C"); m.run(3 * SEC);
    for k in PROGRAM.split(' ').chain(WRAPPER.split(' ')).chain(RUN_TEN.split(' ')) { tap(&mut m, k); }
    let t0 = m.bus.cycles;
    let (mut seen, mut took) = (false, None);
    for _ in 0..20_000 {
        m.run(SEC / 100);
        let running = m.text(1) == "RUNNING";
        if running { seen = true; } else if seen { took = Some((m.bus.cycles - t0) as f64 / SEC as f64); break; }
    }
    let took = took.expect("the program ends");
    eprintln!("ten loops: {took:.2} s (a real 35s: {REAL_SECONDS} s)");
    assert!(m.text(0).starts_with("0.2646"), "the result {:?} {:?}", m.text(0), m.text(1));
    assert!((took - REAL_SECONDS).abs() / REAL_SECONDS < 0.05, "{took:.2} s against {REAL_SECONDS} s");
}
