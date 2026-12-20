#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-2.0-or-later
"""Build build/prime.html: the whole calculator in one file.

    python3 page/build.py

Needs cargo with the wasm32-unknown-unknown target and Emscripten (emcc on PATH,
or EMSDK pointing at an SDK). Nothing is downloaded.
"""
import base64
import getpass
import gzip
import hashlib
import html
import json
import os
import re
import shutil
import subprocess
import sys
from pathlib import Path

PAGE = Path(__file__).resolve().parent
ROOT = PAGE.parent
BUILD = ROOT / "build"
FACES = ROOT / "faces"



def private_text():
    """What nothing that ships may contain: paths on a machine, and whatever names
    the person building: their login, their email and its domain, and the account
    this checkout comes from. Worked out here so that the list itself stays private."""
    def git(*arguments):
        return subprocess.run(["git", "-C", str(ROOT), *arguments], capture_output=True, text=True).stdout.strip()

    email = git("config", "user.email")
    owner = re.search(r"github\.com[:/]([^/]+)/", git("remote", "get-url", "origin"))
    words = [getpass.getuser(), email, email.rpartition("@")[2].split(".")[0], owner[1] if owner else ""]
    words = {word for word in words if len(word) >= 4 and word not in ("root", "user", "noreply", "users", "gmail")}
    paths = [r"/home/", r"/Users/", r"/tmp/", r"[A-Za-z]:\\Users\\"]
    return re.compile("|".join(paths + [re.escape(word) for word in sorted(words)]).encode(), re.I)


CREDITS = """<p>This calculator is free software: the GNU General Public License, version 2 or (at your
option) any later version; the text is below.<br>Copyright (C) 2026 The prime-web authors</p>
<p><strong>Not covered by that license:</strong> the firmware, the files on the calculator&rsquo;s
disks and the HP name and logo are HP&rsquo;s and remain HP&rsquo;s. HP does not make or endorse
this page.</p>
<p>The emulator started from <a href="https://github.com/BeatSkip/WasmPrime">WasmPrime</a> by
<a href="https://github.com/BeatSkip">BeatSkip</a> and contributors, who declare it MIT OR
Apache-2.0; what was taken from it is used under the MIT terms (copyright The WasmPrime authors, BeatSkip and
contributors), whose text and copyright lines are below.
This page extends it; the system services the firmware calls are reimplemented in Rust.</p>
<p>Loading and saving files talks to the calculator the way libhpcalcs, the connectivity library of the
hplp project, does: copyright (C) 2013 Lionel Debroux, with code patterns by
Romain Li&eacute;vin, Benjamin Moody and the other libti* authors, GPL-2.0-or-later. Its readme and license are below.</p>
<p>The faceplate lettering is set in Jost, under the SIL Open Font License 1.1. Other third-party
parts, with their texts below: the Muteki SDK (names of the system services), stb_truetype, the Rust standard library, the Emscripten runtime,
the musl C library and compiler-rt.</p>"""

# The crates the wasm32 standard library links.
STD_CRATES = ("compiler_builtins", "dlmalloc", "hashbrown", "rustc-demangle", "cfg-if")


def run(*command, **options):
    print("+", " ".join(str(part) for part in command), flush=True)
    subprocess.run([str(part) for part in command], check=True, **options)


def emcc():
    found = shutil.which("emcc")
    if not found and os.environ.get("EMSDK"):
        found = str(Path(os.environ["EMSDK"]) / "upstream" / "emscripten" / "emcc")
    if not found or not Path(found).is_file():
        sys.exit("emcc not found: put it on PATH or set EMSDK")
    return Path(found).resolve()


