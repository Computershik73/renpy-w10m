"""Ren'Py on Windows 10 Mobile: from the shell to renpy.py.

The shell (shell.cpp) starts the interpreter with this module as __main__.
It gets the writable copies ready, picks the game, and runs Ren'Py's own
launcher script, renpy.py, as Ren'Py's other platforms do.

The package's install directory is read-only. Ren'Py writes next to its
scripts -- compiled .rpyc files, the bytecode cache, the shader cache -- so
renpy/common and the games that come with the package are copied into
LocalState, once per package version, and run from there.

Which game: the launcher (app/launcher, copied to LocalState\\launcher), a
small Ren'Py game that lists the games on the phone and starts the one
tapped in this same process (renpy/bootstrap.py). For testing, the
environment can name a game to start instead (RENPY_W10M_GAME), and set
through files in LocalState named env.NAME=value (see main).
"""

import os
import shutil
import sys
import time

import _renpy_w10m

INSTALL = _renpy_w10m.install
LOCAL = _renpy_w10m.local
VERSION = _renpy_w10m.package_version


def log(*args):
    _renpy_w10m.log("w10m_main: " + " ".join(str(a) for a in args))


class LiveLog:
    """
    sys.stdout and sys.stderr, and through RENPY_LOG_TO_STDOUT Ren'Py's own
    log: LocalState\\log.txt, opened, appended to and closed for every line.
    Ren'Py keeps its log.txt open for writing, and the Device Portal hands
    over no file that is, so this one can be read while the game runs.
    """

    encoding = "utf-8"
    errors = "replace"

    def __init__(self, path):
        self.path = path
        self.buffer = ""
        with open(path, "w", encoding="utf-8"):
            pass

    def write(self, s):
        if not isinstance(s, str):
            s = str(s, "utf-8", "replace")
        self.buffer += s
        if "\n" in self.buffer:
            lines, _, self.buffer = self.buffer.rpartition("\n")
            # Stamped as renpy-w10m.log is, to read the two side by side.
            t = time.time()
            stamp = time.strftime("%H:%M:%S", time.localtime(t)) + ".%03d " % (int(t * 1000) % 1000)
            try:
                with open(self.path, "a", encoding="utf-8", errors="replace") as f:
                    f.write("".join(stamp + l + "\n" for l in lines.split("\n")))
            except OSError:
                pass
        return len(s)

    def flush(self):
        pass

    def isatty(self):
        return False

    def writable(self):
        return True

    def fileno(self):
        import io

        raise io.UnsupportedOperation("fileno")


def sync(src, dst):
    """
    Copies the tree src to dst unless dst is a copy of this package
    version's src already. Files Ren'Py made there (.rpyc, caches) are kept
    when the copy is refreshed; the package's own files are replaced.
    """

    stamp = os.path.join(dst, ".renpy-w10m-version")
    try:
        with open(stamp) as f:
            if f.read().strip() == VERSION:
                return False
    except OSError:
        pass

    # A bundled game that replaces an older copy rather than adding to it
    # (other files, not only newer ones) has .renpy-w10m-clean in it: the
    # old copy, with what Ren'Py made there, goes first.
    if os.path.exists(os.path.join(src, ".renpy-w10m-clean")) and os.path.isdir(dst):
        shutil.rmtree(dst, ignore_errors=True)
        log(f"removed the old copy {dst}")

    start = time.time()
    count = 0
    for dirpath, dirnames, filenames in os.walk(src):
        rel = os.path.relpath(dirpath, src)
        target = os.path.join(dst, rel) if rel != "." else dst
        os.makedirs(target, exist_ok=True)
        for fn in filenames:
            shutil.copyfile(os.path.join(dirpath, fn), os.path.join(target, fn))
            count += 1

    with open(stamp, "w") as f:
        f.write(VERSION)

    log(f"copied {count} files from {src} to {dst} in {time.time() - start:.1f} s")
    return True


def is_game(path):
    return os.path.isdir(os.path.join(path, "game"))


def choose_game(launcher):
    # Testing: RENPY_W10M_GAME (a directory under LocalState\games, or a
    # path) starts that game instead of the launcher.
    chosen = os.environ.get("RENPY_W10M_GAME")
    if chosen:
        path = os.path.join(LOCAL, "games", chosen)
        if is_game(path):
            return path
        log(f"RENPY_W10M_GAME names {chosen!r}, which has no game directory")

    return launcher


