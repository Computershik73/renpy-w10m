"""libjpeg-turbo 1.5.3, the version renpy-build uses, without SIMD (its ARM
SIMD is GNU assembler, which armasm cannot read)."""

from .. import common, fetch, msvc

SOURCES = """
jcapimin.c jcapistd.c jccoefct.c jccolor.c jcdctmgr.c jchuff.c jcinit.c jcmainct.c jcmarker.c jcmaster.c
jcomapi.c jcparam.c jcphuff.c jcprepct.c jcsample.c jctrans.c jdapimin.c jdapistd.c jdatadst.c jdatasrc.c
jdcoefct.c jdcolor.c jddctmgr.c jdhuff.c jdinput.c jdmainct.c jdmarker.c jdmaster.c jdmerge.c jdphuff.c
jdpostct.c jdsample.c jdtrans.c jerror.c jfdctflt.c jfdctfst.c jfdctint.c jidctflt.c jidctfst.c jidctint.c
jidctred.c jquant1.c jquant2.c jutils.c jmemmgr.c jmemnobs.c jaricom.c jcarith.c jdarith.c jsimd_none.c
""".split()

JCONFIG = """\
#define JPEG_LIB_VERSION 62
#define LIBJPEG_TURBO_VERSION 1.5.3
#define LIBJPEG_TURBO_VERSION_NUMBER 1005003
#define C_ARITH_CODING_SUPPORTED
#define D_ARITH_CODING_SUPPORTED
#define MEM_SRCDST_SUPPORTED
#define BITS_IN_JSAMPLE 8
#define HAVE_UNSIGNED_CHAR
#define HAVE_UNSIGNED_SHORT
#undef __CHAR_UNSIGNED__
#define HAVE_STDDEF_H
#define HAVE_STDLIB_H
#undef NEED_BSD_STRINGS
#undef NEED_SYS_TYPES_H
#undef NEED_FAR_POINTERS
#undef INCOMPLETE_TYPES_BROKEN
#ifndef __RPCNDR_H__
typedef unsigned char boolean;
#endif
#define HAVE_BOOLEAN
#if !(defined(_BASETSD_H_) || defined(_BASETSD_H))
typedef short INT16;
typedef signed int INT32;
#endif
#define XMD_H
#ifdef JPEG_INTERNALS
#undef RIGHT_SHIFT_IS_UNSIGNED
#endif
"""

JCONFIGINT = """\
#define BUILD "renpy-w10m"
#define INLINE __inline
#define PACKAGE_NAME "libjpeg-turbo"
#define VERSION "1.5.3"
#define SIZEOF_SIZE_T 4
"""


def build():
    src = fetch.unpack("libjpeg-turbo")
    out = common.build_dir("libjpeg")

    common.write_if_changed(out / "jconfig.h", JCONFIG)
    common.write_if_changed(out / "jconfigint.h", JCONFIGINT)

    objs = msvc.compile(SOURCES, out, root=src, includes=[out, src], flags=["/wd4244", "/wd4267", "/wd4146"])
    msvc.archive(objs, common.prefix_lib() / "jpeg.lib")
    common.install_headers(src, ["jpeglib.h", "jmorecfg.h", "jerror.h"])
    common.install_headers(out, ["jconfig.h"])
