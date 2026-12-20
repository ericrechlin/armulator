//! The report of stack, registers and financial values, with the user's own ROM images (FIRMWARE30B, FIRMWARE20B).
use core30b::keys::key;
use core30b::Machine;

struct Model { var: &'static str, mode_byte: usize }
const HP30B: Model = Model { var: "FIRMWARE30B", mode_byte: 0x92 };
const HP20B: Model = Model { var: "FIRMWARE20B", mode_byte: 0x9a };

fn boot(model: &Model) -> Option<Machine> {
    let path = std::env::var(model.var).ok()?;
    let mut m = Machine::new();
    m.load_rom(&std::fs::read(path).ok()?).ok()?;
    m.set_on(true);
    m.run_ms(800);
    m.set_on(false);
    m.run_ms(1500);
    Some(m)
}
fn tap(m: &mut Machine, k: (usize, usize)) {
    m.set_key(k.0, k.1, true);
    m.run_ms(120);
    m.set_key(k.0, k.1, false);
    m.run_ms(1500);
}
fn type_number(m: &mut Machine, digits: &str) {
    for c in digits.chars() { tap(m, if c == '.' { key::POINT } else { key::DIGITS[c as usize - '0' as usize] }); }
}
/// The value of one line of the report.
fn value(report: &str, section: &str, name: &str) -> String {
    report.lines().filter_map(|l| { let f: Vec<&str> = l.split('\t').collect(); (f.len() == 3 && f[0] == section && f[1] == name).then(|| f[2].to_string()) })
        .next().unwrap_or_else(|| panic!("no {section} {name} in\n{report}"))
}

fn the_rpn_stack_registers_and_financial_values_are_read(model: &Model) {
    let Some(mut m) = boot(model) else { eprintln!("{} not set: skipped", model.var); return; };
    m.bus.backup[model.mode_byte] = 2;
    for n in ["11", "22", "33", "44.5"] { type_number(&mut m, n); tap(&mut m, key::ENTER); }
    type_number(&mut m, "7"); tap(&mut m, key::CHANGE_SIGN);
    tap(&mut m, key::SHIFT); tap(&mut m, key::RCL); tap(&mut m, key::DIGITS[3]);          // STO 3
    type_number(&mut m, "1234"); tap(&mut m, key::N);
    type_number(&mut m, "6.5"); tap(&mut m, key::I_YR);
    type_number(&mut m, "250"); tap(&mut m, key::PV);
    type_number(&mut m, "80"); tap(&mut m, key::PMT);
    type_number(&mut m, "5"); tap(&mut m, key::FV);
    let r = core30b::memory::report(&m);
    assert_eq!(value(&r, "stack", "X"), "5");
    assert_eq!(value(&r, "stack", "Y"), "80");
    assert_eq!(value(&r, "stack", "Z"), "250");
    assert_eq!(value(&r, "stack", "T"), "6.5");
    assert_eq!(value(&r, "register", "3"), "-7");
    assert_eq!(value(&r, "register", "0"), "0");
    for (name, want) in [("N", "1234"), ("I/YR", "6.5"), ("PV", "250"), ("PMT", "80"), ("FV", "5"), ("P/YR", "12")] {
        assert_eq!(value(&r, "financial", name), want, "{name}");
    }
    assert_eq!(value(&r, "state", "Mode"), "RPN");
    assert_eq!(value(&r, "state", "Payments"), "End");
}

fn payments_at_the_beginning_show_as_begin(model: &Model) {
    let Some(mut m) = boot(model) else { eprintln!("{} not set: skipped", model.var); return; };
    tap(&mut m, key::SHIFT); tap(&mut m, key::PV);                                        // Beg
    assert_eq!(value(&core30b::memory::report(&m), "state", "Payments"), "Begin");
    tap(&mut m, key::SHIFT); tap(&mut m, key::FV);                                        // End
    assert_eq!(value(&core30b::memory::report(&m), "state", "Payments"), "End");
}

fn before_the_first_power_up_there_is_nothing_to_read() {
    assert_eq!(core30b::memory::report(&Machine::new()), "");
}

#[test] fn hp30b_stack_registers_and_financial() { the_rpn_stack_registers_and_financial_values_are_read(&HP30B); }
#[test] fn hp20b_stack_registers_and_financial() { the_rpn_stack_registers_and_financial_values_are_read(&HP20B); }
#[test] fn hp30b_payment_timing() { payments_at_the_beginning_show_as_begin(&HP30B); }
#[test] fn hp20b_payment_timing() { payments_at_the_beginning_show_as_begin(&HP20B); }
#[test] fn nothing_before_power_up() { before_the_first_power_up_there_is_nothing_to_read(); }
