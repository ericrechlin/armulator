// SPDX-License-Identifier: GPL-2.0-or-later
//! What the HP 33s holds, for the page's Stack and Registers panel: one line per item, three fields separated by tabs
//! (section, name, value), as the 35s's (memory.rs). The 33s has no complex numbers of its own (it works on pairs of
//! stack places), so every value is a real number.
//! - `stack`: X, Y, Z, T and `Last x`; X is the entered X, not a number still being typed;
//! - `state`: Mode (RPN or Algebraic), Angle (Degrees, Radians or Grads), Base (DEC, HEX, OCT or BIN), Display
//!   (FIX 4, SCI 3, ENG 2 or ALL);
//! - `register`: the variables A to Z and i;
//! - `statistics`: n, Σx, Σy, Σx², Σy², Σxy;
//! - `flag`: flags 0 to 4, those the glass shows as annunciators (1 = set).
//!
//! Where it all lives was found by experiment on the running firmware, not from its code. The number format is the 35s's (memory.rs).
//! The stack is in RAM, the variables and statistics in the serial memory.

use crate::display::{ANN_ALG, ANN_BIN, ANN_FLAG, ANN_GRAD_G, ANN_HEX, ANN_OCT, ANN_RAD};
use crate::Machine;

use crate::memory::number;

/// The top mantissa byte of X, Y, Z, T and of Last x in RAM.
const STACK: [usize; 4] = [0x896, 0x8a2, 0x8ae, 0x8ba];
const LAST_X: usize = 0x8c6;
/// Variable A in the serial memory; B to Z and i follow twelve bytes apart.
const VARIABLES: usize = 0x15;
/// n, Σx, Σy, Σx², Σy², Σxy in the serial memory, twelve bytes apart.
const STATISTICS: usize = 0x159;
/// The display format in RAM (1 FIX, 2 SCI, 3 ENG, 0 ALL) and the digits of the first three.
const FORMAT: usize = 0x84e;
const DIGITS: usize = 0x84f;
const STATISTICS_NAMES: [&str; 6] = ["n", "Σx", "Σy", "Σx²", "Σy²", "Σxy"];

/// The report; empty until the firmware has started up (the glass shows something).
pub fn report(m: &Machine) -> String {
    let (ram, store) = (&m.bus.ram, &m.bus.store);
    if m.text(0).is_empty() && m.text(1).is_empty() && !m.off() { return String::new(); }
    let value = |buf: &[u8], h: usize| number(&buf[h - 6..h + 6]).unwrap_or_else(|| "?".into());
    let mut out = String::new();
    let mut line = |section: &str, name: &str, value: &str| { out.push_str(&format!("{section}\t{name}\t{value}\n")); };
    for (name, h) in ["X", "Y", "Z", "T"].iter().zip(STACK) { line("stack", name, &value(ram, h)); }
    line("stack", "Last x", &value(ram, LAST_X));
    let lit = |n: usize| m.annunciator_raw(n);
    line("state", "Mode", if lit(ANN_ALG) { "Algebraic" } else { "RPN" });
    line("state", "Angle", if lit(ANN_GRAD_G) { "Grads" } else if lit(ANN_RAD) { "Radians" } else { "Degrees" });
    line("state", "Base", if lit(ANN_HEX) { "HEX" } else if lit(ANN_OCT) { "OCT" } else if lit(ANN_BIN) { "BIN" } else { "DEC" });
    line("state", "Display", &match ram[FORMAT] { 1 => format!("FIX {}", ram[DIGITS]), 2 => format!("SCI {}", ram[DIGITS]), 3 => format!("ENG {}", ram[DIGITS]), 0 => "ALL".to_string(), _ => "?".to_string() });
    for i in 0..27 { line("register", &if i < 26 { ((b'A' + i as u8) as char).to_string() } else { "i".to_string() }, &value(store, VARIABLES + 12 * i)); }
    for (i, name) in STATISTICS_NAMES.iter().enumerate() { line("statistics", name, &value(store, STATISTICS + 12 * i)); }
    for i in 0..5 { line("flag", &i.to_string(), if lit(ANN_FLAG[i]) { "1" } else { "0" }); }
    out
}
