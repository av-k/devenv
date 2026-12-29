#!/usr/bin/env python3
"""Run with python3 tests/test_panel_host_run.py. The recorder that stands in front of a copied host command: what it
records, and that the command runs as it would without it. The commands run in a real bash, some on a pseudo-terminal.

A test waits on a pipe with a timeout for what it needs, and never for a time alone."""

import contextlib
import fcntl
import json
import os
from pathlib import Path
import pty
import resource
import select
import shlex
import shutil
import signal
import stat
import subprocess
import sys
import tempfile
import time
import unittest
from unittest import mock

REPOSITORY = Path(__file__).resolve().parent.parent
sys.dont_write_bytecode = True
sys.path.insert(0, str(REPOSITORY / "panel"))

from devenv_panel import cards, host_runs, own_files, safe_read, state  # noqa: E402
import panel_demo_state  # noqa: E402
from panel_demo_state import RECORDER, RECORDER_WORDS, FakeState  # noqa: E402

EXAMPLES = REPOSITORY / "tests" / "fixtures" / "panel"
CARD_ID = "q-20261224T120512Z-3fa9c1d2"
OTHER_ID = "q-20261224T120512Z-00000001"
DIGEST = "0" * 64
RUN_ID = "0123456789abcdef"
RECORD = {"format": 1, "card": CARD_ID, "card_sha256": DIGEST, "run": 1, "run_id": RUN_ID,
          "started": "2026-12-24T12:09:40Z"}
END = {"ended": "2026-12-24T12:10:00Z", "exit": 0}
WAIT_SECONDS = 30
SAID = "devenv-host-run: "
CTRL_C, CTRL_Z, CTRL_BACKSLASH = b"\x03", b"\x1a", b"\x1c"

# Runs the recorder after a change of its module `recorder`: the first argument is the code of the change.
CHANGED_RECORDER = """
import importlib.machinery, importlib.util, os, sys, time
loader = importlib.machinery.SourceFileLoader("recorder", sys.argv[1])
recorder = importlib.util.module_from_spec(importlib.util.spec_from_loader("recorder", loader))
loader.exec_module(recorder)
exec(sys.argv[2])
os._exit(recorder.main(sys.argv[3:]))
"""
# For CHANGED_RECORDER: says where it is on stdout, and goes on after a byte on stdin. With descriptors of its own: the
# recorder lets go of its input and output on the way.
PAUSE = """
here, go_on = os.dup(1), os.dup(0)
def pause():
    os.write(here, b"here\\n")
    os.read(go_on, 1)
"""


def read_until(descriptor, wanted):
    """Reads until `wanted` was there; b"" as `wanted`: to the end. Returns all that was read."""
    end = time.monotonic() + WAIT_SECONDS
    read = b""
    while not wanted or wanted not in read:
        if not select.select([descriptor], [], [], max(0, end - time.monotonic()))[0]:
            raise AssertionError(f"{wanted!r} did not come, only {read!r}")
        try:
            chunk = os.read(descriptor, 4096)
        except OSError:
            chunk = b""  # The end of a pseudo-terminal.
        if not chunk:
            if wanted:
                raise AssertionError(f"the end came before {wanted!r}, after {read!r}")
            break
        read += chunk
    return read


def wait_for_end(pid):
    """The exit code, or minus the number of the signal that ended the process, as in `subprocess`."""
    end = time.monotonic() + WAIT_SECONDS
    while True:
        ended, status = os.waitpid(pid, os.WNOHANG)
        if ended:
            return os.waitstatus_to_exitcode(status)
        if time.monotonic() >= end:
            raise AssertionError(f"the process {pid} did not end")
        time.sleep(0.01)


class Terminal:
    """A program on a pseudo-terminal, as the leader of a session of its own."""

    def __init__(self, test, command):
        self._ended, held = os.pipe()
        os.set_inheritable(held, True)
        self.pid, self.screen = pty.fork()
        if self.pid == 0:
            try:
                os.execvpe(command[0], command, {**os.environ, "LC_ALL": "C", "PS1": "$ ", "TERM": "dumb"})
            finally:
                os._exit(99)
        os.close(held)
        self._is_waited_for = False
        test.addCleanup(self._clean_up)

    def press(self, keys):
        os.write(self.screen, keys)

    def close_window(self):
        os.close(self.screen)
        self.screen = None

    def wait_for_all(self):
        """Until every process that the program left behind has ended too."""
        read_until(self._ended, b"")

    def exit_code(self):
        self.wait_for_all()
        self._is_waited_for = True
        return wait_for_end(self.pid)

    def _clean_up(self):
        if self.screen is not None:
            os.close(self.screen)
        os.close(self._ended)
        if not self._is_waited_for:
            with contextlib.suppress(OSError):
                os.killpg(self.pid, signal.SIGKILL)
            wait_for_end(self.pid)


