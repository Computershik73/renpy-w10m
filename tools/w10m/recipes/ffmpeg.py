"""FFmpeg 4.3.1, the version and the codec list of renpy-build, built by
FFmpeg's own configure and make with the MSVC toolchain for 32-bit ARM.

The NEON assembly is GNU assembler; gas-preprocessor.pl turns it into
armasm's dialect on the fly, as FFmpeg's configure expects for MSVC on ARM.
configure is told the app partition (WINAPI_FAMILY_APP), which it knows
as "winrt": files through CreateFile2, no LoadLibrary, no console.

configure and make run in a POSIX shell: Git for Windows' bash, with
MSYS2's GNU make, which runs on Git's msys runtime (a native make for
Windows folds the case of file names and loses the .S sources). It is
fetched from MSYS2's repository into work/tools/msys-make the first time,
or named by RENPY_W10M_MAKE.
"""

import os
import re
import shutil
import subprocess
from pathlib import Path

from .. import common, config, fetch, msvc

DEPENDS = []

DEMUXERS = "au avi flac m4v matroska mov mp3 mpegps mpegts mpegtsraw mpegvideo ogg wav".split()
DECODERS = """
flac mp2 mp3 mp3on4 mpeg1video mpeg2video mpegvideo msmpeg4v1 msmpeg4v2 msmpeg4v3 mpeg4 pcm_dvd pcm_s16be
pcm_s16le pcm_s8 pcm_u16be pcm_u16le pcm_u8 theora vorbis opus vp3 vp8 vp9
""".split()
PARSERS = "mpegaudio mpegvideo mpeg4video vp3 vp8 vp9 opus vorbis flac".split()

LIBS = ["avformat", "avcodec", "swresample", "swscale", "avutil"]


def posix(p) -> str:
    """A Windows path as Git's bash spells it (/c/...)."""

    p = Path(p).resolve().as_posix()
    if len(p) > 1 and p[1] == ":":
        p = "/" + p[0].lower() + p[2:]
    return p


def find_bash():
    for c in (os.environ.get("RENPY_W10M_BASH"), "C:/Program Files/Git/bin/bash.exe", "C:/Program Files/Git/usr/bin/bash.exe"):
        if c and Path(c).exists():
            return c
    raise msvc.BuildError("Git for Windows' bash is needed for FFmpeg's configure (RENPY_W10M_BASH)")


def find_make():
    """MSYS2's make.exe; the package is .tar.zst, which needs Python 3.14's tarfile."""

    if os.environ.get("RENPY_W10M_MAKE"):
        return os.environ["RENPY_W10M_MAKE"]

    make = config.WORK / "tools" / "msys-make" / "make.exe"
    if make.exists():
        return str(make)

    pkg = fetch.download("msys-make")
    make.parent.mkdir(parents=True, exist_ok=True)
    script = (
        "import sys, tarfile; t = tarfile.open(sys.argv[1], 'r:zst'); "
        "open(sys.argv[2], 'wb').write(t.extractfile('usr/bin/make.exe').read())"
    )
    for py in (["py", "-3.14"], ["py", "-3.15"]):
        try:
            subprocess.run([*py, "-c", script, str(pkg), str(make)], check=True, capture_output=True)
            return str(make)
        except (OSError, subprocess.CalledProcessError):
            pass
    raise msvc.BuildError(f"cannot unpack {pkg} (needs Python 3.14 or later); or set RENPY_W10M_MAKE")


