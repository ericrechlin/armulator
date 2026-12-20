// SPDX-License-Identifier: GPL-2.0-or-later
//! Exploration tool: runs the 10bII+ firmware image on the host, `run10b IMAGE [instructions]`.
//! Environment: EVENTS=ms:on:1|0,ms:key:COLUMN:ROW:1|0 (comma separated), RUN_MS, IOLOG=n, TRACE=n, TRACE_AT=hexpc,
//! TRACE_ON=ms, BREAK=hexpc, HOT=1, WATCH=lo-hi (RAM writes), DUMPRAM=file, NVICLOG=1.
use core10b::Machine;
fn main() {
    let args: Vec<String> = std::env::args().skip(1).collect();
    let mut m = Machine::new();
    m.load_rom(&std::fs::read(&args[0]).expect("cannot read the ROM image")).unwrap();
    if let Some(w) = std::env::var("WATCH").ok() { let (a, b) = w.split_once('-').unwrap(); m.bus.watch = Some((u32::from_str_radix(a, 16).unwrap(), u32::from_str_radix(b, 16).unwrap())); }
    if let Some(k) = std::env::var("IOLOG").ok().and_then(|s| s.parse::<usize>().ok()) { m.bus.io_log_max = k; }
    if let Some(ms) = std::env::var("IOFROM").ok().and_then(|s| s.parse::<u64>().ok()) { m.bus.io_log_from = ms * 4000; }
    if let Some(v) = std::env::var("LCV").ok().and_then(|s| u32::from_str_radix(&s, 16).ok()) { m.bus.adc.lcv = v; }
    let n: u64 = args.get(1).map_or(2_000_000, |s| s.parse().unwrap());
    if let Some(ms) = std::env::var("TRACE_ON").ok().and_then(|s| s.parse::<u64>().ok()) { while m.bus.cycles / 4000 < ms { m.run(1000); } m.set_on(true); }
    if let Some(at) = std::env::var("TRACE_AT").ok().and_then(|s| u32::from_str_radix(&s, 16).ok()) { for _ in 0..n { if m.cpu.pc == at { break; } m.run(1); } }
    if let Some(k) = std::env::var("TRACE").ok().and_then(|s| s.parse::<u64>().ok()) {
        for _ in 0..k { let pc = m.cpu.pc; print!("{pc:08x} "); m.run(1); println!("r0={:08x} r1={:08x} r2={:08x} r3={:08x} sp={:08x} lr={:08x} nzcv={}{}{}{}", m.cpu.r[0], m.cpu.r[1], m.cpu.r[2], m.cpu.r[3], m.cpu.r[13], m.cpu.r[14], m.cpu.n as u8, m.cpu.z as u8, m.cpu.c as u8, m.cpu.v as u8); if m.cpu.fault.is_some() { break; } }
    }
    if let Some(b) = std::env::var("BREAK").ok().and_then(|s| u32::from_str_radix(&s, 16).ok()) {
        for _ in 0..n { if m.cpu.pc == b { break; } m.run(1); }
        println!("break at {:08x} cycles {}", m.cpu.pc, m.cpu.cycles);
    println!("regs {:08x?}", &m.cpu.r);
        use cortexm::Bus; let r0 = m.cpu.r[0]; println!("[r0]={:08x}", m.bus.read32(r0));
        return;
    }
    // EVENTS="ms:on:1,ms:on:0,ms:key:COL:ROW:1" presses keys at given emulated times; the run lasts until RUN_MS if given
    let mut ev: Vec<(u64, Vec<String>)> = std::env::var("EVENTS").unwrap_or_default().split(',').filter(|s| !s.is_empty()).map(|s| { let f: Vec<String> = s.split(':').map(String::from).collect(); (f[0].parse().unwrap(), f[1..].to_vec()) }).collect();
    ev.sort_by_key(|e| e.0);
    let end_ms: Option<u64> = std::env::var("RUN_MS").ok().and_then(|s| s.parse().ok());
    if ev.is_empty() && end_ms.is_none() { m.run(n); } else {
        let ms = |m: &Machine| m.bus.cycles / 4000;
        for (t, a) in &ev {
            while ms(&m) < *t && m.cpu.fault.is_none() { m.run(1000); }
            match a[0].as_str() { "on" => m.set_on(a[1] == "1"), "key" => m.set_key(a[1].parse().unwrap(), a[2].parse().unwrap(), a[3] == "1"), _ => panic!("bad event") }
        }
        let end = end_ms.unwrap_or(0);
        while ms(&m) < end && m.cpu.fault.is_none() { m.run(1000); }
    }
    if let Some(k) = std::env::var("TRACE_AFTER").ok().and_then(|s| s.parse::<u64>().ok()) {
        for _ in 0..k { let pc = m.cpu.pc; print!("{pc:08x} "); m.run(1); println!("r0={:08x} r1={:08x} r2={:08x} r3={:08x} sp={:08x} lr={:08x} nzcv={}{}{}{}", m.cpu.r[0], m.cpu.r[1], m.cpu.r[2], m.cpu.r[3], m.cpu.r[13], m.cpu.r[14], m.cpu.n as u8, m.cpu.z as u8, m.cpu.c as u8, m.cpu.v as u8); if m.cpu.fault.is_some() { break; } }
    }
    if std::env::var("HOT").is_ok() {
        let mut h: std::collections::BTreeMap<u32, u64> = Default::default();
        for _ in 0..3000000 { if m.cpu.ipsr == 0 { *h.entry(m.cpu.pc).or_default() += 1; } m.run(1); }
        let mut v: Vec<_> = h.into_iter().collect(); v.sort_by_key(|x| std::cmp::Reverse(x.1));
        println!("hot: {}", v.iter().take(12).map(|(p, c)| format!("{p:x}:{c}")).collect::<Vec<_>>().join(" "));
    }
    for l in &m.bus.io_log { println!("{l}"); }
    println!("pc {:08x} cycles {} fault {:?} sleeping {} ipsr {} primask {} sp {:08x}", m.cpu.pc, m.cpu.cycles, m.cpu.fault, m.cpu.sleeping, m.cpu.ipsr, m.cpu.primask, m.cpu.r[13]);
    if let Ok(path) = std::env::var("DUMPRAM") { std::fs::write(path, &m.bus.ram).unwrap(); }
    println!("display [{}]  cells {:03x?} ind {:?}", m.text(), core10b::display::cells(&m.bus), core10b::display::indicators(&m.bus));
    println!("regs {:08x?}", &m.cpu.r);
    { let vt = m.cpu.vtor; let rd = |i: u32| { let a = vt + 4*i; if a >= 0x2000_0000 { let o=(a-0x2000_0000) as usize; u32::from_le_bytes([m.bus.ram[o],m.bus.ram[o+1],m.bus.ram[o+2],m.bus.ram[o+3]]) } else { 0 } }; println!("vtor {:08x} irq27 {:08x} irq45 {:08x} systick {:08x}", vt, rd(16+27), rd(16+45), rd(15)); }
    println!("nvic enabled {:x?} systick {:x?}", m.cpu.nvic_enabled().1, ());
    for (a, (r, w, last)) in &m.bus.touched { println!("{a:08x} reads {r:8} writes {w:6} last {last:08x}"); }
}
