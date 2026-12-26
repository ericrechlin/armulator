//! HP 39gII emulator core: ARM926EJ-S + the STMP3770 devices the firmware needs.
//! The user supplies HP's firmware.sb; our own open-source runtime (runtime/) replaces the part
//! of the firmware that is encrypted in that file.
pub use armcpu::{cpu, state};
pub mod bus;
pub mod nand;

use bus::Bus;
use cpu::Cpu;
use std::collections::HashMap;

pub const IMAGE_BASE: u32 = 0xE8000;
pub const RUNTIME_BASE: u32 = 0x70_0000;
/// The firmware answers ISKEYDOWN(k) from bit k of a 64-bit mask in its RAM (low word at 0x42E0, high word at 0x42E4) that its
/// key driver keeps up to date. Here the core keeps it: a key is down while it is held (core39_key_down .. core39_key_up) and for at
/// least KEY_HOLD_MIN ticks (100 ms) after a key event, so that a tap is seen by a program that polls. Not for the modifier keys
/// (ALPHA, SHIFT, ON): the firmware's own key handler asks whether they are down when the next key arrives, to tell "SHIFT, then a key"
/// from "SHIFT and a key together", so they count as down only while they are held.
/// ON is down for KEY_HOLD_MIN as well when it is pressed while the firmware is at work: a running program is stopped by finding ON
/// down here, and never reads the key itself.
pub const KEY_STATE: u32 = 0x42E0;
pub const KEY_HOLD_MIN: u64 = 10;
const ON: u8 = 46;
fn is_modifier(code: u8) -> bool { matches!(code, 36 | 41 | 46) }
pub const LOW: u32 = 0x1000;
const HOOKS_IN_A_ROW: u32 = 10_000;       // more answered library calls than this with no instruction between them is a loop
pub const TICK_INSNS: u64 = 1_000_000;    // instructions to a tick unless set otherwise (100 MIPS)
pub const FB_PTR_OBJ: u32 = 0x91A8;       // pointer to the screen object; its +0x10 is the bitmap
pub const FB_ROWS: usize = 127;
pub const FB_ROW_BYTES: usize = 86;       // 86 bytes of three pixels = 258 columns (the panel shows 256)
const RUNTIME: &[u8] = include_bytes!("../runtime/runtime.bin");
const REDIRECTS: &str = include_str!("../runtime/redirects.txt");
const ENTRY: u32 = 0x70_0000;

pub mod fat;
fn fnv(d: &[u8]) -> u64 { let mut h = 0xcbf29ce484222325u64; for &b in d { h = (h ^ b as u64).wrapping_mul(0x100000001b3); } h }

/// What tells a calculator that lost its way from one that is at work (see `sound`). Not part of a saved state.
#[derive(Default)]
struct Health {
    missed: u64,                 // ticks in a row whose interrupt the firmware did not take
    faults: u32, fault_at: Option<u64>,   // memory faults up to the last tick, and the last tick with new ones
    lost_at: Option<u64>,        // since when it is not on its way (the tick)
    irqs: u64,                   // interrupts taken before the start or the load
    running: bool,               // inside run(): still set when that ended with an error
}
const LOST_TICKS: u64 = 3;       // interrupts are off for microseconds; the third tick missed in a row is no such moment
const FAULT_TICKS: u64 = 100;    // this long after a memory fault the memory is not trusted

pub struct Machine {
    pub cpu: Cpu,
    pub bus: Bus,
    redirects: HashMap<u32, u32>,
    inside: Vec<bool>,           // redirect hooks inside the image, per halfword
    pub executed: u64,
    since_tick: u64,
    health: Health,
    pub chunk: u64,
    pub tick_insns: u64,         // instructions the processor gets to one 10 ms tick: its speed
    pub fast_idle: bool,
    pub count_hooks: bool,
    pub track_calls: bool,                          // debug: count redirect hits and stubbed calls with their callers
    pub redirect_hits: HashMap<u32, u32>,
    pub stub_callers: HashMap<(u32, u32), u32>,
    pub stubbed: HashMap<u32, u32>,
    sched: Vec<(u64, u8)>,
    on_at: u64,
    on_for: u64,
    pub irqs: u64,
    pub halted: bool,
    pub halt_fault: bool,             // debug: stop at the first bus fault
    pub pctrace: Option<(u64, u64)>,  // debug: print every executed pc from this tick, for this many ticks
    pub key_hold_until: [u64; 64], pub key_down: u64, press_holds: Vec<(u64, u8, u64)>,   // which keys count as held (see KEY_STATE)
    pub watch: Vec<u32>,         // debug: print registers whenever one of these addresses is about to run
    pub stublog: Option<u64>,    // debug: print every call of a missing library function from this tick on
    image: Vec<u8>,              // the firmware image as loaded: saved states keep only what differs from it
    checkpoint: Option<Vec<u8>>, // the whole machine as it was when the last key press was about to start something
    checkpoint_tick: u64,
}

