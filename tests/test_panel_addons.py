"""Tests of the add-on descriptions, `panel/devenv_panel/addons.py`. Run: python3 tests/test_panel_addons.py"""

import datetime
import hashlib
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

from devenv_panel import addons, output, safe_read, state, units  # noqa: E402
from panel_demo_state import FakeState  # noqa: E402

FIXTURES = TESTS / "fixtures" / "panel"
SECRET = "SECRET-VALUE"
NOW = datetime.datetime(2026, 12, 24, 12, 30, tzinfo=datetime.timezone.utc)
REPORT = {"format": 1, "state": "ok", "summary": "12 checks passed", "reported": "2026-12-24T12:29:00Z"}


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

    def read(self, inbox=True, switches=(), described=(), sessions=(), session_file=units.no_session_file):
        return addons.read_unit(units.Context(
            workspace=self.workspace, now=NOW, switches={"inbox": inbox, **dict(switches)},
            described=dict(described), sessions=tuple(sessions), session_file=session_file))

    def described(self):
        return self.read()[0][1:]

    def only_entry(self):
        entries = self.described()
        self.assertEqual(len(entries), 1, self.read()[1])
        return entries[0]

    def notices(self):
        return [(notice["file"], notice["problem"]) for notice in self.read()[1]]

    def assert_invalid(self, content, *errors, problem="invalid"):
        self.write("tool.conf", content)
        entries, notices = self.read()
        self.assertEqual((entries[1:], notices), ([], [{
            "source": "workspace", "start": "", "file": ".agents/addons/tool.conf", "problem": problem,
            "errors": list(errors)}]))


class PanelEntry(AddonsTestCase):
    def test_should_give_the_inbox_entry_first(self):
        self.write("a.conf", "order=0\n")
        self.assertEqual(self.read()[0][0], {
            "id": "inbox", "source": "panel", "title": {}, "what": {}, "agents": ["claude", "codex", "agy"],
            "configured": {}, "order": 0, "switch": {"id": "inbox", "on": True, "changed": False, "digest": None},
            "status": None, "not_reported": None, "reports_left_out": False, "warnings": []})

    def test_should_give_the_switch_off(self):
        self.assertEqual(self.read(inbox=False)[0][0]["switch"], {"id": "inbox", "on": False, "changed": False,
                                                                 "digest": None})

    def test_should_give_the_inbox_alone_without_the_folder(self):
        shutil.rmtree(self.folder.parent)
        entries, notices = self.read()
        self.assertEqual(([entry["id"] for entry in entries], notices), (["inbox"], []))


class Descriptions(AddonsTestCase):
    def test_should_give_the_entries_of_the_state_object(self):
        for name in ("selftest.conf", "baseline.conf", "reports.conf"):
            shutil.copy(FIXTURES / "addons" / name, self.folder / name)
        example = json.loads((FIXTURES / "state-example.json").read_text(encoding="utf-8"))
        data = example["units"]["addons"]["data"]
        sent = {report["start"]: json.dumps({"format": 1, **report}).encode() for report in data[1]["status"]}
        read = self.read(switches=example["switches"], described={"baseline": "0" * 64}, sessions=example["sessions"],
                         session_file=lambda start, name, _: sent.get(start) if name == "selftest.json" else None)
        self.assertEqual(read, (data, []))

    def test_should_give_defaults_to_an_empty_file(self):
        self.write("tool.conf", "")
        self.assertEqual(self.only_entry(), {
            "id": "tool", "source": "workspace", "title": {}, "what": {}, "agents": [], "configured": {},
            "order": 1000, "switch": None, "status": None, "not_reported": None, "reports_left_out": False,
            "warnings": []})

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
        self.write("tool.conf", "run=x\ntitle.de=y\n")
        self.assertEqual(self.only_entry()["warnings"], ["unknown key: run", "unknown key: title.de"])

    def test_should_not_show_an_unknown_key_with_an_unusual_name(self):
        self.write("tool.conf", "<b>=x\n")
        self.assertEqual(self.only_entry()["warnings"], ["unknown key: (a key with an unusual name)"])

    def test_should_give_at_most_ten_warnings_of_a_file(self):
        self.write("tool.conf", "".join(f"k{number}=x\n" for number in range(20)))
        self.assertEqual(len(self.only_entry()["warnings"]), 10)


