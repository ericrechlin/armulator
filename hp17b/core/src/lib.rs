// SPDX-License-Identifier: GPL-2.0-or-later
//! HP 17bII+ peripherals. Use the SPLB31 processor, fixed and banked ROM,
//! internal RAM, interrupt registers and snapshots of the 35s.
use core35s::{cpu::Bus, Machine, Mem};

pub const HZ: u64 = 6_000_000;
pub const HALF_SECOND: u64 = HZ / 2;
const KEY: u64 = 410 * HZ / 32768;
const PRINT: u64 = 14 * HZ / 32768;
const WAIT: u64 = 64 * HZ / 32768;
const TIMERS: [(u8, u64); 4] = [(4, HALF_SECOND), (32, KEY), (16, PRINT), (8, WAIT)];

pub struct Calculator {
    pub base: Machine,
    pub asleep: bool,
    pub timers: [u64; 4],
    /// Processor cycles between two interrupts of the clock: it can keep real time while the processor runs faster.
    pub tick: u64,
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
        // Only the tone routine in bank 7 sounds the beeper. The IR routine
        // also loads timer A at $d045 at the start of each printed line.
        if self.output.len() < 8192 {
            if a == 0x107e && m.cur_pc == 0xd110 {
                self.output.extend_from_slice(&[0, value]);
            } else if a == 0x11 && m.cur_pc == 0x7cc5 && m.ram[0] == 7
                && value == 0xff && m.ram[0x0f] == 0x42 && m.ram[0x10] != 0
            {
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
            timers: TIMERS.map(|(_, period)| period), tick: HALF_SECOND, output: Vec::new(),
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
                let period = if i == 0 { self.tick } else { period };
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
            let period = if i == 0 { self.tick } else { period };
            self.timers[i] = timers[i].clamp(self.base.bus.cycles + 1, self.base.bus.cycles + period);
        }
        true
    }
}

// The firmware's clock: century, year, month, day, hour, minute, second and half second, one byte each in binary.
// Its interrupt at $d8a5 counts them up. It leaves SECOND set for the clock line and MINUTE for the appointments, which
// the main loop at $40e8 looks at and clears.
const CLOCK: usize = 0xfef;
const SECOND: usize = 0x1039;
const MINUTE: usize = 0x103b;
// The appointments that are set, one bit each, and the handle of the list that holds them.
const APPOINTMENTS: usize = 0x1ea;
const LIST: usize = 0x1e8;
// Seconds until the appointments that ring are past due.
const RINGING: usize = 0xfbb;
/// Ten appointments of 44 bytes: state (0 waits, 2 and 3 are due and ring, 4 is past due), year, month, day, time,
/// repeat interval and message.
pub const LIST_BYTES: usize = 440;

impl Calculator {
    /// The processor sleeps in the main loop, called from $405a: no part of the firmware is reading the clock, setting it
    /// or counting it up, and none has half of it in its registers.
    pub fn idle(&self) -> bool {
        let (c, ram) = (&self.base.cpu, &self.base.bus.ram);
        let stack = |n: u8| ram[0x100 + c.sp.wrapping_add(n) as usize];
        self.asleep && c.pc == 0xd333 && ram[0] == 7 && (stack(3), stack(4)) == (0x5c, 0x40)
    }

    /// Century to second, and the milliseconds of that second.
    pub fn time(&self) -> ([u8; 7], u32) {
        let ram = &self.base.bus.ram;
        let left = self.timers[0].saturating_sub(self.base.bus.cycles).min(self.tick);
        let half = 500 * (ram[CLOCK + 7] as u64 & 1);
        (ram[CLOCK..CLOCK + 7].try_into().unwrap(), (half + (self.tick - left) * 499 / self.tick) as u32)
    }

    /// Put the clock at another time, as if its interrupt had counted there. Refused where the firmware is not idle.
    pub fn set_time(&mut self, time: [u8; 7], ms: u32) -> bool {
        if !self.idle() { return false; }
        let ram = &mut self.base.bus.ram;
        if ram[CLOCK..CLOCK + 7] != time { ram[SECOND] = 1; }
        if ram[CLOCK..CLOCK + 6] != time[..6] { ram[MINUTE] = 1; }
        ram[CLOCK..CLOCK + 7].copy_from_slice(&time);
        ram[CLOCK + 7] = (ms >= 500) as u8;
        self.timers[0] = self.base.bus.cycles + (self.tick * (500 - ms as u64 % 500) / 500).max(1);
        true
    }

    /// Change the cycles between two interrupts of the clock. The part of the half second that has gone stays gone.
    pub fn set_tick(&mut self, tick: u64) {
        let now = self.base.bus.cycles;
        self.timers[0] = now + (self.timers[0].saturating_sub(now) * tick / self.tick).clamp(1, tick);
        self.tick = tick;
    }

