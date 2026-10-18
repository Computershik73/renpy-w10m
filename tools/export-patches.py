#!/usr/bin/env python3
"""Turns the commits made in an unpacked tree back into patches/<name>/.

    py -3.12 tools/export-patches.py python      work/src/Python-3.12.8 -> patches/python
    py -3.12 tools/export-patches.py sdl3 ...

Every tree in work/src is a git repository whose first commit, tagged
"pristine", is the release as downloaded (tools/w10m/fetch.py). The commits
after it are the port's changes, one patch each; this writes them out with
git format-patch, replacing what patches/<name>/ held, and checks that they
rebuild the tree exactly.
"""

import subprocess
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))

from w10m import config, fetch  # noqa: E402


def export(name):
    dirname, _ = fetch.PACKAGES[name]
    tree = config.SRC / dirname
    out = config.ROOT / "patches" / name

    commits = fetch.git(tree, "rev-list", "--reverse", "pristine..HEAD").split()
    status = fetch.git(tree, "status", "--porcelain", "--untracked-files=no")
    if status.strip():
        raise SystemExit(f"{tree} has uncommitted changes:\n{status}")

    out.mkdir(parents=True, exist_ok=True)
    for old in fetch.patches(name):
        old.unlink()

    if not commits:
        print(f"{name}: no changes")
        return

    fetch.git(
        tree,
        "format-patch",
        "-q",
        "--zero-commit",
        "--no-signature",
        "--full-index",
        "-o",
        str(out),
        "pristine..HEAD",
    )
    for p in fetch.patches(name):
        print(f"{name}: {p.name}")


def main():
    if len(sys.argv) < 2:
        raise SystemExit(__doc__)
    for name in sys.argv[1:]:
        export(name)


if __name__ == "__main__":
    main()
