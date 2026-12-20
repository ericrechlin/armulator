use core39::Machine;
use std::io::Write;
fn png(path: &str, px: &[u8], w: usize, h: usize, scale: usize) {
    let pal = [255u8, 170, 85, 0];
    let mut raw = vec![];
    for y in 0..h { let mut line = vec![]; for x in 0..w { for _ in 0..scale { line.push(pal[px[y * w + x] as usize]); } } for _ in 0..scale { raw.push(0); raw.extend(&line); } }
    fn crc(d: &[u8]) -> u32 { let mut c = 0xFFFF_FFFFu32; for &b in d { c ^= b as u32; for _ in 0..8 { c = if c & 1 != 0 { 0xEDB8_8320 ^ (c >> 1) } else { c >> 1 }; } } !c }
    fn adler(d: &[u8]) -> u32 { let (mut a, mut b) = (1u32, 0u32); for &x in d { a = (a + x as u32) % 65521; b = (b + a) % 65521; } (b << 16) | a }
    let mut z = vec![0x78, 0x01];
    for (i, ch) in raw.chunks(65535).enumerate() { let last = (i + 1) * 65535 >= raw.len(); z.push(last as u8); z.extend((ch.len() as u16).to_le_bytes()); z.extend((!(ch.len() as u16)).to_le_bytes()); z.extend(ch); }
    z.extend(adler(&raw).to_be_bytes());
    let mut out = b"\x89PNG\r\n\x1a\n".to_vec();
    let mut chunk = |t: &[u8], d: &[u8]| { out.extend((d.len() as u32).to_be_bytes()); let mut c = t.to_vec(); c.extend(d); out.extend(&c); out.extend(crc(&c).to_be_bytes()); };
    let mut ih = vec![]; ih.extend(((w * scale) as u32).to_be_bytes()); ih.extend(((h * scale) as u32).to_be_bytes()); ih.extend([8, 0, 0, 0, 0]);
    chunk(b"IHDR", &ih); chunk(b"IDAT", &z); chunk(b"IEND", &[]);
    std::fs::File::create(path).unwrap().write_all(&out).unwrap();
}
fn main() {
    // run39 FIRMWARE.SB [--ticks N] [--keys TICK:CODE,...] [--png FILE] [--hash] [--trace-chunks]
    let a: Vec<String> = std::env::args().collect();
    let mut m = Machine::new();
    let fw = std::fs::read(&a[1]).expect("firmware");
    if a[1].ends_with(".bin") { m.load_image(&fw); } else { m.load_firmware(&fw).expect("firmware"); }
    let mut ticks = 150u64; let mut pngp = None; let mut rawp: Option<String> = None; let mut hash = false; let mut trace = false; let mut itrace = 0u64; let mut peeks: Vec<(u32, u32)> = vec![]; let mut pokes: Vec<(u32, i32)> = vec![];
    let mut i = 2;
    while i < a.len() {
        match a[i].as_str() {
            "--ticks" => { ticks = a[i + 1].parse().unwrap(); i += 1; }
            "--keys" => { for k in a[i + 1].split(',') { let (t, c) = k.split_once(':').unwrap(); m.press(c.parse().unwrap(), t.parse().unwrap()); } i += 1; }
            "--raw" => { rawp = Some(a[i + 1].clone()); i += 1; }
            "--png" => { pngp = Some(a[i + 1].clone()); i += 1; }
            "--hash" => hash = true,
            "--stublog" => { i += 1; m.stublog = Some(a[i].parse().unwrap()); }
            "--log" => { m.bus.log = true; }
            "--wwatch" => { i += 1; let (a, b) = a[i].split_once(',').unwrap(); m.bus.wwatch = Some((u32::from_str_radix(a, 16).unwrap(), u32::from_str_radix(b, 16).unwrap())); }
            "--rwatch" => { i += 1; let (a, b) = a[i].split_once(',').unwrap(); m.bus.rwatch = Some((u32::from_str_radix(a, 16).unwrap(), u32::from_str_radix(b, 16).unwrap())); }
            "--pctrace" => { i += 1; let (a, b) = a[i].split_once(',').unwrap(); m.pctrace = Some((a.parse().unwrap(), b.parse().unwrap())); }
            "--wval" => { i += 1; m.bus.wval = Some(u32::from_str_radix(&a[i], 16).unwrap()); }
            "--haltfault" => m.halt_fault = true,
            "--pokegen" => { i += 1; pokes = a[i].split(',').map(|x| { let (s, v) = x.split_once(':').unwrap(); (u32::from_str_radix(s, 16).unwrap(), v.parse::<i32>().unwrap()) }).collect(); }
            "--peek" => { i += 1; let (a, b) = a[i].split_once(',').unwrap(); peeks.push((u32::from_str_radix(a, 16).unwrap(), b.parse::<u32>().unwrap())); }
            "--watch" => { i += 1; for x in a[i].split(',') { m.watch.push(u32::from_str_radix(x, 16).unwrap()); } }
            "--callstats" => { m.track_calls = true; }
            "--uninit-const" => { m.bus.uninit_fw_only = true; m.bus.uninit = Some((vec![0u8; 0xE8000 / 8 + 1], Default::default())); }
            "--uninit-fw" => { m.bus.uninit_fw_only = true; m.bus.uninit = Some((vec![0u8; 0xE8000 / 8 + 1], Default::default())); }
            "--uninit" => { m.bus.uninit = Some((vec![0u8; 0xE8000 / 8 + 1], Default::default())); }
            "--trace-chunks" => trace = true,
            "--itrace" => { itrace = a[i + 1].parse().unwrap(); i += 1; }
            _ => {}
        }
        i += 1;
    }
    if itrace > 0 { m.itrace(itrace); return; }
    let t0 = std::time::Instant::now();
    if trace {
        while m.ticks() < ticks {
            m.run(m.chunk);
            let c = &m.cpu;
            println!("{:x} {:x} {:x} {:x} {:x} {:x} {:x} {:x} {:x} {:x}", c.pc, c.cpsr, c.r[0], c.r[1], c.r[2], c.r[3], c.r[4], c.r[13], c.r[14], m.executed);
        }
    } else {
        if !pokes.is_empty() {
            // debug: after start-up, point each given static slot at a fresh integer object holding the value
            m.run_to_tick(200);
            for (n, (slot, v)) in pokes.iter().enumerate() { let g = 0x01D0_0000 + 16 * n as u32; m.bus.write32(g, 0); m.bus.write32(g + 4, *v as u32); m.bus.write32(*slot, g); }
        }
        m.run_to_tick(ticks);
    }
    eprintln!("ticks {} insns {} irqs {} faults {} first {:?} undef {} stubbed {} in {:.2}s", m.ticks(), m.executed, m.irqs, m.bus.faults, m.bus.first_fault, m.cpu.undef_count, m.stubbed.len(), t0.elapsed().as_secs_f64());
    for (pa, n) in peeks { for r in 0..n.div_ceil(8) { let b = pa + r * 32; eprint!("{:x}:", b); for k in 0..8 { eprint!(" {:08x}", m.bus.read32(b + 4 * k)); } eprintln!(); } }
    eprintln!("hi38 {:x} lo20 {:x} {:x} {:x} {:x}", m.bus.read32(0xFFFF0038), m.bus.read32(0x20), m.bus.read32(0x24), m.bus.read32(0x38), m.bus.read32(0xFFFF0020));
    eprintln!("pc {:x} cpsr {:x} vec38 {:x} tick_pending {} sp {:x} lr {:x}", m.cpu.pc, m.cpu.cpsr, m.bus.read32(0x38), m.bus.tick_pending, m.cpu.r[13], m.cpu.r[14]);
    if a.iter().any(|x| x == "--settings") { for i in 0..64u32 { let v = m.bus.read32(0x01E80000 + 4 + 4 * i); if v != 0 { println!("setting {:#x} = {:#x}", i, v); } } }
    if a.iter().any(|x| x == "--callstats") {
        for (k, n) in &m.redirect_hits { println!("redir {:x} {}", k, n); }
        for ((pc, lr), n) in &m.stub_callers { println!("stubcall {:x} {:x} {}", pc, lr, n); }
    }
    if a.iter().any(|x| x == "--stubs") { let mut v: Vec<_> = m.stubbed.iter().collect(); v.sort_by_key(|k| std::cmp::Reverse(*k.1)); for (k, n) in v { eprintln!("stub {:x} {}", k, n); } }
    let const_only = a.iter().any(|x| x == "--uninit-const");   // only words never written by the end of the run
    if let Some((wr, mp)) = &m.bus.uninit {
        let mut v: Vec<_> = mp.iter().filter(|(k, _)| !const_only || wr[(**k >> 3) as usize] & (1 << (**k & 7)) == 0).collect(); v.sort();
        let mut run: Option<(u32, u32, u32, u32)> = None;
        for (a, (n, pc)) in v {
            match run {
                Some((s, e, c, p)) if *a == e => run = Some((s, e + 1, c + n, p)),
                _ => { if let Some((s, e, c, p)) = run { println!("uninit {:x}..{:x} reads {} first pc {:x}", s, e, c, p); } run = Some((*a, *a + 1, *n, *pc)); }
            }
        }
        if let Some((s, e, c, p)) = run { println!("uninit {:x}..{:x} reads {} first pc {:x}", s, e, c, p); }
    }
    if let Some(px) = m.frame() {
        if hash { let mut h = 0xcbf29ce484222325u64; for c in px.chunks(3) { let b = (c[0] << 4) | (c[1] << 2) | c[2]; h ^= b as u64; h = h.wrapping_mul(0x100000001b3); } println!("fbhash {:x}", h); }
        if let Some(p) = rawp { let mut o = Vec::new(); for y in 0..127 { o.extend_from_slice(&px[y * 258..y * 258 + 256]); } std::fs::write(p, o).unwrap(); }
        if let Some(p) = pngp { png(&p, &px, 258, 127, 3); }
    } else { eprintln!("no frame"); }
}
