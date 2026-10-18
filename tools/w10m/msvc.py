"""MSVC for 32-bit ARM, the app container, Windows 10 Mobile.

Everything is compiled with cl.exe and linked with link.exe, never clang or
lld: clang implements no SEH on 32-bit ARM Windows, and lld-link gets the
Thumb bit wrong in Control Flow Guard tables, synthesised __imp_ pointers and
virtual-call thunks (gecko-w10m patches all three after the fact). MSVC is
Microsoft's own toolchain for this target and has none of those problems.

Compiles are incremental: next to every object lies the command that made it
and the headers it read (cl /sourceDependencies), and it is rebuilt only when
one of those changed.
"""

import hashlib
import json
import os
import shlex
import subprocess
import sys
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

from . import config

VC = config.VC
SDK = config.SDK
SDKV = config.SDK_VERSION
SDKV_LIB = config.SDK_LIB

BIN = VC / "bin" / "Hostx64" / "arm"
HOSTBIN = VC / "bin" / "Hostx64" / "x64"
SDKBIN = SDK / "bin" / SDKV / "x64"

CL = BIN / "cl.exe"
LINK = BIN / "link.exe"
LIBEXE = BIN / "lib.exe"
ARMASM = BIN / "armasm.exe"
DUMPBIN = HOSTBIN / "dumpbin.exe"
RC = SDKBIN / "rc.exe"
MAKEAPPX = SDKBIN / "makeappx.exe"
MAKEPRI = SDKBIN / "makepri.exe"
SIGNTOOL = SDKBIN / "signtool.exe"

INCLUDE = [
    VC / "include",
    SDK / "Include" / SDKV / "ucrt",
    SDK / "Include" / SDKV / "shared",
    SDK / "Include" / SDKV / "um",
    SDK / "Include" / SDKV / "winrt",
    SDK / "Include" / SDKV / "cppwinrt",
]

LIB = [
    VC / "lib" / "arm",
    SDK / "Lib" / SDKV_LIB / "ucrt" / "arm",
    SDK / "Lib" / SDKV_LIB / "um" / "arm",
]

# The flags every C and C++ file is compiled with.
#
# WINAPI_FAMILY_APP: the headers declare what an app may call. What the
# phone's OS really exports is decided at link time, against the umbrella
# libraries of the oldest SDK the package supports (config.SDK_LIB).
#
# /Gy and /Gw let the linker drop what the static libraries carry and
# nothing calls; /Z7 keeps the debug information in the objects, so that
# parallel compiles share no PDB, and the link writes the one PDB crash
# addresses are read against. /MD: the C runtime comes from the package (VCLibs, see appx.py)
# and from the OS (the universal CRT).
COMMON_FLAGS = [
    "/nologo",
    "/c",
    "/O2",
    "/Oy-",
    "/Gy",
    "/Gw",
    "/GF",
    "/MD",
    "/Z7",
    "/utf-8",
    "/W3",
    "/wd4996",
    "/D_ARM_",
    "/DWIN32",
    "/D_WIN32",
    "/DNDEBUG",
    "/D_WIN32_WINNT=0x0A00",
    "/DWINVER=0x0A00",
    "/DWINAPI_FAMILY=WINAPI_FAMILY_APP",
    "/D_CRT_SECURE_NO_WARNINGS",
    "/D_CRT_NONSTDC_NO_DEPRECATE",
    "/D__RENPY_W10M__=1",
]

# MSVC's default C mode, as PCbuild and SDL's own projects use: /std:c11 and
# later turn on the conforming preprocessor, which some SDK headers
# (windot11.h, through iphlpapi.h) do not survive.
C_FLAGS = []
CXX_FLAGS = ["/std:c++17", "/EHsc", "/Zc:__cplusplus"]


def environ():
    env = dict(os.environ)
    env["INCLUDE"] = ";".join(str(i) for i in INCLUDE)
    env["LIB"] = ";".join(str(i) for i in LIB)
    env["PATH"] = os.pathsep.join([str(BIN), str(HOSTBIN), str(SDKBIN), env.get("PATH", "")])
    # cl reads these too; anything left over from a developer prompt would
    # be compiled into every object.
    for k in ("CL", "_CL_", "LINK", "_LINK_"):
        env.pop(k, None)
    # The tools' messages in English, whatever the system's language: they
    # are read by people and by the scripts here alike.
    env["VSLANG"] = "1033"
    return env


