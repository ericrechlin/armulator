// SPDX-License-Identifier: GPL-2.0-or-later
//! The machine must hand control back however its memory looks: the page can only show, save or reset a calculator
//! whose core returns. Needs no firmware.
use core39::Machine;
use std::sync::mpsc::channel;
use std::time::Duration;

/// A call into the low-level part that is answered outside the processor returns to the caller's address. With a
/// return address that is itself such a call (a damaged saved state can hold one), every return is the next call.
#[test]
fn a_library_call_that_returns_into_itself_does_not_hold_the_machine() {
    let (done, wait) = channel();
    std::thread::spawn(move || {
        let mut m = Machine::new();
        m.cpu.pc = 0x2000;
        m.cpu.r[14] = 0x2000;
        m.run(50_000);
        done.send((m.executed, m.ticks())).ok();
    });
    let (executed, _) = wait.recv_timeout(Duration::from_secs(20)).expect("run() comes back");
    assert!(executed >= 50_000);
}
