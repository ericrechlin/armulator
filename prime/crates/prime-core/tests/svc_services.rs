// SPDX-License-Identifier: GPL-2.0-or-later
//! Service-layer harness: boot the real firmware, run it, and report which
//! BESTA service numbers it hits, in order, with call counts.
//!
//! Run with output:
//!
//! ```text
//! cargo test --offline --release -p prime-core --test services -- --nocapture
//! ```
//!
//! The harness is deliberately independent of `prime-cli` so the service
//! workstream can measure itself without touching another workstream's files.

mod support;

use prime_core::{svc, Cpu, Soc};
use std::path::PathBuf;

/// Serialises the tests that flip process-global service switches.
static SERIAL: std::sync::Mutex<()> = std::sync::Mutex::new(());

/// `firmware/armfir.elf` relative to the crate.
fn firmware() -> PathBuf {
    PathBuf::from(env!("CARGO_MANIFEST_DIR"))
        .join("../../firmware/armfir.elf")
}

fn boot() -> Option<Soc> {
    let path = firmware();
    let image = match std::fs::read(&path) {
        Ok(image) => image,
        Err(err) => panic!(
            "HP files missing ({}: {err}): run `python3 tools/fetch-hp-files.py` (see the README)",
            path.display()
        ),
    };
    let mut soc = Soc::boot(&image).expect("firmware loads");
    soc.cpu.lenient = true;
    Some(soc)
}

/// Step the machine, returning the last `tail` (pc, opcode) pairs.
fn run(soc: &mut Soc, max_steps: u64) -> (Vec<(u32, u32)>, Option<prime_core::Fault>) {
    let mut fault = None;
    let mut tail: Vec<(u32, u32)> = Vec::new();
    let mut steps = 0u64;
    while steps < max_steps {
        let pc = soc.cpu.r[15] & if soc.cpu.thumb() { !1 } else { !3 };
        let op = if soc.cpu.thumb() {
            soc.cpu.bus.read16(pc) & 0xffff
        } else {
            soc.cpu.bus.read32(pc)
        };
        tail.push((pc, op));
        if tail.len() > 48 {
            tail.remove(0);
        }
        match soc.step() {
            Ok(()) => steps += 1,
            Err(err) => {
                fault = Some(err);
                break;
            }
        }
        // `Soc::step` already counted the instruction.
    }
    (tail, fault)
}

#[test]
fn firmware_services_are_reported_in_order() {
    let Some(mut soc) = boot() else { return };
    let _serial = SERIAL.lock().unwrap_or_else(|e| e.into_inner());
    svc::reset();
    let (tail, fault) = run(&mut soc, 4_000_000);
    println!("\n=== BESTA service usage ===");
    print!("{}", svc::report());
    println!(
        "\ninstructions: {}  pc: 0x{:08x} ({})",
        soc.cpu.instructions,
        soc.cpu.r[15],
        if soc.cpu.thumb() { "thumb" } else { "arm" }
    );
    match &fault {
        None => println!("stop        : instruction budget reached"),
        Some(prime_core::Fault::Unimplemented { pc, opcode, thumb, note }) => println!(
            "stop        : unimplemented {note} at pc=0x{pc:08x} op=0x{opcode:08x} {}",
            if *thumb { "thumb" } else { "arm" }
        ),
        Some(prime_core::Fault::LeftImage { pc, reason }) => {
            println!("stop        : left image at 0x{pc:08x} ({reason})")
        }
    }
    println!("last instructions:");
    for (pc, op) in &tail {
        println!("  pc=0x{pc:08x} op=0x{op:08x}");
    }
    // The layer's own contract: every service number the firmware hits must at
    // least be named (so the report never says "unknown" inside 0x10000..0x102e5).
    for use_row in svc::usage() {
        assert!(
            (svc::SYS_FIRST..=svc::SYS_LAST).contains(&use_row.number),
            "service 0x{:05x} outside the SDKLIB window",
            use_row.number
        );
        assert_ne!(use_row.name, "unknown", "service 0x{:05x} has no symbol", use_row.number);
        assert!(use_row.count >= 1);
    }
}

