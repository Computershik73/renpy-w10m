#!/usr/bin/env python3
"""Fetches Ren'Py's logs from a Windows 10 Mobile phone, through the phone's
Device Portal, into a folder and a .zip next to it -- on any PC with
Python 3.6 or later; nothing else is needed.

    py get-logs.py                                 the phone on USB
    py get-logs.py --portal https://192.168.1.20   the phone on Wi-Fi
    py get-logs.py --portal https://192.168.1.20 --user NAME --password PASS

The address is the one the phone shows in Settings > Update & security >
For developers > Device Portal. If the portal asks for a user name and
password (Authentication on there), give them, or turn Authentication off
while you fetch the logs.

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
import ssl
import sys
import urllib.error
import urllib.parse
import urllib.request
import zipfile

LOGS = ["renpy-w10m.log", "log.txt", "traceback.txt", "errors.txt", "python.txt"]
USB = ["http://127.0.0.1:10080", "https://127.0.0.1:10443"]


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


def connect(args):
    for url in [args.portal] if args.portal else USB:
        portal = Portal(url, args.user, args.password)
        try:
            portal.get("/api/os/machinename")
            return portal
        except urllib.error.HTTPError as e:
            if e.code == 401:
                sys.exit(f"{url} wants a user name and password: --user NAME --password PASS")
            print(f"{url}: HTTP {e.code}")
        except (urllib.error.URLError, OSError) as e:
            print(f"{url}: {getattr(e, 'reason', e)}")
    sys.exit("No Device Portal answers. On USB, is the phone plugged in and unlocked? "
             "Otherwise give its address: --portal https://192.168.x.x")


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--portal", help="the Device Portal's address, e.g. https://192.168.1.20 (default: USB)")
    ap.add_argument("--user", help="the portal's user name, if it asks for one")
    ap.add_argument("--password", help="the portal's password")
    ap.add_argument("--out", help="where to put the logs (default: renpy-w10m-logs-DATE here)")
    args = ap.parse_args()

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
