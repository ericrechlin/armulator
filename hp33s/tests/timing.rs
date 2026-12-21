// SPDX-License-Identifier: GPL-2.0-or-later
//! What the firmware times by its two ticks, which are fixed in real time: a change of the processor's clock must not
//! change these. The figures are what the core does, the same at the 35s's clock and at the 33s's.
mod common;
use common::*;
use core35s::Machine;

const MS: u64 = SEC / 1000;

/// The times in ms at which `watch` changes while the machine runs for `ms`.
fn changes<T: PartialEq>(m: &mut Machine, ms: u64, watch: impl Fn(&Machine) -> T) -> Vec<u64> {
    let (mut last, mut at) = (watch(m), Vec::new());
    for t in 0..ms / 10 {
        m.run(10 * MS);
        let now = watch(m);
        if now != last { at.push((t + 1) * 10); last = now; }
    }
    at
}

#[test]
fn a_held_arrow_repeats_at_the_firmware_s_pace() {
    let Some(mut m) = rpn() else { return };
    press(&mut m, "L RS L + SQ SQ SQ SQ SQ SQ SQ SQ SQ");
    hold(&mut m, "UP", true);
    // the step number in the second line
    let at = changes(&mut m, 3000, |m| m.text(1).get(..5).map(String::from).filter(|s| s.starts_with('F')));
    let first = at[1] - at[0];
    let steady = (at[at.len() - 1] - at[at.len() - 9]) as f64 / 8.0;
    assert!((150..=250).contains(&first) && (65.0..95.0).contains(&steady), "first repeat {first} ms, then every {steady} ms: {at:?}");
}

/// The User's Guide says PSE holds X for about a second. Here it is 0.3 s, as on the 35s's core: it counts the key-scan
/// tick, whose rate was fitted to key repeat. Open until a real calculator is timed.
#[test]
fn a_pause_holds_the_display() {
    let Some(mut m) = rpn() else { return };
    press(&mut m, "L RS L + EXP 7 R RS 8 R + C XEQ");
    hold(&mut m, "EXP", true);
    m.run(100 * MS);
    hold(&mut m, "EXP", false);
    let (mut wait, mut held) = (0, 0);
    while m.text(1) != "7.0000" && wait < 1000 { m.run(10 * MS); wait += 10; }
    while m.text(1) == "7.0000" { m.run(10 * MS); held += 10; }
    assert!((250..=400).contains(&held), "held {held} ms");
}

#[test]
fn it_switches_itself_off_after_ten_minutes() {
    let Some(mut m) = rpn() else { return };
    let mut seconds = 0;
    while !m.off() && seconds < 1200 { m.run(SEC); seconds += 1; }
    assert!((595..=605).contains(&seconds), "off after {seconds} s without a key");
}
