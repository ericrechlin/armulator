// SPDX-License-Identifier: GPL-2.0-or-later
//! The 35s's glass: two dot-matrix lines of 70 x 7 pixels plus annunciators, read from the LCD RAM.
//!
//! LCD RAM (0x3E00 to 0x3FFF) is one COM line per 16 bytes. The firmware's pixel (x, y), x from the left of the glass
//! (0 to 69) and y from the top (0 to 13, the upper line is 0 to 6, the lower 7 to 13), is in COM line 1 + y: x = 0 to 7 in
//! byte 8 (bit 7 first), x = 8 to 13 in byte 7 (bits 7, 6, 3, 2, 1, 0), then eight pixels per byte down to byte 0.
//! The annunciators are single bits in COM line 0 and COM line 15 (see `ANNUNCIATORS`).
use crate::Machine;

pub const WIDTH: usize = 70;
pub const HEIGHT: usize = 14;
/// Characters per line: 5 pixel columns each (the font has its own blank column where it needs one).
pub const CELLS: usize = 14;

/// The (byte, bit mask) of a pixel column.
pub fn column(x: usize) -> (usize, u8) {
    match x {
        0..=7 => (8, 0x80 >> x),
        8..=13 => (7, [0x80, 0x40, 0x08, 0x04, 0x02, 0x01][x - 8]),
        _ => { let k = x - 14; (6 - k / 8, 0x80 >> (k % 8)) }
    }
}

/// The firmware's annunciator table: (offset into LCD RAM, bit mask), 30 of them; the offset is the byte of COM line 0,
/// or of COM line 15 when it is above 0xF0.
pub const ANNUNCIATORS: [(usize, u8); 30] = [
    (8, 0x10), (8, 0x02), (7, 0x80), (7, 0x04), (7, 0x01), (6, 0x20), (6, 0x08), (5, 0x40), (5, 0x08), (5, 0x02),
    (4, 0x40), (4, 0x10), (4, 0x02), (3, 0x04), (2, 0x20), (2, 0x01), (1, 0x08), (0, 0x40), (0, 0x02), (0, 0x08),
    (8, 0x40), (248, 0x80), (3, 0x10), (1, 0x01), (1, 0x20), (2, 0x04), (2, 0x80), (3, 0x80), (8, 0x80), (248, 0x40),
];

/// Annunciators identified by comparing with HP's emulator (indices into `ANNUNCIATORS`); the others are not named yet.
pub const ANN_YELLOW: usize = 0;
pub const ANN_BLUE: usize = 1;
pub const ANN_RPN: usize = 3;
pub const ANN_EQN: usize = 4;
pub const ANN_ALPHA: usize = 12;
pub const ANN_ERROR: usize = 18;
/// The four segments of the scroll arrow shown in the equation list.
pub const ANN_SCROLL: [usize; 4] = [23, 24, 25, 26];

pub const ANN_ALG: usize = 2;
/// GRAD lights the G and the RAD segments together; RAD alone is radians.
pub const ANN_GRAD_G: usize = 5;
pub const ANN_RAD: usize = 6;
pub const ANN_PRGM: usize = 13;
/// More text to the left / right of what the line shows (equation entry, long lines).
pub const ANN_MORE_LEFT: usize = 21;
pub const ANN_MORE_RIGHT: usize = 22;
pub const ANN_HEX: usize = 14;
pub const ANN_OCT: usize = 15;
pub const ANN_BIN: usize = 16;
pub const ANN_HYP: usize = 17;
/// The busy mark, lit while a calculation runs.
pub const ANN_BUSY: usize = 20;
/// The low-battery mark (inferred: the firmware lights it when its battery check fails).
pub const ANN_BATTERY: usize = 19;
/// Flags 0 to 4.
pub const ANN_FLAG: [usize; 5] = [7, 8, 9, 10, 11];
/// The two segments of the up arrow and of the down arrow in the equation list and menus.
pub const ANN_UP: [usize; 2] = [23, 24];
pub const ANN_DOWN: [usize; 2] = [25, 26];

/// Where the 5x7 font (five column bytes per character, bit 6 the top row, from space) starts in the program ROM.
#[cfg(not(feature = "hp33s"))]
const FONT: usize = 0x40eb;

/// The 33s's font: seven row bytes a glyph (top first, bit 4 the left pixel), in the firmware's own order.
#[cfg(feature = "hp33s")]
const FONT: usize = 0x5e62;
/// The glyphs `char_at` knows, as runs of (first glyph, the characters from it on): digits and capitals first, so that
/// they win over the small and narrow forms that look alike.
#[cfg(feature = "hp33s")]
const GLYPHS: [(usize, &str); 25] = [(45, "0123456789"), (55, "ABCDEFGHIJKLMNOPQRSTUVWXYZ"), (81, "abcdeEfgh"), (90, "lnt"), (93, "x"),
    (95, "y"), (96, "+-*/^"), (102, "²"), (104, "√"), (106, "()π%"), (112, "\""), (121, "Σ"), (124, "=."), (127, ","), (129, ":!→"),
    (140, "<>"), (145, ";"), (153, "∫"), (166, "[]"), (195, "↑↓"), (201, "_?"), (204, "×÷"), (256, "←"),
    (0, "ABCDEFGGHIJKLMNOPQRRSTUVWXYZΣ"), (171, "0123456789")];

/// The 33s's minus sign of each line: a segment of its own left of the first cell, not part of any cell.
#[cfg(feature = "hp33s")]
pub const ANN_SIGN: [usize; 2] = [28, 29];

