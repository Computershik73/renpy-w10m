"""SDL3_image 3.4.0 with libpng, libjpeg-turbo and libwebp, as renpy-build
configures it (no stb backend, no AVIF yet)."""

from .. import common, fetch, msvc

DEPENDS = ["sdl3", "libpng", "libjpeg", "libwebp"]

SOURCES = """
IMG.c IMG_ani.c IMG_anim_decoder.c IMG_anim_encoder.c IMG_avif.c IMG_bmp.c IMG_gif.c IMG_gpu.c IMG_jpg.c
IMG_jxl.c IMG_lbm.c IMG_libpng.c IMG_pcx.c IMG_png.c IMG_pnm.c IMG_qoi.c IMG_stb.c IMG_svg.c IMG_tga.c
IMG_tif.c IMG_webp.c IMG_xcf.c IMG_xpm.c IMG_xv.c xmlman.c
""".split()

DEFINES = """
BUILD_SDL SDL_BUILD_MAJOR_VERSION=3 SDL_BUILD_MINOR_VERSION=4 SDL_BUILD_MICRO_VERSION=0
LOAD_ANI LOAD_BMP LOAD_GIF LOAD_JPG LOAD_LBM LOAD_PCX LOAD_PNG LOAD_PNM LOAD_QOI LOAD_SVG LOAD_TGA LOAD_WEBP
LOAD_XCF LOAD_XPM LOAD_XV SDL_IMAGE_LIBPNG SAVE_PNG=1 SAVE_JPG=1 SAVE_WEBP=0 SAVE_GIF=0 SAVE_AVIF=0 SAVE_ANI=0
""".split()


def build():
    src = fetch.unpack("sdl3_image")
    out = common.build_dir("sdl3_image")
    inc = common.prefix_include()

    objs = msvc.compile(
        [f"src/{s}" for s in SOURCES],
        out,
        root=src,
        includes=[src / "include", src / "src", inc],
        defines=DEFINES,
        flags=["/wd4244", "/wd4267", "/wd4018"],
    )
    msvc.archive(objs, common.prefix_lib() / "SDL3_image.lib")
    common.install_tree(src / "include" / "SDL3_image", inc / "SDL3_image")