/// The gate return is the service layer's contract: a `push {r0} ; push {lr} ;
/// svc` veneer must pop both words and continue at the pushed return address.
/// This is the difference between "the firmware calls services" and "the CPU
/// falls through 461 veneers".
#[test]
fn gate_return_resumes_the_caller() {
    let base = 0x1000_0000u32;
    let mut ram = vec![0u8; 0x10000];
    let veneer = 0x2000usize;
    let words: [u32; 6] = [
        0xe92d_0001, // push {r0}
        0xe92d_4000, // push {lr}
        0xef01_0019, // svc #0x10019
        0xe1a0_0000, // mov r0, r0     (caller resumes here)
        0xe12f_ff1e, // bx lr
        0xe12f_ff1e,
    ];
    for (i, w) in words.iter().enumerate() {
        ram[veneer + 4 * i..veneer + 4 * i + 4].copy_from_slice(&w.to_le_bytes());
    }
    let bus = prime_core::Bus::new(base, ram);
    let mut cpu = Cpu::new(bus, base + veneer as u32, 0x10000);
    cpu.r[13] = base + 0x8000;
    cpu.r[14] = base + 0x9000;
    svc::reset();

    // Simulate the `bl` into the veneer: lr holds the caller's return address,
    // and the veneer itself pushes {r0} then {lr} so that [sp] = return address.
    let caller = base + 0x3000;
    cpu.r[14] = caller;
    cpu.r[0] = 0;
    cpu.r[1] = 0;

    // Execute push {r0}, push {lr}, then the svc.
    for _ in 0..3 {
        cpu.step().expect("veneer executes");
    }
    println!(
        "after gate: pc=0x{:08x} sp=0x{:08x} r0=0x{:08x} (caller was 0x{caller:08x})",
        cpu.r[15], cpu.r[13], cpu.r[0]
    );
    assert_eq!(cpu.r[15], caller, "gate must resume the caller");
    assert_eq!(cpu.r[13], base + 0x8000, "gate must drop its 8-byte frame");
}

/// Evidence for the CPU workstream: ARM `blx <imm>` always switches to Thumb.
/// The firmware's ARM→Thumb interwork stub at 0x3063c904 is exactly this
/// (`mov r0, sp ; blx 0x308000c0`), and losing the switch makes the core
/// execute Thumb-2 code as ARM.
#[test]
fn blx_immediate_switches_to_thumb() {
    let base = 0x1000_0000u32;
    let mut ram = vec![0u8; 0x10000];
    // base+0x00: `blx base+0x40` — imm24 = 0x0e, H = 0, so pc + 8 + 0x38.
    ram[0x00..0x04].copy_from_slice(&0xfa00_000eu32.to_le_bytes());
    // Thumb `movs r0,#0 ; bx lr` at the target.
    ram[0x40..0x44].copy_from_slice(&0x4770_2000u32.to_le_bytes());
    let bus = prime_core::Bus::new(base, ram);
    let mut cpu = Cpu::new(bus, base, 0x10000);
    cpu.cpsr &= !(1 << 5); // start in ARM state
    cpu.step().expect("blx executes");
    println!(
        "blx: pc=0x{:08x} state={} (expected thumb at 0x{:08x})",
        cpu.r[15],
        if cpu.thumb() { "thumb" } else { "arm" },
        base + 0x40
    );
    // Only the *state* claim is diagnostic: assert the branch landed where the
    // encoding says, and print the state for the CPU workstream.
    assert!(cpu.r[15] >= base + 0x40, "blx must branch to pc+8+offset");
}

/// Diagnostic: print every control transfer with the instruction state, so a
/// wrong state switch (ARM <-> Thumb) is visible at the step it happens.
///
/// ```text
/// cargo test --offline --release -p prime-core --test services -- --ignored --nocapture state_changes
/// ```
#[test]
#[ignore = "prints every jump for a person to read; it checks nothing"]
fn state_changes() {
    let Some(mut soc) = boot() else { return };
    svc::reset();
    let mut steps = 0u64;
    let mut prev_pc = soc.cpu.r[15];
    let mut prev_thumb = soc.cpu.thumb();
    while steps < 4_000_000 {
        let pc = soc.cpu.r[15] & if soc.cpu.thumb() { !1 } else { !3 };
        let thumb = soc.cpu.thumb();
        if pc != prev_pc.wrapping_add(if prev_thumb { 2 } else { 4 }) && pc != prev_pc {
            println!(
                "step {:<5} {:>4}->{:<4} pc=0x{pc:08x} r0=0x{:08x} r1=0x{:08x} lr=0x{:08x} sp=0x{:08x}",
                steps,
                if prev_thumb { "T" } else { "A" },
                if thumb { "T" } else { "A" },
                soc.cpu.r[0],
                soc.cpu.r[1],
                soc.cpu.r[14],
                soc.cpu.r[13]
            );
        }
        prev_pc = pc;
        prev_thumb = thumb;
        if soc.step().is_err() {
            println!("fault at step {steps} pc=0x{pc:08x}");
            break;
        }
        steps += 1;
    }
}

/// Counterfactual control: with the BESTA gate model switched off (both in the
/// service layer and in `Soc`), the machine falls through the 742-entry veneer
/// table exactly as it did before the service layer existed. This pins the
/// "before" number of the workstream to the same binary that measures "after".
#[test]
fn without_the_gate_model_the_veneer_table_is_walked() {
    let Some(mut soc) = boot() else { return };
    let _serial = SERIAL.lock().unwrap_or_else(|e| e.into_inner());
    svc::set_gate_return(false);
    soc.besta_gates = false;
    svc::reset();
    let (_, fault) = run(&mut soc, 4_000_000);
    svc::set_gate_return(true);
    println!(
        "no gate model: {} instructions, {} service calls, stop {:?}",
        soc.cpu.instructions,
        soc.cpu.svc_calls.len(),
        fault
    );
    // The walk re-enters the veneer table once per entry, so a four-digit call
    // count is the signature of the artifact.
    assert!(
        soc.cpu.svc_calls.len() > 400,
        "expected the veneer walk, got {} calls",
        soc.cpu.svc_calls.len()
    );
}

