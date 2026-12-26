// SPDX-License-Identifier: GPL-2.0-or-later
//! The disk packer must leave the last good image alone on failure.
use std::fs;
use std::path::PathBuf;
use std::process::Command;

struct Disk(PathBuf);
impl Disk {
    fn new(name: &str) -> Self {
        let root = std::env::temp_dir().join(format!("prime-pack-{}-{name}", std::process::id()));
        fs::create_dir(&root).unwrap();
        let disk = Self(root);
        fs::create_dir_all(disk.0.join("tree/A/WINDOW/SYSTEM")).unwrap();
        fs::write(disk.0.join("tree/A/WINDOW/SYSTEM/SDKLIB.DLL"), b"x").unwrap();
        fs::create_dir(disk.0.join("tree/C")).unwrap();
        disk
    }

    fn pack(&self) -> Command {
        let mut cmd = Command::new(env!("CARGO_BIN_EXE_prime-run"));
        cmd.current_dir(&self.0).args(["--pack-disk", "tree", "image"]);
        cmd
    }

    fn good_image(&self) -> Vec<u8> {
        assert!(self.pack().status().unwrap().success());
        let bytes = fs::read(self.0.join("image")).unwrap();
        assert!(prime_core::Vfs::from_archive(&bytes).is_some());
        bytes
    }

    fn check_image(&self, old: &[u8]) {
        let bytes = fs::read(self.0.join("image")).unwrap();
        assert_eq!(bytes.len(), old.len());
        assert_eq!(bytes, old);
        assert_eq!(fs::read_dir(&self.0).unwrap().count(), 2, "temporary file left behind");
    }
}
impl Drop for Disk {
    fn drop(&mut self) { let _ = fs::remove_dir_all(&self.0); }
}

#[cfg(target_os = "linux")]
#[test]
fn failed_write_keeps_the_previous_image() {
    let disk = Disk::new("short");
    let old = disk.good_image();
    fs::write(disk.0.join("tree/C/large"), [42; 4096]).unwrap();
    // A short write, then EFBIG. Let the child see the error instead of dying from SIGXFSZ.
    let result = Command::new("bash").current_dir(&disk.0)
        .args(["-c", r#"trap '' XFSZ && ulimit -f 1 && exec "$0" --pack-disk tree image"#,
               env!("CARGO_BIN_EXE_prime-run")]).output().unwrap();
    assert!(!result.status.success());
    let err = String::from_utf8_lossy(&result.stderr);
    assert!(err.contains("cannot write image"), "{err}");
    disk.check_image(&old);
    assert!(disk.good_image().len() > 4096);
}
