"""Talk to the phone's Windows Device Portal (USB: http://127.0.0.1:10080).

    py tools/phone.py install [APPX]        install or update (the newest RenPy appx by default)
    py tools/phone.py launch                start the app
    py tools/phone.py stop                  end it
    py tools/phone.py ls [FOLDER]           list LocalState (or a folder under the app's data)
    py tools/phone.py get NAME... [--dir D] fetch files from LocalState (readable while it runs)
    py tools/phone.py put FILE [FOLDER]     upload a file into LocalState (or a folder under it)
    py tools/phone.py rm NAME...            delete files from LocalState
    py tools/phone.py flag env.NAME=value   an empty file of that name in LocalState: the app
                                            reads such names into its environment (w10m_main)
    py tools/phone.py logs [--dir D]        fetch renpy-w10m.log, log.txt, traceback.txt, errors.txt
    py tools/phone.py mem [--watch SEC]     the app's memory and the phone's
    py tools/phone.py version               the installed package

--package picks another package than Ren'Py's by its name's prefix (PyProbe_,
for one). Over Wi-Fi, name the portal first: --portal http://192.168.1.20,
or set RENPY_W10M_PORTAL.

Adapted from gecko-w10m's tools/phone.py.
"""

import argparse
import base64
import glob
import http.cookiejar
import json
import os
import ssl
import subprocess
import sys
import time
import urllib.error
import urllib.parse
import urllib.request
import uuid

PORTAL = os.environ.get("RENPY_W10M_PORTAL", "http://127.0.0.1:10080")
PORTAL_HTTPS = os.environ.get("RENPY_W10M_PORTAL_HTTPS", "https://127.0.0.1:10443")
PACKAGE_PREFIX = "RenPy_"
ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
OUT = os.path.join(ROOT, "work", "out")
LOGS = ["renpy-w10m.log", "log.txt", "traceback.txt", "errors.txt"]

_COOKIES = http.cookiejar.CookieJar()


def _opener():
    # Never through a proxy: the phone is on this desk or this network.
    return urllib.request.build_opener(
        urllib.request.ProxyHandler({}),
        urllib.request.HTTPSHandler(context=ssl._create_unverified_context()),
        urllib.request.HTTPCookieProcessor(_COOKIES),
    )


def _usb():
    return urllib.parse.urlsplit(PORTAL).hostname in ("127.0.0.1", "localhost")


def request(endpoint, data=None, method=None, headers=None, timeout=30, **params):
    global PORTAL
    query = endpoint + ("?" + urllib.parse.urlencode(params) if params else "")

    def send():
        req = urllib.request.Request(PORTAL + query, data=data, method=method, headers=dict(headers or {}))
        for c in _COOKIES:
            if c.name == "CSRF-Token":
                req.add_header("X-CSRF-Token", c.value)
        return _opener().open(req, timeout=timeout)

    try:
        return send()
    except urllib.error.URLError as e:
        # Over USB the portal is sometimes only on its HTTPS port.
        if (
            not _usb()
            or PORTAL == PORTAL_HTTPS
            or not isinstance(getattr(e, "reason", None), ConnectionRefusedError)
        ):
            raise
    PORTAL = PORTAL_HTTPS
    return send()


def get(endpoint, **params):
    with request(endpoint, **params) as r:
        return r.read()


def csrf():
    get("/api/os/machinename")


def b64(s):
    return base64.b64encode(s.encode("utf-8")).decode("ascii")


def package(required=True):
    pkgs = json.loads(get("/api/app/packagemanager/packages"))["InstalledPackages"]
    for p in pkgs:
        if p["PackageFullName"].startswith(PACKAGE_PREFIX):
            return p
    if required:
        sys.exit(f"no {PACKAGE_PREFIX}* package is installed on the phone")
    return None


def winappdeploycmd():
    found = sorted(glob.glob(r"C:\Program Files (x86)\Windows Kits\10\bin\10.*\x86\WinAppDeployCmd.exe"))
    if not found:
        sys.exit("WinAppDeployCmd.exe not found in the Windows Kits")
    # 10.0.16299's is the one known to talk to Windows 10 Mobile.
    for path in found:
        if "10.0.16299.0" in path:
            return path
    return found[-1]


def install_through_portal(appx):
    name = os.path.basename(appx)
    csrf()
    boundary = uuid.uuid4().hex
    with open(appx, "rb") as f:
        payload = f.read()
    body = (
        (
            f'--{boundary}\r\nContent-Disposition: form-data; name="{name}"; '
            f'filename="{name}"\r\nContent-Type: application/octet-stream\r\n\r\n'
        ).encode()
        + payload
        + f"\r\n--{boundary}--\r\n".encode()
    )
    started = time.time()
    request(
        "/api/app/packagemanager/package",
        data=body,
        method="POST",
        timeout=1800,
        headers={"Content-Type": f"multipart/form-data; boundary={boundary}"},
        package=name,
    ).close()
    print(f"uploaded {len(payload) / 2**20:.0f} MB in {time.time() - started:.0f} s")
    while True:
        time.sleep(3)
        try:
            with request("/api/app/packagemanager/state") as r:
                if r.status == 204:
                    continue
                text = r.read().decode("utf-8", "replace")
        except urllib.error.HTTPError as e:
            print("install failed:", e.code, e.read().decode("utf-8", "replace").strip())
            return 1
        try:
            state = json.loads(text)
        except ValueError:
            state = {}
        print("install:", state.get("Reason") or text.strip())
        return 0 if state.get("Success", True) else 1


