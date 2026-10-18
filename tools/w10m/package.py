"""Turning a staged directory into a signed appx."""

import re
import shutil
from pathlib import Path

from . import appx, assets, config, fetch, msvc


def next_build_number(counter: Path) -> int:
    """
    The fourth field of the version: it goes up on every build and is never
    reused, so that installing over the previous package always works and
    a log line names exactly one package.
    """

    n = int(counter.read_text().strip() or 0) + 1 if counter.exists() else 1
    counter.parent.mkdir(parents=True, exist_ok=True)
    counter.write_text(f"{n}\n")
    return n


def stage_angle(stage: Path):
    """ANGLE's two DLLs, pointed at the package's plain-named C++ runtime."""

    angle = fetch.unpack("angle") / "bin" / "UAP" / "ARM"
    for name in ("libEGL.dll", "libGLESv2.dll"):
        shutil.copy(angle / name, stage / name)
        appx.rewrite_crt_imports(stage / name)


def make(stage: Path, manifest_template: Path, base_version: str, counter: Path, name: str, scratch: Path):
    """
    Writes the manifest with the next version into the stage, adds the
    assets, the C++ runtime and resources.pri, packs and signs. Returns the
    appx's path.
    """

    build = next_build_number(counter)
    version = f"{base_version}.{build}"

    manifest = manifest_template.read_text(encoding="utf-8")
    manifest = re.sub(r'(<Identity[^>]*?Version=")[0-9.]+(")', rf"\g<1>{version}\g<2>", manifest, count=1, flags=re.S)
    (stage / "AppxManifest.xml").write_text(manifest, encoding="utf-8")

    assets.make(stage / "Assets")
    appx.stage_crt(stage)
    appx.make_pri(stage, scratch / "pri")

    for p in list(stage.rglob("*.pdb")) + list(stage.rglob("*.map")) + list(stage.rglob("*.rsp")):
        p.unlink()

    pkg = config.OUT / f"{name}_{version}_ARM.appx"
    appx.pack(stage, pkg)
    appx.sign(pkg, appx.publisher_of(stage / "AppxManifest.xml"))
    msvc.say(f"    PACKAGE: {pkg} ({pkg.stat().st_size // 1024} KB)")
    return pkg
