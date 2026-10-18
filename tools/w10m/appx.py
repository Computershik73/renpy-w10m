"""Staging, packing and signing an appx for Windows 10 Mobile.

What gecko-w10m learned on the phones applies here unchanged:

* The C++ runtime comes from the VCLibs framework package (ARM32, built for
  the app container), but under the plain DLL names: a Lumia on 1607 never
  loads an _app-named runtime from the package itself, it resolves those
  names through the framework package, which this package does not depend
  on. msvcp140's import of vcruntime140_app.dll is rewritten in place.
* resources.pri is built from the manifest and the assets alone.
* makeappx packs, signtool signs, with a certificate whose subject is
  exactly the manifest's Publisher.
"""

import re
import shutil
import subprocess
import zipfile
from pathlib import Path

from . import config, msvc

# The runtime DLLs the VCLibs package carries, and the names they get here.
CRT = {
    "vcruntime140_app.dll": "vcruntime140.dll",
    "msvcp140_app.dll": "msvcp140.dll",
}


def _rewrite_imports(path: Path, names: dict[str, str]):
    """Rewrites imported DLL names in place, NUL-padded to the same length."""

    data = path.read_bytes()
    for old, new in names.items():
        assert len(new) <= len(old)
        pat = re.compile(re.escape(old.encode("ascii")), re.IGNORECASE)
        data = pat.sub(lambda m: new.encode("ascii") + bytes(len(old) - len(new)), data)
    path.write_bytes(data)


def stage_crt(stage: Path):
    if not config.VCLIBS.exists():
        raise msvc.BuildError(f"the VCLibs ARM package is missing: {config.VCLIBS}")

    with zipfile.ZipFile(config.VCLIBS) as z:
        for src, dst in CRT.items():
            (stage / dst).write_bytes(z.read(src))

    _rewrite_imports(stage / "msvcp140.dll", {"vcruntime140_app.dll": "vcruntime140.dll"})


def rewrite_crt_imports(binary: Path):
    """
    A prebuilt binary made for the store (ANGLE) imports the _app names;
    point it at the plain-named copies in the package.
    """

    _rewrite_imports(
        binary,
        {
            "vcruntime140_app.dll": "vcruntime140.dll",
            "msvcp140_app.dll": "msvcp140.dll",
        },
    )


def make_pri(stage: Path, scratch: Path):
    """resources.pri, built from the manifest and the assets only."""

    if scratch.exists():
        shutil.rmtree(scratch)
    (scratch / "Assets").mkdir(parents=True)
    shutil.copy(stage / "AppxManifest.xml", scratch / "AppxManifest.xml")
    for f in (stage / "Assets").iterdir():
        shutil.copy(f, scratch / "Assets" / f.name)

    cfg = scratch / "priconfig.xml"
    msvc.run([msvc.MAKEPRI, "createconfig", "/cf", cfg, "/dq", "en-US", "/pv", "10.0.0", "/o"], quiet=True)
    msvc.run(
        [
            msvc.MAKEPRI,
            "new",
            "/pr",
            scratch,
            "/cf",
            cfg,
            "/mn",
            scratch / "AppxManifest.xml",
            "/of",
            stage / "resources.pri",
            "/o",
        ],
        quiet=True,
    )
    shutil.rmtree(scratch)


def pack(stage: Path, appx: Path):
    appx.parent.mkdir(parents=True, exist_ok=True)
    if appx.exists():
        appx.unlink()
    msvc.run([msvc.MAKEAPPX, "pack", "/d", stage, "/p", appx, "/o", "/nv"], quiet=True)


def ensure_certificate(publisher: str):
    """
    The signing certificate. gecko-w10m's is used when it is there (the
    phone already trusts it); otherwise a self-signed one is made for the
    manifest's Publisher, with the .cer to install on the phone beside it.
    """

    pfx = config.PFX
    if pfx.exists():
        return pfx

    pfx = config.ROOT / "app" / "RenPyW10m" / "RenPy.pfx"
    if pfx.exists():
        return pfx

    script = f"""
$cert = New-SelfSignedCertificate -Type Custom -Subject '{publisher}' `
    -KeyUsage DigitalSignature -FriendlyName 'Ren''Py W10M' `
    -CertStoreLocation 'Cert:\\CurrentUser\\My' `
    -TextExtension @('2.5.29.37={{text}}1.3.6.1.5.5.7.3.3', '2.5.29.19={{text}}')
$pw = ConvertTo-SecureString -String '{config.PFX_PASSWORD}' -Force -AsPlainText
Export-PfxCertificate -Cert $cert -FilePath '{pfx}' -Password $pw | Out-Null
Export-Certificate -Cert $cert -FilePath '{pfx.with_suffix(".cer")}' | Out-Null
"""
    subprocess.run(["powershell", "-NoProfile", "-Command", script], check=True)
    return pfx


def sign(appx: Path, publisher: str):
    pfx = ensure_certificate(publisher)
    msvc.run([msvc.SIGNTOOL, "sign", "/fd", "SHA256", "/f", pfx, "/p", config.PFX_PASSWORD, appx], quiet=True)

    with zipfile.ZipFile(appx) as z:
        if "AppxSignature.p7x" not in z.namelist():
            raise msvc.BuildError(f"{appx} is not signed")

    cer = pfx.with_suffix(".cer")
    if cer.exists():
        shutil.copy(cer, appx.parent / cer.name)


def publisher_of(manifest: Path) -> str:
    text = manifest.read_text(encoding="utf-8")
    m = re.search(r'<Identity[^>]*?Publisher="([^"]+)"', text, re.S)
    return m.group(1)