def cmd_install(a):
    appx = a.appx
    if not appx:
        candidates = glob.glob(os.path.join(OUT, f"{PACKAGE_PREFIX}*_ARM.appx"))
        if not candidates:
            sys.exit(f"no {PACKAGE_PREFIX}*_ARM.appx in {OUT}")
        appx = max(candidates, key=os.path.getmtime)
    print(f"installing {os.path.basename(appx)} on {PORTAL}")
    # The portal first: 760 MB in 25 s over USB, where WinAppDeployCmd copied
    # for minutes and was refused (E_ACCESSDENIED) at the end.
    code = 1
    try:
        code = install_through_portal(appx)
    except OSError as e:
        print("the portal would not take it:", e)
    if code and _usb():
        # WinAppDeployCmd talks to the phone's deployment service, not to the
        # portal, so this works while the portal doesn't: update, and install
        # if there is nothing to update.
        for verb in ("update", "install"):
            r = subprocess.run(
                [winappdeploycmd(), verb, "-file", appx, "-ip", "127.0.0.1"], capture_output=True, text=True
            )
            text = (r.stdout + r.stderr).strip()
            code = r.returncode
            if code == 0:
                break
        print(text.splitlines()[-1] if text else "")
        if code:
            print(text)
    try:
        p = package(required=False)
        print("now on the phone:", p["PackageFullName"] if p else "nothing")
    except OSError as e:
        print("the portal does not answer:", e)
    return code


def cmd_launch(a):
    p = package()
    csrf()
    request(
        "/api/taskmanager/app", method="POST", data=b"", appid=b64(p["PackageRelativeId"]), package=b64(p["PackageFullName"])
    ).close()
    print("launched", p["PackageRelativeId"])


def cmd_stop(a):
    p = package()
    csrf()
    try:
        request("/api/taskmanager/app", method="DELETE", package=b64(p["PackageFullName"])).close()
    except urllib.error.HTTPError as e:
        print("stop:", e.code)
    print("stopped", p["PackageFullName"])


def cmd_uninstall(a):
    p = package()
    csrf()
    request("/api/app/packagemanager/package", method="DELETE", package=p["PackageFullName"]).close()
    print("uninstalled", p["PackageFullName"])


def _folder(f):
    f = f or "LocalState"
    return "\\" + f.strip("\\/").replace("/", "\\")


def cmd_ls(a):
    p = package()
    data = json.loads(
        get(
            "/api/filesystem/apps/files",
            knownfolderid="LocalAppData",
            packagefullname=p["PackageFullName"],
            path=_folder(a.folder),
        )
    )
    for item in data.get("Items", []):
        kind = "<dir>" if item.get("Type", 0) & 0x10 else f"{item.get('FileSize', 0):>10}"
        print(f"{kind:>10}  {item['Name']}")


def fetch(pfn, folder, name):
    return get(
        "/api/filesystem/apps/file", knownfolderid="LocalAppData", packagefullname=pfn, filename=name, path=folder
    )


def cmd_get(a):
    p = package()
    out_dir = a.dir or os.path.join(ROOT, "work", "phone")
    os.makedirs(out_dir, exist_ok=True)
    rc = 0
    for name in a.names:
        folder, _, base = name.replace("/", "\\").rpartition("\\")
        try:
            data = fetch(p["PackageFullName"], _folder(folder or "LocalState"), base)
        except urllib.error.HTTPError as e:
            print(f"{name}: HTTP {e.code}")
            rc = 1
            continue
        out = os.path.join(out_dir, base)
        with open(out, "wb") as f:
            f.write(data)
        print(f"{name}: {len(data)} bytes -> {out}")
        if a.print:
            sys.stdout.write(data.decode("utf-8", "replace"))
    return rc


def cmd_logs(a):
    a.names = LOGS
    a.print = False
    cmd_get(a)


