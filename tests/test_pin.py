from __future__ import annotations

import argparse
import contextlib
import importlib.util
import io
import unittest
from pathlib import Path

from fake_shell import BUILTINS, BUSYBOX, FakeShell

PIN_DIR = Path(__file__).resolve().parent.parent / "pin"


def load_script(file_name: str):
    """Import a hyphenated script from pin/ as a module."""
    spec = importlib.util.spec_from_file_location(file_name.replace("-", "_"), PIN_DIR / file_name)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


pin = load_script("ps5-fw-pin.py")
unpin = load_script("ps5-fw-unpin.py")

BUSYBOX_ASH_LINE_LIMIT = 1024


def run_quietly(function, *arguments):
    with contextlib.redirect_stdout(io.StringIO()):
        return function(*arguments)


def pin_args(full: bool = False, dry_run: bool = False) -> argparse.Namespace:
    return argparse.Namespace(full=full, dry_run=dry_run)


class ListDirTest(unittest.TestCase):
    def test_reads_names_from_both_shells(self):
        for flavor in (BUILTINS, BUSYBOX):
            with self.subTest(flavor=flavor):
                shell = FakeShell(flavor, files={"/update/PS5UPDATE.PUP": ""})
                self.assertEqual(shell.list_dir("/update"), ["PS5UPDATE.PUP"])

    def test_missing_directory_is_none_not_empty(self):
        for flavor in (BUILTINS, BUSYBOX):
            with self.subTest(flavor=flavor):
                self.assertIsNone(FakeShell(flavor).list_dir("/nowhere"))

    def test_exists_finds_files_in_both_shells(self):
        for flavor in (BUILTINS, BUSYBOX):
            with self.subTest(flavor=flavor):
                shell = FakeShell(flavor, files={"/data/tmp/hosts": "x"})
                self.assertTrue(shell.exists("/data/tmp/hosts"))
                self.assertFalse(shell.exists("/data/tmp/other"))
                self.assertFalse(shell.exists("/missing/dir/hosts"))


class FirmwareTest(unittest.TestCase):
    def test_version_file_wins(self):
        shell = FakeShell(BUSYBOX, files={"/system_ex/version.txt": "13.60.007"})
        self.assertEqual(pin.detect_firmware(shell), "13.60.007")

    def test_falls_back_to_kernel_hexdump(self):
        self.assertEqual(pin.detect_firmware(FakeShell(BUILTINS)), "13.60")

    def test_plain_text_kern_version(self):
        shell = FakeShell(BUILTINS, kern_version="kern.version: r1/releases/14.00 Jan 1 2027")
        self.assertEqual(pin.detect_firmware(shell), "14.00")

    def test_unknown_when_nothing_answers(self):
        self.assertIsNone(pin.detect_firmware(FakeShell(BUSYBOX)))


class FloorTest(unittest.TestCase):
    def test_deletes_pending_update_in_both_shells(self):
        for flavor in (BUILTINS, BUSYBOX):
            with self.subTest(flavor=flavor):
                shell = FakeShell(flavor, files={pin.PUP_PATH: "pup"})
                self.assertEqual(run_quietly(pin.run_pin, shell, pin_args()), 0)
                self.assertNotIn(pin.PUP_PATH, shell.files)

    def test_dry_run_keeps_the_update(self):
        shell = FakeShell(BUILTINS, files={pin.PUP_PATH: "pup"})
        self.assertEqual(run_quietly(pin.run_pin, shell, pin_args(dry_run=True)), 0)
        self.assertIn(pin.PUP_PATH, shell.files)

    def test_unlistable_update_dir_fails(self):
        shell = FakeShell(BUILTINS)
        shell.directories.discard("/update")
        self.assertEqual(run_quietly(pin.run_pin, shell, pin_args()), 1)

    def test_blocked_firmware_changes_nothing(self):
        shell = FakeShell(BUSYBOX, files={"/system_ex/version.txt": "14.00", pin.PUP_PATH: "pup"})
        self.assertEqual(run_quietly(pin.run_pin, shell, pin_args()), 1)
        self.assertIn(pin.PUP_PATH, shell.files)


class FullTest(unittest.TestCase):
    hosts_path = "/dev/nfs/etc/hosts"
    original_hosts = "127.0.0.1 localhost\n"

    def busybox_with_hosts(self) -> FakeShell:
        return FakeShell(BUSYBOX, files={self.hosts_path: self.original_hosts})

    def test_pins_every_update_host(self):
        shell = self.busybox_with_hosts()
        self.assertEqual(run_quietly(pin.run_pin, shell, pin_args(full=True)), 0)
        for hostname in pin.UPDATE_HOSTS:
            self.assertIn(f"127.0.0.1   {hostname}", shell.files[self.hosts_path])
        self.assertEqual(shell.files[self.hosts_path + pin.BACKUP_SUFFIX], self.original_hosts)

    def test_every_write_fits_the_shell_line_limit(self):
        shell = self.busybox_with_hosts()
        run_quietly(pin.run_pin, shell, pin_args(full=True))
        writes = [command for command in shell.commands if command.startswith("printf")]
        self.assertGreater(len(writes), 1)
        for command in writes:
            self.assertLess(len(command.encode()), BUSYBOX_ASH_LINE_LIMIT)

    def test_second_run_is_a_no_op(self):
        shell = self.busybox_with_hosts()
        run_quietly(pin.run_pin, shell, pin_args(full=True))
        pinned = shell.files[self.hosts_path]
        self.assertEqual(run_quietly(pin.run_pin, shell, pin_args(full=True)), 0)
        self.assertEqual(shell.files[self.hosts_path], pinned)

    def test_builtins_shell_without_hosts_file_stops(self):
        shell = FakeShell(BUILTINS)
        self.assertEqual(run_quietly(pin.run_pin, shell, pin_args(full=True)), 1)
        self.assertFalse(any(path.endswith("hosts") for path in shell.files))

    def test_shell_without_printf_reports_failure(self):
        shell = FakeShell(BUILTINS, files={self.hosts_path: self.original_hosts})
        self.assertEqual(run_quietly(pin.run_pin, shell, pin_args(full=True)), 1)
        self.assertEqual(shell.files[self.hosts_path], self.original_hosts)

    def test_unpin_restores_the_original(self):
        shell = self.busybox_with_hosts()
        run_quietly(pin.run_pin, shell, pin_args(full=True))
        self.assertTrue(run_quietly(unpin.restore_hosts, shell, False))
        self.assertEqual(shell.files[self.hosts_path], self.original_hosts)
        self.assertNotIn(self.hosts_path + pin.BACKUP_SUFFIX, shell.files)


class UpdateHostsTest(unittest.TestCase):
    def test_hosts_are_unique_ps5_update_servers(self):
        self.assertEqual(len(set(pin.UPDATE_HOSTS)), len(pin.UPDATE_HOSTS))
        for hostname in pin.UPDATE_HOSTS:
            self.assertTrue(hostname.endswith(".ps5.update.playstation.net"), hostname)


if __name__ == "__main__":
    unittest.main()
