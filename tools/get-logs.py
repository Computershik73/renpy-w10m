#!/usr/bin/env python3
"""Fetches Ren'Py's logs from a Windows 10 Mobile phone, through the phone's
Device Portal, into a folder and a .zip next to it -- on any PC with
Python 3.7 or later; nothing else is needed.

    py get-logs.py                                 the phone on USB
    py get-logs.py --setup-usb                     (as administrator) make USB
                                                   reach the portal, then fetch
    py get-logs.py --portal https://192.168.1.20   the phone on Wi-Fi
    py get-logs.py --portal https://192.168.1.20 --user NAME --password PASS

On USB the portal is reached through the "Windows Phone IP over USB
Transport" service (IpOverUsbSvc, from the Windows 10 SDK: Windows IP Over
USB-x86_en-us.msi), which forwards ports of this PC to the phone -- usually
127.0.0.1:10080 to its port 80 and 127.0.0.1:10443 to 443. The script reads
those ports from the service's settings; when there are none for the portal,
--setup-usb adds them and restarts the service. When nothing answers, it says
why, as far as this PC can tell.

(Browsers refuse http://127.0.0.1:10080 as an "unsafe port"; the same portal
opens in one at https://127.0.0.1:10443. Python has no such list.)

What it fetches, from the app's LocalState: renpy-w10m.log (the shell, SDL,
the importer), log.txt (Ren'Py), traceback.txt and errors.txt (Ren'Py's
errors, when there are any), python.txt, and the list of files there.
"""

import argparse
import base64
import datetime
import http.cookiejar
import json
import os
import re
import ssl
import subprocess
import sys
import time
import urllib.error
import urllib.parse
import urllib.request
import zipfile

LOGS = ["renpy-w10m.log", "log.txt", "traceback.txt", "errors.txt", "python.txt"]
USB = ["http://127.0.0.1:10080", "https://127.0.0.1:10443"]
SERVICE = "IpOverUsbSvc"

# The service is 32-bit and reads its port mappings from these keys, in the
# registry's 32-bit view (WOW6432Node on a 64-bit Windows).
MAPPING_KEYS = ["IpOverUsbSdk", "IpOverUsb", "IpOverUsbKit"]


class Portal:
    def __init__(self, url, user, password):
        self.url = url.rstrip("/")
        self.headers = {}
        if user:
            token = base64.b64encode(f"{user}:{password or ''}".encode("utf-8")).decode("ascii")
            self.headers["Authorization"] = "Basic " + token
        # Never through a proxy, and the portal's certificate is its own.
        self.opener = urllib.request.build_opener(
            urllib.request.ProxyHandler({}),
            urllib.request.HTTPSHandler(context=ssl._create_unverified_context()),
            urllib.request.HTTPCookieProcessor(http.cookiejar.CookieJar()),
        )

    def get(self, endpoint, **params):
        query = endpoint + ("?" + urllib.parse.urlencode(params) if params else "")
        req = urllib.request.Request(self.url + query, headers=self.headers)
        with self.opener.open(req, timeout=60) as r:
            return r.read()


# USB: the IP-over-USB service and its port mappings.

def usb_mappings():
    """
    The portal's addresses on this PC, from the service's mappings to the
    phone's ports 80 and 443: a list of URLs, possibly empty.
    """

    if sys.platform != "win32":
        return []

    import winreg

    rv = []
    for view in (winreg.KEY_WOW64_32KEY, winreg.KEY_WOW64_64KEY):
        for name in MAPPING_KEYS:
            try:
                key = winreg.OpenKey(winreg.HKEY_LOCAL_MACHINE, "SOFTWARE\\Microsoft\\" + name, 0,
                                     winreg.KEY_READ | view)
            except OSError:
                continue
            with key:
                i = 0
                while True:
                    try:
                        sub = winreg.EnumKey(key, i)
                    except OSError:
                        break
                    i += 1
                    try:
                        with winreg.OpenKey(key, sub, 0, winreg.KEY_READ | view) as k:
                            local = winreg.QueryValueEx(k, "LocalPort")[0]
                            dest = winreg.QueryValueEx(k, "DestinationPort")[0]
                    except OSError:
                        continue
                    if dest == 80:
                        url = f"http://127.0.0.1:{local}"
                    elif dest == 443:
                        url = f"https://127.0.0.1:{local}"
                    else:
                        continue
                    if url not in rv:
                        rv.append(url)
    return rv