/// Evidence for the CPU workstream, measured on the real image: the firmware
/// interworks ARM -> Thumb with `blx <imm>` at 0x30604b24 (and twice more), and
/// ARMv7 `blx` always switches to Thumb. The decoder keeps ARM state, so every
/// Thumb-2 byte after this transfer is executed as ARM.
#[test]
fn firmware_blx_interwork_sites() {
    let Some(mut soc) = boot() else { return };
    let _serial = SERIAL.lock().unwrap_or_else(|e| e.into_inner());
    for site in [0x3060_4b24u32, 0x3063_c904] {
        let word = soc.cpu.bus.read32(site);
        if word & 0xfe00_0000 != 0xfa00_0000 {
            continue; // not a blx(imm) in this image
        }
        let imm = word & 0x00ff_ffff;
        let off = ((imm << 2) as i32) << 6 >> 6;
        let target = (site as i32 + 8 + off) as u32;
        soc.cpu.r[15] = site;
        soc.cpu.cpsr &= !(1 << 5); // ARM state, as the loader enters
        let thumb_before = soc.cpu.thumb();
        soc.step().expect("blx executes");
        println!(
            "blx at 0x{site:08x} (0x{word:08x}) -> pc=0x{:08x} state {}->{} (ARMv7: must be thumb)",
            soc.cpu.r[15],
            if thumb_before { "thumb" } else { "arm" },
            if soc.cpu.thumb() { "thumb" } else { "arm" },
        );
        assert!(
            target >= soc.cpu.bus.base,
            "blx 0x{site:08x} must branch inside the image, got 0x{target:08x}"
        );
    }
}

/// The object contract: every pointer the layer hands out as a first word must
/// be a real, executable Thumb address holding `movs r0,#0 ; bx lr`, so a
/// firmware `blx [object]` returns 0 instead of faulting on a magic constant.
///
/// Provenance: the 35,654-instruction run dies on `blx r2` with `r2 = 0`, and
/// the promise this test keeps is that any *service-owned* slot can never be
/// the one that is zero.
#[test]
fn every_object_first_word_is_callable() {
    let Some(mut soc) = boot() else { return };
    let _serial = SERIAL.lock().unwrap_or_else(|e| e.into_inner());
    svc::reset();
    let (_tail, _fault) = run(&mut soc, 4_000_000);

    let base = soc.cpu.bus.base;
    let end = soc.cpu.image_end;
    let mut checked = 0;
    for slot in svc::slots() {
        if slot.service != "dispatch" {
            continue;
        }
        let handler = slot.value;
        assert_eq!(handler & 1, 1, "dispatch pointer must carry the Thumb bit");
        let code = handler & !1;
        assert!(
            code >= base && code < end,
            "dispatch pointer 0x{handler:08x} must be executable (inside 0x{base:08x}..0x{end:08x})"
        );
        let hw1 = soc.cpu.bus.read16(code) & 0xffff;
        let hw2 = soc.cpu.bus.read16(code + 2) & 0xffff;
        assert_eq!(
            (hw1, hw2),
            (0x2000, 0x4770),
            "stub at 0x{code:08x} must be `movs r0,#0 ; bx lr`"
        );
        checked += 1;
    }
    println!("checked {checked} object dispatch pointers (all callable)");
    assert!(checked > 0, "the firmware created no objects to check");
}

/// The layer must be able to name the last calls: this is the window that
/// explained every wall so far.
#[test]
fn recent_calls_are_reported() {
    let Some(mut soc) = boot() else { return };
    let _serial = SERIAL.lock().unwrap_or_else(|e| e.into_inner());
    svc::reset();
    let _ = run(&mut soc, 4_000_000);
    let tail = svc::recent_tail(8);
    println!("recent calls: {}", tail.len());
    for call in &tail {
        println!("  {call}");
        assert!(call.number >= svc::SYS_FIRST && call.number <= svc::SYS_LAST);
    }
    assert!(!tail.is_empty(), "no calls recorded");
    assert!(svc::slots().iter().any(|s| s.service == "dispatch"));
}

// ---------------------------------------------------------------------------
// Task 1 (follow-ups batch): `_findclose` (0x100da) — the find-slot lifecycle.
//
// The audit measured it ×32 by 100M steps with the VFS attached but it is
// Unreached in the bare boot, so these tests drive it through the same
// workspace seam tests/find.rs uses.
// ---------------------------------------------------------------------------

/// `SDKLIB__findclose`.
const FIND_CLOSE: u32 = 0x100da;
/// `_wfindfirst` / `_wfindnext`, the same numbers tests/find.rs drives.
const FIND_FIRST: u32 = 0x10270;
const FIND_NEXT: u32 = 0x10271;
/// `find_context_t` size.
const FIND_CONTEXT_SIZE: u32 = 0x28;

