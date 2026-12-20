// SPDX-License-Identifier: GPL-2.0-or-later
//! C interface for the WebAssembly page (one machine per module instance).

use crate::display::{DIGITS, DOT_COLUMNS, DOT_ROWS};
use crate::Machine;

static mut MACHINE: Option<Machine> = None;
static mut INBUF: Vec<u8> = Vec::new();
static mut SHOWN: Vec<u32> = Vec::new();
static mut SAVED: Vec<u8> = Vec::new();
static mut REPORT: String = String::new();

#[allow(static_mut_refs)]
fn m() -> &'static mut Machine { unsafe { MACHINE.as_mut().expect("core30b_start not called") } }

/// Reserve a buffer the page fills (the ROM, or a saved state); returns its address.
#[no_mangle]
#[allow(static_mut_refs)]
pub extern "C" fn core30b_input(len: usize) -> *mut u8 { unsafe { INBUF = vec![0; len]; INBUF.as_mut_ptr() } }

/// Make the calculator from the ROM in the input buffer: 0 = ok, 1 = not a ROM of this size.
#[no_mangle]
#[allow(static_mut_refs)]
pub extern "C" fn core30b_start() -> i32 {
    let mut machine = Machine::new();
    let result = unsafe { machine.load_rom(&INBUF) };
    unsafe { INBUF = Vec::new(); }
    match result {
        Ok(()) => { unsafe { MACHINE = Some(machine); } 0 }
        Err(_) => 1,
    }
}

/// Run `n` instructions, or the same time where the processor sleeps.
#[no_mangle]
pub extern "C" fn core30b_run(n: u32) { m().run(n as u64); }

/// Emulated seconds since power-up, by the 32,768 Hz slow clock: the time base of the page, whatever the
/// processor's own clock is doing (`Machine::elapsed_ms`, to the slow clock's tick).
#[no_mangle]
pub extern "C" fn core30b_time() -> f64 { m().bus.slck() as f64 / 32768.0 }

/// The processor's clock in cycles a second, as the firmware has set it.
#[no_mangle]
pub extern "C" fn core30b_clock() -> u32 { m().bus.mck() as u32 }

#[no_mangle]
pub extern "C" fn core30b_key(column: u32, row: u32, down: u32) { m().set_key(column as usize, row as usize, down != 0); }

#[no_mangle]
pub extern "C" fn core30b_on(down: u32) { m().set_on(down != 0); }

/// The display as words: lit or not; the six dot rows (two words each, column 0 the lowest bit);
/// the fifteen digits' bars; the decimal points; the separators; the annunciators.
#[no_mangle]
#[allow(static_mut_refs)]
pub extern "C" fn core30b_display() -> *const u32 {
    let shown = m().display();
    let mut words = vec![shown.on as u32];
    for row in 0..DOT_ROWS {
        let bits = (0..DOT_COLUMNS).fold(0u64, |all, column| all | (shown.dots[row][column] as u64) << column);
        words.push(bits as u32);
        words.push((bits >> 32) as u32);
    }
    words.extend((0..DIGITS).map(|n| shown.bars[n] as u32));
    words.extend([shown.points as u32, shown.separators as u32, shown.annunciators as u32]);
    unsafe { SHOWN = words; SHOWN.as_ptr() }
}

/// Stack, registers and programs as text (see memory.rs). Returns its address; the length is core30b_memory_len().
#[no_mangle]
#[allow(static_mut_refs)]
pub extern "C" fn core30b_memory() -> *const u8 { unsafe { REPORT = crate::memory::report(m()); REPORT.as_ptr() } }

#[no_mangle]
#[allow(static_mut_refs)]
pub extern "C" fn core30b_memory_len() -> usize { unsafe { REPORT.len() } }

/// What the calculator keeps while it is off: its backup RAM. Returns its address;
/// the length is core30b_saved_len().
#[no_mangle]
#[allow(static_mut_refs)]
pub extern "C" fn core30b_save() -> *const u8 { unsafe { SAVED = m().bus.backup.to_vec(); SAVED.as_ptr() } }

#[no_mangle]
#[allow(static_mut_refs)]
pub extern "C" fn core30b_saved_len() -> usize { unsafe { SAVED.len() } }

/// Put back the backup RAM in the input buffer and start from it: 0 = ok, 1 = refused.
#[no_mangle]
#[allow(static_mut_refs)]
pub extern "C" fn core30b_load() -> i32 {
    let machine = m();
    let ok = unsafe { INBUF.len() == machine.bus.backup.len() };
    if ok {
        unsafe { machine.bus.backup.copy_from_slice(&INBUF); }
        // the wake-up a key or ON makes, but with neither: nothing is typed or cleared
        machine.wake(0);
    }
    unsafe { INBUF = Vec::new(); }
    if ok { 0 } else { 1 }
}

/// 2 while the processor sleeps, 1 while it waits for an interrupt, 0 while it runs.
#[no_mangle]
pub extern "C" fn core30b_waiting() -> u32 { if m().bus.off { 2 } else { m().bus.idle as u32 } }
