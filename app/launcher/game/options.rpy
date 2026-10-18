## Ren'Py for Windows 10 Mobile: the launcher, a Ren'Py game of its own that
## lists the games on the phone and starts the one tapped.

define config.name = "Ren'Py"
define config.version = "w10m"
define config.save_directory = "renpy-w10m-launcher"
define config.screen_width = 1280
define config.screen_height = 720
define config.has_sound = False
define config.has_music = False
define config.has_voice = False
define config.window_title = "Ren'Py"

## No saving, loading or rollback: there is nothing to come back to.
define config.rollback_enabled = False
define config.has_autosave = False
define config.autosave_on_quit = False
define _game_menu_screen = None
