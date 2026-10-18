"""The Python the package carries: the standard library and the
third-party packages Ren'Py imports, compiled to bytecode in
work/build/pylib (lib/python3.12 of the package)."""

import subprocess
import sys
import zipfile

from .. import common, config, msvc, stdlib

DEPENDS = ["python"]

# Pure-Python packages from PyPI, as renpy-build installs them (only those
# Ren'Py imports; requests and its companions need an ssl module this build
# does not have yet).
WHEELS = ["six==1.17.0"]


def wheels():
    dest = config.TARS / "wheels"
    dest.mkdir(parents=True, exist_ok=True)
    rv = []
    for spec in WHEELS:
        name = spec.split("==")[0]
        found = list(dest.glob(f"{name}-*.whl"))
        if not found:
            subprocess.run(
                [sys.executable, "-m", "pip", "download", "-q", "--no-deps", "--only-binary=:all:", "-d", str(dest), spec],
                check=True,
            )
            found = list(dest.glob(f"{name}-*.whl"))
        rv.append(found[0])
    return rv


def build():
    out = common.build_dir("pylib")
    lib = out / "python3.12"

    stdlib.stage(lib)

    site = lib / "site-packages"
    src = common.build_dir("pylib-src")
    for whl in wheels():
        with zipfile.ZipFile(whl) as z:
            z.extractall(src)
    n = stdlib.compile_tree(src, site, exclude_dirs={"__pycache__"}, exclude_files=set(), display_root="site-packages")
    if n:
        msvc.say(f"    site-packages: {n} module(s) compiled")
