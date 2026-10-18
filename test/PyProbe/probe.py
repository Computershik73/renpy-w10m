"""What the embedded interpreter can do on the phone, written to probe.log."""

import os
import sys
import time
import traceback

MODULES = [
    "zlib", "bz2", "json", "struct", "hashlib", "socket", "select", "threading",
    "subprocess", "zipfile", "platform", "unicodedata", "pickle", "datetime",
    "random", "secrets", "tempfile", "pathlib", "concurrent.futures", "ssl",
    "ctypes", "pyexpat", "xml.etree.ElementTree", "queue", "decimal", "lzma",
    "sqlite3", "asyncio", "urllib.request", "encodings.idna",
]


def main():
    local = os.environ["RENPY_W10M_LOCAL"]
    try:
        import site  # noqa: F401
        print("site imported", file=sys.stderr)
    except BaseException:
        traceback.print_exc()
    with open(os.path.join(local, "probe-python.log"), "w", encoding="utf-8") as f:
        def p(*args):
            print(*args, file=f, flush=True)

        p("version", sys.version)
        p("platform", sys.platform, "maxsize", sys.maxsize, "byteorder", sys.byteorder)
        p("executable", sys.executable)
        p("prefix", sys.prefix)
        p("path", sys.path)
        p("builtins", sorted(sys.builtin_module_names))
        p("getwindowsversion", sys.getwindowsversion())
        p("fs encoding", sys.getfilesystemencoding(), "utf8 mode", sys.flags.utf8_mode)
        p("cwd", os.getcwd())

        for m in MODULES:
            start = time.perf_counter()
            try:
                __import__(m)
                p(f"import {m}: ok ({(time.perf_counter() - start) * 1000:.1f} ms)")
            except BaseException as e:
                p(f"import {m}: FAILED {type(e).__name__}: {e}")

        def attempt(what, fn):
            try:
                p(what, "->", fn())
            except BaseException:
                p(what, "-> FAILED")
                p(traceback.format_exc())

        import platform
        attempt("platform.win32_ver()", platform.win32_ver)
        attempt("platform.machine()", platform.machine)
        attempt("os.urandom(8)", lambda: os.urandom(8).hex())
        attempt("os.listdir(install)", lambda: os.listdir(os.environ["RENPY_W10M_INSTALL"])[:20])
        attempt("os.cpu_count()", os.cpu_count)

        def write_read():
            fn = os.path.join(local, "probe-test.txt")
            with open(fn, "w") as t:
                t.write("hello")
            with open(fn) as t:
                return t.read()

        attempt("write/read LocalState", write_read)

        def thread():
            import threading
            out = []
            t = threading.Thread(target=lambda: out.append(sum(range(100000))))
            t.start()
            t.join()
            return out

        attempt("threading", thread)

        def bench():
            start = time.perf_counter()
            n = 0
            for i in range(1000000):
                n += i * i
            return f"{(time.perf_counter() - start) * 1000:.0f} ms for 1M iterations"

        attempt("bench", bench)

        def zipped():
            import zlib
            return len(zlib.compress(b"x" * 100000))

        attempt("zlib", zipped)
        attempt("socket.gethostname()", lambda: __import__("socket").gethostname())
        p("all done")
