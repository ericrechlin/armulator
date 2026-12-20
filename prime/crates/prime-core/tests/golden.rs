// SPDX-License-Identifier: GPL-2.0-or-later
//! Screens the firmware draws for fixed key sequences, compared by hash with
//! `golden/hashes.tsv` (recorded from our own build before the screen code was
//! rewritten). The pictures themselves are not in the repository: when a screen
//! differs, the one that came out is written to `$PRIME_GOLDEN_OUT` (default
//! `target/golden-actual/`) and `tools/golden-diff.py` shows it.
//!
//! `golden/scenarios.seq`, one command per line (`#` starts a comment):
//!   boot [fresh]    new calculator, with the saved settings or without
//!   run MS          run the calculator for MS milliseconds of its own time
//!   key NAME        press and release a key (names as in golden/README.md)
//!   touch X Y       tap the screen
//!   drag X0 Y0 X1 Y1 N   put a finger down at X0 Y0, move it in N steps, lift it at X1 Y1
//!   shot NAME       compare the screen's hash with the line NAME in golden/hashes.tsv
//!
//! `PRIME_GOLDEN_WRITE=1` writes golden/hashes.tsv anew from the screens.
//! `PRIME_GOLDEN_OUT=DIR` writes every screen taken, as DIR/NAME.bgrx.
//! `PRIME_GOLDEN_ONLY=NAME` runs only the scenario that has that shot.

mod support;
use prime_core::{svc, svc::TouchPhase, Soc, Vfs};
use std::path::PathBuf;
use support::{boot, workspace, SERIAL};

const STEPS_PER_TICK: u32 = 800;

/// Name, firmware key code (golden/README.md lists the keys by position).
const KEYS: [(&str, u16); 51] = [
    ("apps", 177), ("symb", 145), ("up", 3), ("help", 149), ("esc", 1), ("home", 57415),
    ("plot", 178), ("left", 2), ("right", 4), ("view", 180), ("cas", 181), ("num", 179),
    ("down", 5), ("menu", 147), ("vars", 65), ("toolbox", 66), ("template", 67), ("xttn", 68),
    ("frac", 69), ("bksp", 12), ("pow", 70), ("sin", 71), ("cos", 72), ("tan", 73), ("ln", 74),
    ("log", 75), ("square", 76), ("chs", 77), ("paren", 78), ("comma", 79), ("enter", 13),
    ("eex", 80), ("7", 81), ("8", 82), ("9", 83), ("div", 84), ("alpha", 182), ("4", 85),
    ("5", 86), ("6", 87), ("mul", 88), ("shift", 139), ("1", 89), ("2", 90), ("3", 51),
    ("minus", 183), ("on", 131), ("0", 48), ("dot", 184), ("space", 32), ("plus", 185),
];

fn golden_dir() -> PathBuf {
    PathBuf::from(env!("CARGO_MANIFEST_DIR")).join("../../golden")
}

fn run(soc: &mut Soc, ms: u64) {
    let report = soc.run(ms * 1000 * STEPS_PER_TICK as u64 / 80);
    assert!(matches!(report.stop, prime_core::StopReason::Budget), "{:?}", report.stop);
}

fn press(soc: &mut Soc, code: u16) {
    for down in [true, false] {
        assert!(svc::queue_key_event(code, down));
        run(soc, 100);
    }
}

fn touch(soc: &mut Soc, x: u16, y: u16) {
    for phase in [TouchPhase::Begin, TouchPhase::End] {
        assert!(svc::queue_touch_events(&[(0, x, y, phase)]));
        run(soc, 100);
    }
}

fn calculator(fresh: bool) -> Option<Soc> {
    let mut soc = boot()?;
    soc.cpu.bus.timer.set_steps_per_tick(STEPS_PER_TICK);
    let mut vfs = Vfs::from_dir(&workspace()).unwrap();
    if fresh {
        vfs.forget_settings();
    }
    svc::attach_workspace(vfs);
    Some(soc)
}

fn screen(soc: &Soc) -> Vec<u8> {
    let lcd = svc::active_lcd(&soc.cpu).expect("the firmware set up its screen");
    let start = (lcd.buffer_va - soc.cpu.bus.base) as usize;
    soc.cpu.bus.ram[start..start + 320 * 240 * 4].to_vec()
}

/// The clock in the title bar moves, so the top 20 rows are not compared.
fn hash_below_title(pixels: &[u8]) -> String {
    support::sha256_hex(&pixels[20 * 320 * 4..])
}