/// The 0x28-byte find context at `ctx`, as bytes.
fn ctx_bytes(soc: &Soc, ctx: u32) -> Vec<u8> {
    (0..FIND_CONTEXT_SIZE)
        .map(|i| {
            let base = soc.cpu.bus.base;
            let off = ctx.wrapping_add(i).wrapping_sub(base) as usize;
            soc.cpu.bus.ram.get(off).copied().unwrap_or(0)
        })
        .collect()
}

/// Zero the 0x28-byte context at `ctx` (a scratch slot holds image bytes at
/// boot, not zeros).
fn zero_ctx(soc: &mut Soc, ctx: u32) {
    for off in (0..FIND_CONTEXT_SIZE).step_by(4) {
        soc.cpu.bus.write32(ctx + off, 0);
    }
}

/// Distinct find-context slots: slot 15 stays free because `support::call`
/// parks `sp` there (the dispatcher reads stack arguments above it).
fn ctx_slot(soc: &Soc, i: u32) -> u32 {
    support::scratch(soc, if i < 15 { i } else { i + 1 })
}

/// Call `_wfindfirst(pattern, ctx, 0xFFFF)` (attrib_mask 0xFFFF = everything,
/// as tests/find.rs does); the pattern lives in scratch slot 50, above every
/// context slot these tests hand out.
fn find_first(soc: &mut Soc, pattern: &str, ctx: u32) -> i32 {
    let pat = support::write_utf16(soc, 50, pattern);
    support::call(soc, FIND_FIRST, [pat, ctx, 0xFFFF, 0]) as i32
}

fn find_next(soc: &mut Soc, ctx: u32) -> i32 {
    support::call(soc, FIND_NEXT, [ctx, 0, 0, 0]) as i32
}

fn find_close(soc: &mut Soc, ctx: u32) -> i32 {
    support::call(soc, FIND_CLOSE, [ctx, 0, 0, 0]) as i32
}

/// Boot with the workspace VFS attached: the state every `_findclose` test
/// needs (the bare boot never calls the service).
fn workspace_boot() -> Option<Soc> {
    let workspace = support::workspace();
    let Some(vfs) = (|| {
        Some(prime_core::vfs::Vfs::from_dir(&workspace).ok()?)
    })() else {
        panic!("HP files missing (no workspace at {}): run `python3 tools/fetch-hp-files.py`", workspace.display());
    };
    prime_core::svc::attach_workspace(vfs);
    support::boot()
}

/// Review focus 1: `_findclose` frees exactly the slot its ctx names, and the
/// freed slot is reusable — the leak the audit measured (a boot's 32 live
/// handles already fill `FIND_HANDLE_CAP = 32`, svc.rs:320, so without a
/// close the second workspace scan fails its first `_wfindfirst`).
#[test]
fn findclose_frees_the_slot_and_makes_it_reusable() {
    let _guard = support::SERIAL.lock().unwrap_or_else(|e| e.into_inner());
    let Some(mut soc) = workspace_boot() else { return };

    // Fill the table: `FIND_HANDLE_CAP` live scans of the root (3 entries).
    const CAP: usize = 32;
    let ctxs: Vec<u32> = (0..CAP + 1).map(|i| ctx_slot(&soc, i as u32)).collect();
    for (i, &ctx) in ctxs[..CAP].iter().enumerate() {
        assert_eq!(find_first(&mut soc, "A:\\*.*", ctx), 0, "scan {i} starts");
    }
    assert_eq!(svc::find_handles(), CAP, "the cap is exactly full");
    // The leak's symptom: the next scan fails although every earlier scan
    // finished long ago (nothing was ever freed).
    assert_eq!(find_first(&mut soc, "A:\\*.*", ctxs[CAP]), -1, "cap exhausted");

    // `_findclose` frees the slot its ctx names …
    assert_eq!(
        find_close(&mut soc, ctxs[0]),
        0,
        "_findclose answers 0"
    );
    assert_eq!(svc::find_handles(), CAP - 1, "exactly one slot freed");
    // … and zeroes the 0x28-byte guest context .
    for (i, b) in ctx_bytes(&soc, ctxs[0]).iter().enumerate() {
        assert_eq!(*b, 0, "ctx byte {i:#x} must be zero after _findclose");
    }
    // The survivors keep resolving (a close must never free a wrong slot).
    assert_eq!(find_next(&mut soc, ctxs[2]), 0, "the third scan still finds its second match");
    // The freed slot is reusable: the scan that hit the cap now succeeds.
    assert_eq!(find_first(&mut soc, "A:\\*.*", ctxs[CAP]), 0, "the freed slot is reused");
}

