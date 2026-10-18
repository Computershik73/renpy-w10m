"""FreeType 2.13.3, configured as renpy-build configures it: HarfBuzz for the
auto-hinter, zlib, libpng (colour bitmap fonts), Brotli (WOFF2), and the
OpenType validator Ren'Py's GSUB code uses (renpy-build's
freetype-otvalid.diff)."""

from .. import common, fetch, msvc

DEPENDS = ["zlib", "libpng", "brotli"]

SOURCES = """
src/autofit/autofit.c src/base/ftbase.c src/base/ftbbox.c src/base/ftbdf.c src/base/ftbitmap.c src/base/ftcid.c
src/base/ftfstype.c src/base/ftgasp.c src/base/ftglyph.c src/base/ftgxval.c src/base/ftinit.c src/base/ftmm.c
src/base/ftotval.c src/base/ftpatent.c src/base/ftpfr.c src/base/ftstroke.c src/base/ftsynth.c src/base/fttype1.c
src/base/ftwinfnt.c src/base/ftsystem.c src/base/ftdebug.c src/bdf/bdf.c src/cache/ftcache.c src/cff/cff.c
src/cid/type1cid.c src/gzip/ftgzip.c src/lzw/ftlzw.c src/pcf/pcf.c src/pfr/pfr.c src/psaux/psaux.c
src/pshinter/pshinter.c src/psnames/psmodule.c src/raster/raster.c src/sfnt/sfnt.c src/smooth/smooth.c
src/sdf/sdf.c src/svg/svg.c src/truetype/truetype.c src/type1/type1.c src/type42/type42.c src/winfonts/winfnt.c
src/otvalid/otvalid.c
""".split()

MODULES = """\
FT_USE_MODULE( FT_Module_Class, autofit_module_class )
FT_USE_MODULE( FT_Driver_ClassRec, tt_driver_class )
FT_USE_MODULE( FT_Driver_ClassRec, t1_driver_class )
FT_USE_MODULE( FT_Driver_ClassRec, cff_driver_class )
FT_USE_MODULE( FT_Driver_ClassRec, t1cid_driver_class )
FT_USE_MODULE( FT_Driver_ClassRec, pfr_driver_class )
FT_USE_MODULE( FT_Driver_ClassRec, t42_driver_class )
FT_USE_MODULE( FT_Driver_ClassRec, winfnt_driver_class )
FT_USE_MODULE( FT_Driver_ClassRec, pcf_driver_class )
FT_USE_MODULE( FT_Driver_ClassRec, bdf_driver_class )
FT_USE_MODULE( FT_Module_Class, psaux_module_class )
FT_USE_MODULE( FT_Module_Class, psnames_module_class )
FT_USE_MODULE( FT_Module_Class, pshinter_module_class )
FT_USE_MODULE( FT_Module_Class, sfnt_module_class )
FT_USE_MODULE( FT_Renderer_Class, ft_smooth_renderer_class )
FT_USE_MODULE( FT_Renderer_Class, ft_raster1_renderer_class )
FT_USE_MODULE( FT_Renderer_Class, ft_sdf_renderer_class )
FT_USE_MODULE( FT_Renderer_Class, ft_bitmap_sdf_renderer_class )
FT_USE_MODULE( FT_Renderer_Class, ft_svg_renderer_class )
FT_USE_MODULE( FT_Module_Class, otv_module_class )
"""


def build():
    src = fetch.unpack("freetype")
    hb = fetch.unpack("harfbuzz")
    out = common.build_dir("freetype")
    inc = common.prefix_include()

    common.write_if_changed(out / "ftmodule-w10m.h", MODULES)

    defines = [
        "FT2_BUILD_LIBRARY",
        "FT_CONFIG_MODULES_H=<ftmodule-w10m.h>",
        "FT_CONFIG_OPTION_SYSTEM_ZLIB",
        "FT_CONFIG_OPTION_USE_PNG",
        "FT_CONFIG_OPTION_USE_HARFBUZZ",
        "FT_CONFIG_OPTION_USE_BROTLI",
    ]

    objs = msvc.compile(
        SOURCES,
        out,
        root=src,
        includes=[out, src / "include", inc, hb / "src"],
        defines=defines,
        flags=["/wd4244", "/wd4267", "/wd4312"],
    )
    msvc.archive(objs, common.prefix_lib() / "freetype.lib")

    # Installed as freetype2/, where pkg-config would point.
    common.install_tree(src / "include", inc / "freetype2")
    common.install_headers(out, ["ftmodule-w10m.h"], inc / "freetype2")


def compile_flags():
    """What code that includes FreeType's headers needs on its command line."""

    return ["/DFT_CONFIG_MODULES_H=<ftmodule-w10m.h>"]
