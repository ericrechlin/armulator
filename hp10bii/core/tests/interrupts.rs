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
