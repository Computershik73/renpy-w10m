"""Everlasting Summer from its Steam release (Ren'Py 7.4.11, Python 2.7), as
a Ren'Py game directory for the Windows 10 Mobile port (Ren'Py 8, Python 3):

    EverlastingSummer/game/   .rpy decompiled from the release's .rpyc by
                              unrpyc 2.0.4 (all of them, the translations in
                              tl/ too), and from the release as they are:
                              archive.rpa (images and sound; Ren'Py 8 reads
                              RPA-3.0), fonts/, video/, the presplash images

Left out: mods/ (a Windows mod editor), cache/, renpygame/ (unused by the
scripts), and the .rpyc files themselves.

What Ren'Py 8 doesn't take from the decompiled scripts is fixed here:
dict.iteritems() becomes .items(), and show/scene statements with a colon
but no ATL block lose the colon.

The .rpyc files are decompiled first, out of the Steam directory:

    git clone --branch v2.0.4 https://github.com/CensoredUsername/unrpyc work/src/unrpyc
    (copy every .rpyc under "Everlasting Summer/game", but mods/ and cache/,
    to work/src/es-steam, keeping the directories)
    py -3.12 work/src/unrpyc/unrpyc.py -c work/src/es-steam

then the game is put together and bundled (it replaces any older copy in
LocalState, through .renpy-w10m-clean):

    py -3.12 tools/games/everlasting_summer.py "<Steam>/steamapps/common/Everlasting Summer/game" work/src/es-steam work/games/EverlastingSummer
    RENPY_W10M_GAMES="the_question;tutorial;<abs path>/work/games/EverlastingSummer" py -3.12 tools/build.py appx
"""

import re
import shutil
import sys
from pathlib import Path

STEAM = Path(sys.argv[1])
DECOMPILED = Path(sys.argv[2])
DEST = Path(sys.argv[3])

game = DEST / "game"
# A directory some shell is sitting in can't be removed, only emptied.
shutil.rmtree(DEST, ignore_errors=True)
game.mkdir(parents=True, exist_ok=True)

scripts = 0
for rpy in DECOMPILED.rglob("*.rpy"):
    target = game / rpy.relative_to(DECOMPILED)
    target.parent.mkdir(parents=True, exist_ok=True)
    shutil.copy2(rpy, target)
    scripts += 1

for name in ("archive.rpa", "presplash_background.jpg", "presplash_foreground.jpg"):
    shutil.copy2(STEAM / name, game / name)
for name in ("fonts", "video"):
    shutil.copytree(STEAM / name, game / name, dirs_exist_ok=True)


def drop_empty_atl(text):
    lines = text.split("\n")
    count = 0
    for i, line in enumerate(lines):
        if not re.match(r"\s*(show|scene)\b.*:\s*$", line):
            continue
        indent = len(line) - len(line.lstrip())
        following = next((l for l in lines[i + 1:] if l.strip()), "")
        if len(following) - len(following.lstrip()) <= indent:
            lines[i] = line.rstrip()[:-1].rstrip()
            count += 1
    return "\n".join(lines), count


iteritems = 0
emptied = 0
for rpy in game.rglob("*.rpy"):
    text = rpy.read_text(encoding="utf-8")
    new = text.replace(".iteritems()", ".items()")
    iteritems += text.count(".iteritems()")
    new, n = drop_empty_atl(new)
    emptied += n
    if new != text:
        rpy.write_text(new, encoding="utf-8", newline="")

(DEST / ".renpy-w10m-clean").write_text(
    "Replaces the copy in LocalState\\games instead of adding to it (w10m_main.sync).\n")

files = sum(1 for p in game.rglob("*") if p.is_file())
size = sum(p.stat().st_size for p in game.rglob("*") if p.is_file())
print(f"{DEST}: {files} files ({scripts} scripts), {size / 1048576:.0f} MB; "
      f"{iteritems} iteritems() replaced, {emptied} empty ATL blocks dropped")