ENV = environ()


class BuildError(Exception):
    pass


def _decode(data: bytes) -> str:
    # The tools write in the console's OEM code page when their output is
    # not a console, and in UTF-8 when told to by /utf-8 for source text.
    try:
        return data.decode("utf-8")
    except UnicodeDecodeError:
        return data.decode("oem", "replace")


def run(cmd, cwd=None, quiet=False, env=None):
    """Runs a tool, prints its output when it fails (or always, unless quiet)."""

    cmd = [str(i) for i in cmd]
    p = subprocess.run(cmd, cwd=cwd, env=env or ENV, stdout=subprocess.PIPE, stderr=subprocess.STDOUT)
    out = _decode(p.stdout)
    if p.returncode:
        # The end is where the error is; whole build logs drown it.
        lines = [l for l in out.splitlines() if len(l) < 2000]
        print("\n".join(lines[-40:]))
        raise BuildError(f"{Path(cmd[0]).name} exited with {p.returncode}: {shlex.join(cmd)[:2000]}")
    if not quiet and out.strip():
        print(out.rstrip())
    return out


def _response_file(path: Path, args):
    with open(path, "w", encoding="utf-8") as f:
        for a in args:
            # The C runtime's quoting rules, which cl and link read response
            # files by.
            f.write(subprocess.list2cmdline([str(a)]) + "\n")


def _up_to_date(obj: Path, cmdfile: Path, depfile: Path, cmdline: str) -> bool:
    if not obj.exists() or not cmdfile.exists() or not depfile.exists():
        return False
    if cmdfile.read_text(encoding="utf-8") != cmdline:
        return False

    try:
        deps = json.loads(depfile.read_text(encoding="utf-8"))["Data"]
        files = [deps["Source"]] + deps.get("Includes", [])
    except Exception:
        return False

    t = obj.stat().st_mtime
    for f in files:
        try:
            if os.stat(f).st_mtime > t:
                return False
        except OSError:
            return False

    return True


class Unit:
    """One source file, the flags it is compiled with, and its object."""

    def __init__(self, source, obj, flags):
        self.source = Path(source)
        self.obj = Path(obj)
        self.flags = flags


def compile(
    sources,
    objdir,
    root=None,
    defines=(),
    includes=(),
    flags=(),
    cflags=(),
    cxxflags=(),
    force_include=(),
    per_file=None,
    jobs=None,
    obj_suffix=".obj",
):
    """
    Compiles `sources` into objects under `objdir`, in parallel, and returns
    the objects in the order of the sources.

    `root` is the directory the sources' paths are taken relative to when
    naming their objects (the object mirrors the source's place under it).
    `per_file` maps a source (as given) to extra flags for it alone.
    """

    objdir = Path(objdir)
    root = Path(root) if root else None
    per_file = per_file or {}

    base = list(COMMON_FLAGS)
    base += [f"/D{d}" for d in defines]
    base += [f"/I{i}" for i in includes]
    base += [f"/FI{i}" for i in force_include]
    base += list(flags)

    units = []

    for s in sources:
        extra = list(per_file.get(s, ()))
        src = Path(s)
        if root and not src.is_absolute():
            src = root / src

        if root:
            try:
                rel = src.resolve().relative_to(root.resolve())
            except ValueError:
                rel = Path(src.name)
        else:
            rel = Path(src.name)

        obj = objdir / rel.with_suffix(obj_suffix)

        ext = src.suffix.lower()
        if ext in (".cpp", ".cc", ".cxx"):
            lang = CXX_FLAGS + list(cxxflags)
        else:
            lang = C_FLAGS + list(cflags)

        # A per-file /DNAME=value replaces the common definition of NAME
        # (WINAPI_FAMILY, above all), rather than clashing with it.
        redefined = {f.split("=")[0] for f in extra if f.startswith("/D") and "=" in f}
        flags_for = [f for f in base if not (f.startswith("/D") and f.split("=")[0] in redefined)]

        units.append(Unit(src, obj, flags_for + lang + extra))

    seen = set()
    for u in units:
        key = str(u.obj).lower()
        if key in seen:
            raise BuildError(f"two sources compile to {u.obj}")
        seen.add(key)

    def one(u: Unit):
        u.obj.parent.mkdir(parents=True, exist_ok=True)
        cmdfile = u.obj.with_suffix(u.obj.suffix + ".cmd")
        depfile = u.obj.with_suffix(u.obj.suffix + ".json")
        args = u.flags + [f"/Fo{u.obj}", f"/sourceDependencies{depfile}", str(u.source)]
        cmdline = "\n".join(args)

        if _up_to_date(u.obj, cmdfile, depfile, cmdline):
            return False

        rsp = u.obj.with_suffix(u.obj.suffix + ".rsp")
        _response_file(rsp, args)

        p = subprocess.run(
            [str(CL), f"@{rsp}"], env=ENV, stdout=subprocess.PIPE, stderr=subprocess.STDOUT, cwd=str(u.obj.parent)
        )
        out = _decode(p.stdout)
        # cl always names the file it compiles; that line is noise.
        lines = [l for l in out.splitlines() if l.strip() and l.strip() != u.source.name]
        if p.returncode:
            raise BuildError(f"{u.source}:\n" + "\n".join(lines))

        warnings = [l for l in lines if "warning" in l]
        if warnings and os.environ.get("RENPY_W10M_WARNINGS"):
            print("\n".join(warnings))

        cmdfile.write_text(cmdline, encoding="utf-8")
        return True

    errors = []
    built = 0
    with ThreadPoolExecutor(max_workers=jobs or config.JOBS) as ex:
        futures = [ex.submit(one, u) for u in units]
        for f in futures:
            try:
                if f.result():
                    built += 1
            except BuildError as e:
                errors.append(str(e))

    if errors:
        for e in errors[:20]:
            print(e)
            print()
        raise BuildError(f"{len(errors)} file(s) failed to compile")

    if built:
        print(f"    compiled {built} of {len(units)} file(s) into {objdir}")

    return [u.obj for u in units]


