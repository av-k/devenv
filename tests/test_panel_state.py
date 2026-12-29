#!/usr/bin/env python3
"""Run with python3 tests/test_panel_state.py. What the panel reads from the state folder and writes into it. The
folders are those that the launcher makes; the cards are written by hand, because a session can write anything."""

import contextlib
import dataclasses
import datetime
import fcntl
import hashlib
import io
import json
import os
from pathlib import Path
import shlex
import shutil
import signal
import stat
import sys
import tempfile
import unittest
from unittest import mock

REPOSITORY = Path(__file__).resolve().parent.parent
sys.dont_write_bytecode = True
sys.path.insert(0, str(REPOSITORY / "panel"))

from devenv_panel import board, cards, host_runs, output, safe_read, state  # noqa: E402
from devenv_panel.units import MOST_UNITS_BYTES, UNITS, Unit  # noqa: E402
from panel_demo_state import FakeState  # noqa: E402

EXAMPLES = REPOSITORY / "tests" / "fixtures" / "panel"
CARD_ID = "q-20261224T120512Z-3fa9c1d2"
NOW = datetime.datetime(2026, 12, 24, 12, 30, tzinfo=datetime.timezone.utc)
SECRET = "SECRET-OF-THE-HOST"
HANG_SECONDS = 20
BOARD = {"read_at": "2026-12-24T12:30:00Z", "tickets_total": 0, "tickets_without_state": 0, "left_out": 0,
         "stations": []}


def example(name):
    return json.loads((EXAMPLES / f"{name}.json").read_bytes())


def card_id(number):
    return f"q-20261224T120512Z-{number:08x}"


def conveyor(read=lambda context: (BOARD, []), most_bytes=512 * 1024):
    return Unit(id="conveyor", script="conveyor.js", read=read, most_bytes=most_bytes, folder="docs")


def addons(data, most_bytes=320 * 1024):
    return Unit(id="addons", script="addons.js", read=lambda context: (data, []), most_bytes=most_bytes,
                folder=".agents/addons")


@contextlib.contextmanager
def must_end():
    def stop(*_):
        raise AssertionError("the call hangs")
    previous = signal.signal(signal.SIGALRM, stop)
    signal.alarm(HANG_SECONDS)
    try:
        yield
    finally:
        signal.alarm(0)
        signal.signal(signal.SIGALRM, previous)


