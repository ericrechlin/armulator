#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-2.0-or-later
"""The three ZIPs, every page, the web site and the sources: what is in them, their sums, each file's date and time, and that the
same pages give the same ZIP. The pages here are made up; the times are those of this repository's history."""
import contextlib
import hashlib
import io
import json
import os
import struct
import subprocess
import sys
import tempfile
import time
import zipfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "lite"))
import pack  # noqa: E402
import times  # noqa: E402

failed = []


def check(name, good, why=""):
    print(f"{'ok  ' if good else 'FAIL'}  {name}{'' if good or not why else ': ' + str(why)}")
    if not good:
        failed.append(name)


def refused(action, *given):
    try:
        action(*given)
        return ""
    except SystemExit as stop:
        return str(stop)


def contents(path):
    """By name: the data, the ZIP's own time and the exact one"""
    found = {}
    with zipfile.ZipFile(path) as archive:
        for entry in archive.infolist():
            kind, size, flags, exact = struct.unpack("<HHBi", entry.extra)
            assert (kind, size, flags) == (0x5455, 5, 1), entry.extra
            found[entry.filename] = archive.read(entry), entry.date_time, exact
    return found


def last(*paths):
    """the time of the last commit that changed one of these files, asked one by one"""
    return max(int(subprocess.run(["git", "log", "-1", "--format=%ct", "--", path], cwd=ROOT, check=True, capture_output=True, text=True).stdout)
               for path in paths)


with tempfile.TemporaryDirectory() as work, contextlib.redirect_stdout(io.StringIO()):
    work = Path(work)
    for name in pack.PAGES.values():
        (work / name).write_text(f"page {name}\n" * 50)
    site = work / "site"
    (site / "models").mkdir(parents=True)
    (site / "LICENSE").write_text("LICENSE")

    def put(name, text):
        """A file of the site, by the name with its sum."""
        stem, dot, suffix = name.partition(".")
        name = f"{stem}-{hashlib.sha256(text.encode()).hexdigest()[:16]}{dot}{suffix}"
        (site / name).write_text(text)
        return name

    install = pack.install_files()
    for filename, data in install.values():
        (site / filename).write_bytes(data)
    manifest = install["app.webmanifest"][0]
    apple = install["apple-touch-icon.png"][0]

    def index(script, models):
        (site / "index.html").write_text(f'<link rel="manifest" href="{manifest}"><link rel="apple-touch-icon" href="{apple}">\n'
                                         f'<script>const SITE_MODELS = {json.dumps([{"id": model, "file": file} for model, file in models.items()])};</script>\n<script src="{script}"></script>')

    script = put("site.js", "script")
    models = {model: put(f"models/{model}.json", json.dumps({"payload": {"files": {"core.wasm": "", "rom.bin": model, "faces/a.face": ""}}})) for model in pack.PAGES}
    index(script, models)
    pack.pack(work, work / "one.zip")
    pack.pack_site(site, work / "site-one.zip")
    pack.pack_source(work / "source-one.zip")
    os.environ["TZ"] = "Pacific/Auckland"       # neither the zone nor the files' own times count
    time.tzset()
    for path in work.rglob("*.*"):
        os.utime(path, (1_000_000_000, 1_000_000_000))
    pack.pack(work, work / "two.zip")
    pack.pack_site(site, work / "site-two.zip")
    pack.pack_source(work / "source-two.zip")
    same = [(work / f"{name}one.zip").read_bytes() == (work / f"{name}two.zip").read_bytes() for name in ("", "site-", "source-")]
    lite, web = contents(work / "one.zip"), contents(work / "site-one.zip")
    source = contents(work / "source-one.zip")
    no_rom = {}
    for model in models:
        empty = put(f"models/{model}.json", json.dumps({"payload": {"files": {"core.wasm": "", "faces/a.face": ""}}}))
        left = (site / models[model]).read_text()
        (site / models[model]).unlink()
        index(script, {**models, model: empty})
        no_rom[model] = refused(pack.pack_site, site, work / "three.zip")
        (site / empty).unlink()
        (site / models[model]).write_text(left)
    index(script, models)
    with zipfile.ZipFile(work / "source-one.zip") as archive:
        programs = {entry.filename.partition("/")[2] for entry in archive.infolist() if entry.external_attr >> 16 & 0o100}
    (work / "33s.html").rename(work / "33s-nofw.html")
    (site / manifest).write_text("{}")
    bad_manifest = refused(pack.pack_site, site, work / "three.zip")
    (site / manifest).write_bytes(install["app.webmanifest"][1])
    (site / script).write_text("another script")
    names = [refused(pack.pack_site, site, work / "three.zip")]      # a name that is not that of the content
    (site / script).write_text("script")
    left = put("models/33s.json", "{}")
    names.append(refused(pack.pack_site, site, work / "three.zip"))  # a file that the page does not name
    (site / left).unlink()
    index(script, {model: file for model, file in models.items() if model != "20b"})
    names.append(refused(pack.pack_site, site, work / "three.zip"))  # a model that the page does not name
    (site / models["33s"]).unlink()
    index(script, models)
    names.append(refused(pack.pack_site, site, work / "three.zip"))  # a file that is not there
    index(script, {**models, "33s": put("models/33s.json", json.dumps({"payload": {"files": {"core.wasm": "", "faces/a.face": ""}}}))})
    said = refused(pack.pack, work, work / "three.zip"), refused(pack.pack_site, site, work / "three.zip")
    third = (work / "three.zip").exists()
    subprocess.run(["git", "clone", "-q", "--depth", "1", ROOT.as_uri(), work / "shallow"], check=True, capture_output=True)
    shallow = refused(lambda: times.newest("LICENSE", root=work / "shallow"))

