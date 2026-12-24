#!/usr/bin/env python3
"""Run with python3 tests/test_session_start.py. The image's part of the start program: no Docker, no root.

entrypoint.sh runs as a copy that names folders of the test instead of those of the image; for its root path
`id`, `chown` and `setpriv` are stand-ins.
"""

import fcntl
import json
import os
from pathlib import Path
import pty
import re
import select
import shutil
import signal
import subprocess
import sys
import tempfile
import termios
import time
import unittest


REPOSITORY = Path(__file__).resolve().parents[1]
HELPER = REPOSITORY / "session-start"
IMAGE_HELPER = "/opt/devenv/lib/session-start"
IMAGE_PYTHON = "/usr/bin/python3"
TIMEOUT_SECONDS = 20
STOP_SIGNALS = (signal.SIGTERM, signal.SIGINT, signal.SIGHUP)

# Says how the command was started.
PROBE = """
import json, os, sys
print(json.dumps({
    "arguments": sys.argv[1:], "pid": os.getpid(), "cwd": os.getcwd(), "environment": dict(os.environ),
    "session": os.getsid(0), "input": sys.stdin.read()}))
"""


def signal_masks(status):
    """The pending, the blocked and the ignored signals of a process, from its /proc/PID/status."""
    return {name: int(value, 16)
            for name, value in re.findall(r"^(ShdPnd|SigBlk|SigIgn):\t(\w+)$", status, re.MULTILINE)}


def bit(number):
    return 1 << (number - 1)


def ignoring(*numbers):
    """For preexec_fn, which runs after Popen has set these two to the default."""
    def prepare():
        for number in (signal.SIGPIPE, signal.SIGXFSZ):
            signal.signal(number, signal.SIG_IGN if number in numbers else signal.SIG_DFL)
    return prepare


# What a session can have when it starts, of the two signals that Python ignores.
IGNORED_AT_START = ((), (signal.SIGPIPE,), (signal.SIGXFSZ,), (signal.SIGPIPE, signal.SIGXFSZ))


def running(pid):
    try:
        state = Path(f"/proc/{pid}/stat").read_text().rsplit(")", 1)[1].split()[0]
    except (FileNotFoundError, ProcessLookupError):
        return False
    return state != "Z"


def wait_until(condition, seconds=TIMEOUT_SECONDS):
    end = time.monotonic() + seconds
    while not condition():
        if time.monotonic() > end:
            return False
        time.sleep(0.02)
    return True


@unittest.skipUnless(sys.platform == "linux" and os.access(IMAGE_PYTHON, os.X_OK), "the image is Linux with Python 3")
class HelperCase(unittest.TestCase):
    def setUp(self):
        temporary = tempfile.TemporaryDirectory()
        self.addCleanup(temporary.cleanup)
        self.root = Path(temporary.name).resolve()
        self.workspace = self.root / "shop"
        self.program = self.workspace / ".agents/session-start"
        self.program.parent.mkdir(parents=True)
        self.ran = self.root / "ran"
        self.helper = HELPER
        self.clean = dict(stdin=subprocess.DEVNULL, restore_signals=True)

    def write_program(self, body="", path=None):
        path = path or self.program
        path.write_text(f"#!/bin/sh\necho $$ >> '{self.ran}'\n{body}\n")
        path.chmod(0o755)

    def changed_helper(self, *changes):
        """A copy of the helper with other fixed values, for what the test cannot be or does not wait for."""
        text = HELPER.read_text()
        for old, new in changes:
            self.assertEqual(text.count(old), 1, old)
            text = text.replace(old, new)
        self.helper = self.root / "changed-helper"
        self.helper.write_text(text)
        self.helper.chmod(0o755)

    def with_limit(self, seconds):
        self.changed_helper(("LIMIT_SECONDS = 5\n", f"LIMIT_SECONDS = {seconds}\n"))

    def call(self, *command, **options):
        return subprocess.run([self.helper, self.workspace, "--", *command],
                              **{**self.clean, "stdout": subprocess.PIPE, "stderr": subprocess.PIPE, "text": True,
                                 "timeout": TIMEOUT_SECONDS, **options})

    def on_terminal(self, *command, output=None):
        """(exit status, all that the terminal showed), for a helper with a controlling terminal of its own."""
        master, slave = pty.openpty()

        def take_terminal():
            os.setsid()
            fcntl.ioctl(slave, termios.TIOCSCTTY, 0)

        process = subprocess.Popen([self.helper, self.workspace, "--", *command], stdin=slave,
                                   stdout=slave if output is None else output, stderr=slave, preexec_fn=take_terminal)
        os.close(slave)
        shown = b""
        try:
            while select.select([master], [], [], TIMEOUT_SECONDS)[0]:
                try:
                    shown += os.read(master, 4096)
                except OSError:  # EIO: nobody has the terminal open any more
                    break
            return process.wait(timeout=TIMEOUT_SECONDS), shown.decode()
        finally:
            os.close(master)
            if process.poll() is None:
                process.kill()
                process.wait()

    def assert_ran(self, times=1):
        self.assertEqual(len(self.ran.read_text().split()) if self.ran.exists() else 0, times)

    def assert_command_runs(self, program_runs):
        done = self.call("echo", "command")
        self.assertEqual((done.returncode, done.stdout, done.stderr), (0, "command\n", ""))
        self.assert_ran(1 if program_runs else 0)


