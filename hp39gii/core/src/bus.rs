// Memory and devices: flat RAM (the firmware identity-maps what it uses), the SDRAM window,
// the high vector page and the STMP3770 register window (SET/CLR/TOG aliases, APBH DMA, GPMI, NAND).
use crate::nand::Nand;
use std::collections::{HashMap, VecDeque};

pub const RAM_SIZE: usize = 0x0200_0000; // 32 MB (the firmware stays below 0x1F00000 + stacks)
const SDRAM_BASE: u32 = 0x4000_0000;
const SDRAM_SIZE: u32 = 0x0200_0000;
const APBH: u32 = 0x8000_4000;
const DEMAND_BASE: u32 = 0xEE00_0000;   // the firmware's pool lives at 0xEE700000; it never maps it (the real abort handler does it on first use)
const DEMAND_SIZE: u32 = 0x0100_0000;

pub const KEY_QUEUE_MAX: usize = 16;

pub struct Bus {
    pub ram: Vec<u8>,
    sdram: HashMap<u32, Box<[u8; 4096]>>,
    pt: Vec<u8>,
    pub mmio: HashMap<u32, u32>,
    pub tick_pending: bool,
    /// The panel's annunciator cells as the firmware last wrote them (SHIFT, second, A..Z, a..z, hourglass, transfer, battery, three bar cells), and the panel port's command state.
    pub ann: [u8; 10], pub ann_seen_battery: bool, lcd_cmd: u32, lcd_args: Vec<u32>, lcd_x: u32, lcd_y: u32,
    pub force: bool,
    /// The tick at which the firmware last waited for the next one (it is idle then, not busy).
    pub last_idle: u64,
    pub ticks: u64,
    pub keyq: VecDeque<u8>,
    pub faults: u32,
    pub first_fault: Option<(u32, bool)>,
    pub uninit_fw_only: bool,   // debug: with --uninit-fw, reads made by our own runtime (pc >= 0x700000) are not counted
    pub uninit: Option<(Vec<u8>, HashMap<u32, (u32, u32)>)>,   // debug: bytes of low RAM never written, and reads of them: address -> (count, pc)
    pub cur_pc: u32,
    pub wwatch: Option<(u32, u32)>,   // debug: report writes in this range
    pub wval: Option<u32>,   // debug: report 32-bit writes of this value
    pub rwatch: Option<(u32, u32)>,   // debug: report 32-bit reads in this range
    nand: Nand,
    gpmi: HashMap<u32, u32>,
    sema: [u32; 8],
    /// The calculator's data drive: DISK_SECTORS sectors of 512 bytes, stored in 4 KiB pieces, only what was written.
    disk: HashMap<u32, Box<[u8; 4096]>>,
    disk_regs: [u32; 4],
    pub log: bool,
    pub disk_reads: u64,
    pub disk_writes: u64,
}
pub const DISK_SECTORS: u32 = 32768;

fn reg_default(base: u32) -> u32 { if base & 0x1FFF == 0 { 0xC000_0000 } else { 0 } }

impl Bus {
    /// A key event for the firmware to read. Only so many wait: a program that polls ISKEYDOWN and never reads keys must not
    /// collect every auto-repeat of a held key and have them all typed when it ends. A key pressed while the queue is full is lost.
    pub fn queue_key(&mut self, code: u8) { if self.keyq.len() < KEY_QUEUE_MAX { self.keyq.push_back(code); } }

