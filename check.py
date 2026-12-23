#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-2.0-or-later
"""Check the pages before they are passed on.

    python3 check.py [prime|39gii|30b|10bii|35s|33s|site] [--firmware firmware.sb] [--rom30b HP30B.bin] [--rom20b ROM.bin] [--rom10b 10b.bin] [--rom35s 35s.sml] [--rom33s A06.sml] [--release] [--jobs N]

Builds, runs the cores' tests and the pages' tests, and looks through the
sources for names and paths of the person building; it prints how long each
step took and the total. The builds and the cores' tests run one after
another; the pages' tests, which only read what was built, then run --jobs at
a time (default: half the processors, since a page test keeps a browser and a
calculator busy), each once per browser. The 39gII uses HP's firmware as the build fetches it,
or --firmware. "site" builds the web page with every model and drives it in
Chromium and Firefox. --release also builds each model again from a fresh clone (git
keeps no empty folder and nothing ignored: what is committed must be what that
build needs): run it before a release, not after every change.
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
sys.path.insert(0, str(ROOT / "hp39gii/tools"))
import fetch_firmware  # noqa: E402

# The longest first: side by side, the whole run is then no longer than it has to be.
PRIME_TESTS = ("test_paste", "test_brackets", "test_held", "test", "test_touch", "test_files", "test_dpad", "test_drop", "test_compact",
               "test_wheel", "test_labels", "test_places")
BROWSERS = ("chromium", "firefox")
HP_FILES = ("prime/firmware/armfir.elf", "prime/workspace/A")
failed = []
times = []   # (step, seconds)
tests = []   # (step, command, folder, environment): they wait for run_tests()


def step(name, *command, cwd=ROOT, env=None):
    print(f"\n=== {name}", flush=True)
    start = time.monotonic()
    result = subprocess.run([str(part) for part in command], cwd=cwd, env=env)
    times.append((name, time.monotonic() - start))
    print(f"--- {name}: {times[-1][1]:.1f} s", flush=True)
    if result.returncode:
        failed.append(name)
    return not result.returncode


def test(name, *command, cwd=ROOT, env=None):
    """A step that builds nothing and changes nothing the other tests read: it runs later, beside them."""
    tests.append((name, command, cwd, env))


def page_test(name, *command, browsers=BROWSERS):
    for browser in browsers:
        test(f"{name} ({browser})", *command, browser)


def run_tests(jobs):
    """Run the waiting tests, `jobs` at a time; each one's output is printed whole when it ends."""
    printing = threading.Lock()

    def run(item):
        name, command, cwd, env = item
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
            if returncode:
                failed.append(name)

    print(f"\n{len(tests)} tests, {jobs} at a time", flush=True)
    with concurrent.futures.ThreadPoolExecutor(jobs) as pool:
        list(pool.map(run, tests))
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


def fresh_clone(models, firmware):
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
            step(f"build {model} from a fresh clone", sys.executable, copy / "build.py", model, *(["--no-firmware"] if model == "33s" else []), cwd=copy)
            if model == "39gii":
                step("build 39gii from a fresh clone with --firmware", sys.executable, copy / "build.py", model,
                     "--firmware", firmware, cwd=copy)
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
              "--included", "build/39gii.html")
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


def check_35s(rom, work):
    """The HP 35s: the core's tests and the page. The firmware is the one the build fetches, or a file you give (--rom35s)."""
    test("no legend of the 35s face overlaps another", sys.executable, "hp35s/tests/legend_overlap_test.py")
    test("the legends of the 35s face are on their keys", sys.executable, "hp35s/tests/face_legend_test.py")
    test("the 35s face is within its size limit", sys.executable, "hp35s/tests/face_size_test.py")
    test("the 35s firmware fetch reads its files", sys.executable, "hp35s/tests/fetch_test.py")
    image = Path(work) / "35s.rom"
    if rom:
        if not step("read the 35s firmware", sys.executable, "hp35s/tools/firmware.py", rom, image):
            return
    elif not step("get HP's 35s firmware", sys.executable, "hp35s/tools/fetch_firmware.py", image):
        return
    step("35s core tests", "cargo", "test", "--offline", "--release", cwd=ROOT / "hp35s/core", env=dict(os.environ, CORE35S_ROM=str(image)))
    built = step("build 35s without the firmware", sys.executable, "build.py", "35s", "--no-firmware")
    built &= step("build 35s", sys.executable, "build.py", "35s", "--firmware", image)
    if built:
        step("35s core's size in the page", sys.executable, "hp35s/tests/core_size_test.py")
        page_test("35s page", sys.executable, "hp35s/tests/page_test.py", "--firmware", image)
        page_test("35s layouts", sys.executable, "hp30b/tests/layout_test.py", "--model", "35s", "--rom", image)


def check_33s(rom, work):
    """The HP 33s: the face, the core's tests and the page. The firmware is a file you give (--rom33s)."""
    test("the legends of the 33s face", sys.executable, "hp33s/tests/face_legend_test.py")
    test("the 33s face is within its size limit", sys.executable, "hp33s/tests/face_size_test.py")
    built = step("build 33s without the firmware", sys.executable, "build.py", "33s", "--no-firmware")
    if not rom:
        step("the 33s's firmware is given (--rom33s FILE)", sys.executable, "-c", "raise SystemExit(1)")
        return
    image = Path(work) / "33s.rom"
    if not step("read the 33s firmware", sys.executable, "hp35s/tools/firmware.py", rom, image, "33s"):
        return
    step("33s core tests", "cargo", "test", "--offline", "--release", "--features", "hp33s", "--test", "calc33s", "--test", "memory33s",
         cwd=ROOT / "hp35s/core", env=dict(os.environ, CORE33S_ROM=str(image)))
    built &= step("build 33s", sys.executable, "build.py", "33s", "--rom33s", image)
    if built:
        step("33s core's size in the page", sys.executable, "hp35s/tests/core_size_test.py", "33s")
        page_test("33s page", sys.executable, "hp33s/tests/page_test.py", "--firmware", image)
        page_test("33s layouts", sys.executable, "hp30b/tests/layout_test.py", "--model", "33s", "--rom", image)


