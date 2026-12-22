//! Saving and restoring the whole machine (the calculator's "continuous memory"): a plain byte format, little endian.
pub struct W(pub Vec<u8>);
impl W {
    pub fn u8(&mut self, v: u8) { self.0.push(v); }
    pub fn u32(&mut self, v: u32) { self.0.extend_from_slice(&v.to_le_bytes()); }
    pub fn u64(&mut self, v: u64) { self.0.extend_from_slice(&v.to_le_bytes()); }
    pub fn bytes(&mut self, v: &[u8]) { self.u32(v.len() as u32); self.0.extend_from_slice(v); }
    pub fn words(&mut self, v: &[u32]) { self.u32(v.len() as u32); for &x in v { self.u32(x); } }
}
pub struct R<'a> { pub d: &'a [u8], pub p: usize }
impl<'a> R<'a> {
    fn take(&mut self, n: usize) -> Result<&'a [u8], String> {
        // (not `p + n`: on the 32-bit WebAssembly target a length near 4 GiB wraps around and passes)
        if n > self.d.len() - self.p { return Err("saved state is truncated".into()); }
        let s = &self.d[self.p..self.p + n]; self.p += n; Ok(s)
    }
    pub fn take_page(&mut self) -> Result<&'a [u8], String> { self.take(4096) }
    pub fn u8(&mut self) -> Result<u8, String> { Ok(self.take(1)?[0]) }
    pub fn u32(&mut self) -> Result<u32, String> { let b = self.take(4)?; Ok(u32::from_le_bytes([b[0], b[1], b[2], b[3]])) }
    pub fn u64(&mut self) -> Result<u64, String> { let b = self.take(8)?; Ok(u64::from_le_bytes(b.try_into().unwrap())) }
    pub fn bytes(&mut self) -> Result<&'a [u8], String> { let n = self.u32()? as usize; self.take(n) }
    pub fn words(&mut self) -> Result<Vec<u32>, String> { let n = self.u32()? as usize; (0..n).map(|_| self.u32()).collect() }
}
