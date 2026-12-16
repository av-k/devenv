#!/usr/bin/env python3
"""Run with python3 tests/test_gh_addon.py. gh itself is not called: the wrapper's exec is replaced."""

import importlib.machinery
import importlib.util
import io
import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile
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


def git(*args, cwd=None):
    return subprocess.run(["git", *args], cwd=cwd, check=True, capture_output=True, text=True).stdout.strip()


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
        for name, value in (("MARKER_PATH", str(self.marker)), ("GH_WRAPPER_PATH", str(ADDON / "gh"))):
            patcher = mock.patch.object(hook, name, value)
            patcher.start()
            self.addCleanup(patcher.stop)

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

    def test_no_answer_for_a_call_that_runs_neither_tool(self):
        self.marker.write_text("2000 session-1")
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


if __name__ == "__main__":
    unittest.main()