def start_screenshots():
    """
    Debugging: when LocalState\\screenshot.txt exists, Ren'Py's screen is
    saved to LocalState\\screenshot.png every that many seconds (5 if the
    file is empty), for tools/phone.py to fetch -- the only way to see the
    screen from the PC.
    """

    control = os.path.join(LOCAL, "screenshot.txt")
    if not os.path.exists(control):
        return

    try:
        with open(control) as f:
            interval = float(f.read().strip() or 5)
    except Exception:
        interval = 5

    import threading

    # OpenGL errors, which Ren'Py itself never asks for: those the frames
    # drawn since the last screenshot left, then the screenshot's own. Twenty
    # lines a run at most, with the renderer's extensions once.
    gl_notes = {"extensions": False, "errors": 0}

    def gl_errors(when):
        import renpy.uguu.uguu as uguu

        codes = [ ]
        while len(codes) < 16:
            error = uguu.glGetError()
            if not error:
                break
            codes.append("0x%04x" % error)

        if codes and gl_notes["errors"] < 20:
            gl_notes["errors"] += 1
            log("GL errors", when + ":", " ".join(codes))

    def take():
        import renpy

        draw = renpy.display.draw

        if not gl_notes["extensions"]:
            gl_notes["extensions"] = True
            log("GL extensions:", " ".join(sorted(getattr(draw, "gl_extensions", None) or ())))

        try:
            gl_errors("from the frames")

            # A quarter of the screen's size is plenty to see by, and is
            # written whole before it replaces the last one: an app stopped
            # halfway through a write leaves the previous picture.
            data = renpy.exports.screenshot_to_bytes((960, 540))
            gl_errors("from the screenshot")
            tmp = os.path.join(LOCAL, "screenshot.tmp")
            with open(tmp, "wb") as f:
                f.write(data)
            os.replace(tmp, os.path.join(LOCAL, "screenshot.png"))
        except Exception as e:
            log("screenshot failed:", repr(e))

    # Testing a suspension and a resume from the PC, where the Device Portal
    # starts other apps behind this one: while LocalState\leave.txt is there,
    # the phone's Settings are opened in front of the game every half minute;
    # launching the app again (tools/phone.py launch) resumes it.
    leave = os.path.join(LOCAL, "leave.txt")
    left = [ 0.0 ]

    def go_away():
        log("leaving for the phone's Settings (leave.txt)")
        _renpy_w10m.open_url("ms-settings:")

    # Testing touch from the PC: an empty file in LocalState named
    #
    #     do.tap=X,Y              a tap at X,Y (fractions of the screen)
    #     do.swipe=X0,Y0,X1,Y1    a finger drawn from X0,Y0 to X1,Y1
    #
    # is done once while it is there (removed and made again, it is done
    # again). The touches go into SDL as the screen's do, from this thread
    # -- as Android's come from its Java thread -- which also wakes Ren'Py.
    done = set()

    def touch_actions():
        names = {n for n in os.listdir(LOCAL) if n.startswith("do.")}
        done.intersection_update(names)

        for name in sorted(names - done):
            done.add(name)
            kind, _, args = name[3:].partition("=")
            try:
                v = [float(a) for a in args.split(",")]
            except ValueError:
                v = [ ]

            if kind == "tap" and len(v) == 2:
                log("test: tap at", v)
                _renpy_w10m.inject_touch(0, v[0], v[1])
                time.sleep(0.08)
                _renpy_w10m.inject_touch(2, v[0], v[1])

            elif kind == "swipe" and len(v) == 4:
                log("test: swipe from", v[:2], "to", v[2:])
                _renpy_w10m.inject_touch(0, v[0], v[1])
                for i in range(1, 11):
                    time.sleep(0.02)
                    t = i / 10
                    _renpy_w10m.inject_touch(1, v[0] + (v[2] - v[0]) * t, v[1] + (v[3] - v[1]) * t)
                _renpy_w10m.inject_touch(2, v[2], v[3])

            else:
                log("test: not understood:", name)

    def loop():
        import renpy

        complained = False
        while True:
            time.sleep(interval)
            try:
                if renpy.display.draw is not None:
                    touch_actions()

                if renpy.display.draw is not None and time.time() - left[0] >= 30 and os.path.exists(leave):
                    left[0] = time.time()
                    renpy.exports.invoke_in_main_thread(go_away)
                    continue

                if renpy.display.draw is not None:
                    renpy.exports.invoke_in_main_thread(take)
            except Exception as e:
                if not complained:
                    log("screenshot request failed:", repr(e))
                    complained = True

    threading.Thread(target=loop, daemon=True, name="w10m-screenshots").start()
    log(f"screenshots every {interval} s")


