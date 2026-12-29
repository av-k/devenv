#!/usr/bin/env python3
"""Run with python3 tests/test_gh_addon.py. gh itself is not called: the wrapper's exec is replaced."""

import base64
import fnmatch
from http.server import BaseHTTPRequestHandler, HTTPServer
import importlib.machinery
import importlib.util
import io
import json
import os
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile
import threading
import unittest
from unittest import mock

sys.dont_write_bytecode = True  # the add-on files have no .py suffix; keep their cache out of the repository

ADDON = Path(__file__).resolve().parent.parent / "addons" / "gh"


def load(name):
    loader = importlib.machinery.SourceFileLoader(name.replace("-", "_"), str(ADDON / name))
    spec = importlib.util.spec_from_loader(loader.name, loader)
    module = importlib.util.module_from_spec(spec)
    loader.exec_module(module)
    return module


wrapper = load("gh")
hook = load("gh-auto-approve")
devenv_push = load("devenv-push")
devenv_fetch = load("devenv-fetch")


def git(*args, cwd=None, stdin=None):
    """`stdin` is the path of a file for the standard input of git."""
    with open(stdin or os.devnull, "rb") as standard_input:
        return subprocess.run(["git", *args], cwd=cwd, check=True, stdin=standard_input, capture_output=True,
                              text=True).stdout.strip()


