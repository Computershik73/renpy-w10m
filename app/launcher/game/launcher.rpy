## The list of games, and starting one.
##
## A game is a directory with a game/ directory in it -- a Ren'Py game's
## base directory, as a PC download unpacks it. They are looked for in:
##
##   LocalState\games          the bundled games, and games copied in
##   Documents\RenPy           on the phone and on the SD card, where a phone
##   D:\RenPy                  with full file system access can read them
##   Downloads\RenPy           in place
##
## Starting one restarts Ren'Py in this process with that game
## (renpy/bootstrap.py, RENPY_W10M_SWITCH_GAME); quitting it comes back here.

init -10 python:
    import os
    import re

    def w10m_roots():
        local = os.environ.get("RENPY_W10M_LOCAL", "")
        return [
            os.path.join(local, "games"),
            "C:\\Data\\Users\\Public\\Documents\\RenPy",
            "C:\\Data\\Users\\Public\\Downloads\\RenPy",
            "D:\\RenPy",
            "D:\\Documents\\RenPy",
            "D:\\Downloads\\RenPy",
        ]

    def w10m_game_name(path):
        """config.name, as options.rpy defines it; the directory's name otherwise."""

        try:
            with open(os.path.join(path, "game", "options.rpy"), encoding="utf-8") as f:
                m = re.search(r'define\s+config\.name\s*=\s*(?:_\()?\s*(["\'])(.+?)\1', f.read())
                if m:
                    return m.group(2)
        except Exception:
            pass

        return os.path.basename(path)

    def w10m_find_games():
        rv = [ ]
        seen = set()

        for root in w10m_roots():
            try:
                names = sorted(os.listdir(root), key=lambda n: n.lower())
            except Exception:
                continue

            for n in names:
                path = os.path.join(root, n)
                if os.path.normcase(path) in seen:
                    continue
                if os.path.isdir(os.path.join(path, "game")):
                    seen.add(os.path.normcase(path))
                    rv.append((w10m_game_name(path), path))

        return rv

    def w10m_refresh():
        store.w10m_games = w10m_find_games()
        renpy.restart_interaction()

    # Importing: the phone's folder picker, then a copy into
    # LocalState\games by the shell (importer.cpp), for phones whose
    # Documents and SD card the app may not read by itself.

    def w10m_import():
        import _renpy_w10m
        _renpy_w10m.import_game()
        renpy.restart_interaction()

    def w10m_import_status():
        import _renpy_w10m
        return _renpy_w10m.import_status()

    def w10m_poll_import():
        state = w10m_import_status()["state"]
        if state == "done" and store.w10m_last_import != "done":
            store.w10m_games = w10m_find_games()
        store.w10m_last_import = state
        renpy.restart_interaction()

    def w10m_import_text(s):
        state = s["state"]
        if state == "picking":
            return "Choose the folder of a game -- the one with game in it."
        if state == "listing":
            return "Looking through {} ({} files)...".format(s["name"], s["total"])
        if state == "copying":
            return "Copying {}: {} of {} files...".format(s["name"], s["done"], s["total"])
        if state == "done":
            return "{} is ready.".format(s["name"])
        if state == "failed":
            return "Import failed: " + s["error"]
        return ""

    def w10m_test_start():
        """
        Testing: RENPY_W10M_TEST_START (a directory under LocalState\\games)
        starts that game a moment after the launcher is up, as a tap on it
        would. See w10m_main.py for setting it from the PC.
        """

        name = os.environ.pop("RENPY_W10M_TEST_START", None)
        if name:
            w10m_start(os.path.join(w10m_roots()[0], name))

    def w10m_start(path):
        import _renpy_w10m
        _renpy_w10m.log("launcher: starting " + path)
        os.environ["RENPY_W10M_SWITCH_GAME"] = path
        renpy.utter_restart()

default w10m_games = w10m_find_games()
default w10m_last_import = "idle"

style w10m_text is default:
    color "#ffffff"
    size 30

style w10m_small is w10m_text:
    color "#9aa6c6"
    size 20

style w10m_button is default:
    background Solid("#26314f")
    hover_background Solid("#3b4b78")
    padding (36, 16)
    xfill True

style w10m_tool is default:
    background Solid("#2c3a5e")
    hover_background Solid("#41558a")
    padding (32, 14)

screen w10m_launcher():
    add Solid("#1b2337")

    if "RENPY_W10M_TEST_START" in os.environ:
        timer 1.0 action Function(w10m_test_start)

    $ w10m_status = w10m_import_status()

    if w10m_status["state"] in ("picking", "listing", "copying") or w10m_last_import != w10m_status["state"]:
        timer 0.5 repeat True action Function(w10m_poll_import)

    vbox:
        xfill True
        yfill True

        frame:
            xfill True
            background Solid("#2c3a5e")
            padding (36, 16)

            hbox:
                spacing 20
                text "Ren'Py" style "w10m_text" size 40 bold True
                text "Windows 10 Mobile · [renpy.version_only]" style "w10m_small" yalign 0.8

        viewport:
            draggable True
            mousewheel True
            yfill True
            ysize 520

            vbox:
                xfill True
                spacing 6

                for name, path in w10m_games:
                    button:
                        style "w10m_button"
                        action Function(w10m_start, path)

                        vbox:
                            text name style "w10m_text" substitute False
                            text path style "w10m_small" substitute False

                if w10m_import_text(w10m_status):
                    text w10m_import_text(w10m_status):
                        style "w10m_small"
                        substitute False
                        color "#ffd27f"
                        xpos 36

                if not w10m_games:
                    text "No games yet. Import one -- pick the folder with game\\ in it -- or, with full file system access, put it into Documents\\RenPy or D:\\RenPy and Refresh.":
                        style "w10m_small"
                        xalign 0.5
                        text_align 0.5
                        xmaximum 1100
                        yoffset 40

        hbox:
            xalign 0.5
            yalign 1.0
            spacing 20

            textbutton "Import a game...":
                style "w10m_tool"
                text_style "w10m_text"
                action Function(w10m_import)

            textbutton "Refresh":
                style "w10m_tool"
                text_style "w10m_text"
                action Function(w10m_refresh)

            textbutton "Quit":
                style "w10m_tool"
                text_style "w10m_text"
                action Quit(confirm=False)

# The main menu is the launcher. (A game made from Ren'Py's template shows its
# main_menu screen through the GUI's layout; this one has no template.)
label main_menu:
    call screen w10m_launcher
    return

label start:
    return