/// A checkpoint is taken when a key is waiting and the firmware has been idle just before: not more often than this.
const CHECKPOINT_EVERY: u64 = 30;
/// A calculator that has not once been idle for this long is busy (a program that never ends, or lost).
const BUSY_TICKS: u64 = 200;

/// Parse an SB 1.x bootstream and return the clear-text sections by name.
pub fn parse_sb(data: &[u8]) -> Result<Vec<(String, Vec<u8>)>, String> {
    if data.len() < 0x60 || &data[20..24] != b"STMP" { return Err("not an SB image".into()); }
    let le32 = |o: usize| u32::from_le_bytes([data[o], data[o + 1], data[o + 2], data[o + 3]]);
    let le16 = |o: usize| u16::from_le_bytes([data[o], data[o + 1]]) as usize;
    let header_blocks = le16(24 + 1 + 1 + 2 + 4 + 4 + 4 + 2 + 2);
    let sections = le16(24 + 1 + 1 + 2 + 4 + 4 + 4 + 2 + 2 + 2);
    let mut out = vec![];
    for i in 0..sections {
        let o = header_blocks * 16 + i * 16;
        if o + 16 > data.len() { return Err("truncated section table".into()); }
        let mut id = [data[o], data[o + 1], data[o + 2], data[o + 3]]; id.reverse();
        // (checked: where sizes are 32 bits, as in the page, a block count times 16 or the sum of the two can wrap around)
        let blocks = |o: usize| (le32(o) as usize).checked_mul(16);
        let section = blocks(o + 4).zip(blocks(o + 8)).and_then(|(off, size)| data.get(off..off.checked_add(size)?));
        if let (true, Some(section)) = (le32(o + 12) & 2 != 0, section) {
            out.push((String::from_utf8_lossy(&id).to_string(), section.to_vec()));
        }
    }
    Ok(out)
}

/// The redirects in a redirects.txt: address in the firmware -> function of the runtime.
fn redirects_in(text: &str) -> HashMap<u32, u32> {
    let mut redirects = HashMap::new();
    for l in text.lines() {
        let l = l.split('#').next().unwrap_or("").trim();
        let mut it = l.split_whitespace();
        if let (Some(a), Some(t)) = (it.next(), it.next()) {
            redirects.insert(u32::from_str_radix(a, 16).unwrap(), u32::from_str_radix(t, 16).unwrap());
        }
    }
    redirects
}
/// Which halfwords of the image have a redirect (what `hook` looks at first).
fn redirects_inside(redirects: &HashMap<u32, u32>) -> Vec<bool> {
    let mut inside = vec![false; 0x40_0000];
    for &a in redirects.keys() {
        if a >= IMAGE_BASE { if let Some(here) = inside.get_mut((a >> 1) as usize - (IMAGE_BASE >> 1) as usize) { *here = true; } }
    }
    inside
}