class ProgramCheckTests(HelperCase):
    def test_should_run_the_program_once_before_the_command(self):
        self.write_program()
        done = self.call("cat", str(self.ran))
        self.assertEqual(done.returncode, 0, done.stderr)
        self.assertEqual(len(done.stdout.split()), 1)
        self.assert_ran()

    def test_should_only_start_the_command_when_there_is_no_program(self):
        self.assert_command_runs(program_runs=False)
        self.program.parent.rmdir()
        self.assert_command_runs(program_runs=False)
        self.workspace.rmdir()
        self.assert_command_runs(program_runs=False)

    def test_should_not_run_a_program_without_an_execute_bit(self):
        self.write_program()
        self.program.chmod(0o644)
        self.assert_command_runs(program_runs=False)
        # A program that must not run is no program that failed.
        self.assertEqual(self.on_terminal("echo", "command"), (0, "command\r\n"))

    def test_should_not_follow_a_link_in_place_of_the_program(self):
        self.write_program(path=self.workspace / "elsewhere")
        self.program.symlink_to(self.workspace / "elsewhere")
        self.assert_command_runs(program_runs=False)

    def test_should_not_follow_a_link_in_place_of_the_folder(self):
        self.write_program()
        self.program.parent.rename(self.workspace / "elsewhere")
        self.program.parent.symlink_to("elsewhere")
        self.assert_command_runs(program_runs=False)

    def test_should_not_run_or_wait_for_what_is_not_a_regular_file(self):
        self.program.mkdir(mode=0o755)
        self.assertNotIn("failed", self.on_terminal("true")[1])
        self.program.rmdir()
        os.mkfifo(self.program, 0o755)
        self.assertNotIn("failed", self.on_terminal("true")[1])
        self.assert_command_runs(program_runs=False)

    def test_should_not_run_the_program_as_root(self):
        """Simulated: the test cannot be root."""
        self.write_program()
        for uid, runs in ((0, False), (1000, True)):
            with self.subTest(uid=uid):
                self.changed_helper(("os.geteuid()", str(uid)))
                self.assert_command_runs(program_runs=runs)


