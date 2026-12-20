//! The key tables must name every key once, at a position the matrix has.
use std::collections::HashSet;

fn check(table: &str) {
    let mut seen = HashSet::new();
    for line in table.lines().filter(|l| !l.starts_with('#')).skip(1) {
        let f: Vec<&str> = line.split('\t').collect();
        assert_eq!(f.len(), 8, "{line}");
        let (c, r): (usize, usize) = (f[0].parse().unwrap(), f[1].parse().unwrap());
        assert!(c < core30b::keys::COLS && r < core30b::keys::ROWS, "{line}");
        assert!(seen.insert((c, r)), "position used twice: {line}");
        assert!(!f[5].is_empty(), "a key without a primary legend: {line}");
    }
    assert_eq!(seen.len(), 37);
}

#[test]
fn both_key_tables_are_complete() {
    check(include_str!("../../data/keys-30b.tsv"));
    check(include_str!("../../data/keys-20b.tsv"));
}
