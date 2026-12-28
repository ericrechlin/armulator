#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-2.0-or-later
"""Check the pages before they are passed on.

    python3 check.py [prime|39gii|30b|10bii|17b|35s|33s|300s|300splus|site] [--firmware firmware.sb] [--rom30b HP30B.bin] [--rom20b ROM.bin] [--rom10b 10b.bin] [--rom35s 35s.sml] [--rom33s A06.sml] [--rom17b FILE] [--rom300s FILE] [--rom300splus FILE] [--release] [--jobs N]

Builds, runs the cores' tests and the pages' tests, and looks through the
sources for names and paths of the person building; it prints how long each
step took and the total. The builds and the cores' tests run one after
another; the pages' tests, which only read what was built, then run --jobs at
a time (default: 8, and never more than there are processors), the longest first,
each once per browser. Those that measure time come last, one after another with
nothing beside them. The 39gII uses HP's firmware as the build fetches it,
or --firmware. "site" builds the web page with every model and drives it in
Chromium and Firefox. --release also builds each model again from a fresh clone (git
keeps no empty folder and nothing ignored: what is committed must be what that
build needs): run it before a release, not after every change.

Without a model it checks all ten and the web page. The 300s and 300s+ are
always checked together, as they exchange files. A test that could not test
something ends with exit code 77 and says what in a line "NOT TESTED: ...". Then,
or when a firmware is missing (HP's files could not be fetched),
the last line is "NOT COMPLETE: ..." and the exit code is 77; after a failure of
something else it is 1. Only "All checks passed." and exit code 0 mean that everything asked for
was tested. A test that is in neither this file's checks nor the list here is a
failure too.

Run by hand:
    prime/page/test_paste_stray.py   pastes a long program again and again
    prime/web/bench.mjs              speed, with prime-core's example "bench"
    hp39gii/tests/compare.sh         the core against Unicorn, which it needs
    hp39gii/tests/filter_trace.py    (part of compare.sh)
"""
import argparse
import concurrent.futures
import os
import re
import shutil
import subprocess
import sys
import tempfile
import threading
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parent
sys.path.insert(0, str(ROOT / "lite"))
import build as lite  # noqa: E402
import pack  # noqa: E402
sys.path.insert(0, str(ROOT / "hp39gii/tools"))
import fetch_firmware  # noqa: E402

PRIME_TESTS = ("test_paste", "test_brackets", "test_held", "test", "test_touch", "test_files", "test_dpad", "test_drop", "test_clock", "test_compact",
               "test_wheel", "test_labels", "test_places", "test_lastcalc")
# In Node, with the files of prime/tools/build-web.sh.
PRIME_NODE_TESTS = ("web/link-proof.mjs", "web/scan-proof.mjs", "web/calculator-check.mjs", "web/usb-check.mjs", "web/jit-check.mjs",
                    "web/files-check.mjs", "web/link-check.mjs", "page/test_paste_plan.mjs")
MODELS = ("prime", "39gii", "30b", "10bii", "35s", "33s", *pack.ROMS, "site")
SCIENTIFIC_300 = ("300s", "300splus")
NOT_TESTED = 77   # the exit code of a test that left something out
# About how many seconds a long test takes in one browser: the longest start first, so that none is left over at the
# end. A test that is not here starts after these; a wrong figure costs time and nothing else.
SECONDS = {"prime test_paste": 640, "prime test_places": 530, "prime test_brackets": 485, "39gii page": 440, "prime test": 380,
           "site page": 250, "prime test_touch": 230, "prime test_held": 225, "screen, sizes and copying": 215, "30b page": 215,
           "prime test_files": 205, "20b page": 195, "prime test_drop": 120, "35s page": 105, "10bII+ page": 100, "prime test_dpad": 70,
           "prime test_compact": 75, "prime test_clock": 60, "33s page": 68, "prime test_wheel": 62, "prime test_labels": 57}
