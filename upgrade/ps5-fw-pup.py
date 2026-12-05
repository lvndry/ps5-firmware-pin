#!/usr/bin/env python3
"""
ps5-fw-pup: download and check a PS5 firmware file (PUP) for a USB install.

A retail PS5 only installs firmware that is the same as or newer than what it
runs: it refuses an older PUP (error SU-101267-7 or SU-101269-9). This script
cannot downgrade a console. Use it to fetch and check a specific newer
firmware, for example 13.60 -> 14.10 while 14.20 is the latest.

Any firmware change wipes the jailbreak: you re-run your exploit and reload
payloads afterward. Your games and saves are not touched.

Sony only links the latest firmware, so earlier versions come from a PS5
homebrew mirror (e.g. PSXHAX). Download it with this script, or download it
yourself and check it:

  python3 upgrade/ps5-fw-pup.py --url https://mirror.example/PS5UPDATE.PUP
  python3 upgrade/ps5-fw-pup.py --verify /path/to/PS5UPDATE.PUP --md5

USB install:
  1. Format a USB stick as exFAT or FAT32
  2. Put the file at this exact path on the stick:
         USB:/PS5/UPDATE/PS5UPDATE.PUP
  3. PS5: Settings > System > System Software and Updates >
         Install Update from USB Drive
  4. After install + reboot: re-jailbreak, reload payloads, done.

No dependencies, stdlib only (Python 3.8+).
"""

from __future__ import annotations

import argparse
import hashlib
import http.client
import os
import sys
import time
import urllib.request

MIN_PUP_BYTES = 512 * 1024 * 1024
PUP_MAGIC = b"SLB2"

REJAILBREAK_CHECKLIST = """
After the console reboots into the new firmware, the jailbreak is GONE
(firmware changes wipe it). Checklist:

  1. Run your exploit (Relapse: launch the Relapse Installer app)
  2. Load your payloads (ftpsrv, shsrv, ShadowMountPlus, whatever you run)
  3. ShadowMountPlus re-mounts your game dumps automatically. Check the
     home screen for your apps
  4. Re-apply the firmware pin if you were using it:
         python3 pin/ps5-fw-pin.py --host <PS5 IP>
     (and flip Automatic Downloads back to Off in Settings)
"""

USB_INSTRUCTIONS = """
== Install on the PS5 ==
  1. USB stick formatted as exFAT or FAT32, file at this path from the stick root:
         PS5/UPDATE/PS5UPDATE.PUP
     (rename your file to PS5UPDATE.PUP if needed)
  2. PS5: Settings > System > System Software and Updates
         > Install Update from USB Drive
  3. Don't turn the console off while it installs. It reboots by itself.

NOTE: a retail PS5 refuses firmware older than the one it runs
(SU-101267-7 or SU-101269-9). If you see either code with a file that
passed --verify, the file is fine: the console is blocking a downgrade.
"""

def verify_pup(path: str) -> tuple[bool, str]:
    """Catch bad downloads (stubs, HTML error pages, truncated files). Returns (ok, reason)."""
    if not os.path.isfile(path):
        return False, f"no such file: {path}"
    size = os.path.getsize(path)
    if size < MIN_PUP_BYTES:
        return False, (f"only {size:,} bytes, a real PUP is about 1 GB "
                       f"(this looks like a stub or an error page)")
    with open(path, "rb") as pup_file:
        head = pup_file.read(64)
    if head[:4] != PUP_MAGIC:
        if head.lstrip().lower().startswith((b"http", b"<!do", b"<htm")):
            return False, "file starts with HTML: the server returned a web page, not the PUP"
        return False, ("missing PUP header (expected magic "
                       f"{PUP_MAGIC.decode()!r}): the file is truncated, corrupted, or not a PUP")
    return True, f"{size:,} bytes"


def md5_of(path: str) -> str:
    digest = hashlib.md5()
    with open(path, "rb") as pup_file:
        for chunk in iter(lambda: pup_file.read(1 << 20), b""):
            digest.update(chunk)
    return digest.hexdigest()


def download(url: str, dest: str) -> None:
    print(f"downloading {url}")
    print(f"          -> {dest}")
    partial_path = dest + ".part"
    request = urllib.request.Request(url, headers={"User-Agent": "Mozilla/5.0"})
    start = time.time()
    with urllib.request.urlopen(request, timeout=30) as response, open(partial_path, "wb") as out:
        total = int(response.headers.get("Content-Length") or 0)
        received = 0
        while True:
            chunk = response.read(1 << 20)
            if not chunk:
                break
            out.write(chunk)
            received += len(chunk)
            rate = received / max(time.time() - start, 0.001) / 1024 / 1024
            progress = f"{received/1024**3:6.2f} / {total/1024**3:.2f} GB" if total else f"{received/1024**3:6.2f} GB"
            print(f"\r  {progress}  @ {rate:.1f} MB/s", end="", flush=True)
    print()
    if total and received != total:
        raise OSError(f"connection dropped after {received:,} of {total:,} bytes")
    os.replace(partial_path, dest)
    print(f"downloaded {received:,} bytes in {time.time()-start:.0f}s")


def finish(path: str, show_md5: bool) -> None:
    if show_md5:
        print("md5:", md5_of(path))
    print(USB_INSTRUCTIONS)
    print(REJAILBREAK_CHECKLIST)


def main() -> int:
    parser = argparse.ArgumentParser(description="Download and check a PS5 firmware PUP for a USB install (same or newer firmware only).")
    source = parser.add_mutually_exclusive_group(required=True)
    source.add_argument("--url", help="PUP download link, from a PS5 homebrew mirror")
    source.add_argument("--verify", metavar="PATH", help="check a PUP you already have and exit")
    parser.add_argument("--md5", action="store_true", help="print the MD5 to compare with the mirror's checksum")
    parser.add_argument("-o", "--out", default="PS5UPDATE.PUP", help="output filename (default: PS5UPDATE.PUP)")
    args = parser.parse_args()

    if args.verify:
        ok, reason = verify_pup(args.verify)
        print(("OK  " if ok else "FAIL") + f" {args.verify}: {reason}")
        if not ok:
            return 1
        finish(args.verify, args.md5)
        return 0

    dest = args.out
    if os.path.exists(dest):
        ok, reason = verify_pup(dest)
        if ok:
            print(f"{dest} already present and looks valid ({reason}). Skipping download.")
            finish(dest, args.md5)
            return 0
        print(f"{dest} exists but fails the check ({reason}). Downloading it again.")

    try:
        download(args.url, dest)
    except (OSError, http.client.HTTPException) as error:
        print(f"\ndownload failed: {error}")
        print("Check the link in a browser. Mirrors move files often; try another one.")
        return 1

    ok, reason = verify_pup(dest)
    if not ok:
        print(f"FAIL: downloaded file looks wrong: {reason}")
        return 1
    print(f"OK: {reason}")
    finish(dest, args.md5)
    return 0


if __name__ == "__main__":
    sys.exit(main())
