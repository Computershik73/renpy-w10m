"""Ren'Py's native modules, built in, the way renpy-build builds them for
its static platforms (tasks/librenpy.py).

setup.py generate turns the .pyx files into C (tmp/gen) and lists every
module with its sources in src/Setup; each source is compiled once, with
PyInit_<last part> renamed to PyInit_<whole dotted name> so that, say,
renpy.display.render and renpy.gl2.gl2draw cannot clash, and inittab.c
hands the whole list to PyImport_ExtendInittab.

renpy.tfd (tinyfiledialogs: USER32 and the shell's file dialogs) is left
out; Ren'Py imports it only if it is there.
"""

import os
import subprocess
import sys
from pathlib import Path

from .. import common, config, msvc
from . import freetype

DEPENDS = ["python", "sdl3", "sdl3_image", "libpng", "freetype", "harfbuzz", "fribidi", "ffmpeg", "assimp"]

INITTAB = """\
#include "Python.h"

{decls}

static struct _inittab renpy_inittab[] = {{
{entries}
    {{ NULL, NULL }},
}};

void init_librenpy(void) {{
    PyImport_ExtendInittab(renpy_inittab);
}}
"""


def generate(renpy: Path):
    """setup.py generate, in the host environment: Cython for every .pyx."""

    env = dict(os.environ)
    env.pop("RENPY_CYTHON_CACHE_DIR", None)
    msvc.say("    cython (setup.py generate)")
    p = subprocess.run(
        [sys.executable, "setup.py", "generate"], cwd=renpy, env=env, stdout=subprocess.PIPE, stderr=subprocess.STDOUT
    )
    out = p.stdout.decode("utf-8", "replace")
    if p.returncode:
        print(out[-4000:])
        raise msvc.BuildError("setup.py generate failed")


def read_setup(path: Path):
    """[(module, [sources relative to src/])]"""

    rv = []
    for line in path.read_text(encoding="utf-8").splitlines():
        line = line.partition("#")[0].strip()
        if not line:
            continue
        module, *sources = line.split()
        rv.append((module, sources))
    return rv


def build():
    renpy = config.RENPY
    out = common.build_dir("renpy")
    inc = common.prefix_include()

    generate(renpy)

    src = renpy / "src"
    modules = read_setup(src / "Setup")

    includes = [
        src,
        renpy / "tmp" / "gen",
        inc / "python3.12",
        inc,
        inc / "freetype2",
        inc / "harfbuzz",
        inc / "fribidi",
    ]

    sources = []
    per_file = {}
    seen = set()
    for module, files in modules:
        mangled = module.replace(".", "_")
        short = module.rpartition(".")[2]
        for f in files:
            path = (src / f).resolve()
            if path in seen:
                continue
            seen.add(path)
            sources.append(str(path))
            per_file[str(path)] = [f"/DPyInit_{short}=PyInit_{mangled}"]

    objs = msvc.compile(
        sources,
        out / "obj",
        root=renpy,
        includes=includes,
        # SDL_MAIN_HANDLED: renpy.pygame.display includes SDL_main.h, which
        # would otherwise bring a WinMain of its own; the shell has the entry
        # point.
        defines=["Py_NO_ENABLE_SHARED", "SDL_MAIN_HANDLED"],
        per_file=per_file,
        flags=freetype.compile_flags() + ["/wd4244", "/wd4267", "/wd4018", "/wd4101", "/wd4146", "/wd4005", "/bigobj"],
    )

    decls = "\n".join(f"PyMODINIT_FUNC PyInit_{m.replace('.', '_')}(void);" for m, _ in modules)
    entries = "\n".join(f'    {{ "{m}", PyInit_{m.replace(".", "_")} }},' for m, _ in modules)
    common.write_if_changed(out / "inittab.c", INITTAB.format(decls=decls, entries=entries))
    objs += msvc.compile([out / "inittab.c"], out / "obj", includes=includes, defines=["Py_NO_ENABLE_SHARED"])

    msvc.archive(objs, common.prefix_lib() / "renpy.lib")