def assemble(sources, objdir, root=None, flags=()):
    """Assembles armasm sources (.asm) into objects."""

    objdir = Path(objdir)
    objs = []
    for s in sources:
        src = Path(s)
        if root and not src.is_absolute():
            src = Path(root) / src
        obj = objdir / (src.stem + ".obj")
        obj.parent.mkdir(parents=True, exist_ok=True)
        if not obj.exists() or obj.stat().st_mtime < src.stat().st_mtime:
            run([ARMASM, "-nologo", *flags, "-o", obj, src], quiet=True)
        objs.append(obj)
    return objs


def archive(objs, out):
    """Makes a static library out of `objs`."""

    out = Path(out)
    out.parent.mkdir(parents=True, exist_ok=True)

    newest = max((Path(o).stat().st_mtime for o in objs), default=0)
    listing = out.with_suffix(".objs")
    names = "\n".join(str(o) for o in objs)
    if out.exists() and listing.exists() and listing.read_text() == names and out.stat().st_mtime >= newest:
        return out

    rsp = out.with_suffix(".rsp")
    _response_file(rsp, ["/nologo", f"/OUT:{out}", *objs])
    if out.exists():
        out.unlink()
    run([LIBEXE, f"@{rsp}"], quiet=True)
    listing.write_text(names)
    print(f"    {out.name}: {len(objs)} object(s), {out.stat().st_size // 1024} KB")
    return out


def link(objs, out, libs=(), flags=(), libpath=()):
    """Links an executable or a DLL with link.exe."""

    out = Path(out)
    out.parent.mkdir(parents=True, exist_ok=True)

    args = [
        "/nologo",
        "/MACHINE:ARM",
        "/APPCONTAINER",
        "/DYNAMICBASE",
        "/NXCOMPAT",
        "/DEBUG:FULL",
        "/OPT:REF",
        "/OPT:ICF",
        f"/OUT:{out}",
        f"/PDB:{out.with_suffix('.pdb')}",
        f"/MAP:{out.with_suffix('.map')}",
        *flags,
        *[f"/LIBPATH:{p}" for p in libpath],
        *objs,
        *libs,
    ]

    rsp = out.with_suffix(".link.rsp")
    _response_file(rsp, args)
    run([LINK, f"@{rsp}"])
    print(f"    {out.name}: {out.stat().st_size // 1024} KB")
    return out


def imports(binary):
    """The DLLs a binary imports, as dumpbin names them."""

    out = run([DUMPBIN, "/nologo", "/imports", binary], quiet=True)
    rv = []
    for line in out.splitlines():
        line = line.strip()
        if line.lower().endswith(".dll") and " " not in line:
            rv.append(line)
    return rv


