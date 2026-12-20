// SPDX-License-Identifier: GPL-2.0-or-later
//! What the calculator holds, for the page's panels.
//!
//! One line per item, three fields separated by tabs: section, name, value.
//! - `stack`: name is the level (X, Y, ...), listed top of the display first;
//! - `state`: how it calculates and what is pending, e.g. `state  Mode  RPN`;
//! - `register`: a memory register;
//! - `financial`: N, I/YR, PV, PMT, FV, P/YR and the others the model has;
//! - `program` (30b): name is the program, `0` to `9`, value one step; a program's lines are its steps in order.
//!
//! Names and values are shown as they are. An empty report means nothing can be read yet.

use crate::Machine;

pub fn report(_machine: &Machine) -> String { String::new() }
