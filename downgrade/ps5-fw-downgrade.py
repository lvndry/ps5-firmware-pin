#!/usr/bin/env python3
"""
ps5-fw-downgrade: download and check a PS5 firmware file (PUP) for a USB install.

PS5 downgrades work while Sony's keyset 0 is active (as of Oct 2026 it is,
no rollback lock has shipped). Any firmware change wipes the jailbreak:
you re-run your exploit and reload payloads afterward. Your games and saves
are not touched.

Sony only links the latest firmware, so older versions come from a PS5
homebrew mirror (e.g. PSXHAX). Download it with this script, or download it
yourself and check it:

  python3 downgrade/ps5-fw-downgrade.py --url https://mirror.example/PS5UPDATE.PUP
  python3 downgrade/ps5-fw-downgrade.py --verify /path/to/PS5UPDATE.PUP --md5
  python3 downgrade/ps5-fw-downgrade.py --file /path/to/firmware.pup -o /media/usb/PS5/UPDATE/PS5UPDATE.PUP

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
import shutil
import sys
import time
import urllib.request

MIN_PUP_BYTES = 512 * 1024 * 1024
PUP_MAGIC = b"SLB2"
# Copies fsync after every chunk so the progress line shows the stick's real speed.
# 8 MiB keeps that overhead small. Downloads write to the page cache, so 1 MiB is fine.
COPY_CHUNK_BYTES = 8 << 20
DOWNLOAD_CHUNK_BYTES = 1 << 20
USB_PUP_PATH = os.path.join("PS5", "UPDATE", "PS5UPDATE.PUP")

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

NOTE: if the console says the update is "older than the current
system software", that's normal for a downgrade and the option still
installs it (keyset 0 is active as of Oct 2026).
"""

def gigabytes(byte_count: float) -> str:
    return f"{byte_count / 1024**3:.2f}"


def print_progress(label: str, done: int, total: int, start: float) -> None:
    """Redraw one progress line in place. `total` may be 0 when the size is unknown."""
    rate = done / max(time.time() - start, 0.001) / 1024 / 1024
    if total:
        amount = f"{gigabytes(done)} / {gigabytes(total)} GB ({done * 100 // total}%)"
    else:
        amount = f"{gigabytes(done)} GB"
    print(f"\r  {label} {amount}  @ {rate:.1f} MB/s   ", end="", flush=True)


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
    """MD5 of a whole file, read in chunks so a 1+ GB PUP never sits in memory."""
    digest = hashlib.md5()
    with open(path, "rb") as pup_file:
        for chunk in iter(lambda: pup_file.read(DOWNLOAD_CHUNK_BYTES), b""):
            digest.update(chunk)
    return digest.hexdigest()


def download(url: str, dest: str) -> None:
    print(f"downloading {url}")
    print(f"          -> {dest}")
    partial_path = dest + ".part"
    request = urllib.request.Request(url, headers={"User-Agent": "Mozilla/5.0"})
    start = time.time()
    try:
        with urllib.request.urlopen(request, timeout=30) as response, open(partial_path, "wb") as out:
            total = int(response.headers.get("Content-Length") or 0)
            received = 0
            while True:
                chunk = response.read(DOWNLOAD_CHUNK_BYTES)
                if not chunk:
                    break
                out.write(chunk)
                received += len(chunk)
                print_progress("downloading", received, total, start)
        print()
        if total and received != total:
            raise OSError(f"connection dropped after {received:,} of {total:,} bytes")
        os.replace(partial_path, dest)
    except BaseException:
        if os.path.exists(partial_path):
            os.remove(partial_path)
        raise
    print(f"downloaded {received:,} bytes in {time.time()-start:.0f}s")


def mount_point(path: str) -> str:
    """The mount point that `path` lives on, to show whether it is the USB stick or the system disk."""
    path = os.path.abspath(path)
    while not os.path.ismount(path):
        path = os.path.dirname(path)
    return path


def drop_cache(file_obj) -> None:
    """Ask the kernel to forget a file's cached pages, so the next read comes from the device.

    Without this the post-copy MD5 would read back from RAM and could not catch a bad write.
    Linux only; elsewhere the check still runs but may be served from cache.
    """
    if hasattr(os, "posix_fadvise"):
        os.posix_fadvise(file_obj.fileno(), 0, 0, os.POSIX_FADV_DONTNEED)


def use_local(src: str, dest: str) -> str:
    """Copy a PUP you already have to `dest` and return the final path.

    If `dest` is a folder (e.g. the USB stick's root), the file goes to
    PS5/UPDATE/PS5UPDATE.PUP inside it. The copy is written to `dest.part`
    first and renamed only once it is complete and its MD5 matches the source,
    so an interrupted copy never looks like a valid PUP.
    """
    if os.path.isdir(dest):
        dest = os.path.join(dest, USB_PUP_PATH)
        print(f"output is a folder, using the PS5 layout: {dest}")
    if os.path.exists(dest) and os.path.samefile(src, dest):
        print(f"{src} is already the output file. Nothing to copy.")
        return dest

    total = os.path.getsize(src)
    mount = mount_point(dest)
    print(f"source:      {src} ({total:,} bytes)")
    print(f"destination: {dest}")
    print(f"             on {mount}" + ("  <-- WARNING: this is the system disk, not a USB stick" if mount == "/" else ""))

    os.makedirs(os.path.dirname(os.path.abspath(dest)), exist_ok=True)
    partial_path = dest + ".part"
    copied = 0
    start = time.time()
    try:
        with open(src, "rb") as reader, open(partial_path, "wb") as out:
            while True:
                chunk = reader.read(COPY_CHUNK_BYTES)
                if not chunk:
                    break
                out.write(chunk)
                out.flush()
                os.fsync(out.fileno())  # wait for the stick, so progress is its real speed
                copied += len(chunk)
                print_progress("copying", copied, total, start)
            drop_cache(out)
        print()

        written = os.path.getsize(partial_path)
        if written != total:
            raise OSError(f"copy is {written:,} bytes, expected {total:,}")
        print("  checking the copy against the source...")
        if md5_of(src) != md5_of(partial_path):
            raise OSError("copy does not match the source (MD5 differs)")
        os.replace(partial_path, dest)
    except BaseException:
        # Ctrl+C or any failure: don't leave a half-written file on the stick.
        if os.path.exists(partial_path):
            os.remove(partial_path)
        raise
    print(f"  OK: {written:,} bytes in {time.time() - start:.0f}s, identical to the source. Safe to eject the stick.")
    return dest


def finish(path: str, show_md5: bool) -> None:
    """Print the MD5 (if asked) and the install and re-jailbreak steps."""
    if show_md5:
        print("md5:", md5_of(path))
    print(USB_INSTRUCTIONS)
    print(REJAILBREAK_CHECKLIST)


def main() -> int:
    parser = argparse.ArgumentParser(description="Download and check a PS5 firmware PUP for USB install.")
    source = parser.add_mutually_exclusive_group(required=True)
    source.add_argument("--url", help="PUP download link, from a PS5 homebrew mirror")
    source.add_argument("--file", metavar="PATH", help="use a PUP already on this computer: check it, then copy it to --out")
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
    if args.file:
        ok, reason = verify_pup(args.file)
        print(("OK  " if ok else "FAIL") + f" {args.file}: {reason}")
        if not ok:
            return 1
        try:
            dest = use_local(args.file, dest)
        except OSError as error:
            print(f"copy failed: {error}")
            return 1
        finish(dest, args.md5)
        return 0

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
    try:
        sys.exit(main())
    except KeyboardInterrupt:
        print("\ncancelled. The partial .part file was removed.")
        sys.exit(130)
