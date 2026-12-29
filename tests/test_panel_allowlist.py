#!/usr/bin/env python3
"""Run with python3 tests/test_panel_allowlist.py. The allowlist as the page reads, checks and saves it: the rules for a
line, the difference, and what may be written where. What init-firewall.sh makes of the same lines is in
tests/test_firewall.py."""

import datetime
import fcntl
import hashlib
import json
import os
from pathlib import Path
import shutil
import stat
import subprocess
import sys
import tempfile
import unittest
from unittest import mock

REPOSITORY = Path(__file__).resolve().parent.parent
sys.dont_write_bytecode = True
sys.path.insert(0, str(REPOSITORY / "panel"))

from devenv_panel import allowlist  # noqa: E402
from devenv_panel.state import RequestRefused  # noqa: E402

TEXT = "# --- Shop ---\nshop.example.com  # the shop\n\n# --- Reports ---\nreports.example.com\n"
NEW_TEXT = TEXT + "new.example.com\n"
PROCESS_SECONDS = 30
IS_ROOT = os.geteuid() == 0

# Saves in a process of its own: argv is the path, the workspace, the state folder and the new line. It says when it
# has read the file and saves when it gets a line.
SAVER = f"""
import sys
sys.dont_write_bytecode = True
sys.path.insert(0, {str(REPOSITORY / "panel")!r})
from devenv_panel.allowlist import Allowlist
from devenv_panel.state import RequestRefused
path, workspace, own_folder, line = sys.argv[1:]
allowed = Allowlist(path, workspace=workspace, own_folder=own_folder, clone_file="/none")
file = allowed.read()
print("ready", flush=True)
sys.stdin.readline()
try:
    allowed.save({{"text": file["text"] + line + "\\n", "digest": file["digest"]}})
    print("saved")
except RequestRefused as refusal:
    print(refusal.code)
"""


def problems_of(new_text, old_text=""):
    return [(problem["line"], problem["level"], problem["code"])
            for problem in allowlist.compare(old_text, new_text)["problems"]]


def changes_of(old_text, new_text):
    return [(change["sign"], change["line"], change["text"])
            for change in allowlist.compare(old_text, new_text)["changes"]]


