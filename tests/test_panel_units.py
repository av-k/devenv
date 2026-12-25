#!/usr/bin/env python3
"""Run with python3 tests/test_panel_units.py. The registry of the panel's units, the rules by which they are read, and
the proof that a new unit needs no change of the core. The clocks are set by hand: no test sleeps."""

import datetime
import io
import json
import os
from pathlib import Path
import sys
import tempfile
import threading
import unittest
from unittest import mock
import urllib.request

REPOSITORY = Path(__file__).resolve().parent.parent
sys.dont_write_bytecode = True
sys.path.insert(0, str(REPOSITORY / "panel"))

from devenv_panel import server, state, units  # noqa: E402
from devenv_panel.units import UNITS, Unit, UnitReader, check_registry  # noqa: E402
from panel_demo_state import CHOICE_CARD, FakeState, write_page_files  # noqa: E402

NOW = datetime.datetime(2026, 12, 24, 12, 30, tzinfo=datetime.timezone.utc)
READ_AT = "2026-12-24T12:30:00Z"
SECRET = "SECRET-OF-THE-WORKSPACE"
# For what must come at once: a test that waits for another thread fails after it and does not hang.
WAIT_SECONDS = 3
# Longer than any test: a held read must not end by itself.
HELD_SECONDS = 60
SWITCHES = {"inbox": True}
SESSIONS = [{"start": "a", "name": "claude"}]


# In the frame that the page wants, as in CONTRIBUTING.md.
REPORTS_SCRIPT = """\
/* global devenvPanel */
'use strict';

(() => {
  const STRINGS = {
    en: { tab: 'Reports', none: 'No report yet.' },
    ru: { tab: 'Отчёты', none: 'Отчётов пока нет.' }
  };

  function render(root, entry, panel) {
    panel.ui.setText(root, entry.data ? entry.data.text : panel.t('none'));
  }

  devenvPanel.registerTab({ id: 'reports', strings: STRINGS, count: () => null, render });
})();
"""
REPORTS_STYLE = '[data-unit="reports"] p { margin: 0; }\n'


def in_time(call, *arguments):
    """The result of `call`, or its error; an AssertionError when it does not end. The thread is then left behind."""
    results, errors = [], []

    def run():
        try:
            results.append(call(*arguments))
        except BaseException as error:
            errors.append(error)
    thread = threading.Thread(target=run, daemon=True)
    thread.start()
    thread.join(WAIT_SECONDS)
    if thread.is_alive():
        raise AssertionError(f"{call.__qualname__} did not end in {WAIT_SECONDS} seconds: it waits for a read")
    if errors:
        raise errors[0]
    return results[0]


def unit(unit_id="reports", read=lambda context: ("data", []), **changes):
    settings = {"script": f"{unit_id}.js", "read": read, "most_bytes": 1024, **changes}
    return Unit(id=unit_id, **settings)


def workspace_notice(file, problem):
    return {"source": "workspace", "start": "", "file": file, "problem": problem, "errors": []}


class RegistryTest(unittest.TestCase):
    def assert_refused(self, reason, *registry):
        with self.assertRaisesRegex(ValueError, reason):
            check_registry(registry)

    def test_should_take_the_units_of_the_panel(self):
        check_registry(UNITS)
        self.assertEqual([one.id for one in UNITS], ["activity", "conveyor", "addons", "help"])

    def test_should_refuse_an_id_that_breaks_the_rule(self):
        for unit_id in ("", "Reports", "1a", "a_b", "a/b", "a\n", "a" * 32):
            with self.subTest(unit_id=unit_id):
                self.assert_refused("cannot have the id", unit(unit_id, script="a.js"))

    def test_should_refuse_the_id_of_the_tab_of_the_core(self):
        self.assert_refused("cannot have the id 'inbox'", unit("inbox"))

    def test_should_refuse_a_file_name_that_breaks_the_rule(self):
        for name in ("", "a", "../a.js", "a/b.js", "A.js", "a.b.js", "a.js\n", "a.css", 'a".js'):
            with self.subTest(script=name):
                self.assert_refused("cannot have the script", unit(script=name))
        for name in ("", "../a.css", "a.js"):
            with self.subTest(style=name):
                self.assert_refused("cannot have the style", unit(style=name))

    def test_should_refuse_two_units_with_one_id_or_one_file(self):
        self.assert_refused("two units have the id 'a'", unit("a"), unit("a", script="b.js"))
        self.assert_refused("two units have the script 'a.js'", unit("a"), unit("b", script="a.js"))
        self.assert_refused("two units have the style 'a.css'", unit("a", style="a.css"), unit("b", style="a.css"))

    def test_should_refuse_units_that_may_take_too_much_together(self):
        half = units.MOST_UNITS_BYTES // 2
        check_registry((unit("a", most_bytes=half), unit("b", most_bytes=half)))
        self.assert_refused("more than", unit("a", most_bytes=half), unit("b", most_bytes=half + 1))

    def test_should_refuse_a_reader_without_a_size_and_a_size_without_a_reader(self):
        self.assert_refused("most_bytes", unit(most_bytes=0))
        self.assert_refused("most_bytes", unit(read=None))

    def test_should_refuse_a_unit_that_is_always_due(self):
        for seconds in (0, -1, float("nan"), float("inf"), True, "2", None):
            with self.subTest(seconds=seconds):
                self.assert_refused("refresh_seconds", unit(refresh_seconds=seconds))

    def test_should_refuse_a_size_that_is_not_a_whole_number(self):
        for size in (float("nan"), 1024.0, True, "1024", None):
            with self.subTest(size=size):
                self.assert_refused("most_bytes", unit(most_bytes=size))