fn recorded_hashes(dir: &std::path::Path) -> std::collections::HashMap<String, String> {
    let text = std::fs::read_to_string(dir.join("hashes.tsv")).unwrap_or_default();
    text.lines()
        .filter(|l| !l.starts_with('#') && !l.trim().is_empty())
        .filter_map(|l| l.split_once('\t'))
        .map(|(name, hash)| (name.to_string(), hash.trim().to_string()))
        .collect()
}

#[test]
fn the_screens_match_the_recorded_ones() {
    let _guard = SERIAL.lock().unwrap_or_else(|e| e.into_inner());
    let dir = golden_dir();
    let script = std::fs::read_to_string(dir.join("scenarios.seq")).expect("golden/scenarios.seq");
    let write = std::env::var("PRIME_GOLDEN_WRITE").is_ok();
    let only = std::env::var("PRIME_GOLDEN_ONLY").ok();
    let recorded = recorded_hashes(&dir);
    let mut taken: Vec<(String, String)> = Vec::new();
    let out = PathBuf::from(
        std::env::var("PRIME_GOLDEN_OUT")
            .unwrap_or_else(|_| format!("{}/../../target/golden-actual", env!("CARGO_MANIFEST_DIR"))),
    );
    let mut soc: Option<Soc> = None;
    let mut skip = false;
    let mut wrong = Vec::new();
    let mut shots = 0;
    for (n, line) in script.lines().enumerate() {
        let line = line.split('#').next().unwrap().trim();
        let words: Vec<&str> = line.split_whitespace().collect();
        let Some(&command) = words.first() else { continue };
        if command == "boot" {
            let Some(next) = calculator(words.get(1) == Some(&"fresh")) else { return };
            soc = Some(next);
            skip = false;
            if let Some(only) = &only {
                // Look ahead: does this scenario hold the wanted shot?
                let rest: Vec<&str> = script.lines().skip(n + 1).collect();
                let end = rest.iter().position(|l| l.trim().starts_with("boot")).unwrap_or(rest.len());
                skip = !rest[..end].iter().any(|l| l.split_whitespace().nth(1) == Some(only.as_str()) && l.trim().starts_with("shot"));
            }
            continue;
        }
        if skip {
            continue;
        }
        let soc = soc.as_mut().expect("`boot` first");
        match command {
            "run" => run(soc, words[1].parse().unwrap()),
            "key" => {
                let code = KEYS.iter().find(|k| k.0 == words[1]).unwrap_or_else(|| panic!("line {}: no key {}", n + 1, words[1])).1;
                press(soc, code);
            }
            "touch" => touch(soc, words[1].parse().unwrap(), words[2].parse().unwrap()),
            "drag" => {
                let v: Vec<i32> = words[1..].iter().map(|w| w.parse().unwrap()).collect();
                let steps = v[4];
                for i in 0..=steps {
                    let (x, y) = ((v[0] + (v[2] - v[0]) * i / steps) as u16, (v[1] + (v[3] - v[1]) * i / steps) as u16);
                    let phase = if i == 0 { TouchPhase::Begin } else { TouchPhase::Move };
                    assert!(svc::queue_touch_events(&[(0, x, y, phase)]));
                    run(soc, 30);
                }
                assert!(svc::queue_touch_events(&[(0, v[2] as u16, v[3] as u16, TouchPhase::End)]));
                run(soc, 100);
            }
            "shot" => {
                let now = screen(soc);
                shots += 1;
                let hash = hash_below_title(&now);
                let matches = recorded.get(words[1]) == Some(&hash);
                if write {
                    taken.push((words[1].to_string(), hash));
                } else if !matches {
                    wrong.push(words[1].to_string());
                    std::fs::create_dir_all(&out).unwrap();
                    std::fs::write(out.join(format!("{}.bgrx", words[1])), &now).unwrap();
                }
                if std::env::var("PRIME_GOLDEN_OUT").is_ok() {
                    std::fs::create_dir_all(&out).unwrap();
                    std::fs::write(out.join(format!("{}.bgrx", words[1])), &now).unwrap();
                }
            }
            other => panic!("line {}: unknown command {other}", n + 1),
        }
    }
    assert!(shots > 0, "no shots taken");
    if write {
        let mut text = String::from("# SHA-256 of the screen below the title bar (rows 20 to 239 of the 320x240 BGRX framebuffer)\n");
        taken.sort();
        for (name, hash) in taken {
            text.push_str(&format!("{name}\t{hash}\n"));
        }
        std::fs::write(dir.join("hashes.tsv"), text).unwrap();
        return;
    }
    assert!(wrong.is_empty(), "screens that differ from golden/hashes.tsv: {wrong:?}; the pictures that came out are in {}", out.display());
}
