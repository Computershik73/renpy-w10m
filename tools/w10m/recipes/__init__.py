"""The build steps, one module per library.

Each recipe module defines build(), which builds the library into
work/build/<name> and installs its headers and static library into
work/prefix, and may define DEPENDS, the recipes it needs first.
"""

import importlib

ORDER = [
    "zlib",
    "bzip2",
    "python",
    "libpng",
    "libjpeg",
    "libwebp",
    "freetype",
    "harfbuzz",
    "fribidi",
    "brotli",
    "ffmpeg",
    "angle",
    "sdl3",
    "sdl3_image",
    "assimp",
    "renpy",
    "stdlib",
    "shell",
    "appx",
]

# Steps that are run only when named.
EXTRA = ["probe", "sdlprobe"]


def get(name):
    return importlib.import_module(f"{__name__}.{name}")
