#!/usr/bin/env python3
"""Run with python3 tests/test_panel_safe_read.py. The helper that reads what a session can write."""

import contextlib
import os
from pathlib import Path
import signal
import socket
import stat
import sys
import tempfile
import unittest
from unittest import mock

REPOSITORY = Path(__file__).resolve().parent.parent
sys.dont_write_bytecode = True
sys.path.insert(0, str(REPOSITORY / "panel"))

from devenv_panel import safe_read  # noqa: E402

LIMIT = 100
HANG_SECONDS = 5


@contextlib.contextmanager
def must_end():
    """A read that waits for ever fails the test in place of stopping the run."""
    def stop(*_):
        raise AssertionError("the call hangs")
    previous = signal.signal(signal.SIGALRM, stop)
    signal.alarm(HANG_SECONDS)
    try:
        yield
    finally:
        signal.alarm(0)
        signal.signal(signal.SIGALRM, previous)


class SafeReadTestCase(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.path = Path(folder.name)
        self.folder = safe_read.open_folder(str(self.path))
        self.addCleanup(os.close, self.folder)

    def assert_refused(self, problem, function, *arguments):
        with must_end(), self.assertRaises(safe_read.Refused) as caught:
            function(*arguments)
        self.assertEqual(caught.exception.problem, problem)


class ReadFileTest(SafeReadTestCase):
    def test_should_read_a_regular_file_of_the_limit(self):
        (self.path / "card").write_bytes(b"x" * LIMIT)
        self.assertEqual(safe_read.read_file(self.folder, "card", LIMIT), b"x" * LIMIT)

    def test_should_refuse_a_symbolic_link(self):
        (self.path / "target").write_bytes(b"secret")
        (self.path / "card").symlink_to("target")
        self.assert_refused("symbolic-link", safe_read.read_file, self.folder, "card", LIMIT)

    def test_should_refuse_a_fifo_without_waiting(self):
        os.mkfifo(self.path / "card")
        self.assert_refused("not-a-regular-file", safe_read.read_file, self.folder, "card", LIMIT)

    def test_should_refuse_a_socket(self):
        listener = socket.socket(socket.AF_UNIX)
        self.addCleanup(listener.close)
        listener.bind(str(self.path / "card"))
        self.assert_refused("not-a-regular-file", safe_read.read_file, self.folder, "card", LIMIT)

    def test_should_refuse_a_folder(self):
        (self.path / "card").mkdir()
        self.assert_refused("not-a-regular-file", safe_read.read_file, self.folder, "card", LIMIT)

    def test_should_refuse_a_file_with_a_second_hard_link(self):
        (self.path / "target").write_bytes(b"secret")
        os.link(self.path / "target", self.path / "card")
        self.assert_refused("more-than-one-link", safe_read.read_file, self.folder, "card", LIMIT)

    def test_should_refuse_a_file_over_the_limit(self):
        (self.path / "card").write_bytes(b"x" * (LIMIT + 1))
        self.assert_refused("too-large", safe_read.read_file, self.folder, "card", LIMIT)

    def test_should_refuse_a_file_that_grows_over_the_limit_during_the_read(self):
        (self.path / "card").write_bytes(b"x")
        fstat = os.fstat

        def fstat_then_grow(descriptor):
            status = fstat(descriptor)
            (self.path / "card").write_bytes(b"x" * (LIMIT * 10))
            return status
        with mock.patch.object(os, "fstat", fstat_then_grow):
            self.assert_refused("too-large", safe_read.read_file, self.folder, "card", LIMIT)

    @unittest.skipIf(os.geteuid() == 0, "root can read every file")
    def test_should_refuse_a_file_without_read_permission(self):
        (self.path / "card").touch(0o000)
        self.assert_refused("unreadable", safe_read.read_file, self.folder, "card", LIMIT)

    def test_should_report_a_missing_file_as_not_found(self):
        with self.assertRaises(FileNotFoundError):
            safe_read.read_file(self.folder, "card", LIMIT)

    def test_should_report_a_file_that_is_removed_during_the_read_as_not_found(self):
        (self.path / "card").write_bytes(b"x")
        fstat = os.fstat

        # Not every file system counts the links of a removed file down to 0, so the count is set here.
        def fstat_of_a_removed_file(descriptor):
            values = list(fstat(descriptor))
            values[stat.ST_NLINK] = 0
            return os.stat_result(values)
        with mock.patch.object(os, "fstat", fstat_of_a_removed_file), self.assertRaises(FileNotFoundError):
            safe_read.read_file(self.folder, "card", LIMIT)

    def test_should_take_no_path_in_place_of_a_name(self):
        for name in ("../card", "a/b", "/etc/passwd", "..", ".", "", "a\0b"):
            with self.subTest(name=name), self.assertRaises(ValueError):
                safe_read.read_file(self.folder, name, LIMIT)

    def test_should_keep_no_descriptor_open_after_a_refusal(self):
        os.mkfifo(self.path / "card")
        before = len(os.listdir("/dev/fd"))
        self.assert_refused("not-a-regular-file", safe_read.read_file, self.folder, "card", LIMIT)
        self.assertEqual(len(os.listdir("/dev/fd")), before)


class FolderTest(SafeReadTestCase):
    def test_should_open_a_subfolder(self):
        (self.path / "cards").mkdir()
        (self.path / "cards" / "one").touch()
        opened = safe_read.open_subfolder(self.folder, "cards")
        self.addCleanup(os.close, opened)
        self.assertEqual(safe_read.list_names(opened, 5), (["one"], False))

    def test_should_refuse_a_subfolder_that_is_a_link(self):
        (self.path / "target").mkdir()
        (self.path / "cards").symlink_to("target")
        self.assert_refused("symbolic-link", safe_read.open_subfolder, self.folder, "cards")

    def test_should_refuse_a_folder_that_is_a_link(self):
        (self.path / "target").mkdir()
        (self.path / "cards").symlink_to("target")
        self.assert_refused("symbolic-link", safe_read.open_folder, str(self.path / "cards"))

    def test_should_refuse_a_fifo_in_place_of_a_subfolder(self):
        os.mkfifo(self.path / "cards")
        self.assert_refused("unreadable", safe_read.open_subfolder, self.folder, "cards")

    def test_should_report_a_missing_subfolder_as_not_found(self):
        with self.assertRaises(FileNotFoundError):
            safe_read.open_subfolder(self.folder, "cards")

    def test_should_take_no_path_in_place_of_a_subfolder_name(self):
        with self.assertRaises(ValueError):
            safe_read.open_subfolder(self.folder, "..")


class ListNamesTest(SafeReadTestCase):
    def add_files(self, count):
        for number in range(count):
            (self.path / f"{number}").touch()

    def test_should_list_a_folder_of_the_limit_in_order(self):
        self.add_files(5)
        self.assertEqual(safe_read.list_names(self.folder, 5), (["0", "1", "2", "3", "4"], False))

    def test_should_stop_at_the_limit_and_say_that_there_is_more(self):
        self.add_files(6)
        names, more = safe_read.list_names(self.folder, 5)
        self.assertEqual((len(names), more), (5, True))

    def test_should_list_the_same_folder_again_after_a_stop_at_the_limit(self):
        self.add_files(6)
        safe_read.list_names(self.folder, 2)
        self.assertEqual(len(safe_read.list_names(self.folder, 10)[0]), 6)

    @unittest.skipUnless(os.access("/dev/shm", os.W_OK), "needs a folder on tmpfs")
    def test_should_list_a_file_that_was_made_after_the_last_look(self):
        # Only some file systems leave it out, tmpfs is one of them.
        with tempfile.TemporaryDirectory(dir="/dev/shm") as path:
            folder = safe_read.open_folder(path)
            self.addCleanup(os.close, folder)
            for names in (["0"], ["0", "1"]):
                Path(path, names[-1]).touch()
                self.assertEqual(safe_read.list_names(folder, 5), (names, False))

    def test_should_keep_no_descriptor_open(self):
        before = len(os.listdir("/dev/fd"))
        safe_read.list_names(self.folder, 5)
        self.assertEqual(len(os.listdir("/dev/fd")), before)


if __name__ == "__main__":
    unittest.main()
