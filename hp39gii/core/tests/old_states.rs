// SPDX-License-Identifier: GPL-2.0-or-later
//! Calculators saved by earlier published versions open and take keys, whatever redirects came with them; and one that has
//! frozen says so, so that the page does not store it. The firmware (needs FIRMWARE; skipped otherwise) runs here on
//! the runtime of each version, as it did in that version.
use core39::Machine;
use std::sync::OnceLock;

const PUBLISHED: [(&str, &[u8], &str); 7] = [
    ("build 2", include_bytes!("runtimes/build-2.bin"), include_str!("../runtime/published/build-2.txt")),
    ("build 3", include_bytes!("runtimes/build-3.bin"), include_str!("../runtime/published/build-3.txt")),
    ("build 4", include_bytes!("runtimes/build-4.bin"), include_str!("../runtime/published/build-4.txt")),
    ("builds 5 to 8", include_bytes!("runtimes/build-5.bin"), include_str!("../runtime/published/build-5.txt")),
    ("builds 9 and 10", include_bytes!("runtimes/build-9.bin"), include_str!("../runtime/published/build-9.txt")),
    ("builds 11 and 12", include_bytes!("runtimes/build-11.bin"), OF_12),
    ("build 13", include_bytes!("runtimes/build-13.bin"), include_str!("../runtime/published/build-13.txt")),
];
/// What builds 11 and 12 used for every state, and build 13 for every state without redirects.
const OF_12: &str = include_str!("../runtime/redirects-1.txt");
const RUNTIME: usize = 0x70_0000;

/// The redirects in a redirects.txt as a saved state has them.
fn redirects(text: &str) -> Vec<u8> {
    let mut all: Vec<Vec<u32>> = text.lines().filter(|l| !l.starts_with('#') && !l.trim().is_empty()).map(|l| l.split_whitespace().map(|w| u32::from_str_radix(w, 16).unwrap()).collect()).collect();
    all.sort();
    [vec![all.len() as u32], all.concat()].concat().iter().flat_map(|w| w.to_le_bytes()).collect()
}
fn table_in(state: &[u8], text: &str) -> std::ops::Range<usize> {
    let table = redirects(text);
    let at = state.windows(table.len()).rposition(|w| w == &table[..]).expect("the state has these redirects");
    at..at + table.len()
}
/// The state with other redirects in place of its own.
fn with_redirects(state: &[u8], own: &str, other: &str) -> Vec<u8> {
    let at = table_in(state, own);
    [&state[..at.start], &redirects(other), &state[at.end..]].concat()
}
/// As a version up to build 12 saved it: nothing after the memory and the annunciators.
fn without_redirects(state: &[u8], own: &str) -> Vec<u8> { state[..table_in(state, own).start].to_vec() }

fn empty() -> Option<Machine> {
    let mut m = Machine::new();
    m.load_firmware(&std::fs::read(std::env::var("FIRMWARE").ok()?).ok()?).ok()?;
    m.fast_idle = true;
    Some(m)
}
fn opened(state: &[u8]) -> Machine { let mut m = empty().unwrap(); m.load_state(state).unwrap(); m }
/// Each version's calculator, started on its own runtime and waiting for keys in Home (state, with its own redirects).
fn saved() -> Option<&'static Vec<Vec<u8>>> {
    static SAVED: OnceLock<Option<Vec<Vec<u8>>>> = OnceLock::new();
    SAVED.get_or_init(|| {
        empty()?;
        let all: Vec<_> = PUBLISHED.iter().map(|&(name, runtime, text)| std::thread::spawn(move || {
            let mut m = empty().unwrap();
            m.bus.ram[RUNTIME..RUNTIME + 0x1_0000].fill(0);
            m.bus.ram[RUNTIME..RUNTIME + runtime.len()].copy_from_slice(runtime);
            m.load_state(&with_redirects(&m.save_state(), include_str!("../runtime/redirects.txt"), text)).unwrap();
            m.bus.ram[RUNTIME..RUNTIME + runtime.len()].copy_from_slice(runtime);      // as it was: loading mends it
            m.press(4, 1600); m.press(4, 1800);
            m.run_to_tick(2200);
            assert!(m.sound() && m.bus.faults == 0, "{name} starts on its own runtime");
            m.save_state()
        })).collect();
        Some(all.into_iter().map(|t| t.join().unwrap()).collect())
    }).as_ref()
}
/// The pictures after each of a few keys, all taken and without a memory fault.
fn keys(m: &mut Machine, what: &str) -> Vec<u64> {
    let faults = m.bus.faults;
    let pictures: Vec<u64> = [32u8, 45, 33, 50, 5, 6, 11, 32].iter().map(|&key| {
        let t = m.ticks();
        m.press(key, t + 1);
        m.run_to_tick(t + 60);
        assert!(m.sound() && !m.busy() && m.bus.keyq.is_empty() && m.bus.faults == faults, "{what}: key {key}");
        m.frame_hash().unwrap()
    }).collect();
    assert!(pictures.windows(2).filter(|w| w[0] != w[1]).count() >= 4, "{what}: the keys show");
    pictures
}
/// What builds 12 and 13 did with a state: they ran its runtime with the redirects of builds 11 and 12. Loading would put
/// that right here, so the runtime has a changed byte in its start-up code, which does not run again, and gets it back.
fn in_test_12(state: &[u8], own: &str, then: impl Fn(&mut Machine)) -> (Machine, Vec<u8>) {
    let mut m = opened(state);
    let mut m = { m.bus.ram[RUNTIME] ^= 1; opened(&with_redirects(&m.save_state(), own, OF_12)) };
    then(&mut m);
    m.bus.ram[RUNTIME] ^= 1;
    let state = m.save_state();
    (m, state)
}