# The held key has to keep up with a keyboard. A pinch needs both fingers before a single press takes effect.
ALONE = ("test_files", "test_lastcalc", "test_held", "test_touch", "web/calculator-check.mjs")
JOBS = 8
# What each model needs from the web: its name, the file, and the script that gets it. (The Prime's go to their own place.)
FETCH = {"prime": ("HP's Prime files", "", "prime/tools/fetch-hp-files.py"),
         "39gii": ("HP's 39gII firmware", "firmware.sb", "hp39gii/tools/fetch_firmware.py"),
         "30b": ("HP's 30b ROM", "HP30B.bin", "hp30b/tools/fetch_rom.py", "30b"),
         "20b": ("HP's 20b ROM", "HP20B.bin", "hp30b/tools/fetch_rom.py", "20b"),
         "10bii": ("the 10bII+ firmware", "10b.bin", "hp30b/tools/fetch_rom.py", "10b"),
         "35s": ("HP's 35s firmware", "35s.rom", "hp35s/tools/fetch_firmware.py"),
         "33s": ("HP's 33s firmware", "33s-fetched.rom", "hp35s/tools/fetch_firmware.py", "33s"),
         "17b": ("HP's 17bII+ firmware", "17b.rom", "hp17b/tools/fetch_rom.py"),
         "300s": ("HP's 300s ROM", "300s.rom", "hp300s/tools/fetch_rom.py", "300s"),
         "300splus": ("HP's 300s+ ROM", "300splus.rom", "hp300s/tools/fetch_rom.py", "300splus")}
files = {}   # what fetched() got, by model
BROWSERS = ("chromium", "firefox")
HP_FILES = ("prime/firmware/armfir.elf", "prime/workspace/A")
failed = []
missing = []   # what was asked for and not tested
times = []   # (step, seconds)
tests = []   # (step, command, folder, environment, alone): they wait for run_tests()


def step(name, *command, cwd=ROOT, env=None, counts=True):
    print(f"\n=== {name}", flush=True)
    start = time.monotonic()
    result = subprocess.run([str(part) for part in command], cwd=cwd, env=env)
    times.append((name, time.monotonic() - start))
    print(f"--- {name}: {times[-1][1]:.1f} s", flush=True)
    if result.returncode == NOT_TESTED:
        missing.append(name)
    elif result.returncode and counts:
        failed.append(name)
    return not result.returncode


def fetched(model, work):
    """HP's file for a model, fetched once into `work`, or None. A download that fails is not a failure of what is
    checked: the model is left out, and the end of the check says so."""
    if model not in files:
        what, file, *command = FETCH[model]
        path = Path(work) / file
        got = step(f"get {what}", sys.executable, *command, *([] if model == "prime" else [path]), counts=False)
        files[model] = path if got else None
        if not got:
            missing.append(f"the {model}: {what} could not be fetched")
    return files[model]


def test(name, *command, cwd=ROOT, env=None, alone=False):
    """A step that builds nothing and changes nothing the other tests read: it runs later, beside them, or `alone`
    after them if it measures time."""
    tests.append((name, command, cwd, env, alone))


def page_test(name, *command, browsers=BROWSERS, alone=False):
    for browser in browsers:
        test(f"{name} ({browser})", *command, browser, alone=alone)


