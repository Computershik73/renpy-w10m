"""Python source trees compiled to bytecode for the package.

The package's install directory is read-only on the phone, so nothing can
be compiled there at run time, and compiling the standard library at every
start would cost seconds. Everything is shipped as sourceless .pyc files,
compiled here by the host Python (which must be the same minor version),
with unchecked hashes, so the interpreter never looks for a source to
compare against.
"""

import os
import py_compile
import shutil
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

from . import config, fetch

# Parts of the standard library a game on a phone has no use for, or that
# need modules this build does not have.
EXCLUDE_DIRS = {
    "__pycache__",
    "test",
    "tests",
    "idle_test",
    "idlelib",
    "tkinter",
    "turtledemo",
    "ensurepip",
    "venv",
    "lib2to3",
    "pydoc_data",
    "site-packages",
    "msilib",
    "curses",
    "sqlite3",
}

EXCLUDE_FILES = {"turtle.py", "antigravity.py", "__phello__", "__hello__.py"}


def compile_tree(src: Path, dest: Path, exclude_dirs=EXCLUDE_DIRS, exclude_files=EXCLUDE_FILES, display_root=""):
    """
    Compiles every .py under `src` to a .pyc at the same place under `dest`.
    Returns the number of files compiled.
    """

    jobs = []
    for dirpath, dirnames, filenames in os.walk(src):
        dirnames[:] = [d for d in dirnames if d not in exclude_dirs]
        rel_dir = Path(dirpath).relative_to(src)
        for fn in filenames:
            if not fn.endswith(".py") or fn in exclude_files:
                continue
            s = Path(dirpath) / fn
            d = dest / rel_dir / (fn[:-3] + ".pyc")
            if d.exists() and d.stat().st_mtime >= s.stat().st_mtime:
                continue
            display = (Path(display_root) / rel_dir / fn).as_posix()
            jobs.append((s, d, display))

    def one(job):
        s, d, display = job
        d.parent.mkdir(parents=True, exist_ok=True)
        try:
            py_compile.compile(
                str(s),
                cfile=str(d),
                dfile=display,
                doraise=True,
                invalidation_mode=py_compile.PycInvalidationMode.UNCHECKED_HASH,
            )
        except py_compile.PyCompileError as e:
            # A few test fixtures and templates are not valid Python on
            # purpose; anything else is reported.
            print(f"    skipped {display}: {e.msg.splitlines()[0] if e.msg else e}")

    with ThreadPoolExecutor(max_workers=config.JOBS) as ex:
        list(ex.map(one, jobs))

    return len(jobs)


def stage(dest: Path):
    """The standard library, as bytecode, into dest (lib/python3.12)."""

    src = fetch.unpack("python") / "Lib"
    n = compile_tree(src, dest)
    if n:
        print(f"    standard library: {n} module(s) compiled")


def copy_data(src: Path, dest: Path, patterns):
    for pat in patterns:
        for s in Path(src).rglob(pat):
            d = Path(dest) / s.relative_to(src)
            if d.exists() and d.stat().st_mtime >= s.stat().st_mtime:
                continue
            d.parent.mkdir(parents=True, exist_ok=True)
            shutil.copy2(s, d)
