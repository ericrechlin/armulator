# armulator

Emulators of HP's ARM-based calculators. Each runs HP's own firmware on an
emulated processor, in one HTML page that works offline.

| Model | Folder | What it needs to build |
| --- | --- | --- |
| HP Prime | `prime/` | HP's files, fetched by `prime/tools/fetch-hp-files.py` |
| HP 39gII | `hp39gii/` | nothing of HP's; the page asks for your `firmware.sb` |

`lite/` is the page the models share: the faceplate and its scaling, the
toolbar, keys and touch, and saving. A model supplies the machine, in
`<model>/page/model.js`.

No firmware or other file of HP's is in this repository.

## Build

Needs Rust with the `wasm32-unknown-unknown` target and Emscripten (`emcc` on
PATH, or `EMSDK`).

    python3 prime/tools/fetch-hp-files.py      # once, for the Prime
    python3 build.py prime                     # build/prime.html
    python3 build.py 39gii                     # build/39gii.html

## Check

    python3 check.py [prime|39gii] [--firmware firmware.sb]

builds, runs the cores' tests and the pages' tests in Chromium and Firefox
(Playwright), builds again from a fresh clone, and looks for names and paths of
the person building. The 39gII tests that start the calculator need
`--firmware`.

## License

GNU General Public License, version 2 or (at your option) any later version; see
[LICENSE](LICENSE). Parts that are not ours keep their own terms; see each
model's folder and the page's About.

Not affiliated with or endorsed by HP Inc.
