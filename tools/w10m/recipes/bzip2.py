from .. import common, fetch, msvc

SOURCES = ["blocksort.c", "huffman.c", "crctable.c", "randtable.c", "compress.c", "decompress.c", "bzlib.c"]


def build():
    src = fetch.unpack("bzip2")
    out = common.build_dir("bzip2")

    objs = msvc.compile(SOURCES, out, root=src, includes=[src], flags=["/wd4267", "/wd4244"])
    msvc.archive(objs, common.prefix_lib() / "bz2.lib")
    common.install_headers(src, ["bzlib.h"])
