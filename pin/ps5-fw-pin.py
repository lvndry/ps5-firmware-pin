#!/usr/bin/env python3
"""
ps5-fw-pin: keep a jailbroken PS5 on its current firmware.

Stops the console from staging a newer firmware (for example staying on
13.60.007 while 14.x is out and Relapse doesn't support it).

  --floor  (default)
    Reads the firmware version and stops if it is 14.x, deletes any pending
    /update/PS5UPDATE.PUP, then checks /update is clean. Stops with an error if
    /update can't be listed. Pair it with
    Settings > System > System Software and Updates > Automatic Downloads > Off.

  --full   (needs a writable hosts file and a shell with printf, see pin/README.md)
    Everything --floor does, plus backs up the console's hosts file and points
    Sony's firmware update servers at 127.0.0.1.

Usage:
  python3 pin/ps5-fw-pin.py --host <PS5 IP> [--port 2323] [--floor | --full] [--dry-run]
"""

from __future__ import annotations

import argparse
import re
import sys

from ps5shell import BACKUP_SUFFIX, HOSTS_FILES, PS5Shell, add_connection_args, connect

# The console checks for and downloads firmware from <role><region>01.ps5.update.playstation.net:
# f serves the update list, d and h serve the files. /etc/hosts has no wildcards, so every
# region is listed. Source: the PlayStation zone in github.com/Al-Azif/dns-config-watchdog.
UPDATE_SERVER_ROLES = ("f", "d", "h")
UPDATE_SERVER_REGIONS = ("us", "eu", "jp", "uk", "kr", "mx", "au", "sa", "tw", "ru", "cn", "hk", "br")
UPDATE_HOSTS = [
    f"{role}{region}01.ps5.update.playstation.net"
    for role in UPDATE_SERVER_ROLES
    for region in UPDATE_SERVER_REGIONS
]
# Hosts appended per printf. Keeps each command under busybox ash's 1024-byte line-editing limit.
HOSTS_PER_WRITE = 10
# Where the console stages a downloaded update before asking you to install it.
UPDATE_DIR = "/update"
PUP_NAME = "PS5UPDATE.PUP"
PUP_PATH = f"{UPDATE_DIR}/{PUP_NAME}"
# Majors the jailbreak does not support.
BLOCKED_MAJOR_VERSIONS = {"14"}
# Places a firmware version string can live. Which one exists depends on the loaded payloads.
VERSION_FILES = (
    "/system_ex/version.txt",
    "/system/version.txt",
    "/dev/nfs/system/version.txt",
    "/etc/version.txt",
    "/system_data/settings/version.txt",
)


def firmware_from_kern_version(shell: PS5Shell) -> str | None:
    """Read the version from the kernel build string, e.g. "r229358/releases/13.60 Jul 17 2026".

    The builtins shell prints sysctl values as a hexdump, so the ASCII column of each
    line is stitched back together before matching. A busybox sysctl prints plain text.
    """
    dump = shell.run("sysctl kern.version", wait=2.5)
    ascii_columns = [line.split("| ", 1)[1] for line in dump.splitlines() if "| " in line]
    text = "".join(ascii_columns) if ascii_columns else dump
    match = re.search(r"releases/(\d+\.\d+)", text)
    return match.group(1) if match else None


def detect_firmware(shell: PS5Shell) -> str | None:
    """Return the firmware version string, or None if neither a version file nor sysctl has it."""
    for path in VERSION_FILES:
        match = re.search(r"\d+\.\d+(?:\.\d+)?", shell.read_file(path, wait=2.5))
        if match:
            return match.group(0)
    return firmware_from_kern_version(shell)


def pending_update_exists(shell: PS5Shell) -> bool | None:
    """True if /update holds a staged PS5UPDATE.PUP, None if /update can't be listed."""
    listing = shell.list_dir(UPDATE_DIR)
    if listing is None:
        return None
    return PUP_NAME in listing


def remove_pending_update(shell: PS5Shell, dry_run: bool) -> bool:
    """Delete the staged update, if any. Returns False if /update can't be listed.

    This is the only file the floor mode ever removes.
    """
    pending = pending_update_exists(shell)
    if pending is None:
        print(f"  could not list {UPDATE_DIR}, so a pending update can't be ruled out.")
        return False
    if not pending:
        print(f"  no pending {PUP_NAME}")
        return True
    print(f"  found pending update: {PUP_PATH}")
    if dry_run:
        print("  [dry-run] would delete it")
        return True
    shell.run(f"rm {PUP_PATH}", wait=4)
    print("  deleted.")
    return True


