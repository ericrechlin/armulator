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
    // Port C pin 9 is wired to pin 8 on the board: the firmware drives pin 8 and reads pin 9 back, and only
    // switches the programming keys on when it follows.
    if port.osr >> 8 & 1 != 0 { c = c & !(1 << 9) | (port.ods >> 8 & 1) << 9; }
    [b.pins[0], b.pins[1], c]
}

/// The keys as (column, row), named by their primary legend (the full legends are in data/keys-30b.tsv and
/// data/keys-20b.tsv).  The matrix column is the row of keys on the keyboard, counted from the one under the display.
pub mod key {
    pub type Key = (usize, usize);
    pub const N: Key = (0, 0);
    pub const I_YR: Key = (0, 1);
    pub const PV: Key = (0, 2);
    pub const PMT: Key = (0, 3);
    pub const FV: Key = (0, 4);
    pub const AMORT: Key = (0, 5);
    pub const CSHFL: Key = (1, 0);
    pub const IRR: Key = (1, 1);
    pub const NPV: Key = (1, 2);
    pub const BOND: Key = (1, 3);
    pub const PERCENT: Key = (1, 4);
    pub const RCL: Key = (1, 5);
    pub const INPUT: Key = (2, 0);
    pub const OPEN_PAREN: Key = (2, 1);
    pub const CLOSE_PAREN: Key = (2, 2);
    pub const CHANGE_SIGN: Key = (2, 3);
    pub const BACKSPACE: Key = (2, 4);
    pub const UP: Key = (3, 0);
    pub const DOWN: Key = (4, 0);
    pub const SHIFT: Key = (5, 0);
    /// ON/CE; the force-wake-up input is separate (`Machine::set_on`).
    pub const CLEAR: Key = (6, 0);
    pub const DIGITS: [Key; 10] = [(6, 1), (5, 1), (5, 2), (5, 3), (4, 1), (4, 2), (4, 3), (3, 1), (3, 2), (3, 3)];
    pub const POINT: Key = (6, 2);
    /// The equals key in algebraic and chain entry, ENTER in RPN (the same key).
    pub const ENTER: Key = (6, 3);
    pub const PLUS: Key = (6, 4);
    pub const MINUS: Key = (5, 4);
    pub const TIMES: Key = (4, 4);
    pub const DIVIDE: Key = (3, 4);
    /// Shift then this key opens the mode menu.
    pub const MODE: Key = OPEN_PAREN;
}
