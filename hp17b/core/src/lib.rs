// SPDX-License-Identifier: GPL-2.0-or-later
//! HP 17bII+ peripherals. Use the SPLB31 processor, fixed and banked ROM,
//! internal RAM, interrupt registers and snapshots of the 35s.
use core35s::{cpu::Bus, Machine, Mem};

pub const HZ: u64 = 6_000_000;
const HALF_SECOND: u64 = HZ / 2;
const KEY: u64 = 410 * HZ / 32768;
const PRINT: u64 = 14 * HZ / 32768;
const WAIT: u64 = 64 * HZ / 32768;
const TIMERS: [(u8, u64); 4] = [(4, HALF_SECOND), (32, KEY), (16, PRINT), (8, WAIT)];

pub struct Calculator {
    pub base: Machine,
    pub asleep: bool,
    pub timers: [u64; 4],
    output: Vec<u8>,
}

struct Board<'a> {
    mem: &'a mut Mem,
    asleep: &'a mut bool,
    output: &'a mut Vec<u8>,
}

impl Bus for Board<'_> {
    fn read(&mut self, a: u16) -> u8 {
        let m = &mut self.mem;
        match a {
            0x4000..=0xbfff if m.ram[0] == 0x80 => m.store[a as usize - 0x4000],
            // Nine active-low strobes. Row zero is CLR, independent of selection.
            8 => {
                let select = u16::from_le_bytes([m.ram[0x3b], m.ram[0x3c]]);
                let mut rows = 0xff ^ (m.keys[0][0] as u8);
                for col in 0..9 {
                    if select & (1 << col) == 0 {
                        for r in 1..=4 {
                            if m.keys[col][r] { rows &= !(1 << r); }
                        }
                    }
                }
                rows
            }
            0x18 => (m.ram[0x18] & !1) | u8::from(wake(m)),
            _ => m.read(a),
        }
    }

    fn write(&mut self, a: u16, value: u8) {
        let m = &mut self.mem;
        // Two bytes per output event. The IR routine latches each character
        // at $107e before adding check bits and pulsing port C. A tone
        // loads timer A with the negative half-period, and uses timer B
        // for the duration (in units of 64 ticks of the 32768 Hz crystal).
        if self.output.len() < 8192 {
            if a == 0x107e && m.cur_pc == 0xd110 {
                self.output.extend_from_slice(&[0, value]);
            } else if a == 0x11 && value == 0xff && m.ram[0x0f] == 0x42 && m.ram[0x10] != 0 {
                self.output.extend_from_slice(&[m.ram[0x10].wrapping_neg(), m.ram[0x1fc]]);
            }
        }
        match a {
            0x4000..=0xbfff if m.ram[0] == 0x80 => m.store[a as usize - 0x4000] = value,
            4 if value == 7 => { *self.asleep = true; m.write(a, value); }
            _ => m.write(a, value),
        }
    }
}

fn wake(m: &Mem) -> bool {
    m.keys[0][0] || (m.ram[8] != 1 && m.keys.iter().any(|col| col[1..].contains(&true)))
}

impl Calculator {
    pub fn new(rom: Vec<u8>) -> Self {
        Self {
            base: Machine::new(rom), asleep: false,
            timers: TIMERS.map(|(_, period)| period), output: Vec::new(),
        }
    }

    // In sleep, advance to the first enabled interrupt. Pending flags
    // still accumulate for masked timers, as they do on the shared CPU.
    pub fn run(&mut self, cycles: u64) {
        let Machine { cpu, bus: m } = &mut self.base;
        let end = m.cycles + cycles;
        while m.cycles < end && cpu.fault.is_none() {
            if self.asleep && !wake(m) {
                m.cycles = end;
                for (i, (bit, _)) in TIMERS.into_iter().enumerate() {
                    if m.irq_enable & bit != 0 { m.cycles = m.cycles.min(self.timers[i]); }
                }
            } else {
                self.asleep = false;
                m.cur_pc = cpu.pc;
                let mut board = Board { mem: m, asleep: &mut self.asleep, output: &mut self.output };
                m.cycles += cpu.step(&mut board) as u64;
            }
            for (i, (bit, period)) in TIMERS.into_iter().enumerate() {
                let next = self.timers[i];
                if m.cycles >= next {
                    self.timers[i] = next + ((m.cycles - next) / period + 1) * period;
                    m.irq_flags |= bit;
                }
            }
            if m.irq_enable & m.irq_flags != 0 {
                self.asleep = false;
                if !cpu.i {
                    cpu.interrupt(m, 0xfffe, false);
                    m.cycles += 7;
                }
            }
        }
    }
}

