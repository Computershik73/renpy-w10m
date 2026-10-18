"""RenPy.exe: the shell (app/RenPyW10m/shell.cpp), linked with Ren'Py's
native modules, CPython and every library under them into one executable."""

from .. import common, config, msvc
from .probe import SYSTEM_LIBS, system_link_flags

DEPENDS = ["renpy"]

# In the order of who needs whom; link.exe searches them all anyway.
LIBS = """
renpy.lib python312.lib SDL3_image.lib SDL3.lib
avformat.lib avcodec.lib swscale.lib swresample.lib avutil.lib
assimp.lib freetype.lib harfbuzz.lib fribidi.lib brotli.lib
png.lib jpeg.lib webp.lib zlib.lib bz2.lib libEGL.lib
""".split()


def build():
    here = config.ROOT / "app" / "RenPyW10m"
    out = common.build_dir("shell")
    inc = common.prefix_include()
    lib = common.prefix_lib()

    objs = msvc.compile(
        [here / "shell.cpp", here / "importer.cpp"],
        out,
        includes=[inc / "python3.12", inc],
        defines=["Py_NO_ENABLE_SHARED", "UNICODE", "_UNICODE", "NOMINMAX"],
        # C++20 for C++/WinRT's coroutines (the importer's co_await).
        cxxflags=["/bigobj", "/std:c++20"],
    )

    exe = msvc.link(
        objs,
        out / "RenPy.exe",
        libs=[lib / l for l in LIBS] + SYSTEM_LIBS,
        flags=[
            "/SUBSYSTEM:WINDOWS,10.0",
            "/ENTRY:wWinMainCRTStartup",
            # The interpreter and Ren'Py recurse deeply (the script parser,
            # pickling a save); the default 1 MB is a desktop's.
            "/STACK:8388608",
            *system_link_flags(),
        ],
    )
    (out / "imports.txt").write_text("\n".join(msvc.imports(exe)))