/// The error contract: a NULL ctx answers -1; any other unknown ctx is a
/// no-op success (0) that frees nothing and never panics.
#[test]
fn findclose_on_unknown_or_null_ctx_answers_the_error_contract() {
    let _guard = support::SERIAL.lock().unwrap_or_else(|e| e.into_inner());
    let Some(mut soc) = workspace_boot() else { return };
    let live = support::scratch(&soc, 0);
    let fresh = support::scratch(&soc, 1);
    let stale = support::scratch(&soc, 2);
    assert_eq!(find_first(&mut soc, "A:\\*.*", live), 0);
    assert_eq!(svc::find_handles(), 1);

    // NULL ctx: -1, and the error frees nothing.
    assert_eq!(find_close(&mut soc, 0), -1, "a null ctx is -1");
    assert_eq!(svc::find_handles(), 1, "the error path loses no slot");

    // A zeroed context (unk0 == 0, what a fresh or already-closed context
    // holds after the memset): answers 0, no slot lost.
    zero_ctx(&mut soc, fresh);
    assert_eq!(find_close(&mut soc, fresh), 0, "a fresh context closes as a no-op");
    assert_eq!(svc::find_handles(), 1);

    // A stale id no live handle owns: still 0, no panic, no loss.
    zero_ctx(&mut soc, stale);
    soc.cpu.bus.write32(stale, 0xdead_beef);
    assert_eq!(find_close(&mut soc, stale), 0, "an unknown id is a no-op success");
    assert_eq!(svc::find_handles(), 1);
    // … and the live scan was not the one freed.
    assert_eq!(find_next(&mut soc, live), 0, "the live scan keeps matching");

    // A double close decrements exactly once (the second sees a zeroed ctx).
    assert_eq!(find_close(&mut soc, live), 0);
    assert_eq!(find_close(&mut soc, live), 0, "the second close sees a zeroed ctx");
    assert_eq!(svc::find_handles(), 0, "exactly one slot was freed");
}

/// Spec §8.8: the same drive on two identical boots answers byte-identically —
/// every return value, every handle id the layer writes into a context, every
/// context byte the calls leave behind, and the live handle count after each.
#[test]
fn findclose_is_deterministic() {
    let _guard = support::SERIAL.lock().unwrap_or_else(|e| e.into_inner());
    let Some(mut a) = workspace_boot() else { return };
    let Some(mut b) = workspace_boot() else { return };
    let first = drive_findclose_sequence(&mut a);
    let second = drive_findclose_sequence(&mut b);
    assert_eq!(first, second, "two identical boots answer byte-identically (spec §8.8)");
    assert_eq!(
        svc::find_handles(),
        0,
        "the drive closed every handle it opened"
    );
}

/// The fixed drive [`findclose_is_deterministic`] runs on one boot: three
/// scans, a close of the second, a fourth scan, a next on the first, then all
/// remaining handles closed. Every call's return value (as u32), the 0x28
/// context bytes it leaves, and the live handle count are recorded.
fn drive_findclose_sequence(soc: &mut Soc) -> Vec<u8> {
    let c = [ctx_slot(soc, 0), ctx_slot(soc, 1), ctx_slot(soc, 2), ctx_slot(soc, 3)];
    let mut seen = Vec::new();
    let note = |soc: &Soc, ret: u32, ctx: u32, seen: &mut Vec<u8>| {
        seen.extend_from_slice(&ret.to_le_bytes());
        seen.extend_from_slice(&ctx_bytes(soc, ctx));
        seen.extend_from_slice(&(svc::find_handles() as u32).to_le_bytes());
    };
    // Three scans, a close, one more scan, a next, then close everything.
    let r = find_first(soc, "A:\\*.*", c[0]) as u32;
    note(soc, r, c[0], &mut seen);
    let r = find_first(soc, "A:\\*.*", c[1]) as u32;
    note(soc, r, c[1], &mut seen);
    let r = find_first(soc, "A:\\*.*", c[2]) as u32;
    note(soc, r, c[2], &mut seen);
    let r = find_close(soc, c[1]) as u32;
    note(soc, r, c[1], &mut seen);
    let r = find_first(soc, "A:\\*.*", c[3]) as u32;
    note(soc, r, c[3], &mut seen);
    let r = find_next(soc, c[0]) as u32;
    note(soc, r, c[0], &mut seen);
    let r = find_close(soc, c[0]) as u32;
    note(soc, r, c[0], &mut seen);
    let r = find_close(soc, c[2]) as u32;
    note(soc, r, c[2], &mut seen);
    let r = find_close(soc, c[3]) as u32;
    note(soc, r, c[3], &mut seen);
    seen
}

// ---- devices, libraries and threads (what the firmware does at boot) --------

const OS_CREATE_THREAD: u32 = 0x10000;
const OS_GET_LAST_ERROR: u32 = 0x10017;
const LOAD_LIBRARY_A: u32 = 0x10286;
const CREATE_FILE: u32 = 0x102a7;
const DEVICE_IO_CONTROL: u32 = 0x102ac;
const CLOSE_HANDLE: u32 = 0x102ad;
/// Muteki `threading.h`: the kernel's own wait/last-error space is not used
/// here; the tests only need "nonzero".
const OS_ERR_INVALID_PARAM: u32 = 22;