def import_functions(binary):
    """Every function a binary imports, as (dll, name) or (dll, "#ordinal")."""

    out = run([DUMPBIN, "/nologo", "/imports", binary], quiet=True)
    rv = []
    dll = None
    for line in out.splitlines():
        stripped = line.strip()
        if not stripped:
            continue
        if line.startswith("    ") and not line.startswith("     ") and stripped.lower().endswith(".dll"):
            dll = stripped
            continue
        if dll is None:
            continue
        parts = stripped.split()
        if parts[0] == "Ordinal" and len(parts) == 2:
            rv.append((dll, "#" + parts[1]))
        elif len(parts) == 2 and all(c in "0123456789ABCDEFabcdef" for c in parts[0]):
            rv.append((dll, parts[1]))
    return rv


def digest(*parts) -> str:
    h = hashlib.sha256()
    for p in parts:
        h.update(str(p).encode("utf-8"))
        h.update(b"\0")
    return h.hexdigest()[:16]


def say(msg):
    print(msg, flush=True)
    sys.stdout.flush()


def cmake(src, build, options=(), defines=(), includes=(), cflags=(), target=None):
    """
    Configures and builds a CMake project with Ninja and this toolchain
    (cl.exe for ARM32, the app partition's flags), into `build`.
    """

    import shutil as _shutil

    build = Path(build)
    build.mkdir(parents=True, exist_ok=True)

    # /utf-8 is left to the project: some say /source-charset:utf-8, which
    # cl refuses alongside it.
    flags = [f for f in COMMON_FLAGS if f not in ("/nologo", "/c", "/utf-8")]
    flags += [f"/D{d}" for d in defines]
    flags += [f"/I{Path(i).as_posix()}" for i in includes]
    flags += list(cflags)
    flagstr = " ".join(flags)

    toolchain = build / "w10m-toolchain.cmake"
    toolchain.write_text(
        "\n".join(
            [
                "set(CMAKE_SYSTEM_NAME Windows)",
                "set(CMAKE_SYSTEM_VERSION 10.0)",
                "set(CMAKE_SYSTEM_PROCESSOR ARM)",
                f'set(CMAKE_C_COMPILER "{CL.as_posix()}")',
                f'set(CMAKE_CXX_COMPILER "{CL.as_posix()}")',
                f'set(CMAKE_AR "{LIBEXE.as_posix()}")',
                f'set(CMAKE_LINKER "{LINK.as_posix()}")',
                f'set(CMAKE_RC_COMPILER "{RC.as_posix()}")',
                f'set(CMAKE_MT "{(SDKBIN / "mt.exe").as_posix()}")',
                "set(CMAKE_TRY_COMPILE_TARGET_TYPE STATIC_LIBRARY)",
                "set(CMAKE_MSVC_RUNTIME_LIBRARY MultiThreadedDLL)",
                "set(CMAKE_MSVC_DEBUG_INFORMATION_FORMAT Embedded)",
                f'set(CMAKE_C_FLAGS_INIT "{flagstr}")',
                f'set(CMAKE_CXX_FLAGS_INIT "{flagstr} /EHsc /Zc:__cplusplus")',
                'set(CMAKE_C_FLAGS_RELEASE "")',
                'set(CMAKE_CXX_FLAGS_RELEASE "")',
                "",
            ]
        ),
        encoding="utf-8",
    )

    cmake_exe = _shutil.which("cmake") or "cmake"
    if not (build / "build.ninja").exists():
        run(
            [
                cmake_exe,
                "-G",
                "Ninja",
                "-S",
                src,
                "-B",
                build,
                f"-DCMAKE_TOOLCHAIN_FILE={toolchain.as_posix()}",
                "-DCMAKE_BUILD_TYPE=Release",
                "-DCMAKE_POLICY_DEFAULT_CMP0091=NEW",
                "-DCMAKE_POLICY_DEFAULT_CMP0141=NEW",
                "-DCMAKE_POLICY_VERSION_MINIMUM=3.5",
                *options,
            ],
            quiet=True,
        )

    cmd = [cmake_exe, "--build", build, "--", f"-j{config.JOBS}"]
    if target:
        cmd.append(target)
    run(cmd, quiet=True)