def pin_hosts(shell: PS5Shell, hosts_path: str, dry_run: bool) -> bool:
    """Point the update servers at 127.0.0.1. Returns False if the change didn't stick."""
    current = shell.read_file(hosts_path)
    if all(hostname in current for hostname in UPDATE_HOSTS):
        print(f"  {hosts_path} already pinned")
        return True
    backup_path = hosts_path + BACKUP_SUFFIX
    if dry_run:
        print(f"  [dry-run] would back up {hosts_path} -> {backup_path}")
        for hostname in UPDATE_HOSTS:
            print(f"  [dry-run] would add: 127.0.0.1   {hostname}")
        return True
    if not shell.exists(backup_path):
        shell.run(f"cp {hosts_path} {backup_path}")
        if not shell.exists(backup_path):
            print(f"  could not create {backup_path}. Leaving {hosts_path} untouched.")
            return False
    print(f"  backed up to {backup_path}")
    missing = [hostname for hostname in UPDATE_HOSTS if hostname not in current]
    shell.run(f'printf "\\n" >> {hosts_path}')
    for start in range(0, len(missing), HOSTS_PER_WRITE):
        entries = "".join(f"127.0.0.1   {hostname}\\n" for hostname in missing[start:start + HOSTS_PER_WRITE])
        shell.run(f'printf "{entries}" >> {hosts_path}')
    pinned = shell.read_file(hosts_path)
    if not all(hostname in pinned for hostname in UPDATE_HOSTS):
        print(f"  writing {hosts_path} failed: the mount is read-only or the shell has no printf.")
        print("  The update servers are NOT blocked.")
        return False
    print("  pinned update hosts")
    return True


def run_pin(shell: PS5Shell, args: argparse.Namespace) -> int:
    """Run the pin steps. Returns 0 on success, 1 if a step failed or the firmware is blocked."""
    firmware = detect_firmware(shell)
    if firmware is None:
        print("firmware: unknown. Check it on the console: Settings > System > System Software.")
    else:
        print(f"firmware: {firmware}")
        if firmware.split(".")[0] in BLOCKED_MAJOR_VERSIONS:
            print("STOP: this console is on 14.x, which the jailbreak may not support.")
            print("Check your exploit's supported firmware list. A retail PS5 cannot go back")
            print("to older firmware, so pinning only helps before an update installs.")
            return 1

    print("== floor ==")
    if not remove_pending_update(shell, args.dry_run):
        return 1
    if not args.dry_run:
        clean = pending_update_exists(shell) is False
        print(f"  {UPDATE_DIR} clean: {clean}")
        if not clean:
            print(f"  could not delete the pending update. Delete {PUP_PATH} by hand.")
            return 1

    if args.full:
        print("== full: hosts file pin ==")
        hosts_path = next((path for path in HOSTS_FILES if shell.exists(path)), None)
        if hosts_path is None:
            print(f"  this shell has no hosts file to edit (looked for {', '.join(HOSTS_FILES)}).")
            print("  To make the Update button fail, block the update servers on your router")
            print("  instead: README.md, \"Make the Update button fail\".")
            print_floor_status(args.dry_run)
            return 1
        print(f"  hosts file: {hosts_path}")
        if not pin_hosts(shell, hosts_path, args.dry_run):
            print_floor_status(args.dry_run)
            return 1
    return 0


def print_floor_status(dry_run: bool) -> None:
    """Say whether the floor steps protected the console before --full failed."""
    if dry_run:
        print("  The floor check above passed. Run without --dry-run to apply it.")
    else:
        print("  The floor steps above already ran: no update is staged on the console.")


def main() -> int:
    parser = argparse.ArgumentParser(description="Pin a jailbroken PS5 to its current firmware.")
    add_connection_args(parser)
    mode = parser.add_mutually_exclusive_group()
    mode.add_argument("--floor", action="store_true",
                      help="default: check firmware, delete any pending update")
    mode.add_argument("--full", action="store_true",
                      help="floor + block the update servers in the console's hosts file")
    parser.add_argument("--dry-run", action="store_true", help="show changes without making them")
    args = parser.parse_args()

    print("== ps5-fw-pin ==")
    print(f"target: {args.host}:{args.port}  mode: {'full' if args.full else 'floor'}"
          f"{'  (dry-run)' if args.dry_run else ''}")

    shell = connect(args)
    if shell is None:
        return 2

    with shell:
        status = run_pin(shell, args)
    if status != 0:
        return status

    print()
    print("done. Reminders:")
    print("  - Automatic Downloads must be Off (Settings > System > System Software and Updates)")
    print("  - Update prompt: press X to dismiss. Stuck on an update screen: hold power 10s.")
    print("  - To undo: python3 pin/ps5-fw-unpin.py --host <PS5 IP>")
    return 0


if __name__ == "__main__":
    sys.exit(main())