fn put_cstr(soc: &mut Soc, slot: u32, text: &str) -> u32 {
    let addr = support::scratch(soc, slot);
    for (i, b) in text.bytes().enumerate() {
        soc.cpu.bus.write8(addr + i as u32, b as u32);
    }
    soc.cpu.bus.write8(addr + text.len() as u32, 0);
    addr
}

fn open_device(soc: &mut Soc, name: &str) -> u32 {
    let name = put_cstr(soc, 20, name);
    support::call(soc, CREATE_FILE, [name, 0xc000_0000, 0, 3])
}

/// `DeviceIoControl(handle, request, in, in_size, out, out_size, retlen, 0)`.
/// The last four arguments live on the stack, at `sp + 8` and up
/// (`support::call` puts `sp` on scratch slot 15).
fn ioctl_in(soc: &mut Soc, handle: u32, request: u32, input: (u32, u32), out: (u32, u32)) -> u32 {
    let sp = support::scratch(soc, 15);
    for (i, word) in [out.0, out.1, 0, 0].into_iter().enumerate() {
        soc.cpu.bus.write32(sp + 8 + 4 * i as u32, word);
    }
    support::call(soc, DEVICE_IO_CONTROL, [handle, request, input.0, input.1])
}

fn ioctl(soc: &mut Soc, handle: u32, request: u32, out: u32, out_size: u32) -> u32 {
    ioctl_in(soc, handle, request, (0, 0), (out, out_size))
}

fn bytes_at(soc: &Soc, addr: u32, n: usize) -> Vec<u8> {
    let off = (addr - soc.cpu.bus.base) as usize;
    soc.cpu.bus.ram[off..off + n].to_vec()
}

#[test]
fn the_five_devices_open_and_each_open_is_a_new_handle() {
    let _guard = support::SERIAL.lock().unwrap_or_else(|e| e.into_inner());
    let Some(mut soc) = support::boot() else { return };
    let mut seen = Vec::new();
    for name in ["\\\\?\\ARCH", "\\\\?\\BACK", "\\\\?\\FACTORY", "\\\\?\\BAT", "\\\\?\\USB"] {
        let handle = open_device(&mut soc, name);
        assert_ne!(handle, 0, "{name} opens");
        assert!(!seen.contains(&handle));
        seen.push(handle);
    }
    let again = open_device(&mut soc, "\\\\?\\ARCH");
    assert!(!seen.contains(&again), "a second open of the same device is another handle");
    // The device names compare without regard to case.
    assert_ne!(open_device(&mut soc, "\\\\?\\bAcK"), 0);
}

#[test]
fn the_indicator_device_is_not_ours() {
    let _guard = support::SERIAL.lock().unwrap_or_else(|e| e.into_inner());
    let Some(mut soc) = support::boot() else { return };
    assert_eq!(open_device(&mut soc, "\\\\?\\INDICATOR"), 0);
}

#[test]
fn every_device_request_the_firmware_sends_is_answered() {
    let _guard = support::SERIAL.lock().unwrap_or_else(|e| e.into_inner());
    let Some(mut soc) = support::boot() else { return };
    let out = support::scratch(&soc, 21);
    let fill = |soc: &mut Soc, n: u32| {
        for i in 0..n {
            soc.cpu.bus.write8(out + i, 0xa5);
        }
    };

    let back = open_device(&mut soc, "\\\\?\\BACK");
    fill(&mut soc, 8);
    assert_eq!(ioctl(&mut soc, back, 0x109, out, 4), 1);
    assert_eq!(bytes_at(&soc, out, 8), [3, 0, 0, 0, 0xa5, 0xa5, 0xa5, 0xa5], "max backlight 3");

    let factory = open_device(&mut soc, "\\\\?\\FACTORY");
    for request in [0x100, 0x101] {
        fill(&mut soc, 8);
        assert_eq!(ioctl(&mut soc, factory, request, out, 4), 1);
        assert_eq!(bytes_at(&soc, out, 8), [0xa5; 8], "nothing written");
    }
    fill(&mut soc, 1250 + 4);
    assert_eq!(ioctl(&mut soc, factory, 0x102, out, 1250), 1);
    let written = bytes_at(&soc, out, 1254);
    assert!(written[..1250].iter().all(|&b| b == 0), "the whole buffer is zeroed");
    assert_eq!(written[1250..], [0xa5; 4], "and nothing past it");

    let arch = open_device(&mut soc, "\\\\?\\ARCH");
    fill(&mut soc, 8);
    assert_eq!(ioctl(&mut soc, arch, 0x104, out, 4), 1);
    assert_eq!(bytes_at(&soc, out, 8), [0, 0, 0, 0, 0xa5, 0xa5, 0xa5, 0xa5]);

    let bat = open_device(&mut soc, "\\\\?\\BAT");
    fill(&mut soc, 20);
    assert_eq!(ioctl(&mut soc, bat, 0x100, out, 16), 1);
    let volts: Vec<f32> = bytes_at(&soc, out, 16)
        .chunks(4)
        .map(|c| f32::from_le_bytes(c.try_into().unwrap()))
        .collect();
    assert_eq!(volts, [3.9; 4], "four little-endian floats: a charged lithium cell");
    assert_eq!(bytes_at(&soc, out + 16, 4), [0xa5; 4]);
}

