# SPDX-License-Identifier: GPL-2.0-or-later
"""What every model's build shares: the face renderer and putting the page into one file.

A model's build.py compiles its core and calls assemble(); see build.py at the top.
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

LITE = Path(__file__).resolve().parent
ROOT = LITE.parent
OUT = ROOT / "build"
BUILD_ID = "20261227"  # Also shown in the website's About box.

# The crates the wasm32 standard library links.
STD_CRATES = ("compiler_builtins", "dlmalloc", "hashbrown", "rustc-demangle", "cfg-if")


def run(*command, **options):
    print("+", " ".join(str(part) for part in command), flush=True)
    subprocess.run([str(part) for part in command], check=True, **options)


def read(path):
    return Path(path).read_text(encoding="utf-8")


def emcc():
    found = shutil.which("emcc")
    if not found and os.environ.get("EMSDK"):
        found = str(Path(os.environ["EMSDK"]) / "upstream" / "emscripten" / "emcc")
    if not found or not Path(found).is_file():
        sys.exit("emcc not found: put it on PATH or set EMSDK")
    return Path(found).resolve()


def cargo(manifest, target, *arguments):
    """cargo with paths kept out of the binaries: panic messages carry source paths."""
    sysroot = subprocess.run(["rustc", "--print", "sysroot"], capture_output=True, text=True,
                             check=True).stdout.strip()
    cargo_home = os.environ.get("CARGO_HOME", str(Path.home() / ".cargo"))
    flags = [f"--remap-path-prefix={old}={new}" for old, new in
             ((ROOT, "."), (manifest.parent, "."), (cargo_home, "cargo"), (sysroot, "rust"))]
    env = dict(os.environ, CARGO_ENCODED_RUSTFLAGS="\x1f".join(flags), CARGO_TARGET_DIR=str(target))
    jobs = os.environ.get("HPSLOT_J", "2")
    run("cargo", *arguments, "--offline", "--release", "-j", jobs, "--manifest-path", manifest, env=env)
    return Path(sysroot)


def compile_face(compiler, out):
    """The faceplate renderer: out/face.js and out/face.wasm."""
    source = LITE / "face"
    run(compiler, "-Oz", "-DNP_FACE_EMBED", "-DNDEBUG", "-ffp-contract=off", f"-Ilite/face",
        "lite/face/bridge.c", "lite/face/face.c", "lite/face/face_raster.c",
        "-o", out / "face.js", "--no-entry", "-sMODULARIZE=1", "-sEXPORT_NAME=FaceEngine",
        "-sENVIRONMENT=web", "-sFORCE_FILESYSTEM=1", "-sINCOMING_MODULE_JS_API=wasmBinary", "-sALLOW_MEMORY_GROWTH=1",
        "-sEXPORTED_RUNTIME_METHODS=FS,ccall,UTF8ToString,HEAPU8,HEAP32", "-lm", cwd=source.parent.parent)


def classic(path):
    """A module of an emulator's page as a plain script."""
    source = read(path)
    source = re.sub(r"(?m)^import [^\n]*\n", "", source)
    return re.sub(r"(?m)^export (?=(async |const |let |function |class ))", "", source)


def std_notice(sysroot, mit):
    """The Rust standard library's copyright lines, from the toolchain's own list."""
    source = read(sysroot / "share/doc/rust/COPYRIGHT-library.html")
    text = read(mit)
    parts = ["Rust standard library: MIT OR Apache-2.0.\n"
             "Copyright (c) The Rust Project Developers (see https://thanks.rust-lang.org)\n\n" +
             text[text.index("Permission is hereby granted"):]]
    for section in source.split("<h3>")[1:]:
        heading = html.unescape(re.sub(r"<[^>]+>", "", section.split("</h3>")[0]))
        name = heading.split()[-1].rsplit("-", 1)[0]
        if name not in STD_CRATES:
            continue
        body = html.unescape(re.sub(r"<[^>]+>", "", section))
        parts.append(re.sub(r"\n\s*\n+", "\n\n", body).strip())
    if len(parts) < 3:
        sys.exit("The Rust copyright file no longer lists the standard library's crates")
    return "\n\n----------\n\n".join(parts) + "\n"


def toolchain_notices(compiler, sysroot, faces, mit):
    """The notices of the parts every page carries."""
    header = read(LITE / "third_party/stb/stb_truetype.h")
    stb = header[header.index("This software is available under 2 licenses"):].rsplit("*/", 1)[0]
    sdk = compiler.parent
    return [
        ("Jost fonts (SIL Open Font License 1.1)", read(faces / "FONTS.md") + "\n" + read(faces / "OFL.txt")),
        ("stb_truetype", stb),
        *([("Rust standard library", std_notice(sysroot, mit))] if sysroot is not None else []),
        ("Emscripten runtime", read(sdk / "LICENSE")),
        ("musl C library", read(sdk / "system/lib/libc/musl/COPYRIGHT")),
        ("compiler-rt", read(sdk / "system/lib/compiler-rt/LICENSE.TXT")),
    ]


AUTHOR = "Eric Rechlin"      # as About and the notices have it


