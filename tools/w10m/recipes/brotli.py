"""Brotli 1.1: the decoder (FreeType's WOFF2 fonts) and the encoder, which
Ren'Py's _brotli module wraps as well."""

from .. import common, fetch, msvc


def build():
    src = fetch.unpack("brotli")
    out = common.build_dir("brotli")

    sources = common.sources(src, "c/common/*.c", "c/dec/*.c", "c/enc/*.c")
    objs = msvc.compile(sources, out, root=src, includes=[src / "c" / "include"], flags=["/wd4244", "/wd4267"])
    msvc.archive(objs, common.prefix_lib() / "brotli.lib")
    common.install_tree(src / "c" / "include", common.prefix_include())
