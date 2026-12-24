"""Tests of the add-on descriptions, `panel/devenv_panel/addons.py`. Run: python3 tests/test_panel_addons.py"""

import json
import os
import shutil
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

sys.dont_write_bytecode = True
TESTS = Path(__file__).resolve().parent
sys.path.insert(0, str(TESTS.parent / "panel"))

from devenv_panel import addons, safe_read  # noqa: E402

FIXTURES = TESTS / "fixtures" / "panel"
SECRET = "SECRET-VALUE"


class AddonsTestCase(unittest.TestCase):
    def setUp(self):
        temporary = tempfile.TemporaryDirectory()
        self.addCleanup(temporary.cleanup)
        self.root = Path(temporary.name)
        self.folder = self.root / "workspace" / ".agents" / "addons"
        self.folder.mkdir(parents=True)
        self.workspace = safe_read.open_folder(str(self.root / "workspace"))
        self.addCleanup(os.close, self.workspace)

    def write(self, name, content):
        path = self.folder / name
        path.write_bytes(content if isinstance(content, bytes) else content.encode("utf-8"))
        return path

    def read(self, inbox=True):
        return addons.read_addons(self.workspace, {"inbox": inbox})

    def described(self):
        return self.read()[0][1:]

    def only_entry(self):
        entries = self.described()
        self.assertEqual(len(entries), 1, self.read()[1])
        return entries[0]

    def notices(self):
        return [(notice["file"], notice["problem"]) for notice in self.read()[1]]

    def assert_invalid(self, content, error):
        self.write("tool.conf", content)
        entries, notices = self.read()
        self.assertEqual((entries[1:], notices), ([], [{
            "source": "workspace", "start": "", "file": ".agents/addons/tool.conf", "problem": "invalid",
            "errors": [error]}]))


class PanelEntry(AddonsTestCase):
    def test_should_give_the_inbox_entry_first(self):
        self.write("a.conf", "order=0\n")
        self.assertEqual(self.read()[0][0], {
            "id": "inbox", "source": "panel", "title": {}, "what": {}, "agents": ["claude", "codex", "agy"],
            "configured": {}, "order": 0, "switch": {"id": "inbox", "on": True}, "warnings": []})

    def test_should_give_the_switch_off(self):
        self.assertEqual(self.read(inbox=False)[0][0]["switch"], {"id": "inbox", "on": False})

    def test_should_give_the_inbox_alone_without_the_folder(self):
        shutil.rmtree(self.folder.parent)
        entries, notices = self.read()
        self.assertEqual(([entry["id"] for entry in entries], notices), (["inbox"], []))


class Descriptions(AddonsTestCase):
    def test_should_give_the_entries_of_the_state_object(self):
        for name in ("selftest.conf", "baseline.conf"):
            shutil.copy(FIXTURES / "addons" / name, self.folder / name)
        example = json.loads((FIXTURES / "state-example.json").read_text(encoding="utf-8"))
        self.assertEqual(self.read(), (example["units"]["addons"]["data"], []))

    def test_should_give_defaults_to_an_empty_file(self):
        self.write("tool.conf", "")
        self.assertEqual(self.only_entry(), {
            "id": "tool", "source": "workspace", "title": {}, "what": {}, "agents": [], "configured": {},
            "order": 1000, "switch": None, "warnings": []})

    def test_should_give_a_language_only_when_the_file_has_its_key(self):
        self.write("tool.conf", "title.ru=Только\n")
        self.assertEqual(self.only_entry()["title"], {"ru": "Только"})

    def test_should_skip_comments_and_blank_lines_and_trim_spaces(self):
        self.write("tool.conf", "\n  # title=no\n \n\t title \t=  A name  \r\n")
        self.assertEqual(self.only_entry()["title"], {"en": "A name"})

    def test_should_split_a_line_at_the_first_equals_sign(self):
        self.write("tool.conf", "what=a=b\n")
        self.assertEqual(self.only_entry()["what"], {"en": "a=b"})

    def test_should_sort_by_order_then_by_id(self):
        for name, order in (("c.conf", "5"), ("b.conf", "5"), ("a.conf", "9999"), ("d.conf", "0")):
            self.write(name, f"order={order}\n")
        self.write("e.conf", "")
        self.assertEqual([entry["id"] for entry in self.described()], ["d", "b", "c", "e", "a"])

    def test_should_take_a_value_of_400_characters(self):
        self.write("tool.conf", f"what={'x' * 400}\n")
        self.assertEqual(self.only_entry()["what"], {"en": "x" * 400})

    def test_should_take_an_id_of_40_characters(self):
        self.write("a" * 40 + ".conf", "")
        self.assertEqual(self.only_entry()["id"], "a" * 40)

    def test_should_name_an_unknown_key_as_a_warning(self):
        self.write("tool.conf", "switch=x\ntitle.de=y\n")
        self.assertEqual(self.only_entry()["warnings"], ["unknown key: switch", "unknown key: title.de"])

    def test_should_not_show_an_unknown_key_with_an_unusual_name(self):
        self.write("tool.conf", "<b>=x\n")
        self.assertEqual(self.only_entry()["warnings"], ["unknown key: (a key with an unusual name)"])

    def test_should_give_at_most_ten_warnings_of_a_file(self):
        self.write("tool.conf", "".join(f"k{number}=x\n" for number in range(20)))
        self.assertEqual(len(self.only_entry()["warnings"]), 10)


