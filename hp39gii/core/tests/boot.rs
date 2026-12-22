//! Boot test with the user's own firmware.sb: set FIRMWARE=<path>; skipped when it is not set.
use core39::Machine;

fn boot() -> Option<Machine> {
    let p = std::env::var("FIRMWARE").ok()?;
    let mut m = Machine::new();
    m.load_firmware(&std::fs::read(p).ok()?).ok()?;
    Some(m)
}
fn dark_rows(m: &mut Machine) -> usize {
    let px = m.frame().unwrap();
    (0..127).filter(|y| px[y * 258..y * 258 + 256].iter().filter(|&&v| v == 3).count() > 200).count()
}

#[test]
fn boots_to_language_list_then_home() {
    let Some(mut m) = boot() else { eprintln!("FIRMWARE not set: skipped"); return; };
    m.run_to_tick(50);
    while m.ticks() < 1500 { let t = m.ticks(); m.run_to_tick(t + 1); assert!(m.sound(), "a calculator that starts takes its ticks: {t}"); }
    let first = m.frame_hash().expect("a picture after 15 s of virtual time");
    assert!(dark_rows(&mut m) >= 8, "the language list has a highlighted row and a soft key bar");
    assert_eq!(m.bus.faults, 0);
    m.press(4, 1600);                                  // OK
    m.run_to_tick(3000);
    let home = m.frame_hash().unwrap();
    assert_ne!(first, home, "Enter leaves the language list");
    m.press(32, 3100);                                 // "7"
    m.run_to_tick(3400);
    assert_ne!(home, m.frame_hash().unwrap(), "a digit appears in the entry line");
    assert_eq!(m.bus.faults, 0);
    assert_eq!(m.cpu.undef_count, 0);
}

#[test]
fn pixels_are_cut_from_the_bytes_where_the_panel_cuts_them() {
    // The language list is black, white and one gray (its title bar), the same in all three
    // pixels of a byte. Cut in the wrong places, the first of the three gets shades of its own.
    let Some(mut m) = boot() else { return; };
    m.run_to_tick(1500);
    let px = m.frame().unwrap();
    for first in 0..3 {
        let mut levels: Vec<u8> = px.iter().skip(first).step_by(3).copied().collect();
        levels.sort();
        levels.dedup();
        assert_eq!(levels, [0, 2, 3], "pixel {first} of each byte");
    }
}

#[test]
fn deterministic() {
    let Some(mut a) = boot() else { return; };
    let mut b = boot().unwrap();
    a.press(4, 1600); b.press(4, 1600);
    a.run_to_tick(2500); b.run_to_tick(2500);
    assert_eq!(a.frame_hash(), b.frame_hash());
    assert_eq!(a.executed, b.executed);
}

/// Types the keys one after another (every 100 ticks after the language list) and returns the right-hand half of the
/// bottom history line, where the result is shown.
fn result_area(keys: &[u8]) -> Option<Vec<u8>> {
    let mut m = boot()?;
    m.press(4, 1000);
    let mut t = 1300;
    for &k in keys { m.press(k, t); t += 100; }
    m.run_to_tick(t + 300);
    let px = m.frame().unwrap();
    assert_eq!(m.bus.faults, 0);
    Some((84..97).flat_map(|y| px[y * 258 + 128..y * 258 + 256].to_vec()).collect())
}

#[test]
fn arithmetic_gives_results() {
    // 7 + 8 ENTER must show the same result as typing 15 ENTER, and not what 0 ENTER shows
    let Some(sum) = result_area(&[32, 45, 33, 50]) else { return; };
    let fifteen = result_area(&[42, 38, 50]).unwrap();
    let zero = result_area(&[47, 50]).unwrap();
    assert_eq!(sum, fifteen, "7+8 shows 15");
    assert_ne!(sum, zero);
    let times = result_area(&[37, 35, 38, 50]).unwrap();   // 4 x 5 = 20
    let twenty = result_area(&[43, 47, 50]).unwrap();
    assert_eq!(times, twenty, "4*5 shows 20");
}

#[test]
fn saved_state_continues_identically() {
    let Some(mut a) = boot() else { return; };
    a.press(4, 1000); a.press(32, 1300); a.press(45, 1400);
    a.run_to_tick(1500);
    let saved = a.save_state();
    assert!(saved.len() < 20_000_000, "state is {} bytes", saved.len());
    eprintln!("saved state: {} bytes", saved.len());
    let mut b = boot().unwrap();
    b.load_state(&saved).unwrap();
    for m in [&mut a, &mut b] { m.press(33, 1600); m.press(50, 1700); m.run_to_tick(2000); }
    assert_eq!(a.frame_hash(), b.frame_hash());
    assert_eq!(a.executed, b.executed);
    assert_eq!(a.cpu.pc, b.cpu.pc);
    // a state from another firmware (here: altered image) is refused
    let mut c = Machine::new(); c.load_image(&[1, 2, 3, 4]);
    assert!(c.load_state(&saved).is_err());
}