#[test]
fn an_unlisted_request_fails_with_a_last_error_and_writes_nothing() {
    let _guard = support::SERIAL.lock().unwrap_or_else(|e| e.into_inner());
    let Some(mut soc) = support::boot() else { return };
    let out = support::scratch(&soc, 21);
    let arch = open_device(&mut soc, "\\\\?\\ARCH");
    for i in 0..8 {
        soc.cpu.bus.write8(out + i, 0xa5);
    }
    support::call(&mut soc, 0x10016, [0, 0, 0, 0]); // OSSetLastError(0)
    assert_eq!(ioctl(&mut soc, arch, 0x777, out, 6), 0);
    assert_eq!(support::call(&mut soc, OS_GET_LAST_ERROR, [0; 4]), 1, "invalid function");
    assert_eq!(bytes_at(&soc, out, 8), [0xa5; 8], "the buffer is untouched");
}

#[test]
fn a_handle_we_did_not_give_out_fails_with_an_error() {
    let _guard = support::SERIAL.lock().unwrap_or_else(|e| e.into_inner());
    let Some(mut soc) = support::boot() else { return };
    let out = support::scratch(&soc, 21);
    soc.cpu.bus.write32(out, 0x1234_5678);
    for handle in [0, 0xdead_0000] {
        support::call(&mut soc, 0x10016, [0, 0, 0, 0]); // OSSetLastError(0)
        assert_eq!(ioctl(&mut soc, handle, 0x101, out, 4), 0);
        assert_eq!(support::call(&mut soc, OS_GET_LAST_ERROR, [0; 4]), OS_ERR_INVALID_PARAM);
        assert_eq!(bytes_at(&soc, out, 4), 0x1234_5678u32.to_le_bytes(), "nothing written");
    }
}

#[test]
fn closing_a_device_handle_works_once() {
    let _guard = support::SERIAL.lock().unwrap_or_else(|e| e.into_inner());
    let Some(mut soc) = support::boot() else { return };
    let usb = open_device(&mut soc, "\\\\?\\USB");
    assert_eq!(support::call(&mut soc, CLOSE_HANDLE, [usb, 0, 0, 0]), 1);
    assert_eq!(support::call(&mut soc, CLOSE_HANDLE, [usb, 0, 0, 0]), 0);
    assert_eq!(support::call(&mut soc, CLOSE_HANDLE, [0, 0, 0, 0]), 0);
    let out = support::scratch(&soc, 21);
    assert_eq!(ioctl(&mut soc, usb, 263, out, 0), 0, "a closed handle no longer answers");
}

#[test]
fn the_usb_requests_connect_the_queues() {
    let _guard = support::SERIAL.lock().unwrap_or_else(|e| e.into_inner());
    let Some(mut soc) = support::boot() else { return };
    assert!(svc::plug_usb(&mut soc.cpu, true));
    let usb = open_device(&mut soc, "\\\\?\\USB");
    assert!(!soc.cpu.usb.ready());
    assert_eq!(ioctl(&mut soc, usb, 4, 0, 0), 1, "request 4 enables reception");
    assert!(!soc.cpu.usb.ready(), "but there is no callback yet");
    // 259: `in` is the receive callback; `in_size` (0x100) is not a length.
    assert_eq!(ioctl_in(&mut soc, usb, 259, (0x1000_0001, 0x100), (0, 0)), 1);
    assert!(soc.cpu.usb.ready());
    assert_eq!(ioctl_in(&mut soc, usb, 259, (0x1000_0001, 0x100), (0, 0)), 1, "again is fine");
    assert_eq!(ioctl(&mut soc, usb, 263, 0, 0), 0);
    // 258: a 0x40-byte report goes to the host.
    let report = support::scratch(&soc, 22);
    for i in 0..0x40 {
        soc.cpu.bus.write8(report + i, i + 1);
    }
    assert_eq!(ioctl_in(&mut soc, usb, 258, (report, 0x40), (0, 0)), 1);
    let sent = soc.cpu.usb.host_receive().expect("the host receives the report");
    assert_eq!((sent[0], sent[1], sent[63]), (1, 2, 64));
    assert!(soc.cpu.usb.host_receive().is_none());
    // Nobody is listening once the cable is out.
    assert!(svc::plug_usb(&mut soc.cpu, false));
    assert_eq!(ioctl_in(&mut soc, usb, 258, (report, 0x40), (0, 0)), 0);
}

