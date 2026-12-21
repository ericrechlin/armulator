// SPDX-License-Identifier: GPL-2.0-or-later
//! How quickly keys get through: a short tap is seen, typing keeps up, and a held backspace repeats at a useful pace.
//! HP's emulator is the yardstick (measured under Wine: a held backspace deletes one digit at once, starts repeating
//! after about 0.15 s, and a 12 digit entry is gone in about 0.25 s; a 69! takes 0.3 s). With the user's own firmware
//! (CORE35S_ROM); skipped without it.
use core35s::Machine;

const SEC: u64 = core35s::CPU_HZ;
const MS: u64 = SEC / 1000;
const BACKSPACE: (usize, usize) = (5, 2);

fn machine() -> Option<Machine> {
    let p = std::env::var("CORE35S_ROM").ok()?;
    let mut m = Machine::new(core35s::rom_from_image(&std::fs::read(p).ok()?).ok()?);
    m.run(7 * SEC);
    m.set_key(0, 0, true); m.run(SEC / 2); m.set_key(0, 0, false); m.run(3 * SEC);
    Some(m)
}

/// Types `count` digits, alternately 6 and 9, each key down for `hold` ms and then up for `gap` ms; returns the
/// milliseconds from the first key down until `count` characters showed, or None.
fn type_digits(m: &mut Machine, count: usize, hold: u64, gap: u64) -> Option<u64> {
    let (mut t, mut done) = (0, None);
    for i in 0..count {
        let k = if i % 2 == 0 { (8, 1) } else { (6, 2) };
        m.set_key(k.0, k.1, true);
        for up in [false, true] {
            for _ in 0..(if up { gap } else { hold }) {
                m.run(MS); t += 1;
                if done.is_none() && m.text(1).chars().filter(|c| c.is_ascii_digit()).count() >= count { done = Some(t); }
            }
            if !up { m.set_key(k.0, k.1, false); }
        }
    }
    for _ in 0..1500 { if done.is_some() { break; } m.run(MS); t += 1; if m.text(1).chars().filter(|c| c.is_ascii_digit()).count() >= count { done = Some(t); } }
    done
}

#[test]
fn a_tap_of_twenty_milliseconds_is_seen() {
    let Some(mut m) = machine() else { return };
    // 12 keys, 20 ms down and 20 ms up: 25 keys a second, far faster than anyone types
    let done = type_digits(&mut m, 12, 20, 20);
    assert!(done.is_some(), "only {:?} showed", m.text(1));
    assert_eq!(m.text(1).chars().filter(|c| c.is_ascii_digit()).count(), 12);
}

#[test]
fn typing_keeps_up_with_a_fast_typist() {
    let Some(mut m) = machine() else { return };
    // 8 keys a second (60 ms down, 60 ms up): the last digit shows within 0.2 s of the last key going down
    let done = type_digits(&mut m, 12, 60, 60).expect("all twelve digits");
    eprintln!("12 digits at 8 keys a second: shown after {done} ms");
    assert!(done <= 11 * 120 + 200, "twelve digits took {done} ms");
}

#[test]
fn a_digit_shows_within_a_tenth_of_a_second() {
    let Some(mut m) = machine() else { return };
    m.set_key(8, 1, true);
    let mut shown = None;
    for t in 1..=300 { m.run(MS); if shown.is_none() && m.text(1).starts_with('6') { shown = Some(t); } }
    m.set_key(8, 1, false);
    let shown = shown.expect("the digit");
    eprintln!("digit shown after {shown} ms");
    assert!(shown <= 100, "{shown} ms");
}

#[test]
fn a_held_backspace_deletes_one_at_once_then_repeats() {
    let Some(mut m) = machine() else { return };
    type_digits(&mut m, 12, 50, 50).unwrap();
    m.run(SEC);
    let digits = |m: &Machine| m.text(1).chars().filter(|c| c.is_ascii_digit()).count();
    assert_eq!(digits(&m), 12);
    m.set_key(BACKSPACE.0, BACKSPACE.1, true);
    let (mut first, mut repeating, mut empty) = (None, None, None);
    for t in 1..=3000u64 {
        m.run(MS);
        let n = digits(&m);
        if first.is_none() && n < 12 { first = Some(t); }
        if repeating.is_none() && n < 10 { repeating = Some(t); }
        if empty.is_none() && m.text(1).starts_with("0.") { empty = Some(t); break; }
    }
    m.set_key(BACKSPACE.0, BACKSPACE.1, false);
    let (first, repeating, empty) = (first.expect("a first deletion"), repeating.expect("repeats"), empty.expect("wiped"));
    eprintln!("held backspace: first deletion {first} ms, two gone {repeating} ms, twelve wiped {empty} ms");
    assert!(first <= 60, "first deletion after {first} ms");
    assert!(repeating <= 300, "the repeat had deleted two by {repeating} ms");
    assert!(empty <= 900, "twelve digits wiped after {empty} ms");
}