// Face order. The keyboard selects one of nine columns on registers $3b/$3c.
// The four returns are bits 1..4 of port A. CLR is the separate ON line.
pub const KEYS: [(usize, usize); 37] = [
    (1, 4), (1, 3), (0, 1), (0, 4), (0, 3), (0, 2), // menu
    (1, 2), (2, 2), (2, 3), (2, 4), (3, 3), (3, 4), // STO to EXIT
    (1, 1), (3, 2), (4, 2), (4, 3), (4, 4), // INPUT to backspace
    (2, 1), (5, 1), (5, 2), (5, 3), (5, 4), // up 7 8 9 /
    (3, 1), (6, 1), (6, 2), (6, 3), (6, 4), // down 4 5 6 *
    (4, 1), (7, 1), (7, 2), (7, 3), (7, 4), // shift 1 2 3 -
    (0, 0), (8, 1), (8, 2), (8, 3), (8, 4), // CLR 0 . = +
];

pub const WIDTH: usize = 131;
pub const HEIGHT: usize = 16;
pub const MARKS: [(usize, u8); 7] = [
    (0x3f08, 0x80), (0x3f08, 0x40), (0x3f08, 0x20), (0x3f08, 0x10),
    (0x3ef8, 8), (0x3ef8, 4), (0x3ef8, 2),
];

impl Calculator {
    pub fn key(&mut self, code: usize, down: bool) {
        if let Some(&(c, r)) = KEYS.get(code) { self.base.set_key(c, r, down); }
    }

    // The first 66 columns are wired to COM 16..31, the next 65 to
    // COM 15..0. The segments of each half run from right to left.
    pub fn pixel(&self, x: usize, y: usize) -> bool {
        let (com, bit) = if x < 66 { (16 + y, 65 - x) } else { (15 - y, 130 - x) };
        self.base.bus.ram[0x3e00 + 16 * com + bit / 8] & (1 << (bit % 8)) != 0
    }

    // The 17bII+ leaves port $18 powered when off. Its idle loop at
    // $d311 checks the LCD enable flag instead, even during RTC wakes.
    pub fn off(&self) -> bool { self.base.bus.ram[0x104b] == 0 }

    pub fn display(&self) -> Vec<u8> {
        let mut dots = vec![0; WIDTH * HEIGHT + MARKS.len()];
        if !self.off() {
            for y in 0..HEIGHT {
                for x in 0..WIDTH {
                    dots[y * WIDTH + x] = self.pixel(x, y) as u8;
                }
            }
            for (i, (a, mask)) in MARKS.iter().enumerate() {
                dots[WIDTH * HEIGHT + i] = (self.base.bus.ram[*a] & mask != 0) as u8;
            }
        }
        dots
    }

    pub fn save(&self) -> Vec<u8> {
        let mut out = b"H17BSAV1".to_vec();
        out.push(self.asleep as u8);
        for timer in self.timers { out.extend_from_slice(&timer.to_le_bytes()); }
        out.extend_from_slice(&self.base.save());
        out
    }

    pub fn load(&mut self, s: &[u8]) -> bool {
        if s.len() < 41 || &s[..8] != b"H17BSAV1" || s[8] > 1 { return false; }
        let mut timers = [0; 4];
        for (i, chunk) in s[9..41].chunks_exact(8).enumerate() {
            timers[i] = u64::from_le_bytes(chunk.try_into().unwrap());
        }
        if !self.base.load(&s[41..]) { return false; }
        self.output.clear();
        self.asleep = s[8] == 1;
        for (i, (_, period)) in TIMERS.into_iter().enumerate() {
            self.timers[i] = timers[i].clamp(self.base.bus.cycles + 1, self.base.bus.cycles + period);
        }
        true
    }
}