#[test]
fn file_system_mounts_the_data_drive() {
    let Some(mut m) = boot() else { return; };
    m.run_to_tick(600);
    // the firmware read the partition table, the boot sector and scanned the whole first FAT of the factory-formatted drive
    assert!(m.bus.disk_reads >= 33, "only {} sectors read", m.bus.disk_reads);
    assert_eq!(m.bus.faults, 0);
}

fn plot_axis_rows(keys: &[u8]) -> Option<usize> {
    let mut m = boot()?;
    m.press(4, 1000);
    let mut t = 1300;
    for &k in keys { m.press(k, t); t += 100; }
    m.run_to_tick(t + 1500);
    assert_eq!(m.bus.faults, 0);
    Some(dark_rows(&mut m))
}

#[test]
fn files_and_number_printing_let_the_function_app_plot() {
    // SYMB, X (key 19), x^2 (key 26), ENTER, PLOT: the grid and the parabola are drawn, so the x axis is a
    // long dark row.  Without the file functions the plot ranges stayed empty and PLOT answered with an
    // error box; with no function entered it says "No equations checked." and has no such row.
    let Some(plot) = plot_axis_rows(&[6, 19, 26, 50, 7]) else { return; };
    let none = plot_axis_rows(&[7]).unwrap();
    assert!(plot >= 1, "no axis drawn");
    assert_eq!(none, 0);
}

fn result_after(keys: &[u8], settle: u64) -> Option<Vec<u8>> {
    let mut m = boot()?;
    m.press(4, 1000);
    let mut t = 1300;
    for &k in keys { m.press(k, t); t += 100; }
    m.run_to_tick(t + settle);
    assert_eq!(m.bus.faults, 0);
    let px = m.frame().unwrap();
    Some((84..97).flat_map(|y| px[y * 258 + 128..y * 258 + 256].to_vec()).collect())
}

#[test]
fn a_program_can_be_written_saved_and_run() {
    // Program catalog (shift 1), NEW (F2), name "EFG", ENTER, OK (F6); in the editor DOWN DOWN, type 6*7;
    // HOME; EFG() ENTER must show 42 like 6*7 ENTER does.
    let mut keys = vec![41, 42, 1, 36, 21, 36, 22, 36, 23, 50, 5, 15, 15, 39, 35, 32, 11];
    keys.extend([36, 21, 36, 22, 36, 23, 28, 29, 50]);
    let Some(prog) = result_after(&keys, 500) else { return; };
    let direct = result_after(&[39, 35, 32, 50], 500).unwrap();
    assert_eq!(prog, direct, "EFG() shows 42");
}

#[test]
fn lists_add_element_by_element() {
    // {1,2}+{3,4} must show {4,6}
    let Some(sum) = result_after(&[41, 33, 42, 31, 43, 41, 34, 45, 41, 33, 44, 31, 37, 41, 34, 50], 500) else { return; };
    let six = result_after(&[41, 33, 37, 31, 39, 41, 34, 50], 500).unwrap();
    assert_eq!(sum, six);
}

#[test]
fn derivatives_at_a_point_give_the_right_numbers() {
    // the d(f, X=a) command: its result area must equal what typing the number shows
    let d = [17u8, 10, 15, 15, 15, 50];                         // MATH, RIGHT, DOWN x3, ENTER inserts the derivative sign
    let with = |expr: &[u8]| { let mut k = d.to_vec(); k.extend_from_slice(expr); k.push(50); k };
    let Some(cube) = result_after(&with(&[19, 27, 44, 31, 19, 41, 48, 44, 29]), 600) else { return; };   // d(X^3, X=3)
    let n27 = result_after(&[43, 32, 50], 500).unwrap();
    assert_eq!(cube, n27, "d(X^3,X=3) shows 27");
    let p5 = result_after(&with(&[19, 27, 38, 31, 19, 41, 48, 43, 29]), 600).unwrap();                   // d(X^5, X=2)
    let n80 = result_after(&[33, 47, 50], 500).unwrap();
    assert_eq!(p5, n80, "d(X^5,X=2) shows 80");
    let frac = result_after(&with(&[19, 30, 43, 31, 19, 41, 48, 43, 29]), 600).unwrap();                 // d(X/2, X=2)
    let half = result_after(&[48, 38, 50], 500).unwrap();
    assert_eq!(frac, half, "d(X/2,X=2) shows .5");
    let dec = result_after(&with(&[19, 35, 44, 48, 38, 31, 19, 41, 48, 43, 29]), 600).unwrap();           // d(X*3.5, X=2)
    let n35 = result_after(&[44, 48, 38, 50], 500).unwrap();
    assert_eq!(dec, n35, "d(X*3.5,X=2) shows 3.5");
}

#[test]
fn integrals_give_the_right_numbers() {
    let i = [17u8, 10, 15, 15, 15, 15, 50];                      // MATH, RIGHT, DOWN x4, ENTER inserts the integral sign
    let with = |expr: &[u8]| { let mut k = i.to_vec(); k.extend_from_slice(expr); k.push(50); k };
    let Some(sq) = result_after(&with(&[19, 27, 43, 31, 19, 31, 47, 31, 44, 29]), 700) else { return; };   // int(X^2, X, 0, 3)
    let nine = result_after(&[34, 50], 500).unwrap();
    assert_eq!(sq, nine, "int(X^2,X,0,3) shows 9");
    let c = result_after(&with(&[44, 31, 19, 31, 47, 31, 43, 29]), 700).unwrap();                          // int(3, X, 0, 2)
    let six = result_after(&[39, 50], 500).unwrap();
    assert_eq!(c, six, "int(3,X,0,2) shows 6");
}

