# renpy-w10m

**Ren'Py** for **Windows 10 Mobile**: the visual novel engine (8.99.99 from Ren'Py's master,
on SDL3 and Python 3.12) in a UWP app for ARM32 phones running 1703 (15063) or later.

Port by **Computershik** — news and builds in the Telegram channel [t.me/cmplog](https://t.me/cmplog).

One app holds the engine, a launcher that lists the games on the phone, and two bundled games:
The Question and the Ren'Py Tutorial. Tapping a game restarts Ren'Py in the same process with
that game. Quitting the game brings you back to the launcher.

Status:
- Runs on an HP Elite x3 (W10M 1709, Adreno 530, OpenGL ES 3) and on a Lumia with 1 GB of
  memory (W10M 1703, Adreno 304, Direct3D feature level 9_3, OpenGL ES 2).
- Played on them: The Question and the Ren'Py Tutorial (bundled), Everlasting Summer (the Steam
  release, put together by [`tools/games/everlasting_summer.py`](tools/games/everlasting_summer.py))
  and the Umineko fan port (a Ren'Py 8.5 game, imported on the phone).
- Working: touch, sound, movies, importing and removing games, saving before a suspension and
  carrying on after it, game switching, and the WARP software fallback.
- Not yet confirmed on a phone: the on-screen keyboard.

## Controls on a phone

| Gesture | Effect |
|---|---|
| Tap | a click |
| Swipe up | the game menu, as escape on a PC |
| Swipe down from the top of the screen | closes a menu (start in the top sixth, not at the very edge, where the phone opens its action centre) |
| Back | in the game, back one line; in a menu, as escape (closes it); at the main menu, back to the launcher, and from there out of the app |
| A tap just beside a small button | the button: buttons drawn for a mouse pointer reach 3 mm further for a finger |
| Dragging a list | scrolls it, also where a game made for a PC only scrolls with the mouse wheel |

Games made from Ren'Py's own template also switch to its touch layout (bigger buttons, a
quick menu at the bottom), since the port reports itself as a touch phone.

## How Ren'Py runs under UWP

| Need | Solution |
|---|---|
| **A window and GL** | SDL 3.4.8 has no UWP backend left, so SDL is built as Win32 with the desktop headers and given its own backend in [`sdl3-w10m/`](sdl3-w10m). That backend runs `SDL_RunApp` on a CoreApplication view, has a CoreWindow video driver (`w10m`), and gets EGL from ANGLE (the ANGLE.WindowsStore 2.1.13 NuGet package). Audio goes through SDL's own WASAPI driver, which works in the app container. |
| **Python in the app container** | CPython 3.12.8 is built for `WINAPI_FAMILY_APP` as a static library. Two patches cover the calls the app partition lacks: `sys.getwindowsversion` and `os.cpu_count`. `winreg` is built in because importlib needs it. |
| **One binary** | As in renpy-build, every Cython module of Ren'Py, CPython, SDL, FFmpeg, FreeType, HarfBuzz and the rest is linked statically into `RenPy.exe`. Ren'Py's modules are registered through a generated inittab. |
| **Starting on 1703** | Headers come from SDK 22621, but the binaries link against SDK 15063's `WindowsApp.lib` and `OneCoreUap.lib`. An import the phone does not have would stop the whole package from loading. |
| **A read-only install directory** | Ren'Py writes next to its scripts (`.rpyc`, the bytecode cache). So `renpy/common` and the bundled games are copied into LocalState once per package version, and run from there. |
| **The phone's lifecycle** | The window is activated before Python starts, because the phone ends an app whose window does not appear. A heartbeat thread keeps CoreWindow events flowing while Ren'Py compiles scripts. Ren'Py saves from inside the Suspending event: Direct3D handles the same event after it, on the same thread, and holds the thread until the suspension is over. |
| **Sound** | SDL's WASAPI driver, through the MMDevice enumerator, which works in the app container. A suspended app's audio resources are invalidated (`AUDCLNT_E_RESOURCES_INVALIDATED`); SDL took that for a dead device and played into nothing after the first suspension, so here it activates the same device again. |
| **Memory** | A phone with 1 GB of memory allows an app 390 MB. Ren'Py's image cache, 400 MB on a PC, is a sixth of the phone's limit here. |
| **Movies** | FFmpeg decodes on every core. A phone that still falls behind a movie gets it decoded with less work, as the first late frames show: first without the loop filter (also for VP9, patched in), then without frames nothing refers to. A phone that keeps up never does. |
| **GPUs** | ANGLE gives OpenGL ES 3.0 from Direct3D feature level 10 up (the Elite x3's Adreno 530), and ES 2.0 at 9_3, where most Lumias stop (550, 650, 950). Ren'Py's renderer asks for ES 3. On this platform it then asks for ES 2, and at 9_3 it emits its shaders as GLSL ES 1.00 and does without the ES 3 calls and formats. WARP, Direct3D's software rasterizer, is the last resort, at half resolution. |
| **Games from outside** | The launcher's *Import a game…* opens the folder picker, and the picked folder's `game` (all of a game Ren'Py runs) is copied through the storage API into `LocalState\games`; a file `CopyAsync` refuses (large archives, on the phones tried) is copied by its bytes. *Remove* deletes such a copy and keeps its saves. A phone with full file system access can also run games in place from `Documents\RenPy` or `D:\RenPy`. Games made with Ren'Py 6 or 7 (Python 2) may need preparing: Ren'Py 8 fixes the usual Python 2 syntax itself, but decompiled scripts and old screen syntax can need more. |

## Layout

```
app/RenPyW10m/        the shell: wWinMain, the interpreter's setup, the _renpy_w10m module
  ├─ shell.cpp        paths, logs, crash filter, heartbeat, Python start-up
  ├─ importer.cpp     Import a game: FolderPicker + StorageFile.CopyAsync (C++/WinRT)
  ├─ w10m_main.py     the copies in LocalState, choosing the game, then renpy.py
  └─ Package.appxmanifest
app/launcher/         the launcher, a small Ren'Py game
sdl3-w10m/            SDL3's Windows 10 Mobile backend (app, video, filesystem, locale, URL)
patches/<name>/       the port as git format-patch files over each release (renpy, python, sdl3, ffmpeg, assimp)
test/PyProbe          a bare interpreter on the phone; also checks every import of RenPy.exe exists there
test/SdlProbe         SDL3 + EGL + GLES alone
tools/build.py        the build: one recipe per library, in tools/w10m/recipes
tools/phone.py        the phone, through the Windows Device Portal
tools/get-logs.py     the app's logs from the phone, on any PC with Python (USB or Wi-Fi)
tools/games/          games put together for the port from their PC releases
engine/renpy          the Ren'Py tree (not in this repo; see below)
work/                 downloads, sources, objects, the staged package and work/out/*.appx
```

## Build

What you need:
- **Visual Studio 2022** with *MSVC v143 ARM build tools*. 17.14 is the last release that has the
  ARM32 tools. clang and lld are not used.
- **Windows SDK 10.0.22621** for headers and tools, and **SDK 10.0.15063** for the libraries.
- The **VCLibs ARM** framework appx, from the Visual Studio "Universal Windows Platform tools".
- **Python 3.12**, which builds the package's bytecode. Also **Python 3.14** or later, used once
  to unpack MSYS2's `make` (a `.tar.zst`) for FFmpeg.
- **Git for Windows**, whose bash runs FFmpeg's configure.
- A signing certificate. The default is gecko-w10m's `Gecko.pfx` (Publisher `CN=Computershik`),
  which the phone must already trust. Set `RENPY_W10M_PFX` to use another.

Ren'Py itself is a worktree of a Ren'Py checkout at `engine/renpy`, with the port's patches on top:

```bash
git -C ../renpy worktree add ../renpy-w10m/engine/renpy -b w10m-port f2fca1ba3
```

```bash
git -C engine/renpy am ../../patches/renpy/*.patch
```

Then build:

```bash
py -3.12 tools/build.py
```

That fetches every source, builds each library, links `RenPy.exe` and signs
`work/out/RenPy_<version>_ARM.appx`. `--list` names the steps. `tools/build.py sdl3 shell appx`
rebuilds only the named steps, and `--from shell` starts at one. The fourth part of the version
goes up on every package.

`tools/w10m/config.py` lists the environment variables that move things: the work directory, the
Ren'Py tree, the toolset, the SDKs and the certificate.

The patches: each third-party tree in `work/src` is a git repository whose release is tagged
`pristine`, and its patches are commits on top. To change one, commit in that tree, then run
`py -3.12 tools/export-patches.py <name>`. For Ren'Py, commit on `w10m-port` in `engine/renpy`.

## On the phone

The phone needs developer mode and the Device Portal. Over USB the portal is at
`http://127.0.0.1:10080`.

```bash
py -3.12 tools/phone.py install
```

Other commands:
- `launch`, `stop`, `logs`, `ls`, `get NAME`, `put FILE`, `rm NAME`, `mem` and `version`.
- `--package PyProbe_` aims any of them at a test app.

Logs, all in the app's LocalState:
- `renpy-w10m.log` holds the shell, SDL and the launcher: the importer, sound, touches, where
  the main thread is when it stops dispatching events, and Ren'Py's Python stack when it has
  stood still for 10 seconds.
- `log.txt` holds Ren'Py's own output.
- `traceback.txt` and `errors.txt` appear when Ren'Py has an error to report.
- Both logs are written a line at a time, so they can be read while the game runs.

[`tools/get-logs.py`](tools/get-logs.py) fetches them on any PC with Python 3, without this
repository: `py get-logs.py` for a phone on USB, `--portal https://<address>` for one on Wi-Fi.
It finds the IP-over-USB service's ports itself, says why the portal doesn't answer when it
doesn't, and `--setup-usb` (as administrator) adds the portal's ports to the service. Browsers
refuse `http://127.0.0.1:10080` as an unsafe port; `https://127.0.0.1:10443` works in them.

The app cannot open files the portal uploads into LocalState; it only sees their names. So
settings for a test run are files named `env.NAME=value`, which the app reads into its
environment:

| Flag | Effect |
|---|---|
| `env.RENPY_W10M_GAME=tutorial` | start that game instead of the launcher |
| `env.RENPY_W10M_TEST_START=the_question` | start the launcher, then that game, as a tap would |
| `env.SDL_W10M_ANGLE_DEVICE=fl9_3` | cap the Direct3D device at feature level 9_3, as a Lumia's: OpenGL ES 2 |
| `env.SDL_W10M_ANGLE_DEVICE=warp` | render with WARP instead of the GPU |

```bash
py -3.12 tools/phone.py flag env.RENPY_W10M_GAME=tutorial
```

An empty `screenshot.txt` in LocalState makes the app write `screenshot.png` every five seconds.

`leave.txt` in LocalState makes the app open the phone's Settings in front of itself every half
minute. The portal can only start other apps behind it, so this is how a suspension is driven
from the PC: `py -3.12 tools/phone.py launch` brings the app back, and that is the resume.

## Limitations

- ARM32 phones only. There is no x86 package for the emulator.
- No `ssl`, `ctypes`, `sqlite3` or `lzma` in the interpreter, so there are no HTTPS downloads or
  updates from inside a game. `hashlib`'s built-in algorithms are there.
- No text-to-speech, and no native file dialogs (tinyfiledialogs is left out).
- At feature level 9_3 (OpenGL ES 2) there are no mipmaps, because textures whose sides aren't
  powers of two can't have them there. So `blur` draws its child unblurred, a game shrunk
  well below its size looks grainier, and textures that should repeat are clamped instead.
- On WARP the game is drawn at half the screen's resolution, and heavy scenes are slow.
- A big game's first start takes minutes on a slow phone (Umineko: about one, compiling and
  loading its scripts), and it can use more memory than a 1 GB phone allows an app (Umineko:
  460 MB of 390), which the phone tolerates but may end.
- Movies a phone can't keep up with are blockier in fast motion (see *Movies* above).
- Saves live in `LocalState\saves\<save_directory>` and go away when the app is uninstalled.

## License

The port -- the shell, the SDL backend, the launcher, the build and the patches -- is under the
GNU General Public License, version 3 ([`LICENSE`](LICENSE)).

What it builds on keeps its own license, and its authors' notices stay in their files: Ren'Py
(MIT), SDL (zlib), CPython (PSF), FFmpeg and FriBidi (LGPL 2.1 or later), FreeType (the FreeType
License), HarfBuzz, libpng, libjpeg, libwebp, zlib, bzip2, Brotli, assimp and ANGLE (MIT- and
BSD-style licenses). All of them may be combined with GPLv3 code.
