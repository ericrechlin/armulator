//! The keyboard matrix.  The firmware drives the seven column lines low one at a time (port C bits 0 to 6) and
//! reads six row lines (port C bits 11 to 15 and 26); a pressed key joins its row to its column.  The ON key
//! is its own line: the supply controller's force-wake-up input, read as bit 12 of its status register (low
//! while pressed).
use crate::bus::Bus;

pub const COLS: usize = 7;
pub const ROWS: usize = 6;
/// The port C pin of each row line.
pub const ROW_PIN: [u32; ROWS] = [11, 12, 13, 14, 15, 26];

/// What the keys do to the input pins: every input idles high (pull-ups).
pub fn inputs(b: &Bus) -> [u32; 3] {
    let mut c = b.pins[2];
    let port = &b.pio[2];
    let mut rows_low = 0u32;
    for col in 0..COLS {
        let driven_low = port.osr >> col & 1 != 0 && port.ods >> col & 1 == 0;
        if driven_low { rows_low |= b.keys[col]; }
    }
    // Each bit of the key state is a port C pin number; a pin is low while a key joins it to a driven column.
    let rows = ROW_PIN.iter().fold(0u32, |m, p| m | 1 << p) | b.probe_pins;
    c = (c | rows) & !(rows_low & rows);
    [b.pins[0], b.pins[1], c]
}

/// The keys found so far, as (column, row), by pressing each one on the emulated calculator and reading the display.
pub mod key {
    pub const DIGITS: [(usize, usize); 10] = [(6, 1), (5, 1), (5, 2), (5, 3), (4, 1), (4, 2), (4, 3), (3, 1), (3, 2), (3, 3)];
    pub const POINT: (usize, usize) = (6, 2);
    pub const SHIFT: (usize, usize) = (5, 0);
    /// ENTER in RPN, the equals key in algebraic entry.
    pub const ENTER: (usize, usize) = (6, 3);
    pub const PLUS: (usize, usize) = (6, 4);
    pub const MINUS: (usize, usize) = (5, 4);
    pub const TIMES: (usize, usize) = (4, 4);
    pub const DIVIDE: (usize, usize) = (3, 4);
}
