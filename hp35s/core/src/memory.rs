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

// The polar form needs a number as a float and back. Rust's own conversions (`str::parse::<f64>`, `{:e}`) put 40 KB
// into the page, so the two below do just what the strings here need; a test holds them to the library's results.

/// 10 to the `n`th; exact up to 1e22, which covers the numbers in everyday use.
fn power_of_ten(n: u32) -> f64 { (0..n.min(400)).fold(1.0, |p, _| p * 10.0) }

/// Signed digits and power of ten of a number that `render` wrote.
fn decimal(s: &str) -> (f64, i32) {
    let (mut digits, mut scale, mut exponent) = (0u64, 0i32, 0i32);
    let (mut negative, mut fraction, mut in_exponent, mut exponent_negative) = (false, false, false, false);
    for c in s.bytes() {
        match c {
            b'-' if in_exponent => exponent_negative = true,
            b'-' => negative = true,
            b'.' => fraction = true,
            b'e' => in_exponent = true,
            b'0'..=b'9' if in_exponent => exponent = exponent.saturating_mul(10).saturating_add((c - b'0') as i32),
            b'0'..=b'9' => {
                digits = digits.saturating_mul(10).saturating_add((c - b'0') as u64);
                if fraction { scale -= 1; }
            }
            _ => {}
        }
    }
    let e = scale.saturating_add(if exponent_negative { -exponent } else { exponent });
    // A signed 16-bit exponent, with at most eleven fractional digits.
    let e = e.clamp(i16::MIN as i32 - 11, i16::MAX as i32);
    (if negative { -(digits as f64) } else { digits as f64 }, e)
}

fn scaled(digits: f64, exponent: i32) -> f64 {
    if digits == 0.0 { return 0.0; }
    let p = power_of_ten(exponent.unsigned_abs());
    if exponent < 0 { digits / p } else { digits * p }
}

/// a * b as the rounded product and what the rounding left out (Dekker's method; for numbers far from overflow).
fn exact_product(a: f64, b: f64) -> (f64, f64) {
    let split = |x: f64| { let c = 134_217_729.0 * x; let high = c - (c - x); (high, x - high) };
    let ((ah, al), (bh, bl)) = (split(a), split(b));
    let product = a * b;
    (product, ((ah * bh - product) + ah * bl + al * bh) + al * bl)
}

/// A computed number the way `number` writes the calculator's own: twelve significant digits.
fn real_scaled(x: f64, scale: i32) -> String {
    if x == 0.0 || !x.is_finite() { return "0".into(); }
    let a = x.abs();
    let mut exponent = 0i32;
    let mut lead = a;
    while lead >= 10.0 { lead /= 10.0; exponent += 1; }
    while lead < 1.0 { lead *= 10.0; exponent -= 1; }
    // 10 to the more than 308th is no float: a tiny number is brought up first.
    let (a, shift) = if exponent < -290 { (a * power_of_ten(100), 11 - exponent - 100) } else { (a, 11 - exponent) };
    let p = power_of_ten(shift.unsigned_abs());
    let scaled = if shift < 0 { a / p } else { a * p };
    let mut whole = scaled.round_ties_even() as u64;
    // Scaling rounds once. Only when that lands exactly half-way can it have changed which way the digits go, and then
    // the exact remainder says where the number really was.
    if scaled - scaled.floor() == 0.5 {
        let beyond = if shift < 0 {
            let (product, error) = exact_product(scaled, p);
            (a - product) - error
        } else {
            exact_product(a, p).1
        };
        if beyond > 0.0 { whole = scaled.ceil() as u64; }
        if beyond < 0.0 { whole = scaled.floor() as u64; }
    }
    if whole >= 1_000_000_000_000 { whole /= 10; exponent += 1; }
    let mut digits = vec![0u8; 12];
    for d in digits.iter_mut().rev() { *d = (whole % 10) as u8; whole /= 10; }
    render(x < 0.0, digits, exponent + scale)
}