impl Machine {
    pub fn new() -> Machine {
        let redirects = redirects_in(REDIRECTS);
        let inside = redirects_inside(&redirects);
        let mut m = Machine {
            cpu: Cpu::new(), bus: Bus::new(), key_hold_until: [0; 64], key_down: 0, press_holds: vec![], redirects, inside, executed: 0, since_tick: 0, health: Health::default(), chunk: 20000,
            tick_insns: TICK_INSNS,
            fast_idle: false, count_hooks: false, track_calls: false, redirect_hits: HashMap::new(), stub_callers: HashMap::new(), stubbed: HashMap::new(), sched: vec![], on_at: 30, on_for: 350, irqs: 0, stublog: None, watch: vec![], pctrace: None, halt_fault: false, halted: false, image: vec![], checkpoint: None, checkpoint_tick: 0,
        };
        m.bus.load(RUNTIME_BASE, RUNTIME);
        m
    }
    /// Load the clear-text application section from a firmware.sb and get ready to start.
    pub fn load_firmware(&mut self, sb: &[u8]) -> Result<(), String> {
        let secs = parse_sb(sb)?;
        let hv = secs.iter().find(|(n, _)| n == "hvmi").ok_or("no hvmi section")?;
        self.load_image(&hv.1);
        Ok(())
    }
    pub fn load_image(&mut self, hvmi: &[u8]) {
        self.bus.load(IMAGE_BASE, hvmi);
        self.image = hvmi.to_vec();
        self.cpu = Cpu::new();
        self.cpu.set_cpsr(0xD3);
        self.cpu.pc = ENTRY;
    }
    /// The whole machine as bytes: processor, devices, and every 4 KiB page of memory that differs from a fresh start.
    /// Pages inside the firmware image are compared with the image, the others with zero.
    pub fn save_state(&self) -> Vec<u8> {
        let mut w = state::W(Vec::new());
        w.0.extend_from_slice(b"S39\x03");
        w.u64(fnv(&self.image));
        self.cpu.save(&mut w);
        w.u64(self.executed); w.u64(self.since_tick); w.u64(self.irqs);
        w.u32(self.sched.len() as u32); for &(t, c) in &self.sched { w.u64(t); w.u8(c); }
        self.bus.save_devices(&mut w);
        let (img0, img1) = (IMAGE_BASE as usize, IMAGE_BASE as usize + self.image.len());
        let mut pages = vec![];
        for pg in 0..self.bus.ram.len() / 4096 {
            let (a, b) = (pg * 4096, pg * 4096 + 4096);
            let cur = &self.bus.ram[a..b];
            let same = if a >= img0 && b <= img1 { cur == &self.image[a - img0..b - img0] } else if a >= img1 || b <= img0 { cur.iter().all(|&x| x == 0) } else { false };
            if !same { pages.push(pg as u32); }
        }
        w.u32(pages.len() as u32);
        for pg in pages { w.u32(pg); w.0.extend_from_slice(&self.bus.ram[pg as usize * 4096..pg as usize * 4096 + 4096]); }
        w.0.extend_from_slice(&self.bus.ann);
        self.bus.save_transfers(&mut w);
        // Hold deadlines use the same clock as the saved bus. The physical keyboard belongs to the host.
        for &until in &self.key_hold_until { w.u64(until); }
        w.u32(self.press_holds.len() as u32);
        for &(at, code, until) in &self.press_holds { w.u64(at); w.u8(code); w.u64(until); }
        w.0
    }
    /// Restore a state saved by `save_state` from the same firmware (load the firmware first).
    pub fn load_state(&mut self, d: &[u8]) -> Result<(), String> {
        self.restore(d)?;
        self.checkpoint = None;
        self.checkpoint_tick = 0;
        Ok(())
    }
    // An internal rollback can use the same checkpoint again.
    fn restore(&mut self, d: &[u8]) -> Result<(), String> {
        if d.len() < 4 || &d[..3] != b"S39" || !matches!(d[3], 2 | 3) { return Err("not a saved state".into()); }
        let mut r = state::R { d, p: 4 };
        if r.u64()? != fnv(&self.image) { return Err("saved with a different firmware".into()); }
        let mut cpu = Cpu::new(); cpu.load(&mut r)?;
        let (executed, since_tick, irqs) = (r.u64()?, r.u64()?, r.u64()?);
        let mut sched = vec![]; for _ in 0..r.u32()? { let t = r.u64()?; let c = r.u8()?; sched.push((t, c)); }
        // The memory is the image plus the saved pages, the runtime among them.
        let mut bus = Bus::new(); bus.load(IMAGE_BASE, &self.image);
        bus.load_devices(&mut r)?;
        for _ in 0..r.u32()? {
            let pg = r.u32()? as usize; if pg >= bus.ram.len() / 4096 { return Err("saved state does not fit".into()); }
            let page = r.take_page()?; bus.ram[pg * 4096..pg * 4096 + 4096].copy_from_slice(page);
        }
        for i in 0..10 { bus.ann[i] = r.u8()?; }
        bus.ann_seen_battery = bus.ann[6..].iter().any(|&x| x != 0);
        bus.load_transfers(&mut r)?;
        let mut holds = [0; 64];
        let mut scheduled = Vec::new();
        if d[3] == 3 {
            for until in &mut holds { *until = r.u64()?; }
            for _ in 0..r.u32()? { scheduled.push((r.u64()?, r.u8()?, r.u64()?)); }
        }
        if r.p != d.len() { return Err("extra data after saved state".into()); }
        // A physical key cannot stay down across a restore. Clear its old bit even before
        // the next tick, without bringing a newly queued tap forward by one tick.
        for half in 0..2 {
            let addr = KEY_STATE + 4 * half as u32;
            let mut mask = bus.read32(addr);
            for bit in 0..32 {
                if holds[32 * half + bit] <= bus.ticks { mask &= !(1 << bit); }
            }
            bus.write32(addr, mask);
        }
        self.key_down = 0;
        self.key_hold_until = holds;
        self.press_holds = scheduled;
        self.cpu = cpu; self.bus = bus; self.bus.last_idle = self.bus.ticks; self.executed = executed; self.since_tick = since_tick; self.irqs = irqs; self.sched = sched;
        self.health = Health { faults: self.bus.faults, irqs, ..Health::default() };
        Ok(())
    }
    /// A key counts as held for at least `ticks` ticks from now.
    pub fn hold_key(&mut self, code: u8, ticks: u64) { if is_modifier(code) && !(code == ON && self.running()) { return; } let t = self.bus.ticks + ticks; let c = (code & 63) as usize; self.key_hold_until[c] = self.key_hold_until[c].max(t); }
    /// Press and hold a key from `at_tick` for `hold` ticks (a key event is delivered once, at `at_tick`).
    pub fn press_for(&mut self, code: u8, at_tick: u64, hold: u64) { self.press(code, at_tick); self.press_holds.push((at_tick, code, at_tick + hold)); }
    /// The key goes down and stays down until key_release: one key event now, and ISKEYDOWN answers true meanwhile.
    pub fn key_press_hold(&mut self, code: u8) { self.checkpoint_before_key(); self.bus.queue_key(code); self.key_down |= 1 << (code & 63); }
    pub fn key_release(&mut self, code: u8) { self.key_down &= !(1u64 << (code & 63)); self.hold_key(code, KEY_HOLD_MIN); }   // (a modifier does not linger)
    pub fn press(&mut self, code: u8, at_tick: u64) { self.sched.push((at_tick, code)); self.sched.sort_by_key(|k| k.0); }
    pub fn ticks(&self) -> u64 { self.bus.ticks }

