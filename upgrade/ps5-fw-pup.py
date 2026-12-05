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
  python3 upgrade/ps5-fw-pup.py --file /path/to/firmware.pup -o /media/usb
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
# Copies fsync after every chunk so the progress line shows the stick's real speed.
# 8 MiB keeps that overhead small. Downloads write to the page cache, so 1 MiB is fine.
COPY_CHUNK_BYTES = 8 << 20
DOWNLOAD_CHUNK_BYTES = 1 << 20
USB_PUP_PATH = os.path.join("PS5", "UPDATE", "PS5UPDATE.PUP")
DEFAULT_OUT = "PS5UPDATE.PUP"
EJECT_REMINDER = "  Eject the stick in your OS before unplugging."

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


class RefusedDestination(Exception):
    """-o points somewhere the PUP should not go. The message says why and what to do."""


def remove_partial(partial_path: str) -> None:
    """Delete an unfinished .part file and say so, without hiding the error that stopped the write."""
    try:
        os.remove(partial_path)
    except FileNotFoundError:
        return
    except OSError as error:
        print(f"\n  could not remove the unfinished {partial_path} ({error}). Delete it by hand.")
        return
    print(f"\n  removed the unfinished {partial_path}")


def download(url: str, dest: str) -> None:
    print(f"downloading {url}")
    print(f"          -> {dest}")
    os.makedirs(os.path.dirname(dest), exist_ok=True)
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
        remove_partial(partial_path)
        raise
    print(f"downloaded {received:,} bytes in {time.time()-start:.0f}s")


def is_ps5_update_folder(path: str) -> bool:
    """True if `path` ends in PS5/UPDATE, in any letter case."""
    return (os.path.basename(path).upper() == "UPDATE"
            and os.path.basename(os.path.dirname(path)).upper() == "PS5")


def ps5_layout_base(folder: str) -> str:
    """The folder that holds PS5/UPDATE, given it or its PS5 or PS5/UPDATE folder.

    A mount point is always the base, so a stick named PS5 still gets its own
    PS5 folder inside it.
    """
    parent = os.path.dirname(folder)
    if os.path.ismount(folder):
        return folder
    if os.path.basename(folder).upper() == "PS5":
        return parent
    if is_ps5_update_folder(folder) and not os.path.ismount(parent):
        return os.path.dirname(parent)
    return folder


def resolve_output(out: str, needs_pup_name: bool) -> str:
    """Turn -o into the absolute file path to write, without creating anything.

    A folder gets PS5/UPDATE/PS5UPDATE.PUP inside it. It may be the USB stick's
    root or its PS5 or PS5/UPDATE folder, and only those PS5 and UPDATE folders
    may be missing. The folder above them must already exist, and must be a
    mount point when -o names a PS5 folder that is missing, so an unmounted
    stick is an error instead of a write onto whatever disk holds that path.
    With `needs_pup_name`, a file path must end in PS5UPDATE.PUP, the only name
    the console looks for.
    """
    folder = os.path.abspath(out)
    name = os.path.basename(folder).upper()
    names_folder = os.path.isdir(folder) or out.endswith(("/", os.sep)) or name in ("PS5", "UPDATE")
    if names_folder and name != "PS5UPDATE.PUP":
        base = ps5_layout_base(folder)
        ps5_folder = os.path.join(base, "PS5")
        if not os.path.isdir(base):
            raise RefusedDestination(f"folder {base} does not exist. Is the USB stick plugged in and mounted?")
        if base != folder and not os.path.isdir(ps5_folder) and not os.path.ismount(base):
            raise RefusedDestination(
                f"{ps5_folder} does not exist and {base} is not a mounted drive. "
                "Is the USB stick plugged in and mounted? Point -o at the stick's root.")
        dest = os.path.join(base, USB_PUP_PATH)
        print(f"output is a folder, using the PS5 layout: {dest}")
        return dest

    dest = os.path.abspath(out)
    if needs_pup_name and os.path.basename(dest).upper() != "PS5UPDATE.PUP":
        raise RefusedDestination(
            f"{out} is not an existing folder and does not end in PS5UPDATE.PUP. "
            "Point -o at the USB stick (is it mounted?) or at .../PS5/UPDATE/PS5UPDATE.PUP on it.")
    required_folder = os.path.dirname(dest)
    if is_ps5_update_folder(required_folder):
        required_folder = os.path.dirname(os.path.dirname(required_folder))
    if not os.path.isdir(required_folder):
        raise RefusedDestination(
            f"folder {required_folder} does not exist. Is the USB stick plugged in and mounted?")
    return dest


