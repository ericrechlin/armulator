// Needs the firmware image: CORE35S_ROM=/path/to/rom.bin cargo test --release (skipped when not set).
use core35s::Machine;

fn machine() -> Option<Machine> {
    let p = std::env::var("CORE35S_ROM").ok()?;
    Some(Machine::new(std::fs::read(p).ok()?))
}
fn run(m: &mut Machine, cycles: u64) { let t = m.bus.cycles + cycles; while m.bus.cycles < t { m.step(); } }
fn tap(m: &mut Machine, c: usize, r: usize) { m.set_key(c, r, true); run(m, 1_500_000); m.set_key(c, r, false); run(m, 3_000_000); }

#[test]
fn boots_to_zero_display() {
    let Some(mut m) = machine() else { return };
    run(&mut m, 200_000_000);
    assert_eq!(m.text(0), "00000");
    assert_eq!(m.text(1), "00000");
}

#[test]
fn three_enter_four_plus_is_seven() {
    let Some(mut m) = machine() else { return };
    run(&mut m, 200_000_000);
    for (c, r) in [(9, 1), (5, 4), (8, 3), (10, 2)] { tap(&mut m, c, r); }
    run(&mut m, 10_000_000);
    assert_eq!(m.text(1).replace(' ', ""), "70000");
}
