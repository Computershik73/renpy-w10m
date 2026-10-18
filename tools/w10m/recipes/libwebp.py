"""libwebp 1.6: the decoder, demux and mux, with the NEON code paths."""

from .. import common, fetch, msvc


def build():
    src = fetch.unpack("libwebp")
    out = common.build_dir("libwebp")

    sources = common.sources(
        src,
        "src/dec/*.c",
        "src/demux/*.c",
        "src/mux/*.c",
        "src/utils/*.c",
        "src/dsp/*.c",
        "src/enc/*.c",
        "sharpyuv/*.c",
        exclude=["*_sse2.c", "*_sse41.c", "*_mips32.c", "*_mips_dsp_r2.c", "*_msa.c"],
    )

    objs = msvc.compile(
        sources,
        out,
        root=src,
        includes=[src, src / "src"],
        # cpu.h only looks for GCC's __ARM_NEON__; MSVC targets on ARM always
        # have NEON, and the intrinsics are the same.
        defines=["WEBP_USE_NEON", "WEBP_HAVE_NEON", "WEBP_USE_THREAD"],
        flags=["/wd4244", "/wd4267", "/wd4018"],
    )
    msvc.archive(objs, common.prefix_lib() / "webp.lib")
    common.install_headers(
        src / "src" / "webp",
        ["decode.h", "encode.h", "demux.h", "mux.h", "mux_types.h", "types.h"],
        common.prefix_include() / "webp",
    )
