#!/usr/bin/env python3
"""Run with python3 tests/test_devenv_sessions.py. Docker is stubbed."""

import json
import os
from pathlib import Path
import pty
import select
import shutil
import signal
import subprocess
import sys
import tempfile
import unittest


CREDENTIAL_VOLUMES = {
    "claude": "devenv-claude:/home/node/.claude",
    "codex": "devenv-codex:/home/node/.codex",
    "agy": "devenv-gemini:/home/node/.gemini",
}


def docker_stub(args):
    state = Path(os.environ["TEST_DOCKER_STATE"])
    if args[0] == "version" or args[:2] == ["image", "inspect"]:
        return 0
    if args[0] == "ps":
        label = args[args.index("--filter") + 1].split("=", 1)[1]
        for container in sorted(state.iterdir()):
            stored_label = container.read_text()
            if label == "devenv":
                print(f"{container.name} {stored_label.split('=', 1)[1]}\0")
            elif stored_label == label:
                print(container.name)
        return 0
    if args[:2] == ["container", "inspect"]:
        return 0 if (state / args[2]).exists() else 1
    if args[0] != "run":
        raise AssertionError(f"Unexpected Docker command: {args}")

    mode = os.environ.get("TEST_DOCKER_MODE")
    if mode in ("record", "io"):
        image_index = args.index(os.environ["DEVENV_IMAGE"])
        flags, command = args[1:image_index], args[image_index + 1:]
        (state.parent / "docker-run.json").write_text(json.dumps([flags, command]))
        if mode == "record" or command in (["bash"], ["codex"]):
            return 0
        return subprocess.run(
            command, stdin=None if "-i" in flags else subprocess.DEVNULL,
        ).returncode
    if mode == "fail":
        print("docker: simulated start failure", file=sys.stderr)
        return 125
    if mode == "pending":
        # The launcher has passed docker ps, but there is no container yet.
        print("pending", flush=True)
        sys.stdin.readline()

    container = state / args[args.index("--name") + 1]
    label = args[args.index("--label") + 1]
    with container.open("x") as running:
        running.write(label)
    try:
        if mode == "running":
            print("running", flush=True)
            sys.stdin.readline()
    finally:
        container.unlink()
    return 0