#[cfg(target_arch = "wasm32")]
mod ffi;

#[cfg(test)]
mod tests {
    use super::*;

    fn machine() -> Calculator {
        // An empty image with a self-loop at reset. No calculator firmware.
        let mut rom = vec![0; core35s::ROM_SIZE];
        rom[..3].copy_from_slice(&[0x4c, 0, 0xc0]);
        rom[0x3ffd] = 0xc0;
        Calculator::new(rom)
    }

    #[test]
    fn external_memory_and_key_lines() {
        let mut m = machine();
        let mut board = Board { mem: &mut m.base.bus, asleep: &mut m.asleep, output: &mut m.output };
        board.write(0, 0x80);
        board.write(0x4000, 9);
        board.write(0xbfff, 7);
        board.write(0, 0);
        assert_eq!(board.read(0x4000), 0x4c);
        board.write(0, 0x80);
        assert_eq!((board.read(0x4000), board.read(0xbfff)), (9, 7));
        for (code, &(col, row)) in KEYS.iter().enumerate() {
            assert!(!KEYS[..code].contains(&(col, row)));
            board.mem.keys[col][row] = true;
            for c in 0..9 {
                let [lo, hi] = (!(1u16 << c)).to_le_bytes();
                board.write(0x3b, lo);
                board.write(0x3c, hi);
                let pressed = if col == c || row == 0 { 1 << row } else { 0 };
                assert_eq!(!board.read(8), pressed, "key {code} column {c}");
            }
            board.mem.keys[col][row] = false;
        }
    }

    #[test]
    fn glass_and_snapshot() {
        let mut m = machine();
        m.base.bus.ram[0x104b] = 1;
        m.base.bus.ram[0x3f08] = 2 | 64;
        m.base.bus.ram[0x3f00] = 1;
        m.base.bus.ram[0x3ef8] = 1;
        m.base.bus.ram[0x3e00] = 1;
        let d = m.display();
        assert_eq!(d.iter().sum::<u8>(), 5);
        for i in [0, 65, 66, 16 * WIDTH - 1, 16 * WIDTH + 1] { assert_eq!(d[i], 1); }
        m.run(HZ / 10);
        let state = m.save();
        m.run(HZ / 7);
        let later = m.save();
        assert!(m.load(&state));
        m.run(HZ / 7);
        assert_eq!(m.save(), later);
        assert!(!m.load(&state[1..]));
        assert!(!m.load(&state[..state.len()-1]));
        assert_eq!(m.save(), later);
    }

    #[test]
    fn sleeping_processor_wakes_on_the_enabled_line() {
        let mut m = machine();
        m.base.bus.ram[8] = 1;
        m.asleep = true;
        m.key(18, true);
        m.run(HZ / 8);
        assert!(m.asleep);
        m.key(32, true);
        m.run(1);
        assert!(!m.asleep);

        let mut m = machine();
        m.asleep = true;
        m.base.bus.irq_enable = 4;
        m.run(HALF_SECOND - 1);
        assert!(m.asleep);
        assert_eq!(m.base.bus.irq_flags & 4, 0);
        m.run(1);
        assert!(!m.asleep);
        assert_eq!(m.base.bus.irq_flags & 4, 4);
    }

    #[test]
    fn print_byte_and_beep_are_separate() {
        let mut m = machine();
        let mut b = Board { mem: &mut m.base.bus, asleep: &mut m.asleep, output: &mut m.output };
        b.write(0x107e, 0);
        b.mem.cur_pc = 0xd110;
        b.write(0x107e, b'4');
        b.write(0x10, 0xf2);
        b.write(0x11, 0xff);
        b.write(0x0f, 0x42);
        b.write(0x1fc, 25);
        b.write(0x10, 0xec);
        b.write(0x11, 0xff);
        assert_eq!(m.output, [0, b'4', 20, 25]);
        let state = m.save();
        assert!(m.load(&state));
        assert!(m.output.is_empty());
    }
}