// types a lowercase function call: each letter is ALPHA, SHIFT, letter key
fn typed(expr: &str) -> Vec<u8> {
    let alpha = [16u8,17,18,19,21,22,23,24,25,26,27,28,29,30,31,32,33,34,35,37,38,39,40,42,43,44];
    let mut k = Vec::new();
    for c in expr.chars() {
        match c {
            'a'..='z' => { k.extend_from_slice(&[36, 41, alpha[(c as u8 - b'a') as usize]]); }
            '0' => k.push(47), '1' => k.push(42), '2' => k.push(43), '3' => k.push(44), '4' => k.push(37),
            '5' => k.push(38), '6' => k.push(39), '7' => k.push(32), '8' => k.push(33), '9' => k.push(34),
            '(' => k.push(28), ')' => k.push(29), ',' => k.push(31), '*' => k.push(35), '^' => k.push(27),
            _ => panic!("no key for {c}"),
        }
    }
    k.push(50);
    k
}

#[test]
fn integer_functions_give_the_right_numbers() {
    // the expected number is typed in and shown the same way as the function's result
    let digits = |n: &str| -> Vec<u8> {
        let mut k: Vec<u8> = n.chars().map(|c| match c { '0'=>47,'1'=>42,'2'=>43,'3'=>44,'4'=>37,'5'=>38,'6'=>39,'7'=>32,'8'=>33,_=>34 }).collect();
        k.push(50); k
    };
    for (call, want) in [("isprime(97)", "1"), ("isprime(91)", "0"), ("nextprime(20)", "23"), ("prevprime(20)", "19"),
                         ("ithprime(10)", "29"), ("igcd(12,18)", "6"), ("irem(17,5)", "2")] {
        let Some(got) = result_after(&typed(call), 700) else { return; };
        assert_eq!(got, result_after(&digits(want), 500).unwrap(), "{call} shows {want}");
    }
}

#[test]
fn the_calculator_stays_on_when_idle_for_ten_minutes() {
    // the firmware would switch itself off after ten idle minutes; in the page nothing is switched off
    let Some(mut m) = boot() else { return; };
    m.press(4, 1000); m.press(42, 1300); m.press(50, 1400);              // 1 ENTER
    m.run_to_tick(3000);
    let before = m.frame_hash().unwrap();
    m.run_to_tick(70000);
    assert_eq!(m.frame_hash().unwrap(), before, "the screen is as it was");
    m.press(43, 70100);                                                  // a key still works
    m.run_to_tick(70400);
    assert_ne!(m.frame_hash().unwrap(), before);
    assert_eq!(m.bus.faults, 0);
}

#[test]
fn annunciators_follow_shift_alpha_and_the_battery_shows_full() {
    let Some(mut m) = boot() else { return; };
    m.press(4, 1000);
    m.run_to_tick(1900);
    assert_eq!(m.bus.annunciators() & 0x1F, 0, "nothing lit on the home screen (the hourglass pulses only while busy: {:x})", m.bus.annunciators());
    assert_eq!(m.bus.annunciators() & 0x3C0, 0x3C0, "battery full");
    m.press(41, 2000); m.run_to_tick(2300);                                             // SHIFT
    assert_eq!(m.bus.annunciators() & 0xF, 0x1, "left arrow for SHIFT");
    m.press(41, 2400); m.run_to_tick(2700);                                             // SHIFT again: off
    assert_eq!(m.bus.annunciators() & 0xF, 0x0);
    m.press(36, 2800); m.run_to_tick(3100);                                             // ALPHA
    assert_eq!(m.bus.annunciators() & 0xF, 0x4, "A..Z for ALPHA");
    m.press(36, 3200); m.run_to_tick(3500);                                             // ALPHA ALPHA: locked, still A..Z
    assert_eq!(m.bus.annunciators() & 0xF, 0x4);
    m.press(36, 3600); m.run_to_tick(3900);                                             // third: off
    assert_eq!(m.bus.annunciators() & 0xF, 0x0);
    m.press(41, 4000); m.press(36, 4100); m.run_to_tick(4400);                          // SHIFT ALPHA: a..z
    let a = m.bus.annunciators();
    assert_eq!(a & 0x8, 0x8, "a..z for SHIFT ALPHA ({:x})", a);
    let saved = m.save_state();
    let mut n = boot().unwrap(); n.load_state(&saved).unwrap();
    assert_eq!(n.bus.annunciators(), a, "they survive a saved state");
}

