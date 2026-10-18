"""HarfBuzz 8.0.1, the amalgamated harfbuzz.cc, with FreeType.

Compiled for the app partition, where hb-blob maps files with
CreateFile2 and CreateFileMappingFromApp rather than the desktop calls.
"""

from .. import common, fetch, msvc

DEPENDS = ["freetype"]


def build():
    src = fetch.unpack("harfbuzz")
    out = common.build_dir("harfbuzz")
    inc = common.prefix_include()

    objs = msvc.compile(
        ["src/harfbuzz.cc"],
        out,
        root=src,
        includes=[src / "src", inc / "freetype2", inc],
        defines=["HAVE_FREETYPE", "HB_NO_MT=0", "FT_CONFIG_MODULES_H=<ftmodule-w10m.h>"],
        cxxflags=["/bigobj", "/wd4244", "/wd4267", "/wd4146", "/wd4018"],
    )
    msvc.archive(objs, common.prefix_lib() / "harfbuzz.lib")

    dest = inc / "harfbuzz"
    for h in (src / "src").glob("hb*.h"):
        common.install_headers(src / "src", [h.name], dest)
