"""Minimal client for the PS5 shsrv telnet shell (port 2323), plus what the pin scripts share."""

from __future__ import annotations

import argparse
import socket
import time

DEFAULT_PORT = 2323
# Suffix of the backup that ps5-fw-pin makes and ps5-fw-unpin restores.
BACKUP_SUFFIX = ".fwpin.bak"
# The real hosts file shows up under /dev/nfs when kstuff or etaHEN kfs is loaded.
# Plain /etc/hosts in the shsrv chroot is read-only on most setups, so try nfs first.
HOSTS_FILES = ("/dev/nfs/etc/hosts", "/etc/hosts")


class PS5Shell:
    """Send commands to shsrv and return their output.

    The shell is a busybox sh in a chroot whose root is the real system root.
    It has no `2>&1`, `find` or `head`, uses \\r\\n line endings and prints
    '/$ ' as its prompt. Nothing marks the end of a command's output, so each
    command reads until the socket goes quiet or `wait` seconds pass.
    """

    def __init__(self, host: str, port: int, read_timeout: float = 3.0) -> None:
        self.sock = socket.create_connection((host, port), timeout=5)
        self.sock.settimeout(read_timeout)
        self._read(2)

    def __enter__(self) -> PS5Shell:
        return self

    def __exit__(self, *exc_info: object) -> None:
        self.close()

    def _read(self, seconds: float) -> bytes:
        """Collect whatever the shell sends until it goes quiet or `seconds` pass."""
        deadline = time.time() + seconds
        received = b""
        while time.time() < deadline:
            try:
                chunk = self.sock.recv(4096)
            except socket.timeout:
                break
            if not chunk:
                break
            received += chunk
        return received

    def run(self, command: str, wait: float = 3.0) -> str:
        """Run one command and return its output with blank lines and prompts removed.

        `wait` is how long to listen for output. Slow commands (ls on /update,
        cat on a big file) need more than the default.
        """
        self.sock.sendall(command.encode() + b"\n")
        output = self._read(wait).decode(errors="replace")
        lines = [line for line in output.splitlines()
                 if line.strip() and not line.strip().startswith("/$")]
        return "\n".join(lines).strip()

    def exists(self, path: str) -> bool:
        """True only if `ls` printed the path back, so a dropped stderr can't read as success."""
        return any(line.strip() == path for line in self.run(f"ls {path}").splitlines())

    def read_file(self, path: str, wait: float = 4.0) -> str:
        """Output of `cat path`: the file's contents, or the shell's error text if it can't be read."""
        return self.run(f"cat {path}", wait=wait)

    def close(self) -> None:
        try:
            self.sock.close()
        except OSError:
            pass


def add_connection_args(parser: argparse.ArgumentParser) -> None:
    """Add the --host and --port options every script that talks to the console needs."""
    parser.add_argument("--host", required=True,
                        help="PS5 IP address (Settings > Network > Connection Status)")
    parser.add_argument("--port", type=int, default=DEFAULT_PORT,
                        help=f"shsrv port (default {DEFAULT_PORT})")


def connect(args: argparse.Namespace) -> PS5Shell | None:
    """Open a shell from --host/--port, or print why not and return None."""
    try:
        return PS5Shell(args.host, args.port)
    except OSError as error:
        print(f"cannot reach shsrv at {args.host}:{args.port}: {error}")
        print("Is the jailbreak active and the shsrv payload loaded?")
        return None
