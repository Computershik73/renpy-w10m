"""Locations and versions shared by every build step.

Every location has a default and can be overridden from the environment:

    RENPY_W10M_WORK      sources, objects and the staged package     (work/)
    RENPY_W10M_RENPY     the Ren'Py tree to build                    (engine/renpy)
    RENPY_W10M_VC        MSVC toolset with the ARM32 tools           (newest under VS 2022)
    RENPY_W10M_SDK       Windows Kits 10                             (C:/Program Files (x86)/Windows Kits/10)
    RENPY_W10M_SDK_VERSION  SDK for headers and tools                (10.0.22621.0)
    RENPY_W10M_SDK_LIB   SDK the binaries link against               (10.0.15063.0: Windows 10 Mobile 1703)
    RENPY_W10M_JOBS      parallel compile jobs                       (all CPUs)
    RENPY_W10M_PFX       signing certificate                         (../gecko-w10m/app/GeckoW10m/Gecko.pfx)

The SDK the binaries link against decides which api-set DLLs they import. A
function a newer SDK maps to an api-set the phone does not carry stops the
loader from starting the whole package, so the libraries are pinned to the
oldest OS the package should start on, while the headers stay new.
"""

import glob
import os
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
WORK = Path(os.environ.get("RENPY_W10M_WORK", ROOT / "work"))
TARS = WORK / "tars"
SRC = WORK / "src"
BUILD = WORK / "build"
PREFIX = WORK / "prefix"
STAGE = WORK / "stage"
OUT = WORK / "out"

RENPY = Path(os.environ.get("RENPY_W10M_RENPY", ROOT / "engine" / "renpy"))

SDK = Path(os.environ.get("RENPY_W10M_SDK", "C:/Program Files (x86)/Windows Kits/10"))
SDK_VERSION = os.environ.get("RENPY_W10M_SDK_VERSION", "10.0.22621.0")
SDK_LIB = os.environ.get("RENPY_W10M_SDK_LIB", "10.0.15063.0")

JOBS = int(os.environ.get("RENPY_W10M_JOBS", os.cpu_count() or 4))

PFX = Path(os.environ.get("RENPY_W10M_PFX", ROOT.parent / "gecko-w10m" / "app" / "GeckoW10m" / "Gecko.pfx"))
PFX_PASSWORD = os.environ.get("RENPY_W10M_PFX_PASSWORD", "gecko_w10m")

# The VCLibs framework package: the ARM32 C++ runtime built for the app
# container, which the package carries under the plain DLL names.
VCLIBS = Path(
    "C:/Program Files (x86)/Microsoft SDKs/Windows Kits/10/ExtensionSDKs/"
    "Microsoft.VCLibs/14.0/Appx/Retail/ARM/Microsoft.VCLibs.arm.14.00.appx"
)


def find_vc() -> Path:
    vc = os.environ.get("RENPY_W10M_VC")
    if vc:
        return Path(vc)

    # VS 2022 17.14 is the last release with the ARM32 tools; the newest
    # toolset that still has them wins.
    found = sorted(glob.glob("C:/Program Files/Microsoft Visual Studio/2022/*/VC/Tools/MSVC/*/bin/Hostx64/arm/cl.exe"))
    if not found:
        raise SystemExit("No MSVC toolset with ARM32 tools found; install 'MSVC v143 ARM build tools' or set RENPY_W10M_VC.")

    return Path(found[-1]).parents[3]


VC = find_vc()
