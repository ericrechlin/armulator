// SPDX-License-Identifier: GPL-2.0-or-later
//! Firmware-path decode regression: run the real HP Prime firmware under the
//! plain interpreter and require that every instruction it reaches decodes.
//!
//! This is the decoder workstream's "no undecoded words on the execution path"
//! contract. It fails with the offending words and the instructions that led to
//! them, and it is skipped when the image is not checked out.

use prime_core::Soc;

/// Resolved against the crate root so the test does not depend on the cwd.
const IMAGE: &str = concat!(
    env!("CARGO_MANIFEST_DIR"),
    "/../../firmware/armfir.elf"
);
const MAX_STEPS: u64 = 4_000_000;

fn boot() -> Option<Soc> {
    let bytes = match std::fs::read(IMAGE) {
        Ok(bytes) => bytes,
        Err(err) => {
            panic!("HP files missing ({IMAGE}: {err}): run `python3 tools/fetch-hp-files.py` (see the README)");
        }
    };
    Some(Soc::boot(&bytes).expect("firmware image boots"))
}

#[test]
fn firmware_path_has_no_undecoded_words() {
    let Some(mut soc) = boot() else { return };
    soc.cpu.lenient = true;

    // A rolling window, so a derailment can be attributed to an instruction.
    let mut tail: Vec<(u32, u32, bool)> = Vec::new();
    let mut steps = 0u64;
    while steps < MAX_STEPS {
        let pc = soc.cpu.r[15];
        let thumb = soc.cpu.thumb();
        let op = if thumb {
            soc.cpu.bus.read16(pc) as u32
        } else {
            soc.cpu.bus.read32(pc) as u32
        };
        if tail.len() == 12 {
            tail.remove(0);
        }
        tail.push((pc, op, thumb));
        if soc.cpu.step().is_err() || !soc.cpu.skipped.is_empty() {
            break;
        }
        steps += 1;
    }

    if !soc.cpu.skipped.is_empty() {
        let mut listing = String::new();
        for (pc, op, thumb) in &tail {
            listing.push_str(&format!(
                "  {} pc={pc:08x} op={op:08x}\n",
                if *thumb { "t" } else { "A" }
            ));
        }
        let words: Vec<String> = soc
            .cpu
            .skipped
            .iter()
            .take(8)
            .map(|(pc, op)| format!("  pc=0x{pc:08x} op=0x{op:08x}"))
            .collect();
        panic!(
            "{} undecoded word(s) after {} instructions; last instructions:\n{}\nfirst skips:\n{}",
            soc.cpu.skipped.len(),
            soc.cpu.instructions,
            listing,
            words.join("\n")
        );
    }

    eprintln!(
        "firmware path clean: {} instructions, pc=0x{:08x}, {} state",
        soc.cpu.instructions,
        soc.cpu.r[15],
        if soc.cpu.thumb() { "thumb" } else { "arm" }
    );
}

/// The interworking bug that derailed the boot: A32 `blx <imm>` always enters
/// Thumb state and keeps an even LR, even though the target address is even.
#[test]
fn arm_blx_immediate_enters_thumb() {
    let Some(mut soc) = boot() else { return };
    // The first A32 `blx <imm>` the firmware executes (found by its encoding, not
    // by an address): word 0b1111_101H_<imm24>.
    let mut found = None;
    for _ in 0..10_000 {
        let pc = soc.cpu.r[15];
        if !soc.cpu.thumb() && pc % 4 == 0 {
            let word = soc.cpu.bus.read32(pc);
            if word & 0xfe00_0000 == 0xfa00_0000 {
                found = Some((pc, word));
                break;
            }
        }
        if soc.cpu.step().is_err() {
            break;
        }
    }
    let (pc, word) = found.expect("reached an ARM blx instruction");
    assert!(!soc.cpu.thumb(), "still executing A32 code before the blx");
    let imm = (((word & 0x00ff_ffff) << 8) as i32) >> 6; // sign-extended imm24:00
    let h = (word >> 24) & 1;
    let target = (pc as i32 + 8 + imm) as u32 + 2 * h;
    let return_address = pc.wrapping_add(4);
    soc.cpu.step().expect("blx decodes");
    assert!(soc.cpu.thumb(), "A32 blx <imm> always enters Thumb state");
    assert_eq!(soc.cpu.r[14], return_address, "LR keeps the even A32 address");
    assert_eq!(soc.cpu.r[15] & !1, target & !1, "target is the Thumb code the instruction names");
}
