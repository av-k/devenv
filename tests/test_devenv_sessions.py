#!/usr/bin/env python3
"""Run with python3 tests/test_devenv_sessions.py. Docker is stubbed."""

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
import unittest


CREDENTIAL_VOLUMES = {
    "claude": "devenv-claude:/home/node/.claude",
    "codex": "devenv-codex:/home/node/.codex",
    "agy": "devenv-gemini:/home/node/.gemini",
}


def docker_stub(args):
    state = Path(os.environ["TEST_DOCKER_STATE"])
    mode = os.environ.get("TEST_DOCKER_MODE")
    if mode == "list" and args[0] not in ("version", "ps"):
        raise AssertionError(f"Unexpected Docker command while listing: {args}")
    if (mode, args[0]) in (("daemon-down", "version"), ("ps-fails", "ps")):
        print("docker: simulated daemon connection failure", file=sys.stderr)
        return 1
    if args[0] == "version" or args[:2] == ["image", "inspect"]:
        return 0
    if args[0] == "ps":
        assert args[1:3] == ["--filter", "label=devenv"], args
        template = args[args.index("--format") + 1]
        for container in sorted(state.iterdir()):
            record = json.loads(container.read_text())
            labels = record["labels"]
            if "devenv" not in labels or record.get("stopped"):
                continue
            fields = {
                '{{.Names}}': container.name,
                '{{.Label "devenv"}}': labels["devenv"],
                '{{.Label "devenv.role"}}': labels.get("devenv.role", ""),
                '{{.Status}}': record["status"],
                '{{printf "%c" 0}}': "\0",
            }
            print(re.sub(r"{{.*?}}", lambda match: fields[match[0]], template))
        return 0
    if args[:2] == ["container", "inspect"]:
        if args[2] == "--format":
            container = state / args[-1]
            if not container.exists():
                return 1
            print(json.loads(container.read_text())["command"][0])
            return 0
        return 0 if (state / args[2]).exists() else 1
    if args[0] != "run":
        raise AssertionError(f"Unexpected Docker command: {args}")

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
    labels = dict(args[index + 1].split("=", 1) for index, arg in enumerate(args) if arg == "--label")
    with container.open("x") as running:
        json.dump({"labels": labels, "status": "Up 2 minutes"}, running)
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
            DEVENV_PANEL="off",  # the panel has tests of its own; these must not write below the real home folder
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
        self.add_container("legacy-codex", self.alias)
        self.assertIn("legacy-codex", self.assert_busy(self.start("claude")))

    def add_container(self, name, path, *, stopped=False, command="bash"):
        (self.state / name).write_text(json.dumps({
            "labels": {"devenv": str(path)} if path is not None else {},
            "status": "Up 12 minutes",
            "stopped": stopped,
            "command": [command],
        }))

    def git(self, directory, *args):
        return subprocess.run(
            ["git", "-C", directory, *args], check=True, capture_output=True, text=True,
        ).stdout.strip()

    def list_sessions(self, mode="list"):
        return subprocess.run(
            [self.launcher, "sessions"],
            cwd=self.state.parent,
            env={
                **self.env,
                "DEVENV_ALLOWLIST_FILE": str(self.state.parent / "missing-allowlist"),
                "DEVENV_IMAGE": "devenv:missing",
                "TEST_DOCKER_MODE": mode,
            },
            capture_output=True,
            text=True,
            timeout=self.timeout,
        )

    def session_table(self, mode="list"):
        result = self.list_sessions(mode)
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual(result.stderr, "")
        header, *rows = [re.split(r" {2,}", line) for line in result.stdout.splitlines()]
        self.assertEqual(header, ["DIRECTORY", "BRANCH", "AGENT", "ROLE", "UPTIME", "CONTAINER"])
        return {row[-1]: row[:-1] for row in rows}

    def test_lists_new_and_legacy_sessions_for_same_named_directories(self):
        for directory in (self.workdir, self.other):
            self.git(directory, "init", "--quiet")
        self.git(self.workdir, "symbolic-ref", "HEAD", "refs/heads/before-launch")
        self.git(self.other, "symbolic-ref", "HEAD", "refs/heads/main")
        self.env["DEVENV_AGENT"] = "unrelated-identity"
        codex = self.start("--role", "review checkout", "codex", mode="running")
        self.ready(codex, "running")
        new_name, = (container.name for container in self.state.iterdir())
        self.git(self.workdir, "symbolic-ref", "HEAD", "refs/heads/current-branch")
        old_name = "devenv-project-directory-deadbeef-claude-1"
        self.add_container(old_name, self.other)
        self.add_container("stopped", self.other, stopped=True)
        self.add_container("unrelated", None)
        self.assertEqual(self.session_table(), {
            new_name: [str(self.workdir), "current-branch", "codex", "review checkout", "2 minutes"],
            old_name: [str(self.other), "main", "claude", "-", "12 minutes"],
        })
        self.finish(codex, release=True)

    def test_lists_detached_head_and_unavailable_branches(self):
        self.git(self.workdir, "init", "--quiet")
        self.git(self.workdir, "-c", "user.name=Test", "-c", "user.email=test@example.org",
                 "commit", "--quiet", "--allow-empty", "--no-gpg-sign", "-m", "initial")
        self.git(self.workdir, "checkout", "--quiet", "--detach")
        head = self.git(self.workdir, "rev-parse", "--short", "HEAD")
        missing = self.workdir.parent / "deleted project"
        self.add_container("old-random-name", self.workdir, command="agy")
        self.add_container("devenv-deleted-deadbeef-shell-1", missing)
        self.add_container("devenv-project-directory-deadbeef-shell-1", self.other)
        self.assertEqual(self.session_table(mode=""), {
            "old-random-name": [str(self.workdir), head, "agy", "-", "12 minutes"],
            "devenv-deleted-deadbeef-shell-1": [str(missing), "-", "shell", "-", "12 minutes"],
            "devenv-project-directory-deadbeef-shell-1": [
                str(self.other), "-", "shell", "-", "12 minutes",
            ],
        })

    def test_empty_session_list(self):
        (self.state.parent / "allowlist.txt").unlink()
        (self.state.parent / ".env.local").mkdir()
        result = self.list_sessions()
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual(result.stderr, "")
        self.assertEqual(result.stdout, "devenv: no running sessions.\n")

    def test_session_list_docker_failure(self):
        for mode in ("daemon-down", "ps-fails"):
            with self.subTest(mode=mode):
                result = self.list_sessions(mode=mode)
                self.assertNotEqual(result.returncode, 0)
                self.assertEqual(result.stdout, "")
                self.assertIn("simulated daemon connection failure", result.stderr)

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

    def test_sessions_command_after_separator_runs_in_container(self):
        result, flags, command = self.run_with_io("--", "sessions", mode="record", capture_output=True)
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual(command, ["sessions"])
        self.assert_named_volumes(flags, [])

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
