// SPDX-License-Identifier: GPL-2.0-or-later
//! Saving and restoring the calculator, with the user's own firmware image (FIRMWARE10B).
use core10b::keys::key;
use core10b::Machine;

fn rom() -> Option<Vec<u8>> { std::fs::read(std::env::var("FIRMWARE10B").ok()?).ok() }
fn tap(m: &mut Machine, k: (usize, usize)) { m.set_key(k.0, k.1, true); m.run_ms(120); m.set_key(k.0, k.1, false); m.run_ms(180); }
fn number(m: &mut Machine, digits: &str) { for c in digits.chars() { tap(m, key::DIGITS[c as usize - '0' as usize]); } }
fn machine(rom: &[u8]) -> Machine { let mut m = Machine::new(); m.load_rom(rom).unwrap(); m.run_ms(2500); m }

#[test]
fn a_restored_calculator_goes_on_where_the_saved_one_was() {
    let Some(rom) = rom() else { eprintln!("FIRMWARE10B not set: skipped"); return; };
    let mut a = machine(&rom);
    number(&mut a, "12"); tap(&mut a, key::ORANGE); tap(&mut a, key::RCL); number(&mut a, "4");
    number(&mut a, "360"); tap(&mut a, key::N);
    number(&mut a, "6"); tap(&mut a, key::I_YR);
    number(&mut a, "100000"); tap(&mut a, key::PV);
    let state = a.save();
    // a new machine from the same image, started and restored: the same display, the same report, and it carries on
    let mut b = Machine::new();
    b.load_rom(&rom).unwrap();
    assert!(b.load(&state));
    assert_eq!(b.text(), a.text());
    assert_eq!(core10b::memory::report(&b), core10b::memory::report(&a));
    for m in [&mut a, &mut b] { tap(m, key::PMT); }
    assert_eq!(a.text(), "-599.55");
    assert_eq!(b.text(), a.text());
    assert_eq!(a.save(), b.save());
}

#[test]
fn an_off_calculator_stays_off_and_wakes_after_a_restore() {
    let Some(rom) = rom() else { eprintln!("FIRMWARE10B not set: skipped"); return; };
    let mut a = machine(&rom);
    number(&mut a, "42");
    tap(&mut a, key::ORANGE); tap(&mut a, key::ON);
    a.run_ms(500);
    assert_eq!(a.text(), "");
    let mut b = Machine::new();
    b.load_rom(&rom).unwrap();
    assert!(b.load(&a.save()));
    b.run_ms(1000);
    assert_eq!(b.text(), "");
    b.set_on(true); b.run_ms(150); b.set_on(false); b.run_ms(500);
    assert_eq!(b.text(), "42");
}

#[test]
fn a_snapshot_of_something_else_is_refused() {
    let Some(rom) = rom() else { eprintln!("FIRMWARE10B not set: skipped"); return; };
    let a = machine(&rom);
    let state = a.save();
    let mut b = Machine::new();
    b.load_rom(&rom).unwrap();
    assert!(!b.load(b"nonsense"));
    assert!(!b.load(&state[..state.len() - 1]));
    let mut longer = state.clone(); longer.push(0);
    assert!(!b.load(&longer));
    let mut other = rom.clone(); other[2000] ^= 1;
    let mut c = Machine::new();
    c.load_rom(&other).unwrap();
    assert!(!c.load(&state));
    // a refused load leaves the machine as it was
    assert!(b.load(&state));
}

/// The page came with firmware EDED before A7A7. What a calculator with it kept goes on in A7A7, except when it was
/// stopped in the few instructions that are other ones now, or was to come back to them.
#[test]
fn a_calculator_saved_with_the_earlier_firmware_goes_on() {
    let Some(rom) = rom() else { eprintln!("FIRMWARE10B not set: skipped"); return; };
    let mut a = machine(&rom);
    number(&mut a, "123"); tap(&mut a, key::PLUS);
    let mut state = a.save();
    state[4..12].copy_from_slice(&EDED.to_le_bytes());
    let fresh = || { let mut b = Machine::new(); b.load_rom(&rom).unwrap(); b };
    let mut b = fresh();
    assert!(b.load(&state));
    number(&mut b, "45"); tap(&mut b, key::EQUALS);
    assert_eq!(b.text(), "168.00");
    // the registers follow the checksum: r13 is the stack's end, r15 the place in the program
    let word = |s: &[u8], r: usize| u32::from_le_bytes(s[12 + 4 * r..16 + 4 * r].try_into().unwrap());
    let stack = ram_at(&a, &state) + (word(&state, 13) - 0x2000_0000) as usize;
    for (at, value, fits) in [(12 + 4 * 15, 0x517a, true), (12 + 4 * 15, 0x517c, false), (12 + 4 * 15, 0x5184, false),
                              (stack, 0x5180, false), (stack, 0x5181, false), (stack - 4, 0x5180, true)] {
        let mut s = state.clone();
        s[at..at + 4].copy_from_slice(&u32::to_le_bytes(value));
        assert_eq!(fresh().load(&s), fits, "{value:#x} at {at}");
    }
    // only to A7A7
    let mut other = rom.clone(); other[2000] ^= 1;
    let mut c = Machine::new();
    c.load_rom(&other).unwrap();
    assert!(!c.load(&state));
}
const EDED: u64 = 0x8ac2_452f_761c_f607;
/// Where the snapshot has its copy of the RAM.
fn ram_at(m: &Machine, state: &[u8]) -> usize { state.windows(m.bus.ram.len()).position(|w| w == &m.bus.ram[..]).unwrap() }

/// The timer's fraction of a period is a floating-point number in the snapshot: the eight bytes before the converter's
/// sixteen at the end. One that is infinite, not a number or negative is refused; a huge one would have the timer count
/// periods for hours, so it is cut down to a fraction again and the calculator goes on.
#[test]
fn a_snapshot_with_an_impossible_timer_fraction_does_not_stall_the_calculator() {
    let Some(rom) = rom() else { eprintln!("FIRMWARE10B not set: skipped"); return; };
    let mut a = machine(&rom);
    number(&mut a, "42");
    let state = a.save();
    let at = state.len() - 16 - 8;
    let with = |fraction: f64| { let mut s = state.clone(); s[at..at + 8].copy_from_slice(&fraction.to_bits().to_le_bytes()); s };
    let mut b = Machine::new();
    b.load_rom(&rom).unwrap();
    for fraction in [f64::INFINITY, f64::NAN, -1.0] { assert!(!b.load(&with(fraction)), "{fraction}"); }
    let huge = with(1e300);
    let (done, wait) = std::sync::mpsc::channel();
    std::thread::spawn(move || {
        assert!(b.load(&huge));
        b.run_ms(500);
        number(&mut b, "7");
        done.send(b.text()).ok();
    });
    let shown = wait.recv_timeout(std::time::Duration::from_secs(20)).expect("the calculator runs on");
    a.run_ms(500);
    number(&mut a, "7");
    assert!(a.text().starts_with("427"), "{}", a.text());
    assert_eq!(shown, a.text());
}
