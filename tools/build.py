# -*- coding: utf-8 -*-
"""Build a versioned ZIP whose top-level folder is
IntElevs.extension. Never overwrites an existing build.
Usage: python tools/build.py
"""
import io
import os
import re
import sys
import zipfile

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
EXT = "IntElevs.extension"
SRC = os.path.join(ROOT, "src", EXT)
OUT = os.path.join(ROOT, "builds")
SKIP_DIRS = {"__pycache__", ".git"}
BINARY_EXT = {".pyc", ".pyo", ".dll", ".exe", ".pdb"}


def version():
    txt = io.open(os.path.join(SRC, "lib", "cs_roomelev", "__init__.py"), encoding="utf-8").read()
    return re.search(r'VERSION\s*=\s*"([^"]+)"', txt).group(1)


def main():
    v = version()
    os.makedirs(OUT, exist_ok=True)
    target = os.path.join(OUT, "IntElevs_%s.zip" % v)
    if os.path.exists(target):
        sys.exit("REFUSED: %s already exists. Bump VERSION in lib/cs_roomelev/__init__.py." % target)
    n = 0
    with zipfile.ZipFile(target, "w", zipfile.ZIP_DEFLATED) as z:
        for d, dirs, files in os.walk(SRC):
            dirs[:] = [x for x in dirs if x not in SKIP_DIRS]
            for f in sorted(files):
                if os.path.splitext(f)[1].lower() in BINARY_EXT:
                    continue
                full = os.path.join(d, f)
                arc = os.path.join(EXT, os.path.relpath(full, SRC)).replace(os.sep, "/")
                z.write(full, arc)
                n += 1
    print("built %s (%d files)" % (target, n))


if __name__ == "__main__":
    main()
