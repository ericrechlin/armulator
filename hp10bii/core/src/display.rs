// SPDX-License-Identifier: GPL-2.0-or-later
//! The 12-character segment display: where each segment of each cell sits in the LCD controller's data registers.
//!
//! The controller has four common lines (COM0..COM3), each a 64-bit word (a low and a high data register).  The firmware
//! builds a character from nine segments per cell: the seven bars of the digit, then a decimal point and the tail that
//! turns it into a comma.  `CELLS[0]` is the sign (one bar), cells 1 to 12 are the characters from left to right.
use crate::bus::Bus;

/// Segment order within a cell: a (top), f (upper left), b (upper right), g (middle), e (lower left), c (lower right),
/// d (bottom), then the decimal point and the comma tail.
pub const SEGMENT_NAMES: [&str; 9] = ["a", "f", "b", "g", "e", "c", "d", "dp", "comma"];

/// (bit within the 64-bit word, COM line) for the nine segments of each of the 13 cells; (-1, _) is not wired.
pub const CELLS: [[(i8, u8); 9]; 13] = [
    [(-1, 0), (-1, 0), (-1, 0), (2, 3), (-1, 0), (-1, 0), (-1, 0), (-1, 0), (-1, 0)],
    [(0, 3), (0, 2), (1, 3), (1, 2), (0, 1), (2, 1), (1, 1), (3, 0), (2, 0)],
    [(3, 3), (2, 2), (4, 2), (3, 2), (3, 1), (4, 1), (4, 0), (5, 2), (5, 1)],
    [(6, 3), (5, 3), (7, 2), (6, 2), (6, 1), (7, 1), (6, 0), (8, 0), (7, 0)],
    [(9, 3), (8, 2), (10, 2), (9, 2), (8, 1), (10, 1), (9, 1), (11, 0), (10, 0)],
    [(12, 3), (11, 2), (13, 2), (12, 2), (11, 1), (13, 1), (12, 1), (14, 0), (13, 0)],
    [(15, 3), (14, 2), (16, 2), (15, 2), (14, 1), (16, 1), (15, 1), (17, 0), (16, 0)],
    [(17, 3), (17, 2), (18, 3), (18, 2), (17, 1), (19, 1), (18, 1), (20, 0), (19, 0)],
    [(20, 3), (19, 2), (21, 2), (20, 2), (20, 1), (21, 1), (21, 0), (22, 2), (22, 1)],
    [(23, 3), (22, 3), (24, 2), (23, 2), (23, 1), (24, 1), (23, 0), (25, 0), (24, 0)],
    [(26, 3), (25, 2), (27, 2), (26, 2), (25, 1), (27, 1), (26, 1), (28, 0), (27, 0)],
    [(29, 3), (28, 2), (30, 2), (29, 2), (28, 1), (30, 1), (29, 1), (31, 0), (30, 0)],
    [(32, 3), (31, 2), (33, 2), (32, 2), (31, 1), (33, 1), (32, 1), (33, 0), (32, 0)],
];

/// The LCD controller's data registers, as the firmware wrote them: DRL/DRH for COM0 to COM3.
pub const LCD_DATA: u32 = 0x4008_0014;

/// One mask of nine segment bits per cell (bit n is `SEGMENT_NAMES[n]`).
/// Whether the glass is driven.  The firmware writes 0x22000000 to the LCD controller's configuration register when it
/// brings the glass up and 4 when it switches the calculator off (orange shift, ON); the data registers keep what they
/// held, so a page that shows them as they are would show an "off" calculator lit.  Dark means the configuration's
/// high byte is zero.
pub fn glass_on(bus: &Bus) -> bool { bus.regs.get(&LCD_CONFIG).copied().unwrap_or(0) >> 24 != 0 }
pub const LCD_CONFIG: u32 = 0x4008_0004;

pub fn cells(bus: &Bus) -> [u16; 13] {
    if !glass_on(bus) { return [0; 13]; }
    let word = |com: u8| -> u64 {
        let lo = bus.regs.get(&(LCD_DATA + 8 * com as u32)).copied().unwrap_or(0) as u64;
        let hi = bus.regs.get(&(LCD_DATA + 8 * com as u32 + 4)).copied().unwrap_or(0) as u64;
        hi << 32 | lo
    };
    let w = [word(0), word(1), word(2), word(3)];
    let mut out = [0u16; 13];
    for (c, cell) in CELLS.iter().enumerate() {
        for (s, &(bit, com)) in cell.iter().enumerate() {
            if bit >= 0 && w[com as usize] >> bit & 1 != 0 { out[c] |= 1 << s; }
        }
    }
    out
}

