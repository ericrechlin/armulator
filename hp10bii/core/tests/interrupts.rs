// SPDX-License-Identifier: GPL-2.0-or-later
//! Small Thumb programs for interrupt entry, return and sleep on the 10bII+.
use core10b::Machine;

const MSP: u32 = 0x2000_8000;
fn word(rom: &mut [u8], offset: usize, value: u32) {
    rom[offset..offset + 4].copy_from_slice(&value.to_le_bytes());
}
fn code(rom: &mut [u8], offset: usize, instructions: &[u16]) {
    for (bytes, op) in rom[offset..].chunks_exact_mut(2).zip(instructions) {
        bytes.copy_from_slice(&op.to_le_bytes());
    }
}
fn app() -> Vec<u8> {
    let mut rom = vec![0; 1024];
    word(&mut rom, 0, MSP);
    word(&mut rom, 4, 0x4101);  // reset
    word(&mut rom, 8, 0x4301);  // NMI
    word(&mut rom, 44, 0x4201); // SVC
    word(&mut rom, 60, 0x4301); // SysTick
    code(&mut rom, 0x100, &[0xdf00, 0xe7fe]); // SVC, loop
    code(&mut rom, 0x300, &[0x4770]);         // BX LR
    rom
}
fn start(rom: &[u8]) -> Machine {
    let mut m = Machine::new();
    m.load_rom(rom).unwrap();
    m
}

#[test]
fn nested_interrupt_returns_to_the_right_stack() {
    let mut rom = app();
    // PUSH {r4,lr}, set NMIPENDSET in ICSR, POP {r4,pc}.
    code(&mut rom, 0x200, &[0xb510, 0x4802, 0x4902, 0x6001, 0xbd10]);
    word(&mut rom, 0x20c, 0xe000_ed04);
    word(&mut rom, 0x210, 0x8000_0000);
    for process in [false, true] {
        let mut m = start(&rom);
        if process {
            m.cpu.control = 2;
            m.cpu.r[13] = MSP - 0x100;
        }
        let sp = m.cpu.r[13];
        for _ in 0..8 { m.run(1); }
        assert_eq!((m.cpu.ipsr, m.cpu.pc), (11, 0x4208));
        m.run(1);
        assert_eq!((m.cpu.ipsr, m.cpu.pc, m.cpu.r[13]), (0, 0x4102, sp));
        assert_eq!(m.cpu.msp, MSP);
    }
}

#[test]
fn systick_wakes_a_sleeping_processor() {
    let mut rom = app();
    // Set the reload and control registers, WFI, MOVS r2,#42, loop.
    code(&mut rom, 0x100, &[0x4803, 0x213f, 0x6041, 0x2107, 0x6001, 0xbf30, 0x222a, 0xe7fe]);
    word(&mut rom, 0x110, 0xe000_e010);
    let mut m = start(&rom);
    m.run(100);
    assert_eq!(m.cpu.r[2], 42);
    assert!(!m.cpu.sleeping);
}

#[test]
fn pending_systick_wakes_even_when_the_counter_stops() {
    let mut m = start(&app());
    m.cpu.sleeping = true;
    m.cpu.st32(&mut m.bus, 0xe000_ed04, 1 << 26);
    m.run(1);
    assert_eq!(m.cpu.ipsr, 15);
    assert!(!m.cpu.sleeping);
}

#[test]
fn exception_return_advances_both_clocks() {
    let mut rom = app();
    code(&mut rom, 0x200, &[0x4770]); // BX LR
    let mut m = start(&rom);
    m.cpu.st32(&mut m.bus, 0xe000_e014, 63);
    m.cpu.st32(&mut m.bus, 0xe000_e010, 5);
    m.run(16);
    assert_eq!(m.cpu.pc, 0x4102);
    assert_eq!(m.cpu.cycles, 26);
    assert_eq!(m.bus.cycles, m.cpu.cycles);
    assert_eq!(m.cpu.ld32(&mut m.bus, 0xe000_e018), 64 - 26);
}
