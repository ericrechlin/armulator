//! The test menu: with the calculator switched off, hold PMT, press and release ON, then release PMT.  Set FIRMWARE30B
//! to the path of the 128 KB image; without it the tests are skipped.
use core30b::keys::key;
use core30b::Machine;

fn switched_off() -> Option<Machine> {
    let path = std::env::var("FIRMWARE30B").ok()?;
    let mut m = Machine::new();
    m.load_rom(&std::fs::read(path).ok()?).ok()?;
    m.set_on(true);
    m.run_ms(800);
    m.set_on(false);
    m.run_ms(1500);
    // shift, then ON/C switches it off
    m.set_key(key::SHIFT.0, key::SHIFT.1, true);
    m.run_ms(300);
    m.set_key(key::CLEAR.0, key::CLEAR.1, true);
    m.set_on(true);
    m.run_ms(300);
    m.set_on(false);
    m.set_key(key::CLEAR.0, key::CLEAR.1, false);
    m.set_key(key::SHIFT.0, key::SHIFT.1, false);
    m.run_ms(2000);
    assert!(m.bus.off);
    Some(m)
}

#[test]
fn a_key_held_while_the_calculator_is_off_does_not_wake_it() {
    let Some(mut m) = switched_off() else { eprintln!("FIRMWARE30B not set: skipped"); return; };
    m.set_key(key::PMT.0, key::PMT.1, true);
    m.run_ms(500);
    assert!(m.bus.off, "only ON wakes the calculator (the firmware arms no other wake-up input)");
    m.set_key(key::PMT.0, key::PMT.1, false);
}

#[test]
fn pmt_held_then_on_pressed_and_released_opens_the_test_menu() {
    let Some(mut m) = switched_off() else { eprintln!("FIRMWARE30B not set: skipped"); return; };
    m.set_key(key::PMT.0, key::PMT.1, true);
    m.run_ms(300);
    m.set_on(true);
    m.run_ms(300);
    m.set_on(false);
    m.run_ms(300);
    m.set_key(key::PMT.0, key::PMT.1, false);
    m.run_ms(3000);
    // the firmware's memory check passes (its error 0x26, "Insufficient Memory", would be in the display state byte)
    assert_eq!(m.bus.backup[0x8e], 0, "the display state shows no error");
    assert_eq!(m.bus.backup[0x8f], 4, "the display state is the test menu's");
    let d = m.display();
    assert!(d.number().is_empty(), "no number: the menu text is on the dot-matrix line");
    assert!(d.dots.iter().any(|row| row.iter().any(|&b| b)), "the menu text is showing");
}

#[test]
fn the_firmwares_memory_test_reads_the_mirror_of_the_sram() {
    // The memory test walks 6 KB from 0x2FF000 up to the end of the backup RAM; the SRAM answers through its whole
    // 1 MB window, so the part below the backup RAM is a copy of the real RAM.
    use armcpu::cpu::Bus as _;
    let Some(mut m) = switched_off() else { return; };
    m.bus.write32(0x0020_0100, 0xA5A5_1234);
    assert_eq!(m.bus.read32(0x002F_F100), 0xA5A5_1234);
    m.bus.write32(0x002F_F104, 0x5A5A_4321);
    assert_eq!(m.bus.read32(0x0020_0104), 0x5A5A_4321);
}