#[test]
fn the_entry_line_shows_a_flashing_vertical_line() {
    let Some(mut m) = boot() else { return; };
    m.press(4, 1000);
    m.press(38, 1500);                                                   // 5
    m.run_to_tick(1710);                                                 // the cursor switches every half second (50 ticks), at 1700, 1750, ...
    let a = m.frame().unwrap();
    m.run_to_tick(1760);
    let b = m.frame().unwrap();
    m.run_to_tick(1810);
    let c = m.frame().unwrap();
    let changed = |p: &[u8], q: &[u8]| -> Vec<(usize, usize)> {
        let mut v = vec![];
        for y in 0..127 { for x in 0..256 { if p[y * 258 + x] != q[y * 258 + x] { v.push((x, y)); } } }
        v
    };
    let d = changed(&a, &b);
    assert_eq!(d.len(), 16, "half a second later the cursor (one column, sixteen rows) has switched: {:?}", d);
    assert!(d.iter().all(|&(x, _)| x == d[0].0), "a vertical line");
    assert_eq!(changed(&a, &c).len(), 0, "and it is back one second later");
    // the same on an empty line after a backspace
    m.press(20, 1900); m.run_to_tick(2010);
    let e = m.frame().unwrap(); m.run_to_tick(2060); let f = m.frame().unwrap();
    assert_eq!(changed(&e, &f).len(), 16);
}

/// Statistics 1Var after `extra` more keys: the softkey row of the frame.
fn stat1var_softkeys(extra: &[u8]) -> Option<Vec<u8>> {
    let mut m = boot()?;
    m.press(4, 1000); m.press(12, 1400);
    let mut t = 1520;
    for _ in 0..10 { m.press(9, t); t += 30; }
    for _ in 0..12 { m.press(15, t); t += 30; }
    m.press(50, t); t += 250;                                           // START: the list editor of Statistics 1Var
    for &k in extra { m.press(k, t); t += 150; }
    m.run_to_tick(t + 250);
    let f = m.frame()?;
    Some((118..127).flat_map(|y| f[y * 258 + 128..y * 258 + 170].to_vec()).collect())  // the BIG softkey
}

#[test]
fn list_editors_start_with_big_on() {
    let (Some(start), Some(once), Some(twice)) = (stat1var_softkeys(&[]), stat1var_softkeys(&[3]), stat1var_softkeys(&[3, 3])) else { return; };
    let light = |v: &[u8]| v.iter().filter(|&&p| p <= 1).count();       // the softkey is white on black: the bullet adds white
    assert_ne!(start, once, "the BIG key switches something");
    assert_eq!(start, twice, "and back");
    // "BIG" with the bullet (on) has more white than "BIG" alone (off): it starts on, as on HP's own simulator
    assert!(light(&start) > light(&once), "BIG starts on: {} against {}", light(&start), light(&once));
}

/// The first key on the language list is taken, whenever it comes, and the hourglass does not pulse over the list.
#[test]
fn the_first_key_on_the_language_list_is_taken() {
    let Some(mut m) = boot() else { return; };
    let mut late = boot().unwrap();
    late.press(4, 900); late.run_to_tick(1600);
    let home = late.frame_hash().expect("a picture");
    let mut lit = 0;
    for t in 300..700 {
        m.run_to_tick(t);
        if m.bus.annunciators() & 0x10 != 0 { lit += 1; }
    }
    assert!(lit <= 3, "the hourglass shows for a moment at most over the language list ({lit} ticks)");
    for at in [380u64, 430, 460, 500, 600] {
        let mut k = boot().unwrap();
        k.press(4, at); k.run_to_tick(1600);
        assert_eq!(k.frame_hash().expect("a picture"), home, "a key pressed at tick {at} leaves the language list");
    }
}

/// Textbook display is on in a fresh calculator: 1/2 entered at the home view is shown as a stacked fraction (two text rows tall),
/// not as the flat text "1/2" (one row).
#[test]
fn textbook_display_is_on_at_first_start() {
    let Some(mut m) = boot() else { return; };
    m.press(4, 1000); m.run_to_tick(1500);
    let before = m.frame().unwrap();
    for (n, c) in [42u8, 30, 43, 50].iter().enumerate() { m.press(*c, 1500 + 120 * n as u64); }
    m.run_to_tick(2600);
    let after = m.frame().unwrap();
    let rows: Vec<usize> = (14..100).filter(|&y| (0..60).any(|x| before[y * 258 + x] != after[y * 258 + x])).collect();
    let span = rows.last().unwrap() - rows.first().unwrap() + 1;
    assert!(span >= 16, "a stacked fraction is two text rows tall, not {span}");
}

/// The forms measure their text with the font the interface mode selects (the font index defaults to mode - 1): the Triangle Solver
/// shows 3-4-5 as alpha = 3.68699E1 (6 digits, as HP's simulator does), not 3.68698976E1 (9 digits).
#[test]
fn form_numbers_use_the_font_of_the_interface_mode() {
    let Some(mut m) = boot() else { return; };
    m.press(4, 1000);
    let mut t = 1300u64;
    let keys: Vec<u8> = [12u8, 15, 15, 15, 15, 15, 15, 15, 15, 15, 15, 50, 44, 50, 37, 50, 38, 50, 5].to_vec();   // APPS, Triangle Solver, A=3 B=4 C=5, SOLVE
    for k in keys { m.press(k, t); t += 120; }
    m.run_to_tick(t + 700);
    let raw = m.frame().unwrap();
    // the alpha field is the dark box that starts at column 120; its text is lighter than the box
    let right = (19..28).flat_map(|y| (122..192).filter(move |&x| x < 192).map(move |x| (x, y))).filter(|&(x, y)| raw[y * 258 + x] != 3).map(|(x, _)| x).max().unwrap();
    assert!(right < 175, "the alpha text ends at column {right}: too many digits");
}

