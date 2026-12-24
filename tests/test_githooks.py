#!/usr/bin/env python3
"""Run with python3 tests/test_githooks.py. Real git, in temporary folders only; no image is needed.

The image is modelled by a folder with links to githooks/dispatch under the names the Dockerfile links, named in
GIT_CONFIG_PARAMETERS. The project checks come from DEVENV_PROJECT_GITHOOKS, never from the real workspace."""

import os
from pathlib import Path
import re
import shutil
import subprocess
import tempfile
import unittest

REPOSITORY = Path(__file__).resolve().parent.parent
DISPATCH = REPOSITORY / "githooks" / "dispatch"
NAMES = ["applypatch-msg", "pre-applypatch", "post-applypatch", "pre-commit", "pre-merge-commit",
         "prepare-commit-msg", "commit-msg", "post-commit", "pre-rebase", "post-checkout", "post-merge", "pre-push",
         "pre-auto-gc", "post-rewrite", "sendemail-validate"]


class DispatchTests(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.root = Path(folder.name).resolve()
        self.log = self.root / "log"
        self.shared = self.root / "shared"
        self.checks = self.root / "checks"
        self.shared.mkdir()
        self.checks.mkdir()
        for name in NAMES:
            (self.shared / name).symlink_to(DISPATCH)
        self.environment = self.clean_environment()
        self.repo = self.new_repository(self.root / "repo")

    def clean_environment(self):
        """The caller's environment without any GIT_ variable, then the variables of the image."""
        config = self.root / "gitconfig"
        config.write_text("[protocol \"file\"]\n\tallow = always\n")
        environment = {key: value for key, value in os.environ.items() if not key.startswith("GIT_")}
        environment.update(
            HOME=str(self.root), GIT_CONFIG_GLOBAL=str(config), GIT_CONFIG_NOSYSTEM="1", GIT_EDITOR="true",
            GIT_AUTHOR_NAME="t", GIT_AUTHOR_EMAIL="t@t", GIT_COMMITTER_NAME="t", GIT_COMMITTER_EMAIL="t@t",
            GIT_CEILING_DIRECTORIES=str(self.root), GIT_CONFIG_PARAMETERS=self.entry(self.shared),
            DEVENV_PROJECT_GITHOOKS=str(self.checks), HOOK_LOG=str(self.log))
        return environment

    def entry(self, folder):
        """core.hooksPath as the image writes it in GIT_CONFIG_PARAMETERS."""
        return f"'core.hooksPath'='{folder}'"

    def run_in(self, folder, *command, **variables):
        return subprocess.run([str(part) for part in command], cwd=folder, env={**self.environment, **variables},
                              capture_output=True, text=True, timeout=30)

    def git(self, *args, cwd=None, **variables):
        done = self.run_in(cwd or self.repo, "git", *args, **variables)
        self.assertEqual(done.returncode, 0, f"git {args}: {done.stderr}")
        return done.stdout.strip()

    def new_repository(self, path, *options):
        self.git("init", "-q", "-b", "main", *options, path, cwd=self.root)
        return path

    def hook(self, folder, name, body="", label=None):
        """A hook that writes `label` to the log and then runs `body`."""
        folder.mkdir(parents=True, exist_ok=True)
        path = folder / name
        path.write_text(f'#!/bin/sh\necho "{label or name}" >> "$HOOK_LOG"\n{body}\n')
        path.chmod(0o755)
        return path

    def own_hook(self, name, body="", folder=None):
        return self.hook(folder or self.repo / ".git" / "hooks", name, body, f"own {name}")

    def check_hook(self, name, body=""):
        return self.hook(self.checks, name, body, f"check {name}")

    def logged(self):
        lines = self.log.read_text().splitlines() if self.log.exists() else []
        self.log.unlink(missing_ok=True)
        return lines

    def commit(self, *extra, cwd=None, **variables):
        return self.run_in(cwd or self.repo, "git", "commit", "-q", "--allow-empty", "-m", "one", *extra,
                           **variables)

    def test_own_hook_runs_before_the_project_check(self):
        self.own_hook("commit-msg")
        self.check_hook("commit-msg")
        done = self.commit()
        self.assertEqual((done.returncode, done.stderr), (0, ""))
        self.assertEqual(self.logged(), ["own commit-msg", "check commit-msg"])

    def test_failing_own_hook_ends_the_hook_with_its_code(self):
        self.own_hook("commit-msg", "exit 7")
        self.check_hook("commit-msg")
        done = self.run_in(self.repo, self.shared / "commit-msg", "message")
        self.assertEqual(done.returncode, 7)
        self.assertEqual(self.logged(), ["own commit-msg"])
        self.assertNotEqual(self.commit().returncode, 0)

    def test_failing_project_check_stops_the_commit(self):
        self.own_hook("commit-msg")
        self.check_hook("commit-msg", "echo refused >&2\nexit 3")
        done = self.commit()
        self.assertNotEqual(done.returncode, 0)
        self.assertIn("refused", done.stderr)
        self.assertNotEqual(self.run_in(self.repo, "git", "rev-parse", "--verify", "-q", "HEAD").returncode, 0)

    def test_project_check_sees_the_message_the_own_hook_leaves(self):
        self.own_hook("commit-msg", 'echo added-by-own >> "$1"')
        self.check_hook("commit-msg", 'grep added "$1" >> "$HOOK_LOG"')
        self.assertEqual(self.commit().returncode, 0)
        self.assertEqual(self.logged(), ["own commit-msg", "check commit-msg", "added-by-own"])

    def test_arguments_reach_both_hooks(self):
        body = 'for arg in "$@"; do echo "<$arg>" >> "$HOOK_LOG"; done'
        self.own_hook("prepare-commit-msg", body)
        self.check_hook("prepare-commit-msg", body)
        done = self.run_in(self.repo, self.shared / "prepare-commit-msg", "a file", "message", "")
        self.assertEqual(done.returncode, 0)
        arguments = ["<a file>", "<message>", "<>"]
        self.assertEqual(self.logged(), ["own prepare-commit-msg", *arguments, "check prepare-commit-msg", *arguments])

    def test_own_hook_is_called_by_its_own_path(self):
        """git alone passes a relative path; after exec, bash passes the absolute one of the same file."""
        hook = self.own_hook("commit-msg", 'echo "$0" >> "$HOOK_LOG"')
        for check in (False, True):
            with self.subTest(check=check):
                if check:
                    self.check_hook("commit-msg")
                self.assertEqual(self.commit().returncode, 0)
                self.assertEqual((self.repo / self.logged()[1]).resolve(), hook)
                self.assertFalse(hook.is_symlink())

    def test_own_hook_can_source_a_file_next_to_itself(self):
        self.own_hook("commit-msg", '. "$(dirname "$0")/helper.sh"')
        (self.repo / ".git" / "hooks" / "helper.sh").write_text('echo helped >> "$HOOK_LOG"\n')
        for check in (False, True):
            if check:
                self.check_hook("commit-msg")
            self.assertEqual(self.commit().returncode, 0)
            self.assertIn("helped", self.logged())

    def test_stdin_reaches_the_own_hook_and_not_the_project_check(self):
        self.commit()
        self.own_hook("post-rewrite", 'echo "$1 $(wc -w) words" >> "$HOOK_LOG"')
        self.assertEqual(self.commit("--amend", GIT_COMMITTER_DATE="2001-01-01T00:00:00Z").returncode, 0)
        self.assertEqual(self.logged(), ["own post-rewrite", "amend 2 words"])
        self.check_hook("post-rewrite", 'echo "$(wc -w) words" >> "$HOOK_LOG"')
        self.assertEqual(self.commit("--amend", GIT_COMMITTER_DATE="2002-01-01T00:00:00Z").returncode, 0)
        self.assertEqual(self.logged(), ["own post-rewrite", "amend 2 words", "check post-rewrite", "0 words"])
        (self.repo / ".git" / "hooks" / "post-rewrite").unlink()
        self.assertEqual(self.commit("--amend", GIT_COMMITTER_DATE="2003-01-01T00:00:00Z").returncode, 0)
        self.assertEqual(self.logged(), ["check post-rewrite", "0 words"])

    def test_own_hook_in_a_local_hooks_path(self):
        relative, absolute = self.repo / ".githooks", self.root / "elsewhere"
        for value, folder in ((".githooks", relative), (str(absolute), absolute), (".", self.repo)):
            with self.subTest(value=value):
                self.git("config", "core.hooksPath", value)
                hook = self.own_hook("commit-msg", folder=folder)
                self.assertEqual(self.commit().returncode, 0)
                self.assertEqual(self.logged(), ["own commit-msg"])
                hook.unlink()

    def test_call_from_a_subfolder_finds_the_own_hook(self):
        below = self.repo / "below"
        below.mkdir()
        for value, folder in ((None, self.repo / ".git" / "hooks"), (".githooks", self.repo / ".githooks")):
            with self.subTest(value=value):
                if value:
                    self.git("config", "core.hooksPath", value)
                self.own_hook("pre-commit", folder=folder)
                self.assertEqual(self.run_in(below, self.shared / "pre-commit").returncode, 0)
                self.assertEqual(self.logged(), ["own pre-commit"])

    def test_linked_worktree_and_submodule_run_their_hooks(self):
        self.commit()
        self.git("worktree", "add", "-q", "-b", "side", self.root / "tree")
        self.own_hook("commit-msg")
        self.check_hook("commit-msg")
        self.assertEqual(self.commit(cwd=self.root / "tree").returncode, 0)
        self.assertEqual(self.logged(), ["own commit-msg", "check commit-msg"])
        self.git("submodule", "add", "-q", self.repo, "module")
        self.logged()
        self.own_hook("commit-msg", folder=self.repo / ".git" / "modules" / "module" / "hooks")
        self.assertEqual(self.commit(cwd=self.repo / "module").returncode, 0)
        self.assertEqual(self.logged(), ["own commit-msg", "check commit-msg"])

    def checkout_hook(self, folder):
        """A post-checkout hook that says when it runs in the tree that `worktree_add` makes."""
        return self.own_hook("post-checkout", f'[ "$PWD" = "{self.root}/tree" ] && echo in-new-tree >> "$HOOK_LOG"',
                             folder=folder)

    def worktree_add(self, commit="HEAD", cwd=None, **variables):
        """The log of `git worktree add`; the tree is removed again."""
        tree = self.root / "tree"
        self.git("worktree", "add", "-q", "--detach", tree, commit, cwd=cwd, **variables)
        self.git("worktree", "remove", tree, GIT_CONFIG_PARAMETERS="")
        return self.logged()

    def test_worktree_add_runs_the_hook_of_the_git_folder(self):
        self.commit()
        self.checkout_hook(self.repo / ".git" / "hooks")
        self.assertEqual(self.worktree_add(), ["own post-checkout", "in-new-tree"])

    def test_worktree_add_reads_a_relative_hooks_path_where_git_reads_it(self):
        """The hook is only in the checkout the command starts in, and runs in the new tree."""
        self.commit()
        self.git("config", "core.hooksPath", ".githooks")
        self.checkout_hook(self.repo / ".githooks")
        below = self.repo / "below"
        below.mkdir()
        for folder in (self.repo, below):
            with self.subTest(folder=folder.name):
                native = self.worktree_add(cwd=folder, GIT_CONFIG_PARAMETERS="")
                self.assertEqual(native, ["own post-checkout", "in-new-tree"])
                self.assertEqual(self.worktree_add(cwd=folder), native)

    def test_worktree_add_does_not_run_a_hook_that_only_the_new_tree_has(self):
        self.commit()
        self.git("checkout", "-q", "-b", "side")
        self.checkout_hook(self.repo / ".githooks")
        self.git("add", ".githooks")
        self.git("commit", "-q", "-m", "hook")
        self.git("checkout", "-q", "main")
        self.git("config", "core.hooksPath", ".githooks")
        self.logged()
        self.assertFalse((self.repo / ".githooks" / "post-checkout").exists())
        native = self.worktree_add("side", GIT_CONFIG_PARAMETERS="")
        self.assertEqual(native, [])
        self.assertEqual(self.worktree_add("side"), native)

    def test_bare_repository_runs_its_own_hook(self):
        bare = self.new_repository(self.root / "bare.git", "--bare")
        self.own_hook("pre-auto-gc", folder=bare / "hooks")
        self.git("hook", "run", "pre-auto-gc", cwd=bare)
        self.assertEqual(self.logged(), ["own pre-auto-gc"])

    def test_nothing_to_run_is_silent_success(self):
        for folder, checks in ((self.repo, self.checks), (self.repo, self.root / "missing"), (self.root, self.checks)):
            with self.subTest(folder=folder, checks=checks):
                done = self.run_in(folder, self.shared / "commit-msg", "message",
                                   DEVENV_PROJECT_GITHOOKS=str(checks))
                self.assertEqual((done.returncode, done.stdout, done.stderr), (0, "", ""))

    def test_hooks_that_are_not_executable_do_not_run(self):
        self.own_hook("commit-msg").chmod(0o644)
        self.check_hook("commit-msg").chmod(0o644)
        self.assertEqual(self.commit().returncode, 0)
        self.assertEqual(self.logged(), [])

    def test_own_hook_environment_is_the_callers(self):
        self.commit()
        (self.repo / "file").write_text("x")
        self.git("add", "file")
        self.own_hook("pre-commit", 'env > "$HOOK_LOG.env"')
        dump = Path(f"{self.log}.env")

        # Names that a script would like to use for itself must reach the hook as they are.
        exported = dict.fromkeys(("name", "check", "own", "entry", "others", "caller", "parent"), "callers")

        # git gives a hook the author date of its commit. The two commits can fall into two seconds, so both
        # get the same date from the caller.
        def environment(**variables):
            variables.update(exported, GIT_AUTHOR_DATE="@1700000000 +0000")
            self.assertEqual(self.run_in(self.repo, "git", "commit", "-q", "-m", "two", "--", "file",
                                         **variables).returncode, 0)
            self.git("reset", "-q", "--soft", "HEAD~1", GIT_CONFIG_PARAMETERS="")
            return dict(line.split("=", 1) for line in dump.read_text().splitlines() if "=" in line)

        dispatched, native = environment(), environment(GIT_CONFIG_PARAMETERS="")
        self.assertEqual(dispatched["GIT_CONFIG_PARAMETERS"], self.entry(self.shared))
        self.assertIn("next-index", dispatched["GIT_INDEX_FILE"])
        self.assertEqual({key: dispatched[key] for key in exported}, exported)
        shell_state = {"_", "SHLVL", "PWD", "OLDPWD", "GIT_CONFIG_PARAMETERS", "GIT_INDEX_FILE"}
        self.assertEqual({key: value for key, value in dispatched.items() if key not in shell_state},
                         {key: value for key, value in native.items() if key not in shell_state})

    def test_commit_with_a_callers_option_runs_both_hooks(self):
        self.own_hook("commit-msg", 'echo "$GIT_CONFIG_PARAMETERS" >> "$HOOK_LOG"')
        self.check_hook("commit-msg")
        done = self.run_in(self.repo, "git", "-c", "user.name=x", "commit", "-q", "--allow-empty", "-m", "one")
        self.assertEqual((done.returncode, done.stderr), (0, ""))
        variable = f"{self.entry(self.shared)} 'user.name'='x'"
        self.assertEqual(self.logged(), ["own commit-msg", variable, "check commit-msg"])

    def test_lookup_gets_the_variable_without_the_images_entry_only(self):
        """A stand-in for git, first in PATH, writes down the variable that the lookup gets. It answers with a
        path, so it is asked only once."""
        seen = self.root / "seen"
        stand_in = self.hook(self.root / "stand-in", "git",
                             f'printf "%s" "$GIT_CONFIG_PARAMETERS" > "{seen}"\necho none/commit-msg')
        ours, option = self.entry(self.shared), "'user.name'='x'"
        other = self.entry(f"{self.shared}-other")
        cases = ((ours, ""), (f"{ours} {option}", option), (f"{ours} {option} {ours}", f"{option} {ours}"),
                 (f"{option} {ours}", f"{option} {ours}"), (other, other), ("", ""))
        for variable, lookup in cases:
            with self.subTest(variable=variable):
                done = self.run_in(self.repo, self.shared / "commit-msg", "message", GIT_CONFIG_PARAMETERS=variable,
                                   PATH=f"{stand_in.parent}:{self.environment['PATH']}")
                self.assertEqual(done.returncode, 0)
                self.assertEqual(seen.read_text(), lookup)

    def test_lookup_follows_a_callers_own_hooks_path(self):
        self.own_hook("commit-msg", folder=self.root / "callers")
        variable = f"{self.entry(self.shared)} {self.entry(self.root / 'callers')}"
        done = self.run_in(self.repo, self.shared / "commit-msg", "message", GIT_CONFIG_PARAMETERS=variable)
        self.assertEqual(done.returncode, 0)
        self.assertEqual(self.logged(), ["own commit-msg"])

    def test_other_forms_of_the_variable_still_run_the_own_hook(self):
        """git accepts these forms, and the dispatcher cannot cut its entry from them."""
        self.own_hook("commit-msg")
        self.check_hook("commit-msg")
        ours, option = self.entry(self.shared), "'user.name'='x'"
        for variable in (f"{option} {ours}", f"{ours}  {option}", f"'core.hooksPath={self.shared}'"):
            with self.subTest(variable=variable):
                done = self.commit(GIT_CONFIG_PARAMETERS=variable)
                self.assertEqual((done.returncode, done.stderr), (0, ""))
                self.assertEqual(self.logged(), ["own commit-msg", "check commit-msg"])

    def test_bash_startup_file_of_the_caller_is_not_read(self):
        startup = self.root / "bash-env"
        startup.write_text("echo from-bash-env\n")
        done = self.run_in(self.repo, self.shared / "commit-msg", "message", BASH_ENV=str(startup))
        self.assertEqual((done.returncode, done.stdout), (0, ""))

    def test_own_hook_that_cannot_start_fails_with_a_message(self):
        hook = self.own_hook("commit-msg")
        hook.write_text("#!/no/such/interpreter\n")
        done = self.run_in(self.repo, self.shared / "commit-msg", "message")
        self.assertNotEqual(done.returncode, 0)
        self.assertIn("devenv githooks: cannot run", done.stderr)

    def test_shared_folder_as_own_or_project_folder_does_not_loop(self):
        self.git("config", "core.hooksPath", str(self.shared))
        self.assertEqual(self.commit().returncode, 0)
        self.assertEqual(self.commit(DEVENV_PROJECT_GITHOOKS=str(self.shared)).returncode, 0)
        # The second lookup, without the variable, finds the shared folder too.
        variable = f"'user.name'='x' {self.entry(self.shared)}"
        self.assertEqual(self.commit(GIT_CONFIG_PARAMETERS=variable).returncode, 0)

    def test_root_skips_the_project_check(self):
        """Simulated: the test cannot be root, so a copy of the dispatcher reads another variable than EUID."""
        source = DISPATCH.read_text()
        self.assertEqual(source.count("(( EUID == 0 ))"), 1)
        copy = self.root / "dispatch-as-root"
        copy.write_text(source.replace("(( EUID == 0 ))", "(( FAKE_EUID == 0 ))"))
        copy.chmod(0o755)
        (self.shared / "commit-msg").unlink()
        shutil.copy(copy, self.shared / "commit-msg")
        self.own_hook("commit-msg")
        self.check_hook("commit-msg")
        self.assertEqual(self.commit(FAKE_EUID="0").returncode, 0)
        self.assertEqual(self.logged(), ["own commit-msg"])
        self.assertEqual(self.commit(FAKE_EUID="1000").returncode, 0)
        self.assertEqual(self.logged(), ["own commit-msg", "check commit-msg"])


class ImageTests(unittest.TestCase):
    def test_dockerfile_links_exactly_the_planned_names(self):
        dockerfile = (REPOSITORY / "Dockerfile").read_text()
        loop = re.search(r"for hook in (.*?); do", dockerfile, re.DOTALL)
        self.assertEqual(loop.group(1).replace("\\", " ").split(), NAMES)

    def test_dockerignore_lets_the_dispatcher_into_the_build(self):
        self.assertIn("!githooks/dispatch", (REPOSITORY / ".dockerignore").read_text().splitlines())


if __name__ == "__main__":
    unittest.main()
