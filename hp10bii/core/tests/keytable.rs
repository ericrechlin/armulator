// SPDX-License-Identifier: GPL-2.0-or-later
//! The key table must name every key once, at a position the matrix has, and agree with the names in keys.rs.
use core10b::keys::{key, COLS, ROWS};
use std::collections::HashSet;

const TABLE: &str = include_str!("../../data/keys-10bii.tsv");

fn rows() -> Vec<(usize, usize, String)> {
    TABLE.lines().filter(|l| !l.starts_with('#')).skip(1).map(|line| {
        let f: Vec<&str> = line.split('\t').collect();
        assert!(f.len() >= 5, "{line}");
        (f[0].parse().unwrap(), f[1].parse().unwrap(), f[4].to_string())
    }).collect()
}

#[test]
fn every_position_has_one_key() {
    let mut seen = HashSet::new();
    for (c, r, name) in rows() {
        assert!(c < COLS && r < ROWS, "{c} {r}");
        assert!(seen.insert((c, r)), "position used twice: {c} {r}");
        assert!(!name.is_empty());
    }
    assert_eq!(seen.len(), COLS * ROWS);
}

#[test]
fn the_names_in_keys_rs_match_the_table() {
    let at = |c: usize, r: usize| rows().into_iter().find(|k| k.0 == c && k.1 == r).unwrap().2;
    for (n, k) in key::DIGITS.iter().enumerate() { assert_eq!(at(k.0, k.1), n.to_string()); }
    for (k, legend) in [(key::N, "N"), (key::I_YR, "I/YR"), (key::PV, "PV"), (key::PMT, "PMT"), (key::FV, "FV"), (key::INPUT, "INPUT"),
        (key::RCL, "RCL"), (key::PLUS, "+"), (key::MINUS, "\u{2212}"), (key::TIMES, "\u{d7}"), (key::DIVIDE, "\u{f7}"), (key::EQUALS, "="),
        (key::POINT, "."), (key::CLEAR, "C"), (key::CHANGE_SIGN, "+/\u{2212}"), (key::ON, "ON")] {
        assert_eq!(at(k.0, k.1), legend);
    }
    assert!(at(key::BLUE.0, key::BLUE.1).contains("blue shift") && at(key::ORANGE.0, key::ORANGE.1).contains("orange shift"));
}