    pub fn new() -> Bus {
        let mut mmio = HashMap::new();
        for (a, v) in [
            (0x8001_C310u32, 0u32), (0x8006_4000, 0xFE00_0000), (0x8004_0020, 1), (0x8004_0030, 3),
            (0x8005_C010, 0xF000_0000), (0x8004_40B0, 0), (0x8000_C0B0, 0x8000_0000), (0x8000_8070, 0),
            (0x8004_40D0, 500 << 16),
        ] { mmio.insert(a, v); }
        let mut b = Bus {
            ram: vec![0; RAM_SIZE], sdram: HashMap::new(), pt: vec![0; 0x10000], mmio,
            tick_pending: false, force: false, last_idle: 0, ticks: 0, keyq: VecDeque::new(), faults: 0, first_fault: None,
            uninit: None, uninit_fw_only: false, cur_pc: 0, wval: None, rwatch: None, wwatch: None, nand: Nand::new(), gpmi: HashMap::new(), sema: [0; 8], disk: HashMap::new(), disk_regs: [0; 4], log: false, disk_reads: 0, disk_writes: 0, ann: [0; 10], ann_seen_battery: false, lcd_cmd: 0, lcd_args: Vec::new(), lcd_x: 0, lcd_y: 0,
        };
        for (sec, d) in crate::fat::format(DISK_SECTORS) { let pg = b.disk.entry(sec >> 3).or_insert_with(|| Box::new([0; 4096])); let o = ((sec & 7) * 512) as usize; pg[o..o + 512].copy_from_slice(&d); }
        b
    }
    /// Everything but the main memory (which the machine saves page by page against the firmware image).
    pub fn save_devices(&self, w: &mut crate::state::W) {
        let mut m: Vec<(&u32, &u32)> = self.mmio.iter().collect(); m.sort();
        w.u32(m.len() as u32); for (a, v) in m { w.u32(*a); w.u32(*v); }
        let mut g: Vec<(&u32, &u32)> = self.gpmi.iter().collect(); g.sort();
        w.u32(g.len() as u32); for (a, v) in g { w.u32(*a); w.u32(*v); }
        w.words(&self.sema);
        w.u8(self.tick_pending as u8); w.u8(self.force as u8); w.u64(self.ticks);
        w.u32(self.keyq.len() as u32); for &k in &self.keyq { w.u8(k); }
        w.bytes(&self.pt);
        let mut s: Vec<&u32> = self.sdram.keys().collect(); s.sort();
        w.u32(s.len() as u32); for &k in s { w.u32(k); w.bytes(&self.sdram[&k][..]); }
        let mut k: Vec<&u32> = self.disk.keys().collect(); k.sort();
        w.u32(k.len() as u32); for &x in k { w.u32(x); w.bytes(&self.disk[&x][..]); }
        self.nand.save(w);
    }
    /// The transfers a program can be in the middle of: the drive's sector and buffer, written before its command, and the
    /// panel port's command with its arguments. (They follow the rest of a saved state: older ones end without them.)
    pub fn save_transfers(&self, w: &mut crate::state::W) {
        w.words(&self.disk_regs);
        w.u32(self.lcd_cmd); w.u32(self.lcd_x); w.u32(self.lcd_y); w.words(&self.lcd_args);
    }
    pub fn load_transfers(&mut self, r: &mut crate::state::R) -> Result<(), String> {
        let d = r.words()?; if d.len() != 4 { return Err("saved state does not fit".into()); } self.disk_regs.copy_from_slice(&d);
        self.lcd_cmd = r.u32()?; self.lcd_x = r.u32()?; self.lcd_y = r.u32()?; self.lcd_args = r.words()?;
        Ok(())
    }
    /// One data word to the panel port. The panel is written in pages of one byte per column; the annunciators are the single-byte cells
    /// outside the picture (page 0 to 7 at columns 6, 17, 30, 43, 55, 63, 69, 75, 76 and 78).
    fn lcd_data(&mut self, v: u32) {
        match self.lcd_cmd {
            0x2a | 0x2b => {
                self.lcd_args.push(v);
                if self.lcd_args.len() == 2 {
                    let w = (self.lcd_args[0] << 8) | self.lcd_args[1];
                    if self.lcd_cmd == 0x2a { self.lcd_x = w } else { self.lcd_y = w }
                }
            }
            0x2c => {
                const CELLS: [(u32, u32); 10] = [(6, 6), (17, 4), (30, 2), (43, 0), (55, 1), (63, 3), (69, 5), (75, 7), (76, 7), (78, 7)];
                if let Some(i) = CELLS.iter().position(|&c| c == (self.lcd_x, self.lcd_y)) {
                    self.ann[i] = (v & 0xff != 0) as u8;
                    if i >= 6 && v & 0xff != 0 { self.ann_seen_battery = true; }
                }
            }
            _ => {}
        }
    }
    /// Annunciator mask for the page: bit 0 left arrow, 1 right arrow, 2 A..Z, 3 a..z, 4 hourglass, 5 transfer, 6 battery outline, 7 to 9 the three battery cells (the page draws four segments, as on the glass, the last two together).
    /// The firmware lights the battery only when its power driver reports a level; the emulated one reports none, so the battery shows full.
    pub fn annunciators(&self) -> u32 {
        let mut m = 0u32;
        for i in 0..6 { m |= (self.ann[i] as u32) << i; }
        if self.ann_seen_battery {
            m |= (self.ann[6] as u32) << 6; for k in 0..3 { m |= (self.ann[7 + k] as u32) << (7 + k); }
        } else { m |= 0x3C0; }
        m
    }
    pub fn load_devices(&mut self, r: &mut crate::state::R) -> Result<(), String> {
        self.mmio.clear(); for _ in 0..r.u32()? { let a = r.u32()?; let v = r.u32()?; self.mmio.insert(a, v); }
        self.gpmi.clear(); for _ in 0..r.u32()? { let a = r.u32()?; let v = r.u32()?; self.gpmi.insert(a, v); }
        let s = r.words()?; if s.len() != 8 { return Err("saved state does not fit".into()); } self.sema.copy_from_slice(&s);
        self.tick_pending = r.u8()? != 0; self.force = r.u8()? != 0; self.ticks = r.u64()?;
        self.keyq.clear(); for _ in 0..r.u32()? { let k = r.u8()?; self.keyq.push_back(k); }
        let pt = r.bytes()?; if pt.len() != self.pt.len() { return Err("saved state does not fit".into()); } self.pt.copy_from_slice(pt);
        self.sdram.clear();
        for _ in 0..r.u32()? { let k = r.u32()?; let d = r.bytes()?; if d.len() != 4096 { return Err("saved state does not fit".into()); } let mut b = Box::new([0u8; 4096]); b.copy_from_slice(d); self.sdram.insert(k, b); }
        self.disk.clear();
        for _ in 0..r.u32()? { let k = r.u32()?; let d = r.bytes()?; if d.len() != 4096 { return Err("saved state does not fit".into()); } let mut b = Box::new([0u8; 4096]); b.copy_from_slice(d); self.disk.insert(k, b); }
        self.nand.load(r)
    }
    /// One sector between memory (identity mapped) and the data drive: command 1 = read, 2 = write.
    fn disk_io(&mut self, cmd: u32) {
        let (sec, buf) = (self.disk_regs[0], self.disk_regs[1]);
        if sec >= DISK_SECTORS { self.disk_regs[3] = 1; return; }
        self.disk_regs[3] = 0;
        if self.log { eprintln!("disk {} sector {} buffer {:x} pc {:x}", if cmd == 1 { "read" } else { "write" }, sec, buf, self.cur_pc); }
        let (pg, off) = (sec >> 3, ((sec & 7) * 512) as usize);
        if cmd == 1 { self.disk_reads += 1; } else if cmd == 2 { self.disk_writes += 1; }
        if cmd == 1 {
            let data: Vec<u8> = match self.disk.get(&pg) { Some(p) => p[off..off + 512].to_vec(), None => vec![0; 512] };
            self.write_block(buf, &data);
        } else if cmd == 2 {
            let data = self.read_block(buf, 512);
            let p = self.disk.entry(pg).or_insert_with(|| Box::new([0; 4096]));
            p[off..off + 512].copy_from_slice(&data);
        }
    }
    fn fault(&mut self, a: u32, w: bool) { self.faults += 1; if self.first_fault.is_none() { self.first_fault = Some((a, w)); if self.log { eprintln!("first fault at {:x} ({}) by pc {:x} t={}", a, if w { "write" } else { "read" }, self.cur_pc, self.ticks); } } }

