// SPDX-License-Identifier: GPL-2.0-or-later
//! What the calculator holds, for the page's panels.
//!
//! One line per item, three fields separated by tabs: section, name, value.
//! - `stack`: the RPN stack, name is the level (X, Y, Z, T); only in RPN mode, where it is a stack;
//! - `state`: how it calculates, e.g. `state  Mode  RPN`; outside RPN also `Last result`, the answer the last
//!   calculation gave (what the stack's X slot holds then; the other three slots are not used in those modes);
//! - `register`: a memory register;
//! - `financial`: N, I/YR, PV, PMT, FV, P/YR and the others the model has;
//! - `program` (30b): name is the program, `0` to `9`, value one step; a program's lines are its steps in order,
//!   and a program with no steps has no lines. A key assigned to the program (its "step 0") comes first, as `Key <legend>`.
//!
//! Names and values are shown as they are. An empty report means nothing can be read yet.
//!
//! Where it all lives was found by experiment on the running firmware, not from its code: the backup RAM holds the
//! calculator's numbers as eight-byte objects, and the two models keep them at different places.

use crate::Machine;

/// Where one model keeps its numbers in the backup RAM (byte offsets).
struct Layout {
    /// The four stack levels X, Y, Z, T, one after another.
    stack: usize,
    /// The ten memory registers 0 to 9.
    registers: usize,
    /// N, I/YR, PV, PMT, FV, P/YR.
    financial: usize,
    /// The calculation mode: 0 Chain, 1 Algebraic, 2 RPN.
    mode: usize,
    /// Whether the model has programs (the 30b).
    programs: bool,
}
const HP30B: Layout = Layout { stack: 0x460, registers: 0x480, financial: 0x4d8, mode: 0x92, programs: true };
const HP20B: Layout = Layout { stack: 0x1b0, registers: 0x1d0, financial: 0x548, mode: 0x9a, programs: false };
const FINANCIAL: [&str; 6] = ["N", "I/YR", "PV", "PMT", "FV", "P/YR"];
const STACK: [&str; 4] = ["X", "Y", "Z", "T"];
/// The payment timing is a bit of the flags in the first bytes of the backup RAM (set: payments at the beginning).
const FLAGS: usize = 9;
const BEGIN: u8 = 0x20;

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

/// Which layout this firmware uses, told by the default payments per year (12) the firmware stores at power-up,
/// which sits at a different place in each; None while neither has been written.
fn layout(backup: &[u8]) -> Option<&'static Layout> {
    [&HP30B, &HP20B].into_iter().find(|l| {
        let at = l.financial + 5 * 8;
        backup.len() >= at + 8 && number(&backup[at..at + 8]).map_or(false, |n| n != "0")
    })
}

pub fn report(machine: &Machine) -> String {
    let backup = &machine.bus.backup;
    let Some(l) = layout(backup) else { return String::new() };
    let object = |at: usize| number(&backup[at..at + 8]).unwrap_or_else(|| "?".into());
    let mut out = String::new();
    let mut line = |section: &str, name: &str, value: &str| { out.push_str(&format!("{section}\t{name}\t{value}\n")); };
    let rpn = backup[l.mode] == 2;
    if rpn { for (n, name) in STACK.iter().enumerate() { line("stack", name, &object(l.stack + 8 * n)); } }
    line("state", "Mode", ["Chain", "Algebraic", "RPN"].get(backup[l.mode] as usize).copied().unwrap_or("?"));
    if !rpn { line("state", "Last result", &object(l.stack)); }
    line("state", "Payments", if backup[FLAGS] & BEGIN != 0 { "Begin" } else { "End" });
    for n in 0..10 { line("register", &n.to_string(), &object(l.registers + 8 * n)); }
    for (n, name) in FINANCIAL.iter().enumerate() { line("financial", name, &object(l.financial + 8 * n)); }
    if l.programs {
        for (n, steps) in programs(backup).iter().enumerate() { for step in steps { line("program", &n.to_string(), step); } }
    }
    out
}