def private_text():
    """What nothing that ships may contain: paths on a machine, and whatever names
    the person building: their login, their email and its domain, and the account
    this checkout comes from. Worked out here so that the list itself stays private."""
    def git(*arguments):
        if not shutil.which("git"):   # as where the source package is built
            return ""
        return subprocess.run(["git", "-C", str(ROOT), *arguments], capture_output=True, text=True).stdout.strip()

    email = git("config", "user.email")
    owner = re.search(r"github\.com[:/]([^/]+)/", git("remote", "get-url", "origin"))
    words = [getpass.getuser(), email, email.rpartition("@")[2].split(".")[0], owner[1] if owner else ""]
    words = {word for word in words    # the author's name is on every page, so it does not count
             if len(word) >= 4 and word.lower() not in AUTHOR.lower().split() and word not in ("root", "user", "noreply", "users", "gmail", "anthropic")}
    paths = [r"/home/", r"/Users/", r"/tmp/", r"[A-Za-z]:\\Users\\"]
    return re.compile("|".join(paths + [re.escape(word) for word in sorted(words)]).encode(), re.I)


# The page has its calculator in parts of this many letters, so that it can tell how much of it has come.
PART = 32768


def payload_of(page):
    """The calculator in a page's text, as assemble() put it there."""
    return json.loads("".join(re.findall(r'<script type="application/json" data-part>(.*?)</script>', page, re.S)))


def pack(data):
    """Data as a page carries it: compressed, and that as text."""
    compressed = gzip.compress(data, compresslevel=9, mtime=0)
    return compressed, base64.b64encode(compressed).decode("ascii")


def landscape(faces):
    """The landscape faces in a directory: only the web site has them."""
    return sorted(faces.glob("*-wide.face"))


def upright(faces):
    return [path for path in sorted(faces.glob("*.face")) if path not in landscape(faces)]


def assemble(*, name, title, namespace, parts, scripts, faces, files, credits, notices, build,
             unchecked=(), extra="", output=None):
    """Write build/<name>.html.

    parts: the model's page.html fragments, by name (buttons, fields, dialogs, stage, style).
    scripts: the model's own scripts, as texts, run before the shared app.js.
    faces: the directory with its .face and .ttf files, of which the page takes the upright faces; OUT / name holds
    face.js and face.wasm.
    files: the model's own files for the payload, by name.
    unchecked: files that are someone else's, shipped as they are."""
    packed, sizes, contents = {}, {}, {}

    def add(path, data):
        compressed, packed[path] = pack(data)
        sizes[path] = (len(data), len(compressed), len(packed[path]))
        contents[path] = data

    work = OUT / name
    for path, data in files.items():
        add(path, data)
    add("face.wasm", (work / "face.wasm").read_bytes())
    for path in [*upright(faces), *sorted(faces.glob("*.ttf"))]:
        add(f"faces/{path.name}", path.read_bytes())
    # Emscripten's in-memory home folder reads like a path on someone's machine.
    add("scripts/engine.js", (work / "face.js").read_bytes().replace(b"/home/web_user", b"/web_user"))
    add("scripts/page.js", "\n".join(scripts).encode())
    add("scripts/app.js", (LITE / "app.js").read_bytes())
    sections = []
    for index, (heading, text) in enumerate(notices):
        add(f"notices/{index}.txt", text.encode())
        sections.append(f'<details data-notice data-stored="{index}.txt"><summary>{html.escape(heading)}</summary></details>')

    payload = json.dumps({"build": build, "files": packed, **({"extra": extra} if extra else {})}, separators=(",", ":"))
    parted = [payload[at:at + PART] for at in range(0, len(payload), PART)]
    fields = {
        "TITLE": title, "NAMESPACE": namespace, "BUILD": BUILD_ID,
        "BUTTONS": "", "FIELDS": "", "DIALOGS": "", "STAGE": "", "STYLE": "", **parts,
        "CREDITS": credits,
        "NOTICES": "<h3>Licenses</h3>\n" + "\n".join(sections),
        "NOTICEVIEWER": read(LITE / "notices.js"),
        "KEPT": read(LITE / "kept.js"),
        "LOADING": read(LITE / "loading.html").rstrip("\n"),
        "PAYLOAD": "\n".join(f'<script type="application/json" data-part>{part}</script>' for part in parted),
        "PARTS": str(len(parted)), "SIZE": str(len(payload)),
        "BOOT": read(LITE / "boot.js"),
    }
    page = re.sub(r"@([A-Z]+)@", lambda match: fields[match[1]], read(LITE / "page.html")).encode()

    private = private_text()
    for label, data in [("the page", re.sub(rb'"files":\{.*?\}', b"", page, flags=re.S))] + [
            (path, data) for path, data in contents.items() if path not in unchecked]:
        found = private.search(data)
        if found:
            sys.exit(f"Private text in {label}: {data[max(0, found.start() - 40):found.end() + 40]!r}")

    output = output or name
    (OUT / f"{output}.html").write_bytes(page)
    print(f"\n{'part':28}{'bytes':>12}{'gzip':>12}{'in page':>12}")
    for path, (raw, compressed, encoded) in sizes.items():
        print(f"{path:28}{raw:12,}{compressed:12,}{encoded:12,}")
    print(f"build/{output}.html: {len(page):,} bytes, build {build}")


def fragments(path):
    """A model's page fragments: a file cut at its <!-- @name --> lines."""
    pieces = re.split(r"(?m)^<!-- @(\w+) -->\n", read(path))
    return {name.upper(): text.rstrip("\n") for name, text in zip(pieces[1::2], pieces[2::2])}