/// The length of (x, y), without overflow on the way.
fn length(x: f64, y: f64) -> f64 {
    let (big, small) = if x.abs() >= y.abs() { (x.abs(), y.abs()) } else { (y.abs(), x.abs()) };
    if big == 0.0 || !big.is_finite() { return big; }
    let ratio = small / big;
    big * (1.0 + ratio * ratio).sqrt()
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
                // Divide both components by the same power of ten. Even the largest or smallest
                // calculator value then fits, and the exponent goes back on the length alone.
                let ((a, ea), (b, eb)) = (decimal(re), decimal(im));
                let scale = if a == 0.0 { eb } else if b == 0.0 { ea } else { ea.max(eb) };
                let (x, y) = (scaled(a, ea - scale), scaled(b, eb - scale));
                // Near the positive real axis even the ratio may underflow. With at most twelve
                // digits in each component, atan(y/x) here agrees with y/x to all displayed places.
                let (theta, shift) = if a > 0.0 && eb < ea - 32 { (b / a, eb - ea) } else { (y.atan2(x), 0) };
                let theta = match angle { Angle::Degrees => theta.to_degrees(), Angle::Radians => theta, Angle::Grads => theta * 200.0 / std::f64::consts::PI };
                format!("{}∠{}", real_scaled(length(x, y), scale), real_scaled(theta, shift))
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
    use super::{decimal, length, number, real_scaled, render, scaled};
    fn float(s: &str) -> f64 { let (d, e) = decimal(s); scaled(d, e) }
    fn real(x: f64) -> String { real_scaled(x, 0) }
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

    /// The library's way, which `real` and `float` replace to keep the page small.
    fn library(x: f64) -> String {
        if x == 0.0 || !x.is_finite() { return "0".into(); }
        let s = format!("{:.11e}", x.abs());
        let (mantissa, exponent) = s.split_once('e').unwrap();
        let digits = mantissa.chars().filter(|c| c.is_ascii_digit()).map(|c| c as u8 - b'0').collect();
        render(x < 0.0, digits, exponent.parse().unwrap())
    }

    #[test]
    fn floats_are_read_and_written_as_the_library_does() {
        let mut seed = 0x2545_f491_4f6c_dd1du64;
        let mut next = move || { seed ^= seed << 13; seed ^= seed >> 7; seed ^= seed << 17; seed };
        for round in 0..200_000 {
            let digits: Vec<u8> = (0..12).map(|i| if i == 0 { 1 + (next() % 9) as u8 } else if round % 3 == 0 && i > 3 { 0 } else { (next() % 10) as u8 }).collect();
            let exponent = if round % 2 == 0 { (next() % 25) as i32 - 12 } else { (next() % 201) as i32 - 100 };
            let s = render(next() & 1 == 1, digits, exponent);
            let want: f64 = s.parse().unwrap();
            // the same float while the power of ten is exact, else within a few units in the last place
            let exact = (-10..=21).contains(&exponent);
            assert!(if exact { float(&s) == want } else { (float(&s) - want).abs() <= want.abs() * 1e-14 }, "{s}");
            assert_eq!(real(float(&s)), library(float(&s)), "{s}");
        }
        // `length` is `hypot` to a unit or two in the last place: the strings differ only where the true value sits
        // half-way between two twelfth digits, and then by one in that digit.
        let mut off_by_one = 0;
        for _ in 0..200_000 {
            let a = (next() % 2_000_000) as f64 / 1000.0 - 1000.0;
            let b = (next() % 2_000_000) as f64 / 1000.0 - 1000.0;
            let (mine, theirs) = (real(length(a, b)), library(a.hypot(b)));
            if mine != theirs {
                off_by_one += 1;
                assert!((float(&mine) - float(&theirs)).abs() <= float(&theirs) * 2e-11, "{a} {b}: {mine} {theirs}");
            }
            let degrees = b.atan2(a).to_degrees();
            assert_eq!(real(degrees), library(degrees), "{a} {b}");
        }
        assert!(off_by_one < 100, "{off_by_one} of 200000");
        eprintln!("lengths that differ in the twelfth digit: {off_by_one} of 200000");
        for x in [12345678901.25, 0.5, 999999999999.5, 1e300, 1e-300, 9.999999999995] { assert_eq!(real(x), library(x), "{x}"); }
    }
}
