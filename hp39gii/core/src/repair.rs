// SPDX-License-Identifier: GPL-2.0-or-later
//! A saved state goes on with the runtime it was saved with. Those published before the thread switch was mended
//! (runtime/start.S, ctx_switch) can hang at any tick, so that one routine is mended in a state that is loaded.
//! Its last three instructions are "store sp; load sp; branch to the next instruction". The branch does nothing;
//! without it there is room for "interrupts off" in front, and no address changes.
//! And the redirects into that runtime have to be its own, see `redirects`.
use crate::state::W;
use crate::{redirects_in, REDIRECTS_1, RUNTIME_BASE};
use std::collections::HashMap;

/// The published runtimes: length of the code, its SHA-256, and the redirects into it. The runtime's variables come after
/// the code. When a page with another runtime is published, that one is added here.
const PUBLISHED: [(usize, &str, &str); 7] = [
    (14164, "273d856dcce8151e516adcd90ba3e7285fc8d56cbfeec2759d9b64a4ac033f48", include_str!("../runtime/published/build-2.txt")),   // build 2
    (14204, "851bdb25c6c9a859db092af234f67017129a86f1b206f3e21b643d71211823b3", include_str!("../runtime/published/build-3.txt")),   // build 3
    (14216, "2c94c49586ce02133d8dd68cbde14d27026d518d8f25192a104e5a4532796267", include_str!("../runtime/published/build-4.txt")),   // build 4
    (14380, "d1aafbee673dadea97320a67eb042b71179c1624c8f905b4e51ab018efe51cd2", include_str!("../runtime/published/build-5.txt")),   // builds 5 to 8
    (15128, "e5459b91875dc400ac7569e4a981fc0a4b2b0edfe52e22643bf40f10ffcd48e7", include_str!("../runtime/published/build-9.txt")),   // builds 9 and 10
    (15364, "52213f0f758dd680866e82fc89098438dfb22c0ba69d4cb302fdd01f52cb2195", include_str!("../runtime/redirects-1.txt")),   // builds 11 and 12
    (16088, "be8133477b8e8b3b3268c9fe99de8a2984dd69f8b97eebafad82118c06d440db", include_str!("../runtime/published/build-13.txt")),   // build 13, with the thread switch mended
];
const AT: u32 = RUNTIME_BASE + 0x150;
const OLD: [u32; 3] = [0xE580_D000, 0xE1A0_D001, 0xEAFF_FFFF];   // str sp, [r0]; mov sp, r1; b restore_context
const NEW: [u32; 3] = [0xE321_F0D3, 0xE580_D000, 0xE1A0_D001];   // msr cpsr_c, #0xD3; str sp, [r0]; mov sp, r1