def compile_engines(compiler):
    sysroot = subprocess.run(["rustc", "--print", "sysroot"], capture_output=True, text=True,
                             check=True).stdout.strip()
    cargo_home = os.environ.get("CARGO_HOME", str(Path.home() / ".cargo"))
    # Panic messages carry source paths.
    flags = [f"--remap-path-prefix={old}={new}" for old, new in
             ((ROOT, "."), (cargo_home, "cargo"), (sysroot, "rust"))]
    env = dict(os.environ, CARGO_ENCODED_RUSTFLAGS="\x1f".join(flags),
               CARGO_TARGET_DIR=str(ROOT / "target" / "page"))
    jobs = os.environ.get("HPSLOT_J", "2")
    run("cargo", "build", "--offline", "--release", "-j", jobs,
        "--target", "wasm32-unknown-unknown", "-p", "prime-wasm", cwd=ROOT, env=env)
    core = ROOT / "target/page/wasm32-unknown-unknown/release/prime_wasm.wasm"
    run("cargo", "run", "--offline", "--release", "-j", jobs, "-q", "-p", "prime-cli", "--",
        "--pack-disk", "workspace", BUILD / "disk.bin", cwd=ROOT)
    run(compiler, "-Oz", "-DNP_FACE_EMBED", "-DNDEBUG", "-ffp-contract=off", "-Ipage/face",
        "page/face/bridge.c", "page/face/face.c", "page/face/face_raster.c",
        "-o", BUILD / "face.js", "--no-entry", "-sMODULARIZE=1", "-sEXPORT_NAME=FaceEngine",
        "-sENVIRONMENT=web", "-sFORCE_FILESYSTEM=1", "-sINCOMING_MODULE_JS_API=wasmBinary", "-sALLOW_MEMORY_GROWTH=1",
        "-sEXPORTED_RUNTIME_METHODS=FS,ccall,UTF8ToString,HEAPU8,HEAP32", "-lm", cwd=ROOT)
    return core, Path(sysroot)


def read_license():
    """The MIT text alone, without the copyright lines."""
    text = (ROOT / "third_party/wasmprime/LICENSE.txt").read_text(encoding="utf-8")
    return text[text.index("Permission is hereby granted"):]


def std_notice(sysroot):
    """The Rust standard library's copyright lines, from the toolchain's own list."""
    source = (sysroot / "share/doc/rust/COPYRIGHT-library.html").read_text(encoding="utf-8")
    parts = ["Rust standard library: MIT OR Apache-2.0.\n"
             "Copyright (c) The Rust Project Developers (see https://thanks.rust-lang.org)\n\n" +
             read_license()]
    for section in source.split("<h3>")[1:]:
        heading = html.unescape(re.sub(r"<[^>]+>", "", section.split("</h3>")[0]))
        name = heading.split()[-1].rsplit("-", 1)[0]
        if name not in STD_CRATES:
            continue
        text = html.unescape(re.sub(r"<[^>]+>", "", section))
        parts.append(re.sub(r"\n\s*\n+", "\n\n", text).strip())
    if len(parts) < 3:
        sys.exit("The Rust copyright file no longer lists the standard library's crates")
    return "\n\n----------\n\n".join(parts) + "\n"


def stb_notice():
    header = (PAGE / "third_party/stb/stb_truetype.h").read_text(encoding="utf-8", errors="strict")
    return header[header.index("This software is available under 2 licenses"):].rsplit("*/", 1)[0]


def notices(compiler, sysroot):
    sdk = compiler.parent
    read = lambda path: path.read_text(encoding="utf-8")
    return [
        ("This calculator (GNU General Public License, version 2 or later)", read(ROOT / "LICENSE")),
        ("WasmPrime (MIT)", read(ROOT / "third_party/wasmprime/LICENSE.txt")),
        ("Jost fonts (SIL Open Font License 1.1)", read(FACES / "FONTS.md") + "\n" + read(FACES / "OFL.txt")),
        ("stb_truetype", stb_notice()),
        ("Muteki SDK service names (MIT)", read(ROOT / "third_party/muteki/LICENSE.txt")),
        ("libhpcalcs of the hplp project (GPL-2.0-or-later)",
         read(ROOT / "third_party/libhpcalcs/README.md") + "\n----------\n\n" + read(ROOT / "third_party/libhpcalcs/COPYING")),
        ("Rust standard library", std_notice(sysroot)),
        ("Emscripten runtime", read(sdk / "LICENSE")),
        ("musl C library", read(sdk / "system/lib/libc/musl/COPYRIGHT")),
        ("compiler-rt", read(sdk / "system/lib/compiler-rt/LICENSE.TXT")),
    ]


def has_c_drive(archive):
    """Whether a disk archive (Vfs::to_archive) holds the C: drive, where the calculator stores files."""
    at = 8  # the magic
    while at < len(archive):
        kind, length = archive[at], int.from_bytes(archive[at + 1:at + 5], "little")
        path = archive[at + 5:at + 5 + length]
        at += 5 + length
        at += 4 + int.from_bytes(archive[at:at + 4], "little")
        if kind == 0 and path.upper() == b"C":
            return True
    return False