class RunTests(HelperCase):
    def test_should_run_the_program_in_the_workspace_with_the_environment(self):
        self.write_program(f'{{ pwd; echo "$MARK $#"; }} > "{self.root}/seen"')
        self.call("true", env={**os.environ, "MARK": "a b"}, cwd=self.root)
        self.assertEqual((self.root / "seen").read_text(), f"{self.workspace}\na b 0\n")

    def test_should_give_the_program_a_new_session_and_no_streams(self):
        self.write_program(f'''streams=$(readlink /proc/$$/fd/0 /proc/$$/fd/1 /proc/$$/fd/2)
echo "$streams" > "{self.root}/seen"
cut -d " " -f 5,6 /proc/$$/stat >> "{self.root}/seen"
(: < /dev/tty) 2>/dev/null || echo "no terminal" >> "{self.root}/seen"''')
        status, _ = self.on_terminal("sh", "-c", ": < /dev/tty")
        self.assertEqual(status, 0, "the command lost its terminal")
        pid = self.ran.read_text().strip()
        self.assertEqual((self.root / "seen").read_text().splitlines(),
                         ["/dev/null"] * 3 + [f"{pid} {pid}", "no terminal"])

    def test_should_leave_the_input_to_the_command(self):
        self.write_program("cat")
        self.assertEqual(self.call("cat", input="for the command", stdin=None).stdout, "for the command")
        self.assert_ran()

    def test_should_show_nothing_that_the_program_prints(self):
        self.write_program("echo private; echo private >&2")
        done = self.call("echo", "command")
        self.assertEqual((done.stdout, done.stderr), ("command\n", ""))
        self.assertEqual(self.on_terminal("echo", "command"), (0, "command\r\n"))
        self.assert_ran(2)

    def test_should_say_one_fixed_line_on_a_terminal_when_the_program_fails(self):
        for body in ("echo private >&2; exit 3", "kill -9 $$"):
            with self.subTest(body=body):
                self.write_program(body)
                status, shown = self.on_terminal("echo", "command")
                self.assertEqual(status, 0)
                self.assertRegex(shown, r"^devenv: the start program [^\r\n]*Add-ons tab[^\r\n]*\r\ncommand\r\n$")
                self.assertNotIn("private", shown)

    def test_should_say_the_line_when_the_program_cannot_be_started(self):
        self.program.write_text("#!/no/such/interpreter\n")
        self.program.chmod(0o755)
        status, shown = self.on_terminal("echo", "command")
        self.assertEqual(status, 0)
        self.assertRegex(shown, r"^devenv: the start program .*\r\ncommand\r\n$")

    def test_should_say_nothing_about_a_failure_without_a_terminal(self):
        self.write_program("exit 3")
        self.assert_command_runs(program_runs=True)
        # stderr decides, also when the two other streams are a terminal.
        master, slave = pty.openpty()
        self.addCleanup(os.close, master)
        self.addCleanup(os.close, slave)
        done = self.call("true", stdin=slave, stdout=slave)
        self.assertEqual((done.returncode, done.stderr), (0, ""))

    def test_should_say_the_line_when_only_the_output_is_redirected(self):
        self.write_program("exit 3")
        status, shown = self.on_terminal("echo", "command", output=subprocess.DEVNULL)
        self.assertEqual(status, 0)
        self.assertRegex(shown, r"^devenv: the start program .*\r\n$")

    def test_should_kill_the_group_after_five_seconds_and_start_the_command(self):
        self.write_program(f"sh -c 'echo $$ >> \"{self.ran}\"; sleep 60' &\nsleep 60")
        start = time.monotonic()
        status, shown = self.on_terminal("echo", "command")
        # Far below the 60 seconds of the program, and far above 5: a loaded machine is slow.
        self.assertLess(time.monotonic() - start, 40)
        self.assertGreater(time.monotonic() - start, 4.9)
        self.assertEqual(HELPER.read_text().count("\nLIMIT_SECONDS = 5\n"), 1)
        self.assertEqual(status, 0)
        self.assertRegex(shown, r"^devenv: the start program .*\r\ncommand\r\n$")
        pids = self.ran.read_text().split()
        self.assertEqual(len(pids), 2)
        for pid in pids:
            self.assertTrue(wait_until(lambda: not running(pid)), "a process of the group is left")

    def test_should_keep_one_limit_when_the_program_sends_signals(self):
        self.with_limit(1)
        # With a new limit after each signal this never ends, and the call runs into its timeout.
        self.write_program("while :; do kill -CHLD $PPID; sleep 0.1; done")
        self.assertEqual(self.call("echo", "command").stdout, "command\n")

    def test_should_kill_a_program_that_ignores_the_stop_signals(self):
        self.with_limit(1)
        self.write_program("trap '' TERM INT HUP\nwhile :; do sleep 0.1; done")
        self.assertEqual(self.call("echo", "command").stdout, "command\n")
        self.assertFalse(running(self.ran.read_text().strip()))

    def test_should_kill_what_a_good_program_leaves_in_its_group(self):
        self.write_program(f"sleep 60 &\necho $! > '{self.root}/left'")
        self.assert_command_runs(program_runs=True)
        pid = (self.root / "left").read_text().strip()
        self.assertTrue(wait_until(lambda: not running(pid)))