def cmd_put(a):
    p = package()
    name = os.path.basename(a.file)
    with open(a.file, "rb") as f:
        payload = f.read()
    csrf()
    boundary = uuid.uuid4().hex
    body = (
        (
            f'--{boundary}\r\nContent-Disposition: form-data; name="{name}"; '
            f'filename="{name}"\r\nContent-Type: application/octet-stream\r\n\r\n'
        ).encode()
        + payload
        + f"\r\n--{boundary}--\r\n".encode()
    )
    try:
        request(
            "/api/filesystem/apps/file",
            data=body,
            method="POST",
            timeout=600,
            headers={"Content-Type": f"multipart/form-data; boundary={boundary}"},
            knownfolderid="LocalAppData",
            packagefullname=p["PackageFullName"],
            path=_folder(a.folder),
        ).close()
    except urllib.error.HTTPError as e:
        # Some phones write the file and answer 500 anyway; see below.
        print(f"portal answered HTTP {e.code}")
    if fetch(p["PackageFullName"], _folder(a.folder), name) != payload:
        sys.exit(f"the phone did not take {name}")
    print(f"{name}: {len(payload)} bytes -> {_folder(a.folder)}")


def cmd_rm(a):
    p = package()
    csrf()
    for name in a.names:
        folder, _, base = name.replace("/", chr(92)).rpartition(chr(92))
        try:
            request(
                "/api/filesystem/apps/file",
                method="DELETE",
                knownfolderid="LocalAppData",
                packagefullname=p["PackageFullName"],
                filename=base,
                path=_folder(folder or "LocalState"),
            ).close()
            print("removed", name)
        except urllib.error.HTTPError as e:
            print(f"{name}: HTTP {e.code}")


def cmd_flag(a):
    """
    A file in LocalState whose name is the setting (env.NAME=value): the app
    may see what the portal uploads, but not read it.
    """

    import tempfile

    p = package()
    with tempfile.TemporaryDirectory() as d:
        for flag in a.flags:
            path = os.path.join(d, flag)
            open(path, "wb").close()
            a2 = argparse.Namespace(file=path, folder=None)
            cmd_put(a2)


def mb(v):
    return v / 2**20


def cmd_mem(a):
    while True:
        stamp = time.strftime("%H:%M:%S")
        procs = json.loads(get("/api/resourcemanager/processes"))["Processes"]
        perf = json.loads(get("/api/resourcemanager/systemperf"))
        page = perf.get("PageSize", 4096)
        ours = [p for p in procs if (p.get("PackageFullName") or "").startswith(PACKAGE_PREFIX)]
        if not ours:
            print(f"{stamp} the app is not running")
        for p in ours:
            print(
                f"{stamp} app: private {mb(p.get('PrivateWorkingSet', 0)):.0f} MB, "
                f"working set {mb(p.get('WorkingSetSize', 0)):.0f} MB, "
                f"commit {mb(p.get('TotalCommit', 0)):.0f} MB, cpu {p.get('CPUUsage', 0):.0f}%"
            )
        print(
            f"{stamp} phone: {mb(perf.get('AvailablePages', 0) * page):.0f} MB free of "
            f"{mb(perf.get('TotalPages', 0) * page):.0f} MB, cpu {perf.get('CpuLoad', 0)}%"
        )
        if not a.watch:
            break
        time.sleep(a.watch)


def cmd_version(a):
    print(package()["PackageFullName"])


def main():
    global PORTAL, PACKAGE_PREFIX
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--portal", help="the phone's Device Portal, e.g. http://192.168.1.20")
    ap.add_argument("--package", help="the package's name prefix (default RenPy_)")
    sub = ap.add_subparsers(dest="cmd", required=True)
    sub.add_parser("version")
    p = sub.add_parser("install")
    p.add_argument("appx", nargs="?")
    sub.add_parser("launch")
    sub.add_parser("stop")
    sub.add_parser("uninstall")
    p = sub.add_parser("ls")
    p.add_argument("folder", nargs="?")
    p = sub.add_parser("get")
    p.add_argument("names", nargs="+")
    p.add_argument("--dir")
    p.add_argument("--print", action="store_true")
    p = sub.add_parser("put")
    p.add_argument("file")
    p.add_argument("folder", nargs="?")
    p = sub.add_parser("rm")
    p.add_argument("names", nargs="+")
    p = sub.add_parser("flag")
    p.add_argument("flags", nargs="+", help="file names, e.g. env.RENPY_W10M_GAME=the_question")
    p = sub.add_parser("logs")
    p.add_argument("--dir")
    p = sub.add_parser("mem")
    p.add_argument("--watch", type=float, default=0)
    a = ap.parse_args()
    if a.portal:
        PORTAL = a.portal.rstrip("/")
    if a.package:
        PACKAGE_PREFIX = a.package
    handlers = {
        "version": cmd_version,
        "install": cmd_install,
        "launch": cmd_launch,
        "stop": cmd_stop,
        "uninstall": cmd_uninstall,
        "ls": cmd_ls,
        "get": cmd_get,
        "put": cmd_put,
        "logs": cmd_logs,
        "mem": cmd_mem,
        "rm": cmd_rm,
        "flag": cmd_flag,
    }
    sys.exit(handlers[a.cmd](a) or 0)


if __name__ == "__main__":
    main()
