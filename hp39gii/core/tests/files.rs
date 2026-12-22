// SPDX-License-Identifier: GPL-2.0-or-later
//! The replacement runtime's file store (programs, notes and application settings live in it): the room of a file
//! that was deleted or had to move is used again. Needs no firmware: the file functions are called directly.
use core39::Machine;

/// Where the runtime answers a call the firmware makes to `f`.
fn target(f: u32) -> u32 {
    for l in include_str!("../runtime/redirects.txt").lines() {
        let mut it = l.split('#').next().unwrap().split_whitespace();
        if let (Some(a), Some(t)) = (it.next(), it.next()) {
            if u32::from_str_radix(a, 16).unwrap() == f { return u32::from_str_radix(t, 16).unwrap(); }
        }
    }
    panic!("no redirect at {f:x}");
}
/// Call the routine the firmware reaches at `f` with r0..r2; None if it has not returned after a few million instructions.
fn call(m: &mut Machine, f: u32, regs: [u32; 3]) -> Option<u32> {
    m.bus.write32(0x1000, 0xEAFF_FFFE);                // b .   (the return point)
    m.cpu.cpsr = 0x13 | 0xC0;                          // supervisor, ARM state, interrupts off
    m.cpu.r[..3].copy_from_slice(&regs);
    m.cpu.r[13] = 0x20000; m.cpu.r[14] = 0x1000;
    m.cpu.branch_ex(target(f));
    for _ in 0..4_000_000 { if m.cpu.pc == 0x1000 { return Some(m.cpu.r[0]); } let bus = &mut m.bus; m.cpu.step(bus); }
    None
}
const OPEN: u32 = 0x3B0944;                            // (path, mode)
const READ: u32 = 0x29000;                             // (handle, buffer, count)
const WRITE: u32 = 0x28F76;
const CLOSE: u32 = 0x28F58;
const REMOVE: u32 = 0x3B0828;                          // (path)
const NAMES: u32 = 0x3000;
const MODES: u32 = 0x2F00;
const BUFFER: u32 = 0x20_0000;
const STORE: u32 = 0x1E0_0000;                         // more than the store holds (15 MiB; it was 30)

fn name(m: &mut Machine, file: char) -> u32 {
    let at = NAMES + 16 * (file as u32 - 'A' as u32);
    m.bus.write16(at, file as u16); m.bus.write16(at + 2, 0);
    at
}
fn mode(m: &mut Machine, text: &str) -> u32 {
    for (k, b) in text.bytes().chain([0]).enumerate() { m.bus.write8(MODES + k as u32, b); }
    MODES
}
fn open(m: &mut Machine, file: char, how: &str) -> u32 {
    let (path, how) = (name(m, file), mode(m, how));
    let h = call(m, OPEN, [path, how, 0]).expect("open returns");
    assert!(h < 100, "open {file}: {h:x}");
    h
}
fn content(file: char, round: u32, len: u32) -> Vec<u8> { (0..len).map(|i| (i * 7 + round * 13 + file as u32) as u8).collect() }
/// Write `len` bytes with `how` ("w": a new file, "a": at its end); whether all of them were taken.
fn put(m: &mut Machine, file: char, how: &str, round: u32, len: u32) -> bool {
    let h = open(m, file, how);
    m.bus.write_block(BUFFER, &content(file, round, len));
    let n = call(m, WRITE, [h, BUFFER, len]).expect("write returns");
    assert_eq!(call(m, CLOSE, [h, 0, 0]), Some(0));
    n == len
}
fn get(m: &mut Machine, file: char, len: u32) -> Vec<u8> {
    let h = open(m, file, "r");
    m.bus.write_block(BUFFER, &vec![0; len as usize]);
    let n = call(m, READ, [h, BUFFER, len]).expect("read returns");
    assert_eq!(call(m, CLOSE, [h, 0, 0]), Some(0));
    m.bus.read_block(BUFFER, n as usize)
}
fn remove(m: &mut Machine, file: char) { let path = name(m, file); assert_eq!(call(m, REMOVE, [path, 0, 0]), Some(0)); }