class CommandTests(HelperCase):
    def test_should_become_the_command_with_everything_as_it_was(self):
        self.write_program()
        arguments = ["a b", "", "--", "-x", "*", "Ж", "line\nbreak"]
        outer = {"PATH": os.environ["PATH"], "MARK": "a b", "LANG": "C.UTF-8"}
        process = subprocess.Popen([self.helper, self.workspace, "--", sys.executable, "-c", PROBE, *arguments],
                                   stdin=subprocess.PIPE, stdout=subprocess.PIPE, cwd=self.root, env=outer)
        output, _ = process.communicate(b"input", timeout=TIMEOUT_SECONDS)
        seen = json.loads(output)
        self.assertEqual(seen["pid"], process.pid)
        self.assertEqual(seen["session"], os.getsid(0))
        self.assertEqual(seen["arguments"], arguments)
        self.assertEqual(seen["input"], "input")
        self.assertEqual(seen["cwd"], str(self.root))
        self.assertEqual(seen["environment"], outer)
        self.assert_ran()

    def test_should_leave_no_open_file_and_no_changed_signal_to_the_command(self):
        """The command is a program that is not Python, which changes these itself."""
        self.write_program()
        script = "ls /proc/$$/fd; cat /proc/$$/status"
        direct = subprocess.run(["sh", "-c", script], stdout=subprocess.PIPE, text=True, **self.clean).stdout
        through = self.call("sh", "-c", script).stdout
        self.assertEqual(through.split("Name:")[0], direct.split("Name:")[0])
        self.assertEqual(signal_masks(through), signal_masks(direct))

    def test_should_give_the_command_the_ignored_signals_that_the_session_had(self):
        self.write_program()
        for numbers in IGNORED_AT_START:
            with self.subTest(numbers=numbers):
                options = dict(stdin=subprocess.DEVNULL, stdout=subprocess.PIPE, text=True,
                               preexec_fn=ignoring(*numbers))
                show = ["cat", "/proc/self/status"]
                direct = signal_masks(subprocess.run(show, **options).stdout)
                self.assertEqual([number for number in IGNORED_AT_START[-1] if direct["SigIgn"] & bit(number)],
                                 list(numbers))
                command = [self.helper, self.workspace, f"{direct['SigIgn']:016x}", "--", *show]
                self.assertEqual(signal_masks(subprocess.run(command, **options).stdout), direct)

    def test_should_use_the_default_signals_when_it_is_not_told_what_was_ignored(self):
        python = bit(signal.SIGPIPE) | bit(signal.SIGXFSZ)
        for mask in ([], [""], ["x"], ["-1"], ["0x1000"], ["1_0"]):
            with self.subTest(mask=mask):
                done = subprocess.run([self.helper, self.workspace, *mask, "--", "cat", "/proc/self/status"],
                                      stdin=subprocess.DEVNULL, stdout=subprocess.PIPE, text=True,
                                      preexec_fn=ignoring(signal.SIGPIPE, signal.SIGXFSZ))
                self.assertEqual(done.returncode, 0)
                self.assertEqual(signal_masks(done.stdout)["SigIgn"] & python, 0)

    def test_should_not_change_the_locale_of_the_command(self):
        for locale in ({}, {"LC_CTYPE": "C"}, {"LC_CTYPE": "POSIX"}, {"LANG": "C"}, {"LC_ALL": "C"}):
            with self.subTest(locale=locale):
                done = self.call("/usr/bin/env", env=locale)
                self.assertEqual(done.stdout, "".join(f"{name}={value}\n" for name, value in locale.items()))

    def test_should_end_with_the_status_of_the_command(self):
        for body in ("", "exit 3"):
            with self.subTest(body=body):
                self.write_program(body)
                self.assertEqual(self.call("sh", "-c", "exit 41").returncode, 41)
                self.assertEqual(self.call("sh", "-c", "kill -TERM $$").returncode, -signal.SIGTERM)

    def test_should_run_a_command_file_without_a_first_line_through_sh(self):
        self.write_program()
        script = self.root / "bin/plain-script"
        script.parent.mkdir()
        script.write_text('echo "script $1"\nexit 7\n')
        script.chmod(0o755)
        by_name = dict(env={**os.environ, "PATH": f"{script.parent}:{os.environ['PATH']}"})
        for done in (self.call(script, "one"), self.call("plain-script", "one", **by_name)):
            self.assertEqual((done.returncode, done.stdout, done.stderr), (7, "script one\n", ""))

    def test_should_end_with_127_for_a_command_that_is_not_there(self):
        self.write_program()
        for command in ("no-such-command", "/no/such/command", ""):
            with self.subTest(command=command):
                done = self.call(command)
                self.assertEqual((done.returncode, done.stdout), (127, ""))
                self.assertRegex(done.stderr, r"^devenv: cannot run [^\n]+\n$")

    def test_should_end_with_126_for_a_command_that_cannot_be_executed(self):
        plain = self.root / "plain"
        plain.write_text("#!/bin/sh\n")
        for command in (plain, self.root):
            with self.subTest(command=command):
                done = self.call(command)
                self.assertEqual((done.returncode, done.stdout), (126, ""))
                self.assertRegex(done.stderr, r"^devenv: cannot run [^\n]+\n$")

    def test_should_start_the_command_when_a_step_of_the_run_raises(self):
        self.write_program()
        for step in ("undo_locale_change()\n        fine", "os.waitid(", "signal.sigtimedwait(", "process.wait("):
            with self.subTest(step=step):
                self.changed_helper((step, step.replace(step.split("(")[0], "no_such_function", 1)))
                self.write_program("sleep 0.3")
                self.assertEqual(self.call("echo", "command").stdout, "command\n")

    def test_should_refuse_a_wrong_command_line(self):
        for arguments in ((), ("/app",), ("/app", "true"), ("/app", "--"), ("/app", "0", "--"), ("--", "true"),
                          ("/app", "0", "0", "--", "true")):
            with self.subTest(arguments=arguments):
                done = subprocess.run([HELPER, *arguments], stderr=subprocess.PIPE, text=True, **self.clean)
                self.assertEqual((done.returncode, done.stderr),
                                 (2, "Usage: session-start WORKSPACE [IGNORED] -- COMMAND [ARG...]\n"))

    def test_should_leave_the_help_option_of_the_command_alone(self):
        self.assertEqual(self.call("sh", "-c", 'echo "$1"', "sh", "--help").stdout, "--help\n")


