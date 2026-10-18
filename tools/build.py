#!/usr/bin/env python3
"""Builds Ren'Py for Windows 10 Mobile.

    py -3.12 tools/build.py              everything, in order, into a signed appx
    py -3.12 tools/build.py python sdl3  just these steps (and nothing they need)
    py -3.12 tools/build.py --from sdl3  this step and every one after it
    py -3.12 tools/build.py --list       the steps, in order

The host Python must be 3.12, the version the package carries: it freezes
the interpreter's own modules and compiles the standard library and Ren'Py
to bytecode, and bytecode is only good for the version that made it.
"""

import argparse
import os
import subprocess
import sys
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))

from w10m import config  # noqa: E402

HOSTENV = config.WORK / "hostenv"
REQUIREMENTS = Path(__file__).resolve().parent / "requirements.txt"


def hostenv():
    """
    Runs this script again inside work/hostenv, a virtual environment with
    the host tools (Cython, Pillow, Jinja2), made on first use.
    """

    python = HOSTENV / "Scripts" / "python.exe"
    if Path(sys.prefix).resolve() == HOSTENV.resolve():
        return

    stamp = HOSTENV / "requirements.txt"
    if not python.exists():
        subprocess.run([sys.executable, "-m", "venv", str(HOSTENV)], check=True)
    if not stamp.exists() or stamp.read_text() != REQUIREMENTS.read_text():
        subprocess.run([str(python), "-m", "pip", "install", "-q", "-r", str(REQUIREMENTS)], check=True)
        stamp.write_text(REQUIREMENTS.read_text())

    os.environ["RENPY_W10M_HOSTENV"] = "1"
    raise SystemExit(subprocess.run([str(python), __file__, *sys.argv[1:]]).returncode)


def main():
    for stream in (sys.stdout, sys.stderr):
        stream.reconfigure(encoding="utf-8", errors="replace")

    ap = argparse.ArgumentParser()
    ap.add_argument("steps", nargs="*")
    ap.add_argument("--from", dest="start")
    ap.add_argument("--list", action="store_true")
    args = ap.parse_args()

    from w10m import recipes

    if args.list:
        print("\n".join(recipes.ORDER))
        return

    if sys.version_info[:2] != (3, 12):
        raise SystemExit("Run this with Python 3.12 (py -3.12 tools/build.py).")

    hostenv()

    from w10m import msvc

    if args.steps:
        steps = args.steps
    elif args.start:
        steps = recipes.ORDER[recipes.ORDER.index(args.start) :]
    else:
        steps = recipes.ORDER

    for s in steps:
        if s not in recipes.ORDER and s not in recipes.EXTRA:
            raise SystemExit(f"unknown step {s}; --list shows them")

    for s in steps:
        start = time.time()
        msvc.say(f"##### {s}")
        try:
            recipes.get(s).build()
        except msvc.BuildError as e:
            print(e)
            raise SystemExit(f"step {s} failed")
        msvc.say(f"      {s}: {time.time() - start:.1f}s")


if __name__ == "__main__":
    main()
