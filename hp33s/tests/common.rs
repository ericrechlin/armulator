// SPDX-License-Identifier: GPL-2.0-or-later
// What the 33s's tests share. They need the firmware image: CORE33S_ROM=/path/to/rom.bin (they fail when it is not set).
// Keys are named; see data/keys-33s.tsv.
#![allow(dead_code)]
#[path = "../../lite/tests/firmware.rs"]
mod firmware;
use core35s::Machine;

pub const SEC: u64 = core35s::CPU_HZ;

pub fn key(name: &str) -> (usize, usize) {
    let table = include_str!("../data/keys-33s.tsv");
    let line = table.lines().find(|l| l.split('\t').next() == Some(name)).unwrap_or_else(|| panic!("no key {name}"));
    let mut fields = line.split('\t').skip(1).map(|f| f.parse().unwrap());
    (fields.next().unwrap(), fields.next().unwrap())
}
pub fn machine() -> Machine {
    let mut m = Machine::new(firmware::taken("CORE33S_ROM", core35s::rom_from_image(&firmware::image("CORE33S_ROM"))));
    m.run(3 * SEC);
    m
}
pub fn hold(m: &mut Machine, name: &str, down: bool) {
    let (c, r) = key(name);
    if name == "C" { m.set_on(down) } else { m.set_key(c, r, down) }
}
pub fn tap(m: &mut Machine, name: &str) { hold(m, name, true); m.run(SEC / 10); hold(m, name, false); m.run(SEC * 6 / 10); }
/// Taps the keys named in a string, separated by spaces.
pub fn press(m: &mut Machine, keys: &str) { for k in keys.split_whitespace() { tap(m, k); } }
/// The calculator in RPN mode (it starts in ALG).
pub fn rpn() -> Machine { let mut m = machine(); press(&mut m, "L XRT"); m }
pub fn lines(m: &Machine) -> (String, String) { (m.text(0), m.text(1)) }
