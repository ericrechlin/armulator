// SPDX-License-Identifier: GPL-2.0-or-later
//! Exploration tool: `run35s ROM [instructions]`, ROM = the 256 KB program image.
//! Environment: FREE35=reg:cycle (make a flag register read 0 after that many cycles), TRACE=n (log register accesses).
use core35s::Machine;
use std::{cell::RefCell, rc::Rc};
fn main() {
    let a: Vec<String> = std::env::args().skip(1).collect();
    let rom = std::fs::read(&a[0]).expect("rom");
    let mut m = Machine::new(rom);
    let n: u64 = a.get(1).map_or(1_000_000, |s| s.parse().unwrap());
    let log = Rc::new(RefCell::new(Vec::<String>::new()));
    let max: usize = std::env::var("TRACE").ok().and_then(|s| s.parse().ok()).unwrap_or(0);
    let l2 = log.clone();
    let free: Option<(u16, u64)> = std::env::var("FREE35").ok().and_then(|s| { let (r, c) = s.split_once(':')?; Some((u16::from_str_radix(r, 16).ok()?, c.parse().ok()?)) });
    let lcdlog = std::env::var("LCDLOG").is_ok();
    m.bus.hook = Some(Box::new(move |w, addr, v, cyc, pc| {
        if lcdlog && w && addr >= 0x3e00 && l2.borrow().len() < max { l2.borrow_mut().push(format!("{cyc:9} LCD {addr:04x} = {v:02x} pc {:04x} bank {}", pc, 0)); }
        if addr < 0x40 && l2.borrow().len() < max { l2.borrow_mut().push(format!("{cyc:9} {} {addr:02x} {v:02x} pc {pc:04x}", if w { "W" } else { "R" })); }
        if !w { if let Some((r, c)) = free { if addr == r && cyc > c { return Some(0); } } }
        None
    }));
    if let Ok(w) = std::env::var("ROMWATCH") { let (a, b) = w.split_once('-').unwrap(); m.bus.rom_watch = Some((usize::from_str_radix(a, 16).unwrap(), usize::from_str_radix(b, 16).unwrap())); }
    let calltrace = std::env::var("CALLTRACE").is_ok();
    let mut seen: std::collections::HashSet<(u16, u8)> = Default::default();
    let mut hist: std::collections::HashMap<u16, u64> = Default::default();
    let mut i = 0;
    // KEYS=cycle:col:row:1|0,... presses
    let mut events: Vec<(u64, usize, usize, bool)> = std::env::var("KEYS").ok().map(|s| s.split(',').filter_map(|e| { let f: Vec<&str> = e.split(':').collect(); Some((f[0].parse().ok()?, f[1].parse().ok()?, f[2].parse().ok()?, f[3] == "1")) }).collect()).unwrap_or_default();
    // SCRIPT=col:row,col:row,... taps after a 25M-cycle boot (down 1.5M cycles, then 3M cycles of rest)
    if let Ok(s) = std::env::var("SCRIPT") { let mut at: u64 = std::env::var("START").ok().and_then(|s| s.parse().ok()).unwrap_or(25_000_000); for k in s.split(',') { let f: Vec<&str> = k.split(':').collect(); if f.len() == 2 { let (c, r): (usize, usize) = (f[0].parse().unwrap(), f[1].parse().unwrap()); events.push((at, c, r, true)); let hold: u64 = std::env::var("HOLD").ok().and_then(|h| h.parse().ok()).unwrap_or(1_500_000); events.push((at + hold, c, r, false)); at += hold + 3_000_000; } } }
    events.sort();
    let sample: u64 = std::env::var("SAMPLE").ok().and_then(|s| s.parse().ok()).unwrap_or(0);
    let mut next_sample: u64 = std::env::var("SFROM").ok().and_then(|s| s.parse().ok()).unwrap_or(60_000_000);
    let diff: Vec<u64> = std::env::var("DIFF").ok().map(|s| s.split(',').map(|x| x.parse().unwrap()).collect()).unwrap_or_default();
    let mut snap: Vec<u8> = Vec::new();
    let brk: Option<u16> = std::env::var("BREAK").ok().map(|s| u16::from_str_radix(&s, 16).unwrap());
    if let Ok(w) = std::env::var("WATCHW") { let wa = u16::from_str_radix(&w, 16).unwrap(); m.bus.hook = Some(Box::new(move |is_w, a, v, cyc, pc| { if is_w && a == wa { println!("W {:04x}={:02x} pc {:04x} cyc {}", a, v, pc, cyc); } None })); }
    let mut ei = 0;
    let mut ring: Vec<u16> = Vec::new();
    while i < n && m.cpu.fault.is_none() { while ei < events.len() && m.bus.cycles >= events[ei].0 { m.set_key(events[ei].1, events[ei].2, events[ei].3); ei += 1; } if sample > 0 && m.bus.cycles >= next_sample { println!("S {} [{}] [{}] A{:?}", m.bus.cycles, m.text(0), m.text(1), m.annunciators()); next_sample += sample; } if diff.len() == 2 { if snap.is_empty() && m.bus.cycles >= diff[0] { snap = m.bus.ram.clone(); } else if !snap.is_empty() && m.bus.cycles >= diff[1] { let d: Vec<String> = (0x40..0x3e00).filter(|&a| snap[a] != m.bus.ram[a]).map(|a| format!("{:04x}:{:02x}->{:02x}", a, snap[a], m.bus.ram[a])).collect(); println!("DIFF {}", d.join(" ")); snap = vec![0]; } } if brk == Some(m.cpu.pc) { let sp = m.cpu.sp as usize; println!("BREAK {:04x} cycles {} a {:02x} x {:02x} y {:02x} stack {:02x?}", m.cpu.pc, m.bus.cycles, m.cpu.a, m.cpu.x, m.cpu.y, &m.bus.ram[0x100 + sp + 1..(0x100 + sp + 9).min(0x200)]); } ring.push(m.cpu.pc); if calltrace { let o = m.bus.ram[0]; let pcv = m.cpu.pc; let op = core35s::cpu::Bus::read(&mut m.bus, pcv); if op == 0x20 { let t = core35s::cpu::Bus::read(&mut m.bus, pcv.wrapping_add(1)) as u16 | (core35s::cpu::Bus::read(&mut m.bus, pcv.wrapping_add(2)) as u16) << 8; if seen.insert((t, o)) && seen.len() < 400 { println!("call {:04x} -> {:04x} bank {} cyc {}", pcv, t, o & 7, m.bus.cycles); } } } if ring.len() > 40 { ring.remove(0); } if i > n.saturating_sub(200000) { *hist.entry(m.cpu.pc).or_default() += 1; } m.step(); i += 1; }
    if std::env::var("RING").is_ok() { println!("last pcs {:04x?}", ring); }
    if std::env::var("HIST").is_ok() { let mut h: Vec<_> = hist.into_iter().collect(); h.sort_by(|a, b| b.1.cmp(&a.1)); println!("hot {:04x?}", &h[..h.len().min(24)]); println!("regreads {:?}", m.bus.reg_reads.iter().enumerate().filter(|x| *x.1 > 0).map(|(a, n)| (format!("{a:02x}"), *n)).collect::<Vec<_>>()); }
    for h in &m.bus.rom_hits { println!("rom watch: cycle {} addr {:04x}", h.0, h.1); }
    for l in log.borrow().iter() { println!("{l}"); }
    println!("pc {:04x} cycles {} fault {:?} sp {:02x} a {:02x} x {:02x} y {:02x}", m.cpu.pc, m.cpu.cycles, m.cpu.fault, m.cpu.sp, m.cpu.a, m.cpu.x, m.cpu.y);
    let lcd = (0x3e00..0x4000).filter(|&a| m.bus.ram[a] != 0).count();
    println!("LCD bytes non-zero: {lcd}  line0 [{}] line1 [{}]", m.text(0), m.text(1));
    if let Ok(path) = std::env::var("DUMP") { std::fs::write(path, [m.bus.ram.clone(), m.bus.store.clone()].concat()).unwrap(); }
    if std::env::var("RAMDUMP").is_ok() { let a: Vec<u32> = std::env::var("RAMDUMP").unwrap().split(',').map(|s| u32::from_str_radix(s, 16).unwrap()).collect(); for x in a { println!("ram[{:04x}]={:02x}", x, m.bus.ram[x as usize]); } }
    if std::env::var("PIX").is_ok() { for y in 0..14 { let s: String = (0..70).map(|x| if m.pixel(x, y) { '#' } else { '.' }).collect(); println!("{s}"); } println!("annunciators {:?}", m.annunciators()); for c in 0..12 { println!("cell {c} {} {:02x?}", m.char_at(0, c), m.cell_columns(1, c)); } }
    if std::env::var("LCDDUMP").is_ok() {
        for row in 0..32 { let a = 0x3e00 + row * 16; let bytes: Vec<String> = (0..16).map(|i| format!("{:02x}", m.bus.ram[a + i])).collect(); if m.bus.ram[a..a + 16].iter().any(|&b| b != 0) { println!("{a:04x}: {}", bytes.join(" ")); } }
    }
}