class WrapperTests(unittest.TestCase):
    def setUp(self):
        project = tempfile.TemporaryDirectory()
        self.addCleanup(project.cleanup)
        self.project = Path(project.name)
        (self.project / ".secrets").mkdir()
        for name in ("body.md", "shot.png", ".secrets/key"):
            (self.project / name).write_text("x")
        self.merge_policy = self.project / "gh-merge"
        for name, value in (("PROJECT_DIR", str(self.project)), ("SECRETS_DIR", str(self.project / ".secrets")),
                            ("MERGE_POLICY_PATH", str(self.merge_policy))):
            patcher = mock.patch.object(wrapper, name, value)
            patcher.start()
            self.addCleanup(patcher.stop)

    def run_gh(self, *args, pull=None, view=None):
        """pull: the JSON `gh pr view` answers for the base check of a merge; view: its whole result."""
        stderr = io.StringIO()
        if view is None:
            view = subprocess.CompletedProcess([], 0, json.dumps(pull if pull is not None else {}), "")
        with mock.patch.object(wrapper.os, "execve") as execv, mock.patch.object(sys, "argv", ["gh", *args]), \
                mock.patch.object(sys, "stderr", stderr), \
                mock.patch.object(wrapper.subprocess, "run", return_value=view) as run:
            status = wrapper.main()
        self.view_call = run
        return status, execv, stderr.getvalue()

    def test_allowed_pr_create_reaches_gh_in_canonical_form(self):
        body, shot = self.project / "body.md", self.project / "shot.png"
        status, execv, _ = self.run_gh("pr", "create", "-R", "o/r", "-H", "KD-1-x", "--base=develop",
                                       "-t", "-x: title", "-F", str(body), "--attach", f"{shot}#Before")
        self.assertIsNone(status)
        path, argv, environment = execv.call_args.args
        self.assertEqual((path, argv), (wrapper.GH_BINARY, [
            wrapper.GH_BINARY, "pr", "create", "--repo=o/r", "--head=KD-1-x", "--base=develop",
            "--title=-x: title", f"--body-file={body}", f"--attach={shot}#Before"]))
        self.assertEqual((environment["GH_PAGER"], environment["GH_PROMPT_DISABLED"]), ("cat", "1"))

    def test_edit_and_comment_need_the_change_on_the_command_line(self):
        shot = str(self.project / "shot.png")
        for args in (["pr", "edit", "1", "-R", "o/r"], ["pr", "comment", "1", "-R", "o/r"]):
            with self.subTest(args=args):
                self.assertEqual(self.run_gh(*args)[0], 1)
        for args in (["pr", "edit", "1", "-R", "o/r", "--attach", shot],
                     ["pr", "comment", "1", "-R", "o/r", "--attach", shot]):
            with self.subTest(args=args):
                self.assertIsNone(self.run_gh(*args)[0])

    def test_forbidden_operations_never_start_gh(self):
        for args in (["pr", "merge", "1"], ["pr", "close", "1"], ["pr", "reopen", "1"], ["pr", "review", "1"],
                     ["pr", "-R", "o/r", "merge", "1"], ["api", "repos/o/r"], ["auth", "login"], ["auth", "token"],
                     ["release", "list"], ["repo", "edit", "o/r"], ["co", "1"], []):
            with self.subTest(args=args):
                status, execv, message = self.run_gh(*args)
                self.assertEqual(status, 1)
                execv.assert_not_called()
                self.assertIn("not allowed in a devenv session", message)

    SHA = "0123456789abcdef0123456789abcdef01234567"
    OPEN_INTO_DEVELOP = {"baseRefName": "develop", "state": "OPEN", "isDraft": False}

    def merge(self, *extra, repo="o/r", pull=None, view=None):
        return self.run_gh("pr", "merge", "5", "-R", repo, "--merge", "--match-head-commit", self.SHA, *extra,
                           pull=self.OPEN_INTO_DEVELOP if pull is None else pull, view=view)

    def test_merge_is_refused_without_the_owners_policy(self):
        status, execv, message = self.merge()
        self.assertEqual(status, 1)
        execv.assert_not_called()
        self.assertIn("does not list", message)

    def test_merge_of_a_listed_repository_into_its_base_reaches_gh(self):
        self.merge_policy.write_text("other/repo main\nO/R develop\n")
        status, execv, _ = self.merge()
        self.assertIsNone(status)
        self.assertEqual(execv.call_args.args[1], [wrapper.GH_BINARY, "pr", "merge", "--repo=o/r", "--merge",
                                                   f"--match-head-commit={self.SHA}", "5"])
        self.assertEqual(execv.call_args.args[2]["GH_HOST"], "github.com")
        view_args, view_options = self.view_call.call_args
        self.assertEqual(view_args[0], [wrapper.GH_BINARY, "pr", "view", "5", "--repo=o/r",
                                        "--json=baseRefName,state,isDraft"])
        self.assertEqual(view_options["env"]["GH_HOST"], "github.com")

    def test_merge_into_another_base_or_of_a_pull_request_not_open_is_refused(self):
        self.merge_policy.write_text("o/r develop\n")
        for pull in ({**self.OPEN_INTO_DEVELOP, "baseRefName": "main"}, {**self.OPEN_INTO_DEVELOP, "state": "MERGED"},
                     {**self.OPEN_INTO_DEVELOP, "isDraft": True}, {}, {"baseRefName": "develop"},
                     {"baseRefName": "develop", "state": "OPEN"}, {**self.OPEN_INTO_DEVELOP, "baseRefName": None},
                     [self.OPEN_INTO_DEVELOP]):
            with self.subTest(pull=pull):
                status, execv, _ = self.merge(pull=pull)
                self.assertEqual(status, 1)
                execv.assert_not_called()
        for view in (subprocess.CompletedProcess([], 1, json.dumps(self.OPEN_INTO_DEVELOP), "error"),
                     subprocess.CompletedProcess([], 0, "not json", "")):
            with self.subTest(view=view):
                self.assertEqual(self.merge(view=view)[0], 1)

    def test_merge_help_and_overlong_numbers(self):
        self.merge_policy.write_text("o/r develop\n")
        status, execv, _ = self.run_gh("pr", "merge", "--help")
        self.assertIsNone(status)
        self.assertEqual(execv.call_args.args[1], [wrapper.GH_BINARY, "pr", "merge", "--help"])
        status, execv, _ = self.run_gh("pr", "merge", "1234567890", "-R", "o/r", "--merge", "--match-head-commit",
                                       self.SHA, pull=self.OPEN_INTO_DEVELOP)
        self.assertEqual(status, 1)
        execv.assert_not_called()

    def test_merge_needs_a_merge_commit_of_the_checked_head_and_nothing_else(self):
        self.merge_policy.write_text("o/r develop\n")
        for args in (["pr", "merge", "5", "-R", "o/r", "--match-head-commit", self.SHA],
                     ["pr", "merge", "5", "-R", "o/r", "--merge"],
                     ["pr", "merge", "5", "--merge", "--match-head-commit", self.SHA],
                     ["pr", "merge", "5", "-R", "o/r", "--merge", "--match-head-commit", self.SHA[:7]]):
            with self.subTest(args=args):
                self.assertEqual(self.run_gh(*args, pull=self.OPEN_INTO_DEVELOP)[0], 1)
        for extra in (["--squash"], ["--rebase"], ["--admin"], ["--auto"], ["-d"], ["--delete-branch"],
                      ["--body", "x"], ["--subject", "x"], ["--merge"], [f"--match-head-commit={self.SHA}"],
                      ["-R", "o/r"], ["6"]):
            with self.subTest(extra=extra):
                self.assertEqual(self.merge(*extra)[0], 1)
        self.assertEqual(self.merge(repo="o/x")[0], 1)

    def test_flags_outside_the_policy_are_refused(self):
        for args in (["auth", "status", "--show-token"], ["auth", "status", "-h", "example.com"],
                     ["pr", "comment", "1", "-R", "o/r", "--delete-last"],
                     ["pr", "edit", "1", "-R", "o/r", "--base", "main"],
                     ["pr", "view", "1", "--web"], ["pr", "view", "-Ro/r", "1"],
                     ["pr", "create", "-R", "o/r", "-H", "b", "-B", "develop", "-t", "t", "-b", "x", "--draft"]):
            with self.subTest(args=args):
                self.assertEqual(self.run_gh(*args)[0], 1)

    def test_empty_or_repeated_values_are_refused(self):
        create = ["pr", "create", "-R", "o/r", "-B", "develop", "-t", "t", "-b", "x"]
        for head in (["--head="], ["-H", ""], ["-H"], ["-H", "a", "--head", "b"], ["--head=a", "--head=b"]):
            with self.subTest(head=head):
                self.assertEqual(self.run_gh(*create, *head)[0], 1)

    def test_pr_create_needs_repo_head_base_title_and_one_body(self):
        full = {"-R": "o/r", "-H": "b", "-B": "develop", "-t": "t", "-b": "x"}
        for missing in full:
            with self.subTest(missing=missing):
                args = [part for flag, value in full.items() if flag != missing for part in (flag, value)]
                self.assertEqual(self.run_gh("pr", "create", *args)[0], 1)
        both = [part for flag, value in full.items() for part in (flag, value)] + ["-F", str(self.project / "body.md")]
        self.assertEqual(self.run_gh("pr", "create", *both)[0], 1)

    def test_files_outside_the_project_or_in_its_secrets_are_refused(self):
        outside = self.project / "link.png"
        outside.symlink_to("/etc/hostname")
        for file_args, reason in ((["-F", "/etc/hostname"], "outside"), (["--attach", "/etc/hostname"], "outside"),
                                  (["--attach", str(outside)], "outside"),
                                  (["--attach", str(self.project / ".secrets" / "key")], "outside"),
                                  (["--attach", f"{self.project / 'shot.png'}#a#b"], "more than one #")):
            with self.subTest(file_args=file_args):
                status, _, message = self.run_gh("pr", "comment", "1", "-R", "o/r", *file_args)
                self.assertEqual(status, 1)
                self.assertIn(reason, message)

    def test_standard_input_and_files_that_are_not_regular_are_refused(self):
        self.addCleanup(os.chdir, os.getcwd())
        os.chdir(self.project)
        (self.project / "-").write_text("x")  # so only the meaning of "-" for gh can refuse it
        os.mkfifo(self.project / "pipe.md")
        for file_args, reason in ((["--body-file", "-"], "--body-file -"), (["--attach", "-"], "--attach -"),
                                  (["-F", "pipe.md"], "not an existing file"),
                                  (["--attach", "missing.png"], "not an existing file")):
            with self.subTest(file_args=file_args):
                status, _, message = self.run_gh("pr", "comment", "1", "-R", "o/r", *file_args)
                self.assertEqual(status, 1)
                self.assertIn(reason, message)


