#!/usr/bin/env python3
"""
ps5-fw-unpin: undo ps5-fw-pin.py so the console can update normally.

Restores /etc/hosts from the .fwpin.bak backup that --full made. --floor
changes nothing permanent, so after a --floor pin the only thing to undo is
the console setting (Automatic Downloads), which you flip back yourself.

Usage:
  python3 pin/ps5-fw-unpin.py --host <PS5 IP> [--port 2323] [--dry-run]
"""

from __future__ import annotations

import argparse
import sys

from ps5shell import BACKUP_SUFFIX, HOSTS_FILES, PS5Shell, add_connection_args, connect


def restore_hosts(shell: PS5Shell, dry_run: bool) -> bool:
    """Put the backed-up hosts file back and delete the backup. Returns False if the restore didn't stick.

    The backup is kept on failure so nothing is lost. A mismatch after the copy
    usually means the mount is read-only.
    """
    for hosts_path in HOSTS_FILES:
        backup_path = hosts_path + BACKUP_SUFFIX
        if not shell.exists(backup_path):
            continue
        print(f"backup found: {backup_path}")
        if dry_run:
            print(f"[dry-run] would restore it over {hosts_path}")
            return True
        shell.run(f"cp {backup_path} {hosts_path}")
        if shell.read_file(hosts_path) != shell.read_file(backup_path):
            print(f"restoring {hosts_path} failed (read-only mount?). Backup kept at {backup_path}.")
            return False
        shell.run(f"rm {backup_path}")
        print(f"restored {hosts_path} from backup")
        return True
    print("no hosts backup found: nothing was pinned with --full, or it was already undone.")
    return True


def main() -> int:
    parser = argparse.ArgumentParser(description="Undo a PS5 firmware pin.")
    add_connection_args(parser)
    parser.add_argument("--dry-run", action="store_true", help="show changes without making them")
    args = parser.parse_args()

    print("== ps5-fw-unpin ==")
    shell = connect(args)
    if shell is None:
        return 2

    with shell:
        restored = restore_hosts(shell, args.dry_run)
    if not restored:
        return 1

    print()
    print("unpinned. To turn automatic update downloads back on:")
    print("  Settings > System > System Software and Updates > Automatic Downloads > On")
    return 0


if __name__ == "__main__":
    sys.exit(main())
