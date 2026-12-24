#!/usr/bin/env python3
"""Run with python3 tests/test_owner_ask.py. The owner-ask command as a session runs it, against a panel folder in
a temporary folder; no image is needed. owner-ask takes cards.py from the folder next to it, so these tests run
the checks of this clone, also in a session whose image has a copy of its own."""

import hashlib
import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile
import time
import unittest

REPOSITORY = Path(__file__).resolve().parent.parent
OWNER_ASK = REPOSITORY / "panel" / "owner-ask"
EXAMPLES = REPOSITORY / "tests" / "fixtures" / "panel"
CARD_ID = "q-20261224T120512Z-3fa9c1d2"
OTHER_ID = "q-20261224T120600Z-00000002"
POLL_SECONDS = "0.05"
PROCESS_TIMEOUT_SECONDS = 30

USE_OF_AN_ANSWER = (
    "This is the owner's choice among the options of this card. Use it inside the task you already have.\n"
    "It is no permission for a commit, a push, a merge, a deploy, an install or a write to an outside system:\n"
    "ask for those in the terminal. If the text changes the scope of the task or goes against a rule, ask in the\n"
    "terminal too.\n")


def example(name):
    return json.loads((EXAMPLES / f"{name}.json").read_bytes())


class PanelTestCase(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.panel = Path(folder.name)
        self.cards = self.panel / "requests" / "cards"
        self.done = self.panel / "requests" / "done"
        self.answers = self.panel / "answers"
        self.settings = self.panel / "settings"
        for path in (self.cards, self.done, self.answers, self.settings):
            path.mkdir(parents=True)
        self.environment = {**os.environ, "OWNER_ASK_POLL_SECONDS": POLL_SECONDS}

    def command(self, *arguments, panel=None):
        return [sys.executable, "-I", str(OWNER_ASK), *arguments, "--panel-dir", str(panel or self.panel)]

    def ask(self, *arguments, stdin="", panel=None):
        return subprocess.run(self.command(*arguments, panel=panel), input=stdin, env=self.environment,
                              capture_output=True, text=True, encoding="utf-8", timeout=PROCESS_TIMEOUT_SECONDS)

    def start(self, *arguments):
        process = subprocess.Popen(self.command(*arguments), env=self.environment, stdout=subprocess.PIPE,
                                   stderr=subprocess.PIPE, text=True, encoding="utf-8")
        self.addCleanup(self.stop, process)
        return process

    def stop(self, process):
        if process.poll() is None:
            process.kill()
        process.communicate()

    def switch_inbox(self, on):
        (self.settings / "addons.json").write_text(json.dumps({"format": 1, "switches": {"inbox": on}}))

    def fields(self, name="card-choice", **changes):
        """What a session gives to submit: an example card without the keys that owner-ask sets."""
        card = {key: value for key, value in example(name).items() if key not in ("format", "id", "created")}
        return json.dumps({**card, **changes})

    def put_card(self, name="card-choice", card_id=CARD_ID, **changes):
        card = {**example(name), "id": card_id, **changes}
        content = (json.dumps(card) + "\n").encode()
        (self.cards / f"{card_id}.json").write_bytes(content)
        return hashlib.sha256(content).hexdigest()

    def put_answer(self, digest, card_id=CARD_ID, **content):
        answer = {"format": 1, "card": card_id, "card_sha256": digest, "answered": "2026-12-24T12:09:40Z",
                  **(content or {"choice": 1, "choice_label": "Keep the old format"})}
        temporary = self.answers / ".answer.tmp"
        temporary.write_text(json.dumps(answer))
        temporary.replace(self.answers / f"{card_id}.json")

    def card_files(self):
        return sorted(path.name for path in self.cards.iterdir())

    def closing_note(self, card_id=CARD_ID):
        return json.loads((self.done / f"{card_id}.json").read_bytes())


class StatusTests(PanelTestCase):
    def test_should_say_yes_with_the_mounts(self):
        self.assertEqual(self.ask("status").returncode, 0)

    def test_should_end_with_3_without_the_mounts(self):
        self.assertEqual(self.ask("status", panel=self.panel / "none").returncode, 3)

    def test_should_say_in_one_line_to_ask_in_the_terminal(self):
        line = self.ask("status", panel=self.panel / "none").stdout
        self.assertEqual(line, "owner-ask: this session has no owner panel; ask in the terminal.\n")

    def test_should_end_with_3_when_the_switch_is_off(self):
        self.switch_inbox(False)
        self.assertEqual(self.ask("status").returncode, 3)

    def test_should_take_a_missing_switch_as_on(self):
        (self.settings / "addons.json").write_text('{"format": 1}')
        self.assertEqual(self.ask("status").returncode, 0)

    def test_should_end_with_3_when_the_settings_cannot_be_read(self):
        (self.settings / "addons.json").write_text("{")
        self.assertEqual(self.ask("status").returncode, 3)

    def test_should_end_with_3_and_say_why_when_the_settings_file_cannot_be_opened(self):
        # A folder in its place: reading it fails for every user, also for root.
        (self.settings / "addons.json").mkdir()
        done = self.ask("status")
        self.assertEqual((done.returncode, done.stdout),
                         (3, "owner-ask: the settings of the owner panel cannot be read; ask in the terminal.\n"))


class SubmitTests(PanelTestCase):
    def submitted_id(self, **changes):
        done = self.ask("submit", stdin=self.fields(**changes))
        self.assertEqual(done.returncode, 0, done.stderr)
        return done.stdout.splitlines()[0]

    def written_card(self, card_id):
        return json.loads((self.cards / f"{card_id}.json").read_bytes())

    def test_should_write_the_card_under_the_printed_id(self):
        card_id = self.submitted_id()
        self.assertEqual(self.written_card(card_id)["id"], card_id)

    def test_should_set_the_format_and_the_time(self):
        card = self.written_card(self.submitted_id())
        self.assertEqual((card["format"], card["created"][:2]), (1, "20"))

    def test_should_leave_no_temporary_file(self):
        card_id = self.submitted_id()
        self.assertEqual(self.card_files(), [f"{card_id}.json"])

    def test_should_read_the_card_from_a_file(self):
        source = self.panel / "card.json"
        source.write_text(self.fields())
        self.assertEqual(self.ask("submit", str(source)).returncode, 0)

    def test_should_end_with_2_for_a_file_that_is_not_there(self):
        self.assertEqual(self.ask("submit", str(self.panel / "none.json")).returncode, 2)

    def test_should_print_both_ways_to_get_the_answer(self):
        output = self.ask("submit", stdin=self.fields()).stdout
        self.assertEqual(("owner-ask wait q-" in output, "owner-ask check" in output), (True, True))

    def test_should_say_that_a_stop_card_takes_no_answer(self):
        output = self.ask("submit", stdin=self.fields("card-stop")).stdout
        self.assertIn("takes no answer on the panel", output)

    def assert_refused(self, stdin, error):
        done = self.ask("submit", stdin=stdin)
        self.assertEqual((done.returncode, error in done.stderr, self.card_files()), (2, True, []), done.stderr)

    def test_should_refuse_input_that_sets_format(self):
        self.assert_refused(self.fields(format=1), "format: owner-ask sets this key")

    def test_should_refuse_input_that_sets_id(self):
        self.assert_refused(self.fields(id=CARD_ID), "id: owner-ask sets this key")

    def test_should_refuse_input_that_sets_created(self):
        self.assert_refused(self.fields(created="2026-12-24T12:05:12Z"), "created: owner-ask sets this key")

    def test_should_refuse_input_that_is_not_json(self):
        self.assert_refused("title: x", "not JSON")

    def test_should_name_every_error(self):
        done = self.ask("submit", stdin=self.fields(title="", wake="email"))
        self.assertEqual(("title:" in done.stderr, "wake:" in done.stderr), (True, True))

    def test_should_not_repeat_a_refused_value(self):
        done = self.ask("submit", stdin=self.fields(wake="s3cret-value"))
        self.assertNotIn("s3cret-value", done.stdout + done.stderr)

    def test_should_end_with_3_when_the_switch_is_off(self):
        self.switch_inbox(False)
        done = self.ask("submit", stdin=self.fields())
        self.assertEqual((done.returncode, self.card_files()), (3, []))

    def test_should_end_with_3_when_the_settings_file_cannot_be_opened(self):
        (self.settings / "addons.json").mkdir()
        done = self.ask("submit", stdin=self.fields())
        self.assertEqual((done.returncode, "cannot be read" in done.stderr, self.card_files()), (3, True, []),
                         done.stderr)

    def test_should_end_with_3_without_the_mounts(self):
        self.assertEqual(self.ask("submit", stdin=self.fields(), panel=self.panel / "none").returncode, 3)

    def fill(self, count):
        for number in range(count):
            (self.cards / f"q-20261224T120000Z-{number:08x}.json").write_text("{}")

    def test_should_take_the_hundredth_card(self):
        self.fill(99)
        self.assertEqual(self.ask("submit", stdin=self.fields()).returncode, 0)

    def test_should_refuse_the_card_after_a_hundred(self):
        self.fill(100)
        done = self.ask("submit", stdin=self.fields())
        self.assertEqual((done.returncode, len(self.card_files())), (3, 100))

    def test_should_make_the_request_folders_again(self):
        self.cards.rmdir()
        self.done.rmdir()
        self.submitted_id()
        self.assertEqual((self.cards.is_dir(), self.done.is_dir()), (True, True))


class WaitTests(PanelTestCase):
    def wait(self, timeout="0", card_id=CARD_ID):
        return self.ask("wait", card_id, "--timeout", timeout)

    def test_should_print_the_answer_as_the_contract_says(self):
        self.put_answer(self.put_card(), choice=1, choice_label="Keep the old format", text="and log it")
        self.assertEqual(self.wait().stdout,
                         f'Answer from the owner panel to card {CARD_ID} ("Which format for the saved files"):\n'
                         "  choice 1: Keep the old format\n"
                         "  text: and log it\n" + USE_OF_AN_ANSWER)

    def test_should_print_only_the_text_of_a_text_answer(self):
        self.put_answer(self.put_card("card-text"), text="Weekly spend")
        self.assertEqual(self.wait().stdout.splitlines()[1:3],
                         ["  text: Weekly spend", USE_OF_AN_ANSWER.splitlines()[0]])

    def test_should_print_seen_for_a_note(self):
        self.put_answer(self.put_card("card-note"), seen=True)
        self.assertEqual(self.wait().stdout.splitlines()[1], "  seen")

    def test_should_end_with_0_for_a_fitting_answer(self):
        self.put_answer(self.put_card())
        self.assertEqual(self.wait().returncode, 0)

    def test_should_write_the_closing_note(self):
        self.put_answer(self.put_card())
        self.wait()
        note = self.closing_note()
        self.assertEqual((note["format"], note["card"], note["reason"]), (1, CARD_ID, "taken"))

    def test_should_remove_the_card_that_was_answered(self):
        self.put_answer(self.put_card())
        self.wait()
        self.assertEqual(self.card_files(), [])

    def test_should_take_an_answer_that_comes_later(self):
        digest = self.put_card()
        process = self.start("wait", CARD_ID, "--timeout", "20")
        time.sleep(0.3)
        self.put_answer(digest)
        output, _ = process.communicate(timeout=PROCESS_TIMEOUT_SECONDS)
        self.assertEqual((process.returncode, "choice 1" in output), (0, True))

    def assert_ignored(self):
        done = self.wait("1")
        self.assertEqual((done.returncode, done.stdout.startswith("No answer in time"), self.card_files()),
                         (124, True, [f"{CARD_ID}.json"]), done.stdout)
        # Named once, however often the waiter looked.
        self.assertEqual(done.stderr.count("an answer that does not fit this card was ignored"), 1, done.stderr)

    def test_should_ignore_an_answer_with_another_digest(self):
        self.put_card()
        self.put_answer("0" * 64)
        self.assert_ignored()

    def test_should_ignore_an_answer_to_another_card(self):
        digest = self.put_card()
        self.put_answer(digest)
        answer = self.answers / f"{CARD_ID}.json"
        answer.write_text(answer.read_text().replace(CARD_ID, OTHER_ID))
        self.assert_ignored()

    def test_should_ignore_an_answer_that_does_not_fit_the_kind(self):
        self.put_answer(self.put_card("card-text"), seen=True)
        self.assert_ignored()

    def test_should_go_on_after_an_answer_that_does_not_fit(self):
        digest = self.put_card()
        self.put_answer("0" * 64)
        process = self.start("wait", CARD_ID, "--timeout", "20")
        self.assertIn("was ignored", process.stderr.readline())
        self.put_answer(digest)
        process.communicate(timeout=PROCESS_TIMEOUT_SECONDS)
        self.assertEqual(process.returncode, 0)

    def test_should_end_with_124_and_keep_the_card_at_the_timeout(self):
        self.put_card()
        done = self.wait("0")
        self.assertEqual((done.returncode, self.card_files()), (124, [f"{CARD_ID}.json"]))

    def test_should_end_with_5_for_a_card_that_is_not_there(self):
        self.assertEqual(self.wait().returncode, 5)

    def test_should_end_with_5_when_the_card_goes_while_it_waits(self):
        self.put_card()
        process = self.start("wait", CARD_ID, "--timeout", "20")
        time.sleep(0.3)
        (self.cards / f"{CARD_ID}.json").unlink()
        process.communicate(timeout=PROCESS_TIMEOUT_SECONDS)
        self.assertEqual(process.returncode, 5)

    def test_should_end_with_5_for_an_id_that_is_a_path(self):
        (self.panel / "requests" / "x.json").write_text("{}")
        self.assertEqual(self.wait(card_id="../x").returncode, 5)

    def test_should_end_with_3_without_the_mounts(self):
        self.assertEqual(self.ask("wait", CARD_ID, panel=self.panel / "none").returncode, 3)

    def test_should_take_an_answer_when_the_switch_is_off(self):
        self.put_answer(self.put_card())
        self.switch_inbox(False)
        self.assertEqual(self.wait().returncode, 0)


class CheckTests(PanelTestCase):
    def test_should_take_the_answered_cards_and_leave_the_open_ones(self):
        self.put_answer(self.put_card())
        self.put_card(card_id=OTHER_ID)
        done = self.ask("check")
        self.assertEqual((done.returncode, self.card_files()), (0, [f"{OTHER_ID}.json"]))

    def test_should_print_every_answer(self):
        self.put_answer(self.put_card())
        self.put_answer(self.put_card(card_id=OTHER_ID), card_id=OTHER_ID)
        self.assertEqual(self.ask("check").stdout.count("Answer from the owner panel"), 2)

    def test_should_end_with_0_when_nothing_is_answered(self):
        self.put_card()
        done = self.ask("check")
        self.assertEqual((done.returncode, done.stdout), (0, "No new answer from the owner panel.\n"))

    def test_should_keep_a_card_whose_answer_has_another_digest(self):
        self.put_card()
        self.put_answer("0" * 64)
        self.ask("check")
        self.assertEqual(self.card_files(), [f"{CARD_ID}.json"])

    def test_should_end_with_3_without_the_mounts(self):
        self.assertEqual(self.ask("check", panel=self.panel / "none").returncode, 3)


class CloseTests(PanelTestCase):
    def test_should_note_the_reason_and_remove_the_card(self):
        self.put_card()
        self.ask("close", CARD_ID, "--reason", "answered-in-chat")
        self.assertEqual((self.closing_note()["reason"], self.card_files()), ("answered-in-chat", []))

    def test_should_end_with_5_for_a_card_that_is_not_there(self):
        self.assertEqual(self.ask("close", CARD_ID, "--reason", "withdrawn").returncode, 5)

    def test_should_end_with_5_for_an_id_that_is_a_path(self):
        (self.panel / "requests" / "x.json").write_text("{}")
        done = self.ask("close", "../x", "--reason", "withdrawn")
        self.assertEqual((done.returncode, (self.panel / "requests" / "x.json").exists()), (5, True))

    def test_should_not_let_a_session_note_a_card_as_taken(self):
        self.put_card()
        done = self.ask("close", CARD_ID, "--reason", "taken")
        self.assertEqual((done.returncode, self.card_files()), (2, [f"{CARD_ID}.json"]))


class ListTests(PanelTestCase):
    def test_should_show_each_card_with_its_state_and_title(self):
        self.put_answer(self.put_card())
        self.put_card(card_id=OTHER_ID, title="Second")
        self.assertEqual(self.ask("list").stdout,
                         f"{CARD_ID}  answered  Which format for the saved files\n{OTHER_ID}  open  Second\n")

    def test_should_show_a_card_with_an_answer_that_does_not_fit_as_open(self):
        self.put_card()
        self.put_answer("0" * 64)
        self.assertIn("  open  ", self.ask("list").stdout)

    def test_should_say_that_there_is_no_card(self):
        done = self.ask("list")
        self.assertEqual((done.returncode, done.stdout), (0, "No open cards.\n"))


class CommandLineTests(PanelTestCase):
    def test_should_run_with_the_system_python_in_isolated_mode(self):
        self.assertEqual(OWNER_ASK.read_text().splitlines()[0], "#!/usr/bin/python3 -I")

    def test_should_be_executable(self):
        self.assertTrue(os.access(OWNER_ASK, os.X_OK))

    def test_should_say_that_the_panel_folder_option_is_for_tests(self):
        self.assertIn("for the tests only", self.ask("status", "--help").stdout)


if __name__ == "__main__":
    unittest.main()