class StopSignalTests(HelperCase):
    def start(self, *command, **options):
        process = subprocess.Popen([self.helper, self.workspace, "--", *(command or ("echo", "command"))],
                                   stdout=subprocess.PIPE, stderr=subprocess.PIPE, **self.clean, **options)
        self.addCleanup(process.stderr.close)
        self.addCleanup(process.stdout.close)
        self.addCleanup(process.wait)
        self.addCleanup(process.kill)
        self.assertTrue(wait_until(lambda: self.ran.exists() and self.ran.read_text().endswith("\n")))
        return process

    def test_should_end_without_the_command_when_a_stop_signal_comes_during_the_run(self):
        self.write_program("sleep 60")
        for number in STOP_SIGNALS:
            with self.subTest(number=number):
                self.ran.unlink(missing_ok=True)
                process = self.start()
                process.send_signal(number)
                output, error = process.communicate(timeout=TIMEOUT_SECONDS)
                self.assertEqual((process.returncode, output, error), (128 + number, b"", b""))
                pid = self.ran.read_text().strip()
                self.assertTrue(wait_until(lambda: not running(pid)), "the program is left")

    def test_should_go_on_when_the_session_ignores_the_signal(self):
        self.write_program("sleep 0.5")
        process = self.start(preexec_fn=lambda: signal.signal(signal.SIGHUP, signal.SIG_IGN))
        process.send_signal(signal.SIGHUP)
        output, _ = process.communicate(timeout=TIMEOUT_SECONDS)
        self.assertEqual((process.returncode, output), (0, b"command\n"))

    def test_should_leave_a_signal_that_was_blocked_before_to_the_command(self):
        for number in STOP_SIGNALS:
            with self.subTest(number=number):
                self.ran.unlink(missing_ok=True)
                self.write_program("sleep 0.5")
                process = self.start("cat", "/proc/self/status",
                                     preexec_fn=lambda: signal.pthread_sigmask(signal.SIG_BLOCK, {number}))
                process.send_signal(number)
                output, _ = process.communicate(timeout=TIMEOUT_SECONDS)
                self.assertEqual(process.returncode, 0)
                masks = signal_masks(output.decode())
                self.assertEqual((masks["ShdPnd"], masks["SigBlk"]), (bit(number), bit(number)))

    def test_should_let_the_program_get_the_stop_signals(self):
        self.write_program(f"trap 'echo got >> \"{self.root}/got\"' TERM\nkill -TERM $$")
        self.assert_command_runs(program_runs=True)
        self.assertEqual((self.root / "got").read_text(), "got\n")