#[test]
fn the_plot_trace_line_has_its_separators() {
    // "T: 0 (0,0)": the separators between the parameter and the point come from static data the firmware expects to be filled at start-up
    let Some(mut m) = boot() else { return; };
    let keys: [(u64, u8); 16] = [(1000, 4), (1300, 12), (1420, 15), (1540, 15), (1660, 15), (1780, 15), (1900, 15), (2020, 50),
        (2140, 6), (2260, 19), (2380, 50), (2500, 19), (2620, 27), (2740, 43), (2860, 50), (2980, 7)];
    for (t, c) in keys { m.press(c, t); }
    m.run_to_tick(3800);
    let f = m.frame().unwrap();
    let mut right = 0;
    for y in 112..127 { for x in 0..120 { if f[y * 258 + x] == 3 { right = right.max(x); } } }
    assert!(right >= 36, "the trace line ends at column {right}: the ' (', ',' and ')' separators are missing");
}

#[test]
fn the_entry_line_is_as_tall_as_its_font() {
    // The Home entry line is 17 rows tall (16 for the large font plus the separator): the separator sits at row 94, the digits end on row 107
    // and the soft-key bar starts at row 112. It was 13 rows tall (separator at 98), which clipped the bottom row of the digits.
    let Some(mut m) = boot() else { return; };
    m.press(4, 1000);
    for (n, c) in [42u8, 30, 32, 50, 32, 33, 34].iter().enumerate() { m.press(*c, 1300 + 120 * n as u64); }
    m.run_to_tick(2600);
    let f = m.frame().unwrap();
    let wide = |y: usize| (0..256).filter(|&x| f[y * 258 + x] == 3).count() >= 200;
    let sep = (60..112).rev().find(|&y| wide(y)).unwrap();
    assert_eq!(sep, 94, "the separator above the entry line is at row {sep}");
    let ink = |y: usize| (0..30).any(|x| f[y * 258 + x] == 3);
    assert!(ink(107), "the bottom row of the digits is missing");
    assert!(!ink(111), "the digits run into the soft-key bar");
}

#[test]
fn the_streamer_stats_key_opens_the_table() {
    // Apps, the Data Streamer (15th), Num, then STATS (F6): HP's simulator opens the Statistics 2Var table (columns C1..C4). A static
    // the start-up fills (the app name that key looks up) was 0, no app was found, and the next string lookup faulted millions of times.
    let Some(mut m) = boot() else { return; };
    m.press(4, 1000); m.press(12, 1300);
    let mut t = 1400;
    for _ in 0..14 { m.press(15, t); t += 100; }
    m.press(50, t); t += 100; m.press(8, t); t += 100; m.press(5, t); t += 100;
    m.run_to_tick(t + 300);
    assert_eq!(m.bus.faults, 0, "a fault loop after STATS");
    let f = m.frame().unwrap();
    let ink = |y0: usize, y1: usize, x0: usize, x1: usize| (y0..y1).any(|y| (x0..x1).any(|x| f[y * 258 + x] == 3));
    assert!(ink(0, 14, 40, 80), "the column header C1 is missing");
    assert!(ink(96, 112, 0, 40), "no entry prompt: Enter value or expression");
}

#[test]
fn every_call_into_the_unreadable_range_is_known() {
    // The runtime names each call the whole-app tour made into the part of the firmware we cannot read (redirects.txt says why zero is
    // right for each). What still falls through to "return 0" is this short list of calls whose result we do not know; a new entry here
    // means an unidentified call: look at it before adding it.
    let Some(mut m) = boot() else { return; };
    m.press(4, 1000);
    let mut t = 1300;
    for k in [42u8, 30, 32, 50, 12, 15, 15, 50, 6, 7, 8, 11, 41, 11, 3, 1, 50, 17, 46, 16, 46, 13, 46] { m.press(k, t); t += 120; }
    m.run_to_tick(t + 300);
    let known = [
        0x2EAB0u32,                                                    // the idle call of our own runtime
        0x2DA04, 0x270B0, 0x2ED7C, 0x2D3DC, 0x2709A, // result used by the caller, zero tolerated so far
        0x248B6, 0x2E950,                                              // result ignored or unclear
    ];
    let mut unknown: Vec<u32> = m.stubbed.keys().copied().filter(|a| !known.contains(a)).collect();
    unknown.sort();
    assert!(unknown.is_empty(), "calls into the unreadable range with no name: {:x?}", unknown);
}

