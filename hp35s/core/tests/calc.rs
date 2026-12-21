// Needs the firmware image: CORE35S_ROM=/path/to/rom.bin cargo test --release (skipped when not set).
use core35s::Machine;

fn machine() -> Option<Machine> {
    let p = std::env::var("CORE35S_ROM").ok()?;
    Some(Machine::new(core35s::rom_from_image(&std::fs::read(p).ok()?).ok()?))
}
/// Power on as the page does: the firmware shows MEMORY CLEAR and, if no key comes, switches itself off after a
/// while (60 ticks); C then shows the calculator.
fn power_on(m: &mut Machine) { run(m, 20_000_000); tap(m, 0, 0); run(m, 10_000_000); }
fn run(m: &mut Machine, cycles: u64) { let t = m.bus.cycles + cycles; while m.bus.cycles < t { m.step(); } }
fn tap(m: &mut Machine, c: usize, r: usize) { m.set_key(c, r, true); run(m, 1_500_000); m.set_key(c, r, false); run(m, 3_000_000); }

#[test]
fn boots_to_zero_display() {
    let Some(mut m) = machine() else { return };
    run(&mut m, 20_000_000);
    assert_eq!(m.text(1), "MEMORY CLEAR");
    tap(&mut m, 0, 0); run(&mut m, 10_000_000);
    assert_eq!(m.text(0), "00000");
    assert_eq!(m.text(1), "00000");
}

#[test]
fn three_enter_four_plus_is_seven() {
    let Some(mut m) = machine() else { return };
    power_on(&mut m);
    for (c, r) in [(9, 1), (5, 4), (8, 3), (10, 2)] { tap(&mut m, c, r); }
    run(&mut m, 10_000_000);
    assert_eq!(m.text(1).replace(' ', ""), "70000");
}

fn booted() -> Option<Machine> { let mut m = machine()?; power_on(&mut m); Some(m) }

#[test]
fn switches_itself_off_when_left_at_memory_clear() {
    let Some(mut m) = machine() else { return };
    run(&mut m, 200_000_000);
    assert!(m.off());
}

#[test]
fn off_blanks_and_c_wakes_with_the_entry_kept() {
    let Some(mut m) = booted() else { return };
    for (c, r) in [(9, 4), (9, 3)] { tap(&mut m, c, r); }
    assert_eq!(m.text(1), "12_");
    tap(&mut m, 7, 4); tap(&mut m, 0, 0); // yellow, C = OFF
    assert!(m.off());
    assert_eq!((m.text(0), m.text(1)), (String::new(), String::new()));
    assert!(m.annunciators().is_empty());
    tap(&mut m, 0, 0); // C wakes
    assert!(!m.off());
    assert!(m.text(1).starts_with("12"));
}

#[test]
fn cursor_blinks_every_half_second() {
    let Some(mut m) = booted() else { return };
    tap(&mut m, 9, 4);
    // the cursor stays solid for a while after a key (about 14 s here; HP's emulator under a second, still to be explained)
    let mut changes = vec![];
    let mut last = m.text(1);
    let t0 = m.bus.cycles;
    while m.bus.cycles < t0 + 25 * core35s::CPU_HZ {
        run(&mut m, 20_000);
        let s = m.text(1);
        if s != last { changes.push(m.bus.cycles); last = s; }
    }
    assert!(changes.len() >= 2, "{changes:?}"); // it then switches itself off (see the MEMORY CLEAR test)
    for w in changes.windows(2) {
        let d = (w[1] - w[0]) as f64 / core35s::CPU_HZ as f64;
        assert!((0.4..0.6).contains(&d), "{d}");
    }
}

#[test]
fn snapshot_continues_identically() {
    let Some(mut a) = booted() else { return };
    for (c, r) in [(9, 4), (5, 4), (8, 3)] { tap(&mut a, c, r); }
    let snap = a.save();
    let mut b = Machine::new(core35s::rom_from_image(&std::fs::read(std::env::var("CORE35S_ROM").unwrap()).unwrap()).unwrap());
    assert!(b.load(&snap));
    for m in [&mut a, &mut b] { tap(m, 10, 2); run(m, 10_000_000); }
    assert_eq!(a.text(1), b.text(1));
    assert_eq!(a.save(), b.save());
    assert!(!b.load(&snap[..100]));
}

#[test]
fn refuses_other_images() {
    assert_eq!(core35s::rom_from_image(&[0; 1000]), Err(core35s::RomError::Size));
    assert_eq!(core35s::rom_from_image(&vec![0; core35s::ROM_SIZE]), Err(core35s::RomError::NotThe35s));
}
