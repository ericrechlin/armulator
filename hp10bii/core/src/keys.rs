// SPDX-License-Identifier: GPL-2.0-or-later
//! The keyboard matrix.  The firmware drives eight column lines low one at a time (port C bits 0, 1, 2 and 7, port B
//! bits 2 to 5) and reads five row lines (port A bit 7, port C bits 3 to 6); a pressed key joins its row to its
//! column.  The matrix column is the row of keys on the keyboard, counted from the one under the display.  The ON key is
//! the last of them (column 7, row 0) and also has a pin of its own, port B bit 1, low while it is pressed.
//! The keys are named by their primary legends; the full legends are in data/keys-10bii.tsv.

pub const COLS: usize = 8;
pub const ROWS: usize = 5;

pub mod key {
    pub type Key = (usize, usize);
    pub const N: Key = (0, 0);
    pub const I_YR: Key = (0, 1);
    pub const PV: Key = (0, 2);
    pub const PMT: Key = (0, 3);
    pub const FV: Key = (0, 4);
    pub const INPUT: Key = (1, 0);
    pub const MU: Key = (1, 1);
    pub const CST: Key = (1, 2);
    pub const PRC: Key = (1, 3);
    pub const MAR: Key = (1, 4);
    pub const K: Key = (2, 0);
    pub const PERCENT: Key = (2, 1);
    pub const CFJ: Key = (2, 2);
    pub const SIGMA_PLUS: Key = (2, 3);
    pub const BACKSPACE: Key = (2, 4);
    pub const CHANGE_SIGN: Key = (3, 0);
    pub const RCL: Key = (3, 1);
    pub const TO_M: Key = (3, 2);
    pub const RM: Key = (3, 3);
    pub const M_PLUS: Key = (3, 4);
    /// The blue shift key (legends above the keys), and the orange one (legends below them).
    pub const BLUE: Key = (4, 0);
    pub const ORANGE: Key = (5, 0);
    pub const DIVIDE: Key = (4, 4);
    pub const TIMES: Key = (5, 4);
    pub const MINUS: Key = (6, 4);
    pub const PLUS: Key = (7, 4);
    pub const CLEAR: Key = (6, 0);
    pub const POINT: Key = (7, 2);
    pub const EQUALS: Key = (7, 3);
    /// The ON key as a matrix key (the keyboard's last position); `Machine::set_on` presses it by its own pin.
    pub const ON: Key = (7, 0);
    /// The digits 0 to 9.
    pub const DIGITS: [Key; 10] = [(7, 1), (6, 1), (6, 2), (6, 3), (5, 1), (5, 2), (5, 3), (4, 1), (4, 2), (4, 3)];
}
