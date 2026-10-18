"""libpng 1.6, with its NEON filters (intrinsics: armasm cannot read the .S)."""

import shutil

from .. import common, fetch, msvc

DEPENDS = ["zlib"]


def build():
    src = fetch.unpack("libpng")
    out = common.build_dir("libpng")
    inc = common.prefix_include()

    conf = out / "pnglibconf.h"
    if not conf.exists():
        shutil.copy(src / "scripts" / "pnglibconf.h.prebuilt", conf)

    sources = common.sources(src, "png*.c", exclude=["pngtest.c"]) + [
        "arm/arm_init.c",
        "arm/filter_neon_intrinsics.c",
        "arm/palette_neon_intrinsics.c",
    ]

    objs = msvc.compile(
        sources,
        out,
        root=src,
        includes=[out, src, inc],
        # MSVC defines no __ARM_NEON__, so libpng is told: NEON always, by
        # intrinsics. Every Windows on ARM processor has NEON.
        defines=["PNG_ARM_NEON_OPT=2", "PNG_ARM_NEON_IMPLEMENTATION=1"],
        flags=["/wd4244", "/wd4267"],
    )
    msvc.archive(objs, common.prefix_lib() / "png.lib")
    common.install_headers(src, ["png.h", "pngconf.h"])
    common.install_headers(out, ["pnglibconf.h"])