/// Which published runtime is in `ram`, byte for byte (but for the three instructions, which may be mended already).
fn published(ram: &[u8]) -> Option<usize> {
    let base = RUNTIME_BASE as usize;
    let longest = PUBLISHED.iter().map(|p| p.0).max().unwrap();
    let mut code = ram[base..base + longest].to_vec();
    let switch = (AT - RUNTIME_BASE) as usize..(AT - RUNTIME_BASE) as usize + 12;
    let find = |code: &[u8]| PUBLISHED.iter().position(|(n, hash, _)| sha256(&code[..*n]) == *hash);
    if let Some(found) = find(&code) { return Some(found); }
    if code[switch.clone()] != bytes(NEW) { return None; }
    code[switch].copy_from_slice(&bytes(OLD));
    find(&code)
}
/// The redirects for a saved state with the runtime in `ram`; `own` are those it brings. Up to build 12 a state brought none,
/// and the page that read it used its own, which are wrong for any other runtime: calls landed in the middle of functions
/// and the calculator froze. Build 13 gave it those of builds 11 and 12, and saved them with it. So a published runtime gets the
/// redirects it was published with when the state brings none or those of another published runtime. Others stay.
pub fn redirects(ram: &[u8], own: Option<HashMap<u32, u32>>) -> HashMap<u32, u32> {
    match (published(ram), own) {
        (Some(found), None) => redirects_in(PUBLISHED[found].2),
        (Some(found), Some(own)) => if PUBLISHED.iter().any(|p| redirects_in(p.2) == own) { redirects_in(PUBLISHED[found].2) } else { own },
        (None, None) => redirects_in(REDIRECTS_1),
        (None, Some(own)) => own,
    }
}
/// Mend the runtime in `ram`, whose pages `pages` came from a saved state. Only one that is a published runtime byte for
/// byte, and only while nothing is stopped in the three instructions or holds an address in them; otherwise nothing changes.
pub fn runtime(ram: &mut [u8], pages: &[usize], cpu: &crate::cpu::Cpu) -> bool {
    let base = RUNTIME_BASE as usize;
    let at = AT as usize;
    if ram[at..at + 12] != bytes(OLD) { return false; }
    let Some(length) = published(ram).map(|found| PUBLISHED[found].0) else { return false };
    // An interrupted instruction's address is kept 4 further on, so the one behind the three counts as well.
    let inside = |b: &[u8]| (AT..=AT + 12).contains(&u32::from_le_bytes([b[0], b[1], b[2], b[3]]));
    let mut registers = W(Vec::new()); cpu.save(&mut registers);
    if registers.0.windows(4).any(inside) { return false; }
    let code = base..base + length;
    if pages.iter().any(|pg| (pg * 4096..pg * 4096 + 4096).step_by(4).any(|a| !code.contains(&a) && inside(&ram[a..a + 4]))) { return false; }
    ram[at..at + 12].copy_from_slice(&bytes(NEW));
    true
}
fn bytes(words: [u32; 3]) -> [u8; 12] { let mut b = [0; 12]; for (i, w) in words.iter().enumerate() { b[4 * i..4 * i + 4].copy_from_slice(&w.to_le_bytes()); } b }

fn sha256(data: &[u8]) -> String {
    // The constants are the first 32 bits of the fractions of the cube and square roots of the first primes.
    let primes: Vec<u128> = (2u128..312).filter(|n| (2..*n).all(|d| n % d != 0)).collect();
    let root = |n: u128, power: u32| { let (mut low, mut high) = (0u128, 1u128 << 40); while high - low > 1 { let mid = (low + high) / 2; if mid.pow(power) <= n << (32 * power) { low = mid } else { high = mid } } low as u32 };
    let k: Vec<u32> = primes.iter().map(|&p| root(p, 3)).collect();
    let mut h: Vec<u32> = primes[..8].iter().map(|&p| root(p, 2)).collect();
    let mut message = data.to_vec();
    message.push(0x80); while message.len() % 64 != 56 { message.push(0); }
    message.extend_from_slice(&(data.len() as u64 * 8).to_be_bytes());
    for block in message.chunks(64) {
        let mut w: Vec<u32> = block.chunks(4).map(|b| u32::from_be_bytes([b[0], b[1], b[2], b[3]])).collect();
        for i in 16..64 {
            let (a, b) = (w[i - 15], w[i - 2]);
            let (s0, s1) = (a.rotate_right(7) ^ a.rotate_right(18) ^ (a >> 3), b.rotate_right(17) ^ b.rotate_right(19) ^ (b >> 10));
            w.push(w[i - 16].wrapping_add(s0).wrapping_add(w[i - 7]).wrapping_add(s1));
        }
        let mut v = h.clone();
        for i in 0..64 {
            let (s1, choice) = (v[4].rotate_right(6) ^ v[4].rotate_right(11) ^ v[4].rotate_right(25), (v[4] & v[5]) ^ (!v[4] & v[6]));
            let t1 = v[7].wrapping_add(s1).wrapping_add(choice).wrapping_add(k[i]).wrapping_add(w[i]);
            let (s0, majority) = (v[0].rotate_right(2) ^ v[0].rotate_right(13) ^ v[0].rotate_right(22), (v[0] & v[1]) ^ (v[0] & v[2]) ^ (v[1] & v[2]));
            v.rotate_right(1);
            v[4] = v[4].wrapping_add(t1);
            v[0] = t1.wrapping_add(s0).wrapping_add(majority);
        }
        for (h, v) in h.iter_mut().zip(v) { *h = h.wrapping_add(v); }
    }
    h.iter().map(|v| format!("{v:08x}")).collect()
}
