//! Runs the 30b/20b ROM image on the host: `run30b ROM [--script=CYCLE:ACTION,...] [--raw]`.
//!
//! Actions: `on` / `off` press and release the ON key, `k.C.R` / `u.C.R` press and release the key at column C
//! and row R.  `CYCLE` is the processor cycle at which the action happens.  The run ends a little after the last
//! action; the display is printed as text, and with `--raw` also as the controller's memory words.
use core30b::Machine;

fn main() {
    let args: Vec<String> = std::env::args().skip(1).collect();
    let Some(rom) = args.first() else { eprintln!("usage: run30b ROM [--script=CYCLE:ACTION,...] [--raw]"); std::process::exit(2) };
    let mut m = Machine::new();
    if let Err(e) = m.load_rom(&std::fs::read(rom).expect("cannot read the ROM image")) { eprintln!("{e}"); std::process::exit(1); }
    let script = args.iter().find_map(|a| a.strip_prefix("--script=")).unwrap_or("0:on,1500000:off");
    let mut events: Vec<(u64, Vec<&str>)> = script.split(',').map(|e| { let (t, a) = e.split_once(':').expect("CYCLE:ACTION"); (t.parse().expect("cycle"), a.split('.').collect()) }).collect();
    events.sort_by_key(|e| e.0);
    for (t, a) in &events {
        if *t > m.bus.cycles { m.run(*t - m.bus.cycles); }
        let key = |i: usize| a[i].parse::<usize>().expect("column or row");
        match a[0] { "on" => m.set_on(true), "off" => m.set_on(false), "k" => m.set_key(key(1), key(2), true), "u" => m.set_key(key(1), key(2), false), other => panic!("unknown action {other}") }
    }
    m.run(3_000_000);
    let d = m.display();
    println!("{}", d.number());
    for row in d.dots { println!("{}", row.iter().map(|&x| if x { '#' } else { '.' }).collect::<String>()); }
    let lit: Vec<&str> = core30b::layout::ANNUNCIATORS.iter().enumerate().filter(|(i, _)| d.annunciators >> i & 1 != 0).map(|(_, n)| *n).collect();
    println!("annunciators: {}", lit.join(" "));
    if args.iter().any(|a| a == "--raw") { println!("LCDRAW {}", m.bus.slcd.iter().map(|w| format!("{w:08x}")).collect::<Vec<_>>().join(" ")); }
}