files = {name.partition("/")[2]: entry for name, entry in lite.items()}
check("the ten pages, the license and the sums, in one folder",
      set(files) == {*pack.PAGES.values(), "LICENSE", "README.txt", "SHA256SUMS"} and {name.partition("/")[0] for name in lite} == {pack.FOLDER})
sums = dict(reversed(line.split("  ")) for line in files["SHA256SUMS"][0].decode().splitlines())
check("the sums are right and leave none out", sums == {name: hashlib.sha256(entry[0]).hexdigest() for name, entry in files.items() if name != "SHA256SUMS"})
check("the site's page, script, installation files, license, read me, sums and ten calculators",
      set(web) == {"index.html", script, "LICENSE", "README.txt", "SHA256SUMS", *models.values(), *(name for name, _ in install.values())})
check("a changed manifest is refused", manifest in bad_manifest)
app = json.loads(web[manifest][0])
# An empty id uses the resolved start URL. A nonempty id resolves relative to the origin.
check("the app starts in its own folder", [app[k] for k in ("id", "start_url", "scope", "display")] == ["", "./", "./", "standalone"])
check("launcher icons", {(icon["sizes"], icon.get("purpose", "any")) for icon in app["icons"]} ==
      {("192x192", "any"), ("512x512", "any"), ("512x512", "maskable")})
for icon in [*app["icons"], {"src": apple, "sizes": "180x180"}]:
    data = web[icon["src"]][0]
    check(icon["src"], data[:8] == b"\x89PNG\r\n\x1a\n" and "%dx%d" % struct.unpack(">II", data[16:24]) == icon["sizes"])
for asset, (name, data) in install.items():
    when = last("site/" + asset) if name != manifest else last("lite/pack.py", "site/app.webmanifest",
                                                             "site/icon-192.png", "site/icon-512.png", "site/icon-maskable.png")
    check("name and date of " + asset, hashlib.sha256(data).hexdigest()[:16] in name and web[name][2] == when)
check("a calculator without its firmware is not packed", all(f"without firmware: {model}" in said for model, said in no_rom.items()), no_rom)
web_sums = dict(reversed(line.split("  ")) for line in web["SHA256SUMS"][0].decode().splitlines())
check("the site's sums are right and leave none out", web_sums == {name: hashlib.sha256(entry[0]).hexdigest() for name, entry in web.items() if name != "SHA256SUMS"})
check("a site whose files are not those its page names is not packed",
      script in names[0] and left in names[1] and models["20b"] in names[2] and models["33s"] in names[3], names)
check("the same pages give the same ZIP", all(same), same)
check("a missing page is named, and there is no ZIP", "33s" in said[0] and "33s" in said[1] and not third, said)
check("without the whole history there are no dates", "history" in shallow, shallow)