impl Machine {
    /// Whether the glass is dark. The firmware's OFF clears bit 1 of port 0x18 (its copy is RAM $0F49), as the
    /// log of register writes shows, and ON sets it again; the LCD RAM keeps its contents meanwhile.
    pub fn off(&self) -> bool { self.bus.port18 & 2 == 0 }
    /// The radix mark (decimal point or comma) after character cell `cell` of line 0 or 1. The firmware keeps these in
    /// the glass's two outer COM lines, apart from the 5x7 cells: line 0's in COM 0, line 1's in COM 15, in the column
    /// bit of the cell's last pixel column (x = 5 * cell + 4).
    pub fn radix(&self, line: usize, cell: usize) -> bool {
        if self.off() || cell >= CELLS || line > 1 { return false; }
        let (byte, mask) = column(5 * cell + 4);
        self.bus.ram[0x3e00 + if line == 0 { 0 } else { 15 * 16 } + byte] & mask != 0
    }
    /// Whether the tail that turns the point after `cell` into a comma is lit. The point and the tail are two segments,
    /// at the pixel columns 5k+4 and 5k+5 of the line's own COM row (the tail is under the first column of the next
    /// cell). A point alone is a period, point and tail a comma: radix '.' with digit grouping gives 1,234,567.8900 (two
    /// commas, one point), radix ',' gives 1.234.567,8900 (two points, one comma), as HP's emulator draws them. The
    /// tail of the last cell would be the pixel column 70, which the firmware has no address for: never lit.
    pub fn comma(&self, line: usize, cell: usize) -> bool {
        if self.off() || cell + 1 >= CELLS || line > 1 { return false; }
        let (byte, mask) = column(5 * cell + 5);
        self.radix(line, cell) && self.bus.ram[0x3e00 + if line == 0 { 0 } else { 15 * 16 } + byte] & mask != 0
    }
    /// A pixel of the 5x7 cells (the radix marks and annunciators are not among them).
    pub fn pixel(&self, x: usize, y: usize) -> bool {
        if self.off() { return false; }
        let (byte, mask) = column(x);
        self.bus.ram[0x3e00 + (1 + y) * 16 + byte] & mask != 0
    }
    /// Whether annunciator number `n` (see `ANNUNCIATORS`) is lit.
    /// The annunciator's bit in the LCD RAM, even while the glass is off (what the calculator remembers).
    pub fn annunciator_raw(&self, n: usize) -> bool {
        let (off, mask) = ANNUNCIATORS[n];
        self.bus.ram[0x3e00 + off] & mask != 0
    }
    pub fn annunciator(&self, n: usize) -> bool {
        if self.off() { return false; }
        let (off, mask) = ANNUNCIATORS[n];
        self.bus.ram[0x3e00 + off] & mask != 0
    }
    /// The lit annunciators, as indices into `ANNUNCIATORS`.
    pub fn annunciators(&self) -> Vec<usize> { (0..ANNUNCIATORS.len()).filter(|&n| self.annunciator(n)).collect() }
    /// The five column bytes (bit 6 the top row) of the character cell `cell` (x = 5 * cell) of line 0 or 1.
    pub fn cell_columns(&self, line: usize, cell: usize) -> [u8; 5] {
        let mut cols = [0u8; 5];
        if self.off() { return cols; }
        for (j, c) in cols.iter_mut().enumerate() {
            let (byte, mask) = column(cell * 5 + j);
            for r in 0..7 { if self.bus.ram[0x3e00 + (1 + line * 7 + r) * 16 + byte] & mask != 0 { *c |= 1 << (6 - r); } }
        }
        cols
    }
    /// The character in a cell, read back through the firmware's own font (a space when blank, '?' when unknown).
    #[cfg(not(feature = "hp33s"))]
    pub fn char_at(&self, line: usize, cell: usize) -> char {
        let cols = self.cell_columns(line, cell);
        if cols == [0; 5] { return ' '; }
        for ch in 0x21..0x7fu8 {
            let at = FONT + (ch as usize - 0x20) * 5;
            if self.bus.rom.get(at..at + 5) == Some(&cols[..]) { return ch as char; }
        }
        '?'
    }
    #[cfg(feature = "hp33s")]
    pub fn char_at(&self, line: usize, cell: usize) -> char {
        let cols = self.cell_columns(line, cell);
        if cols == [0; 5] { return ' '; }
        // the exponent's sign is a bar in a cell
        if cols == [0, 32, 32, 32, 32] { return '-'; }
        let mut rows = [0u8; 7];
        for (r, row) in rows.iter_mut().enumerate() { for (j, c) in cols.iter().enumerate() { *row |= (c >> (6 - r) & 1) << (4 - j); } }
        let found = |rows: &[u8; 7]| GLYPHS.iter().find_map(|&(first, characters)| characters.chars().enumerate()
            .find_map(|(n, ch)| { let at = FONT + (first + n) * 7; (self.bus.rom.get(at..at + 7) == Some(&rows[..])).then_some(ch) }));
        // menus underline their items
        found(&rows).or_else(|| (rows[6] == 31).then(|| { rows[6] = 0; found(&rows) }).flatten()).unwrap_or('?')
    }
    /// A line as text (trailing spaces removed).
    /// The line as text, with a '.' after the cells that have a radix mark (the glass does not tell a point from a comma).
    pub fn text(&self, line: usize) -> String {
        let mut s = String::new();
        #[cfg(feature = "hp33s")]
        if line < 2 && self.annunciator(ANN_SIGN[line]) { s.push('-'); }
        for i in 0..CELLS { s.push(self.char_at(line, i)); if self.radix(line, i) { s.push(if self.comma(line, i) { ',' } else { '.' }); } }
        s.trim_end().to_string()
    }
}
