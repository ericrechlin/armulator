//! The calculator's data drive as it leaves the factory: a partition table and one empty FAT16 volume.
//! Layout (512-byte sectors): sector 0 partition table, volume at sector 32; 4 sectors per cluster,
//! one reserved sector, two FATs of 32 sectors, 512 root directory entries.
pub const START: u32 = 32;
const FAT_SECTORS: u32 = 32;
const ROOT_SECTORS: u32 = 32;

/// The sectors that are not all zero in a freshly formatted drive of `total` sectors.
pub fn format(total: u32) -> Vec<(u32, [u8; 512])> {
    let vol = total - START;
    let mut out = vec![];
    let mut mbr = [0u8; 512];
    mbr[0x1BE] = 0x00;                                   // not bootable
    mbr[0x1BE + 1..0x1BE + 4].copy_from_slice(&[0x01, 0x01, 0x00]);   // first sector, CHS (unused)
    mbr[0x1BE + 4] = 0x06;                               // FAT16
    mbr[0x1BE + 5..0x1BE + 8].copy_from_slice(&[0xFE, 0xFF, 0xFF]);
    mbr[0x1BE + 8..0x1BE + 12].copy_from_slice(&START.to_le_bytes());
    mbr[0x1BE + 12..0x1BE + 16].copy_from_slice(&vol.to_le_bytes());
    mbr[510] = 0x55; mbr[511] = 0xAA;
    out.push((0, mbr));
    let mut bs = [0u8; 512];
    bs[0..3].copy_from_slice(&[0xEB, 0x3C, 0x90]);
    bs[3..11].copy_from_slice(b"MSDOS5.0");
    bs[11..13].copy_from_slice(&512u16.to_le_bytes());   // bytes per sector
    bs[13] = 4;                                          // sectors per cluster
    bs[14..16].copy_from_slice(&1u16.to_le_bytes());     // reserved sectors
    bs[16] = 2;                                          // FATs
    bs[17..19].copy_from_slice(&512u16.to_le_bytes());   // root entries
    bs[19..21].copy_from_slice(&(vol as u16).to_le_bytes());
    bs[21] = 0xF8;
    bs[22..24].copy_from_slice(&(FAT_SECTORS as u16).to_le_bytes());
    bs[24..26].copy_from_slice(&63u16.to_le_bytes());
    bs[26..28].copy_from_slice(&255u16.to_le_bytes());
    bs[28..32].copy_from_slice(&START.to_le_bytes());    // hidden sectors
    bs[36] = 0x80; bs[38] = 0x29;
    bs[39..43].copy_from_slice(&0x3947_4949u32.to_le_bytes());
    bs[43..54].copy_from_slice(b"HP39GII    ");
    bs[54..62].copy_from_slice(b"FAT16   ");
    bs[510] = 0x55; bs[511] = 0xAA;
    out.push((START, bs));
    for k in 0..2 {
        let mut f = [0u8; 512];
        f[0..4].copy_from_slice(&[0xF8, 0xFF, 0xFF, 0xFF]);
        out.push((START + 1 + k * FAT_SECTORS, f));
    }
    let _ = ROOT_SECTORS;
    out
}