class AutoApproveHookTests(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.marker = Path(folder.name) / "gh-auto"
        self.answers = Path(folder.name) / "answers"
        self.answers.mkdir()
        self.permission = self.answers / "gh-auto.json"
        self.mounts = Path(folder.name) / "mountinfo"
        self.mount_answers("ro,noatime")
        for name, value in (("MARKER_PATH", str(self.marker)), ("GH_WRAPPER_PATH", str(ADDON / "gh")),
                            ("PANEL_ANSWERS_PATH", str(self.answers)), ("MOUNTS_PATH", str(self.mounts))):
            patcher = mock.patch.object(hook, name, value)
            patcher.start()
            self.addCleanup(patcher.stop)

    def mount_answers(self, *options_of_each_mount):
        lines = [f"{number} 1 0:5 / {self.answers} {options} - ext4 /dev/sda rw\n"
                 for number, options in enumerate(options_of_each_mount, 40)]
        self.mounts.write_text(f"30 1 0:5 / {self.answers.parent} ro - ext4 /dev/sda rw\n" + "".join(lines))

    def answer(self, command, session_id="session-1", now=1000):
        event = {"tool_name": "Bash", "session_id": session_id, "tool_input": {"command": command}}
        stdout = io.StringIO()
        with mock.patch.object(sys, "stdin", io.StringIO(json.dumps(event))), \
                mock.patch.object(sys, "stdout", stdout), mock.patch.object(hook.time, "time", return_value=now):
            self.assertEqual(hook.main(), 0)
        return json.loads(stdout.getvalue()) if stdout.getvalue() else None

    def test_marked_session_gets_allowed_calls_approved_until_the_end_time(self):
        self.marker.write_text("2000 session-1\n")
        for command in ("gh pr view 12 -R o/r --json title", "gh pr comment 12 -R o/r --body 'Fixes #123'",
                        "devenv-push /app/microservices/ms_x KD-1-x"):
            with self.subTest(command=command):
                self.assertEqual(self.answer(command), hook.ALLOW)
        self.assertIsNone(self.answer("gh pr view 12 -R o/r", now=2000))

    def test_no_answer_without_a_marker_for_this_session(self):
        command = "gh pr view 12 -R o/r"
        self.assertIsNone(self.answer(command))
        for content in ("2000 session-2", "2000", "soon session-1", "2000 session-1 extra"):
            with self.subTest(content=content):
                self.marker.write_text(content)
                self.assertIsNone(self.answer(command))

    def test_in_the_window_another_form_of_a_call_is_refused_with_the_reason(self):
        self.marker.write_text("2000 session-1")
        plain = "ONE plain command"
        for command, reason in (
                ("gh pr view 12 -R o/r; rm -rf x", plain), ("gh pr view 12 -R o/r | cat", plain),
                ("sleep 60; gh run list -R o/r --branch b", plain), ("cd /app/x && gh pr view 12 -R o/r", plain),
                ("devenv-push /app/x b 2>&1 | tail -5", plain), ("cd /app/x\ngh pr view 12 -R o/r", plain),
                ("gh pr list -R o/r --jq '.[] | .title'", plain), ("echo $(gh pr view 12 -R o/r)", plain),
                ("gh pr comment 12 -R o/r --body 'a;b'", plain), ("gh pr create --title 'feat(x): y'", plain),
                ("gh pr view 12 -R 'o/r", plain), ("gh pr list -R o/r --author ~", plain),
                ("gh pr list -R o/r --head KD-*", plain), ("gh pr list -R o/r --author #x", plain),
                ("/usr/bin/gh pr view 12", plain), ("gh pr merge 12 -R o/r", "is not allowed in a devenv session"),
                ("devenv-push /app/x", "exactly two arguments"), ("devenv-push /app/x b c", "exactly two arguments")):
            with self.subTest(command=command):
                decision = self.answer(command)["hookSpecificOutput"]["decision"]
                self.assertEqual(decision["behavior"], "deny")
                self.assertIn(reason, decision["message"])
                self.assertNotIn("interrupt", decision)

    def test_no_answer_for_another_form_outside_the_window_or_for_another_session(self):
        command = "sleep 60; gh run list -R o/r --branch b"
        self.assertIsNone(self.answer(command))
        self.marker.write_text("2000 session-2")
        self.assertIsNone(self.answer(command))
        self.marker.write_text("2000 session-1")
        self.assertIsNone(self.answer(command, now=2000))

    def test_should_allow_and_refuse_as_under_the_marker_while_the_panel_switch_is_on(self):
        self.permission.write_text('{\n  "format": 1\n}\n')
        for session_id in ("session-1", "session-after-clear"):
            self.assertEqual(self.answer("gh pr view 12 -R o/r", session_id), hook.ALLOW)
        decision = self.answer("sleep 60; gh run list -R o/r --branch b")["hookSpecificOutput"]["decision"]
        self.assertEqual(decision["behavior"], "deny")
        self.permission.unlink()
        self.assertIsNone(self.answer("gh pr view 12 -R o/r"))

    def test_should_not_let_a_broken_marker_stop_the_panel_switch(self):
        self.marker.write_text("² session-1", encoding="utf-8")  # a digit for str.isdigit() and no number for int()
        self.assertIsNone(self.answer("gh pr view 12 -R o/r"))
        self.permission.write_text('{"format": 1}')
        self.assertEqual(self.answer("gh pr view 12 -R o/r"), hook.ALLOW)

    def test_should_not_answer_for_a_panel_permission_that_the_session_could_have_made(self):
        self.permission.write_text('{"format": 1}')
        for options in ((), ("rw,noatime",), ("ro", "rw,errors=ro")):
            with self.subTest(options=options):
                self.mount_answers(*options)
                self.assertIsNone(self.answer("gh pr view 12 -R o/r"))
        self.mounts.unlink()
        self.assertIsNone(self.answer("gh pr view 12 -R o/r"))

    def test_should_not_answer_for_a_panel_permission_that_the_panel_does_not_write(self):
        for content in ("", "{}", "[]", '{"format": 2}', '{"format": true}', '{"format": 1, "until": 5}', "\xff",
                        '{"format": 1}' + " " * 200):
            with self.subTest(content=content):
                self.permission.write_text(content, encoding="latin-1")
                self.assertIsNone(self.answer("gh pr view 12 -R o/r"))
        self.permission.unlink()
        elsewhere = self.answers.parent / "elsewhere"
        elsewhere.write_text('{"format": 1}')
        self.permission.symlink_to(elsewhere)
        self.assertIsNone(self.answer("gh pr view 12 -R o/r"))
        self.permission.unlink()
        os.mkfifo(self.permission)
        self.assertIsNone(self.answer("gh pr view 12 -R o/r"))

    def test_should_know_the_read_only_mount_of_a_real_mount_table(self):
        mounted = self.answers.parent / "mounted"
        mounted.mkdir()
        check = ("import importlib.machinery as m, sys; sys.dont_write_bytecode = True; "
                 "print(m.SourceFileLoader('hook', sys.argv[2]).load_module().is_read_only_mount(sys.argv[1]))")
        for remount, expected in (("mount -o remount,bind,ro", "True"), ("true", "False")):
            script = f'mount --bind "$1" "$2" && {remount} "$2" && exec "$3" -I -c "$4" "$2" "$5"'
            run = subprocess.run(["unshare", "-Urm", "sh", "-c", script, "sh", str(self.answers), str(mounted),
                                  sys.executable, check, str(ADDON / "gh-auto-approve")],
                                 capture_output=True, text=True) if shutil.which("unshare") else None
            if run is None or run.returncode:
                self.skipTest("no mount namespace here")
            self.assertEqual(run.stdout.strip(), expected)

    def test_no_answer_for_a_call_that_runs_neither_tool(self):
        self.marker.write_text("2000 session-1")
        self.permission.write_text('{"format": 1}')
        for command in ("grep -n gh notes.md", "git log --grep gh", "cat a | head -3", "echo 'gh pr view 1'",
                        "python3 -c 'print(1)'"):
            with self.subTest(command=command):
                self.assertIsNone(self.answer(command))


class DevenvPushTests(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        root = Path(folder.name)
        self.remote = root / "github" / "owner" / "repo"
        git("init", "--bare", "-q", "-b", "main", str(self.remote))
        patcher = mock.patch.object(devenv_push, "GITHUB_URL", f"file://{root / 'github'}/")
        patcher.start()
        self.addCleanup(patcher.stop)

        self.work = root / "work"
        git("init", "-q", "-b", "main", str(self.work))
        git("remote", "add", "origin", "git@github.com:owner/repo.git", cwd=self.work)
        self.commit("first")
        git("push", "-q", str(self.remote), "main", cwd=self.work)
        git("checkout", "-q", "-b", "KD-1-x", cwd=self.work)
        self.feature = self.commit("feature")

    def commit(self, message):
        git("commit", "-q", "--allow-empty", "-m", message, cwd=self.work)
        return git("rev-parse", "HEAD", cwd=self.work)

    def push(self, branch, folder=None):
        with mock.patch.object(sys, "stderr", io.StringIO()), mock.patch.object(sys, "stdout", io.StringIO()):
            return devenv_push.main([str(folder or self.work), branch])

    def remote_refs(self):
        return git("for-each-ref", "--format=%(refname) %(objectname)", cwd=self.remote)

    def test_sends_the_branch_commit_without_tags_even_after_head_moves(self):
        git("tag", "-a", "v1", "-m", "v1", cwd=self.work)
        git("config", "push.followTags", "true", cwd=self.work)
        git("checkout", "-q", "main", cwd=self.work)
        self.commit("on main, not to be sent")

        self.assertEqual(self.push("KD-1-x"), 0)
        self.assertIn(f"refs/heads/KD-1-x {self.feature}", self.remote_refs())
        self.assertNotIn("refs/tags", self.remote_refs())

    def test_protected_and_default_branches_are_refused(self):
        git("push", "-q", str(self.remote), "KD-1-x", cwd=self.work)
        git("symbolic-ref", "HEAD", "refs/heads/KD-1-x", cwd=self.remote)
        for branch in ("develop", "master", "release/1.0", "release-2"):
            git("branch", branch, cwd=self.work)  # so the protection is the only reason to refuse
        before = self.remote_refs()
        for branch in ("develop", "master", "release/1.0", "release-2", "KD-1-x"):  # the last is the default now
            with self.subTest(branch=branch):
                self.assertEqual(self.push(branch), 1)
        self.assertEqual(self.remote_refs(), before)

    def test_an_origin_on_another_host_is_refused(self):
        before = self.remote_refs()
        git("remote", "set-url", "origin", "git@gitlab.com:owner/repo.git", cwd=self.work)
        self.assertEqual(self.push("KD-1-x"), 1)
        self.assertEqual(self.remote_refs(), before)

    def test_the_repository_config_and_hooks_take_no_part_in_the_push(self):
        elsewhere = self.remote.parents[2] / "elsewhere"
        git("init", "--bare", "-q", str(elsewhere / "owner" / "repo"))
        url = devenv_push.GITHUB_URL + "owner/repo"
        git("config", f"url.file://{elsewhere}/.pushInsteadOf", devenv_push.GITHUB_URL, cwd=self.work)
        git("config", f"remote.{url}.url", str(elsewhere / "owner" / "repo"), cwd=self.work)
        hook_ran = self.remote.parents[2] / "hook-ran"
        hook = self.work / ".git" / "hooks" / "pre-push"
        hook.write_text(f"#!/bin/sh\ntouch {hook_ran}\n")
        hook.chmod(0o755)

        self.assertEqual(self.push("KD-1-x"), 0)
        self.assertIn(f"refs/heads/KD-1-x {self.feature}", self.remote_refs())
        self.assertEqual(git("for-each-ref", cwd=elsewhere / "owner" / "repo"), "")
        self.assertFalse(hook_ran.exists())

    def test_a_branch_that_moved_on_github_is_not_overwritten(self):
        self.assertEqual(self.push("KD-1-x"), 0)
        git("reset", "-q", "--hard", "HEAD~1", cwd=self.work)
        self.commit("other history")
        before = self.remote_refs()
        self.assertNotEqual(self.push("KD-1-x"), 0)
        self.assertEqual(self.remote_refs(), before)

    def test_a_shallow_clone_pushes_after_main_moved_on_github(self):
        git("checkout", "-q", "main", cwd=self.work)
        self.commit("second on main, so the shallow boundary has a parent")
        git("push", "-q", str(self.remote), "main", cwd=self.work)
        shallow = self.remote.parents[2] / "shallow"
        git("clone", "-q", "--depth=1", f"file://{self.remote}", str(shallow))
        git("remote", "set-url", "origin", "git@github.com:owner/repo.git", cwd=shallow)
        git("checkout", "-q", "-b", "KD-2-y", cwd=shallow)
        git("commit", "-q", "--allow-empty", "-m", "shallow feature", cwd=shallow)
        self.commit("main moved on")
        git("push", "-q", str(self.remote), "main", cwd=self.work)

        self.assertEqual(self.push("KD-2-y", folder=shallow), 0)
        self.assertIn("refs/heads/KD-2-y", self.remote_refs())

    def test_a_partial_clone_is_refused_but_a_full_one_with_promisor_false_is_not(self):
        partial = self.remote.parents[2] / "partial"
        git("config", "uploadpack.allowFilter", "true", cwd=self.remote)
        git("clone", "-q", "--filter=blob:none", f"file://{self.remote}", str(partial))
        git("remote", "set-url", "origin", "git@github.com:owner/repo.git", cwd=partial)
        git("checkout", "-q", "-b", "KD-3-z", cwd=partial)
        before = self.remote_refs()
        self.assertEqual(self.push("KD-3-z", folder=partial), 1)
        self.assertEqual(self.remote_refs(), before)
        git("config", "remote.origin.promisor", "false", cwd=self.work)
        self.assertEqual(self.push("KD-1-x"), 0)

    def test_a_folder_below_the_repository_top_is_refused(self):
        (self.work / "sub").mkdir()
        self.assertEqual(self.push("KD-1-x", folder=self.work / "sub"), 1)

    def test_should_start_no_command_of_the_repository_for_a_missing_object(self):
        """The config names a remote that has missing objects, and a program that git would start to ask it."""
        command_ran = self.remote.parents[2] / "command-ran"
        (self.work / ".git" / "refs" / "heads" / "lost").write_text("1" * 40 + "\n")
        for name, value in (("remote.lazy.url", "git@example.com:owner/repo.git"), ("remote.lazy.promisor", "true"),
                            ("core.sshCommand", f"touch {command_ran}; false")):
            git("config", name, value, cwd=self.work)
        self.assertEqual(self.push("lost"), 1)
        self.assertFalse(command_ran.exists())


class DevenvFetchTests(unittest.TestCase):
    """GitHub is a repository in a temporary folder, with a work tree, so a test commits in it directly."""

    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.root = Path(os.path.realpath(folder.name))
        self.github = self.root / "github" / "owner" / "repo"
        git("init", "-q", "-b", "main", str(self.github))
        self.commit("first")
        self.use_server(f"file://{self.root / 'github'}/", "file")
        self.work = self.clone("work")

    def use_server(self, url, protocol):
        for patcher in (mock.patch.object(devenv_fetch.devenv_push, "GITHUB_URL", url),
                        mock.patch.dict(devenv_fetch.devenv_push.GIT_ENVIRONMENT, GIT_ALLOW_PROTOCOL=protocol)):
            patcher.start()
            self.addCleanup(patcher.stop)

    def clone(self, name, *options):
        folder = self.root / name
        git("clone", "-q", *options, f"file://{self.github}", str(folder))
        git("remote", "set-url", "origin", "git@github.com:owner/repo.git", cwd=folder)
        return folder

    def commit(self, message, folder=None):
        """A commit with a file of its own, so that a fetch has more than the commit to bring."""
        folder = folder or self.github
        (folder / f"{message}.txt").write_text(message)
        git("add", ".", cwd=folder)
        git("commit", "-q", "-m", message, cwd=folder)
        return git("rev-parse", "HEAD", cwd=folder)

    def fetch(self, *options, folder=None):
        """(exit code, standard output, error output) of the program, with what git writes to the descriptors itself."""
        with tempfile.TemporaryFile("w+", encoding="utf-8") as output, \
                tempfile.TemporaryFile("w+", encoding="utf-8") as errors:
            saved = [(number, os.dup(number)) for number in (1, 2)]
            try:
                os.dup2(output.fileno(), 1)
                os.dup2(errors.fileno(), 2)
                with mock.patch.object(sys, "stdout", output), mock.patch.object(sys, "stderr", errors):
                    status = devenv_fetch.main([str(folder or self.work), *options])
            finally:
                for number, descriptor in saved:
                    os.dup2(descriptor, number)
                    os.close(descriptor)
            output.seek(0)
            errors.seek(0)
            return status, output.read(), errors.read()

    def recorded_git_runs(self):
        """A patch of Git.run that still runs git. Its mock has the calls, without those of Git.output."""
        git_class = devenv_fetch.devenv_push.Git
        return mock.patch.object(git_class, "run", autospec=True, side_effect=git_class.run)

    def refs(self, folder=None, below="refs/remotes/origin"):
        lines = git("for-each-ref", "--format=%(refname) %(objectname)", below, cwd=folder or self.work)
        refs = dict(line.rsplit(" ", 1) for line in lines.split("\n") if line)
        return {ref[len(below) + 1:]: commit for ref, commit in refs.items() if ref != "refs/remotes/origin/HEAD"}

    def objects(self):
        """Every object of the work repository, once for each pack and each file of its own that holds it."""
        folder = self.work / ".git" / "objects"
        packed = [line.split()[1] for pack in folder.glob("pack/*.idx")
                  for line in git("show-index", cwd=self.work, stdin=pack).splitlines()]
        return packed + [path.parent.name + path.name for path in folder.glob("[0-9a-f][0-9a-f]/*")]

    def unpack_objects(self):
        """Gives every object of the work repository a file of its own."""
        pack_folder = self.work / ".git" / "objects" / "pack"
        for path in list(pack_folder.iterdir()):
            path.rename(self.root / path.name)
        for pack in self.root.glob("*.pack"):
            git("unpack-objects", "-q", cwd=self.work, stdin=pack)

    def test_should_update_and_add_branches_and_leave_tags_and_the_remote_head(self):
        first = self.refs()["main"]
        second = self.commit("second")
        git("tag", "-a", "v1", "-m", "v1", cwd=self.github)
        last_name = "z\u2028\u00a0"  # sorted last, with a line end and a space of Unicode
        git("branch", last_name, cwd=self.github)
        git("update-ref", "refs/heads/HEAD", second, cwd=self.github)

        status, output, _ = self.fetch()
        self.assertEqual(status, 0)
        self.assertEqual(self.refs(), {"main": second, last_name: second})
        self.assertEqual(output, f"devenv-fetch: {devenv_fetch.devenv_push.GITHUB_URL}owner/repo\n"
                                 f"  updated  origin/main  {first[:7]}..{second[:7]}\n"
                                 f"  new      origin/{last_name}  {second[:7]}\n")
        self.assertEqual(self.refs(below="refs/tags"), {})
        self.assertNotIn(git("rev-parse", "v1", cwd=self.github), self.objects())
        self.assertEqual(git("symbolic-ref", "refs/remotes/origin/HEAD", cwd=self.work), "refs/remotes/origin/main")
        self.assertIn("  up to date\n", self.fetch()[1])

    def test_should_leave_everything_but_the_remote_tracking_refs_as_it_was(self):
        (self.work / "stashed.txt").write_text("x")
        git("stash", "-q", "-u", cwd=self.work)
        git("tag", "local-tag", cwd=self.work)
        git("checkout", "-q", "-b", "feature", cwd=self.work)
        self.commit("local", folder=self.work)
        (self.work / "first.txt").write_text("staged")
        git("add", ".", cwd=self.work)
        (self.work / "first.txt").write_text("changed")

        def state():
            files = {name: (self.work / name).read_bytes() for name in ("first.txt", ".git/HEAD", ".git/index",
                                                                        ".git/config")}
            refs = git("for-each-ref", cwd=self.work).splitlines()
            return files, [ref for ref in refs if "refs/remotes/origin/" not in ref], os.listdir(self.work / ".git")

        before = state()
        second = self.commit("second")
        self.assertEqual(self.fetch()[0], 0)
        self.assertEqual(self.refs()["main"], second)
        self.assertEqual(state(), before)

    def test_should_run_no_hook_and_follow_no_setting_of_the_repository(self):
        marks = self.root / "marks"
        marks.mkdir()
        other_server = self.root / "other" / "owner" / "repo"
        git("clone", "-q", str(self.github), str(other_server))
        self.commit("from the other server", folder=other_server)
        url = devenv_fetch.devenv_push.GITHUB_URL
        hooks = self.root / "hooks"
        hooks.mkdir()
        for folder in (hooks, self.work / ".git" / "hooks"):
            hook_file = folder / "reference-transaction"
            hook_file.write_text(f"#!/bin/sh\ntouch {marks}/hook\n")
            hook_file.chmod(0o755)
        for name, value in ((f"url.file://{self.root / 'other'}/.insteadOf", url),
                            (f"remote.{url}owner/repo.url", str(other_server)), ("core.hooksPath", str(hooks)),
                            *((name, f"touch {marks}/{name}; false") for name in (
                                "core.sshCommand", "core.fsmonitor", "core.alternateRefsCommand", "core.askPass",
                                "credential.helper", "uploadpack.packObjectsHook"))):
            git("config", name, value, cwd=self.work)
        second = self.commit("second")
        git("branch", "new", cwd=self.github)

        self.assertEqual(self.fetch()[0], 0)
        self.assertEqual(os.listdir(marks), [])
        self.assertEqual(self.refs(), {"main": second, "new": second})

    def test_should_replace_or_remove_a_symbolic_ref_and_not_the_branch_it_names(self):
        local = {"main": self.refs()["main"], "other": self.refs()["main"]}
        git("branch", "other", cwd=self.work)
        git("symbolic-ref", "refs/remotes/origin/main", "refs/heads/main", cwd=self.work)
        git("symbolic-ref", "refs/remotes/origin/gone", "refs/heads/other", cwd=self.work)
        second = self.commit("second")

        self.assertEqual(self.fetch("--prune")[0], 0)
        self.assertEqual(self.refs(below="refs/heads"), local)
        self.assertEqual(self.refs(), {"main": second})
        self.assertEqual((self.work / ".git/refs/remotes/origin/main").read_text(), second + "\n")

    def test_should_make_a_symbolic_ref_plain_also_when_its_commit_is_right(self):
        first = self.refs()["main"]
        git("symbolic-ref", "refs/remotes/origin/main", "refs/heads/main", cwd=self.work)
        status, output, _ = self.fetch()
        self.assertEqual(status, 0)
        self.assertIn("  plain    origin/main  (was a symbolic ref)\n", output)
        self.commit("local", folder=self.work)
        self.assertEqual(self.refs(), {"main": first})
        self.assertIn("  up to date\n", self.fetch()[1])

    def test_should_replace_a_symbolic_ref_to_a_missing_branch(self):
        first = self.refs()["main"]
        git("symbolic-ref", "refs/remotes/origin/main", "refs/heads/missing", cwd=self.work)
        self.assertEqual(self.fetch()[0], 0)
        self.assertEqual(self.refs(), {"main": first})
        self.assertEqual(self.refs(below="refs/heads"), {"main": first})

    def test_should_not_put_an_older_commit_over_the_result_of_a_newer_run(self):
        self.commit("second")
        real_fetch, newer = devenv_fetch.fetch, []

        def slow_fetch(transport, url):
            status = real_fetch(transport, url)
            newer.append(self.commit("third"))
            with mock.patch.object(devenv_fetch, "fetch", real_fetch):
                self.assertEqual(self.fetch()[0], 0)
            return status

        with mock.patch.object(devenv_fetch, "fetch", slow_fetch):
            status, _, message = self.fetch()
        self.assertEqual((status, self.refs()), (3, {"main": newer[0]}))
        self.assertIn("run the command again", message)

    def test_should_give_the_pack_to_git_as_an_open_file_and_report_a_read_error(self):
        before = self.refs()
        second = self.commit("second")
        with mock.patch.object(devenv_fetch.glob, "glob", return_value=[str(self.root / "missing.pack")]):
            status, _, message = self.fetch()
        self.assertEqual((status, self.refs()), (3, before))
        self.assertIn("missing.pack", message)

        with self.recorded_git_runs() as run:
            self.assertEqual(self.fetch()[0], 0)
        self.assertEqual(self.refs(), {"main": second})
        imports = [call for call in run.call_args_list if "index-pack" in call[0]]
        self.assertEqual([call[1].get("input") for call in imports], [None])  # bytes would be the pack in memory

    def test_should_report_a_gone_branch_and_remove_it_only_with_prune(self):
        first = self.commit("on a branch")
        git("branch", "old", cwd=self.github)
        self.fetch()
        git("branch", "-D", "old", cwd=self.github)

        status, output, _ = self.fetch()
        self.assertEqual((status, self.refs()), (0, {"main": first, "old": first}))
        self.assertIn("  gone     origin/old  (kept; --prune removes it)\n", output)
        status, output, _ = self.fetch("--prune")
        self.assertEqual((status, self.refs()), (0, {"main": first}))
        self.assertIn(f"  removed  origin/old  (was {first[:7]})\n", output)

    def test_should_follow_a_branch_that_became_a_folder_and_back_only_with_prune(self):
        first = self.refs()["main"]
        for old, new in (("x", "x/y"), ("x/y", "x")):
            with self.subTest(old=old, new=new):
                git("branch", old, cwd=self.github)
                self.assertEqual(self.fetch("--prune")[0], 0)
                git("branch", "-D", old, cwd=self.github)
                self.commit(f"before {new.replace('/', '-')}")
                git("branch", new, cwd=self.github)

                before, packs = self.refs(), self.pack_names()
                status, _, message = self.fetch()
                self.assertEqual((status, self.refs(), self.pack_names()), (3, before, packs))
                self.assertIn("--prune", message)
                self.assertEqual(self.fetch("--prune")[0], 0)
                self.assertEqual(self.refs(), self.refs(folder=self.github, below="refs/heads"))
                git("branch", "-D", new, cwd=self.github)

    def pack_names(self):
        return sorted(os.listdir(self.work / ".git" / "objects" / "pack"))

    def test_should_work_without_new_objects_and_with_an_empty_server(self):
        first, packs = self.refs()["main"], self.pack_names()
        git("branch", "new", cwd=self.github)
        git("branch", "-m", "main", "renamed", cwd=self.github)
        self.assertEqual(self.fetch("--prune")[0], 0)
        self.assertEqual(self.refs(), {"new": first, "renamed": first})

        git("update-ref", "-d", "refs/heads/new", cwd=self.github)
        git("update-ref", "-d", "refs/heads/renamed", cwd=self.github)
        self.assertEqual(self.fetch()[0], 0)
        self.assertEqual(self.refs(), {"new": first, "renamed": first})
        self.assertEqual(self.fetch("--prune")[0], 0)
        self.assertEqual(self.refs(), {})
        self.assertEqual(self.pack_names(), packs)

    def test_should_change_no_other_ref_when_one_moved_during_the_update(self):
        """The first call has removed x, which stood in the way of x/y. Then another program moves main."""
        first = self.commit("start")
        for branch in ("a", "gone", "x"):
            git("branch", branch, cwd=self.github)
        self.fetch()
        for branch in ("gone", "x"):
            git("branch", "-D", branch, cwd=self.github)
        self.commit("second")
        git("branch", "-f", "a", cwd=self.github)
        git("branch", "x/y", cwd=self.github)
        moved = self.commit("by another program", folder=self.work)
        real_run, update_calls = devenv_fetch.devenv_push.Git.run, []

        def run(repository, *args, **options):
            if args[0] == "update-ref":
                update_calls.append(args)
                if len(update_calls) == 2:
                    git("update-ref", "refs/remotes/origin/main", moved, cwd=self.work)
            return real_run(repository, *args, **options)

        with mock.patch.object(devenv_fetch.devenv_push.Git, "run", run):
            status, _, message = self.fetch("--prune")
        self.assertEqual((status, self.refs()), (3, {"a": first, "gone": first, "main": moved}))
        self.assertIn("already removed: origin/x", message)
        self.assertEqual(self.fetch("--prune")[0], 0)
        self.assertEqual(self.refs(), self.refs(folder=self.github, below="refs/heads"))

    def test_should_name_the_removed_branches_when_git_cannot_start_the_second_call(self):
        git("branch", "x", cwd=self.github)
        self.fetch()
        git("branch", "-D", "x", cwd=self.github)
        git("branch", "x/y", cwd=self.github)
        real_change_refs, calls = devenv_fetch.change_refs, []

        def change_refs(work, lines):
            calls.append(lines)
            if len(calls) == 2:
                raise OSError("no more processes")
            real_change_refs(work, lines)

        with mock.patch.object(devenv_fetch, "change_refs", change_refs):
            status, _, message = self.fetch("--prune")
        self.assertEqual(status, 3)
        self.assertIn("no more processes; already removed: origin/x", message)

    def test_should_bring_the_whole_history_of_new_branches_into_a_shallow_clone(self):
        git("branch", "older", cwd=self.github)
        self.commit("second")
        shallow = self.clone("shallow", "--depth=1")
        boundary = (shallow / ".git" / "shallow").read_text()
        third = self.commit("third")
        git("checkout", "-q", "older", cwd=self.github)
        self.commit("from before the boundary")
        git("checkout", "-q", "--orphan", "own", cwd=self.github)
        self.commit("own first")
        self.commit("own second")

        self.assertEqual(self.fetch(folder=shallow)[0], 0)
        self.assertEqual(self.refs(folder=shallow)["main"], third)
        for branch, commits in (("main", 2), ("older", 2), ("own", 2)):
            with self.subTest(branch=branch):  # --objects reads every commit and folder, and fails when one is missing
                git("rev-list", "--objects", f"origin/{branch}", cwd=shallow)
                self.assertEqual(git("rev-list", "--count", f"origin/{branch}", cwd=shallow), str(commits))
        self.assertEqual((shallow / ".git" / "shallow").read_text(), boundary)

    def test_should_bring_only_new_objects_to_a_linked_worktree_and_its_repository(self):
        worktree = self.root / "worktree"
        git("worktree", "add", "-q", "-b", "feature", str(worktree), cwd=self.work)
        self.unpack_objects()
        second = self.commit("second")
        self.assertEqual(self.fetch(folder=worktree)[0], 0)
        for folder in (self.work, worktree):
            self.assertEqual(git("show", "--format=%H", "--no-patch", "origin/main", cwd=folder), second)
        self.assertCountEqual(self.objects(), set(self.objects()))

    def test_should_handle_two_thousand_branches(self):
        first = self.refs()["main"]
        names = [f"team/branch-{number}" for number in range(2000)]
        lines = "".join(f"create refs/heads/{name} {first}\n" for name in names)
        subprocess.run(["git", "update-ref", "--stdin"], cwd=self.github, input=lines, text=True, check=True)
        with self.recorded_git_runs() as run:
            self.assertEqual(self.fetch()[0], 0)
        self.assertEqual(self.refs(), {"main": first, **dict.fromkeys(names, first)})
        self.assertEqual(sum("update-ref" in call[0] for call in run.call_args_list), 1)

    def test_should_refuse_before_the_network(self):
        before = self.refs()
        (self.work / "sub").mkdir()
        partial = self.clone("partial")
        git("config", "remote.origin.promisor", "true", cwd=partial)
        elsewhere = self.clone("elsewhere")
        git("remote", "set-url", "origin", "git@gitlab.com:owner/repo.git", cwd=elsewhere)
        self.commit("second")
        for folder, options, reason in ((self.work / "sub", [], "not the top folder"), (partial, [], "partial clone"),
                                        (elsewhere, [], "not one github.com"), (self.work, ["main"], "usage:"),
                                        (self.work, ["--prune", "main"], "usage:")):
            with self.subTest(folder=folder.name, options=options), mock.patch.object(devenv_fetch, "fetch") as network:
                status, output, message = self.fetch(*options, folder=folder)
                network.assert_not_called()
                self.assertEqual((status, output), (1, ""))
                self.assertIn(reason, message)
        for folder in (self.work, partial, elsewhere):
            self.assertEqual(self.refs(folder=folder), before)

    def test_should_use_no_protocol_but_https(self):
        program = load("devenv-fetch")  # without the change of setUp
        stderr = io.StringIO()
        with mock.patch.object(program.devenv_push, "GITHUB_URL", f"file://{self.root / 'github'}/"), \
                mock.patch.object(sys, "stdout", io.StringIO()), mock.patch.object(sys, "stderr", stderr):
            self.assertEqual(program.main([str(self.work)]), 2)
        self.assertIn("transport 'file' not allowed", stderr.getvalue())

    def test_should_ask_the_credential_helper_and_never_print_the_token(self):
        token = "made-up-token-of-this-test"
        encoded = base64.b64encode(f"x:{token}".encode()).decode()
        server = self.server_that_refuses_every_login()
        trace = {"GIT_TRACE_CURL": "1", "GIT_TRACE_REDACT": "0"}  # would print the login if git got it
        for helper_answer, seen, hint in (
                (f"username=x\npassword={token}\n", [None, f"Basic {encoded}"], False), ("", [None], True)):
            with self.subTest(helper_answer=helper_answer):
                server.logins.clear()
                self.use_credential_helper(helper_answer, server.server_port)
                with mock.patch.dict(os.environ, trace):
                    status, output, message = self.fetch()
                self.assertEqual(status, 2)
                self.assertEqual(list(dict.fromkeys(server.logins)), seen)  # git may ask twice without a login
                self.assertIn("127.0.0.1", message)  # git's own message is passed on
                self.assertEqual("no GitHub login" in message, hint)
                for secret in (token, encoded):
                    self.assertNotIn(secret, output + message)

    def server_that_refuses_every_login(self):
        class Handler(BaseHTTPRequestHandler):
            def do_GET(self):
                self.server.logins.append(self.headers["Authorization"])
                self.send_response(401)
                self.send_header("WWW-Authenticate", 'Basic realm="test"')
                self.send_header("Content-Length", "0")
                self.end_headers()

            def log_message(self, *args):
                pass

        server = HTTPServer(("127.0.0.1", 0), Handler)
        server.logins = []
        thread = threading.Thread(target=server.serve_forever)
        thread.start()
        for cleanup in (server.server_close, thread.join, server.shutdown):  # they run in the opposite order
            self.addCleanup(cleanup)
        return server

    def use_credential_helper(self, answer, port):
        """The program names its helper for https://github.com only; here the local server stands for that address."""
        answer_file = self.root / "answer"
        answer_file.write_text(answer)
        address = f"http://127.0.0.1:{port}"
        self.use_server(f"{address}/", "http")
        push_program = devenv_fetch.devenv_push
        real_repository = push_program.transport_repository

        def transport_repository(*args):
            transport = real_repository(*args)
            transport.command = [part.replace("https://github.com", address) for part in transport.command]
            return transport

        for name, value in (("CREDENTIAL_HELPER", f"!cat {answer_file}; :"),
                            ("transport_repository", transport_repository)):
            patcher = mock.patch.object(push_program, name, value)
            patcher.start()
            self.addCleanup(patcher.stop)


class ClaudeCodeRuleTests(unittest.TestCase):
    def test_should_allow_devenv_fetch_by_its_full_path_only(self):
        rules = json.loads((ADDON / "managed-settings.json").read_text())["permissions"]

        def matching(command):
            return [kind for kind, patterns in sorted(rules.items())
                    if any(fnmatch.fnmatchcase(f"Bash({command})", pattern) for pattern in patterns)]

        self.assertEqual(matching("/opt/devenv/bin/devenv-fetch /app --prune"), ["allow"])
        for command in ("devenv-fetch /app", "/app/devenv-fetch /app", "/opt/devenv/bin/devenv-push /app x"):
            with self.subTest(command=command):
                self.assertNotIn("allow", matching(command))


if __name__ == "__main__":
    unittest.main()
