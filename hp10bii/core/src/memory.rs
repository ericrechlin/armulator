// SPDX-License-Identifier: GPL-2.0-or-later
//! What the calculator holds, for the page's panels, in the same line format as the 30b's `memory::report`.
//!
//! One line per item, three fields separated by tabs: section, name, value.
//! - `stack`: the RPN stack, name is the level (X, Y, Z, T); only in RPN mode (firmware with RPN added);
//! - `state`: how it calculates, e.g. `state  Mode  RPN`; outside RPN also `Last result`, the number the calculation
//!   register holds (what X is in RPN mode);
//! - `register`: the memory registers 0 to 9;
//! - `financial`: N, I/YR, PV, PMT, FV and P/YR;
//! - `setting`: Payments (End or Begin), Angle (Degrees or Radians), Date format (M.DY or D.MY), Days (Actual or 360)
//!   and Coupons (Annual or Semi), the five settings the glass shows as BEG, RAD, D.MY, 360 and SEMI;
//! - `statistics`: n, Σx, Σx², Σy, Σy², Σxy (one line each, always present);
//! - `cashflow`: CF0, CF1, ... with the amount, and for CF1 and on the repeat count (`300 x2`), in list order;
//!   nothing when the list is empty.
//!
//! Names and values are shown as they are. An empty report means nothing can be read yet.
//!
//! Where it all lives was found by experiment on the running firmware, not from its code: the SRAM holds the
//! calculator's numbers as eight-byte objects (see `number`).  X is the calculation register at 0x580 (the number being
//! typed lives elsewhere until it is entered); the stack's Y, Z and T are the three objects from 0x2008 on.

use crate::Machine;

const X: usize = 0x580;
/// Y, Z, T of the RPN stack.
const STACK_REST: usize = 0x2008;
const REGISTERS: usize = 0x5f8;
/// N, I/YR, PV, PMT, FV, P/YR.
const FINANCIAL: usize = 0x6b8;
/// The calculation mode: 0 Chain, 1 Algebraic, 2 RPN.
const MODE: usize = 0x1a0;
/// n, Σx, Σx², Σy, Σy², Σxy.
const STATISTICS: usize = 0x7b0;
const STATISTICS_NAMES: [&str; 6] = ["n", "Σx", "Σx²", "Σy", "Σy²", "Σxy"];
/// The cash-flow list: sixteen bytes per entry (amount, repeat count), CF0 first; the byte at 0x1a2 is the index of
/// the last entry, 0xff when the list is empty, and at most 45 entries fit.
const CASH_FLOWS: usize = 0x1c0;
const LAST_CASH_FLOW: usize = 0x1a2;
/// Setting flags: BEG is bit 2 and D.MY bit 0 of 0x14a, 360 is bit 7 of 0x149, SEMI is bit 6 of 0x14a; 0x19f is 1 for
/// degrees and 0 for radians.
const FLAGS_A: usize = 0x149;
const FLAGS_B: usize = 0x14a;
const ANGLE: usize = 0x19f;
const FINANCIAL_NAMES: [&str; 6] = ["N", "I/YR", "PV", "PMT", "FV", "P/YR"];

/// A number object: an exponent byte, then seven bytes of packed decimal, most significant first from the top
/// byte: a sign nibble (0 plus, 9 minus) and thirteen digits, the first of them the leading one.
/// Returns the number as text, or None when the bytes are no number.
pub fn number(o: &[u8]) -> Option<String> {
    if o.len() < 8 { return None; }
    let exponent = o[0] as i8 as i32;
    let nibbles: Vec<u8> = (1..8).rev().flat_map(|i| [o[i] >> 4, o[i] & 15]).collect();
    let (sign, digits) = (nibbles[0], &nibbles[1..]);
    if sign != 0 && sign != 8 && sign != 9 || digits.iter().any(|&d| d > 9) { return None; }
    let mut digits: Vec<u8> = digits.to_vec();
    while digits.last() == Some(&0) { digits.pop(); }
    if digits.is_empty() { return Some("0".into()); }
    let text = |ds: &[u8]| ds.iter().map(|d| (b'0' + d) as char).collect::<String>();
    let minus = if sign >= 8 { "-" } else { "" };
    if !(-9..=12).contains(&exponent) {
        let rest = text(&digits[1..]);
        let fraction = if rest.is_empty() { String::new() } else { format!(".{rest}") };
        return Some(format!("{minus}{}{}e{}{}", digits[0], fraction, if exponent < 0 { "-" } else { "+" }, exponent.abs()));
    }
    Some(if exponent < 0 {
        format!("{minus}0.{}{}", "0".repeat((-exponent - 1) as usize), text(&digits))
    } else {
        let whole = exponent as usize + 1;
        let mut ds = digits.clone();
        while ds.len() < whole { ds.push(0); }
        let fraction = text(&ds[whole..]);
        format!("{minus}{}{}", text(&ds[..whole]), if fraction.is_empty() { String::new() } else { format!(".{fraction}") })
    })
}