class Switches(AddonsTestCase):
    """What the entry says of the stored value. The clicks are in test_panel_state.py."""

    def setUp(self):
        super().setUp()
        self.content = "title=a\nswitch=yes\n"
        self.write("tool.conf", self.content)
        self.digest = hashlib.sha256(self.content.encode()).hexdigest()

    def switch(self, **stored):
        return self.read(**stored)[0][1]["switch"]

    def test_should_give_a_switch_without_a_stored_value(self):
        self.assertEqual(self.switch(), {"id": "tool", "on": None, "changed": False, "digest": self.digest})

    def test_should_give_the_stored_value(self):
        for on in (True, False):
            with self.subTest(on=on):
                self.assertEqual(self.switch(switches={"tool": on}, described={"tool": self.digest}),
                                 {"id": "tool", "on": on, "changed": False, "digest": self.digest})

    def test_should_say_that_the_description_is_not_the_one_of_the_click(self):
        content = self.content + "# one more line\n"
        self.write("tool.conf", content)
        self.assertEqual(self.switch(switches={"tool": False}, described={"tool": self.digest}),
                         {"id": "tool", "on": False, "changed": True,
                          "digest": hashlib.sha256(content.encode()).hexdigest()})

    def test_should_say_changed_when_the_description_of_the_click_is_not_known(self):
        self.assertTrue(self.switch(switches={"tool": True})["changed"])

    def test_should_give_no_switch_to_a_description_that_does_not_ask_for_one(self):
        self.write("tool.conf", "title=a\n")
        self.assertIsNone(self.switch())

    def test_should_show_a_stored_value_when_the_description_asks_for_no_switch_any_more(self):
        content = "title=a\n"
        self.write("tool.conf", content)
        for described in ({}, {"tool": hashlib.sha256(content.encode()).hexdigest()}):
            with self.subTest(described=described):
                self.assertEqual(self.switch(switches={"tool": False}, described=described),
                                 {"id": "tool", "on": False, "changed": True, "digest": None})

    def stored_entry(self, addon_id, on):
        return {"id": addon_id, "source": "stored", "title": {}, "what": {}, "agents": [], "configured": {},
                "order": 9999, "switch": {"id": addon_id, "on": on, "changed": True, "digest": None},
                "status": None, "not_reported": None, "reports_left_out": False, "warnings": []}

    def test_should_show_the_stored_values_without_a_valid_description_last_and_by_id(self):
        self.write("tool.conf", self.content + "order=9999\n")
        self.write("broken.conf", "order=ten\n")
        entries, _ = self.read(switches={"z": True, "a": False, "broken": True, "tool": True})
        self.assertEqual([entry["id"] for entry in entries], ["inbox", "tool", "a", "broken", "z"])
        self.assertEqual(entries[2:], [self.stored_entry("a", False), self.stored_entry("broken", True),
                                       self.stored_entry("z", True)])

    def test_should_show_the_stored_values_without_the_folder(self):
        shutil.rmtree(self.folder)
        self.assertEqual(self.read(switches={"tool": True})[0][1:], [self.stored_entry("tool", True)])

    def test_should_not_let_large_descriptions_hide_a_stored_value(self):
        # Room for each of the two entries, and not for both.
        size = max(len(json.dumps(entry)) for entry in (self.stored_entry("gone", True), self.only_entry()))
        with mock.patch.object(addons, "MOST_ADDONS_BYTES", size + 10):
            entries, notices = self.read(switches={"gone": True})
        self.assertEqual(entries[1:], [self.stored_entry("gone", True)])
        self.assertEqual([notice["problem"] for notice in notices], ["too-many"])

    def test_should_count_the_stored_values_into_the_byte_bound(self):
        with mock.patch.object(addons, "MOST_ADDONS_BYTES", 10):
            entries, notices = self.read(switches={"gone": True})
        self.assertEqual((entries[1:], [notice["problem"] for notice in notices]), ([], ["too-many"]))


class InvalidFiles(AddonsTestCase):
    def test_should_refuse_another_value_of_switch_and_status(self):
        for key, word, values in (("switch", "yes", ("", "no", "on", "YES")), ("status", "session", ("", "yes"))):
            for value in values:
                with self.subTest(key=key, value=value):
                    self.assert_invalid(f"{key}={value}\n", f"{key}: only this word: {word}")

    def test_should_take_format_1_as_no_format(self):
        self.write("tool.conf", "format=1\ntitle=a\n")
        self.assertEqual((self.only_entry()["title"], self.only_entry()["warnings"]), ({"en": "a"}, []))

    def test_should_refuse_another_format_whatever_else_is_wrong(self):
        for content in ("format=2\n", "format=\n", "format=01\n", f"order=ten\n{SECRET}\nformat={SECRET}\n"):
            with self.subTest(content=content):
                self.assert_invalid(content, problem="newer-format")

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


