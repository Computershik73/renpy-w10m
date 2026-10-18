"""SDL 3, with the Windows 10 Mobile platform of sdl3-w10m/.

The sources are those of SDL's own Visual C++ project, minus the desktop
back ends (USER32 windows, DirectInput, XInput, HID, the shell), plus the
w10m ones. The build configuration is sdl3-w10m's SDL_build_config_w10m.h,
which the include path puts in front of SDL's.
"""

import re

from .. import common, config, fetch, msvc

DEPENDS = ["angle"]

W10M = config.ROOT / "sdl3-w10m"

# Parts of the Visual C++ project this build does not compile: desktop back
# ends and the platform files the w10m sources replace.
EXCLUDE = [
    "src/core/windows/pch.c",
    "src/core/windows/pch_cpp.cpp",
    "src/core/windows/SDL_gameinput.cpp",
    "src/core/windows/SDL_hid.c",
    "src/core/windows/SDL_xinput.c",
    "src/main/windows/*",
    "src/filesystem/windows/SDL_sysfilesystem.c",
    "src/misc/windows/*",
    "src/misc/SDL_libusb.c",
    "src/locale/windows/*",
    "src/power/windows/*",
    "src/video/windows/*",
    "src/video/offscreen/*",
    "src/video/SDL_vulkan_utils.c",
    "src/video/yuv2rgb/yuv_rgb_sse.c",
    "src/video/yuv2rgb/yuv_rgb_lsx.c",
    "src/render/direct3d/*",
    "src/render/direct3d11/*",
    "src/render/direct3d12/*",
    "src/render/vulkan/*",
    "src/render/gpu/*",
    "src/render/opengl/*",
    "src/gpu/d3d12/*",
    "src/gpu/vulkan/*",
    "src/io/windows/*",
    "src/joystick/hidapi/*",
    "src/joystick/windows/*",
    "src/joystick/gdk/*",
    "src/haptic/windows/*",
    "src/haptic/hidapi/*",
    "src/dialog/windows/*",
    "src/process/windows/*",
    "src/tray/windows/*",
    "src/sensor/windows/*",
    "src/camera/mediafoundation/*",
    "src/storage/steam/*",
    "src/audio/directsound/*",
]

EXTRA = [
    "src/dialog/dummy/SDL_dummydialog.c",
    "src/process/dummy/SDL_dummyprocess.c",
    "src/tray/dummy/SDL_tray.c",
]

W10M_SOURCES = [
    "src/core/w10m/SDL_w10m_app.cpp",
    "src/video/w10m/SDL_w10mvideo.cpp",
    "src/filesystem/w10m/SDL_sysfilesystem.cpp",
    "src/locale/w10m/SDL_syslocale.cpp",
    "src/misc/w10m/SDL_sysurl.cpp",
]

W10M_HEADERS = [
    "src/core/w10m/SDL_w10m.h",
]


def project_sources(src):
    proj = (src / "VisualC" / "SDL" / "SDL.vcxproj").read_text(encoding="utf-8")
    rv = []
    for m in re.finditer(r'<ClCompile Include="([^"]+)"', proj):
        p = m.group(1).replace("\\", "/")
        p = re.sub(r"^(\.\./)+", "", p)
        rv.append(p)
    return rv


def excluded(path):
    for e in EXCLUDE:
        if e.endswith("/*"):
            if path.startswith(e[:-1]):
                return True
        elif path == e:
            return True
    return False


def build():
    src = fetch.unpack("sdl3")
    angle = fetch.unpack("angle")
    out = common.build_dir("sdl3")

    sources = [s for s in project_sources(src) if not excluded(s)] + EXTRA

    includes = [
        W10M / "include" / "override",
        W10M / "include" / "build_config",
        src / "include",
        src / "include" / "build_config",
        src / "src",
        src / "src" / "video" / "khronos",
    ]

    flags = [
        # SDL refuses the app partition outright ("Windows RT/UWP is no
        # longer supported"); see SDL_build_config_w10m.h.
        "/DWINAPI_FAMILY=WINAPI_FAMILY_DESKTOP_APP",
        "/wd4244",
        "/wd4267",
        "/wd4018",
        "/wd4090",
    ]

    # The w10m sources are written as part of SDL's tree (they include its
    # internal headers by relative path), so that is where they are put.
    for rel in W10M_SOURCES + W10M_HEADERS:
        text = (W10M / rel).read_text(encoding="utf-8")
        common.write_if_changed(src / rel, text)

    objs = msvc.compile(sources, out / "sdl", root=src, includes=includes, flags=flags)
    objs += msvc.compile(
        W10M_SOURCES,
        out / "sdl",
        root=src,
        includes=includes,
        flags=flags,
        # C++20, as the shell is: C++/WinRT picks its coroutine ABI by the
        # language version, and the two must match at link time.
        cxxflags=["/bigobj", "/permissive-", "/std:c++20"],
    )

    msvc.archive(objs, common.prefix_lib() / "SDL3.lib")

    inc = common.prefix_include()
    common.install_tree(src / "include" / "SDL3", inc / "SDL3")

    # ANGLE: headers and import libraries for whatever links GL directly,
    # the DLLs for the package.
    common.install_tree(angle / "Include", inc)
    lib = common.prefix_lib()
    for name in ("libEGL.lib", "libGLESv2.lib"):
        (lib / name).write_bytes((angle / "bin" / "UAP" / "ARM" / name).read_bytes())
