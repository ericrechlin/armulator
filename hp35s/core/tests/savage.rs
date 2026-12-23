// SPDX-License-Identifier: GPL-2.0-or-later
//! The Savage benchmark typed in as a program with the keys (no memory poked), then run: the time the program takes
//! against a real 35s (629 s; hpmuseum "Calculator Speed Benchmark"). A = 1; 2499 times A = tan(atan(e^ln(sqrt(A^2)))) + 1.
//! With the user's own firmware (CORE35S_ROM); fails without it. Slow: prints the calculator's time.
#[path = "../../../lite/tests/firmware.rs"]
mod firmware;
use core35s::Machine;

const SEC: u64 = core35s::CPU_HZ;
const MS: u64 = SEC / 1000;
/// The matrix place (column, row) of each key in the face's reading order (R/S 0 ... + 38, then the arrows).
const M: [(usize, usize); 43] = [(2,4),(1,4),(1,3),(2,1),(3,4),(2,3),(3,3),(3,1),(4,4),(4,3),(5,3),(4,1),(2,2),(3,2),(5,4),(6,3),(5,1),(4,2),(5,2),(6,4),(7,3),(6,1),(6,2),(7,2),(7,4),(8,3),(7,1),(8,1),(8,2),(8,4),(9,4),(9,3),(9,1),(9,2),(0,0),(10,4),(10,3),(10,1),(10,2),(0,4),(0,3),(0,2),(0,1)];
const YELLOW: usize = 24;
const BLUE: usize = 29;

fn tap(m: &mut Machine, code: usize) {
    if code == 34 { m.set_on(true); m.run(300 * MS); m.set_on(false); m.run(300 * MS); return; }
    let (c, r) = M[code];
    m.set_key(c, r, true); m.run(70 * MS); m.set_key(c, r, false); m.run(70 * MS);
}

#[test]
fn savage() {
    let mut m = Machine::new(firmware::taken("CORE35S_ROM", core35s::rom_from_image(&firmware::image("CORE35S_ROM"))));
    m.run(3 * SEC);
    tap(&mut m, 34);
    m.run(2 * SEC);
    let program: Vec<usize> = vec![
        BLUE, 0,                        // PRGM
        BLUE, 2, 0,                     // LBL A
        30, BLUE, 4, 0,                 // 1 STO A
        31, 25, 22, 22, BLUE, 4, 1,     // 2499 STO B
        BLUE, 2, 1,                     // LBL B
        4, 0,                           // RCL A
        BLUE, 11, 11,                   // x^2, sqrt
        BLUE, 12, BLUE, 13,             // LN, e^x
        BLUE, 10, 10,                   // ATAN, TAN
        30, 38,                         // 1 +
        BLUE, 4, 0,                     // STO A
        BLUE, 1, 1,                     // DSE B
        1, 1, 35, 35, 35,               // GTO B 000
        4, 0,                           // RCL A
        YELLOW, 2,                      // RTN
        BLUE, 0,                        // leave PRGM
    ];
    for k in program { tap(&mut m, k); }
    m.run(SEC);
    for k in [2, 0, 35, 35] { tap(&mut m, k); }   // XEQ A 00
    let (c, r) = M[35];
    m.set_key(c, r, true);
    let start = m.elapsed_ms();
    m.run(70 * MS);
    m.set_key(c, r, false);
    let mut shown = None;
    while m.elapsed_ms() - start < 2_000_000 {
        m.run(10 * MS);
        let line = m.text(1);
        if line.contains("2,50") || line.contains("2,499") { shown = Some(m.elapsed_ms() - start); break; }
    }
    let ms = shown.expect("the program never showed its result");
    eprintln!("Savage benchmark: {} s of calculator time, result {} (a real 35s: 629 s)", ms as f64 / 1000.0, m.text(1));
    // A second, independent real figure next to tests/benchmark.rs (35.9 s there, 35s units: 629 s, 635 s here). The two
    // real figures sit about 14 % apart at one clock (the core is 13 % slow on this one at 5.95 MHz, right on the other), so
    // each is held to 15 %, not the 5 % of the benchmark that sets the clock.
    let s = ms as f64 / 1000.0;
    assert!((s - 629.0).abs() / 629.0 < 0.15, "{s} s against 629 s");
}