class SessionTests(unittest.TestCase):
    timeout = 10

    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        root = Path(temp.name).resolve()
        repo = Path(__file__).resolve().parents[1]
        self.launcher = root / "devenv"
        shutil.copy2(repo / "devenv", self.launcher)
        shutil.copy2(repo / "allowlist.txt", root)

        bin_dir = root / "bin"
        bin_dir.mkdir()
        docker = bin_dir / "docker"
        docker.write_text('#!/bin/bash\nexec "$TEST_PYTHON" "$TEST_SCRIPT" docker "$@"\n')
        docker.chmod(0o755)
        self.state = root / "containers"
        self.state.mkdir()
        self.env = {
            name: value for name, value in os.environ.items() if not name.startswith("DEVENV_")
        }
        self.env.update(
            PATH=f"{bin_dir}:{os.environ['PATH']}",
            TEST_DOCKER_STATE=str(self.state),
            TEST_PYTHON=sys.executable,
            TEST_SCRIPT=str(Path(__file__).resolve()),
        )

        self.workdir = root / "project directory"
        self.workdir.mkdir()
        self.alias = root / "alias"
        self.alias.symlink_to(self.workdir)
        self.other = root / "other" / self.workdir.name
        self.other.mkdir(parents=True)

    def start(self, *args, cwd=None, mode=""):
        cwd = cwd or self.workdir
        process = subprocess.Popen(
            [self.launcher, *args],
            cwd=cwd,
            env={**self.env, "PWD": str(cwd), "TEST_DOCKER_MODE": mode},
            stdin=subprocess.PIPE,
            stdout=subprocess.PIPE,
            stderr=subprocess.PIPE,
        )
        self.addCleanup(self.reap, process)
        return process

    def reap(self, process):
        if not process.stdout.closed:
            if process.poll() is None:
                process.kill()
            process.communicate(timeout=self.timeout)

    def ready(self, process, phase):
        readable, _, _ = select.select([process.stdout], [], [], self.timeout)
        self.assertTrue(readable, f"Docker stub did not reach {phase}")
        self.assertEqual(process.stdout.readline().decode().strip(), phase)

    def finish(self, process, status=0, release=False):
        _, error = process.communicate(input=b"\n" if release else None, timeout=self.timeout)
        error = error.decode()
        self.assertEqual(process.returncode, status, error)
        return error

    def assert_busy(self, process):
        error = self.finish(process, status=1)
        self.assertIn(f"for {self.workdir}", error)
        self.assertIn("--shared", error)
        return error

    def test_concurrent_ordinary_launches(self):
        for second_dir in (self.workdir, self.alias):
            with self.subTest(second_dir=second_dir):
                claude = self.start("claude", mode="pending")
                self.ready(claude, "pending")
                self.assert_busy(self.start("codex", cwd=second_dir))
                self.finish(claude, release=True)
                self.finish(self.start("codex", cwd=second_dir))

    def test_shared_session_still_blocks_ordinary_launch_after_first_exits(self):
        claude = self.start("claude", mode="running")
        self.ready(claude, "running")
        codex = self.start("--shared", "codex", cwd=self.alias, mode="running")
        self.ready(codex, "running")
        self.finish(claude, release=True)
        error = self.assert_busy(self.start("agy"))
        self.assertIn("-codex-1", error)
        self.assertIn("--shared: this directory is also used by", self.finish(codex, release=True))
        self.finish(self.start("agy"))

    def test_different_directories_can_start_independently(self):
        claude = self.start("claude", mode="pending")
        self.ready(claude, "pending")
        self.finish(self.start("codex", cwd=self.other))
        self.finish(claude, release=True)

    def test_legacy_session_with_symlink_label(self):
        (self.state / "legacy-codex").write_text(f"devenv={self.alias}")
        self.assertIn("legacy-codex", self.assert_busy(self.start("claude")))

    def test_next_launch_after_docker_error(self):
        error = self.finish(self.start("claude", mode="fail"), status=125)
        self.assertIn("simulated start failure", error)
        self.finish(self.start("codex"))

    def test_next_launch_after_interruption_during_start(self):
        claude = self.start("claude", mode="pending")
        self.ready(claude, "pending")
        claude.kill()
        self.finish(claude, status=-signal.SIGKILL)
        self.finish(self.start("codex"))

    def run_with_io(self, *args, mode="io", **streams):
        result = subprocess.run(
            [self.launcher, *args],
            cwd=self.workdir,
            env={**self.env, "DEVENV_IMAGE": "devenv:test", "TEST_DOCKER_MODE": mode},
            timeout=self.timeout,
            **streams,
        )
        flags, command = json.loads((self.state.parent / "docker-run.json").read_text())
        return result, flags, command

    def assert_named_volumes(self, flags, expected):
        mounts = [flags[index + 1] for index, flag in enumerate(flags) if flag == "-v"]
        self.assertCountEqual([mount for mount in mounts if not mount.startswith("/")], expected)

    def test_credential_volumes_and_command_arguments(self):
        agent_args = ("--host-port", "3000", "two words", "")
        cases = [
            ((), CREDENTIAL_VOLUMES.values()),
            (("claude", *agent_args), [CREDENTIAL_VOLUMES["claude"]]),
            (("codex", *agent_args), [CREDENTIAL_VOLUMES["codex"]]),
            (("agy", *agent_args), [CREDENTIAL_VOLUMES["agy"]]),
            (("npm", "test"), []),
            (("bash",), []),
            (("bash", "-c", "printf '%s' 'two words'"), []),
        ]
        for args, volumes in cases:
            for separator in ((), ("--",)):
                with self.subTest(args=separator + args):
                    result, flags, command = self.run_with_io(
                        *separator, *args, mode="record", capture_output=True,
                    )
                    self.assertEqual(result.returncode, 0, result.stderr)
                    self.assertEqual(command, list(args) if args else ["bash"])
                    self.assert_named_volumes(flags, volumes)

    def open_terminal(self):
        master, slave = pty.openpty()
        self.addCleanup(os.close, master)
        self.addCleanup(os.close, slave)
        return master, slave

    def test_interactive_commands_get_tty(self):
        _, slave = self.open_terminal()
        for args, expected, volumes in [
            ((), ["bash"], CREDENTIAL_VOLUMES.values()),
            (("codex",), ["codex"], [CREDENTIAL_VOLUMES["codex"]]),
            (("bash",), ["bash"], []),
        ]:
            with self.subTest(args=args):
                result, flags, command = self.run_with_io(
                    *args, stdin=slave, stdout=slave, stderr=slave,
                )
                self.assertEqual(result.returncode, 0)
                self.assertEqual(command, expected)
                self.assertIn("-i", flags)
                self.assertIn("-t", flags)
                self.assert_named_volumes(flags, volumes)

    def test_piped_input_reaches_stdout(self):
        result, flags, _ = self.run_with_io("cat", input=b"hello\n", capture_output=True)
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertIn("-i", flags)
        self.assertNotIn("-t", flags)
        self.assertEqual(result.stdout, b"hello\n")
        self.assert_named_volumes(flags, [])

    def test_piped_input_with_terminal_outputs_does_not_get_tty(self):
        _, slave = self.open_terminal()
        result, flags, _ = self.run_with_io("cat", input=b"hello\n", stdout=slave, stderr=slave)
        self.assertEqual(result.returncode, 0)
        self.assertIn("-i", flags)
        self.assertNotIn("-t", flags)

    def test_redirected_stdout_keeps_streams_separate_and_exit_status(self):
        master, slave = self.open_terminal()
        with tempfile.TemporaryFile() as output:
            result, flags, _ = self.run_with_io(
                "sh", "-c", "printf 'out\\n'; printf 'err\\n' >&2; exit 42",
                stdin=slave, stdout=output, stderr=slave,
            )
            self.assertEqual(result.returncode, 42)
            self.assertIn("-i", flags)
            self.assertNotIn("-t", flags)
            self.assert_named_volumes(flags, [])
            output.seek(0)
            self.assertEqual(output.read(), b"out\n")
        # Read through the command's stderr after the launcher's diagnostics.
        terminal = b""
        while b"err" not in terminal.splitlines():
            self.assertTrue(select.select([master], [], [], self.timeout)[0], terminal)
            terminal += os.read(master, 4096)

    def test_redirected_stderr_does_not_get_tty(self):
        _, slave = self.open_terminal()
        result, flags, _ = self.run_with_io("true", stdin=slave, stdout=slave, stderr=subprocess.PIPE)
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertNotIn("-t", flags)


if __name__ == "__main__":
    if sys.argv[1:2] == ["docker"]:
        sys.exit(docker_stub(sys.argv[2:]))
    unittest.main()
