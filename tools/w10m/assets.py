"""The package's tile, logo and splash images, made from Ren'Py's own icon."""

from pathlib import Path

from . import config

# (file, width, height, how much of the shorter side the icon fills)
IMAGES = [
    ("StoreLogo.png", 50, 50, 1.0),
    ("Square44x44Logo.png", 44, 44, 1.0),
    ("Square71x71Logo.png", 71, 71, 0.8),
    ("Square150x150Logo.png", 150, 150, 0.7),
    ("Square310x310Logo.png", 310, 310, 0.6),
    ("Wide310x150Logo.png", 310, 150, 0.75),
    ("SplashScreen.png", 620, 300, 0.75),
]


def make(dest: Path, renpy: Path = None):
    from PIL import Image

    renpy = Path(renpy or config.RENPY)
    icon = Image.open(renpy / "launcher" / "game" / "images" / "window-icon.png").convert("RGBA")

    dest.mkdir(parents=True, exist_ok=True)
    for name, w, h, fill in IMAGES:
        out = dest / name
        if out.exists():
            continue
        side = int(min(w, h) * fill)
        im = Image.new("RGBA", (w, h), (0, 0, 0, 0))
        scaled = icon.resize((side, side), Image.LANCZOS)
        im.paste(scaled, ((w - side) // 2, (h - side) // 2), scaled)
        im.save(out)