    #[inline]
    fn hook(&mut self) -> bool {
        let pc = self.cpu.pc;
        if pc >= IMAGE_BASE {
            if pc < IMAGE_BASE + 0x80_0000 && self.inside.get(((pc - IMAGE_BASE) >> 1) as usize).copied().unwrap_or(false) {
                if let Some(&t) = self.redirects.get(&pc) { if self.track_calls { *self.redirect_hits.entry(pc).or_insert(0) += 1; } self.cpu.branch_ex(t); return true; }
            }
            return false;
        }
        if pc < LOW { return false; }
        if pc == 0x25642 {                       // start DMA chain 0 and wait
            let ptr = self.cpu.r[0]; self.bus.start_chain(0, ptr); self.cpu.r[0] = 0;
            let lr = self.cpu.r[14]; self.cpu.branch_ex(lr); return true;
        }
        if let Some(&t) = self.redirects.get(&pc) { if self.track_calls { *self.redirect_hits.entry(pc).or_insert(0) += 1; } self.cpu.branch_ex(t); return true; }
        if let Some(t0) = self.stublog { if self.bus.ticks >= t0 && pc != 0x2eab0 { eprintln!("stub {:x} lr={:x} r0-3={:x} {:x} {:x} {:x}", pc, self.cpu.r[14], self.cpu.r[0], self.cpu.r[1], self.cpu.r[2], self.cpu.r[3]); } }
        *self.stubbed.entry(pc).or_insert(0) += 1;     // unknown library call: return 0
        if self.track_calls { let lr = self.cpu.r[14]; *self.stub_callers.entry((pc, lr)).or_insert(0) += 1; }
        self.cpu.r[0] = 0; let lr = self.cpu.r[14]; self.cpu.branch_ex(lr);
        true
    }
    fn tick_work(&mut self) {
        self.health.missed = if self.bus.tick_pending { self.health.missed + 1 } else { 0 };
        if self.bus.faults != self.health.faults { self.health.faults = self.bus.faults; self.health.fault_at = Some(self.bus.ticks); }
        self.health.lost_at = if self.on_its_way() { None } else { self.health.lost_at.or(Some(self.bus.ticks)) };
        self.bus.tick_pending = true; self.bus.force = false; self.since_tick = 0; self.bus.ticks += 1;
        let t = self.bus.ticks;
        let on = self.on_at <= t && t < self.on_at + self.on_for;
        self.bus.mmio.insert(0x8004_40B0, if on { 2 } else { 0 });
        while let Some(&(at, c)) = self.sched.first() { if at <= t { self.bus.queue_key(c); self.sched.remove(0); self.hold_key(c, KEY_HOLD_MIN); } else { break; } }
        let mut i = 0;
        while i < self.press_holds.len() { let (at, c, until) = self.press_holds[i]; if at <= t { self.key_hold_until[(c & 63) as usize] = self.key_hold_until[(c & 63) as usize].max(until); self.press_holds.remove(i); } else { i += 1; } }
        let mut mask = self.key_down;
        if !self.running() { self.key_hold_until[ON as usize] = 0; }   // the program has stopped
        for c in 0..64 { if self.key_hold_until[c] > t { mask |= 1 << c; } }
        self.bus.write32(KEY_STATE, mask as u32); self.bus.write32(KEY_STATE + 4, (mask >> 32) as u32);
        // A key is about to be taken while the firmware waits for input: this is the state a reset goes back to.
        if !self.bus.keyq.is_empty() { self.checkpoint_before_key(); }
    }
    /// Take the checkpoint if the firmware is waiting for input and the last one is old enough. A key that arrives from outside
    /// (core39_key) is taken by the firmware before the next tick, so it is called for those as well, before the key is queued.
    fn checkpoint_before_key(&mut self) {
        let t = self.bus.ticks;
        if t.saturating_sub(self.bus.last_idle) <= 1 && self.on_its_way() && t >= self.checkpoint_tick + CHECKPOINT_EVERY && !self.image.is_empty() {
            let waiting = std::mem::take(&mut self.bus.keyq);      // the key press itself is not part of the state to go back to
            self.checkpoint = Some(self.save_state()); self.checkpoint_tick = t;
            self.bus.keyq = waiting;
        }
    }
    /// Whether the firmware takes its ticks and stays within the memory there is.
    fn on_its_way(&self) -> bool {
        self.health.missed < LOST_TICKS && self.bus.faults == self.health.faults && self.health.fault_at.map_or(true, |at| self.bus.ticks.saturating_sub(at) > FAULT_TICKS)
    }
    /// Whether this calculator is worth keeping in place of the one that is stored: it has taken a tick since it was started
    /// or loaded and takes them still, has made no memory fault lately and did not stop with an error. No calculator at work shows
    /// one of these. Being busy is no sign: a program or a calculation that takes long is worth keeping, also one without end.
    pub fn sound(&self) -> bool {
        !self.health.running && self.irqs > self.health.irqs && self.on_its_way()
    }
    /// Whether the firmware is at work and not waiting for input.
    fn running(&self) -> bool { self.bus.ticks.saturating_sub(self.bus.last_idle) > 1 }
    /// Whether the calculator has been busy for two seconds of its own time without once waiting for input.
    pub fn busy(&self) -> bool { self.bus.ticks.saturating_sub(self.bus.last_idle) > BUSY_TICKS || self.health.lost_at.map_or(false, |at| self.bus.ticks.saturating_sub(at) > BUSY_TICKS) }
    /// A reset that keeps what the calculator holds: go back to the state just before the key press that was last
    /// taken while it was waiting for input, which has every program and variable up to then. False when there is
    /// no such state yet (nothing was pressed since the start): the page then starts afresh.
    pub fn warm_reset(&mut self) -> bool {
        let Some(saved) = self.checkpoint.clone() else { return false };
        if self.restore(&saved).is_err() { return false; }
        self.halted = false; self.bus.last_idle = self.bus.ticks; self.checkpoint_tick = self.bus.ticks;
        true
    }
    /// Run roughly `n` instructions (rounded up to whole chunks).
    pub fn run(&mut self, n: u64) {
        let target = self.executed + n;
        self.health.running = true;
        while self.executed < target {
            if self.bus.force || self.since_tick >= self.tick_insns { self.tick_work(); }
            let vec38 = self.bus.read32(0x38);
            if self.bus.tick_pending && !self.cpu.irq_masked() && self.cpu.pc >= LOW && (LOW..IMAGE_BASE).contains(&vec38) {
                self.cpu.irq_to(vec38); self.irqs += 1;
            }
            let (mut k, mut hooks) = (0, 0u32);
            while k < self.chunk {
                self.bus.cur_pc = self.cpu.pc;
                if let Some((from, n)) = self.pctrace { if self.bus.ticks >= from && self.bus.ticks < from + n { { let r = &self.cpu.r; eprintln!("pc {:x} {:x} {:x} {:x} {:x} {:x} {:x} {:x} {:x} {:x}", self.cpu.pc, r[13], r[0], r[1], r[2], r[3], r[4], r[5], r[6], r[7]); } } }
                if !self.watch.is_empty() && self.watch.contains(&self.cpu.pc) {
                    eprintln!("watch {:x} lr={:x} r0-3={:x} {:x} {:x} {:x} sp={:x} t={}", self.cpu.pc, self.cpu.r[14], self.cpu.r[0], self.cpu.r[1], self.cpu.r[2], self.cpu.r[3], self.cpu.r[13], self.bus.ticks);
                    let a = self.cpu.r[0];
                    if a >= 0x1000 && (a as usize) + 32 < 0x200_0000 { let w: Vec<u32> = (0..8).map(|k| self.bus.read32(a + 4 * k)).collect(); eprintln!("   [r0] {:x} {:x} {:x} {:x} {:x} {:x} {:x} {:x}", w[0], w[1], w[2], w[3], w[4], w[5], w[6], w[7]); }
                    let a1 = self.cpu.r[1];
                    if a1 >= 0x1000 && (a1 as usize) + 32 < 0x200_0000 { let w: Vec<u32> = (0..8).map(|k| self.bus.read32(a1 + 4 * k)).collect(); eprintln!("   [r1] {:x} {:x} {:x} {:x} {:x} {:x} {:x} {:x}", w[0], w[1], w[2], w[3], w[4], w[5], w[6], w[7]); }
                    let a2 = self.cpu.r[2];
                    if a2 >= 0x1000 && (a2 as usize) + 32 < 0x200_0000 { let w: Vec<u32> = (0..8).map(|k| self.bus.read32(a2 + 4 * k)).collect(); eprintln!("   [r2] {:x} {:x} {:x} {:x} {:x} {:x} {:x} {:x}", w[0], w[1], w[2], w[3], w[4], w[5], w[6], w[7]); }
                    let sp = self.cpu.r[13];
                    if sp >= 0x1000 && (sp as usize) + 256 < 0x200_0000 { let st: Vec<String> = (0..64).map(|k| self.bus.read32(sp + 4 * k)).filter(|v| v & 1 == 1 && *v >= 0x100000 && *v < 0x6b8000).map(|v| format!("{:x}", v)).collect(); eprintln!("   stack-ret {}", st.join(" ")); }
                }
                // A library call that is answered here takes no time. A call that "returns" into another such call and so on without
                // end (a damaged saved state can hold that) would never leave this loop, so past any number a program makes, they count.
                if self.hook() { hooks += 1; if self.count_hooks || hooks > HOOKS_IN_A_ROW { k += 1; } continue; }
                hooks = 0;
                self.cpu.step(&mut self.bus);
                k += 1;
                if self.halt_fault && (self.bus.first_fault.is_some() || (self.bus.ticks > 100 && (self.cpu.r[13] > 0x0200_0000 || self.cpu.r[13] < 0x1000))) { self.halt_fault = false; eprintln!("HALT at fault: pc {:x} lr {:x} r0-7 {:x} {:x} {:x} {:x} {:x} {:x} {:x} {:x} sp {:x}", self.cpu.pc, self.cpu.r[14], self.cpu.r[0], self.cpu.r[1], self.cpu.r[2], self.cpu.r[3], self.cpu.r[4], self.cpu.r[5], self.cpu.r[6], self.cpu.r[7], self.cpu.r[13]); self.halted = true; }
                if self.halted { break; }
                if self.fast_idle && self.bus.force { break; }
            }
            self.executed += k; self.since_tick += k;
        }
        self.health.running = false;
    }
    /// FNV-1a hash of the firmware's raw bitmap bytes (a cheap picture fingerprint for tests).
    pub fn frame_hash(&mut self) -> Option<u64> {
        let px = self.frame()?;
        let mut h = 0xcbf2_9ce4_8422_2325u64;
        for c in px.chunks(3) { h ^= ((c[0] << 4) | (c[1] << 2) | c[2]) as u64; h = h.wrapping_mul(0x100_0000_01b3); }
        Some(h)
    }
    /// Print one line per executed instruction (register state before it): for comparing against another emulator.
    pub fn itrace(&mut self, n: u64) {
        for _ in 0..n {
            let (pc, thumb) = (self.cpu.pc, self.cpu.thumb());
            // Unicorn does not report a Thumb BL/BLX pair's first half: skip it here too (the second half is still printed).
            let bl_prefix = thumb && pc >= IMAGE_BASE - 0x1000 && (self.bus.read16(pc) & 0xF800) == 0xF000;
            if !bl_prefix {
                let c = &self.cpu;
                let mut line = format!("I {:x}", c.pc);
                for k in 0..15 { line += &format!(" {:x}", c.r[k]); }
                println!("{} {:x}", line, c.cpsr & !0x20);
            }
            if self.hook() { continue; }
            self.cpu.step(&mut self.bus);
        }
    }
    /// Run until the tick counter as the page sees it (its low 32 bits, see `core39_ticks`) reaches `until_tick`, but
    /// return after about `most` instructions. The counter itself does not stop at 32 bits (they are full after 497
    /// days of the calculator's time, which a saved state carries along), so the two are compared as 32-bit numbers:
    /// `until_tick` is ahead while it is less than half the range away.
    pub fn run_slice(&mut self, until_tick: u32, most: u32) {
        let end = self.executed + most as u64;
        while (until_tick.wrapping_sub(self.bus.ticks as u32) as i32) > 0 && self.executed < end { self.run(self.chunk); }
    }
    /// Run until `ticks` virtual ticks (10 ms each) have passed since start.
    pub fn run_to_tick(&mut self, ticks: u64) { while self.bus.ticks < ticks { self.run(self.chunk); } }
    /// The firmware's own bitmap: 127 rows x 258 pixels of 0..3 (0 = white).
    pub fn frame(&mut self) -> Option<Vec<u8>> {
        let g = self.bus.read32(FB_PTR_OBJ);
        if g == 0 { return None; }
        let fb = self.bus.read32(g + 0x10);
        if fb < 0x1000 { return None; }
        let raw = self.bus.read_block(fb, FB_ROWS * FB_ROW_BYTES);
        let mut px = Vec::with_capacity(FB_ROWS * FB_ROW_BYTES * 3);
        // A byte is three pixels in 3, 3 and 2 bits, as the panel takes them; the level is the
        // top two bits of each. (Black is all ones, the gray of the title bars 100 100 10.)
        for b in raw { px.push(b >> 6); px.push((b >> 3) & 3); px.push(b & 3); }
        Some(px)
    }
}