class RulesTest(unittest.TestCase):
    def test_should_take_names_addresses_and_ranges(self):
        for line in ("shop.example.com", "a", "Shop-1.EXAMPLE.com", "3d.example.com", "a" * 63 + ".example",
                     "203.0.113.7", "203.0.113.0/24", "203.0.113.7/32", "128.0.0.0/1", "0.0.0.0",
                     "  shop.example.com\t# a note: *"):
            with self.subTest(line=line):
                self.assertIsNone(allowlist.line_fault(line))

    def test_should_name_the_rule_that_a_line_breaks(self):
        for rule, *lines in (
                ("scheme", "https://shop.example.com", "https://shop.example.com:80/a"),
                ("path", "shop.example.com/a", "203.0.113.0/24/x"),
                ("port", "shop.example.com:443", "203.0.113.7:443"),
                ("wildcard", "*.example.com", "*"),
                ("ipv6", "2001:db8::1", "[2001:db8::1]", "2001:db8::/32", "::1"),
                ("space-inside", "a.example b.example", "203.0.113.7\t203.0.113.8  # two", "203.0.113.0 /24"),
                ("bad-name", "shop_1.example.com", "-a.example.com", "a-.example.com", "a..example",
                 "shop.example.com.", ".example.com", "a" * 64 + ".example", "a." * 126 + "ab",
                 "b\u00fccher.example", "a@b.example", "a,b", "shop.example.com\u00a0"),
                ("numeric-name", "shop.1", "0x7f000001", "127.0.0.0x1", "203.0.113.1-203.0.113.9"),
                ("bad-address", "203.0.113", "203.0.113.256", "203.0.113.07", "1.2.3.4.5", "7", "...", "/", "1.2.3/24"),
                ("bad-prefix", "0.0.0.0/0", "203.0.113.0/33", "203.0.113.0/", "203.0.113.0/024", "203.0.113.0/24/1"),
                ("host-bits", "203.0.113.7/24", "203.0.113.1/31"),
                ("hidden-character", "shop.example.com\u202e", "# a note\u2066", "shop.example.com\x0b",
                 "\ufeffshop.example", "a\x00b", "shop.example.com\r")):
            for line in lines:
                with self.subTest(rule=rule, line=line):
                    self.assertEqual(allowlist.line_fault(line), rule)

    def test_should_warn_of_a_local_network_and_of_a_wide_range(self):
        for line, warnings in (("10.1.2.3", ["local-network"]), ("192.168.1.0/24", ["local-network"]),
                               ("172.17.0.1", ["local-network"]), ("172.32.0.1", []), ("127.0.0.1", ["local-network"]),
                               ("169.254.1.1", ["local-network"]), ("100.64.0.0/10", ["local-network", "wide-range"]),
                               ("8.0.0.0/6", ["local-network", "wide-range"]), ("203.0.0.0/16", []),
                               ("204.0.0.0/15", ["wide-range"])):
            with self.subTest(line=line):
                self.assertEqual(problems_of(line), [(1, "warning", code) for code in warnings])

    def test_should_warn_of_a_repeated_entry_and_name_the_first_line(self):
        text = "shop.example.com\n203.0.113.7\nSHOP.example.com # again\n203.0.113.7/32\n# shop.example.com\n"
        found = allowlist.compare("", text)["problems"]
        self.assertEqual([(one["line"], one["code"], one["other_line"]) for one in found],
                         [(3, "repeated", 1), (4, "repeated", 2)])
        self.assertTrue(allowlist.compare("", text)["can_save"])

    def test_should_refuse_a_text_without_a_line_that_is_switched_on(self):
        for text in ("", "\n\n", "# shop.example.com\n"):
            with self.subTest(text=text):
                self.assertEqual(problems_of(text, TEXT), [(None, "error", "no-lines-on")])
                self.assertFalse(allowlist.compare(TEXT, text)["can_save"])

    def test_should_only_warn_of_an_old_line_and_say_what_the_filter_reads(self):
        old = "a.example b.example\nshop.example.com\nreports.example.com\n"
        # Above it a new line, and the line itself moved to the end.
        for new in ("new.example.com\n" + old, "shop.example.com\nreports.example.com\na.example b.example\n"):
            with self.subTest(new=new):
                answer = allowlist.compare(old, new)
                self.assertEqual([(one["level"], one["code"], one["value"]) for one in answer["problems"]],
                                 [("warning", "space-inside", "a.exampleb.example")])
                self.assertTrue(answer["can_save"])

    def test_should_refuse_a_second_copy_of_an_old_wrong_line(self):
        old = "a.example b.example\nshop.example.com\n"
        self.assertEqual(problems_of(old + "a.example b.example\n", old),
                         [(1, "warning", "space-inside"), (3, "error", "space-inside")])

    def test_should_refuse_an_old_line_that_would_lock_the_file(self):
        """At the start of the file the mark is a byte order mark, and the page would show the file for viewing only."""
        old = "shop.example.com\n\ufeff# a note\n"
        self.assertEqual(problems_of(old + "new.example.com\n", old), [(2, "warning", "hidden-character")])
        moved = "\ufeff# a note\nshop.example.com\n"
        self.assertEqual(problems_of(moved, old), [(1, "error", "hidden-character")])
        self.assertFalse(allowlist.compare(old, moved)["can_save"])
        self.assertEqual(problems_of("\ufeff# a note\nnew.example.com\n", old), [(1, "error", "hidden-character")])

    def test_should_refuse_an_old_wrong_line_that_was_changed(self):
        self.assertEqual(problems_of("shop.example.com:80\n", "shop.example.com:443\n"), [(1, "error", "port")])


