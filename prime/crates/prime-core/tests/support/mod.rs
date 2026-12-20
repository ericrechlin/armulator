// SPDX-License-Identifier: GPL-2.0-or-later
//! Shared helpers for this plan's integration tests (see the plan's
//! "Test support" section): the firmware fixture, DRAM scratch slots, and a
//! direct `svc::dispatch` call path that bypasses the BESTA gate return.
//!
//! Each test binary picks the subset it needs, so unused helpers here are
//! expected, not bit rot.

// A test binary that only boots never calls `call`/`write_utf16`/… — fine.
#![allow(dead_code)]

use std::path::PathBuf;

/// Serialises tests that touch the service layer: its accounting is
/// process-global, so two boots must not interleave their counters.
pub static SERIAL: std::sync::Mutex<()> = std::sync::Mutex::new(());

/// The firmware every test boots: HP's file, unpacked by `tools/fetch-hp-files.py`
/// (it is not in the repository).
pub fn firmware_path() -> std::path::PathBuf {
    PathBuf::from(env!("CARGO_MANIFEST_DIR")).join("../../firmware/armfir.elf")
}

/// Boot the firmware. Fails with a message that says what to run when HP's files
/// have not been unpacked, instead of skipping the test.
pub fn boot() -> Option<prime_core::Soc> {
    let path = firmware_path();
    let bytes = std::fs::read(&path).unwrap_or_else(|err| {
        panic!(
            "HP files missing ({}: {err}): run `python3 tools/fetch-hp-files.py` (see the README)",
            path.display()
        )
    });
    Some(prime_core::Soc::boot(&bytes).unwrap_or_else(|err| panic!("cannot boot {}: {err}", path.display())))
}

/// The calculator's two disks, `workspace/A` (HP's files, unpacked by
/// `tools/fetch-hp-files.py`) and `workspace/C` (empty: the firmware fills it in).
pub fn workspace() -> std::path::PathBuf {
    let dir = PathBuf::from(env!("CARGO_MANIFEST_DIR")).join("../../workspace");
    assert!(
        dir.join("A/WINDOW/SYSTEM/SDKLIB.DLL").is_file(),
        "HP files missing (no {}/A): run `python3 tools/fetch-hp-files.py` (see the README)",
        dir.display()
    );
    std::fs::create_dir_all(dir.join("C")).unwrap();
    dir
}

/// DRAM scratch for a guest struct: `bus.base + 0x8000 + 0x40 * slot`.
pub fn scratch(soc: &prime_core::Soc, slot: u32) -> u32 {
    soc.cpu.bus.base + 0x8000 + 0x40 * slot
}

/// Call service `number` with `r0..r3` through `svc::dispatch`, return `r0`.
///
/// The `pc` passed to the dispatcher is 0 — below its `pc < 8` veneer guard,
/// so the gate-return path does not fire and the caller keeps control of the
/// machine. `sp` points at a scratch slot, so 5th-and-later arguments (which
/// the dispatcher reads above the frame) land in known DRAM.
pub fn call(soc: &mut prime_core::Soc, number: u32, args: [u32; 4]) -> u32 {
    soc.cpu.r[0] = args[0];
    soc.cpu.r[1] = args[1];
    soc.cpu.r[2] = args[2];
    soc.cpu.r[3] = args[3];
    soc.cpu.r[13] = scratch(soc, 15);
    prime_core::svc::dispatch(&mut soc.cpu, 0, number)
}

/// UTF-16LE encode `text` into a DRAM scratch slot, return its guest address.
///
/// The string is NUL-terminated (`u16 0`), because the UTF-16
/// service arguments are C wide strings.
pub fn write_utf16(soc: &mut prime_core::Soc, slot: u32, text: &str) -> u32 {
    let addr = scratch(soc, slot);
    let mut off = 0u32;
    for unit in text.encode_utf16() {
        soc.cpu.bus.write16(addr + off, unit as u32);
        off += 2;
    }
    soc.cpu.bus.write16(addr + off, 0);
    addr
}

/// Read a NUL-terminated guest string, bounded by `max` bytes.
///
/// Reads the DRAM window directly (as the wasm crate's `prime_peek32` does):
/// `Bus::read8` needs `&mut` for its MMIO bookkeeping, and a test reading
/// back data it just wrote must not create device traffic.
pub fn read_cstr(soc: &prime_core::Soc, addr: u32, max: usize) -> String {
    if addr == 0 {
        return String::new();
    }
    let base = soc.cpu.bus.base;
    let ram = &soc.cpu.bus.ram;
    let mut out = String::new();
    for i in 0..max {
        let off = addr.wrapping_add(i as u32).wrapping_sub(base) as usize;
        if off >= ram.len() {
            break;
        }
        let b = ram[off];
        if b == 0 {
            break;
        }
        out.push(b as char);
    }
    out
}

