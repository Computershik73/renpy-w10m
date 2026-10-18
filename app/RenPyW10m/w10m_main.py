"""Ren'Py on Windows 10 Mobile: from the shell to renpy.py.

The shell (shell.cpp) starts the interpreter with this module as __main__.
It gets the writable copies ready, picks the game, and runs Ren'Py's own
launcher script, renpy.py, as Ren'Py's other platforms do.

The package's install directory is read-only. Ren'Py writes next to its
scripts -- compiled .rpyc files, the bytecode cache, the shader cache -- so
renpy/common and the games that come with the package are copied into
LocalState, once per package version, and run from there.

Which game: LocalState\\game.txt, when it exists, holds the path of a game's
base directory (the one with game/ in it); otherwise the first game under
LocalState\\games, which is where the bundled ones are copied to.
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


def choose_game():
    chosen = os.path.join(LOCAL, "game.txt")
    if os.path.exists(chosen):
        with open(chosen, encoding="utf-8") as f:
            path = f.read().strip()
        if is_game(path):
            return path
        log(f"game.txt names {path!r}, which has no game directory")

    games = os.path.join(LOCAL, "games")
    if os.path.isdir(games):
        for name in sorted(os.listdir(games)):
            path = os.path.join(games, name)
            if is_game(path):
                return path

    return None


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

    def take():
        import renpy

        try:
            # A quarter of the screen's size is plenty to see by, and is
            # written whole before it replaces the last one: an app stopped
            # halfway through a write leaves the previous picture.
            data = renpy.exports.screenshot_to_bytes((960, 540))
            tmp = os.path.join(LOCAL, "screenshot.tmp")
            with open(tmp, "wb") as f:
                f.write(data)
            os.replace(tmp, os.path.join(LOCAL, "screenshot.png"))
        except Exception as e:
            log("screenshot failed:", repr(e))

    def loop():
        import renpy

        while True:
            time.sleep(interval)
            try:
                if renpy.display.draw is not None:
                    renpy.exports.invoke_in_main_thread(take)
            except Exception:
                pass

    threading.Thread(target=loop, daemon=True, name="w10m-screenshots").start()
    log(f"screenshots every {interval} s")


def main():
    log("starting, package", VERSION)

    start_screenshots()

    try:
        import site  # noqa: F401
    except Exception:
        import traceback

        traceback.print_exc()
        log("site failed to import:", traceback.format_exc())

    common = os.path.join(LOCAL, "renpy-common")
    sync(os.path.join(INSTALL, "renpy", "common"), common)
    os.environ["RENPY_W10M_COMMON"] = common

    bundled = os.path.join(INSTALL, "games")
    if os.path.isdir(bundled):
        for name in os.listdir(bundled):
            sync(os.path.join(bundled, name), os.path.join(LOCAL, "games", name))

    basedir = choose_game()
    if basedir is None:
        log("no game to run")
        return 1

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


if __name__ == "__main__":
    sys.exit(main())