class ReportsTestCase(unittest.TestCase):
    """The status files, read by a panel from the folders that the launcher makes."""

    def setUp(self):
        temporary = tempfile.TemporaryDirectory()
        self.addCleanup(temporary.cleanup)
        self.root = Path(temporary.name)
        self.state = FakeState(temporary.name)
        self.addCleanup(self.state.close)
        self.session = self.state.start_session()
        (self.state.workspace / ".agents" / "addons").mkdir(parents=True)
        self.describe("tool")

    def describe(self, addon_id, text="status=session\nagents=claude,codex,agy\n"):
        (self.state.workspace / ".agents" / "addons" / f"{addon_id}.conf").write_text(text)

    def put(self, session=None, addon_id="tool", **changes):
        path = (session or self.session).status / f"{addon_id}.json"
        path.write_text(json.dumps({**REPORT, **changes}))
        return path

    def read(self):
        """(the entries without the panel's own, the notices of the unit), from a panel that has read nothing yet."""
        addons_unit = {unit.id: unit for unit in units.UNITS}["addons"]
        panel = state.Panel(str(self.state.folder), str(self.state.workspace), units=(addons_unit,), now=lambda: NOW)
        whole = panel.with_units({**panel.read_core(), "notices": []})
        self.sessions = [session["start"] for session in whole["sessions"]]
        self.assertIsNone(whole["units"]["addons"]["problem"])
        return whole["units"]["addons"]["data"][1:], whole["notices"]

    def reports(self):
        return self.read()[0][0]["status"]

    def silent(self):
        return self.read()[0][0]["not_reported"]


class Reports(ReportsTestCase):
    def test_should_give_an_empty_list_when_no_session_reports(self):
        self.assertEqual((self.reports(), self.read()[1]), ([], []))

    def test_should_give_no_list_to_a_description_that_does_not_ask_for_one(self):
        self.put()
        self.describe("tool", "title=a\n")
        self.assertIsNone(self.reports())

    def test_should_give_one_report_of_each_session_in_the_order_of_the_sessions(self):
        gone = self.state.start_session(number=2, connected=False)
        gone.submit(kind="note", title="a", question="b", blocking=False, wake="waiter")
        silent, last = self.state.start_session(number=3), self.state.start_session(number=4)
        self.put(gone, state="fail", summary="one failed")
        self.put(last, state="running", summary="")
        self.put()
        shown = {"state": "ok", "summary": "12 checks passed", "reported": "2026-12-24T12:29:00Z"}
        self.assertEqual(self.reports(), [
            {"start": self.session.start, **shown},
            {"start": last.start, **shown, "state": "running", "summary": ""},
            {"start": gone.start, **shown, "state": "fail", "summary": "one failed"}])
        self.assertEqual(self.sessions, [self.session.start, silent.start, last.start, gone.start])

    def test_should_not_show_a_session_that_the_page_does_not_show(self):
        self.put(self.state.start_session(number=2, connected=False))
        self.assertEqual(self.reports(), [])

    def test_should_ignore_an_unknown_key_and_a_name_of_a_session_in_the_file(self):
        self.put(start="another", more={"a": [1]})
        self.assertEqual([(report["start"], sorted(report)) for report in self.reports()],
                         [(self.session.start, ["reported", "start", "state", "summary"])])

    def test_should_take_a_report_without_a_summary(self):
        self.put().write_text('{"format": 1, "state": "warn", "reported": "2026-12-24T12:29:00Z"}')
        self.assertEqual(self.reports()[0]["summary"], "")

    def test_should_read_nothing_from_a_session_of_an_older_launcher(self):
        self.session.status.rmdir()
        self.assertEqual((self.reports(), self.read()[1]), ([], []))