/// The legends of the keys (primary, shifted, held with shift), in the order the programs number them: a key's code is its matrix column times six plus
/// its row, and a program step is that code (a key pressed on its own), or that code plus 42 (pressed after shift),
/// or plus 84 (pressed while shift is held: the programming instructions).
const KEYS: &str = include_str!("../../data/keys-30b.tsv");
fn legends(code: usize) -> Option<[String; 3]> {
    KEYS.lines().filter(|l| !l.starts_with('#')).skip(1).find_map(|l| {
        let f: Vec<&str> = l.split('\t').collect();
        let (c, r): (usize, usize) = (f.first()?.parse().ok()?, f.get(1)?.parse().ok()?);
        (c * 6 + r == code).then(|| [5, 6, 7].map(|i| f.get(i).unwrap_or(&"").to_string()))
    })
}
/// What follows a programming instruction in the program.
#[derive(Clone, Copy, PartialEq)]
enum Operand { None, /** a label number, 0 to 99, one byte */ Label, /** a register or digit, one byte */ Digit, /** a text ending in a zero byte */ Text }
/// The programming instructions, by code minus 84, with their names as the calculator's own step display spells them.
/// `None` for a code no instruction was seen on (Debug and Solve, in HP's list of instructions, answered to no key).
fn instruction(n: usize) -> Option<(&'static str, Operand)> {
    use Operand::*;
    Some(match n {
        0 => ("?=", None), 1 => ("?\u{2260}", None), 2 => ("?<", None), 3 => ("?\u{2264}", None), 4 => ("?\u{2265}", None), 5 => ("?>", None),
        6 => ("Gto", Label), 7 => ("GT", Label), 8 => ("GF", Label), 10 => ("Lbl", Label), 11 => ("Stop", None),
        12 => ("Disp", Digit), 13 => ("R/S", None), 14 => ("DSE", Digit), 15 => ("ISG", Digit),
        19 => ("Call", Label), 20 => ("RTN", None), 21 => ("Message", Text),
        _ => return Option::None,
    })
}
/// One program step as text, and how many operand bytes follow it.
fn step(code: u8, rest: &[u8]) -> (String, usize) {
    let code = code as usize;
    let key = |c: usize, which: usize| legends(c).map(|l| l[which].clone()).filter(|t| !t.is_empty());
    let unknown = || format!("?{code:02X}");
    match code {
        0..=41 => (key(code, 0).unwrap_or_else(unknown), 0),
        42..=83 => (key(code - 42, 1).unwrap_or_else(unknown), 0),
        _ => {
            // the key held with shift: a legend of its own where the key has one (Black-Scholes on the Bond key), else an instruction
            if let Some(name) = key(code - 84, 2) { return (name, 0); }
            let Some((name, operand)) = instruction(code - 84) else { return (unknown(), 0) };
            match (operand, rest.first()) {
                (Operand::Label, Some(&n)) => (format!("{name} {n:02}"), 1),
                (Operand::Digit, Some(&n)) => (format!("{name} {n}"), 1),
                (Operand::Text, _) => {
                    let n = rest.iter().position(|&b| b == 0).unwrap_or(rest.len());
                    (format!("{name} {}", String::from_utf8_lossy(&rest[..n])), (n + 1).min(rest.len()))
                }
                _ => (name.to_string(), 0),
            }
        }
    }
}
/// The ten programs' steps. The backup RAM keeps ten end positions (two bytes each, counted from the start of the
/// program area), and the programs one after another from there; a program that has been opened starts with a byte
/// for the key assigned to it (0x9D: none).
fn programs(backup: &[u8]) -> Vec<Vec<String>> {
    const ENDS: usize = 0x6c8;
    const AREA: usize = 0x6dd;
    const NONE: u8 = 0x9d;
    let mut out = vec![Vec::new(); 10];
    if backup.len() < AREA { return out; }
    let mut start = 0usize;
    for (n, steps) in out.iter_mut().enumerate() {
        let end = u16::from_le_bytes([backup[ENDS + 2 * n], backup[ENDS + 2 * n + 1]]) as usize;
        if end < start || AREA + end > backup.len() { break; }
        let bytes = &backup[AREA + start..AREA + end];
        start = end;
        let Some((&assigned, mut rest)) = bytes.split_first() else { continue };
        if assigned != NONE { steps.push(format!("Key {}", step(assigned, &[]).0)); }
        while let Some((&code, tail)) = rest.split_first() {
            let (text, operands) = step(code, tail);
            steps.push(text);
            rest = &tail[operands.min(tail.len())..];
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
