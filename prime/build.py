#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-2.0-or-later
"""Build build/prime.html: the whole HP Prime in one file.

    python3 build.py prime

Needs cargo with the wasm32-unknown-unknown target, Emscripten (emcc on PATH, or
EMSDK pointing at an SDK) and HP's files (tools/fetch-hp-files.py). Nothing is
downloaded.
"""
import hashlib
import subprocess
import sys
from pathlib import Path

PRIME = Path(__file__).resolve().parent
sys.path.insert(0, str(PRIME.parent / "lite"))
import build as lite  # noqa: E402

FACES = PRIME / "faces"
WORK = lite.OUT / "prime"


CREDITS = """<p>This calculator is free software: the GNU General Public License, version 2 or (at your
option) any later version; the text is below.<br>Copyright (C) 2026 The armulator authors</p>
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


# The program inside the pages published before a saved calculator kept its own: the page's build, the file in cores/ and
# its SHA-256. With it a calculator from there is switched off, which writes all it holds to its drive.
EARLIER = (
    ("55d9fe2a567d5e78a67b88d7", "build-10.wasm", "8bf6da13736bfa91f82bb07b2aac35dcc4d59609b4e04b35eed81b84ae8e0001"),
    ("7f780dc0ee088836def8409a", "build-11.wasm", "ee48a7a790ea7bc16e4c136e35fa87ea96480ffd77009387206bf1de9467a5db"),
)


def earlier_cores():
    cores = {}
    for build, name, digest in EARLIER:
        data = (PRIME / "cores" / name).read_bytes()
        if hashlib.sha256(data).hexdigest() != digest:
            sys.exit(f"prime/cores/{name} is not the program that was published")
        cores[f"cores/{build}.wasm"] = data
    return cores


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


def main():
    # HP's files are not in the repository; stop with a clear message when they are missing.
    if subprocess.run([sys.executable, str(PRIME / "tools/fetch-hp-files.py"), "--check"]).returncode:
        sys.exit(1)
    WORK.mkdir(parents=True, exist_ok=True)
    compiler = lite.emcc()
    manifest, target = PRIME / "Cargo.toml", PRIME / "target/page"
    sysroot = lite.cargo(manifest, target, "build", "--target", "wasm32-unknown-unknown", "-p", "prime-wasm")
    lite.run("cargo", "run", "--offline", "--release", "-q", "-p", "prime-cli", "--",
             "--pack-disk", "workspace", WORK / "disk.bin", cwd=PRIME)
    lite.compile_face(compiler, WORK)

    core = (target / "wasm32-unknown-unknown/release/prime_wasm.wasm").read_bytes()
    firmware = (PRIME / "firmware/armfir.elf").read_bytes()
    disk = (WORK / "disk.bin").read_bytes()
    if not has_c_drive(disk):
        sys.exit("The packed disk has no C: drive; the calculator could not store any file")

    read = lite.read
    mit = PRIME / "third_party/wasmprime/LICENSE.txt"
    notices = [
        ("This calculator (GNU General Public License, version 2 or later)", read(lite.ROOT / "LICENSE")),
        ("WasmPrime (MIT)", read(mit)),
        ("Muteki SDK service names (MIT)", read(PRIME / "third_party/muteki/LICENSE.txt")),
        ("libhpcalcs of the hplp project (GPL-2.0-or-later)",
         read(PRIME / "third_party/libhpcalcs/README.md") + "\n----------\n\n" +
         read(PRIME / "third_party/libhpcalcs/COPYING")),
    ] + lite.toolchain_notices(compiler, sysroot, FACES, mit)

    web, page = PRIME / "web", PRIME / "page"
    scripts = ["const decodeInstruction = () => '';  // the bring-up page's disassembler"]
    scripts += [lite.classic(web / name) for name in ("machine.js", "calculator-runtime.js", "link.js", "files.js")]
    scripts += [read(page / name) for name in ("keys.js", "paste.js", "transfer.js", "model.js")]

    lite.assemble(
        name="prime", title="HP Prime", namespace="prime-lite", parts=lite.fragments(page / "model.html"),
        scripts=scripts, faces=FACES, files={"core.wasm": core, "firmware.elf": firmware, "disk.bin": disk, **earlier_cores()},
        credits=CREDITS, notices=notices,
        # A saved machine only fits the program and files that made it.
        build=hashlib.sha256(core + firmware + disk).hexdigest()[:24],
        # HP's own files are shipped as they are; everything else must be clean.
        unchecked=("firmware.elf", "disk.bin"))


if __name__ == "__main__":
    main()