def processors():
    """How many this run may use: HPSLOT_J where a job slot says so, else the least of what the computer has, what the
    process may run on and what a container's limit lets it have."""
    if os.environ.get("HPSLOT_J"):
        return max(1, int(os.environ["HPSLOT_J"]))
    count = os.cpu_count() or 2
    if hasattr(os, "sched_getaffinity"):
        count = min(count, len(os.sched_getaffinity(0)))
    try:
        quota, period = Path("/sys/fs/cgroup/cpu.max").read_text().split()
        if quota != "max":
            count = min(count, int(quota) // int(period))
    except (OSError, ValueError):   # no such limit here
        pass
    return max(1, count)


def run_tests(jobs):
    """Run the waiting tests, `jobs` at a time and the longest first, then those that measure time, one by one; each
    one's output is printed whole when it ends."""
    printing = threading.Lock()

    def run(item):
        name, command, cwd, env, _ = item
        start = time.monotonic()
        lines = []   # each with the second it came at, which shows where a slow test spends its time
        returncode = 1
        try:
            with subprocess.Popen([str(part) for part in command], cwd=cwd, env=dict(env or os.environ, PYTHONUNBUFFERED="1"),
                                  stdout=subprocess.PIPE, stderr=subprocess.STDOUT) as process:
                for line in process.stdout:
                    lines.append(b"%6.1f  " % (time.monotonic() - start) + line.rstrip(b"\r\n") + b"\n")
            returncode = process.returncode
        except OSError as error:   # the program could not be started: a failed step, not the end of the check
            lines.append(f"{error}\n".encode())
        seconds = time.monotonic() - start
        with printing:
            print(f"\n=== {name}", flush=True)
            sys.stdout.buffer.write(b"".join(lines))
            sys.stdout.buffer.flush()
            print(f"--- {name}: {seconds:.1f} s", flush=True)
            times.append((name, seconds))
            left_out = [line.split(b"NOT TESTED: ", 1)[1].decode(errors="replace").strip() for line in lines if b"  NOT TESTED: " in line]
            if left_out or returncode == NOT_TESTED:
                missing.append(f"{name}: {'; '.join(dict.fromkeys(left_out)) or 'it does not say what'}")
            if returncode not in (0, NOT_TESTED):
                failed.append(name)

    beside = sorted((item for item in tests if not item[4]), key=lambda item: -SECONDS.get(item[0].split(" (")[0], 0))
    alone = [item for item in tests if item[4]]
    print(f"\n{len(beside)} tests, {jobs} at a time", flush=True)
    with concurrent.futures.ThreadPoolExecutor(jobs) as pool:
        list(pool.map(run, beside))
    print(f"\n{len(alone)} tests that measure time, one at a time", flush=True)
    for item in alone:
        run(item)
    tests.clear()


def private():
    print("\n=== names and paths", flush=True)
    start = time.monotonic()
    words = lite.private_text().pattern.split(b"|")
    # Only the person's names: the sources mention /tmp and the like for good reasons.
    names = [word for word in words if b"/" not in word and b"\\" not in word]
    pattern = re.compile(b"|".join([rb"/home/(?!web_user)\w+/", rb"/Users/\w+/", *names]), re.I)
    tracked = subprocess.run(["git", "ls-files", "-z"], cwd=ROOT, check=True, capture_output=True).stdout
    messages = subprocess.run(["git", "log", "--format=%B%an %ae %cn %ce"], cwd=ROOT, check=True,
                              capture_output=True).stdout
    found = [name for name in tracked.decode().split("\0")
             if name and pattern.search((ROOT / name).read_bytes())]
    if pattern.search(messages):
        found.append("(commit messages or authors)")
    if found:
        print("\n".join(found))
        failed.append("names and paths")
    times.append(("names and paths", time.monotonic() - start))


def node():
    """Node on the PATH, or the one that Playwright, which the pages' tests need anyway, brings along."""
    found = shutil.which("node")
    if not found:
        import playwright
        found = Path(playwright.__file__).parent / "driver" / ("node.exe" if os.name == "nt" else "node")
    return found


def every_test_is_known():
    """A test that no check starts and no list names is as good as none."""
    print("\n=== every test is started here or listed as run by hand", flush=True)
    tracked = subprocess.run(["git", "ls-files"], cwd=ROOT, check=True, capture_output=True, text=True).stdout.split("\n")
    ours = (ROOT / "check.py").read_text(encoding="utf-8")
    # The Rust tests are cargo's to find, except those that need a feature: they are named in check_33s.
    named = [name for name in tracked
             if re.search(r"(/tests/[^/]+|/page/test[^/]*|[-_/](test|check|proof|bench))\.(py|mjs|sh)$|^hp33s/tests/(?!common)\w+\.rs$", name)]
    def known(name):
        stem = Path(name).stem
        return (name in ours or name.removeprefix("prime/") in PRIME_NODE_TESTS or name.startswith("prime/page/") and stem in PRIME_TESTS
                or name.endswith(".rs") and f'"{stem}33s"' in ours)
    # hp35s/tests/face_words.py is no test: the two legend tests share it.
    forgotten = [name for name in named if not known(name)]
    if forgotten:
        print("\n".join(forgotten))
        failed.append("every test is started or listed")


def left_out_on_purpose(models):
    """The core tests marked #[ignore], with their reasons."""
    folders = {"prime": "prime", "10bii": "hp10bii", "17b": "hp17b", "39gii": "hp39gii", "30b": "hp30b", "35s": "hp35s", "33s": "hp33s"}
    for model in models:
        for path in sorted((ROOT / folders[model]).glob("**/tests/*.rs")) if model in folders else []:
            for reason, name in re.findall(r'#\[ignore(?: = "([^"]*)")?\]\s*fn (\w+)', path.read_text(encoding="utf-8")):
                print(f"Left out on purpose: {path.relative_to(ROOT).as_posix()}, {name}: {reason or 'no reason given'}")


def site_options(roms):
    return [arg for name, file in roms.items() for arg in ("--rom" + name, file)]


def fresh_clone(models, firmware, roms):
    """Git keeps no empty folder and nothing ignored: the build must not need either."""
    with tempfile.TemporaryDirectory() as work:
        # A folder clearly longer than this one and elsewhere: the build must not depend on where it is (see below).
        copy = Path(work) / "a-fresh-clone-in-a-folder-with-a-clearly-longer-name" / "armulator"
        if not step("clone", "git", "clone", "-q", ROOT, copy):
            return
        for model in models:
            if model in ("prime", "site"):
                for name in HP_FILES:
                    copying = shutil.copytree if (ROOT / name).is_dir() else shutil.copy
                    copying(ROOT / name, copy / name, **({"dirs_exist_ok": True} if (ROOT / name).is_dir() else {}))
            given = site_options(roms) if model == "site" else ["--rom", roms[model]] if model in roms else []
            step(f"build {model} from a fresh clone", sys.executable, copy / "build.py", model, *given, cwd=copy)
            if model == "39gii":
                step("build 39gii from a fresh clone with --firmware", sys.executable, copy / "build.py", model,
                     "--firmware", firmware, cwd=copy)
        selected = [model for model in models if model in pack.ROMS]
        if selected and "site" not in models:
            step("build the selected site from a fresh clone", sys.executable, copy / "build.py", "site",
                 "--models", ",".join(selected), *site_options(roms), cwd=copy)
        # A saved calculator opens only in the version that saved it, which is the hash of the program: the same
        # sources must give the same one wherever they are built.
        def version(page):
            return re.search(rb'"build":"([0-9a-f]+)"', page.read_bytes()).group(1)
        for page in sorted((copy / "build").glob("*.html")):
            ours = ROOT / "build" / page.name
            if ours.exists() and version(ours) != version(page):
                print(f"{page.name}: {version(ours).decode()} here, {version(page).decode()} from the fresh clone")
                failed.append(f"{page.name} is the same version from a fresh clone")


def check_39gii(firmware, given):
    built = step("build 39gii without firmware", sys.executable, "build.py", "39gii", "--no-firmware")
    built &= step("build 39gii", sys.executable, "build.py", "39gii", *(["--firmware", firmware] if given else []))
    if not built:
        return
    env = dict(os.environ, FIRMWARE=str(firmware))
    step("ARM processor tests", "cargo", "test", "--offline", "--release", cwd=ROOT / "armcpu")
    step("39gii core tests", "cargo", "test", "--offline", "--release", cwd=ROOT / "hp39gii/core", env=env)
    page_test("39gii page", sys.executable, "hp39gii/tests/page_test.py", "--firmware", firmware,
              "--included", "build/39gii.html", "--speed", "without")
    page_test("39gii speed", sys.executable, "hp39gii/tests/page_test.py", "--firmware", firmware, "--speed", "only", alone=True)
    page_test("39gii keyboard", sys.executable, "hp39gii/tests/keyboard_test.py", "build/39gii-nofw.html", firmware)


def check_30b(rom, rom20, given, given20):
    test("30b and 20b faces share one geometry", sys.executable, "hp30b/tests/geometry_test.py")
    test("every front legend stretches with its key", sys.executable, "hp30b/tests/stretch_test.py")
    built = step("build 30b without the ROM", sys.executable, "build.py", "30b", "--no-rom")
    built &= step("build 30b", sys.executable, "build.py", "30b", *(["--rom", rom] if given else []))
    env = dict(os.environ, FIRMWARE30B=str(rom), FIRMWARE20B=str(rom20))
    step("30b and 20b core tests", "cargo", "test", "--offline", "--release", cwd=ROOT / "hp30b/core", env=env)
    if built:
        page_test("30b page", sys.executable, "hp30b/tests/page_test.py", "--rom", rom, "--included", "build/30b.html")
        page_test("30b layouts", sys.executable, "hp30b/tests/layout_test.py", "--model", "30b", "--rom", rom)
    built = step("build 20b without the ROM", sys.executable, "build.py", "20b", "--no-rom")
    built &= step("build 20b", sys.executable, "build.py", "20b", *(["--rom", rom20] if given20 else []))
    if built:
        page_test("20b page", sys.executable, "hp30b/tests/page_test.py", "--model", "20b", "--rom", rom20,
                  "--included", "build/20b.html")
        page_test("20b layouts", sys.executable, "hp30b/tests/layout_test.py", "--model", "20b", "--rom", rom20)


def check_10bii(rom, given):
    """The HP 10bII+: the processor's tests, the core's, and the page."""
    if not any(name == "every front legend stretches with its key" for name, *_ in tests):
        test("every front legend stretches with its key", sys.executable, "hp30b/tests/stretch_test.py")
    step("cortexm tests", "cargo", "test", "--offline", "--release", cwd=ROOT / "cortexm")
    step("10bII+ core tests", "cargo", "test", "--offline", "--release", cwd=ROOT / "hp10bii/core", env=dict(os.environ, FIRMWARE10B=str(rom)))
    built = step("build 10bII+ without the firmware", sys.executable, "build.py", "10bii", "--no-rom")
    built &= step("build 10bII+", sys.executable, "build.py", "10bii", *(["--rom", rom] if given else []))
    if built:
        page_test("10bII+ page", sys.executable, "hp10bii/tests/page_test.py", "--rom", rom)
        page_test("10bII+ layouts", sys.executable, "hp30b/tests/layout_test.py", "--model", "10bii", "--rom", rom)


def check_35s(rom, work):
    """The HP 35s: the core's tests and the page. The firmware is the one the build fetches, or a file you give (--rom35s)."""
    test("no legend of the 35s face overlaps another", sys.executable, "hp35s/tests/legend_overlap_test.py")
    test("the legends of the 35s face are on their keys", sys.executable, "hp35s/tests/face_legend_test.py")
    test("the 35s face is within its size limit", sys.executable, "hp35s/tests/face_size_test.py")
    test("the 35s firmware fetch reads its files", sys.executable, "hp35s/tests/fetch_test.py")
    if rom:
        image = Path(work) / "35s-given.rom"
        if not step("read the 35s firmware", sys.executable, "hp35s/tools/firmware.py", rom, image):
            return
    else:
        image = fetched("35s", work)
        if not image:
            return
    step("35s core tests", "cargo", "test", "--offline", "--release", cwd=ROOT / "hp35s/core", env=dict(os.environ, CORE35S_ROM=str(image)))
    built = step("build 35s without the firmware", sys.executable, "build.py", "35s", "--no-firmware")
    built &= step("build 35s", sys.executable, "build.py", "35s", "--firmware", image)
    if built:
        step("35s core's size in the page", sys.executable, "hp35s/tests/core_size_test.py")
        page_test("35s page", sys.executable, "hp35s/tests/page_test.py", "--firmware", image)
        page_test("35s layouts", sys.executable, "hp30b/tests/layout_test.py", "--model", "35s", "--rom", image)


def check_33s(rom, work):
    """The HP 33s: the face, the core's tests and the page. The firmware is the one the build fetches, or your copy (--rom33s)."""
    test("the legends of the 33s face", sys.executable, "hp33s/tests/face_legend_test.py")
    test("the 33s face is within its size limit", sys.executable, "hp33s/tests/face_size_test.py")
    built = step("build 33s without the firmware", sys.executable, "build.py", "33s", "--no-firmware")
    rom = rom or fetched("33s", work)
    if not rom:
        return
    image = Path(work) / "33s.rom"
    if not step("read the 33s firmware", sys.executable, "hp35s/tools/firmware.py", rom, image, "33s"):
        return
    step("33s core tests", "cargo", "test", "--offline", "--release", "--features", "hp33s", "--test", "calc33s", "--test", "memory33s",
         "--test", "benchmark33s", cwd=ROOT / "hp35s/core", env=dict(os.environ, CORE33S_ROM=str(image)))
    test("33s timing", "cargo", "test", "--offline", "--release", "--features", "hp33s", "--test", "timing33s",
         cwd=ROOT / "hp35s/core", env=dict(os.environ, CORE33S_ROM=str(image)), alone=True)
    built &= step("build 33s", sys.executable, "build.py", "33s", "--rom33s", image)
    if built:
        step("33s core's size in the page", sys.executable, "hp35s/tests/core_size_test.py", "33s")
        page_test("33s page", sys.executable, "hp33s/tests/page_test.py", "--firmware", image)
        page_test("33s layouts", sys.executable, "hp30b/tests/layout_test.py", "--model", "33s", "--rom", image)


def check_300(models, work):
    program = Path(work) / "eps6800"
    if step("compile ePS6800 tests", "cc", "-std=c11", "-O2", "-Wall", "-Wextra", "-Werror",
            "hp300s/core/eps6800.c", "hp300s/tests/instructions.c", "-o", program):
        step("ePS6800 instruction tests", program)
    archives = {}
    for name in models:
        if step(f"pack {name}", sys.executable, "hp300s/pack.py", "--model", name):
            archives[name] = f"build/hp-{name}-lite.zip"
    for name, path in archives.items():
        other = [arg for m, file in archives.items() if m != name for arg in ("--other", file)]
        test(f"{name} Lite page (both browsers)", sys.executable, "hp300s/tests/page_test.py",
             path, "--model", name, *other)


def check_site(rom33, work, roms, selected=False):
    """The web page with every model: each starts, calculates and keeps that over a reload and a model switch."""
    there = [] if selected else [model for model in ("prime", "39gii", "35s", "33s", "30b", "20b", "10bii")
                               if model == "33s" and rom33 or fetched(model, work)]
    given = ["--rom33s", rom33] if rom33 and not selected else []
    there.extend(roms)
    given += site_options(roms)
    if there and step("build site", sys.executable, "build.py", "site", "--models", ",".join(there), *given):
        if not selected:
            page_test("site page", sys.executable, "site/tests/site_test.py", "--models", ",".join(there))
        series = [name for name in SCIENTIFIC_300 if name in there]
        if series:
            page_test("300s site and exchange with Lite", sys.executable, "hp300s/tests/site_test.py", "--models", ",".join(series))
            test("300s landscape faces", sys.executable, "lite/tests/parts_test.py", "--faces",
                 *(f"build/{name}/faces/{name}-wide.face" for name in series))
        if "17b" in there:
            page_test("17bII+ site and exchange with Lite", sys.executable, "hp17b/tests/site_test.py")
            test("17bII+ landscape face", sys.executable, "lite/tests/parts_test.py", "--faces", "build/17b/faces/17b-wide.face")
        # The landscape faces are only here. (site/tests/served.py is no test: these share it.)
        for model in there:
            if model != "prime":
                page_test(f"{model} layouts on the site", sys.executable, "hp30b/tests/layout_test.py", "--model", model, "--site")
        if len(there) > 1:
            page_test("a new version of the site", sys.executable, "site/tests/update_test.py", "--models", ",".join([model for model in ("33s", "30b", *there) if model in there][:2]))
        page_test("loading the site", sys.executable, "lite/tests/loading_test.py", "--site", "--models", ",".join(there))
        page_test("a key let go as the page is left", sys.executable, "lite/tests/leave_test.py", "--models", ",".join(there))
        page_test("a calculator loaded while it is off", sys.executable, "lite/tests/off_test.py", "--models", ",".join(there))
        page_test("settings of the site", sys.executable, "lite/tests/settings_test.py", "--site", "--models", ",".join(there))
        page_test("Open State asks, on the site", sys.executable, "lite/tests/open_state_test.py", "--site", "--models", ",".join(there))
        page_test("no line on the case, on the site", sys.executable, "lite/tests/lines_test.py", "--site", "--models", ",".join(there))
        dotted = [model for model in there if model in ("35s", "33s", "30b", "20b", *pack.ROMS)]
        if dotted:
            page_test("sizes in landscape", sys.executable, "lite/tests/display_test.py", "--site", "--models", ",".join(dotted))
        if "39gii" in there and "35s" in there:
            page_test("model change with two tabs", sys.executable, "lite/tests/tabs_test.py", "--site")
        if "39gii" in there:
            page_test("39gii in landscape", sys.executable, "hp39gii/tests/page_test.py", "--site")
        if "prime" in there:
            page_test("prime in landscape", sys.executable, "prime/page/test_compact.py", "--site")
            page_test("prime labels in landscape", sys.executable, "prime/page/test_labels.py", "--site")
        return True
    return False


def main():
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("model", nargs="?", choices=MODELS)
    parser.add_argument("--firmware", type=Path)
    parser.add_argument("--rom30b", type=Path, help="the 30b ROM image, for the calculation tests")
    parser.add_argument("--rom20b", type=Path, help="the 20b ROM image, for the calculation tests")
    parser.add_argument("--rom10b", type=Path, help="the 10bII+ firmware image, for the calculation tests")
    parser.add_argument("--rom35s", type=Path, help="the 35s firmware (the image, a memory file or 35s.sml), instead of fetching it")
    parser.add_argument("--rom33s", type=Path, help="the 33s firmware (the image, a memory file or A06.sml), instead of fetching it")
    for name, title in pack.ROMS.items():
        parser.add_argument("--rom" + name, type=Path, help=f"your copy of the {title} firmware, instead of fetching it")
    parser.add_argument("--release", action="store_true", help="also build each model from a fresh clone")
    parser.add_argument("--jobs", type=int, help=f"page tests at a time (default: {JOBS}; no more than there are processors)")
    arguments = parser.parse_args()
    own = {m: path.resolve() for m in pack.ROMS if (path := getattr(arguments, "rom" + m))}
    chosen = arguments.model
    models = list(SCIENTIFIC_300) if chosen in SCIENTIFIC_300 else [chosen] if chosen else list(MODELS)
    firmware = None

    wanted = max(1, arguments.jobs or JOBS)
    jobs = min(wanted, processors())
    if jobs < wanted:
        print(f"{jobs} tests at a time instead of {wanted}: there are no more processors for this run", flush=True)
    started = time.monotonic()

    private()
    every_test_is_known()
    with tempfile.TemporaryDirectory() as work:
        # A site build also writes each Lite page for state exchange.
        built = False
        wanted = pack.ROMS if "site" in models else [m for m in pack.ROMS if m in models]
        roms = {m: path for m in wanted if (path := own.get(m) or fetched(m, work))}
        series = [m for m in SCIENTIFIC_300 if m in models and m in roms]
        if "site" in models or roms:
            built = check_site(arguments.rom33s and arguments.rom33s.resolve(), work, roms, selected="site" not in models)
            if series and built:
                check_300(series, work)
            if "17b" in models and "17b" in roms and built:
                step("17bII+ core tests", "cargo", "test", "--manifest-path", "hp17b/core/Cargo.toml", "--offline", "--release", "--locked")
                test("17bII+ Lite page (both browsers)", sys.executable, "hp17b/tests/page_test.py", "build/17biiplus.html")
                test("17bII+ curved sides", sys.executable, "hp17b/tests/face_test.py", "build/17b/faces")
                test("17bII+ landscape sides are even curves", sys.executable, "lite/tests/edges_test.py", "--faces", "build/17b/faces/17b-wide.face")
            if arguments.release and roms and built:
                edges = [sys.executable, "lite/tests/lcd_test.py", "--models", ",".join(roms)]
                page_test("LCD edge columns on the site", *edges, "--site")
                page_test("LCD edge columns in Lite", *edges)
        if "prime" in models and fetched("prime", work) and step("build prime", sys.executable, "build.py", "prime"):
            step("prime core tests", "cargo", "test", "--offline", "--release", cwd=ROOT / "prime")
            step("prime test_fresh", sys.executable, "prime/page/test_fresh.py")   # it builds, so not beside the others
            for name in PRIME_TESTS:
                if name == "test_paste":   # its time limits get a turn of their own: beside other tests they fail for no fault of the page
                    page_test("prime test_paste", sys.executable, "prime/page/test_paste.py", "--untimed")
                    page_test("prime test_paste, time limits", sys.executable, "prime/page/test_paste.py", "--timed", alone=True)
                    continue
                page_test(f"prime {name}", sys.executable, f"prime/page/{name}.py",
                          browsers=("chromium",) if name == "test_files" else BROWSERS, alone=name in ALONE)
            if step("build what the Prime's Node checks load", "bash", "prime/tools/build-web.sh"):
                for name in PRIME_NODE_TESTS:
                    test(f"prime {name}", node(), name, cwd=ROOT / "prime", alone=name in ALONE)
        if "30b" in models:
            rom = arguments.rom30b.resolve() if arguments.rom30b else fetched("30b", work)
            rom20 = arguments.rom20b.resolve() if arguments.rom20b else fetched("20b", work)
            if rom and rom20:
                check_30b(rom, rom20, bool(arguments.rom30b), bool(arguments.rom20b))
            else:
                missing.append("the 30b and 20b, which are tested together")
        if "10bii" in models:
            rom10 = arguments.rom10b.resolve() if arguments.rom10b else fetched("10bii", work)
            if rom10:
                check_10bii(rom10, bool(arguments.rom10b))
        if "35s" in models:
            check_35s(arguments.rom35s and arguments.rom35s.resolve(), work)
        if "33s" in models:
            check_33s(arguments.rom33s and arguments.rom33s.resolve(), work)
        if "39gii" in models:
            firmware = arguments.firmware.resolve() if arguments.firmware else fetched("39gii", work)
            if firmware:
                check_39gii(firmware, arguments.firmware)
        # The models whose page is there: not those that a missing firmware left out.
        given = {"39gii": arguments.firmware, "10bii": arguments.rom10b, "35s": arguments.rom35s, "33s": arguments.rom33s}
        pages = [model for model in models if model in ("prime", "39gii", "10bii", "35s", "33s") and (given.get(model) or files.get(model))]
        if "30b" in models and rom and rom20:
            pages += ["30b", "20b"]
        if built:
            pages.extend(m for m in roms if m in models)
        if pages:
            page_test("screen, sizes and copying", sys.executable, "lite/tests/display_test.py", "--models", ",".join(pages))
            page_test("loading the pages", sys.executable, "lite/tests/loading_test.py", "--models", ",".join(pages))
            page_test("settings of the pages", sys.executable, "lite/tests/settings_test.py", "--models", ",".join(pages))
            page_test("Open State asks", sys.executable, "lite/tests/open_state_test.py", "--models", ",".join(pages))
            page_test("no line on the case", sys.executable, "lite/tests/lines_test.py", "--models", ",".join(pages))
            page_test("two tabs over plain http", sys.executable, "lite/tests/tabs_test.py", "--models", ",".join(pages))
            if arguments.release:   # a compiler of another version makes another core of the same source
                step("core versions tested with saved calculators", sys.executable, "lite/tests/marks_test.py", "--models", ",".join(pages))
            if "30b" in pages:
                page_test("a saved calculator outlasts loading again", sys.executable, "lite/tests/reload_test.py")
        if any(model != "site" for model in models):
            test("the ZIP with every page", sys.executable, "lite/tests/pack_test.py")
            test("no sign on a face shows the pieces it is made of", sys.executable, "lite/tests/seams_test.py")
            test("the landscape faces' long edges are even curves", sys.executable, "lite/tests/edges_test.py")
            test("the two parts of a landscape face are equally high", sys.executable, "lite/tests/parts_test.py")
        run_tests(jobs)
        if arguments.release:
            lost = [model for model, path in files.items() if not path]
            if "site" in models and lost:
                missing.append("the web page from a fresh clone")
            fresh_clone([model for model in models if model not in lost and not (model == "site" and lost) and not (model == "30b" and "20b" in lost)],
                        firmware, {m: path for m, path in own.items() if m in roms})

    print("\nStep times (s):")
    for name, seconds in times:
        print(f"{seconds:8.1f}  {name}")
    print(f"{sum(seconds for _, seconds in times):8.1f}  total of the steps")
    whole = time.monotonic() - started
    try:   # how busy the processors were says whether --jobs can be higher
        import resource
        used = resource.getrusage(resource.RUSAGE_CHILDREN)
        busy = f"; {(used.ru_utime + used.ru_stime) / whole:.1f} processors busy on average"
    except ImportError:   # Windows
        busy = ""
    print(f"{whole:8.1f}  from start to end, page tests {jobs} at a time{busy}")
    print()
    left_out_on_purpose(models)
    if failed:
        print(f"FAILED: {', '.join(failed)}")
    if missing:
        print(f"NOT COMPLETE: {'; '.join(dict.fromkeys(missing))}")
    if not failed and not missing:
        print("All checks passed.")
    sys.exit(1 if failed else NOT_TESTED if missing else 0)


if __name__ == "__main__":
    main()
