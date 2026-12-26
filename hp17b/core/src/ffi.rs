// SPDX-License-Identifier: GPL-2.0-or-later
//! One WebAssembly instance per calculator. The page copies each result
//! before the next call into the module.
use crate::{Calculator, HALF_SECOND, HZ};
use std::cell::RefCell;

thread_local! {
    static CALC: RefCell<Option<Calculator>> = const { RefCell::new(None) };
    static BUFFER: RefCell<Vec<u8>> = const { RefCell::new(Vec::new()) };
}

fn with<R>(f: impl FnOnce(&mut Calculator) -> R) -> R {
    CALC.with_borrow_mut(|m| f(m.as_mut().unwrap()))
}

fn put(bytes: Vec<u8>) -> *mut u8 {
    BUFFER.with_borrow_mut(|v| { *v = bytes; v.as_mut_ptr() })
}

#[no_mangle]
pub extern "C" fn input(n: usize) -> *mut u8 { put(vec![0; n]) }

#[no_mangle]
pub extern "C" fn start() -> u32 {
    let rom = BUFFER.take();
    if rom.len() != core35s::ROM_SIZE || rom[0x3ffc..0x3ffe] != [0x85, 0xc5] { return 1; }
    CALC.set(Some(Calculator::new(rom)));
    0
}

#[no_mangle]
pub extern "C" fn clock() -> u32 { HZ as u32 }

#[no_mangle]
pub extern "C" fn run(cycles: u32) -> u32 {
    with(|m| { m.run(cycles as u64); m.base.cpu.fault.is_some() as u32 })
}

#[no_mangle]
pub extern "C" fn key(code: usize, down: u32) { with(|m| m.key(code, down != 0)); }

#[no_mangle]
pub extern "C" fn off() -> u32 { with(|m| m.off() as u32) }

#[no_mangle]
pub extern "C" fn display() -> *mut u8 { put(with(|m| m.display())) }

#[no_mangle]
pub extern "C" fn save() -> *mut u8 { put(with(|m| m.save())) }

#[no_mangle]
pub extern "C" fn size() -> usize { BUFFER.with_borrow(Vec::len) }

#[no_mangle]
pub extern "C" fn load() -> u32 { with(|m| (!m.load(&BUFFER.take())) as u32) }

/// The clock for the page: 1 where it can be set, its milliseconds (two bytes), century to second, the seconds left to
/// ring, the appointments that are set (two bytes) and their list.
#[no_mangle]
pub extern "C" fn time() -> *mut u8 {
    put(with(|m| {
        let ((time, ms), (left, set, list)) = (m.time(), m.appointments());
        [&[m.idle() as u8][..], &(ms as u16).to_le_bytes(), &time, &[left], &set, &list].concat()
    }))
}

/// Takes the seven bytes from century to second out of the buffer.
#[no_mangle]
pub extern "C" fn set_time(ms: u32) -> u32 {
    let time: Result<[u8; 7], _> = BUFFER.take().try_into();
    time.is_ok_and(|time| with(|m| m.set_time(time, ms))) as u32
}

/// How many times as fast as the clock the processor runs.
#[no_mangle]
pub extern "C" fn pace(times: f64) { with(|m| m.set_tick((HALF_SECOND as f64 * times) as u64)); }

#[no_mangle]
pub extern "C" fn output() -> *mut u8 {
    with(|m| {
        if m.output.is_empty() { std::ptr::null_mut() }
        else { put(std::mem::take(&mut m.output)) }
    })
}
