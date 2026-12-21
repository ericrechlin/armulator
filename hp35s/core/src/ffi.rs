// SPDX-License-Identifier: GPL-2.0-or-later
//! C interface for the WebAssembly page (one machine per module instance), same shape as the other calculators' cores.

use crate::Machine;

static mut MACHINE: Option<Machine> = None;
static mut INBUF: Vec<u8> = Vec::new();
static mut SHOWN: Vec<u8> = Vec::new();
static mut SAVED: Vec<u8> = Vec::new();
static mut REPORT: String = String::new();

#[allow(static_mut_refs)]
fn m() -> &'static mut Machine { unsafe { MACHINE.as_mut().expect("core35s_start not called") } }

/// Reserve a buffer the page fills (the firmware image, or later a snapshot); returns its address.
#[no_mangle]
#[allow(static_mut_refs)]
pub extern "C" fn core35s_input(len: usize) -> *mut u8 { unsafe { INBUF = vec![0; len]; INBUF.as_mut_ptr() } }

/// Make the calculator from the firmware image in the input buffer: 0 = ok, 1 = wrong size, 2 = not the 35s firmware.
#[no_mangle]
#[allow(static_mut_refs)]
pub extern "C" fn core35s_start() -> i32 {
    let r = crate::rom_from_image(unsafe { &INBUF });
    unsafe { INBUF = Vec::new(); }
    match r {
        Ok(rom) => { unsafe { MACHINE = Some(Machine::new(rom)); } 0 }
        Err(crate::RomError::Size) => 1,
        Err(crate::RomError::NotThe35s) => 2,
    }
}

/// Run `n` processor cycles of emulated time (`core35s_clock` of them make a second).
#[no_mangle]
pub extern "C" fn core35s_run(n: u32) { m().run(n as u64); }

/// Emulated seconds since power-up: the time base of the page.
#[no_mangle]
pub extern "C" fn core35s_time() -> f64 { m().elapsed_ms() as f64 / 1000.0 }

/// The processor's clock in cycles a second (to be calibrated, see lib.rs).
#[no_mangle]
pub extern "C" fn core35s_clock() -> u32 { crate::CPU_HZ as u32 }

/// A key of the matrix (see the model's data/keys-*.tsv).
#[no_mangle]
pub extern "C" fn core35s_key(column: u32, row: u32, down: u32) {
    if (column as usize) < crate::COLUMNS && row < 5 { m().set_key(column as usize, row as usize, down != 0); }
}

/// The C / ON key.
#[no_mangle]
pub extern "C" fn core35s_on(down: u32) { m().set_on(down != 0); }

/// The glass: 70 x 14 pixels row by row (1 = dark; y 0 to 6 the upper line, 7 to 13 the lower), then the 30 annunciators
/// (see `display::ANNUNCIATORS`), then the radix marks: 14 for the upper line and 14 for the lower, the mark after cell
/// k (cell k is the pixels 5k to 5k+4), then the commas: 14 and 14 again, 1 where the point after that cell has its
/// tail (a comma, not a period; see `Machine::comma`). All zero while the calculator is off. Returns its address.
#[no_mangle]
#[allow(static_mut_refs)]
pub extern "C" fn core35s_display() -> *const u8 {
    let mc = m();
    let mut v = Vec::with_capacity(crate::display::WIDTH * crate::display::HEIGHT + 30 + 4 * crate::display::CELLS);
    for y in 0..crate::display::HEIGHT { for x in 0..crate::display::WIDTH { v.push(mc.pixel(x, y) as u8); } }
    for n in 0..30 { v.push(mc.annunciator(n) as u8); }
    for line in 0..2 { for cell in 0..crate::display::CELLS { v.push(mc.radix(line, cell) as u8); } }
    for line in 0..2 { for cell in 0..crate::display::CELLS { v.push(mc.comma(line, cell) as u8); } }
    unsafe { SHOWN = v; SHOWN.as_ptr() }
}

#[no_mangle]
pub extern "C" fn core35s_display_len() -> usize { crate::display::WIDTH * crate::display::HEIGHT + 30 + 4 * crate::display::CELLS }

/// 1 while the calculator is off (dark glass; the C key wakes it), else 0.
#[no_mangle]
pub extern "C" fn core35s_off() -> u32 { m().off() as u32 }

/// A snapshot (see `Machine::save`); the length is core35s_saved_len().
#[no_mangle]
#[allow(static_mut_refs)]
pub extern "C" fn core35s_save() -> *const u8 { unsafe { SAVED = m().save(); SAVED.as_ptr() } }

#[no_mangle]
#[allow(static_mut_refs)]
pub extern "C" fn core35s_saved_len() -> usize { unsafe { SAVED.len() } }

/// Put back the snapshot in the input buffer (after core35s_start with the same firmware): 0 = ok, 1 = refused.
#[no_mangle]
#[allow(static_mut_refs)]
pub extern "C" fn core35s_load() -> i32 {
    let ok = unsafe { m().load(&INBUF) };
    unsafe { INBUF = Vec::new(); }
    if ok { 0 } else { 1 }
}

/// Stack, variables, statistics and settings as text (see memory.rs). Returns its address; the length is
/// core35s_memory_len().
#[no_mangle]
#[allow(static_mut_refs)]
pub extern "C" fn core35s_memory() -> *const u8 { unsafe { REPORT = report(m()); REPORT.as_ptr() } }

#[cfg(not(feature = "hp33s"))]
use crate::memory::report;
#[cfg(feature = "hp33s")]
use crate::memory33s::report;

#[no_mangle]
#[allow(static_mut_refs)]
pub extern "C" fn core35s_memory_len() -> usize { unsafe { REPORT.len() } }
