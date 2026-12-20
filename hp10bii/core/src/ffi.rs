// SPDX-License-Identifier: GPL-2.0-or-later
//! C interface for the WebAssembly page (one machine per module instance).

use crate::Machine;

static mut MACHINE: Option<Machine> = None;
static mut INBUF: Vec<u8> = Vec::new();
static mut SHOWN: Vec<u32> = Vec::new();
static mut REPORT: String = String::new();
static mut SAVED: Vec<u8> = Vec::new();

#[allow(static_mut_refs)]
fn m() -> &'static mut Machine { unsafe { MACHINE.as_mut().expect("core10b_start not called") } }

/// Reserve a buffer the page fills (the firmware image); returns its address.
#[no_mangle]
#[allow(static_mut_refs)]
pub extern "C" fn core10b_input(len: usize) -> *mut u8 { unsafe { INBUF = vec![0; len]; INBUF.as_mut_ptr() } }

/// Make the calculator from the firmware image in the input buffer: 0 = ok, 1 = not an image of this calculator.
#[no_mangle]
#[allow(static_mut_refs)]
pub extern "C" fn core10b_start() -> i32 {
    let mut machine = Machine::new();
    let result = unsafe { machine.load_rom(&INBUF) };
    unsafe { INBUF = Vec::new(); }
    match result {
        Ok(()) => { unsafe { MACHINE = Some(machine); } 0 }
        Err(_) => 1,
    }
}

/// Run `n` processor cycles of emulated time (`core10b_clock` of them make a second), asleep or not.
#[no_mangle]
pub extern "C" fn core10b_run(n: u32) { m().run(n as u64); }

/// Emulated seconds since power-up: the time base of the page.
#[no_mangle]
pub extern "C" fn core10b_time() -> f64 { m().elapsed_ms() as f64 / 1000.0 }

/// The processor's clock in cycles a second.
#[no_mangle]
pub extern "C" fn core10b_clock() -> u32 { crate::bus::CPU_HZ as u32 }

#[no_mangle]
pub extern "C" fn core10b_key(column: u32, row: u32, down: u32) { m().set_key(column as usize, row as usize, down != 0); }

#[no_mangle]
pub extern "C" fn core10b_on(down: u32) { m().set_on(down != 0); }

/// The display as words: the thirteen cells' nine segment bits (cell 0 is the sign, then the twelve characters left
/// to right; bit n is `display::SEGMENT_NAMES[n]`), then the number of other lit segments and each of them as
/// COM line << 8 | bit (see `display::indicators`).
#[no_mangle]
#[allow(static_mut_refs)]
pub extern "C" fn core10b_display() -> *const u32 {
    let shown = m().display();
    let mut words: Vec<u32> = shown.cells.iter().map(|&c| c as u32).collect();
    words.push(shown.indicators.len() as u32);
    words.extend(shown.indicators.iter().map(|&(com, bit)| (com as u32) << 8 | bit as u32));
    unsafe { SHOWN = words; SHOWN.as_ptr() }
}

/// Stack, registers and financial values as text (see memory.rs). Returns its address; the length is core10b_memory_len().
#[no_mangle]
#[allow(static_mut_refs)]
pub extern "C" fn core10b_memory() -> *const u8 { unsafe { REPORT = crate::memory::report(m()); REPORT.as_ptr() } }

#[no_mangle]
#[allow(static_mut_refs)]
pub extern "C" fn core10b_memory_len() -> usize { unsafe { REPORT.len() } }

/// 1 while the processor sleeps waiting for an interrupt, else 0.
#[no_mangle]
pub extern "C" fn core10b_waiting() -> u32 { m().cpu.sleeping as u32 }

/// A snapshot of the calculator (processor, RAM, peripherals): the page keeps it between visits and in state files.
/// Returns its address; the length is core10b_saved_len().
#[no_mangle]
#[allow(static_mut_refs)]
pub extern "C" fn core10b_save() -> *const u8 { unsafe { SAVED = m().save(); SAVED.as_ptr() } }

#[no_mangle]
#[allow(static_mut_refs)]
pub extern "C" fn core10b_saved_len() -> usize { unsafe { SAVED.len() } }

/// Put back the snapshot in the input buffer (after core10b_start with the same firmware image): 0 = ok, 1 = refused.
#[no_mangle]
#[allow(static_mut_refs)]
pub extern "C" fn core10b_load() -> i32 {
    let ok = unsafe { m().load(&INBUF) };
    unsafe { INBUF = Vec::new(); }
    if ok { 0 } else { 1 }
}