def usb_service():
    """'running', 'stopped', 'missing', or None off Windows."""

    if sys.platform != "win32":
        return None
    r = subprocess.run(["sc", "query", SERVICE], stdout=subprocess.PIPE, stderr=subprocess.STDOUT)
    text = r.stdout.decode("ascii", "replace")
    if r.returncode == 1060:
        return "missing"
    # The state's name is in English whatever the language of Windows.
    return "running" if re.search(r"\b4\s+RUNNING\b", text) else "stopped"


def is_admin():
    try:
        import ctypes
        return bool(ctypes.windll.shell32.IsUserAnAdmin())
    except Exception:
        return False


def setup_usb():
    """Adds the portal's mappings (10080 to 80, 10443 to 443) and restarts the service."""

    if sys.platform != "win32":
        sys.exit("--setup-usb is for Windows.")
    if usb_service() == "missing":
        sys.exit(f"The {SERVICE} service is not installed on this PC. It comes with the Windows 10 SDK: "
                 "install 'Windows IP Over USB-x86_en-us.msi', then run this again.")
    if not is_admin():
        sys.exit("--setup-usb changes the service's settings: run it from a command prompt opened as administrator.")

    import winreg

    for name, local, dest in (("Web", 10080, 80), ("WebHttps", 10443, 443)):
        path = "SOFTWARE\\Microsoft\\IpOverUsbSdk\\" + name
        with winreg.CreateKeyEx(winreg.HKEY_LOCAL_MACHINE, path, 0,
                                winreg.KEY_WRITE | winreg.KEY_WOW64_32KEY) as k:
            winreg.SetValueEx(k, "LocalAddress", 0, winreg.REG_SZ, "127.0.0.1")
            winreg.SetValueEx(k, "LocalPort", 0, winreg.REG_DWORD, local)
            winreg.SetValueEx(k, "DestinationAddress", 0, winreg.REG_SZ, "127.0.0.1")
            winreg.SetValueEx(k, "DestinationPort", 0, winreg.REG_DWORD, dest)
        print(f"mapping {name}: 127.0.0.1:{local} -> phone:{dest}")

    subprocess.run(["sc", "stop", SERVICE], stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    time.sleep(3)
    r = subprocess.run(["sc", "start", SERVICE], stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    if r.returncode not in (0, 1056):  # 1056: already running
        sys.exit(f"The {SERVICE} service would not start (sc start: {r.returncode}).")
    print(f"{SERVICE} restarted; waiting for it to reach the phone")
    time.sleep(8)


def why_no_usb(mapped):
    """What this PC can tell about a USB portal that doesn't answer."""

    state = usb_service()
    if state is None:
        return "Over USB the portal needs Windows on this PC; give the phone's Wi-Fi address with --portal."
    if state == "missing":
        return (f"The {SERVICE} service (Windows Phone IP over USB Transport) is not installed on this PC. "
                "It comes with the Windows 10 SDK: install 'Windows IP Over USB-x86_en-us.msi', then run "
                "this again -- or use the phone's Wi-Fi address with --portal.")
    if state == "stopped":
        return (f"The {SERVICE} service is installed but not running. Start it from a command prompt "
                f"opened as administrator (sc start {SERVICE}), or run this script there with --setup-usb.")
    if not mapped:
        return ("The USB service runs, but nothing forwards the portal's ports to the phone. Run this "
                "script again from a command prompt opened as administrator, with --setup-usb.")
    return ("The USB service runs and forwards the portal's ports, but the phone doesn't answer. On the "
            "phone: unlock it; in Settings > Update & security > For developers, Developer mode on, "
            "Device discovery on, Device Portal on. Then unplug the cable and plug it in again.")


def connect(args):
    if args.portal:
        urls = [args.portal]
        mapped = None
    else:
        mapped = usb_mappings()
        urls = mapped + [u for u in USB if u not in mapped]
        print("USB:", ", ".join(urls))

    # A phone just plugged in or unlocked takes a few seconds to answer.
    for attempt in range(3):
        for url in urls:
            portal = Portal(url, args.user, args.password)
            try:
                portal.get("/api/os/machinename")
                print("connected to", url)
                return portal
            except urllib.error.HTTPError as e:
                if e.code == 401:
                    sys.exit(f"{url} wants a user name and password: --user NAME --password PASS")
                print(f"{url}: HTTP {e.code}")
            except (urllib.error.URLError, OSError) as e:
                if attempt == 2:
                    print(f"{url}: {getattr(e, 'reason', e)}")
        if attempt < 2:
            time.sleep(4)

    if args.portal:
        sys.exit(f"{args.portal} doesn't answer: is the phone on the same network, and the address the "
                 "one the phone shows under For developers > Device Portal?")
    sys.exit(why_no_usb(mapped))


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--portal", help="the Device Portal's address, e.g. https://192.168.1.20 (default: USB)")
    ap.add_argument("--user", help="the portal's user name, if it asks for one")
    ap.add_argument("--password", help="the portal's password")
    ap.add_argument("--out", help="where to put the logs (default: renpy-w10m-logs-DATE here)")
    ap.add_argument("--setup-usb", action="store_true",
                    help="(as administrator) forward the portal's ports over USB, then fetch")
    args = ap.parse_args()

    if args.setup_usb:
        setup_usb()

    portal = connect(args)
    packages = json.loads(portal.get("/api/app/packagemanager/packages"))["InstalledPackages"]
    renpy = [p for p in packages if p["PackageFullName"].startswith("RenPy_")]
    if not renpy:
        sys.exit("Ren'Py is not installed on this phone.")
    pfn = renpy[0]["PackageFullName"]
    print("found", pfn)

    out = args.out or "renpy-w10m-logs-" + datetime.datetime.now().strftime("%Y%m%d-%H%M%S")
    os.makedirs(out, exist_ok=True)

    listing = json.loads(portal.get("/api/filesystem/apps/files", knownfolderid="LocalAppData",
                                    packagefullname=pfn, path="\\LocalState"))
    with open(os.path.join(out, "LocalState.txt"), "w", encoding="utf-8") as f:
        f.write(pfn + "\n")
        for item in listing.get("Items", []):
            kind = "<dir>" if item.get("Type", 0) & 0x10 else str(item.get("FileSize", 0))
            f.write(f"{kind:>12}  {item['Name']}\n")
    present = {item["Name"] for item in listing.get("Items", [])}

    for name in LOGS:
        if name not in present:
            continue
        try:
            data = portal.get("/api/filesystem/apps/file", knownfolderid="LocalAppData",
                              packagefullname=pfn, filename=name, path="\\LocalState")
        except urllib.error.HTTPError as e:
            print(f"{name}: HTTP {e.code}")
            continue
        with open(os.path.join(out, name), "wb") as f:
            f.write(data)
        print(f"{name}: {len(data)} bytes")

    archive = out.rstrip("/\\") + ".zip"
    with zipfile.ZipFile(archive, "w", zipfile.ZIP_DEFLATED) as z:
        for name in sorted(os.listdir(out)):
            z.write(os.path.join(out, name), name)

    # The lines most often asked about, to paste if sending the zip is awkward.
    shell_log = os.path.join(out, "renpy-w10m.log")
    if os.path.exists(shell_log):
        with open(shell_log, encoding="utf-8", errors="replace") as f:
            lines = [l.rstrip() for l in f if "import:" in l or "CRASH" in l or "exit" in l]
        if lines:
            print("\nfrom renpy-w10m.log:")
            for l in lines[-20:]:
                print("   ", l[:300])

    print(f"\nsaved in {os.path.abspath(out)} and {os.path.abspath(archive)}")


if __name__ == "__main__":
    main()