#[test]
fn a_calculator_of_every_version_opens_and_takes_keys() {
    let Some(saved) = saved() else { eprintln!("FIRMWARE not set: skipped"); return; };
    for ((name, _, text), state) in PUBLISHED.iter().zip(saved) {
        let expected = keys(&mut opened(state), name);
        assert_eq!(keys(&mut opened(&without_redirects(state, text)), &format!("{name}, no redirects")), expected, "{name}");
        for (other, _, wrong) in PUBLISHED {
            assert_eq!(keys(&mut opened(&with_redirects(state, text, wrong)), &format!("{name} with the redirects of {other}")), expected, "{name} with {other}");
        }
        // and what it saves then has its own
        table_in(&opened(&with_redirects(state, text, OF_12)).save_state(), text);
    }
}

#[test]
fn a_calculator_of_test_5_that_was_open_in_tests_12_and_13_takes_keys() {
    let Some(saved) = saved() else { return; };
    let (state, own) = (&saved[3], PUBLISHED[3].2);
    let (_, in_13) = in_test_12(state, own, |m| { let t = m.ticks(); m.run_to_tick(t + 100); assert!(m.sound(), "no key was pressed yet"); });
    let expected = keys(&mut opened(&in_13), "open in build 13 without a key");
    table_in(&in_13, OF_12);
    assert_eq!(keys(&mut opened(&without_redirects(&in_13, OF_12)), "open in build 12 without a key"), expected);
}

#[test]
fn a_calculator_that_went_on_with_the_wrong_redirects_is_not_worth_saving() {
    let Some(saved) = saved() else { return; };
    let all: Vec<_> = (0..5).map(|i| std::thread::spawn(move || {
        let (name, _, own) = PUBLISHED[i];
        let (_, frozen) = in_test_12(&saved[i], own, |m| {
            m.tick_insns /= 10;                       // it runs wild all the time: less of that to a tick
            for key in [5u8, 6] { let t = m.ticks(); m.press(key, t + 1); m.run_to_tick(t + 5); assert!(!m.sound(), "{name}: 50 ms after a key"); m.run_to_tick(t + 60); assert!(!m.sound(), "{name}"); }
            for _ in 0..30 { let t = m.ticks(); m.run_to_tick(t + 10); assert!(!m.sound(), "{name}: at tick {}", m.ticks()); }
            assert!(m.busy(), "{name}: the page offers the reset");
        });
        // It comes back as it is, and still is not saved: not at once and not later, with a key or without.
        let mut m = opened(&frozen);
        m.tick_insns /= 10;
        assert!(!m.sound(), "{name}: before it has run");
        for n in 0..60 {
            let t = m.ticks();
            if n == 20 { m.press(32, t + 1); }
            m.run_to_tick(t + 5);
            assert!(!m.sound(), "{name}: opened again, {} ticks later", 5 * (n + 1));
        }
    })).collect();
    for t in all { t.join().unwrap(); }
}

#[test]
fn a_calculator_at_work_is_worth_saving_and_a_lost_one_is_not() {
    let Some(saved) = saved() else { return; };
    let mut m = opened(&saved[6]);
    assert!(!m.sound(), "nothing has run yet");
    let t = m.ticks(); m.run_to_tick(t + 3);
    assert!(m.sound());
    // the processor in empty memory with its interrupts off, as the hang in the thread switch left it
    let mut lost = opened(&m.save_state());
    lost.run_to_tick(t + 6);
    lost.cpu.set_cpsr(0xD3); lost.cpu.pc = 0x100; lost.cpu.r[13] = 0; lost.cpu.r[14] = 0;
    lost.run_to_tick(t + 12);
    assert!(!lost.sound());
    lost.run_to_tick(t + 300);
    assert!(!lost.sound() && lost.busy());
    lost.press(32, t + 301); lost.run_to_tick(t + 310);
    assert!(!lost.warm_reset() || lost.ticks() < t + 6, "the state to go back to is not one of the lost calculator");
}
