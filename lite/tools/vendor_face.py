#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-2.0-or-later
"""Refresh lite/face from a Nonpareil+ checkout.

    python3 lite/tools/vendor_face.py /path/to/nonpareil-plus

Only the self-contained renderer is taken: the app integration (NP_FACE_EMBED
not defined) and the computer-keys overlay, which need other parts of that
repository and its keyboard map, are cut out. Both repositories have the same
authors, and both are GPL-2.0-or-later; the copies here keep that license line as it is.
"""
import re
import subprocess
import sys
from pathlib import Path

PAGE = Path(__file__).resolve().parent.parent
FILES = ("face.c", "face.h", "face_raster.c", "face_raster.h", "face_font_validate.h", "face_compat.h",
         "strict_assert.h")


def without(source, symbol):
    """Settle every #ifdef/#ifndef of `symbol`, which is defined."""
    out, stack = [], []  # stack: None for other conditionals, else "is this branch kept"
    for line in source.split("\n"):
        word = re.match(r"\s*#\s*(ifdef|ifndef|if|else|elif|endif)\b\s*(\w*)", line)
        kind = word[1] if word else ""
        if kind in ("ifdef", "ifndef", "if"):
            ours = kind != "if" and word[2] == symbol
            stack.append((kind == "ifdef") if ours else None)
            if ours:
                continue
        elif kind in ("else", "elif") and stack and stack[-1] is not None:
            stack[-1] = not stack[-1]
            continue
        elif kind == "endif" and stack.pop() is not None:
            continue
        if False not in stack:
            out.append(line)
    return "\n".join(out)


def cut(source, start, end):
    a, b = source.index(start), source.index(end)
    return source[:a] + source[b:]


def main():
    if len(sys.argv) != 2:
        sys.exit(__doc__)
    checkout = Path(sys.argv[1])
    for name in FILES:
        text = (checkout / "native" / name).read_text(encoding="utf-8")
        # The files are ours and carry the same license as this project; nothing is
        # relabelled. Stop if the other repository ever changes it.
        if "SPDX-License-Identifier: GPL-2.0-or-later" not in text.split("\n", 1)[0]:
            sys.exit(f"{name}: its first line does not say GPL-2.0-or-later, check before copying")
        if name == "face.c":
            text = text.replace('#include "keymap.h"\n', "")
            # An early return for the embedded build, then drop the rest of that function.
            start = text.index("static xform lcd_xform(")
            brace = text.index("{\n", start)
            end = text.index("\n}\n", brace)
            text = text[:brace] + "{\n  (void)f; /* segment displays only, which this page has none of */\n  return *display;" + text[end:]
            text = without(text, "NP_FACE_EMBED")
            text = cut(text, "/* ---- Help > Show Keyboard Mappings", "void np_face_layout_free(")
        (PAGE / "face" / name).write_text(text, encoding="utf-8")
    revision = subprocess.run(["git", "-C", str(checkout), "rev-parse", "--short=9", "HEAD"],
                              capture_output=True, text=True, check=True).stdout
    (PAGE / "face" / "nonpareil-revision").write_text(revision, encoding="utf-8")


main()