// ---------------------------------------------------------------------------------------------
// C interface for the WebAssembly page (one machine per module instance).
// ---------------------------------------------------------------------------------------------
pub mod ffi {
    use super::*;
    static mut MACHINE: Option<Machine> = None;
    static mut FRAME: Vec<u8> = Vec::new();
    static mut INBUF: Vec<u8> = Vec::new();
    static mut SAVED: Vec<u8> = Vec::new();
    #[allow(static_mut_refs)]
    fn m() -> &'static mut Machine { unsafe { MACHINE.as_mut().expect("core39_new not called") } }

    /// Reserve a buffer the page fills with the firmware file; returns its address.
    #[no_mangle] #[allow(static_mut_refs)]
    pub extern "C" fn core39_input(len: usize) -> *mut u8 { unsafe { INBUF = vec![0; len]; INBUF.as_mut_ptr() } }
    /// Create the machine from the firmware in the input buffer: 0 = ok, 1 = not an SB image, 2 = no application section.
    #[no_mangle] #[allow(static_mut_refs)]
    pub extern "C" fn core39_start() -> i32 {
        let mut mc = Machine::new(); mc.fast_idle = true; mc.chunk = 5000;
        let r = unsafe { mc.load_firmware(&INBUF) };
        unsafe { INBUF = Vec::new(); }
        match r { Ok(()) => { unsafe { MACHINE = Some(mc); } 0 } Err(e) => if e.starts_with("not") { 1 } else { 2 } }
    }
    /// Run until the virtual clock has advanced by `ticks` (10 ms each).
    #[no_mangle] pub extern "C" fn core39_run_ticks(ticks: u32) { let mc = m(); let t = mc.bus.ticks + ticks as u64; mc.run_to_tick(t); }
    /// The same, but return after about `most` instructions: a tick can take longer than a frame of the page.
    #[no_mangle] pub extern "C" fn core39_run_slice(until_tick: u32, most: u32) { m().run_slice(until_tick, most); }
    /// Press a key (logical key code, see data/keys.tsv); delivered at the next tick.
    /// Which annunciators the firmware has lit: bit 0 left arrow (SHIFT), 1 right arrow, 2 A..Z, 3 a..z, 4 hourglass, 5 transfer, 6 battery outline, 7 to 9 battery bars.
    #[no_mangle] pub extern "C" fn core39_annunciators() -> u32 { m().bus.annunciators() }
    #[no_mangle] pub extern "C" fn core39_key(code: u32) { let mc = m(); mc.checkpoint_before_key(); mc.bus.queue_key(code as u8); mc.hold_key(code as u8, KEY_HOLD_MIN); }
    /// A key goes down (one key event, like core39_key) and counts as held for a program that polls (ISKEYDOWN) until core39_key_up.
    /// A page that has no release event can keep using core39_key: the key then counts as held for 100 ms.
    #[no_mangle] pub extern "C" fn core39_key_down(code: u32) { m().key_press_hold(code as u8); }
    #[no_mangle] pub extern "C" fn core39_key_up(code: u32) { m().key_release(code as u8); }
    /// Save the whole machine; returns the address of the bytes, their count is core39_saved_len().
    #[no_mangle] #[allow(static_mut_refs)]
    pub extern "C" fn core39_save() -> *const u8 { unsafe { SAVED = m().save_state(); SAVED.as_ptr() } }
    #[no_mangle] #[allow(static_mut_refs)]
    pub extern "C" fn core39_saved_len() -> usize { unsafe { SAVED.len() } }
    /// Restore a state of the same firmware from the input buffer (core39_input): 0 = ok, 1 = refused.
    #[no_mangle] #[allow(static_mut_refs)]
    pub extern "C" fn core39_load() -> i32 { unsafe { let r = m().load_state(&INBUF); INBUF = Vec::new(); if r.is_ok() { 0 } else { 1 } } }
    /// A reset that keeps the programs and variables: 1 = done, 0 = no state to go back to yet (start afresh).
    #[no_mangle] pub extern "C" fn core39_warm_reset() -> i32 { m().warm_reset() as i32 }
    /// 1 while the calculator has been busy for two seconds of its own time without waiting for a key.
    #[no_mangle] pub extern "C" fn core39_busy() -> i32 { m().busy() as i32 }
    /// 1 while the firmware is at work and not waiting for a key.
    #[no_mangle] pub extern "C" fn core39_running() -> i32 { m().running() as i32 }
    /// A word of the calculator's memory, 0 outside it. Reading changes nothing.
    #[no_mangle] pub extern "C" fn core39_peek32(address: u32) -> u32 {
        m().bus.ram.get(address as usize..).and_then(|rest| rest.get(..4)).map_or(0, |b| u32::from_le_bytes([b[0], b[1], b[2], b[3]]))
    }
    /// 1 while the calculator is worth saving; 0 when it has frozen or stopped (then what is stored is better).
    #[no_mangle] pub extern "C" fn core39_sound() -> i32 { m().sound() as i32 }
    #[no_mangle] pub extern "C" fn core39_ticks() -> u32 { m().bus.ticks as u32 }
    /// Set the processor's speed, in millions of instructions a second of the calculator's time.
    #[no_mangle] pub extern "C" fn core39_speed(mips: u32) { m().tick_insns = mips.max(1) as u64 * 10_000; }
    /// Instructions run since the start (time the processor waits is not run).
    #[no_mangle] pub extern "C" fn core39_executed() -> f64 { m().executed as f64 }
    /// Keys sent that the firmware has not read yet.
    #[no_mangle] pub extern "C" fn core39_queued() -> u32 { m().bus.keyq.len() as u32 }
    /// Current picture: 256 x 127 bytes of 0 (white) .. 3 (black); returns its address or 0 before the screen exists.
    #[no_mangle] #[allow(static_mut_refs)]
    pub extern "C" fn core39_frame() -> *const u8 {
        let mc = m();
        match mc.frame() {
            None => std::ptr::null(),
            Some(px) => unsafe {
                FRAME.clear();
                for y in 0..FB_ROWS { FRAME.extend_from_slice(&px[y * 258..y * 258 + 256]); }
                FRAME.as_ptr()
            },
        }
    }
    /// Diagnostic counters: faults, unknown library calls, undefined instructions.
    #[no_mangle] pub extern "C" fn core39_faults() -> u32 { let mc = m(); mc.bus.faults + mc.cpu.undef_count }
}