class EntrypointCase(HelperCase):
    ignored = ()

    def setUp(self):
        super().setUp()
        self.write_program()
        self.installed = self.root / "installed-helper"
        shutil.copy2(HELPER, self.installed)
        self.bin = self.root / "bin"
        self.bin.mkdir()
        self.calls = self.root / "calls"
        (self.root / "etc").mkdir()
        self.entrypoint = self.root / "entrypoint.sh"
        text = (REPOSITORY / "entrypoint.sh").read_text()
        for old, new, times in ((IMAGE_HELPER, self.installed, 2),
                                (f"{self.installed} /app ", f"{self.installed} {self.workspace} ", 1),
                                ("/etc/devenv/", f"{self.root}/etc/", 2)):
            self.assertEqual(text.count(old), times, old)
            text = text.replace(old, str(new))
        self.entrypoint.write_text(text)
        self.entrypoint.chmod(0o755)

    def stub(self, name, body):
        path = self.bin / name
        path.write_text(f"#!/bin/sh\n{body}\n")
        path.chmod(0o755)

    def enter(self, *command, **variables):
        environment = {name: value for name, value in os.environ.items() if not name.startswith("DEVENV_")}
        environment.update(variables, PATH=f"{self.bin}:{os.environ['PATH']}")
        return subprocess.run([self.entrypoint, *command], env=environment, stdout=subprocess.PIPE,
                              stderr=subprocess.PIPE, text=True, timeout=TIMEOUT_SECONDS,
                              stdin=subprocess.DEVNULL, preexec_fn=ignoring(*self.ignored))

    def assert_ignored_signals_stay(self):
        """The command has the same with the start program as without it, for each state at the start."""
        for self.ignored in IGNORED_AT_START:
            with self.subTest(ignored=self.ignored):
                without, through = (
                    signal_masks(self.enter("cat", "/proc/self/status", DEVENV_SESSION_START=value).stdout)
                    for value in ("off", "on"))
                self.assertEqual(through, without)
                self.assertEqual([number for number in IGNORED_AT_START[-1] if through["SigIgn"] & bit(number)],
                                 list(self.ignored))
        self.assert_ran(len(IGNORED_AT_START))


class UserEntrypointTests(EntrypointCase):
    """The container already runs as the user."""

    def test_should_run_the_program_and_then_the_command_when_it_is_allowed(self):
        done = self.enter("sh", "-c", 'echo "$1"; exit 41', "sh", "a b", DEVENV_SESSION_START="on")
        self.assertEqual((done.returncode, done.stdout, done.stderr), (41, "a b\n", ""))
        self.assert_ran()

    def test_should_keep_the_ignored_signals_of_the_session(self):
        self.assert_ignored_signals_stay()

    def test_should_run_only_the_command_for_every_other_value(self):
        self.assertEqual(self.enter("echo", "command").stdout, "command\n")
        for value in ("", "off", "1", "yes", "ON", "on ", "true"):
            with self.subTest(value=value):
                done = self.enter("echo", "command", DEVENV_SESSION_START=value)
                self.assertEqual((done.returncode, done.stdout, done.stderr), (0, "command\n", ""))
        self.assert_ran(0)

    def test_should_run_only_the_command_when_the_helper_cannot_be_executed(self):
        self.installed.chmod(0o444)
        self.assertEqual(self.enter("echo", "command", DEVENV_SESSION_START="on").stdout, "command\n")
        self.installed.unlink()
        self.assertEqual(self.enter("echo", "command", DEVENV_SESSION_START="on").stdout, "command\n")
        self.assert_ran(0)


