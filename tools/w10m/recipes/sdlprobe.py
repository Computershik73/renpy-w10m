"""test/SdlProbe: SDL 3 and ANGLE alone, in a package of their own."""

import shutil

from .. import common, config, msvc, package
from .probe import SYSTEM_LIBS, system_link_flags

DEPENDS = ["sdl3"]


def build():
    here = config.ROOT / "test" / "SdlProbe"
    out = common.build_dir("sdlprobe")
    stage = config.STAGE / "sdlprobe"
    inc = common.prefix_include()
    lib = common.prefix_lib()

    objs = msvc.compile([here / "main.cpp"], out, includes=[inc], defines=["UNICODE", "_UNICODE", "NOMINMAX"])

    if stage.exists():
        shutil.rmtree(stage)
    stage.mkdir(parents=True)

    exe = msvc.link(
        objs,
        out / "SdlProbe.exe",
        libs=[lib / "SDL3.lib", lib / "libEGL.lib", *SYSTEM_LIBS, "delayimp.lib"],
        flags=[
            "/SUBSYSTEM:WINDOWS,10.0",
            "/ENTRY:wWinMainCRTStartup",
            "/DELAYLOAD:libEGL.dll",
            *system_link_flags(),
        ],
    )
    shutil.copy(exe, stage / exe.name)
    (out / "imports.txt").write_text("\n".join(msvc.imports(exe)))

    package.stage_angle(stage)
    package.make(stage, here / "AppxManifest.xml", "1.0.0", out / "build-number.txt", "SdlProbe", out)
