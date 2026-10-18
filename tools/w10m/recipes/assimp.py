"""Assimp 5.4.3 with the glTF and STL importers only, as renpy-build builds
it for renpy.gl2.assimp (Ren'Py imports that module at startup)."""

import shutil

from .. import common, config, fetch, msvc

DEPENDS = ["zlib"]


def build():
    src = fetch.unpack("assimp")
    out = common.build_dir("assimp")
    inc = common.prefix_include()
    lib = common.prefix_lib()

    msvc.cmake(
        src,
        out,
        options=[
            "-DCMAKE_CXX_STANDARD=17",
            "-DBUILD_SHARED_LIBS=OFF",
            "-DASSIMP_NO_EXPORT=ON",
            "-DASSIMP_BUILD_TESTS=OFF",
            "-DASSIMP_BUILD_ASSIMP_TOOLS=OFF",
            "-DASSIMP_BUILD_SAMPLES=OFF",
            "-DASSIMP_BUILD_ZLIB=OFF",
            f"-DZLIB_INCLUDE_DIR={inc.as_posix()}",
            f"-DZLIB_LIBRARY={(lib / 'zlib.lib').as_posix()}",
            "-DASSIMP_BUILD_ALL_IMPORTERS_BY_DEFAULT=OFF",
            "-DASSIMP_BUILD_GLTF_IMPORTER=ON",
            "-DASSIMP_BUILD_STL_IMPORTER=ON",
            "-DASSIMP_INSTALL=OFF",
            "-DASSIMP_INSTALL_PDB=OFF",
            "-DASSIMP_WARNINGS_AS_ERRORS=OFF",
            "-DASSIMP_INJECT_DEBUG_POSTFIX=OFF",
            "-DASSIMP_DOUBLE_PRECISION=OFF",
            "-DASSIMP_IGNORE_GIT_HASH=ON",
        ],
        cflags=["/wd4244", "/wd4267", "/wd4996", "/bigobj"],
    )

    built = list(out.rglob("assimp*.lib"))
    if not built:
        raise msvc.BuildError("assimp built no library")
    shutil.copy(built[0], lib / "assimp.lib")

    common.install_tree(src / "include" / "assimp", inc / "assimp", patterns=("*.h", "*.hpp", "*.inl"))
    common.install_tree(out / "include" / "assimp", inc / "assimp", patterns=("*.h", "*.hpp", "*.inl"))