def start_watchdog():
    """
    A hang that leaves the window answering -- Ren'Py waiting for something
    that never comes -- shows in no log. So every 5 s Ren'Py's main thread
    is looked at, and when its Python stack has stood still for 10 s, the
    stack goes to renpy-w10m.log, with the statement being run, when the
    last frame was drawn and whether a timeout is pending: once per
    standstill, 40 a run at most. (Reading a line of dialogue is a
    standstill too.)
    """

    import threading
    import traceback

    main_id = threading.main_thread().ident

    def describe():
        import renpy

        rv = [ ]

        try:
            node = renpy.game.script.namemap.get(renpy.game.context().current)
            if node is not None:
                rv.append(f"statement {node.filename}:{node.linenumber}")
        except Exception:
            pass

        try:
            i = renpy.display.interface
            if i is not None:
                now = renpy.display.core.get_time()
                timeout = f"in {i.timeout_time - now:.1f} s" if i.timeout_time else "none"
                rv.append(f"last frame {now - i.frame_time:.1f} s ago, timeout {timeout}")
        except Exception:
            pass

        try:
            usage, limit = _renpy_w10m.memory()
            cache = renpy.display.im.cache
            rv.append(f"memory {usage >> 20} MB of {limit >> 20} MB; image cache {cache.get_total_size() * 4 >> 20} MB "
                      f"of {cache.cache_limit * 4 >> 20} MB")
        except Exception:
            pass

        return rv

    def loop():
        last = None
        still = 0
        logged = 0

        while logged < 40:
            time.sleep(5)

            frame = sys._current_frames().get(main_id)
            if frame is None:
                continue

            stack = traceback.extract_stack(frame)[-14:]
            del frame

            sig = tuple((f.filename, f.lineno) for f in stack)
            if sig == last:
                still += 1
            else:
                last = sig
                still = 0

            if still == 2:
                logged += 1
                log("main thread still for 10 s, at:")
                for f in stack:
                    log(f"    {f.filename}:{f.lineno} {f.name}")
                for line in describe():
                    log("    " + line)

    threading.Thread(target=loop, daemon=True, name="w10m-watchdog").start()


def main():
    log("starting, package", VERSION)

    sys.stdout = sys.stderr = LiveLog(os.path.join(LOCAL, "log.txt"))
    os.environ["RENPY_LOG_TO_STDOUT"] = "1"

    # Debugging: a file in LocalState named env.NAME=value puts NAME=value in
    # the environment (env.RENPY_DEBUG_IMAGE_CACHE=1,
    # env.RENPY_W10M_TEST_START=the_question). The name, not the contents:
    # the app may not read what the Device Portal uploads, only see it.
    names = os.listdir(LOCAL)
    log("LocalState:", " ".join(sorted(names)))
    for fn in names:
        if fn.startswith("env.") and "=" in fn:
            name, _, value = fn[4:].partition("=")
            os.environ[name] = value
            log(f"env {name}={value}")

    start_screenshots()
    start_watchdog()

    try:
        import site  # noqa: F401
    except Exception:
        import traceback

        traceback.print_exc()
        log("site failed to import:", traceback.format_exc())

    common = os.path.join(LOCAL, "renpy-common")
    sync(os.path.join(INSTALL, "renpy", "common"), common)
    os.environ["RENPY_W10M_COMMON"] = common

    # The games that come with the package, but those the player removed in
    # the launcher (LocalState\games\.removed, a name a line).
    bundled = os.path.join(INSTALL, "games")
    try:
        with open(os.path.join(LOCAL, "games", ".removed"), encoding="utf-8") as f:
            removed = {l.strip() for l in f if l.strip()}
    except OSError:
        removed = set()

    if os.path.isdir(bundled):
        for name in os.listdir(bundled):
            if name not in removed:
                sync(os.path.join(bundled, name), os.path.join(LOCAL, "games", name))

    launcher = os.path.join(LOCAL, "launcher")
    sync(os.path.join(INSTALL, "launcher"), launcher)
    os.environ["RENPY_W10M_LAUNCHER"] = launcher

    basedir = choose_game(launcher)

    log("game", basedir)

    # renpy.py <basedir>, as __main__, from the package: Ren'Py's base
    # directory is where renpy.py is.
    script = os.path.join(INSTALL, "renpy.pyc")
    sys.argv = [os.path.join(INSTALL, "renpy.py"), basedir]

    import runpy
    import traceback

    # Ren'Py replaces sys.stdout and sys.stderr with its own log, so what
    # ends it is noted here as well.
    try:
        runpy.run_path(script, run_name="__main__")
    except SystemExit as e:
        log("Ren'Py exited with", repr(e.code))
        if e.code not in (None, 0):
            log("".join(traceback.format_exception(e)))
        raise
    except BaseException:
        log("Ren'Py failed:\n" + traceback.format_exc())
        raise
    return 0


def run():
    """
    What the shell calls: main(), with the status Ren'Py exits with as the
    return value rather than as SystemExit, which the shell could only print.
    """

    try:
        return main() or 0
    except SystemExit as e:
        if e.code is None:
            return 0
        if isinstance(e.code, int):
            return e.code
        return 1


if __name__ == "__main__":
    sys.exit(main())
