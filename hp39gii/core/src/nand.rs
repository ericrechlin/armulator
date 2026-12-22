// NAND flash chip model (Samsung 8 Gbit, 2 KiB pages): only what the firmware's media driver probes.
use std::collections::HashMap;
pub const PAGE: usize = 2048;
pub const SPARE: usize = 64;
pub const RAW: usize = PAGE + SPARE;
pub const PPB: u32 = 64;
const ID: [u8; 5] = [0xEC, 0xD3, 0x51, 0x95, 0x58];

pub struct Nand {
    pages: HashMap<u32, Vec<u8>>,
    addr: Vec<u8>,
    out: Vec<u8>,
    opos: usize,
    cmd0: u8,
    prog: Option<(u32, usize, Vec<u8>)>,
}
impl Nand {
    pub fn new() -> Nand { Nand { pages: HashMap::new(), addr: vec![], out: vec![], opos: 0, cmd0: 0, prog: None } }
    fn raw(&self, row: u32) -> Vec<u8> { self.pages.get(&row).cloned().unwrap_or_else(|| vec![0xFF; RAW]) }
    fn col_of(&self) -> usize { if self.addr.len() >= 2 { self.addr[0] as usize | (self.addr[1] as usize) << 8 } else { 0 } }
    fn row_of(&self) -> u32 { if self.addr.len() >= 5 { self.addr[2] as u32 | (self.addr[3] as u32) << 8 | (self.addr[4] as u32) << 16 } else { 0 } }
    pub fn save(&self, w: &mut crate::state::W) {
        let mut rows: Vec<&u32> = self.pages.keys().collect(); rows.sort();
        w.u32(rows.len() as u32);
        for &row in rows { w.u32(row); w.bytes(&self.pages[&row]); }
        w.bytes(&self.addr); w.bytes(&self.out); w.u32(self.opos as u32); w.u8(self.cmd0);
        match &self.prog { None => w.u8(0), Some((r, c, d)) => { w.u8(1); w.u32(*r); w.u32(*c as u32); w.bytes(d); } }
    }
    pub fn load(&mut self, r: &mut crate::state::R) -> Result<(), String> {
        self.pages.clear();
        for _ in 0..r.u32()? {
            let row = r.u32()?; let page = r.bytes()?;
            if page.len() != RAW { return Err("saved state does not fit".into()); }
            self.pages.insert(row, page.to_vec());
        }
        self.addr = r.bytes()?.to_vec(); self.out = r.bytes()?.to_vec(); self.opos = r.u32()? as usize; self.cmd0 = r.u8()?;
        self.prog = if r.u8()? == 0 { None } else { let row = r.u32()?; let c = r.u32()? as usize; Some((row, c, r.bytes()?.to_vec())) };
        Ok(())
    }
    pub fn cmd(&mut self, c: u8) {
        match c {
            0xFF => { self.addr.clear(); }
            0x00 | 0x80 | 0x60 | 0x90 | 0x05 | 0x85 => {
                self.cmd0 = c; self.addr.clear();
                if c == 0x90 { self.out = ID.to_vec(); self.opos = 0; }
            }
            0x30 => { let b = self.raw(self.row_of()); self.out = b; self.opos = self.col_of(); }
            0xE0 => { if self.addr.len() >= 2 { self.opos = self.col_of(); } }
            0x70 => { self.out = vec![0xE0]; self.opos = 0; }
            0x10 => {
                if let Some((row, col, data)) = self.prog.take() {
                    let mut pg = self.raw(row);
                    let col = col.min(RAW);                       // a column past the page programs nothing
                    let end = col.saturating_add(data.len()).min(RAW);
                    pg[col..end].copy_from_slice(&data[..end - col]);
                    self.pages.insert(row, pg);
                }
            }
            0xD0 => {
                if self.addr.len() >= 3 {
                    let blk = (self.addr[0] as u32 | (self.addr[1] as u32) << 8 | (self.addr[2] as u32) << 16) / PPB;
                    for r in blk * PPB..blk * PPB + PPB { self.pages.remove(&r); }
                }
            }
            _ => {}
        }
    }
    pub fn addr_byte(&mut self, b: u8) {
        self.addr.push(b);
        if self.cmd0 == 0x90 { self.out = ID.to_vec(); self.opos = 0; }
        if self.cmd0 == 0x80 && self.addr.len() == 5 { self.prog = Some((self.row_of(), self.col_of(), vec![])); }
    }
    pub fn data_in(&mut self, d: &[u8]) {
        if (self.cmd0 == 0x80 || self.cmd0 == 0x85) && self.prog.is_some() { self.prog.as_mut().unwrap().2.extend_from_slice(d); }
    }
    pub fn data_out(&mut self, n: usize) -> Vec<u8> {
        let mut o: Vec<u8> = self.out.iter().skip(self.opos).take(n).cloned().collect();
        self.opos += n;
        o.resize(n, 0xFF);
        o
    }
}