def classic(path):
    """A module of the emulator's page as a plain script."""
    source = path.read_text(encoding="utf-8")
    source = re.sub(r"(?m)^import [^\n]*\n", "", source)
    return re.sub(r"(?m)^export (?=(async |const |let |function |class ))", "", source)


def main():
    # HP's files are not in the repository; stop with a clear message when they are missing.
    if subprocess.run([sys.executable, str(ROOT / "tools/fetch-hp-files.py"), "--check"]).returncode:
        sys.exit(1)
    BUILD.mkdir(exist_ok=True)
    compiler = emcc()
    core, sysroot = compile_engines(compiler)

    files, sizes, contents = {}, {}, {}

    def add(path, data):
        packed = gzip.compress(data, compresslevel=9, mtime=0)
        files[path] = base64.b64encode(packed).decode("ascii")
        sizes[path] = (len(data), len(packed), len(files[path]))
        contents[path] = data

    firmware = (ROOT / "firmware/armfir.elf").read_bytes()
    disk = (BUILD / "disk.bin").read_bytes()
    if not has_c_drive(disk):
        sys.exit("The packed disk has no C: drive; the calculator could not store any file")
    core_bytes = core.read_bytes()
    add("core.wasm", core_bytes)
    add("firmware.elf", firmware)
    add("disk.bin", disk)
    add("face.wasm", (BUILD / "face.wasm").read_bytes())
    for path in sorted(FACES.glob("*.face")) + sorted(FACES.glob("*.ttf")):
        add(f"faces/{path.name}", path.read_bytes())
    # Emscripten's in-memory home folder reads like a path on someone's machine.
    add("scripts/engine.js", (BUILD / "face.js").read_bytes().replace(b"/home/web_user", b"/web_user"))
    add("scripts/page.js", "\n".join(
        ["const decodeInstruction = () => '';  // the bring-up page's disassembler"] +
        [classic(ROOT / "web" / name) for name in ("machine.js", "calculator-runtime.js", "link.js", "files.js")] +
        [(PAGE / name).read_text(encoding="utf-8") for name in ("keys.js", "paste.js", "transfer.js")]).encode())
    add("scripts/app.js", (PAGE / "page.js").read_bytes())

    sections = []
    for index, (title, text) in enumerate(notices(compiler, sysroot)):
        name = f"{index}.txt"
        add(f"notices/{name}", text.encode())
        sections.append(f'<details data-notice data-stored="{name}"><summary>{html.escape(title)}</summary></details>')

    # A saved machine only fits the program and files that made it.
    build = hashlib.sha256(core_bytes + firmware + disk).hexdigest()[:24]
    fields = {
        "CREDITS": CREDITS,
        "NOTICES": "<h3>Licenses</h3>\n" + "\n".join(sections),
        "NOTICEVIEWER": (PAGE / "notices.js").read_text(encoding="utf-8"),
        "PAYLOAD": json.dumps({"build": build, "files": files}, separators=(",", ":")),
        "BOOT": (PAGE / "boot.js").read_text(encoding="utf-8"),
    }
    page = re.sub(r"@([A-Z]+)@", lambda match: fields[match[1]],
                  (PAGE / "page.html").read_text(encoding="utf-8")).encode()

    # HP's own files are shipped as they are; everything else must be clean.
    private = private_text()
    for name, data in [("the page", re.sub(rb'"files":\{.*?\}\}', b"", page, flags=re.S))] + [
            (path, data) for path, data in contents.items() if path not in ("firmware.elf", "disk.bin")]:
        found = private.search(data)
        if found:
            sys.exit(f"Private text in {name}: {data[max(0, found.start() - 40):found.end() + 40]!r}")

    (BUILD / "prime.html").write_bytes(page)
    print(f"\n{'part':28}{'bytes':>12}{'gzip':>12}{'in page':>12}")
    for path, (raw, packed, encoded) in sizes.items():
        print(f"{path:28}{raw:12,}{packed:12,}{encoded:12,}")
    print(f"build/prime.html: {len(page):,} bytes, build {build}")


if __name__ == "__main__":
    main()
