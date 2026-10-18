"""test/PyProbe: the embedded Python alone, in a package of its own."""

import os
import re
import shutil
from pathlib import Path

from .. import appx, assets, common, config, msvc, package, stdlib

DEPENDS = ["python"]

# Desktop import libraries the CRT and the SDK headers ask for by name. In
# the app container everything comes from the OneCore umbrella libraries
# instead, which name the api-set DLLs the phone really has.
NODEFAULTLIB = [
    "kernel32.lib",
    "user32.lib",
    "advapi32.lib",
    "ole32.lib",
    "oleaut32.lib",
    "shell32.lib",
    "ws2_32.lib",
    "iphlpapi.lib",
    "version.lib",
    "bcrypt.lib",
    "pathcch.lib",
    "shlwapi.lib",
]

SYSTEM_LIBS = ["WindowsApp.lib", "OneCoreUap.lib"]


def system_link_flags():
    return [f"/NODEFAULTLIB:{l}" for l in NODEFAULTLIB]


def build():
    here = config.ROOT / "test" / "PyProbe"
    out = common.build_dir("probe")
    stage = config.STAGE / "probe"
    inc = common.prefix_include()

    objs = msvc.compile(
        [here / "App.cpp"],
        out,
        includes=[inc / "python3.12"],
        defines=["Py_NO_ENABLE_SHARED", "UNICODE", "_UNICODE", "NOMINMAX"],
        cxxflags=["/bigobj"],
    )

    if stage.exists():
        shutil.rmtree(stage)
    stage.mkdir(parents=True)

    lib = common.prefix_lib()
    msvc.link(
        objs,
        stage / "PyProbe.exe",
        libs=[lib / "python312.lib", lib / "zlib.lib", lib / "bz2.lib", *SYSTEM_LIBS],
        flags=["/SUBSYSTEM:WINDOWS,10.0", "/ENTRY:wWinMainCRTStartup", *system_link_flags()],
    )
    for f in ("PyProbe.pdb", "PyProbe.map"):
        shutil.move(stage / f, out / f)

    (out / "imports.txt").write_text("\n".join(msvc.imports(stage / "PyProbe.exe")))

    stdlib.stage(stage / "lib" / "python3.12")
    stdlib.compile_tree(here, stage / "lib" / "python3.12", exclude_files={"App.cpp"})

    build_number = int((out / "build-number.txt").read_text()) + 1 if (out / "build-number.txt").exists() else 1
    (out / "build-number.txt").write_text(str(build_number))
    manifest = (here / "AppxManifest.xml").read_text(encoding="utf-8")
    manifest = re.sub(r'(<Identity[^>]*Version=")[0-9.]+"', rf'\g<1>1.0.0.{build_number}"', manifest)
    (stage / "AppxManifest.xml").write_text(manifest, encoding="utf-8")

    package.stage_angle(stage)

    # The functions other executables import, for the probe to look up on
    # the phone (App.cpp): RENPY_W10M_CHECK_IMPORTS names them, separated
    # by semicolons; by default, the SDL probe's and the game's.
    wanted = os.environ.get("RENPY_W10M_CHECK_IMPORTS")
    candidates = wanted.split(";") if wanted else [
        config.BUILD / "sdlprobe" / "SdlProbe.exe",
        config.BUILD / "shell" / "RenPy.exe",
    ]
    lines = set()
    for exe in candidates:
        if exe and Path(exe).exists():
            lines.update(f"{dll}!{fn}" for dll, fn in msvc.import_functions(exe))
    (stage / "imports.txt").write_text("\n".join(sorted(lines)) + "\n")

    assets.make(stage / "Assets")
    appx.stage_crt(stage)
    appx.make_pri(stage, out / "pri")

    pkg = config.OUT / f"PyProbe_1.0.0.{build_number}_ARM.appx"
    appx.pack(stage, pkg)
    appx.sign(pkg, appx.publisher_of(stage / "AppxManifest.xml"))
    print(f"    PACKAGE: {pkg} ({pkg.stat().st_size // 1024} KB)")