/// SHA-256 of `data` as lower-case hex (FIPS 180-4; there is no hash crate in
/// the offline build).
pub fn sha256_hex(data: &[u8]) -> String {
    const K: [u32; 64] = [
        0x428a2f98, 0x71374491, 0xb5c0fbcf, 0xe9b5dba5, 0x3956c25b, 0x59f111f1, 0x923f82a4, 0xab1c5ed5,
        0xd807aa98, 0x12835b01, 0x243185be, 0x550c7dc3, 0x72be5d74, 0x80deb1fe, 0x9bdc06a7, 0xc19bf174,
        0xe49b69c1, 0xefbe4786, 0x0fc19dc6, 0x240ca1cc, 0x2de92c6f, 0x4a7484aa, 0x5cb0a9dc, 0x76f988da,
        0x983e5152, 0xa831c66d, 0xb00327c8, 0xbf597fc7, 0xc6e00bf3, 0xd5a79147, 0x06ca6351, 0x14292967,
        0x27b70a85, 0x2e1b2138, 0x4d2c6dfc, 0x53380d13, 0x650a7354, 0x766a0abb, 0x81c2c92e, 0x92722c85,
        0xa2bfe8a1, 0xa81a664b, 0xc24b8b70, 0xc76c51a3, 0xd192e819, 0xd6990624, 0xf40e3585, 0x106aa070,
        0x19a4c116, 0x1e376c08, 0x2748774c, 0x34b0bcb5, 0x391c0cb3, 0x4ed8aa4a, 0x5b9cca4f, 0x682e6ff3,
        0x748f82ee, 0x78a5636f, 0x84c87814, 0x8cc70208, 0x90befffa, 0xa4506ceb, 0xbef9a3f7, 0xc67178f2,
    ];
    let mut h: [u32; 8] = [
        0x6a09e667, 0xbb67ae85, 0x3c6ef372, 0xa54ff53a, 0x510e527f, 0x9b05688c, 0x1f83d9ab, 0x5be0cd19,
    ];
    let mut message = data.to_vec();
    message.push(0x80);
    while message.len() % 64 != 56 {
        message.push(0);
    }
    message.extend((data.len() as u64 * 8).to_be_bytes());
    for block in message.chunks(64) {
        let mut w = [0u32; 64];
        for (i, word) in block.chunks(4).enumerate() {
            w[i] = u32::from_be_bytes(word.try_into().unwrap());
        }
        for i in 16..64 {
            let s0 = w[i - 15].rotate_right(7) ^ w[i - 15].rotate_right(18) ^ (w[i - 15] >> 3);
            let s1 = w[i - 2].rotate_right(17) ^ w[i - 2].rotate_right(19) ^ (w[i - 2] >> 10);
            w[i] = w[i - 16].wrapping_add(s0).wrapping_add(w[i - 7]).wrapping_add(s1);
        }
        let mut v = h;
        for i in 0..64 {
            let s1 = v[4].rotate_right(6) ^ v[4].rotate_right(11) ^ v[4].rotate_right(25);
            let ch = (v[4] & v[5]) ^ (!v[4] & v[6]);
            let t1 = v[7].wrapping_add(s1).wrapping_add(ch).wrapping_add(K[i]).wrapping_add(w[i]);
            let s0 = v[0].rotate_right(2) ^ v[0].rotate_right(13) ^ v[0].rotate_right(22);
            let maj = (v[0] & v[1]) ^ (v[0] & v[2]) ^ (v[1] & v[2]);
            let t2 = s0.wrapping_add(maj);
            v = [t1.wrapping_add(t2), v[0], v[1], v[2], v[3].wrapping_add(t1), v[4], v[5], v[6]];
        }
        for i in 0..8 {
            h[i] = h[i].wrapping_add(v[i]);
        }
    }
    h.iter().map(|word| format!("{word:08x}")).collect()
}

/// Take a calculator that has just started on an empty `C:` through its first-run
/// questions (slide the language list to English, press OK four times), so a test
/// can begin at the Home screen with settings in place, as a used calculator would.
pub fn finish_first_run(soc: &mut prime_core::Soc, steps_per_tick: u32) {
    use prime_core::svc::{self, TouchPhase};
    let run = |soc: &mut prime_core::Soc, ms: u64| {
        soc.run(ms * 1000 * steps_per_tick as u64 / 80);
    };
    let touch = |soc: &mut prime_core::Soc, path: &[(u16, u16)]| {
        let last = path[path.len() - 1];
        for (i, &(x, y)) in path.iter().enumerate() {
            let phase = if i == 0 { TouchPhase::Begin } else { TouchPhase::Move };
            assert!(svc::queue_touch_events(&[(0, x, y, phase)]));
            run(soc, 30);
        }
        assert!(svc::queue_touch_events(&[(0, last.0, last.1, TouchPhase::End)]));
        run(soc, 100);
    };
    run(soc, 3_000);
    let slide: Vec<_> = (0..=10).map(|i| (160 + 15 * i, 120)).collect();
    touch(soc, &slide);
    run(soc, 1_000);
    for _ in 0..4 {
        touch(soc, &[(295, 230)]);
        run(soc, 1_000);
    }
}

/// What a boot of HP's firmware measures. The numbers describe the firmware, not the
/// emulator; the SHA-256 of the file is checked first so a different file stops the
/// test instead of failing it with numbers that mean nothing.
pub struct Measurements {
    /// Calls of `lmalloc` (the busiest service) and all retired service calls at 4M steps.
    pub lmalloc_at_4m: u64,
    pub svc_total_at_4m: u64,
    /// Mapped device reads and writes in the first 4M steps.
    pub mmio_reads_at_4m: u64,
    pub mmio_writes_at_4m: u64,
    /// Timer-block reads between steps 2M and 4M.
    pub timer_reads_2m_to_4m: u64,
}

pub fn measurements() -> Measurements {
    let path = firmware_path();
    let bytes = std::fs::read(&path).unwrap_or_else(|err| {
        panic!("HP files missing ({}: {err}): run `python3 tools/fetch-hp-files.py`", path.display())
    });
    let sha = sha256_hex(&bytes);
    assert_eq!(
        sha, "ad9779ff72db39fe4e9977ce7c4324f39aad1bb00c849c0aab067dc5bfc2fb39",
        "this is not the firmware file the measurements were taken with: run `python3 tools/fetch-hp-files.py --force`"
    );
    Measurements {
        lmalloc_at_4m: 736,
        svc_total_at_4m: 1_898,
        mmio_reads_at_4m: 64,
        mmio_writes_at_4m: 3,
        timer_reads_2m_to_4m: 41,
    }
}