class NotReported(ReportsTestCase):
    """`not_reported`: the connected sessions without a usable report. The bounds are in ReportBounds."""

    def test_should_name_the_connected_sessions_without_a_report_in_the_order_of_the_sessions(self):
        second, third = self.state.start_session("codex"), self.state.start_session("agy")
        self.assertEqual(self.silent(), [self.session.start, second.start, third.start])

    def test_should_not_name_a_session_that_reported(self):
        second = self.state.start_session("codex")
        self.put()
        self.assertEqual(self.silent(), [second.start])

    def test_should_give_an_empty_list_when_every_connected_session_reported(self):
        self.put()
        self.assertEqual(self.silent(), [])

    def test_should_not_name_a_session_that_is_not_connected(self):
        gone = self.state.start_session(number=2, connected=False)
        gone.submit(kind="note", title="a", question="b", blocking=False, wake="waiter")
        self.assertEqual(self.silent(), [self.session.start])
        self.assertEqual(self.sessions, [self.session.start, gone.start])

    def test_should_name_a_session_whose_report_cannot_be_used(self):
        self.put().write_text("{")
        entries, notices = self.read()
        self.assertEqual((entries[0]["not_reported"], [notice["problem"] for notice in notices]),
                         ([self.session.start], ["bad-json"]))

    def test_should_answer_for_each_tool_on_its_own(self):
        self.describe("other")
        self.put(addon_id="other")
        self.assertEqual([entry["not_reported"] for entry in self.read()[0]], [[], [self.session.start]])

    def test_should_give_null_to_a_description_that_does_not_ask_for_a_status(self):
        self.describe("tool", "title=a\n")
        self.assertIsNone(self.silent())

    def test_should_not_name_a_session_of_a_cli_that_the_tool_does_not_name(self):
        codex = self.state.start_session("codex")
        self.state.start_session("agy")
        self.describe("tool", "status=session\nagents=claude,codex\n")
        self.assertEqual(self.silent(), [self.session.start, codex.start])

    def test_should_name_a_shell_session_whatever_the_tool_names(self):
        shell = self.state.start_session("-")
        self.describe("tool", "status=session\nagents=codex\n")
        self.assertEqual(self.silent(), [shell.start])

    def test_should_name_every_connected_session_for_a_tool_that_names_no_cli(self):
        self.state.start_session("-")
        self.describe("tool", "status=session\n")
        named = self.silent()
        self.assertEqual((len(self.sessions) > 1, named), (True, self.sessions))

    def test_should_name_the_shown_sessions_when_the_list_of_sessions_is_cut(self):
        self.state.start_session(number=2)
        for bound in ("MAX_SESSIONS_SHOWN", "MAX_STARTS_READ"):
            with self.subTest(bound=bound), mock.patch.object(state, bound, 1):
                named = self.silent()
                self.assertEqual((len(self.sessions), named), (1, self.sessions))


class RefusedReports(ReportsTestCase):
    def setUp(self):
        super().setUp()
        self.path = self.session.status / "tool.json"

    def assert_refused(self, problem, *errors):
        entries, notices = self.read()
        self.assertEqual((entries[0]["status"], notices), ([], [{
            "source": "session", "start": self.session.start, "file": "status/tool.json", "problem": problem,
            "errors": list(errors)}]))

    def outside(self):
        path = self.root / "outside.json"
        path.write_text(json.dumps({**REPORT, "summary": SECRET}))
        return path

    def test_should_refuse_a_fifo_without_waiting(self):
        os.mkfifo(self.path)
        self.assert_refused("not-a-regular-file")

    def test_should_refuse_a_link(self):
        self.path.symlink_to(self.outside())
        self.assert_refused("symbolic-link")

    def test_should_refuse_a_second_hard_link(self):
        os.link(self.outside(), self.path)
        self.assert_refused("more-than-one-link")

    def test_should_refuse_a_file_in_a_folder_that_is_a_link(self):
        self.session.status.rmdir()
        (self.root / "elsewhere").mkdir()
        self.outside().rename(self.root / "elsewhere" / "tool.json")
        self.session.status.symlink_to(self.root / "elsewhere")
        self.assert_refused("symbolic-link")

    def test_should_refuse_a_file_over_4_kib(self):
        content = json.dumps(REPORT)
        self.path.write_text(content.ljust(4 * 1024))
        self.assertEqual(len(self.reports()), 1)
        self.path.write_text(content.ljust(4 * 1024 + 1))
        self.assert_refused("too-large")

    def test_should_refuse_what_is_not_one_json_object(self):
        for content in (SECRET, "[]", "", '{"state": "ok", "state": "ok"}', "[" * 4000):
            with self.subTest(content=content[:20]):
                self.path.write_text(content)
                self.assert_refused("bad-json")

    def test_should_refuse_each_broken_rule_without_its_value(self):
        no_text = "summary: holds a control character or a direction mark"
        no_time = "reported: must be a UTC time like 2026-12-24T12:29:00Z"
        no_state = "state: must be one of: ok, warn, fail, running"
        for changes, error in (({"state": SECRET}, no_state), ({"state": ["ok"]}, no_state),
                               ({"summary": f"{SECRET}\u202e"}, no_text), ({"summary": "a\nb"}, no_text),
                               ({"summary": "\ud800"}, no_text), ({"summary": 1}, "summary: must be a text"),
                               ({"summary": "x" * 201}, "summary: must be 0 to 200 characters"),
                               ({"reported": SECRET}, no_time), ({"reported": None}, no_time),
                               ({"format": 2}, "format: must be the number 1"),
                               ({"format": True}, "format: must be the number 1")):
            with self.subTest(changes=changes):
                self.put(**changes)
                self.assert_refused("invalid", error)

    def test_should_name_the_keys_that_are_missing(self):
        self.path.write_text("{}")
        self.assert_refused("invalid", "format: is missing", "state: is missing", "reported: is missing")


