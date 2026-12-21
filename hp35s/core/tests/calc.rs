// Needs the firmware image: CORE35S_ROM=/path/to/rom.bin cargo test --release (skipped when not set).
use core35s::Machine;

/// One second of emulated time in cycles.
const SEC: u64 = core35s::CPU_HZ;

fn machine() -> Option<Machine> {
    let p = std::env::var("CORE35S_ROM").ok()?;
    Some(Machine::new(core35s::rom_from_image(&std::fs::read(p).ok()?).ok()?))
}
/// Power on as the page does: the firmware shows MEMORY CLEAR until a key comes; C then shows the calculator.
fn power_on(m: &mut Machine) { run(m, 7 * SEC); tap(m, 0, 0); run(m, 3 * SEC); }
fn run(m: &mut Machine, cycles: u64) { let t = m.bus.cycles + cycles; while m.bus.cycles < t { m.step(); } }
fn tap(m: &mut Machine, c: usize, r: usize) { m.set_key(c, r, true); run(m, SEC / 2); m.set_key(c, r, false); run(m, SEC); }

#[test]
fn boots_to_zero_display() {
    let Some(mut m) = machine() else { return };
    run(&mut m, 7 * SEC);
    assert_eq!(m.text(1), "MEMORY CLEAR");
    tap(&mut m, 0, 0); run(&mut m, 3 * SEC);
    assert_eq!(m.text(0), "0.0000");
    assert_eq!(m.text(1), "0.0000");
    assert!(m.annunciator(core35s::display::ANN_RPN));
}

#[test]
fn three_enter_four_plus_is_seven() {
    let Some(mut m) = machine() else { return };
    power_on(&mut m);
    for (c, r) in [(9, 1), (5, 4), (8, 3), (10, 2)] { tap(&mut m, c, r); }
    run(&mut m, 3 * SEC);
    assert_eq!(m.text(1), "7.0000");
    assert_eq!(m.text(0), "0.0000");
    assert!(m.annunciator(core35s::display::ANN_RPN));
    assert!(m.radix(1, 0) && !m.radix(1, 1) && m.pixel(4, 13));
}

fn booted() -> Option<Machine> { let mut m = machine()?; power_on(&mut m); Some(m) }

#[test]
fn stays_on_memory_clear_until_a_key() {
    let Some(mut m) = machine() else { return };
    run(&mut m, 140 * SEC); // two minutes and more: HP's emulator shows MEMORY CLEAR as long as nobody presses a key
    assert!(!m.off());
    assert_eq!(m.text(1), "MEMORY CLEAR");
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
    // the cursor is solid until the boot phase is over (about 23 s of emulated time after power-up)
    run(&mut m, 30 * SEC);
    let mut changes = vec![];
    let mut last = m.text(1);
    let t0 = m.bus.cycles;
    while m.bus.cycles < t0 + 10 * core35s::CPU_HZ {
        run(&mut m, 400_000);
        let s = m.text(1);
        if s != last { changes.push(m.bus.cycles); last = s; }
    }
    assert!(changes.len() >= 15, "{changes:?}");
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
    for m in [&mut a, &mut b] { tap(m, 10, 2); run(m, 3 * SEC); }
    assert_eq!(a.text(1), b.text(1));
    assert_eq!(a.save(), b.save());
    assert!(!b.load(&snap[..100]));
}

#[test]
fn refuses_other_images() {
    assert_eq!(core35s::rom_from_image(&[0; 1000]), Err(core35s::RomError::Size));
    assert_eq!(core35s::rom_from_image(&vec![0; core35s::ROM_SIZE]), Err(core35s::RomError::NotThe35s));
}

#[test]
fn the_radix_mark_follows_the_digits_it_belongs_to() {
    let Some(mut m) = booted() else { return };
    for (c, r) in [(9, 4), (9, 3), (10, 3), (9, 1), (5, 4), (9, 4)] { tap(&mut m, c, r); } // 1 2 . 3 ENTER 1
    assert_eq!(m.text(0), "12.3000");
    assert!(m.radix(0, 1) && !m.radix(0, 0) && !m.radix(1, 1));
    assert!(m.pixel(9, 6) && !m.pixel(4, 6));
}