def existing_ancestor(path: str) -> str:
    """`path` itself if it exists, otherwise its nearest parent that does."""
    path = os.path.abspath(path)
    while not os.path.exists(path):
        path = os.path.dirname(path)
    return path


def mount_point(path: str) -> str:
    """The mount point that `path` lives on, to show whether it is the USB stick or the system disk."""
    path = os.path.abspath(path)
    while not os.path.ismount(path):
        path = os.path.dirname(path)
    return path


def shared_local_disk(folder: str) -> str | None:
    """Describe the local disk `folder` is on, or None if it is on a device of its own (the stick).

    Compares device IDs, so a separate /home or /var, a macOS data volume, or
    Windows C:\\ all count, not just a mount point of "/".
    """
    device = os.stat(folder).st_dev
    candidates = (
        ("the system disk", os.path.abspath(os.sep)),
        ("your home folder", os.path.expanduser("~")),
    )
    for label, path in candidates:
        if os.stat(path).st_dev == device:
            return f"{label} ({path})"
    return None


def flush_to_disks() -> None:
    """Write out everything the OS still holds in RAM, so unplugging the stick can't lose it."""
    if hasattr(os, "sync"):
        os.sync()


def drop_cache(file_obj) -> bool:
    """Ask the kernel to forget a file's cached pages, so the next read comes from the device.

    Without this the post-copy MD5 would read back from RAM and could not catch
    a bad write. Returns False where that isn't possible (macOS, Windows): the
    check still runs there but may be served from cache.
    """
    if not hasattr(os, "posix_fadvise"):
        return False
    try:
        os.posix_fadvise(file_obj.fileno(), 0, 0, os.POSIX_FADV_DONTNEED)
    except OSError:
        return False
    return True


def use_local(src: str, dest: str, force: bool) -> str | None:
    """Copy a PUP you already have to the file path `dest` and return the source's MD5.

    Refuses when `dest` is on the system disk or the home folder's disk, unless
    `force`. A source on the stick itself is fine. The copy is written to
    `dest.part` first and renamed only once it is complete and its MD5 matches
    the source, so an interrupted copy never looks like a valid PUP. Returns
    None if `src` already is `dest` and nothing was copied.
    """
    if os.path.exists(dest) and os.path.samefile(src, dest):
        print(f"{src} is already the output file. Nothing to copy.")
        return None

    total = os.path.getsize(src)
    folder = existing_ancestor(os.path.dirname(dest))
    print(f"source:      {src} ({total:,} bytes)")
    print(f"destination: {dest}")
    print(f"             on {mount_point(folder)}")
    shared = shared_local_disk(folder)
    if shared and not force:
        raise RefusedDestination(
            f"{dest} is on the same disk as {shared}, not a USB stick. "
            "Point -o at the mounted stick, or add --force if this really is where you want it.")
    if shared:
        print(f"  WARNING: same disk as {shared}. Copying anyway because of --force.")

    os.makedirs(os.path.dirname(dest), exist_ok=True)
    partial_path = dest + ".part"
    source_digest = hashlib.md5()
    copied = 0
    start = time.time()
    try:
        with open(src, "rb") as reader, open(partial_path, "wb") as out:
            while True:
                chunk = reader.read(COPY_CHUNK_BYTES)
                if not chunk:
                    break
                source_digest.update(chunk)
                out.write(chunk)
                out.flush()
                os.fsync(out.fileno())
                copied += len(chunk)
                print_progress("copying", copied, total, start)
            cache_dropped = drop_cache(out)
        print()

        written = os.path.getsize(partial_path)
        if written != total:
            raise OSError(f"copy is {written:,} bytes, expected {total:,}")
        if cache_dropped:
            print("  checking the copy against the source (reading it back from the stick)...")
        else:
            print("  checking the copy against the source (this OS may answer from its cache, not the stick)...")
        source_md5 = source_digest.hexdigest()
        if md5_of(partial_path) != source_md5:
            raise OSError("copy does not match the source (MD5 differs)")
        os.replace(partial_path, dest)
    except BaseException:
        remove_partial(partial_path)
        raise
    flush_to_disks()
    if cache_dropped:
        outcome = "identical to the source"
    else:
        outcome = "MD5 matches the source, though it may have been read from cache rather than the stick"
    print(f"  OK: {written:,} bytes in {time.time() - start:.0f}s, {outcome}.")
    print(EJECT_REMINDER)
    return source_md5


