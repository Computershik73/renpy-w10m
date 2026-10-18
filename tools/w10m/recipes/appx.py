"""The package: RenPy.exe and its DLLs, the Python it carries, Ren'Py's
Python code and common files, the bundled games, packed and signed.

    RenPy.exe libEGL.dll libGLESv2.dll vcruntime140.dll msvcp140.dll
    lib/python3.12/           the standard library and site-packages, .pyc
    renpy.pyc w10m_main.pyc   Ren'Py's launcher script, the shell's entry
    renpy/                    Ren'Py's packages as .pyc, renpy/common as it is
    games/<name>/             games that come with the package (copied to
                              LocalState on first start: see w10m_main.py)

RENPY_W10M_GAMES names the games to bundle, as directories of the Ren'Py
tree or absolute paths separated by semicolons (default: the_question and
tutorial).
"""

import os
import re
import shutil
from pathlib import Path

from .. import common, config, msvc, package, stdlib

DEPENDS = ["shell", "stdlib"]

# Ren'Py's tree: what is code (compiled), what is data (copied).
SKIP_DIRS = {"__pycache__", ".git", "tmp", "cache", "saves"}


def renpy_version(renpy: Path) -> str:
    text = (renpy / "pyproject.toml").read_text(encoding="utf-8")
    m = re.search(r'^version\s*=\s*"(\d+)\.(\d+)\.(\d+)', text, re.M)
    return ".".join(m.groups())


def copy_tree(src: Path, dst: Path, skip_dirs=SKIP_DIRS, skip_ext=()):
    n = 0
    for dirpath, dirnames, filenames in os.walk(src):
        dirnames[:] = [d for d in dirnames if d not in skip_dirs]
        rel = Path(dirpath).relative_to(src)
        for fn in filenames:
            if fn.endswith(tuple(skip_ext)):
                continue
            d = dst / rel / fn
            d.parent.mkdir(parents=True, exist_ok=True)
            shutil.copy2(Path(dirpath) / fn, d)
            n += 1
    return n


def games(renpy: Path):
    wanted = os.environ.get("RENPY_W10M_GAMES", "the_question;tutorial")
    rv = []
    for g in wanted.split(";"):
        if not g:
            continue
        p = Path(g)
        if not p.is_absolute():
            p = renpy / g
        if not (p / "game").is_dir():
            raise msvc.BuildError(f"{p} is not a Ren'Py game (no game/ directory)")
        rv.append(p)
    return rv


def vc_version(renpy: Path):
    """
    renpy/vc_version.py, as distribute.py writes it: the version from git,
    here, so that Ren'Py on the phone -- which can run no git -- does not
    ask for it.
    """

    import importlib.util

    spec = importlib.util.spec_from_file_location("renpy_w10m_versions", renpy / "renpy" / "versions.py")
    versions = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(versions)
    # versions.py asks git where it is from the current directory.
    cwd = os.getcwd()
    os.chdir(renpy)
    try:
        rv = versions.generate_vc_version()
    finally:
        os.chdir(cwd)
    msvc.say(f"    Ren'Py {rv['version']} ({rv['branch']})")


def build():
    renpy = config.RENPY
    here = config.ROOT / "app" / "RenPyW10m"
    out = common.build_dir("appx")
    stage = config.STAGE / "renpy"

    vc_version(renpy)

    if stage.exists():
        shutil.rmtree(stage)
    stage.mkdir(parents=True)

    shutil.copy(config.BUILD / "shell" / "RenPy.exe", stage / "RenPy.exe")
    package.stage_angle(stage)

    copy_tree(config.BUILD / "pylib", stage / "lib")

    # Ren'Py's Python, compiled; renpy/common copied as it is.
    n = stdlib.compile_tree(renpy / "renpy", stage / "renpy", exclude_dirs=SKIP_DIRS | {"common"}, display_root="renpy")
    msvc.say(f"    renpy: {n} module(s) compiled")
    copy_tree(renpy / "renpy" / "common", stage / "renpy" / "common", skip_ext=(".rpyc", ".rpymc"))
    stdlib.compile_tree(renpy, stage, exclude_dirs=set(os.listdir(renpy)), exclude_files=set())  # renpy.py only
    for extra in stage.glob("*.pyc"):
        if extra.name not in ("renpy.pyc",):
            extra.unlink()
    stdlib.compile_tree(here, stage, exclude_dirs={"__pycache__"}, exclude_files=set())

    copy_tree(here.parent / "launcher", stage / "launcher", skip_ext=(".rpyc", ".rpymc", ".bak"))

    for g in games(renpy):
        n = copy_tree(g, stage / "games" / g.name, skip_ext=(".rpyc", ".rpymc", ".bak"))
        msvc.say(f"    game {g.name}: {n} file(s)")

    base = renpy_version(renpy)
    package.make(stage, here / "Package.appxmanifest", base, here / "build-number.txt", "RenPy", out)