class ReportBounds(ReportsTestCase):
    def tools(self, number):
        for position in range(number):
            self.describe(f"t{position:02}")

    def contexts(self, session_file, sessions=200):
        """The unit with many sessions, without a folder for each."""
        workspace = safe_read.open_folder(str(self.state.workspace))
        self.addCleanup(os.close, workspace)
        starts = tuple({"start": f"{'s' * 90}{number:03}.20261224T120000Z.00000000", "connected": True, "agent": "-"}
                       for number in range(sessions))
        return units.Context(workspace=workspace, now=NOW, switches={"inbox": True}, described={}, sessions=starts,
                             session_file=session_file)

    def assert_fits(self, data, notices):
        most_bytes = {unit.id: unit.most_bytes for unit in units.UNITS}["addons"]
        self.assertLessEqual(len(output.to_json(data)), most_bytes)
        self.assertLessEqual(len(output.to_json(notices)), units.MOST_NOTICES_BYTES)

    def test_should_read_at_most_300_files_and_say_too_many(self):
        self.describe("a-tool")
        reads = []

        def session_file(start, name, most_bytes):
            reads.append((start, name))
            return json.dumps({**REPORT, "summary": ""}).encode()
        data, notices = addons.read_unit(self.contexts(session_file))
        self.assertEqual((len(reads), [len(entry["status"]) for entry in data[1:]]), (300, [200, 100]))
        self.assertEqual([entry["reports_left_out"] for entry in data], [False, False, True])
        self.assertEqual(notices, [{"source": "session", "start": "", "file": "status", "problem": "too-many",
                                    "errors": []}])

    def test_should_look_for_at_most_1000_files_and_say_too_many(self):
        lookups = []

        def session_file(*asked):
            lookups.append(asked)
        self.tools(4)
        data, notices = addons.read_unit(self.contexts(session_file))
        self.assertEqual((notices, len(lookups), any(entry["reports_left_out"] for entry in data)), ([], 1000, False))
        self.tools(5)
        self.describe("z", "title=a\n")
        lookups.clear()
        data, notices = addons.read_unit(self.contexts(session_file))
        self.assertEqual([entry["id"] for entry in data if entry["reports_left_out"]], ["tool"])
        self.assertEqual((len(lookups), [(notice["file"], notice["problem"]) for notice in notices]),
                         (1000, [("status", "too-many")]))

    def test_should_leave_out_reports_over_the_byte_bound_and_say_too_many(self):
        wide = json.dumps({**REPORT, "summary": "\U0001f600" * 200}, ensure_ascii=False).encode()
        data, notices = addons.read_unit(self.contexts(lambda *_: wide))
        self.assertLessEqual(len(output.to_json(data[1]["status"])), addons.MOST_REPORTS_BYTES + 1024)
        self.assertEqual([(notice["file"], notice["problem"]) for notice in notices], [("status", "too-many")])
        self.assertTrue(data[1]["reports_left_out"])

    def test_should_give_null_to_a_tool_whose_lookups_are_cut_and_name_the_sessions_of_the_others(self):
        self.tools(2)
        with mock.patch.object(addons, "MOST_STATUS_LOOKUPS", 5):
            data, _ = addons.read_unit(self.contexts(lambda *_: None, sessions=2))
        self.assertEqual([entry["not_reported"] and len(entry["not_reported"]) for entry in data[1:]], [2, 2, None])

    def test_should_give_null_to_a_tool_with_reports_over_their_byte_bound(self):
        wide = json.dumps({**REPORT, "summary": "\U0001f600" * 200}, ensure_ascii=False).encode()

        def session_file(start, *_):
            return None if start.startswith("s" * 90 + "000") else wide
        data, _ = addons.read_unit(self.contexts(session_file))
        self.assertEqual((data[1]["reports_left_out"], data[1]["not_reported"]), (True, None))

    def test_should_give_null_when_the_names_do_not_fit_into_their_byte_bound(self):
        self.tools(3)
        context = self.contexts(lambda *_: None, sessions=2)
        both = len(output.to_json([session["start"] for session in context.sessions]))
        with mock.patch.object(addons, "MOST_NOT_REPORTED_BYTES", 2 * both):
            data, _ = addons.read_unit(context)
        self.assertEqual([entry["not_reported"] and len(entry["not_reported"]) for entry in data[1:]],
                         [2, 2, None, None])
        self.assertEqual([entry["reports_left_out"] for entry in data[1:]], [False] * 4)

    def test_should_stay_inside_the_bounds_with_the_largest_descriptions_reports_and_names(self):
        lines = [f"{key}={chr(0x1f600) * 400}" for key in ("title", "what", "configured")]
        for position in range(50):
            self.describe(f"t{position:02}", "\n".join(["status=session", "switch=yes", *lines]))
        wide = json.dumps({**REPORT, "summary": "\U0001f600" * 200}, ensure_ascii=False).encode()

        def session_file(start, name, _):
            return wide if name == "t00.json" else None
        data, notices = addons.read_unit(self.contexts(session_file, sessions=100))
        self.assertGreater(len(output.to_json(data)), addons.MOST_ADDONS_BYTES)
        self.assert_fits(data, notices)

    def test_should_not_blame_the_descriptions_for_too_many_notices_about_reports(self):
        data, notices = addons.read_unit(self.contexts(lambda *_: b"{"))
        self.assertEqual((len(notices), {notice["file"] for notice in notices}), (51, {"status/tool.json", "status"}))
        self.assertEqual((notices[-1]["problem"], data[1]["reports_left_out"]), ("too-many", False))

    def test_should_say_too_many_reports_once_among_the_ten_notices_of_the_page(self):
        self.tools(10)
        for name in ("a.conf", "b.conf"):
            self.describe(name[0], "x\n")
        for number in range(2, 40):
            session = self.state.start_session(number=number)
            for position in range(10):
                (session.status / f"t{position:02}.json").write_text("{")
        entries, notices = self.read()
        self.assertEqual((len(notices), notices[-1]["file"], notices[-1]["problem"]), (10, "status", "too-many"))
        self.assertEqual([notice["file"] for notice in notices if notice["problem"] == "too-many"], ["status"])
        self.assertTrue(entries[-1]["reports_left_out"])

    def test_should_stay_inside_the_bounds_with_the_largest_descriptions_and_reports(self):
        lines = [f"{key}={chr(0x1f600) * 400}" for key in ("title", "what", "configured")]
        for position in range(50):
            self.describe(f"t{position:02}", "\n".join(["status=session", "switch=yes", *lines]))
        wide = json.dumps({**REPORT, "summary": "\U0001f600" * 200}, ensure_ascii=False).encode()
        self.assert_fits(*addons.read_unit(self.contexts(lambda *_: wide)))

    def test_should_stay_inside_the_bounds_when_every_file_is_refused(self):
        self.tools(9)
        for number in range(40):
            self.describe(f"{number:a<40}", "\n".join(f"{key:k<40}=\x01" for key in range(10)))
        data, notices = addons.read_unit(self.contexts(lambda *_: b'{"summary": 1}'))
        self.assert_fits(data, notices)
        self.assertEqual([notice["source"] for notice in notices], ["workspace"] * 40 + ["session"] * 11)
        self.assertEqual((notices[-1]["file"], notices[-1]["problem"]), ("status", "too-many"))


if __name__ == "__main__":
    unittest.main()