#[cfg(test)]
mod tests {
    use super::*;
    use crate::state::{R, W};

    fn program(n: &mut Nand, column: u16, row: u32, data: &[u8]) {
        n.cmd(0x80);
        for b in [column as u8, (column >> 8) as u8, row as u8, (row >> 8) as u8, (row >> 16) as u8] { n.addr_byte(b); }
        n.data_in(data);
        n.cmd(0x10);
    }
    fn read(n: &mut Nand, row: u32, count: usize) -> Vec<u8> {
        n.cmd(0x00);
        for b in [0, 0, row as u8, (row >> 8) as u8, (row >> 16) as u8] { n.addr_byte(b); }
        n.cmd(0x30);
        n.data_out(count)
    }

    #[test]
    fn a_program_at_a_column_past_the_page_changes_nothing() {
        let mut n = Nand::new();
        program(&mut n, 16, 7, &[1, 2, 3]);
        program(&mut n, 0xFFFF, 7, &[9, 9, 9]);
        program(&mut n, RAW as u16 - 1, 7, &[5, 6, 7]);          // only the first byte still fits
        let page = read(&mut n, 7, RAW);
        assert_eq!(&page[16..19], &[1, 2, 3]);
        assert_eq!(page[RAW - 1], 5);
        assert_eq!(page.iter().filter(|&&b| b != 0xFF).count(), 4);
    }

    #[test]
    fn a_saved_program_in_progress_with_an_impossible_column_is_harmless() {
        let mut n = Nand::new();
        n.cmd(0x80);
        for b in [0, 0, 3, 0, 0] { n.addr_byte(b); }
        n.data_in(&[1, 2, 3, 4]);
        let mut w = W(Vec::new());
        n.save(&mut w);
        let mut saved = w.0;
        // the saved record ends: program flag, row, column, data length, data
        let column = saved.len() - 4 - 4 - 4;
        saved[column..column + 4].copy_from_slice(&0x7FFF_FFF0u32.to_le_bytes());
        let mut m = Nand::new();
        m.load(&mut R { d: &saved, p: 0 }).unwrap();
        m.cmd(0x10);
        assert!(read(&mut m, 3, RAW).iter().all(|&b| b == 0xFF));
    }

    #[test]
    fn a_saved_page_of_the_wrong_length_is_refused() {
        let mut n = Nand::new();
        program(&mut n, 0, 3, &[1, 2, 3]);
        let mut w = W(Vec::new());
        n.save(&mut w);
        let mut saved = w.0;
        assert_eq!(&saved[8..12], &(RAW as u32).to_le_bytes(), "one page: count, row, length");
        saved[8..12].copy_from_slice(&16u32.to_le_bytes());
        saved.drain(12 + 16..12 + RAW);
        assert!(Nand::new().load(&mut R { d: &saved, p: 0 }).is_err());
    }
}
