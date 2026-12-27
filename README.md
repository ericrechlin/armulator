# Modern Emulators

Emulators of HP's later calculators, with ARM and other processors. Each runs HP's own firmware on an
emulated processor, in one HTML page that works offline.

Version 1.1. [CHANGES.md](CHANGES.md) says what is new.

Choose a model on the [website](#web-site) or open its Lite page offline.
Both offer **On top** in supported browsers. Close the small window to return
to the tab. Closing the tab closes both.

| Model | Folder | What it needs to build |
| --- | --- | --- |
| HP Prime | `prime/` | HP's files, fetched by `prime/tools/fetch-hp-files.py` |
| HP 39gII | `hp39gii/` | HP's `firmware.sb`, which the build fetches from hpcalc.org |
| HP 30b | `hp30b/` | HP's ROM, which the build fetches from hpcalc.org |
| HP 20b | `hp30b/` | HP's ROM, which the build fetches from hpcalc.org |
| HP 17bII+ | [hp17b/](hp17b/README.md) | HP's program image, which the build fetches from hpcalc.org |
| HP 10bII+ | `hp10bii/` | The version of the firmware by José González Divassón that adds RPN, which the build fetches from hpcalc.org |
| HP 35s | `hp35s/` | HP's program image, which the build fetches from hpcalc.org |
| HP 33s | `hp33s/`, `hp35s/` | HP's program image, which the build fetches from hpcalc.org |
| HP SmartCalc 300s | [hp300s/](hp300s/README.md) | HP's ROM, which the build fetches from hpcalc.org |
| HP 300s+ | [hp300s/](hp300s/README.md) | HP's ROM, which the build fetches from hpcalc.org |

`lite/` is the page the models share: the faceplate and its scaling, the
toolbar, keys and touch, and saving. A model supplies the machine, in
`<model>/page/model.js`.

No firmware or other file of HP's is in this repository. The 39gII build takes
HP's firmware out of HP's Connectivity Kit for the 39gII
(<https://www.hpcalc.org/details/9896>): it downloads the kit once, keeps it in
`~/.cache/armulator`, accepts it only with the expected SHA-256, and puts the
firmware into the page without running anything of the kit. To build offline,
give your own copy: `python3 build.py 39gii --firmware firmware.sb`.

The 30b and 20b builds do the same with HP's ROM images, the 30b's from HP's 30b firmware
download on hpcalc.org; `python3 build.py 30b --rom HP30B.bin` takes your copy.
So do the 35s (`--firmware FILE`), the 33s (`--rom33s FILE`, HP's `A06.sml` or the image in it), the 17bII+, the 300s
and the 300s+ (`--rom FILE`). Theirs come from HP's Virtual Calculators at hpcalc.org, of which nothing is run: the 33s's from
<https://www.hpcalc.org/details/9900>, the 17bII+'s from <https://www.hpcalc.org/details/9907>, the 300s's from
<https://www.hpcalc.org/details/9905> and the 300s+'s from <https://www.hpcalc.org/details/9906>. `lite/pack.py`,
`check.py` and the site's build take `--rom33s`, `--rom17b`, `--rom300s` and `--rom300splus`.
Their faces are our own drawings of the calculators (`hp30b/tools/gen_face.py`); the 30b's page
can also show the programming-key overlay (Settings, off at first).

Every calculator can be shown without its case with Compact, and on the web site turned to landscape
with Rotate, with keys beside the display. The page keeps the choice. The single-file pages have no
landscape, to stay small. Each generator writes both faces of a calculator (`30b.face` and
`30b-wide.face`); Compact is in both. `hp30b/tests/layout_test.py` presses every key in every layout.

## Build

Needs Rust with the `wasm32-unknown-unknown` target and Emscripten (`emcc` on
PATH, or `EMSDK`). Install fontTools for the 17bII+, 300s and 300s+ drawings.

    python3 prime/tools/fetch-hp-files.py      # once, for the Prime
    python3 build.py prime                     # build/prime.html
    python3 build.py 39gii                     # build/39gii.html
    python3 build.py 30b                       # build/30b.html
    python3 build.py 20b                       # build/20b.html
    python3 build.py 17b                       # build/17biiplus.html
    python3 build.py 10bii                     # build/10biiplus.html
    python3 build.py 35s                       # build/35s.html
    python3 build.py 33s                       # build/33s.html
    python3 build.py 300s                      # build/300s.html
    python3 build.py 300splus                  # build/300splus.html

This also works from the source package, without git. `lite/pack.py` and `check.py` need the
repository with its history.

All ten pages in one ZIP, `build/modern-emulators-1.1-lite.zip`, with a README.txt, the
license and SHA256SUMS:

    python3 lite/pack.py                       # builds them first; --built packs what is in build/

`--site` packs the web site below into `build/modern-emulators-1.1-site.zip` instead, and `--source`
every file of the last commit into `build/modern-emulators-1.1-source.zip`. Each file in
them has the date and time of its last change: the newest commit among the files it is made of.

## Web site

    python3 build.py site

writes `build/site/` with the same ten models.

The web page needs a web server. Choose the model at the top left. Its core and
firmware are loaded only then, from `models/`. The names of the script and of the models' files
have a sum of their content, so a browser never mixes two versions: a new version goes over the old
one, and the old files may be deleted a week or so later. The address names the
model after the `#`: `#35s`, `#10biiplus`. The name at the top left is that of the folder
the page is in. Drag the calculator's lower right corner to resize it, with Ctrl to any
shape; a double click on it fits it to the window. Each model's state is kept in the
browser separately. Each calculator there is the one of its single-file page,
with the same core, face and keys. The build needs what the individual pages need, the
Prime's files included.

On HTTPS or localhost, use **Install** in Chrome to give the site its own
window. On iPhone, use Safari's **Share → Add to Home Screen** and turn on
**Open as Web App** if offered. Keep the server available. It should serve
`.webmanifest` as `application/manifest+json`. The app icon uses the top of
the HP 35s face, as its browser tab does (see [the artwork credits](hp35s/NOTICE)).

In the same Chrome profile, the app and a tab at the same site share saved
calculators. Close the first window before you continue in the other. On
iPhone the Home Screen app starts with its own storage. Use **Save state as**
in Safari, then **Open state** in the app for each calculator. Keep your files
until you have checked your work.

To try it on your own computer:

    python3 -m http.server -d build/site

## Check

    python3 check.py [prime|39gii|30b|10bii|17b|35s|33s|300s|300splus|site] [--firmware firmware.sb]
                     [--rom30b HP30B.bin] [--rom20b HP20B.bin] [--rom33s FILE]
                     [--rom17b FILE] [--rom300s FILE] [--rom300splus FILE] [--release] [--jobs N]

builds, runs the cores' tests and the pages' tests in Chromium and Firefox
(Playwright), looks for names and paths of the person building, and prints how
long each step took. The pages' tests run side by side, `--jobs` at a time
(8 unless you say, and never more than there are processors); those that measure time
run last, one by one. `--release` also builds each model again from a
fresh clone; run it before a release. Without a model it checks all ten and the web
page. It ends with "All checks passed." only if everything asked for was tested; if a
firmware or anything else was missing, it says "NOT COMPLETE", names it, and the
exit code is not 0.

## License

GNU General Public License, version 2 or (at your option) any later version; see
[LICENSE](LICENSE). Parts that are not ours keep their own terms; see each
model's folder and the page's About.

Not affiliated with or endorsed by HP Inc.
HP, Hewlett-Packard and their logos are trademarks of HP Inc or Hewlett Packard Enterprise Company.