/// The character a cell shows, if it is one of the familiar seven-bar shapes.
pub fn glyph(mask: u16) -> char {
    // bits a f b g e c d
    match mask & 0x7F {
        0x00 => ' ',
        0x77 => '0', 0x24 => '1', 0x5D => '2', 0x6D => '3', 0x2E => '4', 0x6B => '5', 0x7B => '6', 0x25 => '7', 0x7F => '8', 0x6F => '9',
        0x08 => '-',
        0x3F => 'A', 0x53 => 'C', 0x5B => 'E', 0x1B => 'F', 0x3E => 'H', 0x52 => 'L', 0x37 => 'N', 0x1F => 'P', 0x18 => 'r', 0x7C => 'U',
        0x73 => 'G', 0x6C => 'd', 0x78 => 'o', 0x38 => 'n', 0x7A => 'b', 
        0x0A => '=', 0x40 => '_', 0x12 => 'l', 0x70 => 'u', 0x5A => 't', 0x10 => 'i', 0x60 => 'J', 0x3A => 'h', 0x58 => 'c', 0x1A => 'k',
        _ => '?',
    }
}

/// The display as text: a leading sign, then the characters with their decimal points and commas.
pub fn text(bus: &Bus) -> String { text_of(&cells(bus)) }

fn text_of(c: &[u16; 13]) -> String {
    let mut s = String::new();
    if c[0] & 0x08 != 0 { s.push('-'); }
    for &m in &c[1..] {
        if m == 0 { s.push(' '); continue; }
        s.push(glyph(m));
        if m & 0x100 != 0 { s.push(','); } else if m & 0x80 != 0 { s.push('.'); }
    }
    s.trim().to_string()
}

/// Every lit segment that is not part of a character cell, as (COM line, bit): the indicators on the glass.
pub fn indicators(bus: &Bus) -> Vec<(u8, u8)> {
    let mut v = Vec::new();
    if !glass_on(bus) { return v; }
    for com in 0..4u8 {
        let lo = bus.regs.get(&(LCD_DATA + 8 * com as u32)).copied().unwrap_or(0) as u64;
        let hi = bus.regs.get(&(LCD_DATA + 8 * com as u32 + 4)).copied().unwrap_or(0) as u64;
        let w = hi << 32 | lo;
        for bit in 0..40u8 {
            if w >> bit & 1 != 0 && !CELLS.iter().any(|c| c.iter().any(|&(b, k)| b == bit as i8 && k == com)) { v.push((com, bit)); }
        }
    }
    v
}

/// What the glass shows: one mask of nine segment bits per cell (bit n is `SEGMENT_NAMES[n]`; cell 0 is the sign) and
/// the other lit segments as (COM line, bit).
#[derive(Clone, Debug, PartialEq)]
pub struct Display {
    pub cells: [u16; 13],
    pub indicators: Vec<(u8, u8)>,
}

/// The indicators by (COM line, bit), with the name printed on the glass; data/indicators.tsv says what lights each.
pub const INDICATORS: [((u8, u8), &str); 25] = [
    ((0, 0), "orange"), ((0, 1), "blue"), ((0, 5), "INV"), ((0, 9), "RAD"), ((0, 12), "BEG"), ((0, 15), "D.MY"), ((0, 18), "360"),
    ((0, 22), "SEMI"), ((0, 26), "PEND"), ((0, 29), "INPUT"), ((3, 4), "PER"), ((3, 7), "AMORT"), ((3, 8), "BAL"), ((3, 10), "INT"),
    ((3, 11), "PRIN"), ((3, 13), "CFLO"), ((3, 14), "N"), ((3, 16), "CF"), ((3, 19), "X"), ((3, 24), "Y"), ((3, 25), "TVM"),
    ((3, 27), "ERROR"), ((3, 30), "FUNC"), ((3, 31), "STAT"), ((3, 33), "FULL"),
];

/// The name of an indicator, if it is a known one.
pub fn indicator_name(com: u8, bit: u8) -> Option<&'static str> { INDICATORS.iter().find(|i| i.0 == (com, bit) && i.1 != "-").map(|i| i.1) }

impl Display {
    /// The names of the lit indicators (an unknown one is left out).
    pub fn lit(&self) -> Vec<&'static str> { self.indicators.iter().filter_map(|&(c, b)| indicator_name(c, b)).collect() }
    pub fn read(bus: &Bus) -> Display { Display { cells: cells(bus), indicators: indicators(bus) } }
    pub fn text(&self) -> String { text_of(&self.cells) }
}
