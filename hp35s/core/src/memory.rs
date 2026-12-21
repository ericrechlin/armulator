// SPDX-License-Identifier: GPL-2.0-or-later
//! What the calculator holds, for the page's Stack and Registers panel, in the line format of the other calculators'
//! `memory::report`: one line per item, three fields separated by tabs: section, name, value.
//! - `stack`: X, Y, Z, T (RPN) and `Last x`; X is the entered X, not a number still being typed;
//! - `state`: Mode (RPN or Algebraic), Angle (Degrees, Radians or Grads), Base (DEC, HEX, OCT or BIN) and Display
//!   (FIX 4, SCI 3, ENG 2 or ALL);
//! - `register`: the variables A to Z;
//!
//! A value is a real number (`7`, `-0.5`, `1.5e-10`) or a complex one, written as the calculator shows it:
//! `3+4i` or `3-4.5i` (rectangular) or `5∠53.13010235` (polar, the angle in the angle mode of the `Angle` line); the
//! `state` line `Complex` says which of the two the calculator is set to (`Rectangular` or `Polar`) and the values of the
//! stack, LAST x, the variables and the statistics follow it.
//! - `statistics`: n, Σx, Σy, Σx², Σy², Σxy (one line each);
//! - `flag`: flags 0 to 4, the five the glass shows as annunciators (1 = set).
//!
//! Where it all lives was found by experiment on the running firmware, not from its code. A number is a record of
//! twelve bytes around its top mantissa byte H (offsets from H): -6 to 0 hold the mantissa as twelve packed digits
//! (H's low nibble is the first digit, then each lower byte's two nibbles, the lowest byte's high nibble the last),
//! +1/+2 the exponent as a 16-bit little-endian number, +4 is 0xFF for a negative number. The stack is in RAM; the
//! variables and statistics are in the serial memory (the calculator's own, kept when it is off).

use crate::display::{ANN_ALG, ANN_BIN, ANN_GRAD_G, ANN_HEX, ANN_OCT, ANN_RAD, ANN_RPN, ANN_FLAG};
use crate::Machine;

/// The top mantissa byte of X, Y, Z, T and of Last x in RAM.
const STACK: [usize; 4] = [0x7d2, 0x7f7, 0x81c, 0x841];
const LAST_X: usize = 0x436;
/// Variable A in the serial memory; the others follow 37 bytes apart.
const VARIABLES: usize = 0x2f0;
const VARIABLE_SIZE: usize = 37;
/// n, Σx, Σy, Σx², Σy², Σxy in the serial memory, twelve bytes apart.
const STATISTICS: usize = 0x6b2;
/// The display format in RAM: 0xa44 is 0 FIX, 1 SCI, 2 ENG, 3 ALL; 0xa84 the digits shown (kept at 4 under ALL).
const FORMAT: usize = 0xa44;
const DIGITS: usize = 0xa84;
/// Bit 2 of this RAM byte is set while the calculator shows complex numbers as r∠θ (DISPLAY menu, item 0), clear while
/// it shows them as x i y (item 9 or the other item of the same page).
const POLAR: usize = 0x650;
const STATISTICS_NAMES: [&str; 6] = ["n", "Σx", "Σy", "Σx²", "Σy²", "Σxy"];

/// A number as the calculator shows it without rounding (trailing zeros dropped), from the twelve bytes around it:
/// `r[6]` is the top mantissa byte. None when the bytes are no number.
pub fn number(r: &[u8]) -> Option<String> {
    if r.len() < 12 { return None; }
    let mut digits = vec![r[6] & 15];
    for i in (1..6).rev() { digits.push(r[i] >> 4); digits.push(r[i] & 15); }
    digits.push(r[0] >> 4);
    if r[6] >> 4 != 0 || digits.iter().any(|&d| d > 9) || (r[10] != 0 && r[10] != 0xff) { return None; }
    let exponent = i16::from_le_bytes([r[7], r[8]]) as i32;
    Some(render(r[10] == 0xff, digits, exponent))
}

