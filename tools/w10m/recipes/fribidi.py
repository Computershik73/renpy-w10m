"""GNU FriBidi 1.0.7, static. The release tarball carries the generated
Unicode tables, so only the two configuration headers are written here."""

from .. import common, fetch, msvc

FRIBIDI_CONFIG = """\
#ifndef FRIBIDI_CONFIG_H
#define FRIBIDI_CONFIG_H

#define FRIBIDI "fribidi"
#define FRIBIDI_NAME "GNU FriBidi"
#define FRIBIDI_BUGREPORT "https://github.com/fribidi/fribidi/issues/new"

#define FRIBIDI_VERSION "1.0.7"
#define FRIBIDI_MAJOR_VERSION 1
#define FRIBIDI_MINOR_VERSION 0
#define FRIBIDI_MICRO_VERSION 7
#define FRIBIDI_INTERFACE_VERSION 4
#define FRIBIDI_INTERFACE_VERSION_STRING "4"

#define FRIBIDI_SIZEOF_INT 4

#define FRIBIDI_BUILT_WITH_MSVC 1
/* A static library: no dllimport for whoever includes the headers. */
#ifndef FRIBIDI_STATIC
#define FRIBIDI_STATIC 1
#endif

#endif
"""

CONFIG = """\
#define HAVE_STDLIB_H 1
#define HAVE_STRING_H 1
#define HAVE_MEMORY_H 1
#define HAVE_STRINGIZE 1
#define STDC_HEADERS 1
"""

HEADERS = """
fribidi.h fribidi-arabic.h fribidi-begindecls.h fribidi-bidi.h fribidi-bidi-types.h fribidi-bidi-types-list.h
fribidi-brackets.h fribidi-char-sets.h fribidi-char-sets-list.h fribidi-common.h fribidi-deprecated.h
fribidi-enddecls.h fribidi-flags.h fribidi-joining.h fribidi-joining-types.h fribidi-joining-types-list.h
fribidi-mirroring.h fribidi-shape.h fribidi-types.h fribidi-unicode.h fribidi-unicode-version.h
""".split()


def build():
    src = fetch.unpack("fribidi")
    out = common.build_dir("fribidi")

    common.write_if_changed(out / "fribidi-config.h", FRIBIDI_CONFIG)
    common.write_if_changed(out / "config.h", CONFIG)

    sources = common.sources(src, "lib/*.c")
    objs = msvc.compile(
        sources,
        out,
        root=src,
        includes=[out, src / "lib"],
        defines=["HAVE_CONFIG_H", "FRIBIDI_ENTRY=extern"],
        flags=["/wd4244", "/wd4267"],
    )
    msvc.archive(objs, common.prefix_lib() / "fribidi.lib")

    dest = common.prefix_include() / "fribidi"
    common.install_headers(src / "lib", HEADERS, dest)
    common.install_headers(out, ["fribidi-config.h"], dest)