    // ---- plain memory access -------------------------------------------------------
    #[inline] fn track_r(&mut self, a: u32, n: u32) {
        if a >= 0xE8000 { return; }
        let pc = self.cur_pc;
        if self.uninit_fw_only && pc >= 0x700000 { return; }
        if let Some((w, m)) = self.uninit.as_mut() { for k in 0..n { let x = (a + k) as usize; if w[x >> 3] & (1 << (x & 7)) == 0 { let e = m.entry(a + k).or_insert((0, pc)); e.0 += 1; } } }
    }
    #[inline] fn track_w(&mut self, a: u32, n: u32) {
        if a >= 0xE8000 { return; }
        if let Some((w, _)) = self.uninit.as_mut() { for k in 0..n { let x = (a + k) as usize; w[x >> 3] |= 1 << (x & 7); } }
    }
    pub fn read8(&mut self, a: u32) -> u8 {
        if self.uninit.is_some() { self.track_r(a, 1); }
        if (a as usize) < RAM_SIZE { return self.ram[a as usize]; }
        self.read_slow(a, 1) as u8
    }
    pub fn read16(&mut self, a: u32) -> u16 {
        if self.uninit.is_some() { self.track_r(a, 2); }
        if (a as usize) + 1 < RAM_SIZE { let i = a as usize; return u16::from_le_bytes([self.ram[i], self.ram[i + 1]]); }
        self.read_slow(a, 2) as u16
    }
    pub fn read32(&mut self, a: u32) -> u32 {
        if self.uninit.is_some() { self.track_r(a, 4); }
        if let Some((lo, hi)) = self.rwatch { if a >= lo && a < hi { eprintln!("rwatch {:x} read by {:x} t={}", a, self.cur_pc, self.ticks); } }
        if (a as usize) + 3 < RAM_SIZE { let i = a as usize; return u32::from_le_bytes([self.ram[i], self.ram[i + 1], self.ram[i + 2], self.ram[i + 3]]); }
        self.read_slow(a, 4)
    }
    pub fn write8(&mut self, a: u32, v: u8) {
        if self.uninit.is_some() { self.track_w(a, 1); }
        if let Some((lo, hi)) = self.wwatch { if a >= lo && a < hi { eprintln!("wwatch {:x} <- {:x} by pc {:x} lr? t={}", a, v as u32, self.cur_pc, self.ticks); } }
        if (a as usize) < RAM_SIZE { self.ram[a as usize] = v; return; }
        self.write_slow(a, 1, v as u32)
    }
    pub fn write16(&mut self, a: u32, v: u16) {
        if self.uninit.is_some() { self.track_w(a, 2); }
        if let Some((lo, hi)) = self.wwatch { if a >= lo && a < hi { eprintln!("wwatch {:x} <- {:x} by pc {:x} lr? t={}", a, v as u32, self.cur_pc, self.ticks); } }
        if (a as usize) + 1 < RAM_SIZE { let i = a as usize; let b = v.to_le_bytes(); self.ram[i] = b[0]; self.ram[i + 1] = b[1]; return; }
        self.write_slow(a, 2, v as u32)
    }
    pub fn write32(&mut self, a: u32, v: u32) {
        if self.uninit.is_some() { self.track_w(a, 4); }
        if self.wval == Some(v) { eprintln!("wval {:x} <- {:x} by pc {:x} t={}", a, v, self.cur_pc, self.ticks); }
        if let Some((lo, hi)) = self.wwatch { if a >= lo && a < hi { eprintln!("wwatch {:x} <- {:x} by pc {:x} lr? t={}", a, v as u32, self.cur_pc, self.ticks); } }
        if (a as usize) + 3 < RAM_SIZE { let i = a as usize; self.ram[i..i + 4].copy_from_slice(&v.to_le_bytes()); return; }
        self.write_slow(a, 4, v)
    }
    fn side(&mut self, a: u32) -> Option<&mut [u8]> {
        if a >= SDRAM_BASE && a < SDRAM_BASE + SDRAM_SIZE {
            let pg = self.sdram.entry(a >> 12).or_insert_with(|| Box::new([0; 4096]));
            Some(&mut pg[(a & 0xFFF) as usize..])
        } else if (DEMAND_BASE..DEMAND_BASE + DEMAND_SIZE).contains(&a) {
            // memory the firmware reserves in a window of its own address space and commits as it uses it (zero until written)
            let alias = SDRAM_BASE + SDRAM_SIZE / 2 + (a - DEMAND_BASE);
            let pg = self.sdram.entry(alias >> 12).or_insert_with(|| Box::new([0; 4096]));
            Some(&mut pg[(a & 0xFFF) as usize..])
        } else if a >= 0xFFFF_0000 { let i = (a & 0xFFFF) as usize; Some(&mut self.ram[i..]) }    // the firmware maps the high vector page onto physical 0
        else if (0x800C_0000..0x800D_0000).contains(&a) { let i = (a & 0xFFFF) as usize; Some(&mut self.pt[i..]) }
        else { None }
    }
    fn read_slow(&mut self, a: u32, n: usize) -> u32 {
        if (0x8000_0000..0x8010_0000).contains(&a) && !(0x800C_0000..0x800D_0000).contains(&a) { return self.mmio_read(a, n); }
        let mut v = 0u32;
        for k in 0..n {
            let ad = a.wrapping_add(k as u32);
            match self.side(ad) { Some(s) => v |= (s[0] as u32) << (8 * k), None => { self.fault(ad, false); } }
        }
        v
    }
    fn write_slow(&mut self, a: u32, n: usize, v: u32) {
        if (0x8000_0000..0x8010_0000).contains(&a) && !(0x800C_0000..0x800D_0000).contains(&a) { self.mmio_write(a, n, v); return; }
        for k in 0..n {
            let ad = a.wrapping_add(k as u32);
            match self.side(ad) { Some(s) => s[0] = (v >> (8 * k)) as u8, None => self.fault(ad, true) }
        }
    }
    pub fn load(&mut self, at: u32, data: &[u8]) {
        for (k, b) in data.iter().enumerate() { self.write8(at + k as u32, *b); }
    }
    pub fn read_block(&mut self, a: u32, n: usize) -> Vec<u8> { (0..n).map(|k| self.read8(a.wrapping_add(k as u32))).collect() }
    pub fn write_block(&mut self, a: u32, d: &[u8]) { for (k, b) in d.iter().enumerate() { self.write8(a.wrapping_add(k as u32), *b); } }

    // ---- register window --------------------------------------------------------------
    fn mmio_read(&mut self, a: u32, n: usize) -> u32 {
        let v = match a {
            0x800F_0000 => { let t = self.tick_pending as u32; self.tick_pending = false; t }
            0x800F_0004 => { self.force = true; self.last_idle = self.ticks; 0 }
            0x800F_0210 => DISK_SECTORS,
            0x800F_020C => self.disk_regs[3],
            0x800F_0020 => self.keyq.pop_front().map(|k| k as u32 | 0x100).unwrap_or(0),   // 0 = no key; else 0x100 | code
            _ => { let base = a & !0xF; *self.mmio.get(&base).unwrap_or(&reg_default(base)) }
        };
        match n { 1 => v & 0xFF, 2 => v & 0xFFFF, _ => v }
    }
    fn mmio_write(&mut self, a: u32, n: usize, v: u32) {
        if a == 0x800F_0300 {
            if self.log {
                match v { 3000 => { eprintln!(); } 2000 | 1000..=1999 => {} x if x < 256 => { eprint!("{}", x as u8 as char); } x => { eprint!(" [{:x}]", x); } }
            }
            return;
        }
        if (0x800F_0200..0x800F_0210).contains(&a) {
            let r = ((a - 0x800F_0200) >> 2) as usize;
            if r < 3 { self.disk_regs[r] = v; }
            if r == 2 { self.disk_io(v); }
            return;
        }
        if a == 0x800F_0100 { self.lcd_cmd = v; self.lcd_args.clear(); return; }
        if a == 0x800F_0104 { self.lcd_data(v); return; }
        if (0x800F_0000..0x800F_0200).contains(&a) { return; }       // emulator control block and the (unused) LCD port
        let base = a & !0xF; let kind = (a & 0xC) >> 2;
        let cur = *self.mmio.get(&base).unwrap_or(&reg_default(base));
        let mut new = if n == 4 { [v, cur | v, cur & !v, cur ^ v][kind as usize] } else { v };
        if base & 0x1FFF == 0 && new & 0x8000_0000 != 0 { new |= 0x4000_0000; }
        if base == 0x8008_0140 { new &= !2; }
        self.mmio.insert(base, new);
        if (APBH..APBH + 0x1000).contains(&base) { self.apbh_write(base - APBH, v); }
    }
    fn reg(&self, off: u32) -> u32 { *self.mmio.get(&(APBH + off)).unwrap_or(&0) }
    fn set_reg(&mut self, off: u32, v: u32) { self.mmio.insert(APBH + off, v); }

    // ---- APBH DMA --------------------------------------------------------------------
    fn apbh_write(&mut self, off: u32, val: u32) {
        if off == 0 {
            let rst = (val >> 16) & 0xFF;
            if rst != 0 {
                let r = self.reg(0) & !(0xFF << 16); self.set_reg(0, r);
                for n in 0..8 { if rst >> n & 1 != 0 { self.sema[n] = 0; } }
            }
            return;
        }
        if off < 0x40 { return; }
        let (n, r) = ((off - 0x40) / 0x70, (off - 0x40) % 0x70);
        if n < 8 && r == 0x40 {
            let n = n as usize;
            self.sema[n] += val & 0xFF;
            let k = off & !0xF;
            let v = (self.reg(k) & !0xFF_0000) | (self.sema[n] << 16);
            self.set_reg(k, v);
            self.run_chain(n);
        }
    }
    pub fn start_chain(&mut self, n: usize, ptr: u32) {
        self.sema[n] = 1;
        self.set_reg(0x40 + 0x70 * n as u32 + 0x10, ptr);
        self.run_chain(n);
    }
    fn run_chain(&mut self, n: usize) {
        let base = 0x40 + 0x70 * n as u32;
        let mut ptr = self.reg(base + 0x10);
        let mut guard = 0;
        while self.sema[n] > 0 && guard < 64 {
            guard += 1;
            let nxt = self.read32(ptr); let cmd = self.read32(ptr + 4); let buf = self.read32(ptr + 8);
            let words = ((cmd >> 12) & 0xF) as usize; let count = cmd >> 16; let kind = cmd & 3;
            let pio: Vec<u32> = (0..words).map(|i| self.read32(ptr + 12 + 4 * i as u32)).collect();
            self.set_reg(base, ptr);
            self.execute(kind, count, buf, &pio);
            if cmd >> 6 & 1 != 0 { self.sema[n] = self.sema[n].saturating_sub(1); }
            if cmd >> 3 & 1 != 0 { let r = self.reg(0x10) | (1 << n); self.set_reg(0x10, r); }
            ptr = nxt;
            self.set_reg(base + 0x10, ptr);
            if cmd >> 2 & 1 == 0 && self.sema[n] == 0 { break; }
        }
        self.set_reg((base + 0x40) & !0xF, self.sema[n] << 16);
    }
    fn aux_len(xfer: u32) -> usize { if xfer > 2048 { (xfer - 2048) as usize } else { 19 } }
    fn execute(&mut self, kind: u32, count: u32, buf: u32, pio: &[u32]) {
        if pio.is_empty() { return; }
        for (i, v) in pio.iter().take(6).enumerate() { self.gpmi.insert(i as u32 * 0x10, *v); }
        let g = |s: &Bus, k: u32| *s.gpmi.get(&k).unwrap_or(&0);
        let ctrl0 = g(self, 0);
        let mode = (ctrl0 >> 24) & 3; let asel = (ctrl0 >> 17) & 3; let xfer = ctrl0 & 0xFFFF;
        let ecc = g(self, 0x20); let ecc_on = ecc >> 12 & 1 != 0; let mask = ecc & 0x1FF;
        match mode {
            0 => {
                if ecc_on {
                    let payload = g(self, 0x40); let aux = g(self, 0x50);
                    let mut data = vec![];
                    for i in 0..8u32 { if mask >> i & 1 != 0 { data.extend(self.read_block(payload + 512 * i, 512)); } }
                    if mask >> 8 & 1 != 0 { data.extend(self.read_block(aux, Self::aux_len(xfer))); }
                    self.nand.data_in(&data);
                } else {
                    let data = if kind == 2 { self.read_block(buf, count as usize) } else { vec![] };
                    match asel { 1 => for b in data { self.nand.cmd(b) }, 2 => for b in data { self.nand.addr_byte(b) }, _ => self.nand.data_in(&data) }
                }
            }
            1 => {
                if ecc_on {
                    let payload = g(self, 0x40); let aux = g(self, 0x50);
                    let raw = self.nand.data_out(xfer as usize);
                    let mut pos = 0;
                    // (the transfer may be shorter than the blocks the mask asks for: those get nothing)
                    for i in 0..8u32 { if mask >> i & 1 != 0 { let e = (pos + 512).min(raw.len()); self.write_block(payload.wrapping_add(512 * i), &raw[pos.min(e)..e]); pos += 512; } }
                    if mask >> 8 & 1 != 0 { let l = Self::aux_len(xfer); let e = (pos + l).min(raw.len()); self.write_block(aux, &raw[pos.min(e)..e]); }
                } else {
                    let data = self.nand.data_out(xfer as usize);
                    if kind == 1 { self.write_block(buf, &data); }
                }
            }
            2 => {
                let cmp = g(self, 0x10); let got = self.nand.data_out(1)[0] as u32;
                let ok = (got & (cmp >> 16)) == (cmp & 0xFFFF & (cmp >> 16));
                self.gpmi.insert(0xB0, if ok { 0 } else { 1 });
            }
            _ => {}
        }
    }
}

impl armcpu::cpu::Bus for Bus {
    #[inline] fn read8(&mut self, a: u32) -> u8 { Bus::read8(self, a) }
    #[inline] fn read16(&mut self, a: u32) -> u16 { Bus::read16(self, a) }
    #[inline] fn read32(&mut self, a: u32) -> u32 { Bus::read32(self, a) }
    #[inline] fn write8(&mut self, a: u32, v: u8) { Bus::write8(self, a, v) }
    #[inline] fn write16(&mut self, a: u32, v: u16) { Bus::write16(self, a, v) }
    #[inline] fn write32(&mut self, a: u32, v: u32) { Bus::write32(self, a, v) }
    #[inline] fn wait_for_interrupt(&mut self) { self.force = true; }
}