/// Digits (most significant first, the point after the first) and a decimal exponent as the calculator shows a number
/// without rounding: plain up to twelve places, else with an exponent (`1.5e-10`).
fn render(negative: bool, mut digits: Vec<u8>, exponent: i32) -> String {
    while digits.last() == Some(&0) { digits.pop(); }
    if digits.is_empty() { return "0".into(); }
    let text = |ds: &[u8]| ds.iter().map(|d| (b'0' + d) as char).collect::<String>();
    let minus = if negative { "-" } else { "" };
    if !(-9..=12).contains(&exponent) {
        let rest = text(&digits[1..]);
        let fraction = if rest.is_empty() { String::new() } else { format!(".{rest}") };
        return format!("{minus}{}{}e{}{}", digits[0], fraction, if exponent < 0 { "-" } else { "+" }, exponent.abs());
    }
    if exponent < 0 {
        format!("{minus}0.{}{}", "0".repeat((-exponent - 1) as usize), text(&digits))
    } else {
        let whole = exponent as usize + 1;
        let mut ds = digits.clone();
        while ds.len() < whole { ds.push(0); }
        let fraction = text(&ds[whole..]);
        format!("{minus}{}{}", text(&ds[..whole]), if fraction.is_empty() { String::new() } else { format!(".{fraction}") })
    }
}

/// A computed number the way `number` writes the calculator's own: twelve significant digits.
fn real(x: f64) -> String {
    if x == 0.0 || !x.is_finite() { return "0".into(); }
    let s = format!("{:.11e}", x.abs());
    let (mantissa, exponent) = s.split_once('e').unwrap();
    let digits = mantissa.chars().filter(|c| c.is_ascii_digit()).map(|c| c as u8 - b'0').collect();
    render(x < 0.0, digits, exponent.parse().unwrap())
}

/// What a stack place, LAST x, variable or statistics register holds: a real number or a complex one. A complex
/// number is two of those twelve-byte records, the real part at `h - 6` and the imaginary part twelve bytes on, and a
/// flag byte 29 bytes after `h` (the last of the 37 bytes of the place) is 1.
#[derive(Debug, PartialEq, Clone)]
pub enum Value { Real(String), Complex(String, String) }

impl Value {
    /// The value in a place of `buf` whose top mantissa byte is `h`. LAST x is laid out differently: its imaginary
    /// part's sign is not in the record but 53 bytes after `h` (0xff for negative), the flag byte is not always set and
    /// leftovers of the calculation lie next to the record, so there a non-zero imaginary part is what makes it complex
    /// (a complex LAST x with an imaginary part of exactly zero reads as a real number).
    pub fn read(buf: &[u8], h: usize, last_x: bool) -> Option<Value> {
        let re = number(&buf[h - 6..h + 6])?;
        let slot = buf.get(h - 6..h + 31)?;
        let flag = slot[35] == 1;
        let mut imaginary = slot[12..24].to_vec();
        if last_x { imaginary[10] = if buf.get(h + 53) == Some(&0xff) { 0xff } else { 0 }; }
        match number(&imaginary) {
            Some(im) if (flag && !last_x) || (last_x && (flag || im != "0")) => Some(Value::Complex(re, im)),
            _ => Some(Value::Real(re)),
        }
    }
    /// The value as the calculator shows it: `3+4i` (rectangular) or `5∠53.1301..` (polar, the angle in `angle`).
    pub fn show(&self, polar: bool, angle: Angle) -> String {
        match self {
            Value::Real(x) => x.clone(),
            Value::Complex(re, im) if !polar => format!("{re}{}{}i", if im.starts_with('-') { "" } else { "+" }, im),
            Value::Complex(re, im) => {
                let (x, y) = (re.parse::<f64>().unwrap_or(0.0), im.parse::<f64>().unwrap_or(0.0));
                let theta = y.atan2(x);
                let theta = match angle { Angle::Degrees => theta.to_degrees(), Angle::Radians => theta, Angle::Grads => theta * 200.0 / std::f64::consts::PI };
                format!("{}∠{}", real(x.hypot(y)), real(if x == 0.0 && y == 0.0 { 0.0 } else { theta }))
            }
        }
    }
}

