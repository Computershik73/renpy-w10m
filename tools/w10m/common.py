"""Helpers the recipes share."""

import shutil
from pathlib import Path

from . import config


def build_dir(name: str) -> Path:
    d = config.BUILD / name
    d.mkdir(parents=True, exist_ok=True)
    return d


def prefix_include() -> Path:
    d = config.PREFIX / "include"
    d.mkdir(parents=True, exist_ok=True)
    return d


def prefix_lib() -> Path:
    d = config.PREFIX / "lib"
    d.mkdir(parents=True, exist_ok=True)
    return d


def install_headers(src_dir: Path, names, dest=None):
    """Copies headers into the prefix (or a subdirectory of it)."""

    dest = Path(dest) if dest else prefix_include()
    dest.mkdir(parents=True, exist_ok=True)
    for n in names:
        s = Path(src_dir) / n
        d = dest / Path(n).name
        if not d.exists() or d.read_bytes() != s.read_bytes():
            shutil.copy(s, d)


def install_tree(src_dir: Path, dest: Path, patterns=("*.h",)):
    src_dir = Path(src_dir)
    for pat in patterns:
        for s in src_dir.rglob(pat):
            d = Path(dest) / s.relative_to(src_dir)
            d.parent.mkdir(parents=True, exist_ok=True)
            if not d.exists() or d.read_bytes() != s.read_bytes():
                shutil.copy(s, d)


def write_if_changed(path: Path, text: str):
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    if path.exists() and path.read_text(encoding="utf-8") == text:
        return False
    path.write_text(text, encoding="utf-8")
    return True


def sources(root: Path, *patterns, exclude=()):
    """Source files under root matching the glob patterns, relative to root."""

    root = Path(root)
    rv = []
    for pat in patterns:
        for p in sorted(root.glob(pat)):
            rel = p.relative_to(root).as_posix()
            if any(Path(rel).match(e) or rel == e for e in exclude):
                continue
            rv.append(rel)
    return rv