#[test]
fn a_long_entry_does_not_run_the_scheduler_into_a_deleted_thread() {
    // A start-up thread that ends leaves its control block in our thread table; the firmware frees that memory and reuses it, and the
    // 25th typed digit landed on the block's state word, so the scheduler switched into it (the stack pointer read "00") and the
    // calculator died. 30 zeros must type, and still answer a key afterwards.
    let Some(mut m) = boot() else { return; };
    m.press(4, 1000);
    for k in 0..30u64 { m.press(47, 1300 + 100 * k); }
    m.run_to_tick(4500);
    assert_eq!(m.bus.faults, 0, "the calculator ran off into memory");
    let f = m.frame().unwrap();
    let ink = |y0: usize, y1: usize, x0: usize, x1: usize| (y0..y1).any(|y| (x0..x1).any(|x| f[y * 258 + x] == 3));
    assert!(ink(96, 110, 200, 256), "the typed zeros are missing from the end of the entry line");
    m.press(20, 4600);                                                   // backspace: still alive
    m.run_to_tick(4900);
    let g = m.frame().unwrap();
    assert!(f != g, "no response to a key after 30 digits");
}

#[test]
fn memory_the_firmware_reserves_beyond_ram_is_there_when_it_writes() {
    // After a few hundred keys the firmware's allocator creates a pool at 0xEE700000, an address no table maps (the real abort handler
    // commits it on first use). It was a bus fault: the pool header was lost. The window reads zero until written and is saved with the state.
    let Some(mut m) = boot() else { return; };
    m.bus.write32(0xEE70_001C, 0x1234_5678);
    m.bus.write32(0xEEFF_FFFC, 0x9ABC_DEF0);
    assert_eq!(m.bus.read32(0xEE70_001C), 0x1234_5678);
    assert_eq!(m.bus.read32(0xEE70_0020), 0);
    assert_eq!(m.bus.faults, 0);
    let saved = m.save_state();
    let mut n = boot().unwrap(); n.load_state(&saved).unwrap();
    assert_eq!(n.bus.read32(0xEE70_001C), 0x1234_5678, "kept in a saved state");
    assert_eq!(n.bus.read32(0xEEFF_FFFC), 0x9ABC_DEF0);
}

#[test]
fn a_list_of_five_hundred_twelve_elements_can_be_filled_and_the_calculator_goes_on() {
    // the page pool behind long lists once ran past the end of its window and overwrote firmware code
    let mut keys = vec![47, 0, 36, 28, 42, 28, 38, 42, 43, 29, 50];     // 0▸L1(512) ENTER
    keys.extend(typed("6*7"));
    let Some(got) = result_after(&keys, 1500) else { return; };
    let want = result_after(&[37, 43, 50], 500).unwrap();
    assert_eq!(got, want, "6*7 shows 42 after the long list was filled");
}

/// A program that stores into a list of 512 elements 24 times. Inside a program the list is shared (the variable and the
/// statement's own reference), so every store copies the list (copy on write). The copies of the read-only zero were not
/// counted objects, so nothing ever released their 512 cells (8 KB per store): the 17th store left the calculator spinning
/// in its out-of-memory loop (no key was taken any more).
#[test]
fn a_program_can_store_into_a_long_list_again_and_again() {
    let Some(mut m) = boot() else { return; };
    let mut setup: Vec<u8> = vec![41, 42, 1, 36, 36, 37, 38, 30, 30, 21, 28, 36, 50, 50, 41, 20, 5,       // Program catalog, NEW, name
        36, 36, 21, 42, 32, 31, 34, 37, 36, 36, 45, 36, 37, 41, 36, 36, 38, 30, 30, 21, 28, 36, 28, 29, 50,   // EXPORT Tunnel()
        36, 36, 17, 21, 23, 25, 30, 36, 50];                                                                 // BEGIN
    setup.extend([47, 0, 36, 28, 42, 28, 38, 42, 43, 29, 36, 49, 50]);                                          // 0▸L1(512);
    for _ in 0..24 { setup.extend([38, 0, 36, 28, 42, 28, 42, 29, 36, 49, 50]); }                              // 5▸L1(1);
    setup.extend([36, 36, 21, 30, 19, 36, 36, 49, 50, 1, 5, 11]);                                           // END; check, OK, Home
    let call: Vec<u8> = vec![36, 37, 41, 36, 36, 38, 30, 30, 21, 28, 36, 28, 29, 50];                   // Tunnel() ENTER
    m.press(4, 1000);
    let mut t = 1300;
    for &k in &setup { m.press(k, t); t += 100; }
    m.run_to_tick(t + 1000);
    assert!(!m.busy(), "writing the program does not lose the calculator");
    let mut t = m.ticks() + 100;
    for &k in &call { m.press(k, t); t += 100; }
    m.run_to_tick(t + 3000);
    assert!(!m.busy(), "the program ends: the calculator waits for keys again");
    assert_eq!(m.bus.faults, 0);
    let before = m.frame_hash().unwrap();
    m.press(37, m.ticks() + 50);                                         // a digit must appear in the entry line
    m.run_to_tick(m.ticks() + 300);
    assert_ne!(before, m.frame_hash().unwrap(), "a key is taken");
}