def finish(path: str, show_md5: bool, known_md5: str | None = None) -> None:
    """Print the MD5 (if asked) and the install and re-jailbreak steps."""
    if show_md5:
        print("md5:", known_md5 or md5_of(path))
    print(USB_INSTRUCTIONS)
    print(REJAILBREAK_CHECKLIST)


def main() -> int:
    parser = argparse.ArgumentParser(description="Download and check a PS5 firmware PUP for a USB install (same or newer firmware only).")
    source = parser.add_mutually_exclusive_group(required=True)
    source.add_argument("--url", help="PUP download link, from a PS5 homebrew mirror")
    source.add_argument("--file", metavar="PATH",
                        help="use a PUP already on this computer: check it, then copy it to -o (required)")
    source.add_argument("--verify", metavar="PATH", help="check a PUP you already have and exit")
    parser.add_argument("--md5", action="store_true", help="print the MD5 to compare with the mirror's checksum")
    parser.add_argument("-o", "--out",
                        help="where to put the PUP: a file path, or a folder such as the USB stick, "
                             "which gets PS5/UPDATE/PS5UPDATE.PUP inside it. Required with --file. "
                             f"With --url it defaults to {DEFAULT_OUT} in the current folder")
    parser.add_argument("--force", action="store_true",
                        help="with --file, copy even if -o is on the system disk or your home folder's disk")
    args = parser.parse_args()

    if args.verify:
        ok, reason = verify_pup(args.verify)
        print(("OK  " if ok else "FAIL") + f" {args.verify}: {reason}")
        if not ok:
            return 1
        finish(args.verify, args.md5)
        return 0

    if args.file and args.out is None:
        parser.error("--file needs -o pointing at the USB stick (e.g. -o /media/usb), "
                     "so the copy never lands on this computer's own disk")

    try:
        dest = resolve_output(args.out or DEFAULT_OUT, needs_pup_name=bool(args.file))
    except RefusedDestination as error:
        print(f"refusing to write: {error}")
        return 1

    if args.file:
        ok, reason = verify_pup(args.file)
        print(("OK  " if ok else "FAIL") + f" {args.file}: {reason}")
        if not ok:
            return 1
        try:
            source_md5 = use_local(args.file, dest, args.force)
        except RefusedDestination as error:
            print(f"refusing to copy: {error}")
            return 1
        except OSError as error:
            print(f"copy failed: {error}")
            return 1
        finish(dest, args.md5, source_md5)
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
    on_stick = is_ps5_update_folder(os.path.dirname(dest))
    if on_stick:
        flush_to_disks()

    ok, reason = verify_pup(dest)
    if not ok:
        print(f"FAIL: downloaded file looks wrong: {reason}")
        return 1
    print(f"OK: {reason}")
    if on_stick:
        print(EJECT_REMINDER)
    finish(dest, args.md5)
    return 0


if __name__ == "__main__":
    try:
        sys.exit(main())
    except KeyboardInterrupt:
        print("\ncancelled.")
        sys.exit(130)