class InvalidFiles(AddonsTestCase):
    def test_should_refuse_a_value_over_400_characters(self):
        self.assert_invalid(f"what={'x' * 401}\n", "what: longer than 400 characters")

    def test_should_refuse_a_value_with_a_control_character(self):
        self.assert_invalid(f"title={SECRET}\x1b[31m\n", "title: holds a control character or a direction mark")

    def test_should_refuse_a_control_character_at_the_end_of_a_value(self):
        self.assert_invalid("title=a\x0c\n", "title: holds a control character or a direction mark")

    def test_should_refuse_a_value_with_a_direction_mark(self):
        self.assert_invalid("title=a\u202eb\n", "title: holds a control character or a direction mark")

    def test_should_refuse_a_bad_value_of_an_unknown_key(self):
        self.assert_invalid("run=a\x00b\n", "run: holds a control character or a direction mark")

    def test_should_refuse_another_agent_word(self):
        self.assert_invalid(f"agents=claude,{SECRET}\n", "agents: only these words: claude, codex, agy")

    def test_should_refuse_an_order_that_is_not_a_whole_number(self):
        for order in ("", "-1", "1.5", "10000", "ten", "١"):
            with self.subTest(order=order):
                self.assert_invalid(f"order={order}\n", "order: must be a whole number from 0 to 9999")

    def test_should_refuse_a_line_without_an_equals_sign(self):
        self.assert_invalid(f"title=a\n{SECRET}\n", 'line 2: no "="')

    def test_should_refuse_a_key_twice(self):
        self.assert_invalid("title=a\ntitle=b\n", "title: the key stands twice")

    def test_should_refuse_a_file_that_is_not_utf_8(self):
        self.assert_invalid(b"title=\xff\n", "the file: not UTF-8")

    def test_should_give_at_most_ten_errors_of_a_file(self):
        self.write("tool.conf", "x\n" * 20)
        self.assertEqual(len(self.read()[1][0]["errors"]), 10)


class RefusedFiles(AddonsTestCase):
    def assert_refused(self, problem):
        self.assertEqual((self.described(), self.notices()), ([], [(".agents/addons/tool.conf", problem)]))

    def outside(self):
        path = self.root / "other.conf"
        path.write_text(f"title={SECRET}\n")
        return path

    def test_should_refuse_a_link(self):
        (self.folder / "tool.conf").symlink_to(self.outside())
        self.assert_refused("symbolic-link")

    def test_should_refuse_a_fifo(self):
        os.mkfifo(self.folder / "tool.conf")
        self.assert_refused("not-a-regular-file")

    def test_should_refuse_a_file_with_a_second_hard_link(self):
        os.link(self.outside(), self.folder / "tool.conf")
        self.assert_refused("more-than-one-link")

    def test_should_refuse_a_file_over_8_kib(self):
        self.write("tool.conf", "#" * (8 * 1024 + 1))
        self.assert_refused("too-large")

    def test_should_name_a_folder_that_is_a_link(self):
        self.write("tool.conf", "")
        self.folder.rename(self.root / "elsewhere")
        self.folder.symlink_to(self.root / "elsewhere")
        self.assertEqual((self.described(), self.notices()), ([], [(".agents/addons", "symbolic-link")]))


class Names(AddonsTestCase):
    def test_should_name_a_bad_file_name(self):
        for name in ("Tool.conf", "-a.conf", "a_b.conf", "a.conf.bak", "README.md", "a" * 41 + ".conf"):
            with self.subTest(name=name):
                path = self.write(name, "title=a\n")
                self.assertEqual((self.described(), self.notices()), ([], [(f".agents/addons/{name}", "bad-name")]))
                path.unlink()

    def test_should_pass_over_a_name_that_starts_with_a_dot(self):
        self.write(".tool.conf", "title=a\n")
        self.assertEqual((self.described(), self.notices()), ([], []))

    def test_should_keep_the_id_inbox_for_the_panel(self):
        self.write("inbox.conf", "title=a\n")
        self.assertEqual((self.described(), self.notices()), ([], [(".agents/addons/inbox.conf", "reserved-id")]))

    def test_should_cut_a_shown_name_and_replace_control_characters(self):
        self.write("a\nb\u202e" + "c" * 200, "")
        self.assertEqual(self.notices(), [(".agents/addons/a?b?" + "c" * 116, "bad-name")])


class Bounds(AddonsTestCase):
    def test_should_read_at_most_50_files(self):
        for number in range(51):
            self.write(f"t{number:02}.conf", "")
        self.assertEqual((len(self.described()), self.notices()), (50, [(".agents/addons", "too-many")]))

    def test_should_give_at_most_50_notices_and_say_too_many(self):
        for number in range(60):
            self.write(f"Bad{number:02}.conf", "")
        notices = self.notices()
        self.assertEqual((len(notices), notices[0], notices[-1]),
                         (51, (".agents/addons/Bad00.conf", "bad-name"), (".agents/addons", "too-many")))

    def test_should_leave_out_an_entry_over_the_byte_bound_and_say_too_many(self):
        self.write("a.conf", "")
        self.write("b.conf", f"what={'x' * 400}\n")
        self.write("c.conf", "")
        two_small_entries = 2 * len(json.dumps(self.described()[0]))
        with mock.patch.object(addons, "MOST_ADDONS_BYTES", two_small_entries):
            self.assertEqual(([entry["id"] for entry in self.described()], self.notices()),
                             (["a", "c"], [(".agents/addons", "too-many")]))

    def test_should_say_too_many_when_the_folder_has_over_200_names(self):
        for number in range(201):
            self.write(f".hidden{number}", "")
        self.assertEqual(self.notices(), [(".agents/addons", "too-many")])


if __name__ == "__main__":
    unittest.main()
