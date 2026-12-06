"""In-memory stand-in for the two shsrv shells, for tests that never touch a console.

BUILTINS replays output recorded from a PS5 on firmware 13.60 running etaHEN and
kstuff. BUSYBOX follows busybox sh conventions: plain `ls` names, `ls -la` long
format, and working `printf ... >> file`.
"""

from __future__ import annotations

import posixpath
import re
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "pin"))

from ps5shell import PS5Shell  # noqa: E402

BUILTINS = "builtins"
BUSYBOX = "busybox"

KERN_VERSION_HEXDUMP_13_60 = "\n".join([
    "00000000  72 32 32 39 33 35 38 2f 72 65 6c 65 61 73 65 73 | r229358/releases",
    "00000010  2f 31 33 2e 36 30 20 4a 75 6c 20 31 37 20 32 30 | /13.60 Jul 17 20",
    "00000020  32 36 20 30 32 3a 31 36 3a 32 39 00             | 26 02:16:29.",
])

PRINTF_APPEND = re.compile(r'^printf "(?P<text>.*)" >> (?P<path>\S+)$')


class FakeShell(PS5Shell):
    """Answers commands from an in-memory filesystem the way the chosen shell would."""

    def __init__(self, flavor: str, files: dict[str, str] | None = None,
                 directories: set[str] | None = None, kern_version: str = KERN_VERSION_HEXDUMP_13_60) -> None:
        self.flavor = flavor
        self.files = dict(files or {})
        self.directories = {"/", "/update", "/data", "/data/tmp"} | set(directories or set())
        for path in self.files:
            self.directories.add(posixpath.dirname(path))
        self.kern_version = kern_version
        self.commands: list[str] = []

    def close(self) -> None:
        pass

    def run(self, command: str, wait: float = 3.0) -> str:
        self.commands.append(command)
        program, _, argument = command.partition(" ")
        handler = getattr(self, f"_{program}", None)
        if handler is None:
            return f"{program}: command not found"
        return handler(argument)

    def _children(self, directory: str) -> list[str]:
        entries = [path for path in self.files.keys() | self.directories
                   if path != directory and posixpath.dirname(path) == directory]
        return sorted(posixpath.basename(path) for path in entries)

    def _ls(self, argument: str) -> str:
        if argument.startswith("-"):
            if self.flavor == BUILTINS:
                return "ls: No such file or directory"
            argument = argument.split(" ", 1)[1]
            if argument not in self.directories:
                return f"ls: {argument}: No such file or directory"
            return "\n".join(f"-rw-r--r--    1 0 0 0 Jan  1 00:00 {name}" for name in self._children(argument))
        if argument in self.files:
            return "ls: Not a directory" if self.flavor == BUILTINS else argument
        if argument not in self.directories:
            return "ls: No such file or directory" if self.flavor == BUILTINS else f"ls: {argument}: No such file or directory"
        names = self._children(argument)
        if self.flavor == BUILTINS:
            return "\n".join(["drwxrwxrwx .", "drwxrwxrwx .."] + [f"-rw-rw-rw- {name}" for name in names])
        return "\n".join(names)

    def _cat(self, path: str) -> str:
        if path not in self.files:
            return f"{path}: No such file or directory"
        return self.files[path].strip()

    def _rm(self, path: str) -> str:
        if self.files.pop(path, None) is None:
            return f"{path}: No such file or directory"
        return ""

    def _cp(self, argument: str) -> str:
        source, destination = argument.split(" ")
        if source not in self.files:
            return f"{source}: No such file or directory"
        self.files[destination] = self.files[source]
        return ""

    def _touch(self, path: str) -> str:
        self.files.setdefault(path, "")
        return ""

    def _printf(self, argument: str) -> str:
        if self.flavor == BUILTINS:
            return "printf: command not found"
        match = PRINTF_APPEND.match(f"printf {argument}")
        if match is None:
            raise AssertionError(f"FakeShell only understands `printf \"...\" >> path`, got: printf {argument}")
        path = match.group("path")
        self.files[path] = self.files.get(path, "") + match.group("text").replace("\\n", "\n")
        return ""

    def _sysctl(self, argument: str) -> str:
        if self.flavor == BUSYBOX:
            return "sysctl: command not found"
        return self.kern_version
