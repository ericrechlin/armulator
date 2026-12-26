# SPDX-License-Identifier: GPL-2.0-or-later
"""Build the 82240B for the site's 17bII+ model, including the two vector drawings."""
from pathlib import Path

HERE = Path(__file__).resolve().parent


def attach(lite, model, files, private):
    compiler = lite.emcc()
    sdk = compiler.parent
    work = lite.OUT / "17b/printer"
    work.mkdir(exist_ok=True)
    flags = ["-Oz", "-DNDEBUG", "-ffp-contract=off", "-DNP_FACE_EMBED", "-DNP_FACE_BACKGROUND_ALPHA",
             "-I../../lite/third_party/stb"]
    objects = []
    for source in sorted((HERE / "face").glob("*.c")):
        objects.append(work / (source.stem + ".o"))
        lite.run(compiler, *flags, "-c", "face/" + source.name, "-o", objects[-1], cwd=HERE)
    lite.run(sdk / "em++", *flags, "-std=c++17", "--no-entry", "-sMODULARIZE=1", "-sENVIRONMENT=web",
             "-sEXPORT_NAME=makePrinterFace", "-sALLOW_MEMORY_GROWTH=1", "-sINCOMING_MODULE_JS_API=wasmBinary",
             "-sEXPORTED_RUNTIME_METHODS=HEAPU8,UTF8ToString", "--embed-file", "Art@/printer",
             *sorted(p.name for p in HERE.glob("*.cpp")), *objects, "-o", work / "printer.js", cwd=HERE)

    def add(path, data):
        if private.search(data):
            raise ValueError(f"Private text in {path}")
        files[path] = lite.pack(data)[1]

    add("printer.wasm", (work / "printer.wasm").read_bytes())
    scripts = [*model["scripts"], lite.read(HERE / "printer82240.js"),
               lite.read(work / "printer.js").replace("/home/web_user", "/web_user"), lite.read(HERE / "panel.js")]
    add("scripts/page.js", "\n".join(scripts).encode())
    for name, part in lite.fragments(HERE / "panel.html").items():
        if private.search(part.encode()):
            raise ValueError(f"Private text in printer {name}")
        model["parts"][name] = model["parts"].get(name, "") + "\n" + part
    for label, path in [("HP 82240B printer", HERE / "NOTICE"), ("libc++", sdk / "system/lib/libcxx/LICENSE.TXT")]:
        text = lite.read(path)
        add(f"notices/{len(model['notices'])}.txt", text.encode())
        model["notices"].append((label, text))