/// Keys for a program text typed in the program editor: capitals and the space with a single ALPHA, digits and a few signs as they are.
fn program_keys(text: &str) -> Vec<u8> {
    let letters = [16u8, 17, 18, 19, 21, 22, 23, 24, 25, 26, 27, 28, 29, 30, 31, 32, 33, 34, 35, 37, 38, 39, 40, 42, 43, 44];
    let mut k = vec![];
    for c in text.chars() {
        match c {
            'A'..='Z' => { k.push(36); k.push(letters[(c as u8 - b'A') as usize]); }
            ' ' => { k.push(36); k.push(45); }
            '0' => k.push(47), '1' => k.push(42), '2' => k.push(43), '3' => k.push(44), '4' => k.push(37),
            '5' => k.push(38), '6' => k.push(39), '7' => k.push(32), '8' => k.push(33), '9' => k.push(34),
            '(' => k.push(28), ')' => k.push(29), '+' => k.push(45), '>' => k.push(0),
            ';' => { k.push(36); k.push(49); }
            '\n' => k.push(50),
            _ => panic!("no key for {c:?}"),
        }
    }
    k
}

/// ISKEYDOWN(k) reads bit k of a mask in the firmware's RAM that its key driver keeps; nothing kept it here, so a program
/// that polls the keys (Tunnel moves with the up and down keys that way) never saw any. A key that is held, or was just pressed, is seen.
#[test]
fn a_program_that_polls_the_keys_sees_a_held_key() {
    let Some(mut m) = boot() else { return; };
    let mut setup: Vec<u8> = vec![41, 42, 1, 36, 36, 37, 38, 30, 30, 21, 28, 36, 50, 50, 41, 20, 5,       // Program catalog, NEW, name
        36, 36, 21, 42, 32, 31, 34, 37, 36, 36, 45, 36, 37, 41, 36, 36, 38, 30, 30, 21, 28, 36, 28, 29, 50];  // EXPORT Tunnel()
    setup.extend(program_keys("BEGIN\n0>A;\nFOR Z FROM 1 TO 20000 DO\nA+ISKEYDOWN(41)>A;\nEND;\nA;\nEND;\n"));
    setup.extend([1, 5, 11]);                                                                               // check, OK, Home
    let call: Vec<u8> = vec![36, 37, 41, 36, 36, 38, 30, 30, 21, 28, 36, 28, 29, 50];                   // Tunnel() ENTER
    m.press(4, 1000);
    let mut t = 1300;
    for &k in &setup { m.press(k, t); t += 100; }
    m.run_to_tick(t + 1000);
    assert!(!m.busy(), "writing the program does not lose the calculator");
    let mut result = |m: &mut Machine, held: Option<u8>| -> Vec<u8> {
        let mut t = m.ticks() + 100;
        for &k in &call { m.press(k, t); t += 100; }
        m.run_to_tick(t - 95);                                                  // the program is running
        if let Some(code) = held { m.key_down |= 1 << code; }                    // held down for the rest of the run (no key event)
        m.run_to_tick(t + 3000);
        m.key_down = 0;
        assert!(!m.busy(), "the program ends");
        let px = m.frame().unwrap();
        (84..97).flat_map(|y| px[y * 258 + 128..y * 258 + 256].to_vec()).collect()
    };
    let none = result(&mut m, None);
    let down = result(&mut m, Some(36));           // ALPHA is held, the program asks for SHIFT: still none
    let up = result(&mut m, Some(41));
    assert_eq!(none, down, "a key that is not asked for does not count");
    assert_ne!(none, up, "the program counted the SHIFT key while it was held");
    assert_eq!(m.bus.faults, 0);
}

/// The key-state mask the firmware reads for ISKEYDOWN: a tap shows for 100 ms, a held key for as long as it is held.
#[test]
fn the_key_state_mask_follows_taps_and_holds() {
    let Some(mut m) = boot() else { return; };
    let mask = |m: &mut Machine| m.bus.read32(0x42E0) as u64 | (m.bus.read32(0x42E4) as u64) << 32;
    m.run_to_tick(300);
    assert_eq!(mask(&mut m), 0, "no key down");
    m.press(9, 305);                                    // a tap on Up
    m.run_to_tick(308);
    assert_eq!(mask(&mut m), 1 << 9, "Up shows while it was just pressed");
    m.run_to_tick(330);
    assert_eq!(mask(&mut m), 0, "and is gone 100 ms later");
    m.key_press_hold(15);                               // Down goes down and stays
    m.run_to_tick(600);
    assert_eq!(mask(&mut m), 1 << 15, "Down stays down while it is held");
    m.key_release(15);
    m.run_to_tick(640);
    assert_eq!(mask(&mut m), 0, "and goes up with the release");
}

/// A key held down for a long time sends a press now and then (the page repeats it). A program that only polls the keys never
/// reads them, so only so many wait: they are not all typed when the program ends.
#[test]
fn key_events_nobody_reads_do_not_pile_up() {
    let Some(mut m) = boot() else { return; };
    m.press(4, 1000);
    m.run_to_tick(1300);
    for _ in 0..500 { m.key_press_hold(15); }
    assert!(m.bus.keyq.len() <= 16, "{} key events wait", m.bus.keyq.len());
    assert!(!m.bus.keyq.is_empty());
}

/// 0▸Ln(size) ENTER for the list number n (1 to 9).
fn store_list(n: usize, size: &str) -> Vec<u8> {
    let mut k = vec![47, 0, 36, 28, [42u8, 43, 44, 37, 38, 39, 32, 33, 34][n - 1]];
    k.extend(typed(&format!("({size})")));
    k
}

