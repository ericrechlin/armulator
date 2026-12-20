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
/// A key pressed while shift is held down: the programming instructions.
fn hold(m: &mut Machine, k: (usize, usize)) {
    m.set_key(key::SHIFT.0, key::SHIFT.1, true);
    m.run_ms(900);
    m.set_key(k.0, k.1, true);
    m.run_ms(400);
    m.set_key(k.0, k.1, false);
    m.run_ms(300);
    m.set_key(key::SHIFT.0, key::SHIFT.1, false);
    m.run_ms(1500);
}
fn shifted(m: &mut Machine, k: (usize, usize)) { tap(m, key::SHIFT); tap(m, k); }
fn lines(report: &str, section: &str, name: &str) -> Vec<String> {
    report.lines().filter_map(|l| { let f: Vec<&str> = l.split('\t').collect(); (f.len() == 3 && f[0] == section && f[1] == name).then(|| f[2].to_string()) }).collect()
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

#[test]
fn outside_rpn_only_the_last_result_is_reported() {
    for (model, mode) in [(&HP30B, 0u8), (&HP30B, 1), (&HP20B, 0), (&HP20B, 1)] {
        let Some(mut m) = boot(model) else { eprintln!("{} not set: skipped", model.var); return; };
        m.bus.backup[model.mode_byte] = mode;
        type_number(&mut m, "2"); tap(&mut m, key::PLUS); type_number(&mut m, "3"); tap(&mut m, key::ENTER);
        let r = core30b::memory::report(&m);
        assert!(!r.lines().any(|l| l.starts_with("stack\t")), "no stack outside RPN\n{r}");
        assert_eq!(value(&r, "state", "Last result"), "5");
        assert_eq!(value(&r, "state", "Mode"), if mode == 0 { "Chain" } else { "Algebraic" });
    }
}

#[test]
fn hp30b_programs_are_read_step_by_step() {
    let Some(mut m) = boot(&HP30B) else { eprintln!("FIRMWARE30B not set: skipped"); return; };
    assert!(lines(&core30b::memory::report(&m), "program", "0").is_empty(), "no steps before any is entered");
    shifted(&mut m, key::CLOSE_PAREN);                       // PRGM: the program menu, program 0
    tap(&mut m, key::INPUT);                                 // edit it
    type_number(&mut m, "12"); tap(&mut m, key::PLUS); type_number(&mut m, "3."); tap(&mut m, key::ENTER);
    shifted(&mut m, key::TIMES);                             // shift and the key: its shifted function (square root)
    hold(&mut m, key::RCL);                                  // the Stop instruction
    shifted(&mut m, key::CLOSE_PAREN);                       // leave the editor
    tap(&mut m, key::DOWN);                                  // program 1
    tap(&mut m, key::INPUT);
    hold(&mut m, key::CHANGE_SIGN); type_number(&mut m, "3"); // ISG 3
    type_number(&mut m, "9");
    shifted(&mut m, key::CLOSE_PAREN);
    let r = core30b::memory::report(&m);
    assert_eq!(lines(&r, "program", "0"), ["1", "2", "+", "3", ".", "=", "sqrt", "Stop"]);
    assert_eq!(lines(&r, "program", "1"), ["ISG 3", "9"]);
    assert!(lines(&r, "program", "2").is_empty());
}

#[test]
fn hp20b_has_no_programs() {
    let Some(m) = boot(&HP20B) else { eprintln!("FIRMWARE20B not set: skipped"); return; };
    assert!(!core30b::memory::report(&m).lines().any(|l| l.starts_with("program\t")));
}

#[test]
fn hp30b_instructions_with_labels_and_the_rest_read_as_the_firmware_shows_them() {
    let Some(mut m) = boot(&HP30B) else { eprintln!("FIRMWARE30B not set: skipped"); return; };
    shifted(&mut m, key::CLOSE_PAREN);
    tap(&mut m, key::INPUT);
    type_number(&mut m, "5");
    hold(&mut m, key::PERCENT); type_number(&mut m, "12");    // Lbl 12
    hold(&mut m, key::CSHFL); type_number(&mut m, "34");      // Gto 34
    hold(&mut m, key::IRR); type_number(&mut m, "07");        // Gto if true 07
    hold(&mut m, key::NPV); type_number(&mut m, "99");        // Gto if false 99
    hold(&mut m, key::DIGITS[7]); type_number(&mut m, "00");  // Call 00
    hold(&mut m, key::DIGITS[8]);                             // Return
    hold(&mut m, key::OPEN_PAREN);                            // Run/Stop
    hold(&mut m, key::CLOSE_PAREN); type_number(&mut m, "4"); // DSE 4
    hold(&mut m, key::INPUT); type_number(&mut m, "3");       // Disp 3
    for k in [key::N, key::I_YR, key::PV, key::PMT, key::FV, key::AMORT] { hold(&mut m, k); }   // the six comparisons
    hold(&mut m, key::BOND);                                  // Black-Scholes
    shifted(&mut m, key::CLOSE_PAREN);
    assert_eq!(lines(&core30b::memory::report(&m), "program", "0"), [
        "5", "Lbl 12", "Gto 34", "GT 07", "GF 99", "Call 00", "RTN", "R/S", "DSE 4", "Disp 3",
        "?=", "?\u{2260}", "?<", "?\u{2264}", "?\u{2265}", "?>", "Black S",
    ]);
}