def check_site(rom33):
    """The web page with every model: each starts, calculates and keeps that over a reload and a model switch."""
    ready = step("get HP's Prime files", sys.executable, "prime/tools/fetch-hp-files.py")
    if ready and step("build site", sys.executable, "build.py", "site", *(["--rom33s", rom33] if rom33 else [])):
        # Named, so that one whose firmware did not get into the build is a failure. Without the 33s's firmware
        # its page only asks for the file: it is not tried.
        page_test("site page", sys.executable, "site/tests/site_test.py",
                  "--models", "prime,39gii,35s,33s,30b,20b,10bii" if rom33 else "prime,39gii,35s,30b,20b,10bii")


def main():
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("model", nargs="?", choices=("prime", "39gii", "30b", "10bii", "35s", "33s", "site"))
    parser.add_argument("--firmware", type=Path)
    parser.add_argument("--rom30b", type=Path, help="the 30b ROM image, for the calculation tests")
    parser.add_argument("--rom20b", type=Path, help="the 20b ROM image, for the calculation tests")
    parser.add_argument("--rom10b", type=Path, help="the 10bII+ firmware image, for the calculation tests")
    parser.add_argument("--rom35s", type=Path, help="the 35s firmware (the image, a memory file or 35s.sml), instead of fetching it")
    parser.add_argument("--rom33s", type=Path, help="the 33s firmware (the image, a memory file or A06.sml)")
    parser.add_argument("--release", action="store_true", help="also build each model from a fresh clone")
    parser.add_argument("--jobs", type=int, help="page tests at a time (default: half the processors)")
    arguments = parser.parse_args()
    models = [arguments.model] if arguments.model else ["prime", "39gii", "30b"]
    firmware = arguments.firmware and arguments.firmware.resolve()

    # HPSLOT_J: this run's share of the processors, where a job slot gives it fewer than the computer has.
    processors = int(os.environ.get("HPSLOT_J") or os.cpu_count() or 2)
    jobs = arguments.jobs or max(1, processors // 2)
    started = time.monotonic()

    private()
    if "prime" in models and step("build prime", sys.executable, "build.py", "prime"):
        step("prime core tests", "cargo", "test", "--offline", "--release", cwd=ROOT / "prime")
        step("prime test_fresh", sys.executable, "prime/page/test_fresh.py")   # it builds, so not beside the others
        for name in PRIME_TESTS:
            page_test(f"prime {name}", sys.executable, f"prime/page/{name}.py",
                      browsers=("chromium",) if name == "test_files" else BROWSERS)
    with tempfile.TemporaryDirectory() as work:
        if "30b" in models:
            rom = arguments.rom30b and arguments.rom30b.resolve()
            if not rom:
                rom = Path(work) / "HP30B.bin"
                step("get HP's 30b ROM", sys.executable, "hp30b/tools/fetch_rom.py", "30b", rom)
            rom20 = arguments.rom20b and arguments.rom20b.resolve()
            if not rom20:
                rom20 = Path(work) / "HP20B.bin"
                step("get HP's 20b ROM", sys.executable, "hp30b/tools/fetch_rom.py", "20b", rom20)
            check_30b(rom, rom20, bool(arguments.rom30b), bool(arguments.rom20b))
        if "10bii" in models:
            rom10 = arguments.rom10b and arguments.rom10b.resolve()
            if not rom10:
                rom10 = Path(work) / "10b.bin"
                step("get the 10bII+ firmware", sys.executable, "hp30b/tools/fetch_rom.py", "10b", rom10)
            check_10bii(rom10, bool(arguments.rom10b))
        if "35s" in models:
            check_35s(arguments.rom35s and arguments.rom35s.resolve(), work)
        if "33s" in models:
            check_33s(arguments.rom33s and arguments.rom33s.resolve(), work)
        if "39gii" in models:
            if not firmware:
                firmware = Path(work) / "firmware.sb"
                step("get HP's 39gII firmware", sys.executable, "hp39gii/tools/fetch_firmware.py", firmware)
            check_39gii(firmware, arguments.firmware)
        pages = [model for model in ("prime", "39gii", "30b", "10bii", "35s", "33s") if model in models and (model != "33s" or arguments.rom33s)]
        if "30b" in models:
            pages.append("20b")
        if pages:
            page_test("screen, sizes and copying", sys.executable, "lite/tests/display_test.py", "--models", ",".join(pages))
            test("the ZIP with every page", sys.executable, "lite/tests/pack_test.py")
        run_tests(jobs)
        if "site" in models:   # its build writes the models' pages again, so only after their tests have read them
            check_site(arguments.rom33s and arguments.rom33s.resolve())
            run_tests(jobs)
        if arguments.release:
            fresh_clone(models, firmware)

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
    print(f"\nFAILED: {', '.join(failed)}" if failed else "\nAll checks passed.")
    sys.exit(1 if failed else 0)


if __name__ == "__main__":
    main()