class StateTestCase(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.state = FakeState(folder.name)
        self.addCleanup(self.state.close)
        self.session = self.state.start_session()
        self.panel = self.new_panel()

    def new_panel(self, **changes):
        settings = {"units": (conveyor(), addons([])), "now": lambda: NOW, **changes}
        return state.Panel(str(self.state.folder), str(self.state.workspace), **settings)

    def read(self):
        with must_end():
            return self.panel.read_state()

    def put_card(self, name="card-choice", number=1, session=None, **changes):
        """Returns the id."""
        card = {**example(name), "id": card_id(number), **changes}
        path = (session or self.session).cards / f"{card_id(number)}.json"
        path.write_bytes(json.dumps(card).encode())
        return card["id"]

    def answer(self, card, session=None, **changes):
        session = session or self.session
        digest = cards.card_digest((session.cards / f"{card}.json").read_bytes())
        content = {"choice": 1} if not changes.keys() & {"choice", "text", "seen"} else {}
        self.panel.answer({"start": session.start, "card": card, "card_sha256": digest, **content, **changes})

    def assert_refused(self, code, function, *arguments, **named):
        with self.assertRaises(state.RequestRefused) as caught:
            function(*arguments, **named)
        self.assertEqual(caught.exception.code, code)

    def assert_one_notice(self, file, problem):
        """And that the bad file gave no card."""
        read = self.read()
        self.assertEqual([(notice["start"], notice["file"], notice["problem"]) for notice in read["notices"]],
                         [(self.session.start, file, problem)])
        self.assertEqual(read["cards"], [])
        self.assertNotIn(SECRET, json.dumps(read))


class RefusedFilesTest(StateTestCase):
    def setUp(self):
        super().setUp()
        self.path = self.session.cards / f"{CARD_ID}.json"
        self.shown = f"cards/{CARD_ID}.json"
        self.outside = self.state.root / "outside"

    def test_should_refuse_a_card_that_is_a_symbolic_link(self):
        self.outside.write_text(SECRET)
        self.path.symlink_to(self.outside)
        self.assert_one_notice(self.shown, "symbolic-link")

    def test_should_refuse_a_card_that_is_a_fifo_without_waiting(self):
        os.mkfifo(self.path)
        self.assert_one_notice(self.shown, "not-a-regular-file")

    def test_should_refuse_a_card_with_a_second_hard_link(self):
        self.outside.write_bytes((EXAMPLES / "card-choice.json").read_bytes())
        os.link(self.outside, self.path)
        self.assert_one_notice(self.shown, "more-than-one-link")

    def test_should_refuse_a_card_that_is_too_large(self):
        self.path.write_text(SECRET * 10000)
        self.assert_one_notice(self.shown, "too-large")

    def test_should_refuse_a_card_that_is_not_json(self):
        self.path.write_text(SECRET)
        self.assert_one_notice(self.shown, "bad-json")

    def test_should_refuse_a_card_that_is_nested_too_deeply(self):
        self.path.write_text("[" * 30000)
        self.assert_one_notice(self.shown, "bad-json")

    def test_should_refuse_a_card_with_a_number_that_is_not_finite(self):
        card = json.dumps({**example("card-choice"), "id": CARD_ID, "recommended": 1})
        self.path.write_text(card.replace('"recommended": 1', '"recommended": 1e999'))
        self.assert_one_notice(self.shown, "bad-json")

    def test_should_refuse_an_invalid_card(self):
        self.path.write_text(json.dumps({**example("card-choice"), "wake": SECRET}))
        self.assert_one_notice(self.shown, "invalid")

    def test_should_refuse_a_card_whose_id_is_not_its_file_name(self):
        self.path.write_text(json.dumps({**example("card-choice"), "id": card_id(7)}))
        self.assert_one_notice(self.shown, "invalid")

    def test_should_refuse_a_wrong_file_name(self):
        (self.session.cards / "notes.txt").write_text(SECRET)
        self.assert_one_notice("cards/notes.txt", "bad-name")

    def test_should_pass_over_a_name_that_starts_with_a_dot(self):
        (self.session.cards / f".{CARD_ID}.json.tmp").write_text(SECRET)
        self.assertEqual(self.read()["notices"], [])

    def test_should_show_a_long_name_cut_and_without_control_characters(self):
        (self.session.cards / ("\x1b[31m\n" + "x" * 200)).touch()
        self.assert_one_notice("cards/\ufffd[31m\ufffd" + "x" * 114, "bad-name")

    def test_should_show_a_name_that_is_not_utf8(self):
        with open(os.fsencode(self.session.cards) + b"/\xff.json", "w"):
            pass
        self.assert_one_notice("cards/\ufffd.json", "bad-name")

    def test_should_hide_what_cannot_be_shown_and_keep_a_character_it_does_not_know(self):
        # A control character, a direction mark, a private use character, an unassigned code point.
        self.assertEqual(state.shown_name("a\x1b\u202e\ue000\u0378"), "a\ufffd\ufffd\ufffd\u0378")

    def test_should_cut_the_errors_of_one_file(self):
        self.path.write_text(json.dumps({**example("card-choice"), **{f"k{number}": 1 for number in range(500)}}))
        self.assertEqual(len(self.read()["notices"][0]["errors"]), output.MAX_NOTICE_ERRORS + 1)


class RefusedFoldersTest(StateTestCase):
    def replace_by_link(self, folder):
        outside = self.state.root / "outside"
        folder.rename(outside)
        folder.symlink_to(outside)

    def test_should_refuse_cards_as_a_link(self):
        self.put_card()
        self.replace_by_link(self.session.cards)
        self.assert_one_notice("cards", "symbolic-link")

    def test_should_refuse_done_as_a_link(self):
        self.replace_by_link(self.session.done)
        self.assert_one_notice("done", "symbolic-link")

    def test_should_refuse_requests_as_a_link(self):
        self.put_card()
        self.replace_by_link(self.session.requests)
        self.assert_one_notice("requests", "symbolic-link")

    def test_should_not_answer_a_card_behind_a_link(self):
        card = self.put_card()
        self.replace_by_link(self.session.cards)
        self.assert_refused("no-such-card", self.answer, card)

    def test_should_show_a_session_that_removed_its_folders(self):
        self.session.cards.rmdir()
        self.session.done.rmdir()
        self.assertEqual(len(self.read()["sessions"]), 1)

    def test_should_name_a_folder_with_a_thousand_names(self):
        for number in range(1000):
            (self.session.cards / f".{number}").touch()
        self.assert_one_notice("cards", "too-many")

    def test_should_read_at_most_a_hundred_cards(self):
        for number in range(120):
            self.put_card("card-note", number)
        read = self.read()
        self.assertEqual((len(read["cards"]), [notice["problem"] for notice in read["notices"]]), (100, ["too-many"]))

    def test_should_keep_the_notices_of_one_session_from_pushing_out_the_others(self):
        other = self.state.start_session("codex")
        for number in range(200):
            (self.session.cards / f"{number}").touch()
        (other.cards / "notes.txt").touch()
        starts = [notice["start"] for notice in self.read()["notices"]]
        self.assertEqual((starts.count(self.session.start), starts.count(other.start)),
                         (state.MAX_NOTICES_PER_SOURCE, 1))

    def test_should_give_at_most_fifty_notices(self):
        for number in range(8):
            session = self.state.start_session("codex", number)
            for name in range(20):
                (session.cards / f"{name}").touch()
        self.assertEqual(len(self.read()["notices"]), state.MAX_NOTICES)

    def test_should_keep_no_descriptor_open(self):
        self.put_card()
        (self.session.cards / "notes.txt").touch()
        before = len(os.listdir("/dev/fd"))
        self.read()
        self.assertEqual(len(os.listdir("/dev/fd")), before)


class SessionsTest(StateTestCase):
    def test_should_show_a_session_with_a_held_lock_as_connected(self):
        self.assertTrue(self.read()["sessions"][0]["connected"])

    def test_should_show_a_session_with_a_free_lock_as_not_connected(self):
        self.put_card()
        self.session.disconnect()
        self.assertFalse(self.read()["sessions"][0]["connected"])

    def test_should_leave_the_lock_free_after_the_test_of_it(self):
        self.session.disconnect()
        self.read()
        self.session.connect()

    def test_should_hide_a_session_that_is_not_connected_and_has_no_card(self):
        self.session.disconnect()
        self.assertEqual(self.read()["sessions"], [])

    def test_should_not_show_a_folder_without_a_session_file(self):
        (self.session.folder / "session").unlink()
        self.put_card()
        self.assertEqual(self.read()["sessions"], [])

    def test_should_read_a_role_with_an_equals_sign(self):
        session = self.state.start_session("codex", role="a=b 'c'")
        roles = {entry["start"]: entry["role"] for entry in self.read()["sessions"]}
        self.assertEqual(roles[session.start], "a=b 'c'")

    def test_should_read_a_session_file_that_is_not_utf8(self):
        with open(self.session.folder / "session", "ab") as stream:
            stream.write(b"extra=\xff\n")
        self.assertEqual(self.read()["sessions"][0]["agent"], "claude")

    def test_should_work_without_any_session(self):
        self.session.disconnect()
        for path in (self.session.cards, self.session.done, self.session.status, self.session.requests,
                     self.session.answers):
            path.rmdir()
        for name in ("session", "alive.lock"):
            (self.session.folder / name).unlink()
        self.session.folder.rmdir()
        self.session.folder.parent.rmdir()
        self.assertEqual(self.read()["sessions"], [])


class CardsTest(StateTestCase):
    def only_card(self):
        entries = self.read()["cards"]
        self.assertEqual(len(entries), 1)
        return entries[0]

    def test_should_show_a_new_card_as_open(self):
        self.put_card()
        self.assertEqual(self.only_card()["state"], "open")

    def test_should_give_the_digest_of_the_card_file(self):
        card = self.put_card()
        digest = cards.card_digest((self.session.cards / f"{card}.json").read_bytes())
        self.assertEqual(self.only_card()["sha256"], digest)

    def test_should_show_an_answered_card_as_sent_with_its_answer(self):
        self.answer(self.put_card())
        entry = self.only_card()
        self.assertEqual((entry["state"], entry["answer"]["choice"]), ("sent", 1))

    def test_should_show_a_card_that_changed_after_its_answer_as_changed(self):
        self.answer(self.put_card())
        self.put_card(title="Another question")
        self.assertEqual(self.only_card()["state"], "changed")

    def test_should_mark_a_host_run_card_as_changed_when_an_answer_is_there(self):
        self.answer(self.put_card())
        self.put_card("card-host-run")
        entry = self.read()["cards"][0]
        self.assertEqual((entry["card"]["kind"], entry["state"]), ("host-run", "changed"))

    def test_should_show_every_card_of_a_lost_session_as_not_connected(self):
        self.answer(self.put_card())
        self.session.disconnect()
        self.assertEqual(self.only_card()["state"], "not-connected")

    def test_should_count_the_seconds_since_the_card_was_made(self):
        self.put_card(created="2026-12-24T12:29:00Z")
        self.assertEqual(self.only_card()["waiting_seconds"], 60)

    def test_should_not_count_below_zero_for_a_card_from_the_future(self):
        self.put_card(created="2030-01-01T00:00:00Z")
        self.assertEqual(self.only_card()["waiting_seconds"], 0)

    def test_should_give_the_agent_that_the_card_names(self):
        self.put_card("card-choice-agent")
        self.assertEqual(self.only_card()["card"]["agent"], "Codex")

    def test_should_give_no_host_command_without_a_template(self):
        self.put_card("card-host-run")
        self.assertIsNone(self.only_card()["host_command"])

    def test_should_build_the_host_command_from_the_template(self):
        self.panel = self.new_panel(host_run="run {workspace}/run.sh {script}")
        self.put_card("card-host-run", script="docs/a/run.sh")
        self.assertEqual(self.only_card()["host_command"], f"run {self.state.workspace}/run.sh docs/a/run.sh")

    def test_should_quote_the_workspace_in_the_host_command(self):
        self.panel = state.Panel(str(self.state.folder), "/tmp/a b;$(x)", host_run="cd {workspace} && {script}",
                                 units=())
        self.put_card("card-host-run", script="run.sh")
        self.assertEqual(self.only_card()["host_command"], "cd '/tmp/a b;$(x)' && run.sh")

    def test_should_give_no_host_command_for_another_kind(self):
        self.panel = self.new_panel(host_run="{script}")
        self.put_card("card-stop")
        self.assertIsNone(self.only_card()["host_command"])


class RecentTest(StateTestCase):
    def put_note(self, number, minute=0, **changes):
        note = {**example("closing-taken"), "card": card_id(number), "closed": f"2026-12-24T13:{minute:02d}:00Z"}
        (self.session.done / f"{card_id(number)}.json").write_text(json.dumps({**note, **changes}))

    def test_should_list_the_closing_notes_newest_first(self):
        self.put_note(1, minute=5)
        self.put_note(2, minute=9)
        self.put_note(3, minute=7)
        self.assertEqual([entry["id"] for entry in self.read()["recent"]], [card_id(2), card_id(3), card_id(1)])

    def test_should_list_at_most_twenty_notes_of_a_session(self):
        for number in range(30):
            self.put_note(number, minute=number)
        self.assertEqual(len(self.read()["recent"]), 20)

    def test_should_refuse_a_note_for_another_card(self):
        self.put_note(1, card=card_id(2))
        self.assert_one_notice(f"done/{card_id(1)}.json", "invalid")


RECORDER = ("/usr/bin/python3", "-I", "-B", "-S", "/opt/my devenv/panel/devenv-host-run")


class RecordedCommandTest(StateTestCase):
    """The recorder in front of the host command."""

    def command_of(self, name="card-host-run", **settings):
        """(the command, whether it records the run)."""
        settings = {"host_run": "cd {workspace} && bash {script}", "recorder": RECORDER, **settings}
        self.panel = self.new_panel(**settings)
        self.put_card(name)
        entry = self.read()["cards"][0]
        return entry["host_command"], entry["host_command_recorded"]

    def test_should_put_the_recorder_in_front_of_the_plain_command(self):
        plain, _ = self.command_of(recorder=None)
        command, is_recorded = self.command_of()
        digest = cards.card_digest((self.session.cards / f"{card_id(1)}.json").read_bytes())
        self.assertEqual((shlex.split(command), is_recorded), (
            [*RECORDER, f"{self.session.folder}/runs/{card_id(1)}", digest, "--", "bash", "-c", plain], True))

    def test_should_quote_the_plain_command_as_one_word_of_the_line(self):
        self.state.workspace = self.state.root / "it's a $(shop)!"
        command, _ = self.command_of()
        self.assertEqual(shlex.split(shlex.split(command)[-1]),
                         ["cd", str(self.state.workspace), "&&", "bash", example("card-host-run")["script"]])

    def test_should_say_that_the_plain_command_records_nothing(self):
        command, is_recorded = self.command_of(recorder=None)
        self.assertEqual((command.split()[0], is_recorded), ("cd", False))

    def test_should_say_that_no_command_records_nothing(self):
        for settings in ({"host_run": None}, {"name": "card-stop"}):
            with self.subTest(settings=settings):
                self.assertEqual(self.command_of(**settings), (None, False))

    def test_should_give_the_plain_command_when_a_word_holds_what_cannot_be_seen(self):
        for hidden in ("\n", "\t", "\x1b", "\x7f", "\u202e", "\u2028"):
            with self.subTest(hidden=hidden):
                for settings in ({"host_run": f"bash {{script}}{hidden}"}, {"recorder": (f"/a{hidden}b",)}):
                    command, is_recorded = self.command_of(**settings)
                    self.assertFalse(is_recorded)
                    self.assertNotIn(card_id(1), command)


class RunTest(StateTestCase):
    """The recorded run of a host command, as the page gets it."""

    def setUp(self):
        super().setUp()
        self.card = self.put_card("card-host-run")
        self.runs = self.runs_of(self.session)
        self.path = self.runs / f"{self.card}.json"

    def runs_of(self, session):
        folder = session.folder / "runs"
        folder.mkdir(mode=0o700)
        return folder

    def record(self, card=None, **changes):
        """A record for the card file as it is now, with an end and the texts of the card."""
        card = card or self.card
        path = self.session.cards / f"{card}.json"
        digest = cards.card_digest(path.read_bytes()) if path.exists() else "0" * 64
        record = {"format": 1, "card": card, "card_sha256": digest, "run": 2, "run_id": "0123456789abcdef",
                  "started": "2026-12-24T12:20:00Z", "ended": "2026-12-24T12:24:09Z", "exit": 3,
                  "title": "Run the tests", "script": "docs/a/run.sh", **changes}
        return {key: value for key, value in record.items() if value is not None}

    def put_record(self, card=None, runs=None, **changes):
        record = self.record(card, **changes)
        ((runs or self.runs) / f"{record['card']}.json").write_text(json.dumps(record))

    def close_card(self, number=1, session=None, **changes):
        session = session or self.session
        note = {**example("closing-taken"), "card": card_id(number), **changes}
        (session.done / f"{card_id(number)}.json").write_text(json.dumps(note))
        with contextlib.suppress(FileNotFoundError):
            (session.cards / f"{card_id(number)}.json").unlink()

    def shown(self):
        return self.read()["cards"][0]["run"]

    def test_should_give_null_without_a_record(self):
        self.assertIsNone(self.shown())
        self.runs.rmdir()
        self.assertIsNone(self.shown())
        self.assertEqual(self.read()["notices"], [])

    def test_should_give_the_end_and_the_exit_code(self):
        self.put_record()
        self.assertEqual(self.shown(), {"state": "ended", "run": 2, "started": "2026-12-24T12:20:00Z",
                                        "ended": "2026-12-24T12:24:09Z", "exit": 3, "same_card": True})

    def test_should_give_a_run_without_an_end_as_no_end(self):
        self.put_record(ended=None, exit=None)
        self.assertEqual(self.shown(),
                         {"state": "no-end", "run": 2, "started": "2026-12-24T12:20:00Z", "same_card": True})

    def test_should_give_a_run_whose_recorder_waits_as_started(self):
        self.put_record(ended=None, exit=None)
        with open(self.runs / f"{self.card}.alive", "w") as alive:
            fcntl.flock(alive, fcntl.LOCK_EX)
            self.assertEqual(self.shown()["state"], "started")

    def test_should_leave_the_lock_against_a_second_run_alone(self):
        self.put_record(ended=None, exit=None)
        with open(self.runs / f"{self.card}.lock", "w") as lock:
            fcntl.flock(lock, fcntl.LOCK_EX)
            self.assertEqual(self.shown()["state"], "no-end")

    def test_should_say_that_a_run_was_for_another_version_of_the_card(self):
        self.put_record()
        self.put_card("card-host-run", title="Another script")
        self.assertIs(self.shown()["same_card"], False)

    def test_should_tell_the_cards_of_two_sessions_with_one_id_apart(self):
        other = self.state.start_session("codex")
        self.put_card("card-host-run", session=other)
        self.put_record(runs=self.runs_of(other), exit=9)
        shown = {entry["start"]: entry["run"] for entry in self.read()["cards"]}
        self.assertEqual((shown[self.session.start], shown[other.start]["exit"]), (None, 9))

    def test_should_tell_two_cards_for_one_script_apart(self):
        self.put_card("card-host-run", number=2)
        self.put_record()
        self.assertEqual([entry["run"] and entry["run"]["exit"] for entry in self.read()["cards"]], [3, None])

    def test_should_take_no_result_from_the_workspace(self):
        script = self.state.workspace / example("card-host-run")["script"]
        script.parent.mkdir(parents=True)
        script.with_suffix(".done").write_text(
            "run_id=1\nexit=0\nstarted=2026-12-24T12:20:00Z\nended=2026-12-24T12:24:09Z\n")
        self.assertIsNone(self.shown())

    def test_should_give_no_run_for_another_kind_of_card(self):
        self.put_card("card-stop")
        self.put_record()
        self.assertNotIn("run", self.read()["cards"][0])

    def assert_unusable(self, problem):
        read = self.read()
        self.assertEqual(read["cards"][0]["run"], {"state": "unusable"})
        self.assertEqual([(notice["start"], notice["file"], notice["problem"]) for notice in read["notices"]],
                         [(self.session.start, f"runs/{self.card}.json", problem)])
        self.assertNotIn(SECRET, json.dumps(read))

    def test_should_refuse_a_record_that_is_no_plain_file(self):
        outside = self.state.root / "outside"
        outside.write_text(json.dumps(self.record()))
        for make, problem in ((lambda: self.path.symlink_to(outside), "symbolic-link"),
                              (lambda: os.mkfifo(self.path), "not-a-regular-file"),
                              (lambda: os.link(outside, self.path), "more-than-one-link")):
            with self.subTest(problem=problem):
                make()
                self.assert_unusable(problem)
                self.path.unlink()

    def test_should_refuse_a_valid_record_over_four_kib(self):
        text = json.dumps(self.record())
        self.path.write_text(text + " " * (4096 - len(text)))
        self.assertEqual(self.shown()["state"], "ended")
        self.path.write_text(text + " " * (4097 - len(text)))
        self.assert_unusable("too-large")

    def test_should_refuse_a_record_that_says_nothing_usable(self):
        other = json.dumps(self.record(card=card_id(7)))
        for text, problem in ((SECRET, "bad-json"), ("[]", "bad-json"), (json.dumps(self.record())[:-9], "bad-json"),
                              (json.dumps(self.record(more=SECRET)), "invalid"), (other, "invalid"),
                              (json.dumps(self.record(exit=None)), "invalid"),
                              (json.dumps(self.record(exit=True)), "invalid"),
                              (json.dumps(self.record(format=2)), "invalid")):
            with self.subTest(text=text):
                self.path.write_text(text)
                self.assert_unusable(problem)

    def test_should_refuse_records_in_a_folder_that_is_a_link(self):
        self.put_record()
        self.runs.rename(self.state.root / "outside")
        self.runs.symlink_to(self.state.root / "outside")
        self.assert_unusable("symbolic-link")

    def test_should_give_the_run_of_a_closed_card_with_its_title_and_script(self):
        self.put_record()
        self.close_card()
        self.assertEqual(self.read()["recent"][0]["run"],
                         {"state": "ended", "run": 2, "started": "2026-12-24T12:20:00Z",
                          "ended": "2026-12-24T12:24:09Z", "exit": 3, "title": "Run the tests",
                          "script": "docs/a/run.sh"})

    def test_should_give_a_closed_card_without_the_texts_that_its_record_does_not_have(self):
        self.put_record(title=None, script=None)
        self.close_card()
        self.assertEqual(sorted(self.read()["recent"][0]["run"]), ["ended", "exit", "run", "started", "state"])

    def test_should_give_a_closed_card_without_a_record_no_run(self):
        self.close_card()
        self.assertNotIn("run", self.read()["recent"][0])

    def test_should_say_that_the_record_of_a_closed_card_cannot_be_used(self):
        self.path.write_text(SECRET)
        self.close_card()
        read = self.read()
        self.assertEqual((read["recent"][0]["run"], read["notices"][0]["file"]),
                         ({"state": "unusable"}, f"runs/{self.card}.json"))

    def test_should_give_the_run_of_a_card_of_a_lost_session(self):
        self.put_record()
        self.session.disconnect()
        self.assertEqual(self.shown()["exit"], 3)

    def test_should_read_at_most_so_many_records_and_say_so_once(self):
        for number in range(1, 5):
            self.put_card("card-host-run", number)
            self.put_record(card_id(number))
        self.close_card(1)
        with mock.patch.object(state, "MAX_RUNS_READ", 2):
            read = self.read()
        self.assertEqual([entry["run"]["state"] for entry in read["recent"]], ["ended"])
        self.assertEqual([entry["run"] for entry in read["cards"]][1:], [{"state": "not-read"}] * 2)
        self.assertEqual(read["cards"][0]["run"]["state"], "ended")
        self.assertEqual(read["notices"], [output.notice("session", "", "runs", "too-many")])

    def test_should_say_nothing_when_all_records_were_just_read(self):
        self.put_record()
        with mock.patch.object(state, "MAX_RUNS_READ", 1):
            self.assertEqual((self.shown()["state"], self.read()["notices"]), ("ended", []))

    def test_should_leave_records_to_the_open_cards_after_all_recent_ones(self):
        self.assertGreaterEqual(state.MAX_RUNS_READ - state.MAX_RECENT, 150)

    def test_should_read_no_record_of_a_session_that_is_not_shown(self):
        hidden = self.state.start_session("codex", connected=False)
        self.close_card(5, hidden)
        self.put_record(card_id(5), self.runs_of(hidden))
        with mock.patch.object(host_runs, "read_run", side_effect=FileNotFoundError) as read_run:
            self.read()
        self.assertEqual([call.args[1] for call in read_run.call_args_list], [self.card])

    def test_should_keep_fifty_full_results_of_closed_cards_below_100_kib(self):
        texts = {"title": "\U0001f600" * cards.MAX_TITLE_CHARS, "script": "s" * 297 + ".sh"}
        for position in range(3):
            session = self.state.start_session("codex", position)
            runs = self.runs_of(session)
            for number in range(20):
                self.close_card(number, session)
                self.put_record(card_id(number), runs, **texts)
        read = self.read()
        self.assertEqual(len([entry for entry in read["recent"] if "run" in entry]), 50)
        plain = {**read, "recent": [{**entry, "run": None} for entry in read["recent"]]}
        self.assertLess(len(state.to_json(read)) - len(state.to_json(plain)), 100 * 1024)

    def test_should_give_the_keys_of_the_example_file(self):
        self.put_card("card-host-run", number=2)
        for number in (1, 2):
            self.put_record(card_id(number))
        self.close_card(2)
        read, shown = self.read(), example("state-example")
        self.assertEqual(list(read["cards"][0]["run"]), list(shown["cards"][1]["run"]))
        self.assertEqual(list(read["recent"][0]["run"]), list(shown["recent"][1]["run"]))
        self.assertEqual(read["cards"][0].keys(), shown["cards"][1].keys())


class AnswerTest(StateTestCase):
    def answer_file(self, card):
        return self.session.answers / f"{card}.json"

    def test_should_write_an_answer_that_fits_the_card(self):
        card = self.put_card()
        self.answer(card, choice=2, text="and log it")
        raw = (self.session.cards / f"{card}.json").read_bytes()
        written = json.loads(self.answer_file(card).read_bytes())
        _, errors = cards.validate_answer(written, json.loads(raw))
        self.assertEqual((errors, written["card_sha256"]), ([], cards.card_digest(raw)))

    def test_should_write_an_answer_that_only_the_owner_can_read(self):
        card = self.put_card()
        self.answer(card)
        self.assertEqual(stat.S_IMODE(self.answer_file(card).stat().st_mode), 0o600)

    def test_should_leave_no_other_file_in_the_answers(self):
        card = self.put_card()
        self.answer(card)
        self.assertEqual(os.listdir(self.session.answers), [f"{card}.json"])

    def test_should_refuse_a_second_answer(self):
        card = self.put_card()
        self.answer(card, choice=1)
        self.assert_refused("already-answered", self.answer, card, choice=2)

    def test_should_keep_the_first_answer(self):
        card = self.put_card()
        self.answer(card, choice=1)
        with contextlib.suppress(state.RequestRefused):
            self.answer(card, choice=2)
        self.assertEqual(json.loads(self.answer_file(card).read_bytes())["choice"], 1)

    def test_should_refuse_the_digest_of_another_card(self):
        self.assert_refused("card-changed", self.answer, self.put_card(), card_sha256="0" * 64)

    def test_should_refuse_the_kinds_that_take_no_answer(self):
        for number, kind in enumerate(("stop", "host-run")):
            with self.subTest(kind=kind):
                self.assert_refused("not-answerable", self.answer, self.put_card(f"card-{kind}", number), text="yes")

    def test_should_refuse_a_session_that_is_not_connected(self):
        card = self.put_card()
        self.session.disconnect()
        self.assert_refused("session-not-connected", self.answer, card)

    def test_should_refuse_a_card_that_is_gone(self):
        request = {"start": self.session.start, "card": CARD_ID, "card_sha256": "0" * 64, "choice": 1}
        self.assert_refused("no-such-card", self.panel.answer, request)

    def test_should_refuse_a_start_folder_that_is_not_there(self):
        card = self.put_card()
        other = self.session.start.replace("claude", "codex")
        self.assert_refused("no-such-card", self.answer, card, start=other)

    def test_should_refuse_a_path_as_the_start_folder(self):
        card = self.put_card()
        for start in ("../sessions/" + self.session.start, "/", "..", self.session.start + "/", 1, None):
            with self.subTest(start=start):
                self.assert_refused("bad-request", self.answer, card, start=start)

    def test_should_refuse_content_that_does_not_fit_the_card(self):
        card = self.put_card()
        for content in ({"choice": 9}, {"choice": True}, {"choice": "1"}, {"text": ""}, {"text": "a\nb"},
                        {"seen": True}, {"choice": 1, "extra": 1}, {"choice": 1, "choice_label": "x"}):
            with self.subTest(content=content):
                self.assert_refused("bad-request", self.answer, card, **content)

    def test_should_take_seen_for_a_note(self):
        card = self.put_card("card-note")
        self.answer(card, seen=True)
        self.assertTrue(json.loads(self.answer_file(card).read_bytes())["seen"])


class AnswerFileTest(StateTestCase):
    """What the state gives for an answer file as it lies on the disk."""

    def answer_file(self, card):
        return self.session.answers / f"{card}.json"

    def write_by_hand(self, card, members):
        digest = cards.card_digest((self.session.cards / f"{card}.json").read_bytes())
        self.answer_file(card).write_text(f'{{"format":1,"card":"{card}","card_sha256":"{digest}",'
                                          f'"answered":"2026-12-24T12:00:00Z",{members}}}')

    def state_and_answer(self):
        entry = self.read()["cards"][0]
        return entry["state"], entry["answer"]

    def test_should_give_nothing_of_an_answer_file_that_does_not_pass_the_checks(self):
        card = self.put_card()
        self.write_by_hand(card, f'"text":"yes","extra":"{SECRET}"')
        self.assertEqual(self.state_and_answer(), ("changed", None))

    def test_should_give_the_checked_answer_and_not_the_object_of_the_file(self):
        self.write_by_hand(self.put_card(), '"text":"  yes  "')
        self.assertEqual(self.state_and_answer()[1]["text"], "yes")

    def test_should_give_no_answer_for_a_number_that_is_not_finite(self):
        self.write_by_hand(self.put_card(), '"text":1e999')
        self.assertEqual(self.state_and_answer(), ("changed", None))

    def answer_with_second_name(self, name):
        """An answered card whose answer file has a second hard link under `name`. Returns the card id."""
        card = self.put_card()
        self.answer(card)
        os.link(self.answer_file(card), self.session.answers / name.format(card=card))
        return card

    def names(self):
        return sorted(os.listdir(self.session.answers))

    def test_should_show_an_answer_that_kept_its_temporary_name_as_sent(self):
        self.answer_with_second_name(".{card}.json.0123456789abcdef.tmp")
        self.assertEqual(self.state_and_answer()[0], "sent")

    def test_should_remove_the_temporary_name_of_an_answer(self):
        card = self.answer_with_second_name(".{card}.json.0123456789abcdef.tmp")
        self.read()
        self.assertEqual(self.names(), [f"{card}.json"])

    def test_should_refuse_a_second_answer_and_remove_the_temporary_name(self):
        card = self.answer_with_second_name(".{card}.json.0123456789abcdef.tmp")
        self.assert_refused("already-answered", self.answer, card, choice=2)
        self.assertEqual(self.names(), [f"{card}.json"])

    def test_should_leave_a_second_name_of_another_form(self):
        card = self.answer_with_second_name("copy.json")
        self.assertEqual((self.state_and_answer(), self.names()),
                         (("changed", None), ["copy.json", f"{card}.json"]))

    def test_should_leave_a_second_name_that_the_panel_does_not_make(self):
        card = self.answer_with_second_name(".{card}.json.backup.tmp")
        self.assertEqual((self.state_and_answer(), self.names()),
                         (("changed", None), [f".{card}.json.backup.tmp", f"{card}.json"]))

    def test_should_leave_a_temporary_name_of_another_file(self):
        card = self.answer_with_second_name("copy.json")
        other = f".{card}.json.fedcba9876543210.tmp"
        (self.session.answers / other).touch()
        self.read()
        self.assertEqual(self.names(), [other, "copy.json", f"{card}.json"])


class LaterTest(StateTestCase):
    def mark(self, card, later=True):
        self.panel.set_later({"start": self.session.start, "card": card, "later": later})

    def marked(self):
        return [entry["id"] for entry in self.read()["cards"] if entry["later"]]

    def test_should_put_a_card_off(self):
        self.put_card(number=1)
        self.mark(self.put_card(number=2))
        self.assertEqual(self.marked(), [card_id(2)])

    def test_should_take_the_mark_back(self):
        card = self.put_card()
        self.mark(card)
        self.mark(card, later=False)
        self.assertEqual(self.marked(), [])

    def test_should_drop_the_marks_of_cards_that_are_gone(self):
        gone, stays = self.put_card(number=1), self.put_card(number=2)
        self.mark(gone)
        (self.session.cards / f"{gone}.json").unlink()
        self.mark(stays)
        written = json.loads((self.state.folder / "owner" / "later.json").read_bytes())
        self.assertEqual(written["later"], [{"start": self.session.start, "card": stays}])

    def test_should_refuse_a_card_that_is_gone(self):
        self.assert_refused("no-such-card", self.mark, CARD_ID)

    def test_should_refuse_a_mark_that_is_not_a_boolean(self):
        self.assert_refused("bad-request", self.mark, self.put_card(), later=1)


class SwitchTest(StateTestCase):
    def setUp(self):
        super().setUp()
        self.file = self.state.folder / "settings" / "addons.json"

    def inbox(self):
        return self.read()["switches"]["inbox"]

    def test_should_be_on_without_a_settings_file(self):
        self.assertTrue(self.inbox())

    def test_should_turn_off_and_on(self):
        self.panel.set_switch({"id": "inbox", "on": False})
        off = self.inbox()
        self.panel.set_switch({"id": "inbox", "on": True})
        self.assertEqual((off, self.inbox()), (False, True))

    def test_should_write_the_settings_that_owner_ask_reads(self):
        self.panel.set_switch({"id": "inbox", "on": False})
        self.assertEqual(json.loads(self.file.read_bytes()), {"format": 1, "switches": {"inbox": False}})

    def test_should_be_off_when_owner_ask_cannot_read_the_settings(self):
        for content in ("{", '{"switches": 1}', '{"switches": {"inbox": 1}}'):
            with self.subTest(content=content):
                self.file.write_text(content)
                self.assertFalse(self.inbox())

    def test_should_refuse_an_unknown_switch(self):
        self.assert_refused("no-such-switch", self.panel.set_switch, {"id": "selftest", "on": True, "seen": "0" * 64})

    def test_should_refuse_a_value_that_is_not_a_boolean(self):
        self.assert_refused("bad-request", self.panel.set_switch, {"id": "inbox", "on": 1})

    def test_should_refuse_to_take_the_value_of_the_inbox_away(self):
        self.assert_refused("bad-request", self.panel.set_switch, {"id": "inbox", "on": None})


class AddonSwitchTest(StateTestCase):
    """The switches that the descriptions of the workspace ask for."""

    def setUp(self):
        super().setUp()
        self.panel = self.new_panel(units=UNITS)
        self.file = self.state.folder / "settings" / "addons.json"
        self.folder = self.state.workspace / ".agents" / "addons"
        self.folder.mkdir(parents=True)
        self.digest = self.describe("tool")

    def describe(self, addon_id, text="title=a\nswitch=yes\n"):
        """Returns the digest."""
        (self.folder / f"{addon_id}.conf").write_text(text)
        return hashlib.sha256(text.encode()).hexdigest()

    def click(self, on, addon_id="tool", seen=None):
        """With the digest of the file as it is now, or with `seen`."""
        request = {"id": addon_id, "on": on}
        if on is not None and addon_id != "inbox":
            path = self.folder / f"{addon_id}.conf"
            is_shown = seen is None and path.is_file() and "\n" not in addon_id
            request["seen"] = cards.card_digest(path.read_bytes()) if is_shown else seen or "0" * 64
        with must_end():
            self.panel.set_switch(request)

    def stored(self):
        return json.loads(self.file.read_bytes())

    def shown(self):
        return self.read()["units"]["addons"]["data"][1]["switch"]

    def assert_no_such_switch(self, addon_id="tool"):
        for on in (True, None):
            self.assert_refused("no-such-switch", self.click, on, addon_id)
        self.assertFalse(self.file.exists())

    def test_should_store_the_click_with_the_digest_of_the_description(self):
        self.click(False)
        self.assertEqual(self.stored(), {"format": 1, "switches": {"tool": False}, "described": {"tool": self.digest}})
        self.assertEqual((self.read()["switches"], self.shown()),
                         ({"inbox": True, "tool": False},
                          {"id": "tool", "on": False, "changed": False, "digest": self.digest}))

    def test_should_take_the_value_away_for_by_default(self):
        self.click(True)
        self.click(None)
        self.assertEqual(self.stored(), {"format": 1, "switches": {}})
        self.assertEqual((self.read()["switches"], self.shown()["on"]), ({"inbox": True}, None))

    def test_should_say_changed_until_the_next_click(self):
        self.click(True)
        self.describe("tool", "title=another\nswitch=yes\n")
        self.assertTrue(self.new_panel(units=UNITS).read_state()["units"]["addons"]["data"][1]["switch"]["changed"])
        self.click(True)
        self.assertEqual((self.shown()["on"], self.shown()["changed"]), (True, False))

    def test_should_keep_the_other_switches_at_a_click(self):
        other = self.describe("other")
        for on, addon_id in ((False, "inbox"), (True, "other"), (False, "tool")):
            self.click(on, addon_id)
        self.assertEqual(self.stored(), {"format": 1, "switches": {"inbox": False, "other": True, "tool": False},
                                         "described": {"other": other, "tool": self.digest}})

    def test_should_not_put_the_digests_into_the_state_object(self):
        self.click(True)
        self.assertNotIn("described", self.read())

    def test_should_refuse_an_id_without_a_valid_description_that_asks_for_a_switch_now(self):
        for text in ("title=a\n", "switch=no\n", "switch=yes\norder=ten\n", "switch=yes\nformat=2\n",
                     "switch=yes\n" + "#" * 8192):
            with self.subTest(text=text[:40]):
                self.describe("tool", text)
                self.assert_no_such_switch()

    def test_should_refuse_an_id_that_is_no_name_of_a_description(self):
        for addon_id in ("", "Tool", "../tool", "a/b", "-a", "a" * 41, "tool\n", "gone"):
            with self.subTest(addon_id=addon_id):
                self.assert_no_such_switch(addon_id)

    def test_should_refuse_a_description_that_is_a_link_or_a_fifo(self):
        path = self.folder / "tool.conf"
        path.rename(self.folder / "other.conf")
        path.symlink_to("other.conf")
        self.assert_no_such_switch()
        path.unlink()
        os.mkfifo(path)
        self.assert_no_such_switch()

    def test_should_refuse_every_id_without_the_folder_or_the_workspace(self):
        shutil.rmtree(self.folder.parent)
        self.assert_no_such_switch()
        self.state.workspace.rmdir()
        self.assert_no_such_switch()

    def test_should_refuse_what_is_no_switch_value(self):
        seen = {"seen": self.digest}
        for request in ({"id": "tool", "on": 1, **seen}, {"id": "tool", "on": "yes", **seen}, {"id": "tool", **seen},
                        {"id": 1, "on": True, **seen}, {"id": [], "on": None}, {"id": "tool"},
                        {"id": "tool", "on": True, "more": 1}, {"id": "tool", "on": True, "more": 1, **seen}):
            with self.subTest(request=request):
                self.assert_refused("bad-request", self.panel.set_switch, request)
        self.assertFalse(self.file.exists())

    def test_should_want_the_digest_that_was_shown_exactly_for_on_and_off(self):
        seen = {"seen": self.digest}
        for request in ({"id": "tool", "on": True}, {"id": "tool", "on": None, **seen},
                        {"id": "inbox", "on": True, **seen}, {"id": "tool", "on": True, "seen": None},
                        {"id": "tool", "on": True, "seen": self.digest.upper()},
                        {"id": "tool", "on": True, "seen": self.digest[1:]},
                        {"id": "tool", "on": True, "seen": self.digest + "\n"}):
            with self.subTest(request=request):
                self.assert_refused("bad-request", self.panel.set_switch, request)
        self.assertFalse(self.file.exists())

    def test_should_store_nothing_when_the_description_changed_after_the_look(self):
        self.click(False)
        before, seen = self.stored(), self.shown()["digest"]
        new = self.describe("tool", "title=another\nswitch=yes\n")
        self.assert_refused("description-changed", self.click, True, seen=seen)
        self.assertEqual(self.stored(), before)
        # At once, not after the refresh time: the refusal made the unit due.
        self.assertEqual(self.shown(), {"id": "tool", "on": False, "changed": True, "digest": new})

    def test_should_keep_what_is_valid_of_a_broken_file(self):
        digest = "0" * 64
        self.file.write_text(json.dumps({"more": 1, "switches": {
            "gone": True, "Bad": True, "../x": True, "a" * 41: True, "word": "on", "none": None, "one": 1,
            "inbox": False}, "described": {
            "gone": digest, "word": digest, "inbox": digest, "stranger": digest, "tool": 5}}))
        self.assertEqual(self.read()["switches"], {"inbox": False, "gone": True})
        self.click(True)
        self.assertEqual(self.stored(), {"format": 1, "switches": {"gone": True, "inbox": False, "tool": True},
                                         "described": {"gone": digest, "tool": self.digest}})

    def test_should_drop_a_digest_that_is_none(self):
        self.file.write_text(json.dumps({"switches": {"gone": True}, "described": {"gone": "x" * 64}}))
        self.click(True)
        self.assertEqual(self.stored()["described"], {"tool": self.digest})

    def test_should_write_a_file_that_cannot_be_read_anew(self):
        for content in ("{", "[]", '{"switches": [], "described": 1}', "[" * 70000):
            with self.subTest(content=content[:20]):
                self.file.write_text(content)
                self.assertEqual(self.read()["switches"], {"inbox": False})
                self.click(True)
                self.assertEqual(self.stored()["switches"], {"inbox": False, "tool": True})

    def test_should_not_hang_on_a_settings_file_that_is_a_fifo_or_a_link(self):
        outside = self.state.root / "outside"
        outside.write_text('{"switches": {"other": true}}')
        for make in (lambda: os.mkfifo(self.file), lambda: self.file.symlink_to(outside)):
            make()
            self.assertEqual(self.read()["switches"], {"inbox": False})
            self.click(True)
            self.assertEqual(self.stored()["switches"], {"inbox": False, "tool": True})
            self.file.unlink()

    def test_should_keep_the_inbox_off_when_only_its_own_value_cannot_be_used(self):
        self.file.write_text('{"switches": {"inbox": 1}}')
        self.click(True)
        self.assertEqual(self.stored()["switches"], {"inbox": False, "tool": True})

    def test_should_store_the_click_on_the_inbox_over_a_file_that_cannot_be_used(self):
        self.file.write_text("{")
        self.click(True, "inbox")
        self.assertEqual(self.stored()["switches"], {"inbox": True})

    def test_should_clear_a_stored_value_that_no_description_asks_for(self):
        def remove():
            (self.folder / "tool.conf").unlink()
        for change in (lambda: self.describe("tool", "title=a\n"), lambda: self.describe("tool", "order=ten\n"),
                       remove, lambda: shutil.rmtree(self.folder)):
            self.describe("tool")
            self.click(False)
            change()
            self.panel = self.new_panel(units=UNITS)
            self.assertEqual(self.shown(), {"id": "tool", "on": False, "changed": True, "digest": None})
            self.assert_refused("no-such-switch", self.click, True)
            self.click(None)
            self.assertEqual(self.stored(), {"format": 1, "switches": {}})
            self.assertEqual([entry["switch"] for entry in self.read()["units"]["addons"]["data"][1:]
                              if entry["switch"]], [])
            self.assert_refused("no-such-switch", self.click, None)

    def test_should_drop_the_oldest_unknown_switch_over_100(self):
        # The oldest of all is described, so it stays. The inbox stays too.
        self.describe("first")
        gone = {f"gone{number:02}": True for number in range(98)}
        self.file.write_text(json.dumps({"format": 1, "switches": {"first": True, "inbox": False, **gone},
                                         "described": {"gone00": "0" * 64, "gone01": "1" * 64}}))
        self.click(False)
        stored = self.stored()
        self.assertEqual(list(stored["switches"]), ["first", "inbox", *list(gone)[1:], "tool"])
        self.assertEqual(stored["described"], {"gone01": "1" * 64, "tool": self.digest})

    def test_should_drop_none_at_a_click_on_one_of_100(self):
        switches = {**{f"gone{number:02}": True for number in range(99)}, "tool": True}
        self.file.write_text(json.dumps({"switches": switches}))
        self.click(False)
        self.assertEqual(self.stored()["switches"], {**switches, "tool": False})

    def test_should_drop_the_oldest_described_switch_when_all_are_described(self):
        switches = {f"t{number:03}": True for number in range(100)}
        for addon_id in switches:
            self.describe(addon_id)
        self.file.write_text(json.dumps({"switches": switches}))
        self.click(True)
        self.assertEqual(list(self.stored()["switches"]), [*list(switches)[1:], "tool"])


class SessionFileTest(StateTestCase):
    """What a reader can get through `context.session_file`."""

    def setUp(self):
        super().setUp()
        (self.session.status / "tool.json").write_text("mine")

    def ask(self, start, name="tool.json", most_bytes=100):
        """What the call gives, or the type of its error."""
        given = []

        def read(context):
            try:
                given.append(context.session_file(start, name, most_bytes))
            except (ValueError, safe_read.Refused) as error:
                given.append(type(error))
            return None, []
        with must_end():
            self.new_panel(units=(conveyor(read),)).read_state()
        return given[0]

    def test_should_give_the_bytes_of_a_shown_session(self):
        self.assertEqual(self.ask(self.session.start), b"mine")

    def test_should_give_none_for_what_is_not_there(self):
        self.assertIsNone(self.ask(self.session.start, "other.json"))
        shutil.rmtree(self.session.requests)
        self.assertIsNone(self.ask(self.session.start))

    def test_should_refuse_a_file_over_the_bound(self):
        self.assertEqual(self.ask(self.session.start, most_bytes=3), safe_read.Refused)

    def test_should_refuse_a_session_that_is_not_shown(self):
        hidden = self.state.start_session(number=2, connected=False)
        (hidden.status / "tool.json").write_text(SECRET)
        for start in (hidden.start, "", ".", "..", f"{self.session.start}/requests/.."):
            with self.subTest(start=start):
                self.assertEqual(self.ask(start), ValueError)

    def test_should_refuse_every_other_name(self):
        (self.session.status / "tool.txt").write_text(SECRET)
        for name in ("", "tool", "tool.txt", "Tool.json", ".tool.json", "../cards/a.json", "a/b.json", "tool.json\n",
                     "a" * 41 + ".json"):
            with self.subTest(name=name):
                self.assertEqual(self.ask(self.session.start, name), ValueError)


class WorkspaceTest(StateTestCase):
    def test_should_give_the_readers_an_open_workspace_folder(self):
        (self.state.workspace / "marker").touch()
        seen = []

        def read(context):
            seen.append((os.listdir(context.workspace), context.now))
            return BOARD, []
        self.panel = self.new_panel(units=(conveyor(read),))
        self.read()
        self.assertEqual(seen, [(["marker"], NOW)])

    def test_should_show_the_cards_when_the_board_cannot_be_read(self):
        def fail(context):
            raise RuntimeError(SECRET)
        self.panel = self.new_panel(units=(conveyor(fail),))
        self.put_card()
        with contextlib.redirect_stderr(io.StringIO()):
            read = self.read()
        self.assertEqual((len(read["cards"]), [notice["file"] for notice in read["notices"]]), (1, ["docs"]))


class EncodeStateTest(StateTestCase):
    def test_should_leave_out_cards_from_the_end_over_the_size_bound(self):
        for number in range(20):
            self.put_card(number=number)
        read = self.read()
        most = len(state.to_json(read)) // 2
        encoded = state.encode_state(read, most_bytes=most)
        kept = json.loads(encoded)
        self.assertLessEqual(len(encoded), most)
        self.assertEqual(kept["cards"], read["cards"][:len(kept["cards"])])
        self.assertGreater(len(kept["cards"]), 5)
        self.assertEqual(kept["notices"][-1]["problem"], "cut")

    def test_should_keep_a_card_that_fits_to_the_byte(self):
        for number in range(2):
            self.put_card(number=number)
        read = self.read()
        with_one_card = state.encode_state(read, most_bytes=len(state.to_json(read)) - 1)
        again = json.loads(state.encode_state(read, most_bytes=len(with_one_card)))
        self.assertEqual(len(again["cards"]), 1)

    def test_should_keep_the_cards_of_a_quiet_session_when_another_one_floods_the_page(self):
        quiet = self.state.start_session("codex")
        for number in range(50):
            self.put_card(number=number)
        self.put_card(number=99, session=quiet)
        read = self.read()
        kept = json.loads(state.encode_state(read, most_bytes=len(state.to_json(read)) // 4))
        self.assertIn(quiet.start, [entry["start"] for entry in kept["cards"]])

    def test_should_drop_a_board_that_is_too_large_and_keep_the_cards(self):
        self.panel = self.new_panel(units=(conveyor(lambda context: ({**BOARD, "stations": ["x" * 5000]}, []), 4000),))
        self.put_card()
        kept = json.loads(state.encode_state(self.read()))
        self.assertEqual((len(kept["cards"]), kept["notices"][-1]["file"]), (1, "docs"))

    def test_should_drop_a_board_over_512_kib(self):
        over = {**BOARD, "stations": ["x" * (512 * 1024)]}
        board_unit = {unit.id: unit for unit in UNITS}["conveyor"]
        self.panel = self.new_panel(units=(dataclasses.replace(board_unit, read=lambda context: (over, [])),))
        kept = json.loads(state.encode_state(self.read()))
        self.assertEqual(kept["units"]["conveyor"],
                         {"data": None, "read_at": "2026-12-24T12:30:00Z", "problem": "too-big"})

    def test_should_drop_the_board_reader_s_items_before_the_panel_drops_the_board(self):
        self.assertLess(board.MOST_BOARD_BYTES, {unit.id: unit for unit in UNITS}["conveyor"].most_bytes)

    def test_should_leave_half_of_the_state_to_the_cards(self):
        self.assertLessEqual(MOST_UNITS_BYTES, state.MAX_STATE_BYTES // 2)

    def large_state(self):
        """A state whose recent cards, board and add-ons of the workspace are each 5000 bytes."""
        entries = [{"source": "panel", "id": "inbox"}, {"source": "workspace", "id": "x" * 5000}]
        large_board = {**BOARD, "stations": ["x" * 5000]}
        self.panel = self.new_panel(units=(conveyor(lambda context: (large_board, [])), addons(entries)))
        self.put_card()
        return {**self.read(), "recent": ["x" * 5000]}

    def test_should_drop_the_rest_of_the_page_when_dropping_cards_is_not_enough(self):
        encoded = state.encode_state(self.large_state(), most_bytes=4000)
        kept = json.loads(encoded)
        self.assertLessEqual(len(encoded), 4000)
        cut = {"data": None, "read_at": "2026-12-24T12:30:00Z", "problem": "cut"}
        self.assertEqual((kept["recent"], kept["units"]), ([], {"conveyor": cut, "addons": cut}))
        self.assertEqual([(notice["source"], notice["problem"]) for notice in kept["notices"]],
                         [("session", "cut"), ("workspace", "cut")])

    def test_should_stay_under_the_size_bound_with_a_thousand_sessions(self):
        read = self.read()
        note = {"start": self.session.start, "session": self.session.name, "agent": "claude", "id": CARD_ID,
                "reason": "taken", "closed": "2026-12-24T13:00:00Z"}
        read = {**read, "sessions": read["sessions"] * 1000, "recent": [note] * 20000}
        self.assertGreater(len(state.to_json(read)), state.MAX_STATE_BYTES)
        self.assertLessEqual(len(state.encode_state(read)), state.MAX_STATE_BYTES)

    def test_should_leave_out_sessions_when_nothing_else_is_left_to_cut(self):
        read = self.read()
        read["sessions"] *= 40
        encoded = state.encode_state(read, most_bytes=4000)
        self.assertLessEqual(len(encoded), 4000)
        self.assertLess(len(json.loads(encoded)["sessions"]), 40)

    def test_should_count_the_open_cards_of_a_session_also_when_they_are_cut(self):
        sessions = [self.session, *(self.state.start_session() for _ in range(49))]
        for number in range(300):
            self.put_card(number=number, session=sessions[number % 50])
        read = self.read()
        room_for_ten = len(state.to_json({**read, "cards": []})) + 10 * len(state.to_json(read["cards"][0]))
        kept = json.loads(state.encode_state(read, most_bytes=room_for_ten))
        self.assertEqual([(entry["connected"], entry["open_cards"]) for entry in kept["sessions"]], [(True, 6)] * 50)
        self.assertIn(len({entry["start"] for entry in kept["cards"]}), range(1, 50))

    def test_should_say_that_sessions_are_cut_when_no_room_for_another_notice_is_left(self):
        read = self.read()
        full = [output.notice("session", f"start-{number}", "cards", "too-many") for number in range(50)]
        read = {**read, "sessions": read["sessions"] * 40, "notices": full}
        room_for_some = len(state.to_json({**read, "sessions": []})) + 1000
        kept = json.loads(state.encode_state(read, most_bytes=room_for_some))
        self.assertLess(len(kept["sessions"]), 40)
        self.assertEqual((len(kept["notices"]), kept["notices"][-1]),
                         (50, output.notice("session", "", "sessions", "cut")))

    def test_should_refuse_to_write_a_number_that_is_not_json(self):
        with self.assertRaises(ValueError):
            state.to_json({"number": float("inf")})

    def test_should_encode_a_path_that_is_not_utf8(self):
        self.assertEqual(json.loads(state.to_json({"path": "a\udcff"})), {"path": "a\udcff"})


class ManySessionsTest(StateTestCase):
    def setUp(self):
        super().setUp()
        self.session.disconnect()

    def add_session(self, connected=False, **changes):
        """A session that the page lists: it is connected, or it has a card."""
        session = self.state.start_session(connected=connected, **changes)
        if not connected:
            self.put_card("card-note", session=session)
        return session

    def put_note(self, session, minute):
        note = {**example("closing-taken"), "card": card_id(minute), "closed": f"2026-12-24T13:{minute:02d}:00Z"}
        (session.done / f"{card_id(minute)}.json").write_text(json.dumps(note))

    def shown(self):
        return [entry["start"] for entry in self.read()["sessions"]]

    def too_many_notices(self):
        return [notice for notice in self.read()["notices"] if notice["file"] == "sessions"]

    def test_should_list_the_fifty_newest_notes_of_all_sessions(self):
        for minute in range(60):
            self.put_note(self.add_session(), minute)
        closed = [entry["closed"] for entry in self.read()["recent"]]
        self.assertEqual((len(closed), closed[0], closed[-1]),
                         (50, "2026-12-24T13:59:00Z", "2026-12-24T13:10:00Z"))

    def test_should_show_two_hundred_sessions_and_say_that_there_are_more(self):
        for _ in range(201):
            self.add_session()
        self.assertEqual((len(self.shown()), [notice["problem"] for notice in self.too_many_notices()]),
                         (200, ["too-many"]))

    def test_should_keep_the_connected_sessions_and_then_the_newest_ones(self):
        connected = self.add_session(connected=True)
        self.add_session()
        newest = self.add_session()
        with mock.patch.object(state, "MAX_SESSIONS_SHOWN", 2):
            self.assertEqual(self.shown(), [connected.start, newest.start])

    def test_should_keep_a_lost_session_with_the_permission_for_gh_before_newer_ones(self):
        connected = self.add_session(connected=True)
        allowed = self.add_session(has_gh_switch=True)
        (allowed.answers / "gh-auto.json").write_text('{"format": 1}')
        self.add_session()
        with mock.patch.object(state, "MAX_SESSIONS_SHOWN", 2):
            self.assertEqual(self.shown(), [connected.start, allowed.start])

    def test_should_show_no_card_of_a_session_that_is_left_out(self):
        self.add_session()
        newest = self.add_session()
        with mock.patch.object(state, "MAX_SESSIONS_SHOWN", 1):
            self.assertEqual([entry["start"] for entry in self.read()["cards"]], [newest.start])

    def test_should_say_once_that_there_are_too_many_sessions(self):
        for _ in range(3):
            self.add_session()
        with mock.patch.object(state, "MAX_SESSIONS_SHOWN", 1), mock.patch.object(state, "MAX_STARTS_READ", 2):
            self.assertEqual(len(self.too_many_notices()), 1)

    def test_should_cut_a_long_value_of_the_session_file(self):
        self.add_session(connected=True, role="r" * 1000)
        self.assertEqual(self.read()["sessions"][0]["role"], "r" * 300)


FIELD_NOT_ALONE = "a field must stand outside quotes and not behind a backslash: the panel quotes the values itself"


class HostRunTemplateTest(unittest.TestCase):
    def test_should_refuse_a_field_inside_quotes(self):
        for template in ('cd "{workspace}" && bash {script}', "bash '{script}'", 'echo "a {script}"'):
            with self.subTest(template=template):
                self.assertEqual(state.host_run_template_error(template), FIELD_NOT_ALONE)

    def test_should_refuse_a_field_behind_a_backslash(self):
        for template in ("bash \\{script}", 'bash "\\{script}"', "cd \\{workspace} && bash {script}"):
            with self.subTest(template=template):
                self.assertEqual(state.host_run_template_error(template), FIELD_NOT_ALONE)

    def test_should_refuse_a_command_substitution(self):
        for template in ('cd "$(realpath "{workspace}")" && bash {script}',
                         'cd "$(realpath {workspace})" && bash {script}', "bash `which run` {script}"):
            with self.subTest(template=template):
                self.assertIn("no command substitution", state.host_run_template_error(template))

    def test_should_take_fields_outside_quotes(self):
        for template in ("cd {workspace} && bash {script}", "bash {script} 'a b'", 'echo "a b" && bash {script}',
                         'bash {script} \\"', 'echo \\" {script}', 'echo "\\"" {script}'):
            with self.subTest(template=template):
                self.assertIsNone(state.host_run_template_error(template))


if __name__ == "__main__":
    unittest.main()