#[test]
fn the_room_of_deleted_files_is_used_again() {
    let mut m = Machine::new();
    const LEN: u32 = 0x4_0000;
    // K lies above a file that is deleted, so it has to move when the gaps are closed.
    assert!(put(&mut m, 'A', "w", 0, LEN));
    assert!(put(&mut m, 'K', "w", 0, 5000));
    remove(&mut m, 'A');
    // Each round leaves the room of a deleted file below a living one: more than the whole store in all.
    for round in 1..=STORE / LEN + 20 {
        assert!(put(&mut m, 'B', "w", round, LEN), "round {round}: the store is full of deleted files");
        assert!(put(&mut m, 'C', "w", round, 256), "round {round}: the store is full of deleted files");
        remove(&mut m, 'B');
        if round % 20 == 0 { assert_eq!(get(&mut m, 'C', 1000), content('C', round, 256), "round {round}"); }
        remove(&mut m, 'C');
    }
    assert_eq!(get(&mut m, 'K', 6000), content('K', 0, 5000));
}

#[test]
fn a_file_that_grows_behind_another_keeps_what_it_holds() {
    let mut m = Machine::new();
    assert!(put(&mut m, 'A', "w", 1, 300));
    assert!(put(&mut m, 'B', "w", 1, 300));
    for round in 2..=40 { assert!(put(&mut m, 'A', "a", round, 3000)); assert!(put(&mut m, 'B', "a", round, 1000)); }
    for (file, piece) in [('A', 3000), ('B', 1000)] {
        let mut all = content(file, 1, 300);
        for round in 2..=40 { all.extend(content(file, round, piece)); }
        assert_eq!(get(&mut m, file, 0x40000), all, "{file}");
    }
}

#[test]
fn a_write_larger_than_the_store_is_refused() {
    let mut m = Machine::new();
    let h = open(&mut m, 'A', "w");
    assert_eq!(call(&mut m, WRITE, [h, BUFFER, 0xF000_0000]), Some(u32::MAX), "refused, and the call returns");
    assert_eq!(call(&mut m, WRITE, [h, BUFFER, 16]), Some(16), "the file is still good");
    assert_eq!(call(&mut m, WRITE, [h, BUFFER, 0xFFFF_FFF8]), Some(u32::MAX), "also when position and count wrap around");
}

/// The firmware's own memory pool lies behind the store. Files must never reach it, however many there are.
#[test]
fn a_full_store_leaves_the_firmwares_pool_alone() {
    let mut m = Machine::new();
    let pool = || (0xEE00_0000u32..0xEF00_0000).step_by(0x1_0000);
    for a in pool() { m.bus.write32(a, a ^ 0x5A5A_5A5A); }
    let files: Vec<char> = ('A'..='`').collect();              // 32 names that differ without regard to case
    let len = 0x8_0001;                                        // each takes 1 MiB
    let taken = files.iter().take_while(|&&f| put(&mut m, f, "w", 0, len)).count();
    let hit: Vec<u32> = pool().filter(|&a| m.bus.read32(a) != a ^ 0x5A5A_5A5A).collect();
    assert!(hit.is_empty(), "{taken} files of 1 MiB, over the firmware's memory at {:x?}", &hit[..hit.len().min(4)]);
    assert!((14..files.len()).contains(&taken), "{taken} files of 1 MiB");
    for &f in &files[..taken] { assert!(get(&mut m, f, len) == content(f, 0, len), "{f}"); }
}

/// A handle that is still open on a deleted file must not write into the file that comes in its place.
#[test]
fn a_handle_of_a_deleted_file_writes_nowhere() {
    let mut m = Machine::new();
    assert!(put(&mut m, 'A', "w", 0, 300));
    let h = open(&mut m, 'A', "a");
    remove(&mut m, 'A');
    assert!(put(&mut m, 'B', "w", 0, 300));
    m.bus.write_block(BUFFER, &[0xEE; 100]);
    call(&mut m, WRITE, [h, BUFFER, 100]).expect("write returns");
    assert_eq!(get(&mut m, 'B', 1000), content('B', 0, 300));
    assert_eq!(call(&mut m, CLOSE, [h, 0, 0]), Some(0), "it can still be closed");
}