class DifferenceTest(unittest.TestCase):
    def test_should_name_every_line_that_comes_or_goes_with_its_number(self):
        new = TEXT.replace("# the shop", "# shop").replace("reports.example.com\n", "") + "# end\n"
        self.assertEqual(changes_of(TEXT, new), [
            ("removed", 2, "shop.example.com  # the shop"), ("added", 2, "shop.example.com  # shop"),
            ("removed", 5, "reports.example.com"), ("added", 5, "# end")])

    def test_should_name_the_right_one_of_two_equal_lines(self):
        self.assertEqual(changes_of("a\nx\nb\nx\nc\n", "a\nb\nx\nc\nd\n"), [("removed", 2, "x"), ("added", 5, "d")])

    def test_should_show_a_line_that_moved(self):
        self.assertEqual(changes_of("a\nb\nc\n", "b\nc\na\n"), [("removed", 1, "a"), ("added", 3, "a")])

    def test_should_say_that_only_the_end_of_the_file_changes(self):
        answer = allowlist.compare("shop.example.com", "shop.example.com\n")
        self.assertEqual((answer["changes"], answer["end_changed"], answer["can_save"]), ([], True, True))

    def test_should_not_offer_to_save_the_same_text(self):
        self.assertFalse(allowlist.compare(TEXT, TEXT)["can_save"])

    def test_should_split_lines_as_the_filter_does(self):
        self.assertEqual(changes_of("a\n", "a\nb\u2028c\x0cd\n"), [("added", 2, "b\u2028c\x0cd")])

    def test_should_answer_for_two_long_texts_of_equal_lines(self):
        # Compared pair by pair this takes minutes.
        old, new = (("\n" * 60000 + word) * 2 for word in ("a", "b"))
        self.assertEqual(changes_of(old, new), [
            ("removed", 60001, "a"), ("added", 60001, "b"), ("removed", 120001, "a"), ("added", 120001, "b")])

    def test_should_name_one_line_that_comes_between_many_equal_ones(self):
        blank = "\n" * 501
        self.assertEqual(changes_of(f"a\n{blank}middle\n{blank}z\n", f"b\n{blank}middle\nnew\n{blank}y\n"), [
            ("removed", 1, "a"), ("added", 1, "b"), ("added", 504, "new"),
            ("removed", 1005, "z"), ("added", 1006, "y")])


