//! What the glass shows: the dot matrix, the fifteen seven-bar digits, the decimal points and separators, and the
//! annunciators, read from the segment LCD controller's memory.
use crate::layout::{ANNUNCIATORS, CELLS};

pub const DOT_COLUMNS: usize = 43;
pub const DOT_ROWS: usize = 6;
pub const DIGITS: usize = 15;

#[derive(Clone, PartialEq, Eq, Debug)]
pub struct Display {
    /// False while the controller is switched off: nothing is lit.
    pub on: bool,
    /// `dots[row][column]`, row 0 on top, column 0 on the left.
    pub dots: [[bool; DOT_COLUMNS]; DOT_ROWS],
    /// One entry per digit, digit 0 the leftmost; bit 0 to 6 are the bars a to g.
    pub bars: [u8; DIGITS],
    /// Bit n set: the decimal point right of digit n (digit 0 the leftmost) is lit.
    pub points: u16,
    /// Bit n set: the separator after digit n is lit.
    pub separators: u16,
    /// Bit n set: annunciator n of `ANNUNCIATORS` is lit.
    pub annunciators: u16,
}

impl Display {
    /// Decode the controller's memory (80 words, two per common line: segments 0 to 31, then 32 to 39).
    pub fn decode(memory: &[u32; 80], on: bool) -> Display {
        let mut d = Display { on, dots: [[false; DOT_COLUMNS]; DOT_ROWS], bars: [0; DIGITS], points: 0, separators: 0, annunciators: 0 };
        if !on { return d; }
        for seg in 0..40 {
            for com in 0..10 {
                if memory[2 * com + (seg >= 32) as usize] >> (seg % 32) & 1 == 0 { continue; }
                let (kind, a, b) = CELLS[seg * 10 + com];
                let (a, b) = (a as usize, b as usize);
                match kind {
                    1 => d.dots[b][a - 1] = true,
                    2 => d.bars[a - 1] |= 1 << b,
                    3 => d.points |= 1 << (a - 1),
                    4 => d.separators |= 1 << (a - 1),
                    5 => d.annunciators |= 1 << a,
                    _ => {}
                }
            }
        }
        d
    }
    /// Whether the named annunciator is lit.
    pub fn annunciator(&self, name: &str) -> bool {
        ANNUNCIATORS.iter().position(|&n| n == name).map_or(false, |i| self.annunciators >> i & 1 != 0)
    }
    /// The twelve digits of the main line as text, with points and separators, e.g. "1,234.50".
    pub fn number(&self) -> String {
        let mut s = String::new();
        for n in 0..12 {
            let c = digit_char(self.bars[n]);
            if c != ' ' || !s.is_empty() || self.points >> n & 1 != 0 { s.push(c); }
            if self.points >> n & 1 != 0 { s.push('.'); }
            if self.separators >> n & 1 != 0 { s.push(','); }
        }
        s.trim().to_string()
    }
}

/// The character a seven-bar digit shows (bits 0 to 6 are the bars a to g); '?' for a pattern that is no character.
pub fn digit_char(bars: u8) -> char {
    match bars {
        0b0000000 => ' ',
        0b0111111 => '0', 0b0000110 => '1', 0b1011011 => '2', 0b1001111 => '3', 0b1100110 => '4',
        0b1101101 => '5', 0b1111101 => '6', 0b0000111 => '7', 0b1111111 => '8', 0b1101111 => '9',
        0b0001000 => '_', 0b1000000 => '-', 0b1111001 => 'E', 0b1110111 => 'A', 0b0111001 => 'C',
        0b1110001 => 'F', 0b1110110 => 'H', 0b0111000 => 'L', 0b1110011 => 'P', 0b0111110 => 'U',
        0b1111100 => 'b', 0b1011110 => 'd', 0b1010100 => 'n', 0b1011100 => 'o', 0b1010000 => 'r',
        0b1111000 => 't', 0b1101110 => 'y', 0b1011000 => 'c', 0b1110100 => 'h', 0b0110111 => 'N',
        _ => '?',
    }
}
