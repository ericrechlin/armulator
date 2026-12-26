# SPDX-License-Identifier: GPL-2.0-or-later
"""When a file of a package last changed: the time of the newest commit among the files it is made of."""
import shutil
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
# What every page is made with, besides its model's own folders.
SHARED = ["lite", "LICENSE", ":(exclude)lite/pack.py", ":(exclude)lite/times.py", ":(exclude)lite/readme"]
# In a model's folder, but in no page.
LEFT_OUT = [":(exclude,glob)**/tests/**", ":(exclude,glob)*/README.md", ":(exclude,glob)*/docs/**",
            ":(exclude,glob)*/golden/**", ":(exclude,glob)prime/web/**", ":(exclude,glob)prime/page/test*",
            ":(exclude,glob)**/.gitignore", ":(exclude,glob)**/.gitattributes"]
FONTS = [":(glob)hp30b/faces/*.ttf", ":(glob)hp30b/faces/*.md", ":(glob)hp30b/faces/*.txt", "hp30b/licenses"]
THE_35S = ["hp35s", ":(exclude,glob)hp35s/faces/*"]
MODELS = {
    "prime": ["prime"],
    "39gii": ["hp39gii", "armcpu"],
    "35s": ["hp35s", *FONTS],
    "33s": ["hp33s", *THE_35S, *FONTS],
    "30b": ["hp30b", "armcpu", ":(exclude,glob)hp30b/faces/20b*.face"],
    "20b": ["hp30b", "armcpu", ":(exclude,glob)hp30b/faces/30b*.face"],
    "10bii": ["hp10bii", "cortexm", *FONTS, "hp30b/tools"],
    "17b": ["hp17b", "hp35s/core", "hp35s/tools", "hp30b/tools", *FONTS,
            "prime/faces/tools/symbols.py", ":(exclude)hp17b/pack.py", ":(exclude)hp17b/README.txt"],
}
for model in ("300s", "300splus"):
    MODELS[model] = ["hp300s/core", "hp300s/page", "hp300s/build.py", "hp300s/NOTICE",
                     f"hp300s/faces/{model}.face", f"hp300s/tools/gen_face_{model}.py", "hp300s/tools/drawing_300s.py", "hp300s/tools/fetch_rom.py", "hp35s/tools",
                     "hp30b/tools/gen_face.py", "prime/faces/tools/symbols.py", *FONTS]


def newest(*paths, root=ROOT):
    """The time, in seconds since 1970, of the last commit that changed one of these (git pathspecs)."""
    def git(*arguments):
        return subprocess.run(["git", "-C", str(root), *arguments], capture_output=True, text=True).stdout.strip()

    if not shutil.which("git") or git("rev-parse", "--is-shallow-repository") != "false":
        sys.exit("The dates of the packed files come from the whole history of the repository, which is not here.")
    found = git("log", "-1", "--format=%ct", "--", *paths)
    if not found:
        sys.exit(f"No commit has {', '.join(paths)}")
    return int(found)


def page(model):
    """A model's single page. It has the upright face only."""
    return newest(*SHARED, *MODELS[model], *LEFT_OUT, ":(exclude,glob)*/faces/*-wide.face")


def site_model(model):
    """A model's file on the web site."""
    peripherals = ["site/printer"] if model == "17b" else []
    return newest(*SHARED, "site/capture.py", *peripherals, *MODELS[model], *LEFT_OUT)


def site_index(models):
    """The web site's page, which names every file with its sum, and the version."""
    return max(newest("site", "lite/pack.py", *LEFT_OUT), newest(*SHARED, *LEFT_OUT), *map(site_model, models))