class FileTestCase(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.root = Path(folder.name).resolve()
        self.workspace, self.own_folder, self.lists = (self.root / name for name in ("shop", "state", "lists"))
        for made in (self.workspace, self.own_folder, self.lists):
            made.mkdir(mode=0o700)
        self.clone_file = self.root / "clone.txt"
        self.clone_file.write_text(TEXT)
        self.file = self.lists / "allowlist.txt"
        self.file.write_text(TEXT)
        self.now = datetime.datetime(2026, 12, 24, 12, tzinfo=datetime.timezone.utc)

    def allowlist(self, path=None):
        return allowlist.Allowlist(str(path or self.file), workspace=str(self.workspace),
                                   own_folder=str(self.own_folder), clone_file=str(self.clone_file),
                                   now=lambda: self.now)

    def request(self, text=NEW_TEXT, digest=None):
        return {"text": text, "digest": digest or hashlib.sha256(self.file.read_bytes()).hexdigest()}

    def copies(self):
        folder = self.own_folder / "owner" / "allowlist-copies"
        return sorted(folder.iterdir()) if folder.exists() else []

    def assert_refused(self, code, call, request):
        with self.assertRaises(RequestRefused) as caught:
            call(request)
        self.assertEqual(caught.exception.code, code)

    def assert_view_only(self, reason, path=None, text=TEXT):
        """The file is shown, and neither a check nor a save takes it."""
        listed = self.allowlist(path)
        read = listed.read()
        self.assertEqual((read["reason"], read["text"], listed.summary()["reason"]), (reason, text, reason))
        for call in (listed.check, listed.save):
            self.assert_refused("allowlist-not-editable", call, self.request(digest=read["digest"] or "0" * 64))
        self.assertEqual(self.copies(), [])


class ReadTest(FileTestCase):
    def test_should_give_the_text_and_its_digest(self):
        read = self.allowlist().read()
        self.assertEqual(read, {
            "path": str(self.file), "copies": f"{self.own_folder}/owner/allowlist-copies", "reason": None,
            "digest": hashlib.sha256(TEXT.encode()).hexdigest(), "text": TEXT, "problems": []})

    def test_should_give_a_summary_without_the_text(self):
        os.utime(self.file, (0, 1766000000))
        self.assertEqual(self.allowlist().summary(), {
            "path": str(self.file), "reason": None, "digest": hashlib.sha256(self.file.read_bytes()).hexdigest(),
            "lines_on": 2, "changed": "2025-12-17T19:33:20Z"})

    def test_should_name_the_old_faults_of_the_file(self):
        self.file.write_text("a.example b.example\n")
        self.assertEqual([(one["level"], one["code"]) for one in self.allowlist().read()["problems"]],
                         [("warning", "space-inside")])

    def test_should_show_a_link_and_not_write_through_it(self):
        link = self.lists / "link.txt"
        link.symlink_to(self.file)
        self.assert_view_only("symbolic-link", link)

    def test_should_show_a_file_with_a_second_hard_link_and_not_write_it(self):
        os.link(self.file, self.lists / "second.txt")
        self.assert_view_only("more-than-one-link")

    def test_should_not_write_the_file_of_the_clone_under_any_name(self):
        (self.root / "other-way").symlink_to(self.root)
        for path in (self.clone_file, self.root / "lists" / ".." / "clone.txt", self.root / "other-way" / "clone.txt"):
            with self.subTest(path=path):
                self.assert_view_only("file-of-the-clone", path)

    def test_should_not_write_a_file_that_a_session_can_reach_or_choose(self):
        inside = self.workspace / "config" / "allowlist.txt"
        inside.parent.mkdir()
        inside.write_text(TEXT)
        # Out of the project again: a session can turn this link to another folder.
        (self.workspace / "way-out").symlink_to(self.lists)
        (self.root / "into").symlink_to(self.workspace / "config")
        (self.root / "through").symlink_to("shop/way-out")
        for path in (inside, self.workspace / "way-out" / "allowlist.txt", self.root / "into" / "allowlist.txt",
                     self.root / "through" / "allowlist.txt",
                     self.root / "shop" / ".." / "shop" / "config" / "allowlist.txt"):
            with self.subTest(path=path):
                self.assert_view_only("inside-project", path)

    def test_should_take_a_folder_that_is_a_link_outside_the_project(self):
        (self.root / "home").symlink_to(self.lists)
        self.assertIsNone(self.allowlist(self.root / "home" / "allowlist.txt").read()["reason"])

    def test_should_not_write_a_file_without_the_right_to_write_it(self):
        self.file.chmod(0o444)
        self.assert_view_only("read-only")
        self.assertEqual(self.file.read_text(), TEXT)

    @unittest.skipIf(IS_ROOT, "root may write in every folder")
    def test_should_not_write_in_a_folder_without_the_right_to_write(self):
        self.lists.chmod(0o500)
        self.addCleanup(self.lists.chmod, 0o700)
        self.assert_view_only("folder-read-only")

    @unittest.skipIf(IS_ROOT, "the file belongs to root")
    def test_should_not_write_a_file_of_another_user(self):
        with open("/etc/hosts", encoding="utf-8", errors="replace") as hosts:
            text = hosts.read()
        reason = self.allowlist("/etc/hosts").read()
        self.assertEqual((reason["reason"], reason["text"]), ("other-owner", text))

    def test_should_show_a_text_that_a_text_field_would_change_and_not_write_it(self):
        for reason, raw in (("carriage-return", b"shop.example.com\r\n"), ("carriage-return", b"a\rb\n"),
                            ("nul", b"shop.example.com\0\n"), ("byte-order-mark", b"\xef\xbb\xbfshop.example.com\n"),
                            ("not-utf8", b"shop.example.com # \xe9\n")):
            with self.subTest(raw=raw):
                self.file.write_bytes(raw)
                self.assert_view_only(reason, text=raw.decode("utf-8", "replace"))
                self.assertEqual(self.file.read_bytes(), raw)

    def test_should_say_why_there_is_no_text(self):
        os.mkfifo(self.root / "pipe")
        (self.root / "broken").symlink_to(self.root / "none")
        (self.root / "to-folder").symlink_to(self.lists)
        for reason, path in (("missing", self.root / "none.txt"), ("missing", self.root / "none" / "a.txt"),
                             ("missing", self.root / "broken"), ("missing", f"{self.file}/"),
                             ("not-a-regular-file", self.lists), ("not-a-regular-file", f"{self.lists}/"),
                             ("not-a-regular-file", self.root / "to-folder"),
                             ("not-a-regular-file", self.root / "pipe"),
                             ("not-a-full-path", "allowlist.txt"), ("not-a-full-path", "-x")):
            with self.subTest(path=path):
                self.assert_view_only(reason, path, text=None)
                self.assertEqual(self.allowlist(path).summary(),
                                 {"path": str(path), "reason": reason, "digest": None, "lines_on": None,
                                  "changed": None})

    @unittest.skipIf(IS_ROOT, "root can read every file")
    def test_should_say_that_a_file_cannot_be_read(self):
        self.file.chmod(0o200)
        self.assertEqual(self.allowlist().read()["reason"], "unreadable")

    def test_should_read_a_file_up_to_the_limit_and_none_over_it(self):
        entry = b"shop.example.com\n"
        self.file.write_bytes(entry + b"#" * (allowlist.MAX_FILE_BYTES - len(entry)))
        self.assertIsNone(self.allowlist().read()["reason"])
        with self.file.open("ab") as stream:
            stream.write(b"#")
        self.assert_view_only("too-large", text=None)

    def test_should_give_no_time_that_is_no_date(self):
        with mock.patch.object(allowlist.cards, "utc_time", side_effect=OverflowError):
            self.assertIsNone(self.allowlist().summary()["changed"])


class SaveTest(FileTestCase):
    def test_should_answer_a_check_and_write_nothing(self):
        answer = self.allowlist().check(self.request())
        self.assertEqual((answer["can_save"], answer["lines_on"], [one["line"] for one in answer["changes"]]),
                         (True, 3, [6]))
        self.assertEqual((self.file.read_text(), self.copies()), (TEXT, []))

    def test_should_write_the_bytes_of_the_text_and_keep_the_old_ones(self):
        old = "shop.example.com\t \n\n\n# \u0446\u0435\u043d\u044b \u2014 a note \nlast.example.com".encode()
        self.file.write_bytes(old)
        read = self.allowlist().read()
        text = read["text"].replace("shop.", "new.", 1)
        answer = self.allowlist().save({"text": text, "digest": read["digest"]})
        self.assertEqual(self.file.read_bytes(), old.replace(b"shop.", b"new.", 1))
        [copy] = self.copies()
        self.assertEqual((copy.read_bytes(), stat.S_IMODE(copy.stat().st_mode), answer), (
            old, 0o600, {"digest": hashlib.sha256(self.file.read_bytes()).hexdigest(), "copy": str(copy)}))
        self.assertEqual(os.listdir(self.lists), [self.file.name])

    def test_should_keep_the_mode(self):
        for mode in (0o600, 0o644, 0o640):
            with self.subTest(mode=oct(mode)):
                self.file.write_text(TEXT)
                self.file.chmod(mode)
                self.allowlist().save(self.request())
                self.assertEqual((self.file.read_text(), stat.S_IMODE(self.file.stat().st_mode)), (NEW_TEXT, mode))

    def test_should_refuse_a_text_with_an_error_that_no_check_has_seen(self):
        for text in (f"{TEXT}*.example.com\n", "", "# nothing\n"):
            with self.subTest(text=text):
                self.assert_refused("allowlist-invalid", self.allowlist().save, self.request(text))
        self.assertEqual((self.file.read_text(), self.copies()), (TEXT, []))

    def test_should_not_save_a_text_that_would_lock_the_file(self):
        old = "shop.example.com\n\ufeff# a note\n"
        self.file.write_text(old, encoding="utf-8")
        request = self.request("\ufeff# a note\nshop.example.com\n")
        self.assertFalse(self.allowlist().check(request)["can_save"])
        self.assert_refused("allowlist-invalid", self.allowlist().save, request)
        self.assertEqual((self.file.read_text(encoding="utf-8"), self.copies()), (old, []))

    def test_should_refuse_the_text_after_a_change_by_hand(self):
        listed, request = self.allowlist(), self.request()
        self.file.write_text(TEXT + "by-hand.example.com\n")
        for call in (listed.check, listed.save):
            self.assert_refused("allowlist-changed", call, request)
        self.assertEqual((self.file.read_text(), self.copies()), (TEXT + "by-hand.example.com\n", []))

    def test_should_refuse_the_text_when_the_file_changes_right_before_the_rename(self):
        """Another content, another file with the same content, a link and another mode."""
        def write():
            self.file.write_text("by-hand.example.com\n")

        def replace():
            other = self.lists / "other"
            other.write_text(TEXT)
            other.replace(self.file)

        def link():
            self.file.unlink()
            self.file.symlink_to(self.clone_file)
        for change in (write, replace, link, lambda: self.file.chmod(0o640)):
            self.file.unlink()
            self.file.write_text(TEXT)
            fsync = os.fsync

            def change_and_sync(descriptor):
                # The copy of the old text is synced too: the change comes with the new file of the list.
                if os.fstat(descriptor).st_size == len(NEW_TEXT) and stat.S_ISREG(os.fstat(descriptor).st_mode):
                    change()
                fsync(descriptor)
            with self.subTest(change=change), mock.patch.object(os, "fsync", change_and_sync):
                self.assert_refused("allowlist-changed", self.allowlist().save, self.request())
            self.assertNotEqual(self.file.read_text(), NEW_TEXT)
            self.assertEqual((os.listdir(self.lists), self.copies()), ([self.file.name], []))
            self.assertEqual(self.clone_file.read_text(), TEXT)

    def test_should_refuse_the_text_when_its_folder_is_another_one_now(self):
        way = self.root / "way"
        way.symlink_to(self.lists)
        other = self.root / "other"
        shutil.copytree(self.lists, other)
        write = allowlist.temporary_bytes

        def turn_and_write(folder, name, content, **rights):
            if name == self.file.name:
                way.unlink()
                way.symlink_to(other)
            return write(folder, name, content, **rights)
        with mock.patch.object(allowlist, "temporary_bytes", turn_and_write):
            self.assert_refused("allowlist-changed", self.allowlist(way / self.file.name).save, self.request())
        self.assertEqual((self.file.read_text(), (other / self.file.name).read_text()), (TEXT, TEXT))

    def test_should_leave_the_old_file_whole_after_a_failure(self):
        """The copy of the old text is written, and then a step with the new file of the list fails."""
        self.allowlist().save(self.request("first.example.com\n"))
        [earlier] = self.copies()
        old, inode = self.file.read_bytes(), self.file.stat().st_ino
        fsync, replace = os.fsync, os.replace
        copies_seen = []

        def fail():
            copies_seen.append(len(self.copies()))
            raise OSError(28, "No space left")

        def failing_fsync(descriptor):
            if os.fstat(descriptor).st_ino in [path.stat().st_ino for path in self.lists.iterdir()]:
                fail()
            fsync(descriptor)

        def failing_replace(source, target, **folders):
            if target == self.file.name:
                fail()
            replace(source, target, **folders)

        # Only the new file of the list gets the mode of another one.
        for name, failing in (("fsync", failing_fsync), ("replace", failing_replace), ("fchmod", lambda *_: fail())):
            copies_seen.clear()
            with self.subTest(name=name), mock.patch.object(os, name, failing), mock.patch("sys.stderr") as terminal:
                self.assert_refused("allowlist-not-written", self.allowlist().save, self.request())
                self.assertIn("No space left", "".join(call.args[0] for call in terminal.write.call_args_list))
                self.assertEqual(copies_seen, [2])
                self.assertEqual((self.file.read_bytes(), self.file.stat().st_ino), (old, inode))
                self.assertEqual(os.listdir(self.lists), [self.file.name])
                self.assertEqual(os.listdir(earlier.parent), [earlier.name])

    def test_should_write_no_list_without_a_copy_of_the_old_one(self):
        (self.own_folder / "owner").touch()
        with mock.patch("sys.stderr"):
            self.assert_refused("allowlist-not-written", self.allowlist().save, self.request())
        self.assertEqual(self.file.read_text(), TEXT)

    def test_should_keep_the_newest_ten_copies(self):
        listed = self.allowlist()
        for number in range(13):
            self.now += datetime.timedelta(seconds=1)
            listed.save(self.request(f"h{number}.example.com\n"))
        (self.own_folder / "owner" / "allowlist-copies" / "note.txt").touch()
        # A clock that was put back: the names go on after the newest one.
        self.now -= datetime.timedelta(days=1)
        kept = [listed.save(self.request(f"late{number}.example.com\n"))["copy"] for number in range(2)]
        texts = [path.read_text() for path in self.copies() if path.name != "note.txt"]
        self.assertEqual(texts, [f"{name}.example.com\n" for name in (*(f"h{n}" for n in range(4, 13)), "late0")])
        self.assertEqual([str(path) for path in self.copies()[-3:-1]], kept)

    def test_should_leave_a_file_among_the_copies_whose_name_is_no_time(self):
        listed = self.allowlist()
        listed.save(self.request())
        strange = self.copies()[0].with_name("99999999T999999999999Z-0123abcd.txt")
        strange.touch()
        listed.save(self.request("shop.example.com\n"))
        self.assertEqual((len(self.copies()), self.copies()[-1]), (3, strange))

    def test_should_write_nothing_for_the_same_text(self):
        inode = self.file.stat().st_ino
        self.assertEqual(self.allowlist().save(self.request(TEXT)),
                         {"digest": hashlib.sha256(TEXT.encode()).hexdigest(), "copy": None})
        self.assertEqual((self.file.stat().st_ino, self.copies()), (inode, []))

    def test_should_take_a_text_up_to_the_limit_and_none_over_it(self):
        text = "shop.example.com\n#" + "\u0436" * ((allowlist.MAX_FILE_BYTES - 18) // 2)
        self.assertEqual(len(text.encode()), allowlist.MAX_FILE_BYTES)
        for call in (self.allowlist().check, self.allowlist().save):
            self.assert_refused("allowlist-too-large", call, self.request(text + "#"))
        self.allowlist().save(self.request(text))
        self.assertIsNone(self.allowlist().read()["reason"])

    def test_should_refuse_a_request_of_another_form(self):
        good = self.request()
        for request in ({}, {"text": NEW_TEXT}, {**good, "path": "/x"}, {**good, "text": None}, {**good, "digest": "0"},
                        {**good, "digest": None}, {**good, "text": "shop.example.com\ud800"}):
            for call in (self.allowlist().check, self.allowlist().save):
                with self.subTest(request=request):
                    self.assert_refused("bad-request", call, request)

    def test_should_wait_for_the_lock_of_another_panel_and_then_give_up(self):
        holder = os.open(self.lists, os.O_RDONLY)
        self.addCleanup(os.close, holder)
        fcntl.flock(holder, fcntl.LOCK_EX)
        with mock.patch.object(allowlist, "LOCK_SECONDS", 0.2):
            self.assert_refused("allowlist-busy", self.allowlist().save, self.request())
        self.assertEqual(self.file.read_text(), TEXT)

    def test_should_let_one_of_two_processes_save_and_tell_the_other(self):
        """Two panels of two projects, each with a state folder of its own, that read the same file."""
        processes = []
        for name in ("first", "second"):
            own = self.root / name
            own.mkdir(mode=0o700)
            process = subprocess.Popen(
                [sys.executable, "-c", SAVER, str(self.file), str(self.workspace), str(own), f"{name}.example.com"],
                stdin=subprocess.PIPE, stdout=subprocess.PIPE, text=True)
            self.addCleanup(process.communicate)
            self.addCleanup(process.kill)
            processes.append(process)
        for process in processes:
            self.assertEqual(process.stdout.readline(), "ready\n")
        # Both wait for this lock, so that they save at the same time.
        holder = os.open(self.lists, os.O_RDONLY)
        fcntl.flock(holder, fcntl.LOCK_EX)
        for process in processes:
            process.stdin.write("\n")
            process.stdin.flush()
        os.close(holder)
        answers = [process.communicate(timeout=PROCESS_SECONDS)[0].strip() for process in processes]
        self.assertEqual(sorted(answers), ["allowlist-changed", "saved"])
        winner = ("first", "second")[answers.index("saved")]
        self.assertEqual(self.file.read_text(), f"{TEXT}{winner}.example.com\n")


class DefaultListTest(unittest.TestCase):
    def test_should_find_no_fault_in_the_list_that_comes_with_devenv(self):
        text = (REPOSITORY / "allowlist.txt").read_text(encoding="utf-8")
        self.assertEqual(allowlist.compare(text, text)["problems"], [])

    def test_should_fit_the_largest_text_into_a_request(self):
        text = '"' * allowlist.MAX_FILE_BYTES
        self.assertLess(len(json.dumps({"text": text, "digest": "0" * 64})), allowlist.MAX_BODY_BYTES)


if __name__ == "__main__":
    unittest.main()