class RecorderTestCase(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.state = FakeState(folder.name)
        self.session = self.state.start_session(connected=False)
        self.runs = self.session.folder / "runs"
        self.path = self.runs / f"{CARD_ID}.json"
        self.marker = self.state.root / "marker"
        self.digest = DIGEST

    def words(self, *command, recorder=RECORDER_WORDS):
        return [*recorder, str(self.runs / CARD_ID), self.digest, "--", *command]

    def changed(self, change):
        """The words of a recorder that ran this code first."""
        return [sys.executable, "-I", "-B", "-c", CHANGED_RECORDER, str(RECORDER), change]

    def run_words(self, words, **options):
        return subprocess.run(words, timeout=WAIT_SECONDS, **{"stdin": subprocess.DEVNULL, "capture_output": True,
                                                              "text": True, **options})

    def run_bash(self, script, recorder=RECORDER_WORDS, **options):
        return self.run_words(self.words("bash", "-c", script, recorder=recorder), **options)

    def start(self, words, **options):
        """A recorder with pipes, as the leader of a process group."""
        process = subprocess.Popen(words, stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=subprocess.PIPE,
                                   start_new_session=True, **options)

        def clean_up():
            with contextlib.suppress(OSError):
                os.killpg(process.pid, signal.SIGKILL)
            process.communicate(timeout=WAIT_SECONDS)
        self.addCleanup(clean_up)
        return process

    def record(self):
        return json.loads(self.path.read_bytes())

    def put_record(self, **changes):
        self.runs.mkdir(0o700, exist_ok=True)
        self.path.write_text(json.dumps({**RECORD, **changes}))

    def put_card(self, name="card-host-run", **changes):
        """Returns the card, and the recorder gets its digest."""
        card = {**json.loads((EXAMPLES / f"{name}.json").read_bytes()), "id": CARD_ID, **changes}
        raw = json.dumps(card).encode()
        (self.session.cards / f"{CARD_ID}.json").write_bytes(raw)
        self.digest = cards.card_digest(raw)
        return card

    def shown_state(self):
        folder = os.open(self.runs, os.O_RDONLY)
        with own_files.opened(folder):
            return host_runs.read_run(folder, CARD_ID)[0]

    def hold(self, name, kind=fcntl.LOCK_EX):
        """Holds a lock beside the record, and returns the descriptor."""
        self.runs.mkdir(0o700, exist_ok=True)
        lock = os.open(self.runs / f"{CARD_ID}.{name}", os.O_RDWR | os.O_CREAT, 0o600)
        fcntl.flock(lock, kind | fcntl.LOCK_NB)
        return lock


class RecordedRunTest(RecorderTestCase):
    def test_should_record_the_start_before_the_command_begins(self):
        run = self.run_words(self.words("cat", str(self.path)))
        record = json.loads(run.stdout)
        self.assertEqual(sorted(record), ["card", "card_sha256", "format", "run", "run_id", "started"])

    def test_should_show_the_run_as_started_while_the_command_runs(self):
        process = self.start(self.words("bash", "-c", "echo ready; read -r line"))
        read_until(process.stdout.fileno(), b"ready")
        self.assertEqual(self.shown_state(), "started")

    def test_should_record_and_return_the_exit_code(self):
        for code in (0, 3, 255):
            with self.subTest(code=code):
                run = self.run_bash(f"exit {code}")
                self.assertEqual((run.returncode, run.stderr, self.record()["exit"]), (code, "", code))

    def test_should_record_128_and_the_number_of_the_signal_that_ended_the_command(self):
        for number in (signal.SIGTERM, signal.SIGINT, signal.SIGKILL):
            with self.subTest(number=number):
                # What runs the tests can ignore this one.
                self.run_bash(f"kill -{number:d} $$", preexec_fn=lambda: signal.signal(signal.SIGINT, signal.SIG_DFL))
                self.assertEqual(self.record()["exit"], 128 + number)

    def test_should_write_a_record_that_the_panel_takes(self):
        self.put_card()
        self.run_bash("exit 3")
        record, errors = host_runs.validate_record(self.record())
        self.assertEqual((errors, record["card"], record["card_sha256"]), ([], CARD_ID, self.digest))

    def test_should_end_with_127_for_a_program_that_is_not_there(self):
        run = self.run_words(self.words("no-such-program-here"))
        self.assertEqual((run.returncode, run.stderr.count("\n"), self.record()["exit"]), (127, 1, 127))

    def test_should_end_with_126_for_a_program_that_cannot_be_run(self):
        self.marker.write_text("text")
        run = self.run_words(self.words(str(self.marker)))
        self.assertEqual((run.returncode, run.stderr.count("\n"), self.record()["exit"]), (126, 1, 126))

    def test_should_count_the_runs_of_a_card(self):
        self.run_bash("exit 1")
        first = self.record()
        self.run_bash("exit 2")
        second = self.record()
        self.assertEqual((first["run"], second["run"], second["exit"]), (1, 2, 2))
        self.assertNotEqual(first["run_id"], second["run_id"])

    def test_should_leave_no_end_of_the_run_before_when_a_run_starts(self):
        self.run_bash("exit 1")
        run = self.run_words(self.words("cat", str(self.path)))
        self.assertNotIn("ended", json.loads(run.stdout))

    def test_should_count_from_one_after_a_record_that_cannot_be_used(self):
        self.put_record(run=True)
        self.run_bash("exit 0")
        self.assertEqual(self.record()["run"], 1)

    def test_should_not_count_over_the_highest_number(self):
        self.put_record(run=host_runs.MAX_RUN_NUMBER)
        self.run_bash("exit 0")
        self.assertEqual(self.record()["run"], host_runs.MAX_RUN_NUMBER)

    def test_should_keep_the_record_for_the_owner_alone_under_any_umask(self):
        self.run_bash("exit 0", preexec_fn=lambda: os.umask(0))
        modes = [stat.S_IMODE(path.stat().st_mode) for path in (self.runs, *sorted(self.runs.iterdir()))]
        self.assertEqual(modes, [0o700, 0o600, 0o600, 0o600])

    def test_should_leave_only_the_record_and_its_two_locks(self):
        self.run_bash("exit 0")
        self.assertEqual(sorted(os.listdir(self.runs)), [f"{CARD_ID}.{end}" for end in ("alive", "json", "lock")])


class CardTextsTest(RecorderTestCase):
    def texts(self):
        self.run_bash("exit 0")
        return {key: value for key, value in self.record().items() if key in ("title", "script")}

    def test_should_copy_the_title_and_the_script_of_the_card(self):
        card = self.put_card()
        self.assertEqual(self.texts(), {"title": card["title"], "script": card["script"]})

    def test_should_copy_nothing_of_a_card_that_changed_after_the_copy(self):
        self.put_card()
        copied = self.digest
        self.put_card(title="Another script")
        self.digest = copied
        self.assertEqual(self.texts(), {})

    def test_should_copy_nothing_when_the_card_is_gone(self):
        self.assertEqual(self.texts(), {})

    def test_should_copy_nothing_of_a_card_that_is_a_link(self):
        self.put_card()
        path = self.session.cards / f"{CARD_ID}.json"
        path.rename(self.state.root / "outside")
        path.symlink_to(self.state.root / "outside")
        self.assertEqual(self.texts(), {})

    def test_should_copy_nothing_of_a_card_that_is_not_valid(self):
        self.put_card(script="../run.sh")
        self.assertEqual(self.texts(), {})

    def test_should_copy_nothing_of_a_card_of_another_kind(self):
        self.put_card("card-stop")
        self.assertEqual(self.texts(), {})

    def test_should_keep_the_longest_texts_below_the_bound_of_the_reader(self):
        script = "s" * (cards.MAX_SCRIPT_CHARS - 3) + ".sh"
        for character in ("\U0001f600", '"'):
            with self.subTest(character=character):
                self.put_card(title=character * cards.MAX_TITLE_CHARS, script=script)
                self.assertEqual(self.texts()["script"], script)
                self.assertEqual(self.shown_state(), "ended")


class SecondRunTest(RecorderTestCase):
    def start_first(self):
        """A run that ends after a line on its stdin."""
        first = self.start(self.words("bash", "-c", "echo ready; read -r line; exit 4"))
        read_until(first.stdout.fileno(), b"ready")
        return first

    def test_should_refuse_a_second_run_while_the_first_one_runs(self):
        self.start_first()
        run = self.run_words(self.words("touch", str(self.marker)))
        self.assertEqual((run.returncode, self.marker.exists()), (125, False))
        self.assertEqual(run.stderr, f"{SAID}the command of this card still runs; nothing was started\n")

    def test_should_leave_the_record_of_the_first_run_alone(self):
        first = self.start_first()
        before = self.path.read_bytes()
        self.run_bash("exit 0")
        self.assertEqual(self.path.read_bytes(), before)
        first.communicate(b"\n", timeout=WAIT_SECONDS)
        self.assertEqual((self.record()["run"], self.record()["exit"]), (1, 4))

    def test_should_run_another_card_meanwhile(self):
        self.start_first()
        run = self.run_words([*RECORDER_WORDS, str(self.runs / OTHER_ID), DIGEST, "--", "bash", "-c", "exit 5"])
        self.assertEqual(run.returncode, 5)

    def test_should_not_keep_the_locks_for_a_program_that_the_command_leaves_behind(self):
        first = self.start(self.words("bash", "-c", "sleep 60 >&- 2>&- & exit 0"))
        first.wait(timeout=WAIT_SECONDS)
        self.assertEqual(self.run_bash("exit 6").returncode, 6)

    def test_should_try_again_while_the_panel_tests_the_other_lock(self):
        held = self.hold("alive", fcntl.LOCK_SH)
        process = self.start(self.words("bash", "-c", "exit 7", recorder=self.changed(
            PAUSE + "recorder.ALIVE_SECONDS = 600\nrecorder.time.sleep = lambda seconds: pause()")))
        read_until(process.stdout.fileno(), b"here")
        os.close(held)
        _, said = process.communicate(b"\n" * 100, timeout=WAIT_SECONDS)
        self.assertEqual((process.returncode, said, self.record()["exit"]), (7, b"", 7))

    def test_should_run_without_a_record_when_the_other_lock_stays_held(self):
        self.hold("alive", fcntl.LOCK_SH)
        run = self.run_bash("exit 7", recorder=self.changed("recorder.ALIVE_SECONDS = 0"))
        self.assertEqual((run.returncode, run.stderr.count("\n"), self.path.exists()), (7, 1, False))


class RefusedArgumentsTest(RecorderTestCase):
    def assert_nothing_runs(self, words, **options):
        run = self.run_words(words, **options)
        self.assertEqual((run.returncode, run.stdout, run.stderr.count("\n"), self.marker.exists()),
                         (125, "", 1, False), run.stderr)
        self.assertTrue(run.stderr.endswith("; nothing was started\n"))

    def test_should_run_nothing_for_wrong_arguments(self):
        record, touch = str(self.runs / CARD_ID), ("touch", str(self.marker))
        for arguments in ((), (record,), (record, DIGEST), (record, DIGEST, "--"), (record, DIGEST, *touch),
                          ("--", record, DIGEST, *touch), (record, DIGEST[1:], "--", *touch),
                          (record, DIGEST[1:] + "G", "--", *touch), (record, DIGEST + "\n", "--", *touch)):
            with self.subTest(arguments=arguments):
                self.assert_nothing_runs([*RECORDER_WORDS, *arguments])

    def test_should_run_nothing_for_a_path_that_the_panel_does_not_make(self):
        session = self.session.folder
        shutil.copytree(session, session.parent / "other")
        elsewhere = self.state.root / "elsewhere"
        shutil.copytree(session, elsewhere / session.name)
        for path in (f"{self.runs}/{CARD_ID}.json", f"{self.runs}/../runs/{CARD_ID}", f"{session}/answers/{CARD_ID}",
                     f"{session.parent}/other/runs/{CARD_ID}", f"{elsewhere}/{session.name}/runs/{CARD_ID}",
                     f"sessions/{session.name}/runs/{CARD_ID}", f"{self.runs}//{CARD_ID}", "", "/"):
            with self.subTest(path=path):
                self.assert_nothing_runs([*RECORDER_WORDS, path, DIGEST, "--", "touch", str(self.marker)],
                                         cwd=session.parent.parent)

    def assert_folder_is_refused(self):
        self.assert_nothing_runs(self.words("touch", str(self.marker)))
        self.assertFalse(self.runs.exists())

    def test_should_run_nothing_without_the_folder_of_the_session(self):
        shutil.rmtree(self.session.folder)
        self.assert_folder_is_refused()

    def test_should_run_nothing_when_the_folder_of_the_session_is_a_link(self):
        real = self.state.root / "real"
        self.session.folder.rename(real)
        self.session.folder.symlink_to(real)
        self.assert_folder_is_refused()

    def test_should_run_nothing_without_the_requests_or_the_answers(self):
        for folder in (self.session.answers, self.session.requests):
            with self.subTest(folder=folder.name):
                moved = folder.rename(self.state.root / folder.name)
                self.assert_folder_is_refused()
                folder.symlink_to(moved)
                self.assert_folder_is_refused()
                folder.unlink()
                moved.rename(folder)

    def test_should_run_nothing_in_the_folder_of_another_user(self):
        words = self.words("touch", str(self.marker), recorder=self.changed(
            f"recorder.os.geteuid = lambda: {os.geteuid() + 1}"))
        self.assert_nothing_runs(words)


class NoRecordTest(RecorderTestCase):
    """What stops the record and must not stop the command."""

    def assert_runs_with_a_warning(self, **options):
        run = self.run_bash("echo out; exit 9", **options)
        self.assertEqual((run.returncode, run.stdout, run.stderr.count("\n")), (9, "out\n", 1), run.stderr)
        self.assertTrue(run.stderr.startswith(f"{SAID}this run is not recorded"), run.stderr)

    def test_should_run_the_command_when_the_folder_of_the_records_cannot_be_made(self):
        for make in (self.runs.touch, lambda: self.runs.symlink_to(self.state.root)):
            make()
            self.assert_runs_with_a_warning()
            self.runs.unlink()

    @unittest.skipIf(os.geteuid() == 0, "root can write everywhere")
    def test_should_run_the_command_when_the_folder_of_the_records_is_closed(self):
        self.runs.mkdir(0o500)
        self.assert_runs_with_a_warning()

    def test_should_run_the_command_when_a_lock_cannot_be_opened(self):
        self.runs.mkdir(0o700)
        for name in ("lock", "alive"):
            with self.subTest(name=name):
                link = self.runs / f"{CARD_ID}.{name}"
                link.symlink_to(self.marker)
                self.assert_runs_with_a_warning()
                self.assertFalse(self.marker.exists())
                link.unlink()

    def test_should_run_the_command_when_the_start_cannot_be_written(self):
        self.path.mkdir(0o700, parents=True)
        self.assert_runs_with_a_warning()

    def test_should_run_the_command_after_an_error_that_nobody_thought_of(self):
        for name in ("first_values", "now"):
            with self.subTest(name=name):
                self.assert_runs_with_a_warning(recorder=self.changed(f"recorder.{name} = None"))

    def test_should_not_show_the_run_before_as_running_when_the_start_is_not_recorded(self):
        for name in ("first_values", "Record._write"):
            with self.subTest(name=name):
                self.put_record()
                process = self.start(self.words("bash", "-c", "echo ready; read -r line",
                                                recorder=self.changed(f"recorder.{name} = None")))
                read_until(process.stdout.fileno(), b"ready")
                self.assertEqual(self.shown_state(), "no-end")
                process.communicate(b"\n", timeout=WAIT_SECONDS)

    def test_should_return_the_code_when_the_end_cannot_be_written(self):
        run = self.run_bash(f"rm {shlex.quote(str(self.path))} && mkdir {shlex.quote(str(self.path))}; exit 9")
        self.assertEqual((run.returncode, run.stderr.count("\n"), self.path.is_dir()), (9, 1, True))

    def test_should_return_the_code_when_the_disk_is_full_at_the_end(self):
        full = ("write = recorder.own_files.write_replacing\n"
                "def write_replacing(folder, name, value):\n"
                "    if 'ended' in value: raise OSError(28, 'No space left on device')\n"
                "    write(folder, name, value)\n"
                "recorder.own_files.write_replacing = write_replacing\n")
        run = self.run_bash("exit 9", recorder=self.changed(full))
        self.assertEqual((run.returncode, run.stderr),
                         (9, f"{SAID}the end of this run is not recorded: No space left on device\n"))
        self.assertEqual(self.shown_state(), "no-end")

    def test_should_leave_a_record_of_another_run_alone(self):
        self.put_record(run_id="f" * 16)
        other = self.state.root / "other.json"
        self.path.rename(other)
        run = self.run_words(self.words("cp", str(other), str(self.path)))
        self.assertEqual((run.returncode, run.stderr.count("\n"), self.path.read_bytes()), (0, 1, other.read_bytes()))

    def test_should_not_bring_back_a_record_that_was_removed(self):
        run = self.run_words(self.words("rm", str(self.path)))
        self.assertEqual((run.returncode, run.stderr.count("\n"), self.path.exists()), (0, 1, False))


class SameCommandTest(RecorderTestCase):
    """The command gets what it would get without the recorder."""

    def test_should_pass_the_input_on(self):
        self.assertEqual(self.run_words(self.words("cat"), stdin=None, input="line\n").stdout, "line\n")

    def test_should_let_a_feeder_see_that_the_command_closed_its_input(self):
        process = self.start(self.words("bash", "-c", "exec <&-; echo closed; exec sleep 60"))
        read_until(process.stdout.fileno(), b"closed")
        with self.assertRaises(BrokenPipeError):
            os.write(process.stdin.fileno(), b"more\n")

    def test_should_let_a_reader_see_that_the_command_closed_its_output(self):
        process = self.start(self.words("bash", "-c", "exec >&-; exec sleep 60"))
        self.assertEqual(read_until(process.stdout.fileno(), b""), b"")

    def test_should_pass_the_words_of_the_command_on_as_they_are(self):
        given = ["a b", "", "$(x)", "it's", "!", "--"]
        run = self.run_words(self.words("printf", "%s\n", *given))
        self.assertEqual(run.stdout.split("\n")[:-1], given)

    def test_should_keep_the_directory_of_the_owner(self):
        folder = str(self.state.workspace.resolve())
        self.assertEqual(self.run_words(self.words("pwd", "-P"), cwd=folder).stdout, folder + "\n")

    def test_should_keep_the_umask(self):
        run = self.run_bash("umask", preexec_fn=lambda: os.umask(0o027))
        self.assertEqual(run.stdout, "0027\n")

    def test_should_keep_the_process_group(self):
        process = self.start(self.words(sys.executable, "-c", "import os; print(os.getpgrp())"))
        self.assertEqual(int(process.communicate(timeout=WAIT_SECONDS)[0]), process.pid)

    def test_should_pass_on_another_open_stream(self):
        self.marker.write_text("from seven")
        words = shlex.join(self.words("bash", "-c", "cat <&7"))
        self.assertEqual(self.run_words(["bash", "-c", f"{words} 7<{shlex.quote(str(self.marker))}"]).stdout,
                         "from seven")

    @unittest.skipUnless(os.path.exists("/proc/self/environ"), "only this file tells what Python changed")
    def test_should_not_add_the_locale_that_python_sets_for_itself(self):
        for given in ({}, {"LC_CTYPE": "POSIX"}):
            with self.subTest(given=given):
                environment = {"PATH": os.environ["PATH"], **given}
                printed = self.run_words(self.words("env"), env=environment).stdout.splitlines()
                self.assertEqual(sorted(printed), sorted(f"{key}={value}" for key, value in environment.items()))

    @unittest.skipUnless(sys.platform == "linux", "reads /proc")
    def test_should_ignore_no_signal_in_the_command_that_the_shell_does_not_ignore(self):
        command = ["grep", "SigIgn", "/proc/self/status"]
        for ignored in ((), (signal.SIGHUP,), (signal.SIGINT, signal.SIGCHLD)):
            with self.subTest(ignored=ignored):
                # What runs the tests can ignore signals too, so the command without the recorder is the measure.
                plain, recorded = (self.run_words(words, preexec_fn=lambda: [
                    signal.signal(number, signal.SIG_IGN) for number in ignored]).stdout
                    for words in (command, self.words(*command)))
                self.assertEqual(recorded, plain)

    def test_should_know_the_exit_code_when_the_shell_ignores_ended_children(self):
        run = self.run_bash("exit 3", preexec_fn=lambda: signal.signal(signal.SIGCHLD, signal.SIG_IGN))
        self.assertEqual((run.returncode, self.record()["exit"]), (3, 3))

    def run_with_closed_streams(self, *command, recorder=RECORDER_WORDS):
        return self.run_words(["bash", "-c", '"$@" <&- >&- 2>&-', "bash", *self.words(*command, recorder=recorder)])

    def test_should_give_no_file_of_the_record_the_number_of_a_closed_stream(self):
        self.run_with_closed_streams("true", recorder=self.changed(
            "opener = recorder.open_lock\n"
            "def open_lock(runs, name):\n"
            "    lock = opener(runs, name)\n"
            f"    with open({str(self.marker)!r}, 'a') as stream:\n"
            "        stream.write(f'{runs} {lock} ')\n"
            "    return lock\n"
            "recorder.open_lock = open_lock\n"))
        numbers = [int(number) for number in self.marker.read_text().split()]
        self.assertEqual((len(numbers), [number for number in numbers if number < 3]), (4, []))

    def test_should_write_no_message_into_a_file_of_the_record_when_the_streams_are_closed(self):
        self.assertEqual(self.run_with_closed_streams("no-such-program-here").returncode, 127)
        self.assertEqual(self.record()["exit"], 127)
        self.assertEqual([(self.runs / f"{CARD_ID}.{name}").read_bytes() for name in ("lock", "alive")], [b"", b""])

    @unittest.skipUnless(sys.platform == "linux", "reads /proc")
    def test_should_leave_a_closed_stream_closed_for_the_command(self):
        self.run_with_closed_streams("bash", "-c", f"ls /proc/$$/fd >{shlex.quote(str(self.marker))}; exit")
        self.assertEqual(self.marker.read_text(), "")

    def assert_codes_without_a_reader(self, writer):
        """With a warning before the command starts, and with a message about a command that cannot be started."""
        self.runs.touch()
        self.marker.write_text("text")
        for command, code in ((("bash", "-c", "exit 9"), 9), (("no-such-program-here",), 127),
                              ((str(self.marker),), 126)):
            with self.subTest(command=command):
                run = subprocess.run(self.words(*command), stderr=writer, timeout=WAIT_SECONDS)
                self.assertEqual(run.returncode, code)

    def test_should_return_the_code_when_the_reader_of_its_messages_is_gone(self):
        reader, writer = os.pipe()
        os.close(reader)
        with own_files.opened(writer):
            self.assert_codes_without_a_reader(writer)

    def test_should_return_the_code_when_its_messages_go_into_a_full_pipe(self):
        reader, writer = os.pipe()
        with own_files.opened(reader), own_files.opened(writer):
            os.set_blocking(writer, False)
            for size in (4096, 1):
                with contextlib.suppress(BlockingIOError):
                    while True:
                        os.write(writer, b"x" * size)
            os.set_blocking(writer, True)
            self.assert_codes_without_a_reader(writer)

    def test_should_need_only_its_own_modules_and_leave_no_cache_in_the_clone(self):
        clone = self.state.root / "clone"
        (clone / "devenv_panel").mkdir(parents=True)
        shutil.copy(RECORDER, clone)
        for name in ("__init__", "cards", "host_runs", "own_files", "safe_read"):
            shutil.copy(RECORDER.parent / "devenv_panel" / f"{name}.py", clone / "devenv_panel")
        run = self.run_bash("exit 3", recorder=(sys.executable, "-I", str(clone / RECORDER.name)))
        self.assertEqual((run.returncode, run.stderr, list(clone.rglob("__pycache__"))), (3, "", []))


class EndBySignalTest(RecorderTestCase):
    """The recorder ends by the signal that ended the command."""

    def test_should_end_by_the_signal_that_ended_the_command(self):
        for number in (signal.SIGTERM, signal.SIGINT, signal.SIGKILL):
            with self.subTest(number=number):
                run = self.run_bash(f"kill -{number:d} $$",
                                    preexec_fn=lambda: signal.signal(signal.SIGINT, signal.SIG_DFL))
                self.assertEqual((run.returncode, run.stderr), (-number, ""))

    def test_should_end_by_a_signal_that_the_shell_blocks(self):
        command = ("import os, signal; signal.pthread_sigmask(signal.SIG_SETMASK, []); "
                   "os.kill(os.getpid(), signal.SIGTERM)")
        run = self.run_words(self.words(sys.executable, "-c", command),
                             preexec_fn=lambda: signal.pthread_sigmask(signal.SIG_BLOCK, [signal.SIGTERM]))
        self.assertEqual(run.returncode, -signal.SIGTERM)

    def test_should_exit_with_128_and_the_number_when_the_signal_does_not_end_it(self):
        run = self.run_bash("kill -TERM $$", recorder=self.changed("recorder.os.kill = lambda *_: None"))
        self.assertEqual(run.returncode, 143)

    @unittest.skipIf(resource.getrlimit(resource.RLIMIT_CORE)[1] == 0, "no program can leave a core file here")
    def test_should_leave_no_core_file_of_its_own(self):
        most = resource.getrlimit(resource.RLIMIT_CORE)[1]
        self.run_bash("kill -TERM $$", preexec_fn=lambda: resource.setrlimit(resource.RLIMIT_CORE, (most, most)),
                      recorder=self.changed(
                          "def kill(*_):\n"
                          f"    with open({str(self.marker)!r}, 'w') as stream:\n"
                          "        stream.write(str(recorder.resource.getrlimit(recorder.resource.RLIMIT_CORE)[0]))\n"
                          "recorder.os.kill = kill\n"))
        self.assertEqual(self.marker.read_text(), "0")

    @unittest.skipUnless(sys.platform == "linux", "only Linux has the call that switches a core off")
    def test_should_switch_its_own_core_off_before_it_ends_by_the_signal(self):
        self.run_bash("kill -TERM $$", recorder=self.changed(
            "import ctypes\n"
            "def kill(*_):\n"
            f"    with open({str(self.marker)!r}, 'w') as stream:\n"
            # prctl(2): 3 is PR_GET_DUMPABLE.
            "        stream.write(str(ctypes.CDLL(None).prctl(3)))\n"
            "recorder.os.kill = kill\n"))
        self.assertEqual(self.marker.read_text(), "0")

    @unittest.skipUnless(sys.platform == "linux", "only Linux has the call that switches a core off")
    def test_should_hand_no_core_of_its_own_to_the_system(self):
        # The command switches its own core off, so that only one of the recorder could be seen.
        command = ("import ctypes, os, signal; ctypes.CDLL(None).prctl(4, *[ctypes.c_ulong(0)] * 4); "
                   "signal.signal(signal.SIGQUIT, signal.SIG_DFL); "
                   "signal.pthread_sigmask(signal.SIG_UNBLOCK, [signal.SIGQUIT]); "
                   "os.kill(os.getpid(), signal.SIGQUIT)")
        process = subprocess.Popen(self.words(sys.executable, "-c", command), stdin=subprocess.DEVNULL,
                                   stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
        self.addCleanup(process.kill)
        status = self.wait_status(process)
        self.assertEqual((os.WTERMSIG(status), os.WCOREDUMP(status)), (signal.SIGQUIT, False))

    def wait_status(self, process):
        """The status as the system gives it: it also tells whether a core was written."""
        end = time.monotonic() + WAIT_SECONDS
        while time.monotonic() < end:
            ended, status = os.waitpid(process.pid, os.WNOHANG)
            if ended:
                # Popen must not wait for it again.
                process.returncode = -os.WTERMSIG(status) if os.WIFSIGNALED(status) else os.WEXITSTATUS(status)
                return status
            time.sleep(0.01)
        self.fail("the recorder did not end in time")

    def test_should_not_let_a_shell_go_on_with_its_next_command_after_ctrl_c(self):
        command = ["bash", "-c", "echo ready; exec sleep 60"]
        # First without the recorder: that is the measure.
        for words in (command, self.words(*command)):
            with self.subTest(words=words):
                terminal = Terminal(self, ["bash", "-c", f"{shlex.join(words)}; echo went on"])
                read_until(terminal.screen, b"ready")
                terminal.press(CTRL_C)
                self.assertNotIn(b"went on", read_until(terminal.screen, b""))
        self.assertEqual(self.record()["exit"], 130)


class SignalTest(RecorderTestCase):
    def test_should_record_130_after_ctrl_c(self):
        terminal = Terminal(self, self.words("bash", "-c", "echo ready; exec sleep 60"))
        read_until(terminal.screen, b"ready")
        terminal.press(CTRL_C)
        self.assertEqual((terminal.exit_code(), self.record()["exit"]), (-signal.SIGINT, 130))

    def test_should_record_131_after_ctrl_backslash(self):
        # Not a bash, which ignores this signal itself. The command switches its own core off: else each run of this
        # test hands a core to the program of `core_pattern`, where the system has one.
        terminal = Terminal(self, self.words(sys.executable, "-c", (
            "import ctypes, resource, time; resource.setrlimit(resource.RLIMIT_CORE, (0, 0)); "
            "getattr(ctypes.CDLL(None), 'prctl', lambda *_: 0)(4, *[ctypes.c_ulong(0)] * 4); "
            "print('ready', flush=True); time.sleep(60)")))
        read_until(terminal.screen, b"ready")
        terminal.press(CTRL_BACKSLASH)
        self.assertEqual((terminal.exit_code(), self.record()["exit"]), (-signal.SIGQUIT, 131))

    def test_should_wait_for_a_command_that_ends_in_its_own_way_after_ctrl_c(self):
        terminal = Terminal(self, self.words("bash", "-c", "trap 'echo tidy; read -r line; exit 7' INT; echo ready; "
                                                           "read -r line; read -r line"))
        read_until(terminal.screen, b"ready")
        terminal.press(CTRL_C)
        read_until(terminal.screen, b"tidy")
        self.assertEqual(self.shown_state(), "started")
        terminal.press(b"\n\n")
        self.assertEqual((terminal.exit_code(), self.record()["exit"]), (7, 7))

    def test_should_stop_and_go_on_with_the_command_in_a_shell(self):
        # The shell repeats the command. So each word that the test waits for stands there in two parts.
        # A print in the signal handler could meet the print of the command itself, which Python refuses.
        command = ("import os, signal, time; signal.signal(signal.SIGINT, signal.SIG_DFL); "
                   "signal.signal(signal.SIGCONT, lambda *_: os.write(1, b'go' + b'es on')); "
                   "print('rea' + 'dy', flush=True); time.sleep(60)")
        terminal = Terminal(self, ["bash", "--norc", "--noprofile", "-i"])
        terminal.press(shlex.join(self.words(sys.executable, "-c", command)).encode() + b"\n")
        read_until(terminal.screen, b"ready")
        terminal.press(CTRL_Z)
        read_until(terminal.screen, b"Stopped")
        self.assertEqual(self.shown_state(), "started")
        terminal.press(b"fg\n")
        read_until(terminal.screen, b"goes on")
        terminal.press(CTRL_C)
        read_until(terminal.screen, b"$ ")
        terminal.press(b"echo code=$?\n")
        read_until(terminal.screen, b"code=130")
        self.assertEqual(self.record()["exit"], 130)

    def test_should_record_129_when_the_terminal_is_closed(self):
        # The shell is the leader of the session. It ends by the signal, and the system tells the group of the command.
        words = shlex.join(self.words("bash", "-c", "echo ready; exec sleep 60"))
        terminal = Terminal(self, ["bash", "-c", f"{words}; exit"])
        read_until(terminal.screen, b"ready")
        terminal.close_window()
        terminal.wait_for_all()
        self.assertEqual(self.record()["exit"], 129)

    def test_should_go_on_when_the_shell_ignores_the_end_of_the_terminal(self):
        process = self.start(self.words("bash", "-c", "echo ready; read -r line; exit 8"),
                             preexec_fn=lambda: signal.signal(signal.SIGHUP, signal.SIG_IGN))
        read_until(process.stdout.fileno(), b"ready")
        os.killpg(process.pid, signal.SIGHUP)
        process.communicate(b"\n", timeout=WAIT_SECONDS)
        self.assertEqual((process.returncode, self.record()["exit"]), (8, 8))

    def test_should_die_of_term_without_an_end_and_leave_the_command_alone(self):
        process = self.start(self.words("bash", "-c", "echo ready; read -r line; echo went on"))
        read_until(process.stdout.fileno(), b"ready")
        process.terminate()
        self.assertEqual(process.wait(timeout=WAIT_SECONDS), -signal.SIGTERM)
        self.assertEqual((self.shown_state(), "ended" in self.record()), ("no-end", False))
        process.stdin.write(b"\n")
        process.stdin.flush()
        read_until(process.stdout.fileno(), b"went on")

    def start_paused(self, change):
        """A recorder that waits in `pause()` before its command starts."""
        process = self.start(self.words("touch", str(self.marker), recorder=self.changed(PAUSE + change)))
        read_until(process.stdout.fileno(), b"here")
        return process

    PAUSE_BEFORE_THE_START_IS_RECORDED = (
        "write = recorder.Record.write_start\n"
        "recorder.Record.write_start = lambda record: pause() or write(record)\n")

    def test_should_run_nothing_after_ctrl_c_during_the_preparation(self):
        self.put_record(**END)
        before = self.path.read_bytes()
        process = self.start_paused("first = recorder.first_values\n"
                                    "recorder.first_values = lambda *given: pause() or first(*given)\n")
        os.killpg(process.pid, signal.SIGINT)
        _, said = process.communicate(b"\n", timeout=WAIT_SECONDS)
        self.assertEqual((process.returncode, said, self.marker.exists()), (-signal.SIGINT, b"", False))
        self.assertEqual(self.path.read_bytes(), before)

    def test_should_run_nothing_after_ctrl_c_while_the_start_is_recorded(self):
        process = self.start_paused(self.PAUSE_BEFORE_THE_START_IS_RECORDED)
        os.killpg(process.pid, signal.SIGINT)
        process.communicate(b"\n", timeout=WAIT_SECONDS)
        self.assertEqual((process.returncode, self.record()["exit"], self.marker.exists()),
                         (-signal.SIGINT, 130, False))

    def test_should_run_nothing_when_the_recorder_is_killed_before_the_start(self):
        process = self.start_paused(self.PAUSE_BEFORE_THE_START_IS_RECORDED)
        process.kill()
        # To the end of the stream: the waiting child has it too.
        process.communicate(timeout=WAIT_SECONDS)
        self.assertFalse(self.marker.exists())


class CopiedCommandTest(RecorderTestCase):
    """The text of the panel, pasted into a shell."""

    def setUp(self):
        super().setUp()
        self.workspace = self.state.root / "it's a $(shop)!"
        script = self.workspace / "docs" / "run.sh"
        script.parent.mkdir(parents=True)
        script.write_text('echo "in ${PWD##*/}"\nexit 3\n')
        self.put_card(script="docs/run.sh")
        self.panel = state.Panel(str(self.state.folder), str(self.workspace), units=(), recorder=RECORDER_WORDS,
                                 host_run="cd {workspace} && bash {script}")

    def entry(self):
        return self.panel.read_state()["cards"][0]

    def test_should_run_the_script_and_give_its_result_to_the_panel(self):
        for shell in ("bash", "sh"):
            with self.subTest(shell=shell):
                run = self.run_words([shell, "-c", self.entry()["host_command"]], cwd="/")
                self.assertEqual((run.returncode, run.stdout, run.stderr), (3, "in it's a $(shop)!\n", ""))
                shown = self.entry()["run"]
                self.assertEqual((shown["state"], shown["exit"], shown["same_card"]), ("ended", 3, True))

    def test_should_run_in_an_interactive_shell_that_replaces_exclamation_marks(self):
        terminal = Terminal(self, ["bash", "--norc", "--noprofile", "-i"])
        terminal.press(self.entry()["host_command"].encode() + b"; echo code=$?\n")
        read_until(terminal.screen, b"code=3")
        self.assertEqual(self.entry()["run"]["exit"], 3)


class DemoStateTest(unittest.TestCase):
    def test_should_hold_a_host_run_card_without_a_run_one_that_failed_and_a_closed_one(self):
        with tempfile.TemporaryDirectory() as folder:
            built = panel_demo_state.build(folder)
            self.addCleanup(built.close)
            read = panel_demo_state.owners_panel(built).read_state()
        runs = {entry["card"]["title"]: entry["run"] for entry in read["cards"] if entry["card"]["kind"] == "host-run"}
        closed = {entry["run"]["title"]: entry["run"] for entry in read["recent"] if "run" in entry}
        self.assertEqual({title: run and (run["state"], run["exit"]) for title, run in {**runs, **closed}.items()},
                         {panel_demo_state.HOST_RUN_CARD["title"]: None,
                          panel_demo_state.SEED_CARD["title"]: ("ended", 3),
                          panel_demo_state.CHECK_CARD["title"]: ("ended", 0)})


class ValidateRecordTest(unittest.TestCase):
    def assert_refused(self, record, key):
        checked, errors = host_runs.validate_record(record)
        self.assertEqual((checked, [error.split(":")[0] for error in errors]), (None, [key]), record)

    def test_should_take_a_record_with_and_without_an_end_and_texts(self):
        for more in ({}, END, {"title": "a", "script": "a.sh"}, {**END, "title": "a", "script": "a.sh"},
                     {**END, "exit": 255}, {"run": host_runs.MAX_RUN_NUMBER}):
            with self.subTest(more=more):
                self.assertEqual(host_runs.validate_record({**RECORD, **more}), ({**RECORD, **more}, []))

    def test_should_refuse_a_value_of_another_form(self):
        texts = {"title": "a", "script": "a.sh"}
        for more, key in (({"format": 2}, "format"), ({"format": True}, "format"), ({"card": "a"}, "card"),
                          ({"card_sha256": "0" * 63}, "card_sha256"), ({"run": 0}, "run"), ({"run": True}, "run"),
                          ({"run": 1.0}, "run"), ({"run": host_runs.MAX_RUN_NUMBER + 1}, "run"),
                          ({"run_id": "f" * 15}, "run_id"), ({"run_id": 1}, "run_id"), ({"started": "now"}, "started"),
                          ({**END, "ended": "2026-13-24T12:10:00Z"}, "ended"), ({**END, "exit": True}, "exit"),
                          ({**END, "exit": 256}, "exit"), ({**END, "exit": -1}, "exit"),
                          ({**END, "exit": None}, "exit"),
                          ({**texts, "title": "a\x1b"}, "title"), ({**texts, "title": "a" * 121}, "title"),
                          ({**texts, "script": "../a.sh"}, "script"), ({**texts, "script": 1}, "script"),
                          ({**texts, "script": "a" * 298 + ".sh"}, "script"), ({"more": 1}, "more")):
            with self.subTest(more=more):
                self.assert_refused({**RECORD, **more}, key)

    def test_should_refuse_half_a_pair(self):
        for key, value, named in (("ended", END["ended"], "ended"), ("exit", 0, "ended"), ("title", "a", "title"),
                                  ("script", "a.sh", "title")):
            with self.subTest(key=key):
                self.assert_refused({**RECORD, key: value}, named)

    def test_should_refuse_a_record_without_a_key_that_it_needs(self):
        for key in RECORD:
            with self.subTest(key=key):
                self.assert_refused({name: value for name, value in RECORD.items() if name != key}, key)


class ReadRunTest(RecorderTestCase):
    """What can happen between the looks of the reader."""

    def read(self, looks):
        """`looks`: what happens after each look at the lock, and what the look says."""
        looks = iter(looks)

        def is_locked(folder, name):
            self.assertEqual(name, f"{CARD_ID}.alive")
            happens, is_alive = next(looks)
            happens()
            return is_alive
        with mock.patch.object(own_files, "is_locked", is_locked):
            return self.shown_state()

    def nothing(self):
        pass

    def test_should_tell_a_run_from_one_whose_recorder_is_gone(self):
        self.put_record()
        self.assertEqual([self.read([(self.nothing, is_alive)]) for is_alive in (True, False)], ["started", "no-end"])

    def test_should_read_again_when_the_lock_is_free(self):
        self.put_record()
        self.assertEqual(self.read([(lambda: self.put_record(**END), False)]), "ended")

    def test_should_look_at_the_lock_again_when_another_run_started(self):
        self.put_record()
        for is_alive, shown in ((True, "started"), (False, "no-end")):
            looks = [(lambda: self.put_record(run_id="f" * 16), not is_alive), (self.nothing, is_alive)]
            self.assertEqual(self.read(looks), shown)
            self.put_record()

    def test_should_stop_after_three_looks_with_what_the_last_one_says(self):
        for is_alive, shown in ((True, "started"), (False, "no-end")):
            self.put_record()
            looks = [(lambda number=number: self.put_record(run=number), said) for number, said in (
                (2, not is_alive), (3, not is_alive), (4, is_alive))]
            self.assertEqual(self.read(looks), shown)

    def test_should_look_at_no_lock_for_a_run_that_ended_before_the_last_look(self):
        self.put_record()
        looks = [(lambda: self.put_record(run=2), True), (lambda: self.put_record(run=2, **END), True)]
        self.assertEqual(self.read(looks), "ended")

    def test_should_say_that_a_record_is_gone_when_it_goes_during_the_look(self):
        self.put_record()
        with self.assertRaises(FileNotFoundError):
            self.read([(self.path.unlink, False)])

    def test_should_read_the_new_record_when_the_old_one_is_replaced_during_the_read(self):
        self.put_record(**END)
        with mock.patch.object(safe_read, "read_file", side_effect=[FileNotFoundError(), self.path.read_bytes()]):
            self.assertEqual(self.shown_state(), "ended")


if __name__ == "__main__":
    unittest.main()