class RootEntrypointTests(EntrypointCase):
    """Simulated: `id` says root, and `setpriv` writes down its arguments and runs what stands after its `--`."""

    def setUp(self):
        super().setUp()
        self.stub("id", "echo 0")
        self.stub("chown", ":")
        self.stub("setpriv", f'''for argument; do printf '%s\\n' "$argument"; done > "{self.calls}"
while [ "$1" != -- ]; do shift; done
shift
exec "$@"''')

    def enter(self, *command, **variables):
        return super().enter(*command, DEVENV_FIREWALL="off", **variables)

    def test_should_start_the_helper_after_the_change_of_the_user(self):
        done = self.enter("echo", "command", DEVENV_SESSION_START="on")
        self.assertEqual((done.returncode, done.stdout), (0, "command\n"))
        arguments = self.calls.read_text().splitlines()
        self.assertRegex(arguments.pop(6), "^[0-9a-f]{16}$")
        self.assertEqual(arguments, [
            "--reuid=1000", "--regid=1000", "--init-groups", "--",
            str(self.installed), str(self.workspace), "--", "echo", "command"])
        self.assert_ran()

    def test_should_keep_the_ignored_signals_of_the_session(self):
        self.assert_ignored_signals_stay()

    def test_should_give_setpriv_the_command_alone_without_the_permission(self):
        for variables in ({}, {"DEVENV_SESSION_START": "yes"}):
            with self.subTest(variables=variables):
                self.assertEqual(self.enter("echo", "command", **variables).stdout, "command\n")
                self.assertEqual(self.calls.read_text().splitlines(), [
                    "--reuid=1000", "--regid=1000", "--init-groups", "--", "echo", "command"])
        self.assert_ran(0)

    def test_should_not_reach_the_program_when_the_filter_fails(self):
        text = self.entrypoint.read_text()
        self.assertEqual(text.count("/usr/local/bin/init-firewall.sh"), 1)
        self.entrypoint.write_text(text.replace("/usr/local/bin/init-firewall.sh", "false"))
        done = super().enter("echo", "command", DEVENV_SESSION_START="on")
        self.assertEqual((done.returncode, done.stdout), (1, ""))
        self.assert_ran(0)


class ImageTests(unittest.TestCase):
    """What can be checked of the image without a build."""

    def setUp(self):
        self.dockerfile = (REPOSITORY / "Dockerfile").read_text().replace("\\\n", " ")

    def test_should_start_with_the_isolated_python_of_the_system(self):
        self.assertEqual(HELPER.read_text().split("\n")[0], "#!/usr/bin/python3 -I")

    def test_should_install_the_helper_read_only_where_the_entry_script_looks_for_it(self):
        self.assertIn(f"\nCOPY session-start {IMAGE_HELPER}\n", self.dockerfile)
        self.assertRegex(self.dockerfile, rf"\nRUN chmod 0555 {IMAGE_HELPER} +&& chown root:root {IMAGE_HELPER}\n")
        self.assertEqual((REPOSITORY / "entrypoint.sh").read_text().count(IMAGE_HELPER), 2)

    def test_should_start_the_helper_as_node_in_the_build(self):
        self.assertIn(f"\nRUN setpriv --reuid=node --regid=node --init-groups -- {IMAGE_HELPER} --help\n",
                      self.dockerfile)
        done = subprocess.run([IMAGE_PYTHON, "-I", HELPER, "--help"], stdout=subprocess.PIPE, text=True)
        self.assertEqual((done.returncode, done.stdout),
                         (0, "Usage: session-start WORKSPACE [IGNORED] -- COMMAND [ARG...]\n"))

    def test_should_drop_root_only_through_setpriv_and_after_the_helper_is_put_in_place(self):
        """The root path as text: the command line changes once, before the test for root."""
        lines = [line.strip() for line in (REPOSITORY / "entrypoint.sh").read_text().split("\n")]
        change = lines.index(f"set -- {IMAGE_HELPER} /app \\")
        self.assertEqual(lines[change - 1],
                         f'if [ "${{DEVENV_SESSION_START:-}}" = "on" ] && [ -x {IMAGE_HELPER} ]; then')
        self.assertLess(change, lines.index('if [ "$(id -u)" -eq 0 ]; then'))
        self.assertEqual([line for line in lines if line.startswith("set -- ")], [lines[change]])


if __name__ == "__main__":
    unittest.main()