    /// The seconds left to ring, the bits of the appointments that are set, and their list, which the firmware moves as
    /// its memory fills.
    pub fn appointments(&self) -> (u8, [u8; 2], [u8; LIST_BYTES]) {
        let (ram, store) = (&self.base.bus.ram, &self.base.bus.store);
        let word = |bytes: &[u8]| u16::from_le_bytes([bytes[0], bytes[1]]) as usize;
        let set = [ram[APPOINTMENTS], ram[APPOINTMENTS + 1]];
        let mut list = [0; LIST_BYTES];
        let window = |a: usize, n: usize| a.checked_sub(0x4000).and_then(|at| store[..0x8000].get(at..at + n));
        if let Some(from) = window(word(&ram[LIST..]), 2).and_then(|handle| window(word(handle) + 10, LIST_BYTES)) {
            list.copy_from_slice(from);
        }
        (ram[RINGING], set, list)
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

    /// Asleep in the main loop, as the firmware leaves the stack there.
    fn idle_machine() -> Calculator {
        let mut m = machine();
        m.asleep = true;
        m.base.cpu.pc = 0xd333;
        m.base.cpu.sp = 0xb4;
        m.base.bus.ram[0] = 7;
        m.base.bus.ram[0x1b7..0x1b9].copy_from_slice(&[0x5c, 0x40]);
        m
    }

    #[test]
    fn the_clock_is_set_only_in_the_main_loop() {
        let time = [20, 26, 12, 31, 23, 59, 58];
        let mut m = idle_machine();
        let before = (m.base.bus.ram.clone(), m.base.bus.store.clone(), m.base.cpu.clone());
        assert!(m.set_time(time, 740));
        assert_eq!(m.time().0, time);
        assert!(m.time().1.abs_diff(740) <= 2);
        let own = |a: usize| (0xfef..=0xff6).contains(&a) || a == 0x1039 || a == 0x103b;
        assert!((0..0x4000).all(|a| own(a) || m.base.bus.ram[a] == before.0[a]));
        assert_eq!((&m.base.bus.store, format!("{:?}", m.base.cpu)), (&before.1, format!("{:?}", before.2)));
        assert_eq!((m.base.bus.ram[0x1039], m.base.bus.ram[0x103b]), (1, 1));
        // The same minute again: the appointments need no look.
        m.base.bus.ram[0x103b] = 0;
        assert!(m.set_time([20, 26, 12, 31, 23, 59, 59], 0));
        assert_eq!(m.base.bus.ram[0x103b], 0);
        let elsewhere: [fn(&mut Calculator); 4] = [|m| m.asleep = false, |m| m.base.cpu.pc = 0xd8a6,
            |m| m.base.bus.ram[0] = 3, |m| m.base.bus.ram[0x1b7] = 0xe8];
        for change in elsewhere {
            let mut m = idle_machine();
            change(&mut m);
            assert!(!m.set_time(time, 0));
            assert_eq!(m.time().0, [0; 7]);
        }
    }

    #[test]
    fn the_clock_keeps_its_own_pace() {
        let mut m = idle_machine();
        m.base.bus.irq_enable = 4;
        m.base.cpu.i = true;
        m.run(HALF_SECOND / 2);
        assert_eq!(m.time().1, 249);
        m.set_tick(16 * HALF_SECOND);
        assert_eq!(m.time().1, 249);
        m.run(8 * HALF_SECOND - 1);
        assert_eq!(m.base.bus.irq_flags & 4, 0);
        m.run(1);
        assert_eq!(m.base.bus.irq_flags & 4, 4);
    }

    #[test]
    fn infrared_timer_does_not_sound() {
        let mut m = machine();
        let mut b = Board { mem: &mut m.base.bus, asleep: &mut m.asleep, output: &mut m.output };
        b.write(0x1fc, 1);
        b.mem.cur_pc = 0xd03d;
        b.write(0x0f, 0x42);
        b.mem.cur_pc = 0xd041;
        b.write(0x10, 0xf2);
        b.mem.cur_pc = 0xd045;
        b.write(0x11, 0xff);
        b.mem.cur_pc = 0xd110;
        b.write(0x107e, b'4');
        assert_eq!(m.output, [0, b'4']);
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
        b.mem.ram[0] = 7;
        b.mem.cur_pc = 0x7cc5;
        b.write(0x11, 0xff);
        assert_eq!(m.output, [0, b'4', 20, 25]);
        let state = m.save();
        assert!(m.load(&state));
        assert!(m.output.is_empty());
    }
}