class ReaderTestCase(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.workspace = Path(folder.name) / "shop"
        self.workspace.mkdir()
        self.seconds = 1000.0
        self.log = io.StringIO()
        log = mock.patch.object(sys, "stderr", self.log)
        log.start()
        self.addCleanup(log.stop)

    def reader(self, *registry):
        return UnitReader(registry, str(self.workspace), now=lambda: NOW, clock=lambda: self.seconds)

    def read(self, reader, switches=SWITCHES):
        return in_time(reader.read, switches, SESSIONS)

    def counting(self, unit_id="reports", **changes):
        """(a unit whose data is the number of its reads, the contexts of its reads)."""
        contexts = []

        def read(context):
            contexts.append(context)
            return len(contexts), []
        return unit(unit_id, read, **changes), contexts


class ReadTest(ReaderTestCase):
    def test_should_give_the_data_and_the_notices_of_a_unit(self):
        found = workspace_notice("a.txt", "too-large")
        entries, notices = self.read(self.reader(unit(read=lambda context: ({"a": 1}, [found]))))
        self.assertEqual(entries, {"reports": {"data": {"a": 1}, "read_at": READ_AT, "problem": None}})
        self.assertEqual(notices, [found])

    def test_should_give_no_entry_for_a_unit_without_a_reader(self):
        self.assertEqual(self.read(self.reader(unit(read=None, most_bytes=0))), ({}, []))

    def test_should_give_a_reader_the_open_workspace_the_time_the_switches_and_the_sessions(self):
        (self.workspace / "marker").touch()
        seen = []

        def read(context):
            seen.append((os.listdir(context.workspace), context.now, context.switches, context.sessions))
            return None, []
        self.read(self.reader(unit(read=read)))
        self.assertEqual(seen, [(["marker"], NOW, SWITCHES, tuple(SESSIONS))])

    def test_should_give_a_reader_copies(self):
        def read(context):
            context.switches.clear()
            context.described.clear()
            context.sessions[0].clear()
            return None, []
        described = {"tool": "a"}
        in_time(self.reader(unit(read=read)).read, SWITCHES, SESSIONS, described)
        self.assertEqual((SWITCHES, SESSIONS, described),
                         ({"inbox": True}, [{"start": "a", "name": "claude"}], {"tool": "a"}))

    def test_should_open_the_workspace_once_for_the_units_that_are_due_and_not_at_all_for_none(self):
        opened = []

        def open_folder(path):
            opened.append(path)
            return os.open(path, os.O_RDONLY)
        reader = self.reader(unit("a"), unit("b"))
        with mock.patch.object(units.safe_read, "open_folder", open_folder):
            self.read(reader)
            self.read(reader)
        self.assertEqual(opened, [str(self.workspace)])

    def test_should_close_the_workspace(self):
        descriptors = []
        self.read(self.reader(unit(read=lambda context: (descriptors.append(context.workspace), []))))
        with self.assertRaises(OSError):
            os.fstat(descriptors[0])


class DueTest(ReaderTestCase):
    def test_should_read_a_unit_again_only_after_its_refresh_time(self):
        slowly_changing, _ = self.counting(refresh_seconds=5)
        reader = self.reader(slowly_changing)
        data = []
        for moment in (0, 4.9, 5, 9.9, 10):
            self.seconds = 1000 + moment
            data.append(self.read(reader)[0]["reports"]["data"])
        self.assertEqual(data, [1, 1, 2, 2, 3])

    def test_should_read_every_unit_after_a_write_of_the_owner(self):
        (first, _), (second, _) = self.counting("a"), self.counting("b")
        reader = self.reader(first, second)
        self.read(reader)
        reader.make_due()
        self.assertEqual([entry["data"] for entry in self.read(reader)[0].values()], [2, 2])

    def test_should_read_again_when_the_write_came_during_the_read(self):
        reads = []

        def read(context):
            reads.append(context)
            if len(reads) == 1:
                reader.make_due()
            return len(reads), []
        reader = self.reader(unit(read=read))
        self.assertEqual([self.read(reader)[0]["reports"]["data"] for _ in range(3)], [1, 2, 2])

    def test_should_read_again_when_the_last_read_had_the_switches_of_before_the_write(self):
        counted, contexts = self.counting()
        reader = self.reader(counted)
        reader.make_due()
        self.read(reader, {"inbox": True})
        self.read(reader, {"inbox": False})
        self.assertEqual([context.switches for context in contexts], [{"inbox": True}, {"inbox": False}])

    def test_should_read_again_when_only_a_digest_is_another(self):
        counted, contexts = self.counting()
        reader = self.reader(counted)
        for described in ({"tool": "a"}, {"tool": "a"}, {"tool": "b"}):
            in_time(reader.read, SWITCHES, SESSIONS, described)
        self.assertEqual([context.described for context in contexts], [{"tool": "a"}, {"tool": "b"}])

    def test_should_keep_the_notices_until_the_next_read(self):
        found = workspace_notice("a.txt", "too-large")
        reader = self.reader(unit(read=lambda context: (1, [found])))
        self.assertEqual([self.read(reader)[1] for _ in range(2)], [[found], [found]])


class FailureTest(ReaderTestCase):
    def failing(self, unit_id="reports", **changes):
        def read(context):
            raise RuntimeError(SECRET)
        return unit(unit_id, read, **changes)

    def test_should_go_on_with_the_other_units_when_one_fails(self):
        entries, notices = self.read(self.reader(self.failing("a", folder="docs"), unit("b")))
        self.assertEqual(entries["a"], {"data": None, "read_at": READ_AT, "problem": "failed"})
        self.assertEqual(entries["b"]["data"], "data")
        self.assertEqual(notices, [workspace_notice("docs", "unreadable")])

    def test_should_say_a_failure_once_on_stderr_and_without_its_text(self):
        reader = self.reader(self.failing(folder="docs"))
        for _ in range(3):
            reader.make_due()
            self.read(reader)
        self.assertRegex(self.log.getvalue(),
                         r"\Adevenv panel: the unit reports cannot be read: RuntimeError in .*\n\Z")
        self.assertNotIn(SECRET, self.log.getvalue())

    def test_should_take_what_is_no_json_or_no_pair_for_a_failure(self):
        for value in (({1, 2}, []), (float("nan"), []), ("data", [{1, 2}]), None):
            with self.subTest(value=value):
                entries, _ = self.read(self.reader(unit(read=lambda context: value)))
                self.assertEqual(entries["reports"]["problem"], "failed")

    def test_should_take_notices_that_are_not_a_list_of_notices_for_a_failure(self):
        good = workspace_notice("a.txt", "too-large")
        without_errors = {key: value for key, value in good.items() if key != "errors"}
        for notices in (None, "ab", {}, (good,), [None], [{}], [good, without_errors], [{**good, "more": ""}],
                        [{**good, "file": None}], [{**good, "errors": None}], [{**good, "errors": [1]}]):
            with self.subTest(notices=notices):
                read = self.read(self.reader(unit(read=lambda context: ("data", notices), folder="docs")))
                self.assertEqual(read, ({"reports": {"data": None, "read_at": READ_AT, "problem": "failed"}},
                                        [workspace_notice("docs", "unreadable")]))
                self.assertEqual(self.log.getvalue().count("\n"), 1)
                self.log.truncate(0)

    def test_should_read_a_unit_again_after_a_failure(self):
        answers = [RuntimeError(), "data"]

        def read(context):
            answer = answers.pop(0)
            if isinstance(answer, Exception):
                raise answer
            return answer, []
        reader = self.reader(unit(read=read))
        self.read(reader)
        self.seconds += 2
        self.assertEqual(self.read(reader), ({"reports": {"data": "data", "read_at": READ_AT, "problem": None}}, []))

    def test_should_give_a_unit_back_when_the_program_is_stopped_in_its_read(self):
        answers = [KeyboardInterrupt(), None]

        def read(context):
            answer = answers.pop(0)
            if answer:
                raise answer
            return "data", []
        reader = self.reader(unit(read=read))
        with self.assertRaises(KeyboardInterrupt):
            self.read(reader)
        self.seconds += 2
        self.assertEqual(self.read(reader)[0]["reports"]["data"], "data")

    def test_should_say_once_that_the_workspace_cannot_be_opened(self):
        self.workspace.rmdir()
        entries, notices = self.read(self.reader(unit("a"), unit("b")))
        self.assertEqual([entry["problem"] for entry in entries.values()], ["failed", "failed"])
        self.assertEqual(notices, [workspace_notice(".", "unreadable")])


class SizeTest(ReaderTestCase):
    def test_should_leave_out_data_over_the_bound_and_keep_data_that_fits_to_the_byte(self):
        most = len(json.dumps("\u00e9" * 100))
        for length, problem in ((100, None), (101, "too-big")):
            with self.subTest(length=length):
                data = "\u00e9" * length
                reader = self.reader(unit(read=lambda context: (data, []), most_bytes=most, folder="docs"))
                entries, notices = self.read(reader)
                kept, said = (None, [workspace_notice("docs", "cut")]) if problem else (data, [])
                self.assertEqual(entries["reports"], {"data": kept, "read_at": READ_AT, "problem": problem})
                self.assertEqual(notices, said)

    def test_should_take_notices_over_the_bound_for_a_failure(self):
        room = units.MOST_NOTICES_BYTES - len(json.dumps([workspace_notice("", "too-large")]))
        for length, problem in ((room, None), (room + 1, "failed")):
            with self.subTest(length=length):
                found = workspace_notice("x" * length, "too-large")
                entries, _ = self.read(self.reader(unit(read=lambda context: ("data", [found]))))
                self.assertEqual(entries["reports"]["problem"], problem)

    def test_should_take_the_largest_notices_that_the_add_ons_can_give(self):
        folder = self.workspace / ".agents" / "addons"
        folder.mkdir(parents=True)
        for number in range(units.addons.MOST_FILES):
            lines = [f"{key:k<40}=\x01" for key in range(units.addons.MOST_MESSAGES)]
            (folder / f"{number:a<40}.conf").write_text("\n".join(lines))
        entries, notices = self.read(self.reader({one.id: one for one in UNITS}["addons"]))
        self.assertEqual((entries["addons"]["problem"], len(notices), len(notices[0]["errors"])), (None, 10, 10))

    def test_should_cut_the_notices_of_all_units_and_name_the_one_that_has_more(self):
        def read(context):
            return None, [workspace_notice(f"{number}.txt", "too-large") for number in range(10)]
        notices = self.read(self.reader(unit("a", lambda context: (None, [workspace_notice("a", "cut")])),
                                        unit("b", read, folder="docs")))[1]
        self.assertEqual((len(notices), notices[0]["file"], notices[-1]),
                         (10, "a", workspace_notice("docs", "too-many")))


    def test_should_keep_a_marker_of_each_kind_that_is_cut(self):
        def of_sessions(file, problem="invalid", start="a"):
            return {**workspace_notice(file, problem), "source": "session", "start": start}
        status = [of_sessions(f"status/{number}.json") for number in range(20)]
        too_many = of_sessions("status", "too-many", start="")
        for notices, last in ((status, [too_many]), ([*status, too_many], [too_many]),
                              ([workspace_notice(f"{number}.conf", "invalid") for number in range(12)] + status,
                               [workspace_notice("docs", "too-many"), too_many])):
            with self.subTest(last=last):
                shown = self.read(self.reader(unit(read=lambda context: (None, notices), folder="docs")))[1]
                self.assertEqual(shown, [*notices[:10 - len(last)], *last])


class AtTheSameTimeTest(ReaderTestCase):
    """One thread is inside a read, held by an event, while this one asks too."""

    def setUp(self):
        super().setUp()
        self.is_inside, self.may_end = threading.Event(), threading.Event()
        self.reads = []
        self.is_held = True

    def held(self, unit_id="reports", **changes):
        """A unit whose read waits while `is_held` is set. Its data is the number of the read."""
        def read(context):
            self.reads.append(context)
            number = len(self.reads)
            if self.is_held:
                self.is_inside.set()
                self.may_end.wait(HELD_SECONDS)
            return number, []
        return unit(unit_id, read, **changes)

    def start_read(self, reader):
        """Another request; returns when it is inside the held read."""
        thread = threading.Thread(target=reader.read, args=(SWITCHES, SESSIONS), daemon=True)
        thread.start()
        self.addCleanup(thread.join, WAIT_SECONDS)
        self.addCleanup(self.may_end.set)
        self.assertTrue(self.is_inside.wait(WAIT_SECONDS), "the read of the unit did not start")
        return thread

    def end_read(self, thread):
        self.may_end.set()
        thread.join(WAIT_SECONDS)
        self.assertFalse(thread.is_alive(), "the request with the read did not end")

    def test_should_say_that_there_is_no_value_yet_during_the_first_read(self):
        reader = self.reader(self.held())
        self.start_read(reader)
        self.assertEqual(self.read(reader)[0]["reports"], {"data": None, "read_at": None, "problem": "not-read"})

    def test_should_give_the_last_value_at_once_and_mark_it_after_thirty_seconds(self):
        reader = self.reader(self.held(refresh_seconds=60))
        self.is_held = False
        self.read(reader)
        self.is_held = True
        self.seconds += 60
        thread = self.start_read(reader)
        problems = []
        for later in (0, 30, 0.1):
            self.seconds += later
            entry = self.read(reader)[0]["reports"]
            self.assertEqual((entry["data"], entry["read_at"]), (1, READ_AT))
            problems.append(entry["problem"])
        self.assertEqual(problems, [None, None, "slow"])
        self.end_read(thread)
        self.assertEqual(self.read(reader)[0]["reports"], {"data": 2, "read_at": READ_AT, "problem": None})

    def test_should_never_read_a_unit_twice_at_once(self):
        reader = self.reader(self.held())
        thread = self.start_read(reader)
        for _ in range(3):
            self.seconds += 100
            in_time(reader.make_due)
            self.read(reader, {"inbox": False})
        self.assertEqual(len(self.reads), 1)
        self.is_held = False
        self.end_read(thread)
        self.read(reader)
        self.assertEqual(len(self.reads), 2)

    def test_should_read_the_other_units_while_one_is_slow(self):
        after, _ = self.counting("after")
        reader = self.reader(self.held("held"), after)
        self.start_read(reader)
        self.seconds += 31
        entries, _ = self.read(reader)
        self.assertEqual((entries["held"]["problem"], entries["after"]["data"]), ("slow", 1))


class PanelTestCase(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.root = Path(folder.name)
        self.state = FakeState(folder.name)
        self.addCleanup(self.state.close)
        self.session = self.state.start_session()

    def new_panel(self, registry):
        return state.Panel(str(self.state.folder), str(self.state.workspace), units=registry, now=lambda: NOW)


class PanelTest(PanelTestCase):
    def test_should_read_the_units_again_after_each_kind_of_write(self):
        reads = []
        # Never due by time in this test.
        panel = self.new_panel((unit(read=lambda context: (reads.append(1), []), refresh_seconds=10**9),))
        card = self.session.submit(**CHOICE_CARD)
        digest = panel.read_state()["cards"][0]["sha256"]
        named = {"start": self.session.start, "card": card}
        for number, write in enumerate((
            lambda: panel.set_later({**named, "later": True}),
            lambda: panel.answer({**named, "card_sha256": digest, "choice": 1}),
            lambda: panel.set_switch({"id": "inbox", "on": True}),
        ), start=2):
            write()
            panel.read_state()
            panel.read_state()
            self.assertEqual(len(reads), number)

    def test_should_show_the_new_value_of_a_switch_at_once_on_the_units_of_the_panel(self):
        panel = self.new_panel(UNITS)
        shown = [panel.read_state()["units"]["addons"]["data"][0]["switch"]["on"]]
        panel.set_switch({"id": "inbox", "on": False})
        shown.append(panel.read_state()["units"]["addons"]["data"][0]["switch"]["on"])
        self.assertEqual(shown, [True, False])

    def test_should_give_no_entry_for_the_activity_tab(self):
        # The page draws it from the sessions and cards that the state has: a reader could only send them again.
        entries = self.new_panel(UNITS).read_state()["units"]
        self.assertEqual(list(entries), ["conveyor", "addons"])

    def test_should_give_the_core_without_the_units(self):
        panel = self.new_panel((unit(read=lambda context: (1, [workspace_notice("a", "cut")])),))
        core = panel.read_core()
        whole = panel.with_units(core)
        self.assertEqual((core["notices"], "units" in core), ([], False))
        the_same = core.keys() - {"notices", "described"}
        self.assertEqual({key: whole[key] for key in the_same}, {key: core[key] for key in the_same})
        self.assertEqual(whole.keys() - core.keys() | core.keys() - whole.keys(), {"units", "described"})
        self.assertEqual((whole["notices"], whole["units"]["reports"]["data"]), ([workspace_notice("a", "cut")], 1))

    def test_should_stay_under_the_size_bound_of_the_state_with_a_huge_notice(self):
        huge = workspace_notice("x" * state.MAX_STATE_BYTES, "cut")
        panel = self.new_panel((unit(read=lambda context: (1, [huge])),))
        with mock.patch.object(sys, "stderr", io.StringIO()):
            encoded = state.encode_state(panel.read_state())
        self.assertLessEqual(len(encoded), state.MAX_STATE_BYTES)
        self.assertEqual(json.loads(encoded)["units"]["reports"]["problem"], "failed")


class NewUnitTest(PanelTestCase):
    """The proof: a unit that only this test knows, plugged in through the registry alone."""

    def setUp(self):
        super().setUp()
        (self.state.workspace / "reports.txt").write_text("three reports")
        fourth = Unit(id="reports", script="reports.js", style="reports.css", read=self.read_reports, most_bytes=1024)
        self.registry = (*UNITS, fourth)
        page = write_page_files(self.root / "static", self.registry)
        (page / "units" / "reports.js").write_text(REPORTS_SCRIPT, encoding="utf-8")
        (page / "units" / "reports.css").write_text(REPORTS_STYLE)
        self.server = server.PanelServer(self.new_panel(self.registry), "token", 0, registry=self.registry,
                                         static_folder=page)
        self.addCleanup(self.server.server_close)
        thread = threading.Thread(target=self.server.serve_forever, kwargs={"poll_interval": 0.01}, daemon=True)
        thread.start()
        self.addCleanup(thread.join, WAIT_SECONDS)
        self.addCleanup(self.server.shutdown)

    @staticmethod
    def read_reports(context):
        text = units.safe_read.read_file(context.workspace, "reports.txt", 100).decode()
        return {"text": text, "sessions": len(context.sessions)}, []

    def get(self, path):
        request = urllib.request.Request(f"http://{self.server.host}{path}", headers={"X-Devenv-Panel-Token": "token"})
        with urllib.request.urlopen(request, timeout=WAIT_SECONDS) as response:
            return response.headers["Content-Type"], response.read().decode()

    def test_should_show_a_new_unit_in_the_state(self):
        entries = json.loads(self.get("/api/state")[1])["units"]
        self.assertEqual(list(entries), ["conveyor", "addons", "reports"])
        self.assertEqual(entries["reports"],
                         {"data": {"text": "three reports", "sessions": 1}, "read_at": READ_AT, "problem": None})
        self.assertEqual([entries["conveyor"]["problem"], entries["addons"]["data"][0]["id"]], [None, "inbox"])

    def test_should_name_the_files_of_a_new_unit_last_in_the_page(self):
        lines = self.get("/")[1].split("\n")
        self.assertEqual([line for line in lines if "/units/" in line][4::5],
                         ['<link rel="stylesheet" href="/static/units/reports.css">',
                          '<script src="/static/units/reports.js" defer></script>'])

    def test_should_serve_the_files_of_a_new_unit(self):
        self.assertEqual(self.get("/static/units/reports.js"),
                         ("text/javascript; charset=utf-8", REPORTS_SCRIPT))
        self.assertEqual(self.get("/static/units/reports.css"),
                         ("text/css; charset=utf-8", REPORTS_STYLE))


if __name__ == "__main__":
    unittest.main()
