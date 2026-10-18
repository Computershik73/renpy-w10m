"""Downloads and unpacks the third-party sources, at pinned versions.

The versions are the ones renpy-build uses for the same Ren'Py, so the port
runs on what the desktop and mobile builds run on. A checkout of renpy-build
next to the work tree (work/src/renpy-build) is used as a local cache of the
tarballs it carries.
"""

import os
import shutil
import subprocess
import tarfile
import urllib.request
import zipfile
from pathlib import Path

from . import config

PACKAGES = {
    "python": (
        "Python-3.12.8",
        "https://www.python.org/ftp/python/3.12.8/Python-3.12.8.tar.xz",
    ),
    "zlib": ("zlib-1.3.1", "https://zlib.net/fossils/zlib-1.3.1.tar.gz"),
    "bzip2": ("bzip2-1.0.8", "https://sourceware.org/pub/bzip2/bzip2-1.0.8.tar.gz"),
    "libpng": ("libpng-1.6.43", "https://download.sourceforge.net/libpng/libpng-1.6.43.tar.gz"),
    "libjpeg-turbo": (
        "libjpeg-turbo-1.5.3",
        "https://download.sourceforge.net/libjpeg-turbo/libjpeg-turbo-1.5.3.tar.gz",
    ),
    "libwebp": (
        "libwebp-1.6.0",
        "https://storage.googleapis.com/downloads.webmproject.org/releases/webp/libwebp-1.6.0.tar.gz",
    ),
    "freetype": ("freetype-2.13.3", "https://download.savannah.gnu.org/releases/freetype/freetype-2.13.3.tar.gz"),
    "harfbuzz": ("harfbuzz-8.0.1", "https://github.com/harfbuzz/harfbuzz/releases/download/8.0.1/harfbuzz-8.0.1.tar.xz"),
    "fribidi": ("fribidi-1.0.7", "https://github.com/fribidi/fribidi/releases/download/v1.0.7/fribidi-1.0.7.tar.bz2"),
    "brotli": ("brotli-1.1.0", "https://github.com/google/brotli/archive/refs/tags/v1.1.0.tar.gz"),
    "ffmpeg": ("ffmpeg-4.3.1", "https://ffmpeg.org/releases/ffmpeg-4.3.1.tar.gz"),
    "assimp": ("assimp-5.4.3", "https://github.com/assimp/assimp/archive/refs/tags/v5.4.3.tar.gz"),
    "sdl3": ("SDL3-3.4.8", "https://github.com/libsdl-org/SDL/releases/download/release-3.4.8/SDL3-3.4.8.tar.gz"),
    "sdl3_image": (
        "SDL3_image-3.4.0",
        "https://github.com/libsdl-org/SDL_image/releases/download/release-3.4.0/SDL3_image-3.4.0.tar.gz",
    ),
    # ANGLE for the Windows Store, Microsoft's build of it for UWP: the
    # CoreWindow and SwapChainPanel EGL platforms, Direct3D 11 down to
    # feature level 9_3, compiled with MSVC for ARM.
    "angle": ("angle-2.1.13", "https://www.nuget.org/api/v2/package/ANGLE.WindowsStore/2.1.13"),
}

FILENAMES = {
    "brotli": "brotli-1.1.0.tar.gz",
    "assimp": "assimp-5.4.3.tar.gz",
    "angle": "ANGLE.WindowsStore.2.1.13.nupkg",
}


# Single files, used as they are.
FILES = {
    # FFmpeg's assembler preprocessor: GNU assembler syntax in, armasm's out.
    "gas-preprocessor": (
        "gas-preprocessor.pl",
        "https://raw.githubusercontent.com/FFmpeg/gas-preprocessor/master/gas-preprocessor.pl",
    ),
    # GNU make for MSYS2, which runs on Git for Windows' msys runtime.
    "msys-make": (
        "make-4.4.1-2-x86_64.pkg.tar.zst",
        "https://repo.msys2.org/msys/x86_64/make-4.4.1-2-x86_64.pkg.tar.zst",
    ),
}