def build():
    src = fetch.unpack("ffmpeg")
    out = common.build_dir("ffmpeg")
    inst = out / "install"

    # gas-preprocessor.pl, from FFmpeg's own repository, on the PATH configure sees.
    tools = out / "tools"
    tools.mkdir(exist_ok=True)
    gaspp = tools / "gas-preprocessor.pl"
    if not gaspp.exists():
        shutil.copy(fetch.download("gas-preprocessor"), gaspp)

    extra_cflags = " ".join(
        [
            "-DWINAPI_FAMILY=WINAPI_FAMILY_APP",
            "-D_WIN32_WINNT=0x0A00",
            "-D_ARM_",
            "-MD",
            "-Z7",
            "-wd4244",
            "-wd4267",
            "-wd4018",
            "-wd4146",
            "-wd4996",
        ]
    )

    options = [
        f"--prefix={posix(inst)}",
        "--toolchain=msvc",
        "--arch=arm",
        "--cpu=armv7-a",
        "--target-os=win32",
        "--enable-cross-compile",
        "--as=armasm",
        "--enable-neon",
        "--enable-static",
        "--disable-shared",
        "--disable-programs",
        "--disable-doc",
        "--disable-all",
        "--disable-everything",
        "--enable-avcodec",
        "--enable-avformat",
        "--enable-swresample",
        "--enable-swscale",
        "--enable-w32threads",
        "--disable-pthreads",
        "--disable-network",
        "--disable-bzlib",
        "--disable-zlib",
        "--disable-iconv",
        "--disable-lzma",
        "--disable-schannel",
        "--disable-mediafoundation",
        "--disable-d3d11va",
        "--disable-dxva2",
        "--disable-amf",
        "--disable-ffnvcodec",
        "--disable-nvdec",
        "--disable-nvenc",
        "--disable-cuda-llvm",
        "--disable-debug",
        f"--extra-cflags={extra_cflags}",
        # configure's link tests against what the phone exports (the OneCore
        # umbrella libraries of the SDK the package links against), not the
        # desktop's kernel32: a function found there and missing on the phone
        # (GetProcessAffinityMask) would otherwise be called.
        "--extra-ldflags=-APPCONTAINER WindowsApp.lib OneCoreUap.lib "
        + " ".join(f"-NODEFAULTLIB:{l}" for l in ("kernel32.lib", "user32.lib", "advapi32.lib", "ole32.lib", "shell32.lib")),
    ]
    options += [f"--enable-demuxer={d}" for d in DEMUXERS]
    options += [f"--enable-decoder={d}" for d in DECODERS]
    options += [f"--enable-parser={p}" for p in PARSERS]
    options += ["--enable-protocol=file"]

    env = dict(msvc.ENV)
    # MSVC first: Git's /usr/bin has a link.exe of its own.
    env["PATH"] = os.pathsep.join([str(msvc.BIN), str(msvc.HOSTBIN), str(tools), env["PATH"]])
    # msys turns the /c/... paths make hands cl into C:/... on its way out;
    # nothing here may switch that off.
    env.pop("MSYS2_ARG_CONV_EXCL", None)
    env["CHERE_INVOKING"] = "1"

    bash = find_bash()
    make = find_make()
    makedir = str(Path(make).parent)

    stamp = out / "configured.txt"
    signature = "\n".join(options)
    if not stamp.exists() or stamp.read_text() != signature:
        script = f"cd '{posix(out)}' && '{posix(src)}/configure' " + " ".join(f"'{o}'" for o in options)
        msvc.say("    configure (takes several minutes)")
        p = subprocess.run([bash, "-c", script], env=env, stdout=subprocess.PIPE, stderr=subprocess.STDOUT)
        log = p.stdout.decode("utf-8", "replace")
        (out / "configure.log").write_text(log, encoding="utf-8")
        if p.returncode:
            print("\n".join(log.splitlines()[-30:]))
            raise msvc.BuildError("FFmpeg's configure failed; see work/build/ffmpeg/configure.log and ffbuild/config.log")
        # No dependency files: their awk one-liners look for the English
        # "including file:" in cl's /showIncludes output, which cl writes in
        # the system's language. A rebuild after editing FFmpeg's headers is
        # a clean one.
        for name in ("ffbuild/config.mak",):
            f = out / name
            text = f.read_text(encoding="latin-1")
            text = re.sub(r"^(CC|CXX|AS|HOSTCC)DEP=.*$", r"\1DEP=", text, flags=re.M)
            f.write_text(text, encoding="latin-1")
        stamp.write_text(signature)

    env["PATH"] = os.pathsep.join([makedir, env["PATH"]])
    script = f"cd '{posix(out)}' && '{posix(make)}' -j{config.JOBS} && '{posix(make)}' install"
    p = subprocess.run([bash, "-c", script], env=env, stdout=subprocess.PIPE, stderr=subprocess.STDOUT)
    log = p.stdout.decode("utf-8", "replace")
    (out / "make.log").write_text(log, encoding="utf-8")
    if p.returncode:
        print("\n".join(log.splitlines()[-40:]))
        raise msvc.BuildError("FFmpeg's make failed; see work/build/ffmpeg/make.log")

    lib = common.prefix_lib()
    for name in LIBS:
        built = inst / "lib" / f"lib{name}.a"
        if not built.exists():
            built = inst / "lib" / f"{name}.lib"
        shutil.copy(built, lib / f"{name}.lib")
    common.install_tree(inst / "include", common.prefix_include())
