// SPDX-License-Identifier: GPL-2.0-or-later
//! P3 display & GDI verification: the screen header, `GetActiveLCD`, virtual panes,
//! headless pixel path, and real firmware framebuffer painting.

mod support;

use prime_core::svc;
use support::{boot, call, SERIAL};

const GET_ACTIVE_LCD: u32 = 0x1008d;

fn peek16(soc: &prime_core::Soc, addr: u32) -> u16 {
    let off = (addr - soc.cpu.bus.base) as usize;
    let b = &soc.cpu.bus.ram[off..off + 2];
    u16::from_le_bytes([b[0], b[1]])
}

fn peek32(soc: &prime_core::Soc, addr: u32) -> u32 {
    let off = (addr - soc.cpu.bus.base) as usize;
    let b = &soc.cpu.bus.ram[off..off + 4];
    u32::from_le_bytes([b[0], b[1], b[2], b[3]])
}

#[test]
fn get_active_lcd_returns_double_pointer_with_exact_p3_magic_layout() {
    let _guard = SERIAL.lock().unwrap_or_else(|e| e.into_inner());
    let Some(mut soc) = boot() else { return };

    assert!(svc::active_lcd(&soc.cpu).is_none(), "no LCD allocated before first call");
    let cell_va = call(&mut soc, GET_ACTIVE_LCD, [0; 4]);
    assert_ne!(cell_va, 0);
    let cell_va2 = call(&mut soc, GET_ACTIVE_LCD, [0; 4]);
    assert_eq!(cell_va, cell_va2, "GetActiveLCD pointer cell is stable across calls");

    let header_va = peek32(&soc, cell_va);
    assert_eq!(peek16(&soc, header_va + 0x00), 0x5850, "tag");
    assert_eq!(peek16(&soc, header_va + 0x02), 320, "width");
    assert_eq!(peek16(&soc, header_va + 0x04), 240, "height");
    assert_eq!(peek16(&soc, header_va + 0x06), 32, "bits per pixel");
    assert_eq!(peek16(&soc, header_va + 0x08), 1280, "row bytes");
    assert_eq!(peek16(&soc, header_va + 0x0a), 2, "encoding: raw pixels (Muteki lcd_surface_encoding_e)");
    assert_eq!(peek32(&soc, header_va + 0x0c), 0, "palette address: none at 32 bits per pixel");
    let buf_va = peek32(&soc, header_va + 0x10);
    assert_eq!(buf_va, header_va + 0x14, "contiguous pane buffer sits right after the screen header");

    let info = svc::active_lcd(&soc.cpu).expect("active_lcd populated");
    assert_eq!(info.cell_va, cell_va);
    assert_eq!(info.header_va, header_va);
    assert_eq!(info.buffer_va, buf_va);
    assert_eq!((info.width, info.height, info.bits_per_pixel, info.row_bytes), (320, 240, 32, 1280));
}

#[test]
fn real_firmware_boot_paints_non_blank_home_ui_into_the_screen_buffer() {
    let _guard = SERIAL.lock().unwrap_or_else(|e| e.into_inner());
    let Some(mut soc) = boot() else { return };

    let report = soc.run(45_000_000);
    assert!(matches!(report.stop, prime_core::StopReason::Budget));

    let lcd = svc::active_lcd(&soc.cpu).expect("firmware called GetActiveLCD during bring-up");
    assert_eq!((lcd.width, lcd.height, lcd.bits_per_pixel, lcd.row_bytes), (320, 240, 32, 1280));

    let off = (lcd.buffer_va - soc.cpu.bus.base) as usize;
    let fb = &soc.cpu.bus.ram[off..off + 320 * 240 * 4];
    let non_zero_pixels = fb
        .chunks_exact(4)
        .filter(|px| px[0] != 0 || px[1] != 0 || px[2] != 0)
        .count();
    let mut distinct = std::collections::BTreeSet::new();
    for px in fb.chunks_exact(4) {
        distinct.insert([px[0], px[1], px[2]]);
    }
    eprintln!(
        "P3 real firmware framebuffer @ 0x{:08x}: {}/76800 non-zero RGB pixels, {} distinct colours",
        lcd.buffer_va,
        non_zero_pixels,
        distinct.len()
    );
    assert!(
        non_zero_pixels > 10_000 && distinct.len() > 8,
        "firmware's native GDI rendered a multi-colour calculator screen into the screen buffer \
         (got {non_zero_pixels} non-zero pixels, {} colours)",
        distinct.len()
    );
}