def download(name: str) -> Path:
    fn, url = FILES[name]
    dest = config.TARS / fn
    if not dest.exists():
        config.TARS.mkdir(parents=True, exist_ok=True)
        print(f"    downloading {url}")
        req = urllib.request.Request(url, headers={"User-Agent": "renpy-w10m"})
        with urllib.request.urlopen(req, timeout=300) as r:
            dest.write_bytes(r.read())
    return dest


def tarball(name: str) -> Path:
    dirname, url = PACKAGES[name]
    fn = FILENAMES.get(name, url.rpartition("/")[2])
    dest = config.TARS / fn

    if dest.exists():
        return dest

    config.TARS.mkdir(parents=True, exist_ok=True)

    cache = config.SRC / "renpy-build" / "source" / fn
    if cache.exists():
        shutil.copy(cache, dest)
        return dest

    print(f"    downloading {url}")
    tmp = dest.with_suffix(dest.suffix + ".part")
    req = urllib.request.Request(url, headers={"User-Agent": "renpy-w10m"})
    with urllib.request.urlopen(req, timeout=300) as r, open(tmp, "wb") as f:
        shutil.copyfileobj(r, f)
    tmp.rename(dest)
    return dest


def unpack(name: str, force: bool = False) -> Path:
    """Unpacks a package into work/src and returns its directory."""

    dirname, _ = PACKAGES[name]
    dest = config.SRC / dirname
    stamp = dest / ".renpy-w10m-unpacked"

    if stamp.exists() and not force:
        return dest

    fn = tarball(name)
    if dest.exists():
        shutil.rmtree(dest)
    config.SRC.mkdir(parents=True, exist_ok=True)

    print(f"    unpacking {fn.name}")
    if fn.suffix == ".nupkg":
        dest.mkdir(parents=True)
        with zipfile.ZipFile(fn) as z:
            z.extractall(dest)
    else:
        with tarfile.open(fn) as t:
            top = {m.name.split("/")[0] for m in t.getmembers()}
            t.extractall(config.SRC, filter="fully_trusted")
        (top_name,) = top
        if top_name != dirname:
            (config.SRC / top_name).rename(dest)

    # Every unpacked tree is a git repository of its own: the release as the
    # commit tagged "pristine", then one commit per patch. Changing a
    # library is a commit in work/src/<tree>; tools/export-patches.py turns
    # the commits after "pristine" back into patches/<name>/.
    git(dest, "init", "-q")
    # Byte for byte, whatever the system's git does with line endings.
    git(dest, "config", "core.autocrlf", "false")
    git(dest, "config", "core.safecrlf", "false")
    (dest / ".git" / "info" / "exclude").write_text(stamp.name + "\n")
    git(dest, "add", "-A")
    git(dest, "commit", "-q", "-m", f"{dirname} as released")
    git(dest, "tag", "pristine")

    for p in patches(name):
        print(f"    patch {p.name}")
        if p.read_text(encoding="utf-8", errors="replace").startswith("From "):
            git(dest, "am", "-q", "--keep-cr", str(p))
        else:
            git(dest, "apply", "--whitespace=nowarn", "-p1", str(p))
            git(dest, "add", "-A", "-f")
            git(dest, "commit", "-q", "-m", p.stem)

    stamp.write_text("")
    return dest


def patches(name: str):
    d = config.ROOT / "patches" / name
    if not d.is_dir():
        return []
    return sorted(list(d.glob("*.patch")) + list(d.glob("*.diff")))


def git(cwd: Path, *args):
    env = dict(
        os.environ,
        GIT_AUTHOR_NAME="renpy-w10m",
        GIT_AUTHOR_EMAIL="renpy-w10m@localhost",
        GIT_COMMITTER_NAME="renpy-w10m",
        GIT_COMMITTER_EMAIL="renpy-w10m@localhost",
    )
    return subprocess.run(
        ["git", "-c", "core.autocrlf=false", "-c", "core.safecrlf=false", *args],
        cwd=cwd,
        check=True,
        env=env,
        stdout=subprocess.PIPE,
    ).stdout.decode("utf-8", "replace")
