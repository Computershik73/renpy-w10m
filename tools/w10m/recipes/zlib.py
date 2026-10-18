from .. import common, fetch, msvc

SOURCES = [
    "adler32.c",
    "compress.c",
    "crc32.c",
    "deflate.c",
    "gzclose.c",
    "gzlib.c",
    "gzread.c",
    "gzwrite.c",
    "infback.c",
    "inffast.c",
    "inflate.c",
    "inftrees.c",
    "trees.c",
    "uncompr.c",
    "zutil.c",
]


def build():
    src = fetch.unpack("zlib")
    out = common.build_dir("zlib")

    objs = msvc.compile(SOURCES, out, root=src, includes=[src], flags=["/wd4267", "/wd4244"])
    msvc.archive(objs, common.prefix_lib() / "zlib.lib")
    common.install_headers(src, ["zlib.h", "zconf.h"])