pub fn report(machine: &Machine) -> String {
    let ram = &machine.bus.ram;
    // nothing to read until the firmware has set P/YR (12 after a power-up)
    let at = FINANCIAL + 5 * 8;
    if !number(&ram[at..at + 8]).map_or(false, |n| n != "0") { return String::new(); }
    let object = |at: usize| number(&ram[at..at + 8]).unwrap_or_else(|| "?".into());
    let mut out = String::new();
    let mut line = |section: &str, name: &str, value: &str| { out.push_str(&format!("{section}\t{name}\t{value}\n")); };
    let rpn = ram[MODE] == 2;
    if rpn {
        line("stack", "X", &object(X));
        for (n, name) in ["Y", "Z", "T"].iter().enumerate() { line("stack", name, &object(STACK_REST + 8 * n)); }
    }
    line("state", "Mode", ["Chain", "Algebraic", "RPN"].get(ram[MODE] as usize).copied().unwrap_or("?"));
    if !rpn { line("state", "Last result", &object(X)); }
    for n in 0..10 { line("register", &n.to_string(), &object(REGISTERS + 8 * n)); }
    for (n, name) in FINANCIAL_NAMES.iter().enumerate() { line("financial", name, &object(FINANCIAL + 8 * n)); }
    let (a, b) = (ram[FLAGS_A], ram[FLAGS_B]);
    line("setting", "Payments", if b & 4 != 0 { "Begin" } else { "End" });
    line("setting", "Angle", if ram[ANGLE] != 0 { "Degrees" } else { "Radians" });
    line("setting", "Date format", if b & 1 != 0 { "D.MY" } else { "M.DY" });
    line("setting", "Days", if a & 0x80 != 0 { "360" } else { "Actual" });
    line("setting", "Coupons", if b & 0x40 != 0 { "Semi" } else { "Annual" });
    for (n, name) in STATISTICS_NAMES.iter().enumerate() { line("statistics", name, &object(STATISTICS + 8 * n)); }
    let last = ram[LAST_CASH_FLOW];
    if last != 0xff && last < 45 {
        for i in 0..=last as usize {
            let at = CASH_FLOWS + 16 * i;
            let amount = object(at);
            if i == 0 { line("cashflow", "CF0", &amount); } else { line("cashflow", &format!("CF{i}"), &format!("{amount} x{}", object(at + 8))); }
        }
    }
    out
}

#[cfg(test)]
mod tests {
    use super::number;
    fn n(hex: &str) -> Option<String> { number(&(0..8).map(|i| u8::from_str_radix(&hex[2 * i..2 * i + 2], 16).unwrap()).collect::<Vec<u8>>()) }
    #[test]
    fn numbers_read_as_the_calculator_shows_them() {
        assert_eq!(n("0000000000000000").unwrap(), "0");
        assert_eq!(n("0200000000007707").unwrap(), "777");
        assert_eq!(n("0300000000705604").unwrap(), "4567");
        assert_eq!(n("0b20018967452301").unwrap(), "123456789012");
        assert_eq!(n("fe00000000000005").unwrap(), "0.05");
        assert_eq!(n("0100000000005094").unwrap(), "-45");
        assert_eq!(n("0100000000002001").unwrap(), "12");
        assert_eq!(n("00000000000000ff"), None);
        assert_eq!(n("1400000000000005").unwrap(), "5e+20");
    }
}