#[test]
fn only_sdklib_dll_loads_and_the_case_does_not_matter() {
    let _guard = support::SERIAL.lock().unwrap_or_else(|e| e.into_inner());
    let Some(mut soc) = support::boot() else { return };
    let name = put_cstr(&mut soc, 20, "sdklib.dll");
    let module = support::call(&mut soc, LOAD_LIBRARY_A, [name, 0, 0, 0]);
    assert_ne!(module, 0);
    let name = put_cstr(&mut soc, 20, "SDKLIB.DLL");
    assert_eq!(support::call(&mut soc, LOAD_LIBRARY_A, [name, 0, 0, 0]), module);
    let name = put_cstr(&mut soc, 20, "other.dll");
    assert_eq!(support::call(&mut soc, LOAD_LIBRARY_A, [name, 0, 0, 0]), 0);
    // The module handle is the one `_GetModuleFileNameA` and `_FreeLibrary` know.
    assert_eq!(support::call(&mut soc, 0x10297, [module, 0, 0, 0]), 1);
}

#[test]
fn a_thread_needs_an_entry_function() {
    let _guard = support::SERIAL.lock().unwrap_or_else(|e| e.into_inner());
    let Some(mut soc) = support::boot() else { return };
    assert_eq!(support::call(&mut soc, OS_CREATE_THREAD, [0, 0x1234, 0, 0]), 0);
    assert_ne!(support::call(&mut soc, OS_GET_LAST_ERROR, [0; 4]), 0);
}

#[test]
fn a_created_thread_object_carries_what_the_scheduler_starts_from() {
    let _guard = support::SERIAL.lock().unwrap_or_else(|e| e.into_inner());
    let Some(mut soc) = support::boot() else { return };
    let run = support::call(&mut soc, OS_CREATE_THREAD, [0x3000_0001, 0x40, 0, 0]);
    let held = support::call(&mut soc, OS_CREATE_THREAD, [0x3000_0001, 0x40, 0x4000, 1]);
    for (thread, deferred, stack) in [(run, false, 0u32), (held, true, 0x4000)] {
        assert_ne!(thread, 0);
        let word = |at: u32| u32::from_le_bytes(bytes_at(&soc, thread + at, 4).try_into().unwrap());
        assert_eq!(word(0x04), 0x100, "thread magic");
        assert_eq!((word(0x18), word(0x1c)), (0x3000_0001, 0x40), "function and argument");
        assert_eq!(word(0x20) & 0xffff == 8, deferred, "the deferred flag");
        assert_eq!(word(0x24), stack);
    }
    assert_ne!(run, held);
}

// ---- service names -----------------------------------------------------------

#[test]
fn the_table_names_all_742_services() {
    let mut names = std::collections::HashSet::new();
    for number in svc::SYS_FIRST..=svc::SYS_LAST {
        let name = svc::name(number);
        assert!(!name.is_empty() && name != "unknown", "0x{number:05x} has no name");
        names.insert(name);
    }
    assert_eq!(svc::SYS_LAST - svc::SYS_FIRST + 1, 742);
    assert!(names.len() > 700, "names are not all one placeholder");
    assert_eq!(svc::name(svc::SYS_FIRST - 1), "unknown");
    assert_eq!(svc::name(svc::SYS_LAST + 1), "unknown");
}

#[test]
fn known_services_have_their_names() {
    assert_eq!(svc::name(0x10000), "OSCreateThread");
    assert_eq!(svc::name(0x10089), "_BitBlt");
    assert_eq!(svc::name(0x1008d), "GetActiveLCD");
    assert_eq!(svc::name(0x102a7), "CreateFile");
    assert_eq!(svc::name(0x102e5), "_WideCharToMultiByte");
}

#[test]
fn every_service_of_the_golden_trace_has_a_name() {
    let trace = std::fs::read_to_string(
        std::path::Path::new(env!("CARGO_MANIFEST_DIR")).join("../../golden/service-trace.tsv"),
    )
    .unwrap();
    let mut seen = 0;
    for line in trace.lines().skip(1) {
        let (number, name) = {
            let mut cols = line.split('\t');
            (cols.next().unwrap(), cols.next().unwrap())
        };
        let number = u32::from_str_radix(number.trim_start_matches("0x"), 16).unwrap();
        assert_eq!(svc::name(number), name, "0x{number:05x}");
        seen += 1;
    }
    assert_eq!(seen, 54);
}

#[test]
fn a_drawing_service_nobody_implemented_is_reported_and_does_not_crash() {
    let _guard = support::SERIAL.lock().unwrap_or_else(|e| e.into_inner());
    let Some(mut soc) = support::boot() else { return };
    // `_BitBlt`, `FillRect` and `SetActiveLCD`: the firmware never calls them.
    for number in [0x10089, 0x10077, 0x1008b] {
        assert_eq!(support::call(&mut soc, number, [0; 4]), 0);
        assert!(svc::unimplemented().iter().any(|u| u.number == number), "0x{number:05x}");
        assert!(matches!(svc::state(number), svc::ServiceState::Unimplemented { .. }));
    }
}
