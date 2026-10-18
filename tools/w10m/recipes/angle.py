"""ANGLE for the Windows Store (NuGet ANGLE.WindowsStore 2.1.13).

Microsoft's build of ANGLE for UWP: EGL on a CoreWindow or SwapChainPanel,
OpenGL ES 2 and 3 on Direct3D 11 down to feature level 9_3, compiled with
MSVC for ARM. Nothing is built here; the DLLs go into the package as they
are, with their imports of the _app C++ runtime pointed at the plain-named
copy the package carries (appx.rewrite_crt_imports).
"""

from .. import fetch


def build():
    fetch.unpack("angle")
