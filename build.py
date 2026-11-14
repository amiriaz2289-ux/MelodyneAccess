"""Builds dist/melodyneAccess-<version>.nvda-addon from addon/ (python build.py)."""

import os
import py_compile
import re
import sys
import zipfile

ROOT = os.path.dirname(os.path.abspath(__file__))
SRC = os.path.join(ROOT, "addon")


def version():
    with open(os.path.join(SRC, "manifest.ini"), encoding="utf-8") as f:
        return re.search(r"^version\s*=\s*(\S+)", f.read(), re.M).group(1)


def main():
    files = []
    for folder, dirs, names in os.walk(SRC):
        dirs[:] = [d for d in dirs if d != "__pycache__"]
        for name in names:
            path = os.path.join(folder, name)
            if name.endswith(".py"):
                py_compile.compile(path, doraise=True)  # syntax check
            files.append(path)
    os.makedirs(os.path.join(ROOT, "dist"), exist_ok=True)
    out = os.path.join(ROOT, "dist", "melodyneAccess-%s.nvda-addon" % version())
    with zipfile.ZipFile(out, "w", zipfile.ZIP_DEFLATED) as z:
        for path in files:
            z.write(path, os.path.relpath(path, SRC))
    print(out)


if __name__ == "__main__":
    sys.exit(main())