every = [*lite.items(), *web.items(), *source.items()]
wrong = [name for name, (_, plain, exact) in every if tuple(plain) != (*time.gmtime(exact)[:5], exact % 60 // 2 * 2)]
check("the ZIP's own time and the exact one are the same", not wrong, wrong)
midnight = [name for name, (_, plain, _) in every if plain[3:] == (0, 0, 0)]
check("no file is dated midnight", not midnight, midnight)
tracked = subprocess.run(["git", "ls-files"], cwd=ROOT, check=True, capture_output=True, text=True).stdout.split("\n")[:-1]


def under(*folders):
    return [name for name in tracked if name.startswith(folders) and "/tests/" not in name and "/page/test" not in name]


own = {"35s": ["hp35s/faces/35s.face", "hp35s/core/", "hp35s/page/", "hp35s/build.py"],
       "33s": ["hp33s/faces/33s.face", "hp33s/page/", "hp35s/core/", "hp35s/build.py"],
       "30b": ["hp30b/faces/30b.face", "hp30b/core/", "hp30b/page/", "armcpu/"], "20b": ["hp30b/faces/20b.face", "hp30b/core/", "armcpu/"],
       "10bii": ["hp10bii/faces/10b.face", "hp10bii/core/", "hp10bii/page/", "cortexm/"],
       "39gii": ["hp39gii/faces/39gii.face", "hp39gii/core/", "hp39gii/runtime/", "armcpu/"],
       "prime": ["prime/faces/prime.face", "prime/crates/", "prime/page/", "prime/build.py"],
       "17b": ["hp17b/core/", "hp17b/page/", "hp17b/tools/", "hp17b/build.py", "hp35s/core/"],
       "300s": ["hp300s/faces/300s.face", "hp300s/core/", "hp300s/page/", "hp300s/build.py"],
       "300splus": ["hp300s/faces/300splus.face", "hp300s/core/", "hp300s/page/", "hp300s/build.py"]}
shared = ["lite/app.js", "lite/page.html", "lite/boot.js", "lite/build.py", "lite/face/"]
early, now = [], last(".")
for model, page in pack.PAGES.items():
    needs = last(*under(*own[model], *shared))
    for name, exact, least in ((page, files[page][2], needs),
                               (models[model], web[models[model]][2], max(needs, last("site/capture.py")))):
        if not least <= exact <= now:
            early.append(f"{name} {exact}, but {least} to {now}")
check("no page is dated before its newest source or after the last commit", not early, early)
check("the licenses and the site's script have their own time", files["LICENSE"][2] == last("LICENSE")
      and web["LICENSE"][2] == last("LICENSE", "site/build.py", "hp10bii/NOTICE", "site/printer/NOTICE")
      and web[script][2] == last("site/site.js"))
texts = {kind: (ROOT / f"lite/readme/{kind}.txt").read_bytes() for kind in ("lite", "site")}
check("each has its own read me, with its own time", files["README.txt"][0] == texts["lite"] and web["README.txt"][0] == texts["site"]
      and files["README.txt"][2] == last("lite/readme/lite.txt") and web["README.txt"][2] == last("lite/readme/site.txt"))
check("the pages' read me names every page", all(page in texts["lite"].decode() for page in pack.PAGES.values()))
check("the sums and the site's page are as new as what they list",
      files["SHA256SUMS"][2] == max(entry[2] for name, entry in files.items() if name != "SHA256SUMS")
      and web["index.html"][2] >= max(web[name][2] for name in (script, *models.values())) and web["SHA256SUMS"][2] == max(entry[2] for entry in web.values()))
committed = subprocess.run(["git", "ls-tree", "-r", "-z", "HEAD"], cwd=ROOT, check=True, capture_output=True, text=True).stdout.split("\0")[:-1]
committed = {line.partition("\t")[2]: line.split()[:3] for line in committed}
sources = {name.partition("/")[2]: entry for name, entry in source.items()}
check("the sources are every file of the commit, in one folder with the version",
      {name: hashlib.sha1(b"blob %d\0" % len(entry[0]) + entry[0]).hexdigest() for name, entry in sources.items()}
      == {name: blob for name, (_, _, blob) in committed.items()} and {name.partition("/")[0] for name in source} == {f"modern-emulators-{pack.VERSION}"})
check("its programs can be run", programs == {name for name, (mode, _, _) in committed.items() if mode == "100755"}, programs)
some = ("LICENSE", "README.md", "lite/app.js", "prime/faces/prime.face")
check("each source file has its own time", [sources[name][2] for name in some] == [last(name) for name in some])
check("the version is in the read me", f"Version {pack.VERSION}." in (ROOT / "README.md").read_text(encoding="utf-8"))
print(f"\n{len(failed)} failed" if failed else "\nall passed")
sys.exit(bool(failed))
