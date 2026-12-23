// SPDX-License-Identifier: GPL-2.0-or-later
// What the cores' tests with a firmware share: the file a variable names. Without the file, or with one the core
// does not take, a test fails and says so; one that only returned would count as passed.
#![allow(dead_code)]

pub fn image(variable: &str) -> Vec<u8> {
    let path = std::env::var(variable).unwrap_or_else(|_| panic!("NOT TESTED: {variable} is not set; it names the firmware file (check.py sets it)"));
    std::fs::read(&path).unwrap_or_else(|error| panic!("NOT TESTED: {variable} names {path}: {error}"))
}

/// What the core made of that file.
pub fn taken<T, E: std::fmt::Debug>(variable: &str, result: Result<T, E>) -> T {
    result.unwrap_or_else(|error| panic!("NOT TESTED: the core refuses the file of {variable}: {error:?}"))
}
