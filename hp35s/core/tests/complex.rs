// SPDX-License-Identifier: GPL-2.0-or-later
//! Complex numbers in the report of stack, LAST x and variables, rectangular and polar, with the user's own firmware
//! image (CORE35S_ROM; they fail without it).
#[path = "../../../lite/tests/firmware.rs"]
mod firmware;
use core35s::memory::{report, Angle, Value};
use core35s::Machine;

const SEC: u64 = core35s::CPU_HZ;

fn key(n: &str) -> (usize, usize) {
    match n { "1"=>(9,4),"2"=>(9,3),"3"=>(9,1),"4"=>(8,3),"5"=>(7,1),"6"=>(8,1),"7"=>(7,3),"8"=>(6,1),"9"=>(6,2),"0"=>(10,4),"."=>(10,3),
        "enter"=>(5,4),"chs"=>(6,3),"C"=>(0,0),"Y"=>(7,4),"B"=>(8,4),"mode"=>(2,1),"+"=>(10,2),"rs"=>(2,4),"gto"=>(1,4),"rcl"=>(3,4),
        "inv"=>(3,2),"i"=>(3,1),"left"=>(0,3),"right"=>(0,2),"down"=>(0,1), _ => panic!("{n}") }
}
fn tap(m: &mut Machine, k: &str) { let k = key(k); m.set_key(k.0, k.1, true); m.run(SEC / 4); m.set_key(k.0, k.1, false); m.run(SEC / 2); }
fn keys(m: &mut Machine, ks: &str) { for k in ks.split(' ') { tap(m, k); } m.run(SEC); }
fn machine() -> Machine {
    let mut m = Machine::new(firmware::taken("CORE35S_ROM", core35s::rom_from_image(&firmware::image("CORE35S_ROM"))));
    m.run(7 * SEC); tap(&mut m, "C"); m.run(3 * SEC);
    m
}
fn get(r: &str, section: &str, name: &str) -> String {
    r.lines().filter_map(|l| { let f: Vec<&str> = l.split('\t').collect(); (f.len() == 3 && f[0] == section && f[1] == name).then(|| f[2].to_string()) }).next().unwrap_or_default()
}
/// DISPLAY (yellow, left arrow), the fourth page of its menu: the left item is rectangular, the right one polar.
const POLAR: &str = "Y left down down down down right enter";
const RECT: &str = "Y left down down down down left enter";

#[test]
fn a_complex_number_is_read_back_from_the_stack_and_a_variable() {
    let mut m = machine();
    keys(&mut m, "3 i 4 enter B rcl rs 7 chs i 2 . 5 chs enter B rcl gto");
    let r = report(&m);
    assert_eq!(get(&r, "stack", "X"), "-7-2.5i");
    assert_eq!(get(&r, "stack", "Y"), "-7-2.5i");
    assert_eq!(get(&r, "stack", "Z"), "3+4i");
    assert_eq!(get(&r, "register", "A"), "3+4i");
    assert_eq!(get(&r, "register", "B"), "-7-2.5i");
    assert_eq!(get(&r, "register", "C"), "0");
    assert_eq!(get(&r, "state", "Complex"), "Rectangular");
}

#[test]
fn a_real_number_after_a_complex_one_is_real_again() {
    let mut m = machine();
    keys(&mut m, "3 i 4 enter 5 enter 6 enter");
    let r = report(&m);
    assert_eq!((get(&r, "stack", "X").as_str(), get(&r, "stack", "Y").as_str(), get(&r, "stack", "Z").as_str(), get(&r, "stack", "T").as_str()), ("6", "6", "5", "3+4i"));
}

#[test]
fn last_x_holds_a_complex_number() {
    let mut m = machine();
    keys(&mut m, "3 i 4 enter inv");
    let r = report(&m);
    assert_eq!(get(&r, "stack", "Last x"), "3+4i");
    assert_eq!(get(&r, "stack", "X"), "0.12-0.16i");
}

#[test]
fn last_x_keeps_the_sign_of_both_parts() {
    for (typed, want) in [("3 chs i 4 chs enter inv", "-3-4i"), ("3 i 4 chs enter inv", "3-4i"), ("3 chs i 4 enter inv", "-3+4i"), ("3 enter 4 enter inv", "4")] {
        let mut m = machine();
        keys(&mut m, typed);
        assert_eq!(get(&report(&m), "stack", "Last x"), want, "{typed}");
    }
}

#[test]
fn polar_is_what_the_calculator_is_set_to() {
    let mut m = machine();
    keys(&mut m, "3 i 4 enter B rcl rs");
    keys(&mut m, POLAR);
    let r = report(&m);
    assert_eq!(get(&r, "state", "Complex"), "Polar");
    assert_eq!(get(&r, "stack", "X"), "5∠53.1301023542");
    assert_eq!(get(&r, "register", "A"), "5∠53.1301023542");
    keys(&mut m, RECT);
    let r = report(&m);
    assert_eq!(get(&r, "state", "Complex"), "Rectangular");
    assert_eq!(get(&r, "stack", "X"), "3+4i");
}

#[test]
fn a_polar_number_typed_in_is_kept_as_it_is_shown() {
    let mut m = machine();
    keys(&mut m, "5 B i 4 enter");
    let r = report(&m);
    assert_eq!(get(&r, "stack", "X"), "4.9878202513+0.348782368721i");
}

#[test]
fn how_complex_values_are_written() {
    let c = |re: &str, im: &str| Value::Complex(re.into(), im.into());
    assert_eq!(c("3", "4").show(false, Angle::Degrees), "3+4i");
    assert_eq!(c("-3", "-4.5").show(false, Angle::Degrees), "-3-4.5i");
    assert_eq!(c("3", "4").show(true, Angle::Degrees), "5∠53.1301023542");
    assert_eq!(c("3", "4").show(true, Angle::Radians), "5∠0.927295218002");
    assert_eq!(c("3", "4").show(true, Angle::Grads), "5∠59.0334470602");
    assert_eq!(c("0", "0").show(true, Angle::Degrees), "0∠0");
    assert_eq!(c("-1", "0").show(true, Angle::Degrees), "1∠180");
    assert_eq!(Value::Real("7".into()).show(true, Angle::Degrees), "7");
}

#[test]
fn polar_keeps_the_decimal_range_of_the_calculator() {
    let polar = |x: &str, y: &str| Value::Complex(x.into(), y.into()).show(true, Angle::Degrees);
    assert_eq!(polar("3e+350", "4e+350"), "5e+350∠53.1301023542");
    assert_eq!(polar("3e-350", "4e-350"), "5e-350∠53.1301023542");
    assert_eq!(polar("0", "-4e-499"), "4e-499∠-90");
    assert_eq!(polar("-3e+490", "4e+489"), "3.02654919008e+490∠172.405356631");
    assert_eq!(polar("3e+490", "-4e-490"), "3e+490∠-7.63943726841e-979");
}
