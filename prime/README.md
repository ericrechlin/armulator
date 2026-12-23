# HP Prime

An HP Prime graphing calculator in one HTML file: `prime.html` runs the real
firmware and works from your disk with no network.

The emulator is [WasmPrime](https://github.com/BeatSkip/WasmPrime) by
[BeatSkip](https://github.com/BeatSkip): an ARMv7-A/Thumb-2 interpreter for the
HP Prime firmware in WebAssembly. Not affiliated with HP.
HP, Hewlett-Packard and their logos are trademarks of HP Inc or Hewlett Packard Enterprise Company.

```
crates/prime-core   bus, CPU, SoC, HLE service layer, loader
crates/prime-cli    prime-run: headless runs, wall reports, evidence
crates/prime-wasm   the WebAssembly ABI the page uses
page/               what the shared page (../lite) needs for this model, and the page tests
faces/              the two faceplates and their lettering
web/                the emulator's JavaScript and headless checks
firmware/           where HP's firmware goes (see firmware/README.md)
workspace/          the calculator's disks A: and C:, where HP's files go (see workspace/README.md)
tools/              build helpers
```

## HP's files

The firmware and two files of the calculator's system disk are Hewlett-Packard's. They
are not in this repository. They come from HP's own firmware download (version 2.4.2, released
2026/09/09), which is on hpcalc.org. Get them once, before you build or test:

    python3 tools/fetch-hp-files.py

This downloads HP's zip (once; it is kept in `~/.cache/prime-web`), checks its SHA-256, reads
the three files we need out of the disk image inside it (`PRIME_APP.DAT`), checks the
SHA-256 of each, and writes them to `firmware/` and `workspace/`, where git ignores them.
Nothing in the zip is run. If you already have the zip, or this computer is offline, use
`python3 tools/fetch-hp-files.py --from /path/to/HP_Prime_Calculator_Firmware_20260909.zip`.
HP moves its files to another folder on hpcalc.org when a newer release comes out, so the tool
knows both addresses and trusts only the SHA-256. `--check` says whether the files are in place. Without them the build and the tests
stop and say so.

## Build

    python3 tools/fetch-hp-files.py      # once
    python3 ../build.py prime

writes `../build/prime.html`. It needs Rust with the `wasm32-unknown-unknown`
target and Emscripten (`emcc` on PATH, or `EMSDK`). The only download is HP's zip above.

## What runs today

The firmware boots to a working calculator, natively and in the browser: first-run
setup, Home, CAS, the application library, plots, Python, keys and touch. It runs in
real time. In the browser hot ARM code is translated to WebAssembly, which on the
development machine gives an estimated 60 to 80% of the real CPU's power.

## Develop

In this folder:

```sh
cargo test --offline --release           # needs HP's files; includes the firmware regressions
tools/build-web.sh                       # what the Node checks in web/ load
python3 page/test.py                     # prime.html in Chromium and Firefox (Playwright, Pillow)
python3 page/test_touch.py                # the same page as a phone would use it
python3 page/test_paste.py                # Ctrl+V and Paste type text, read back from the drive
python3 page/test_files.py                # Load files and Save files, with the real firmware
node page/test_paste_plan.mjs             # which keys type which characters, on a model of the editor
python3 page/test_lastcalc.py              # the last calculation survives a reload, and a killed browser
python3 page/test_compact.py              # the Compact view: toggle, size, kept choice, keys and touch
python3 page/test_wheel.py                 # the mouse wheel over the touchscreen scrolls the view
python3 page/test_fresh.py                 # a build from a bare export of the sources takes a dropped file
```

The golden test (`crates/prime-core/tests/golden.rs`) replays `golden/scenarios.seq` and
compares each screen with a SHA-256 in `golden/hashes.tsv`; no picture of HP's screens is
kept. When a screen differs, the test writes what came out to `target/golden-actual/`;
`python3 tools/golden-diff.py` turns those into PNGs and shows where they differ from a
folder of earlier pictures (`--reference DIR`), if you have one.

## License

The project is free software under the GNU General Public License, version 2 or (at your
option) any later version (`GPL-2.0-or-later`); the text is in [LICENSE](LICENSE). Each source file
carries an SPDX line saying so.

Copyright (C) 2026 The prime-web authors

The license does not cover what belongs to HP: the firmware (`firmware/`), the
files on the calculator's disks (`workspace/`), and the HP name and logo, also
where the faceplates draw them. These remain HP's, and HP does not make or endorse this project.

Parts that are not ours keep their own terms and their full notices:

- The emulator started from [WasmPrime](https://github.com/BeatSkip/WasmPrime) by BeatSkip and
  contributors, which declares its code "MIT OR Apache-2.0". What this project took from it is
  used under the MIT terms; copyright (c) The WasmPrime authors (BeatSkip and contributors),
  and the text, with its copyright lines, is `third_party/wasmprime/LICENSE.txt`.
- The names of the calculator's system services (`crates/prime-core/src/svc_names.rs`,
  generated by `tools/gen_service_names.py`) come from the Muteki SDK, MIT,
  copyright dogtopus; its license is `third_party/muteki/LICENSE.txt`.
- `web/link.js` (the calculator's USB messages) follows libhpcalcs of the hplp project,
  GPL-2.0-or-later, copyright (C) 2013 Lionel Debroux, with code patterns by Romain Lievin,
  Benjamin Moody and the other libti* authors; see `third_party/libhpcalcs/`.
- stb_truetype (`../lite/third_party/stb`): public domain or MIT, used here under MIT.
- Jost, the faceplates' lettering (`faces/PrimeJost-*.ttf`): SIL Open Font
  License 1.1, `faces/OFL.txt`.
- Built into `prime.html`: the Rust standard library (MIT or Apache-2.0), the
  Emscripten runtime (MIT), the musl C library (MIT) and compiler-rt
  (Apache-2.0 with LLVM exception). Their texts are in the page's About.