/// When the heap is really full the firmware reports "Insufficient memory" and goes on; it must not spin in its out-of-memory
/// handler. Six lists of 1500 elements hold more than the heap does, so the last one fails; later, with the lists made small again,
/// the same thing once more.
#[test]
fn running_out_of_memory_shows_an_error_and_the_calculator_goes_on() {
    let Some(mut m) = boot() else { return; };
    m.press(4, 1000);
    let mut t = 1300;
    let mut keys: Vec<u8> = vec![];
    for _ in 0..2 {
        for n in 1..=6 { keys.extend(store_list(n, "1500")); }
        for n in 1..=6 { keys.extend(store_list(n, "1")); }
    }
    for &k in &keys { m.press(k, t); t += 100; }
    m.run_to_tick(t + 500);
    assert!(!m.busy(), "the calculator waits for keys after running out of memory twice");
    assert_eq!(m.bus.faults, 0);
    let before = m.frame_hash().unwrap();
    m.press(37, m.ticks() + 50);                                         // a digit must appear in the entry line
    m.run_to_tick(m.ticks() + 300);
    assert_ne!(before, m.frame_hash().unwrap(), "a key is taken");
    // the error itself: the sixth list of 1500 does not fit, the same store of 100 does, and the screens differ
    let last = |size: &str| -> Option<Vec<u8>> {
        let mut keys: Vec<u8> = vec![];
        for n in 1..=5 { keys.extend(store_list(n, "1500")); }
        keys.extend(store_list(6, size));
        result_after(&keys, 800)
    };
    let (Some(full), Some(fits)) = (last("1500"), last("100")) else { return; };
    assert_ne!(full, fits, "the store that does not fit shows something other than the one that does");
}

/// A calculator lost in the program Tunnel(), which never ends (WHILE 1 DO END;): writes the program and runs it.
fn lost_in_a_program() -> Option<Machine> {
    let mut m = boot()?;
    let setup: Vec<u8> = vec![41, 42, 1, 36, 36, 37, 38, 30, 30, 21, 28, 36, 50, 50, 41, 20, 5,       // Program catalog, NEW, name
        36, 36, 21, 42, 32, 31, 34, 37, 36, 36, 45, 36, 37, 41, 36, 36, 38, 30, 30, 21, 28, 36, 28, 29, 50,   // EXPORT Tunnel()
        36, 36, 17, 21, 23, 25, 30, 36, 50, 36, 36, 40, 24, 25, 28, 21, 36, 36, 45, 42, 36, 45, 36, 19, 36, 31, 50,   // BEGIN, WHILE 1 DO
        36, 36, 21, 30, 19, 36, 36, 49, 50, 36, 36, 21, 30, 19, 36, 36, 49, 50,                          // END; END;
        1, 5, 11];                                                                                         // check, OK, Home
    let call: Vec<u8> = vec![36, 37, 41, 36, 36, 38, 30, 30, 21, 28, 36, 28, 29, 50];                   // Tunnel() ENTER
    m.press(4, 1000);
    let mut t = 1300;
    for &k in &setup { m.press(k, t); t += 100; }
    m.run_to_tick(t + 1000);
    assert!(!m.busy(), "writing the program does not lose the calculator");
    let mut t = m.ticks() + 100;
    for &k in &call { m.press(k, t); t += 100; }
    m.run_to_tick(t + 800);
    assert!(m.busy(), "the program never ends");
    for _ in 0..300 { let t = m.ticks(); m.run_to_tick(t + 1); assert!(m.sound(), "a program at work is worth saving, at tick {t}"); }
    let mut keyed = Machine::new();                                                                     // also with a key it does not read
    keyed.load_firmware(&std::fs::read(std::env::var("FIRMWARE").unwrap()).unwrap()).unwrap();
    keyed.load_state(&m.save_state()).unwrap();
    let t = keyed.ticks(); keyed.press(32, t + 5);
    for n in 1..=600 { keyed.run_to_tick(t + n); assert!(keyed.sound(), "{n} ticks after it was opened"); }
    assert!(keyed.busy());
    Some(m)
}

/// Resets a calculator lost in a program: the program must still be there, and running it again must lose it again.
#[test]
fn a_warm_reset_keeps_the_programs_after_a_program_that_never_ends() {
    let Some(mut m) = lost_in_a_program() else { return; };
    assert!(m.warm_reset(), "a key was taken while the firmware waited, so there is a state to go back to");
    m.run_to_tick(m.ticks() + 300);
    assert!(!m.busy(), "after the reset the calculator waits for keys again");
    let t = m.ticks() + 100;
    m.press(50, t);                                   // ENTER: Tunnel() is still on the entry line
    m.run_to_tick(t + 800);
    assert!(m.busy(), "the program is still there and runs");
}

/// One press of ON stops a running program, as on the calculator.
#[test]
fn on_stops_a_program_that_never_ends() {
    let Some(mut m) = lost_in_a_program() else { return; };
    let t = m.ticks() + 10;
    m.press(46, t);
    m.run_to_tick(t + 300);
    assert!(!m.busy(), "ON was pressed: the calculator waits for keys again");
}
