// SPDX-License-Identifier: GPL-2.0-or-later
//! Probes for the first A32 `blx <imm>` with H = 1 that the firmware executes.
//!
//! `BLX(imm)` computes `target = Align(PC,4) + SignExtend(imm24:'00', 32) + (H << 1)`.
//! With H = 1 the target is two bytes above a word boundary, the prologue of a
//! Thumb function (the dispatcher the firmware's system calls go through). An
//! interpreter that drops H lands two bytes lower, in the middle of the previous
//! function, and the boot dies there. The call site is found by its encoding, not named by an address: the tests look for it instead of naming an address.
//!
//! Run with:
//! ```text
//! cargo test --offline --release -p prime-core --test svc_blx_probe -- --nocapture
//! cargo test --offline --release -p prime-core --test svc_blx_probe -- --ignored --nocapture
//! ```

use prime_core::{svc, Soc};
use std::path::PathBuf;

fn firmware() -> PathBuf {
    PathBuf::from(env!("CARGO_MANIFEST_DIR"))
        .join("../../firmware/armfir.elf")
}

fn boot() -> Option<Soc> {
    let path = firmware();
    let Ok(image) = std::fs::read(&path) else {
        panic!("HP files missing ({}): run `python3 tools/fetch-hp-files.py` (see the README)", path.display());
    };
    let mut soc = Soc::boot(&image).expect("firmware loads");
    soc.cpu.lenient = true;
    svc::reset();
    Some(soc)
}

/// Run to the first A32 `blx <imm>` with H = 1; returns its address, its word and the
/// target ARMv7 computes (the dispatcher's prologue).
fn run_to_call(soc: &mut Soc) -> (u32, u32, u32) {
    let mut steps = 0u64;
    while steps < 4_000_000 {
        let pc = soc.cpu.r[15];
        if !soc.cpu.thumb() && pc % 4 == 0 {
            let word = soc.cpu.bus.read32(pc);
            if word & 0xff00_0000 == 0xfb00_0000 {
                let off = ((((word & 0x00ff_ffff) << 8) as i32) >> 6) as i64;
                let target = (pc as i64 + 8 + off + 2) as u32;
                return (pc, word, target);
            }
        }
        if soc.step().is_err() {
            panic!("firmware faulted before reaching a blx with H = 1");
        }
        steps += 1;
    }
    panic!("no blx with H = 1 within {steps} steps");
}

/// Report (do not fail on) what the interpreter computes for this `blx`.
///
/// The H bit belongs to the decoder workstream; this probe exists so the number
/// stays visible in every test run and the evidence is reproducible.
#[test]
fn blx_reaches_the_dispatcher() {
    let Some(mut soc) = boot() else { return };
    let (blx_pc, _word, dispatcher) = run_to_call(&mut soc);
    let expected = dispatcher;

    soc.step().expect("blx executes");
    println!(
        "blx 0x{blx_pc:08x} (H=1) -> pc=0x{:08x} state={} | ARMv7 target 0x{expected:08x}",
        soc.cpu.r[15],
        if soc.cpu.thumb() { "thumb" } else { "arm" }
    );
    assert!(soc.cpu.thumb(), "BLX(imm) must switch to Thumb");
    if soc.cpu.r[15] != expected {
        println!(
            "  WALL: the H bit of BLX(imm) is dropped, so the dispatcher is entered at \
             0x{:08x} (its loop back edge) instead of its prologue",
            soc.cpu.r[15]
        );
    }
}

/// Strict version: fails until `BLX(imm)` adds `H << 1` to the target.
#[test]
#[ignore = "known decoder gap: BLX(imm) ignores the H bit (bit 24)"]
fn blx_h_bit_is_applied() {
    let Some(mut soc) = boot() else { return };
    let (_, _, dispatcher) = run_to_call(&mut soc);
    soc.step().expect("blx executes");
    assert_eq!(soc.cpu.r[15], dispatcher, "BLX(imm) must add H << 1");
}

/// Counterfactual: replay the run and, at the call, resume where ARMv7 says to.
///
/// If applying the H bit turns the 35k-instruction run into something much
/// longer, the wall is the decoder and not the service boundary.
#[test]
fn shadow_run_from_the_correct_entry() {
    let Some(mut soc) = boot() else { return };
    let (_, _, dispatcher) = run_to_call(&mut soc);
    soc.step().expect("blx executes");
    if soc.cpu.r[15] == dispatcher - 2 {
        // Re-enter the dispatcher at its prologue, exactly as a fixed decoder
        // would: only the pc changes, the registers the call set up stay.
        soc.cpu.r[15] = dispatcher;
    }
    let mut steps = 0u64;
    let mut fault = None;
    let mut tail: Vec<(u32, u32)> = Vec::new();
    while steps < 4_000_000 {
        let pc = soc.cpu.r[15] & if soc.cpu.thumb() { !1 } else { !3 };
        let op = if soc.cpu.thumb() {
            soc.cpu.bus.read16(pc) & 0xffff
        } else {
            soc.cpu.bus.read32(pc)
        };
        tail.push((pc, op));
        if tail.len() > 10 {
            tail.remove(0);
        }
        match soc.step() {
            Ok(()) => steps += 1,
            Err(err) => {
                fault = Some(err);
                break;
            }
        }
    }
    println!(
        "shadow run from 0x{dispatcher:08x}: {} instructions total, pc=0x{:08x} ({}), wall {:?}",
        soc.cpu.instructions,
        soc.cpu.r[15],
        if soc.cpu.thumb() { "thumb" } else { "arm" },
        fault
    );
    for (pc, op) in &tail {
        println!("  pc=0x{pc:08x} op=0x{op:08x}");
    }
    print!("{}", svc::report());
}