#[derive(Clone, Copy)]
pub enum Angle { Degrees, Radians, Grads }

/// The report; empty until the firmware has started up (the glass shows something).
pub fn report(m: &Machine) -> String {
    let (ram, store) = (&m.bus.ram, &m.bus.store);
    if m.text(0).is_empty() && m.text(1).is_empty() && !m.off() { return String::new(); }
    let polar = ram[POLAR] & 4 != 0;
    let angle = if m.annunciator_raw(ANN_GRAD_G) { Angle::Grads } else if m.annunciator_raw(ANN_RAD) { Angle::Radians } else { Angle::Degrees };
    let obj = |buf: &[u8], h: usize| Value::read(buf, h, false).map(|v| v.show(polar, angle)).unwrap_or_else(|| "?".into());
    let last = |buf: &[u8], h: usize| Value::read(buf, h, true).map(|v| v.show(polar, angle)).unwrap_or_else(|| "?".into());
    let mut out = String::new();
    let mut line = |section: &str, name: &str, value: &str| { out.push_str(&format!("{section}\t{name}\t{value}\n")); };
    for (name, h) in ["X", "Y", "Z", "T"].iter().zip(STACK) { line("stack", name, &obj(ram, h)); }
    line("stack", "Last x", &last(ram, LAST_X));
    line("state", "Mode", if m.annunciator_raw(ANN_ALG) { "Algebraic" } else { "RPN" });
    line("state", "Angle", if m.annunciator_raw(ANN_GRAD_G) { "Grads" } else if m.annunciator_raw(ANN_RAD) { "Radians" } else { "Degrees" });
    line("state", "Base", if m.annunciator_raw(ANN_HEX) { "HEX" } else if m.annunciator_raw(ANN_OCT) { "OCT" } else if m.annunciator_raw(ANN_BIN) { "BIN" } else { "DEC" });
    line("state", "Complex", if polar { "Polar" } else { "Rectangular" });
    line("state", "Display", &match ram[FORMAT] { 0 => format!("FIX {}", ram[DIGITS]), 1 => format!("SCI {}", ram[DIGITS]), 2 => format!("ENG {}", ram[DIGITS]), 3 => "ALL".to_string(), _ => "?".to_string() });
    for i in 0..26 { line("register", &((b'A' + i as u8) as char).to_string(), &obj(store, VARIABLES + VARIABLE_SIZE * i)); }
    for (i, name) in STATISTICS_NAMES.iter().enumerate() { line("statistics", name, &number(&store[STATISTICS + 12 * i - 6..STATISTICS + 12 * i + 6]).unwrap_or_else(|| "?".into())); }
    let _ = ANN_RPN;
    for i in 0..5 { line("flag", &i.to_string(), if m.annunciator_raw(ANN_FLAG[i]) { "1" } else { "0" }); }
    out
}

#[cfg(test)]
mod tests {
    use super::number;
    fn n(hex: &str) -> Option<String> { number(&(0..12).map(|i| u8::from_str_radix(&hex[2 * i..2 * i + 2], 16).unwrap()).collect::<Vec<u8>>()) }
    #[test]
    fn numbers_read_as_the_calculator_shows_them() {
        assert_eq!(n("000000000000070000000000").unwrap(), "7");
        assert_eq!(n("200189674523010000000000").unwrap(), "1.23456789012");
        assert_eq!(n("20018967452301f9ff000000").unwrap(), "0.000000123456789012");
        assert_eq!(n("00000000000007000000ff00").unwrap(), "-7");
        assert_eq!(n("00000000000007000000ab00"), None);
        assert_eq!(n("000000000000000000000000").unwrap(), "0");
        assert_eq!(n("000000000000010500000000").unwrap(), "100000");
    }
}
