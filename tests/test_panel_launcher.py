#!/usr/bin/env python3
"""Run with python3 tests/test_panel_launcher.py. Docker is stubbed."""

import fcntl
import json
import os
from pathlib import Path
import re
import select
import shutil
import stat
import subprocess
import sys
import tempfile
import unittest


REPO = Path(__file__).resolve().parents[1]
MOUNT_ROOT = "/run/devenv/panel/"
SESSION_KEYS = ["format", "start", "name", "agent", "role", "workdir", "image", "started"]


def docker_stub(args):
    record = Path(os.environ["TEST_DOCKER_RECORD"])
    with (record / "calls").open("a") as calls:
        calls.write(json.dumps(args) + "\n")
    if args[:3] == ["image", "inspect", "--format"]:
        if os.environ.get("TEST_DOCKER_MODE") == "no-labels":
            return 1
        print(label_of_image(args[4], *re.findall(r'"(.+)"', args[3])) or "<no value>")
        return 0
    if args[0] in ("version", "ps") or args[:2] == ["image", "inspect"]:
        return 0
    if args[:2] == ["container", "inspect"]:
        return 1
    if args[0] != "run":
        raise AssertionError(f"Unexpected Docker command: {args}")
    (record / "run.json").write_text(json.dumps(args[1:]))
    mode = os.environ.get("TEST_DOCKER_MODE")
    if mode == "running":
        print("running", flush=True)
        sys.stdin.readline()
    return 125 if mode == "fail" else 0


def label_of_image(image, label):
    """As docker gives it: an image has its own labels and those of the image below it, and the launcher puts the
    names of the add-ons into the tag."""
    for name in reversed(image.split("_")[1:]):
        text = (REPO / "addons" / name / "Dockerfile").read_text()
        found = re.search(rf'^LABEL {re.escape(label)}="(.*)"$', text, re.MULTILINE)
        if found:
            return found[1]
    return ""


def locked(path):
    """The test the panel makes: is the lock held by another open file?"""
    with open(path, "rb") as lock:
        try:
            fcntl.flock(lock, fcntl.LOCK_SH | fcntl.LOCK_NB)
        except BlockingIOError:
            return True
        return False


class LauncherCase(unittest.TestCase):
    timeout = 30  # a start takes about 1 second, and up to 6 on a busy machine

    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name).resolve()
        self.repo = self.root / "repo"
        self.repo.mkdir()
        shutil.copy2(REPO / "devenv", self.repo / "devenv")
        shutil.copy2(REPO / "allowlist.txt", self.repo)
        self.launcher = self.repo / "devenv"

        self.bin = self.root / "bin"
        self.bin.mkdir()
        self.stub("docker", 'exec "$TEST_PYTHON" "$TEST_SCRIPT" docker "$@"')
        self.record = self.root / "record"
        self.record.mkdir()
        self.home = self.root / "home"
        self.home.mkdir()
        self.workdir = self.root / "project directory"
        self.workdir.mkdir()
        self.state = self.root / "state"
        self.env = {
            name: value for name, value in os.environ.items()
            if not name.startswith("DEVENV_") and name != "XDG_STATE_HOME"
        }
        self.env.update(
            PATH=f"{self.bin}:{os.environ['PATH']}",
            HOME=str(self.home),
            DEVENV_IMAGE="devenv:test",
            DEVENV_PANEL_STATE=str(self.state),
            TEST_DOCKER_RECORD=str(self.record),
            TEST_PYTHON=sys.executable,
            TEST_SCRIPT=str(Path(__file__).resolve()),
        )

    def stub(self, name, body, directory=None):
        program = (directory or self.bin) / name
        program.write_text(f"#!{shutil.which('bash')}\n{body}\n")
        program.chmod(0o755)

    def only_tools(self, *extra):
        """A PATH that holds what the launcher needs and nothing else."""
        tools = self.root / "tools"
        tools.mkdir()
        for name in ("bash", "cksum", "date", "dirname", "ls", "mkdir", "mv",
                     "readlink", "rm", "rmdir", "sed", "tr", *extra):
            (tools / name).symlink_to(shutil.which(name))
        shutil.copy2(self.bin / "docker", tools)
        self.env["PATH"] = str(tools)

    def run_launcher(self, *args, cwd=None, mode=""):
        cwd = cwd or self.workdir
        return subprocess.run(
            [self.launcher, *args], cwd=cwd, capture_output=True, text=True,
            env={**self.env, "PWD": str(cwd), "TEST_DOCKER_MODE": mode},
            stdin=subprocess.DEVNULL, timeout=self.timeout,
        )

    def launch(self, *args, cwd=None, mode="", status=0):
        """One session start; returns its stderr and the `docker run` arguments."""
        record = self.record / "run.json"
        record.unlink(missing_ok=True)
        result = self.run_launcher(*args, cwd=cwd, mode=mode)
        self.assertEqual(result.returncode, status, result.stderr)
        return result.stderr, json.loads(record.read_text())

    @staticmethod
    def values(run, flag):
        return [run[index + 1] for index, arg in enumerate(run) if arg == flag]

    def panel_mounts(self, run):
        """{name in the container: (host folder, mount options)}"""
        mounts = {}
        for value in self.values(run, "-v"):
            source, target, *options = value.split(":", 2)
            if target.startswith(MOUNT_ROOT):
                mounts[target[len(MOUNT_ROOT):]] = (Path(source), "".join(options))
        return mounts

    def panel_env(self, run):
        return [value for value in self.values(run, "-e") if value.startswith("DEVENV_PANEL=")]

    def start_folder(self, run):
        return self.panel_mounts(run)["requests"][0].parent

    def session_file(self, start):
        lines = (start / "session").read_bytes().split(b"\n")
        self.assertEqual(lines.pop(), b"")
        return [line.decode().split("=", 1) for line in lines]

    def slug(self, folder=None):
        """As project_slug of the launcher: the name of the directory, made safe, and the checksum of its path."""
        folder = folder or self.workdir
        name = re.sub(r"[^a-z0-9_.-]", "-", folder.name.lower())[:40]
        checksum = subprocess.run(
            ["cksum"], input=str(folder).encode(), capture_output=True, check=True,
        ).stdout.split()[0]
        return f"{name}-{int(checksum):08x}"

    def start_folders(self, state=None):
        return sorted((state or self.state).glob("*/sessions/*"))


class SessionStartTests(LauncherCase):
    def test_should_add_three_mounts_and_name_the_start_folder(self):
        error, run = self.launch("claude")
        start = self.start_folder(run)
        workspace = start.parents[1]
        self.assertEqual(workspace.parent, self.state)
        self.assertRegex(workspace.name, r"^project-directory-[0-9a-f]{8}$")
        self.assertEqual(self.panel_mounts(run), {
            "requests": (start / "requests", ""),
            "answers": (start / "answers", "ro"),
            "settings": (workspace / "settings", "ro"),
        })
        self.assertEqual(self.panel_env(run), ["DEVENV_PANEL=on"])
        self.assertIn(f"devenv: owner panel: {start}\n", error)
        self.assertNotIn("owner panel off", error)
        # The mounts are flags of `docker run`, so they stand before the image.
        image = run.index("devenv:test")
        self.assertEqual(run[image + 1:], ["claude"])
        self.assertLess(run.index("DEVENV_PANEL=on"), image)

    def test_should_put_the_mount_suffix_on_the_panel_mounts(self):
        self.env["DEVENV_MOUNT_SUFFIX"] = ":z"
        _, run = self.launch("claude")
        options = {name: mount[1] for name, mount in self.panel_mounts(run).items()}
        self.assertEqual(options, {"requests": "z", "answers": "ro,z", "settings": "ro,z"})
        self.assertIn(f"{self.workdir}:/app:z", self.values(run, "-v"))

    def test_should_make_folders_and_files_that_only_the_owner_can_enter(self):
        self.state = self.root / "new parent" / "state"
        self.env["DEVENV_PANEL_STATE"] = str(self.state)
        _, run = self.launch("claude")
        start = self.start_folder(run)
        workspace = start.parents[1]
        for folder in (self.state.parent, self.state, workspace, workspace / "settings",
                       workspace / "sessions", start, start / "requests",
                       start / "requests/cards", start / "requests/done", start / "requests/status",
                       start / "answers"):
            self.assertEqual(stat.S_IMODE(folder.stat().st_mode), 0o700, folder)
        for name in ("session", "alive.lock"):
            self.assertEqual(stat.S_IMODE((start / name).stat().st_mode), 0o600, name)
        self.assertEqual(
            sorted(path.name for path in start.iterdir()),
            ["alive.lock", "answers", "requests", "session"],
        )

    def test_should_write_the_session_file(self):
        alias = self.root / "alias"
        alias.symlink_to(self.workdir)
        _, run = self.launch("--role", "review checkout", "codex", cwd=alias)
        start = self.start_folder(run)
        lines = self.session_file(start)
        self.assertEqual([key for key, _ in lines], SESSION_KEYS)
        values = dict(lines)
        name = run[run.index("--name") + 1]
        self.assertRegex(start.name, re.escape(name) + r"\.\d{8}T\d{6}Z\.[0-9a-f]{8}$")
        self.assertRegex(values.pop("started"), r"^\d{4}-\d\d-\d\dT\d\d:\d\d:\d\dZ$")
        self.assertEqual(values, {
            "format": "1", "start": start.name, "name": name, "agent": "codex",
            "role": "review checkout", "workdir": str(self.workdir), "image": "devenv:test",
        })

    def test_should_say_that_the_image_knows_the_switch_for_gh(self):
        shutil.copytree(REPO / "addons", self.repo / "addons")
        for addons, expected in ((("gh",), "1"), (("playwright", "gh"), "1"), (("playwright",), None), ((), None)):
            with self.subTest(addons=addons):
                _, run = self.launch(*(word for name in addons for word in ("--with", name)), "claude")
                lines = self.session_file(self.start_folder(run))
                self.assertEqual([key for key, _ in lines], SESSION_KEYS + (["gh_auto"] if expected else []))
                self.assertEqual(dict(lines).get("gh_auto"), expected)

    def test_should_start_without_the_switch_for_gh_when_docker_does_not_tell_the_label(self):
        shutil.copytree(REPO / "addons", self.repo / "addons")
        _, run = self.launch("--with", "gh", "claude", mode="no-labels")
        self.assertEqual([key for key, _ in self.session_file(self.start_folder(run))], SESSION_KEYS)

    def test_should_record_each_kind_of_agent(self):
        for command, agent in ((("claude",), "claude"), (("agy",), "agy"),
                               (("npm", "test"), "shell"), ((), "shell")):
            with self.subTest(command=command):
                _, run = self.launch(*command)
                values = dict(self.session_file(self.start_folder(run)))
                self.assertEqual(values["agent"], agent)
                self.assertEqual(values["role"], "")

    def test_should_clean_tabs_line_breaks_and_control_characters_in_values(self):
        role = "a \"b\" 'c' =d=\te\rf\ng\x01\x1b\x7f\x85h Ж ü \\n $(x)"
        folder = self.root / "odd\tname\nhere"
        folder.mkdir()
        _, run = self.launch("--role", role.encode(), "claude", cwd=folder)
        lines = self.session_file(self.start_folder(run))
        self.assertEqual([key for key, _ in lines], SESSION_KEYS)
        values = dict(lines)
        self.assertEqual(values["role"], "a \"b\" 'c' =d= e f gh Ж ü \\n $(x)")
        self.assertEqual(values["workdir"], f"{self.root}/odd name here")

    def test_should_cut_a_long_role(self):
        _, run = self.launch("--role", "r" * 5000, "claude")
        values = dict(self.session_file(self.start_folder(run)))
        self.assertEqual(values["role"], "r" * 200)
        self.assertEqual(values["workdir"], str(self.workdir))

    def test_should_make_a_new_folder_for_each_start_of_one_name(self):
        _, first = self.launch("claude")
        _, second = self.launch("claude")
        self.assertEqual(first[first.index("--name") + 1], second[second.index("--name") + 1])
        self.assertNotEqual(self.start_folder(first), self.start_folder(second))
        self.assertEqual(len(self.start_folders()), 2)

    def test_should_use_the_state_folder_under_home_or_xdg(self):
        del self.env["DEVENV_PANEL_STATE"]
        _, run = self.launch("claude")
        self.assertEqual(self.start_folder(run).parents[2], self.home / ".local/state/devenv-panel")
        self.env["XDG_STATE_HOME"] = str(self.root / "xdg")
        _, run = self.launch("claude")
        self.assertEqual(self.start_folder(run).parents[2], self.root / "xdg/devenv-panel")

    def test_should_mount_nothing_when_the_panel_is_off(self):
        for source in ("environment", ".env.local"):
            with self.subTest(source=source):
                if source == "environment":
                    self.env["DEVENV_PANEL"] = "off"
                else:
                    del self.env["DEVENV_PANEL"]
                    (self.repo / ".env.local").write_text("DEVENV_PANEL=off\n")
                error, run = self.launch("claude")
                self.assertEqual(self.panel_mounts(run), {})
                self.assertEqual(self.panel_env(run), ["DEVENV_PANEL=off"])
                self.assertNotIn("owner panel", error)
                self.assertFalse(self.state.exists())


class LockTests(LauncherCase):
    def assert_locked_while_docker_runs(self, *args):
        process = subprocess.Popen(
            [self.launcher, *args], cwd=self.workdir,
            env={**self.env, "PWD": str(self.workdir), "TEST_DOCKER_MODE": "running"},
            stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=subprocess.PIPE,
        )
        try:
            readable, _, _ = select.select([process.stdout], [], [], self.timeout)
            self.assertTrue(readable, "Docker stub did not start")
            self.assertEqual(process.stdout.readline(), b"running\n")
            start, = self.start_folders()
            self.assertTrue((start / "session").is_file())
            self.assertFalse((start / "session.tmp").exists())
            self.assertTrue(locked(start / "alive.lock"))
            _, error = process.communicate(input=b"\n", timeout=self.timeout)
            self.assertEqual(process.returncode, 0, error)
            self.assertFalse(locked(start / "alive.lock"))
        finally:
            if process.poll() is None:
                process.kill()
                process.communicate(timeout=self.timeout)

    def test_should_hold_the_lock_while_docker_runs_and_free_it_after(self):
        self.assert_locked_while_docker_runs("claude")

    def test_should_hold_the_lock_of_a_shared_session(self):
        self.assert_locked_while_docker_runs("--shared", "claude")

    def test_should_hold_the_lock_with_perl_when_flock_is_missing(self):
        self.only_tools("perl")
        self.assert_locked_while_docker_runs("claude")

    def test_should_leave_a_free_lock_when_docker_run_ends_with_125(self):
        _, run = self.launch("claude", mode="fail", status=125)
        start = self.start_folder(run)
        self.assertTrue((start / "session").is_file())
        self.assertFalse(locked(start / "alive.lock"))


class FailureTests(LauncherCase):
    def assert_panel_off(self, step, *args, cwd=None, reason=""):
        """The session starts, without the mounts, after exactly one warning."""
        error, run = self.launch(*args or ("claude",), cwd=cwd)
        warnings = [line for line in error.splitlines() if "owner panel" in line]
        self.assertEqual(len(warnings), 1, error)
        self.assertTrue(
            warnings[0].startswith(f"devenv: owner panel off for this start: {step}: "), error,
        )
        self.assertIn(reason, warnings[0])
        self.assertEqual(self.panel_mounts(run), {})
        self.assertEqual(self.panel_env(run), ["DEVENV_PANEL=off"])
        self.assertEqual(run[-1], "claude")
        # Nothing the launcher or a tool prints may sit beside the one warning.
        for line in error.splitlines():
            self.assertTrue(line.startswith("devenv: "), error)
        return warnings[0]

    def workspace(self):
        """The workspace folder, made by a good start and then emptied."""
        _, run = self.launch("claude")
        workspace = self.start_folder(run).parents[1]
        shutil.rmtree(workspace)
        workspace.mkdir(mode=0o700)
        return workspace

    def private(self, path):
        path.mkdir(mode=0o700)
        return path

    def test_should_refuse_a_state_folder_that_is_a_link(self):
        target = self.private(self.root / "elsewhere")
        self.state.symlink_to(target)
        for value in (str(self.state), f"{self.state}/", f"{self.state}/./"):
            with self.subTest(value=value):
                self.env["DEVENV_PANEL_STATE"] = value
                self.assert_panel_off("state folder check", reason="is a symbolic link")
        self.assertEqual(list(target.iterdir()), [])

    def test_should_refuse_a_state_folder_open_to_others(self):
        self.private(self.state)
        for mode in (0o755, 0o750, 0o701, 0o770):
            with self.subTest(mode=oct(mode)):
                self.state.chmod(mode)
                self.assert_panel_off("state folder check", reason="open to group or others")
        self.assertEqual(list(self.state.iterdir()), [])
        # The set-group-ID bit gives nobody access.
        self.state.chmod(0o2700)
        _, run = self.launch("claude")
        self.assertEqual(self.panel_env(run), ["DEVENV_PANEL=on"])

    def test_should_refuse_a_workspace_folder_that_is_a_link_or_open(self):
        workspace = self.workspace()
        workspace.chmod(0o755)
        self.assert_panel_off("state folder check", reason="open to group or others")
        workspace.rmdir()
        workspace.symlink_to(self.private(self.root / "elsewhere"))
        self.assert_panel_off("state folder check", reason="is a symbolic link")

    def test_should_start_when_the_state_folder_cannot_be_made(self):
        (self.root / "file").write_text("")
        for value in (self.root / "file", self.root / "file/state"):
            with self.subTest(value=value):
                self.env["DEVENV_PANEL_STATE"] = str(value)
                self.assert_panel_off("state folder check", reason="cannot be made")

    def test_should_start_when_nothing_says_where_home_is(self):
        del self.env["DEVENV_PANEL_STATE"]
        del self.env["HOME"]
        self.assert_panel_off("state folder check", reason="HOME")

    def test_should_refuse_a_colon_that_docker_would_split_at(self):
        self.state = self.root / "a:b"
        self.env["DEVENV_PANEL_STATE"] = str(self.state)
        self.assert_panel_off("state folder check", reason="':'")

    def test_should_start_when_settings_or_sessions_is_not_a_folder(self):
        for name in ("settings", "sessions"):
            with self.subTest(name=name):
                workspace = self.workspace()
                (workspace / name).write_text("")
                self.assert_panel_off("start folder", reason=name)
                (workspace / name).unlink()
                (workspace / name).symlink_to(self.root / "record")
                self.assert_panel_off("start folder", reason=name)
                (workspace / name).unlink()

    @unittest.skipIf(os.geteuid() == 0, "root can write to any folder")
    def test_should_start_when_the_start_folder_cannot_be_made(self):
        sessions = self.private(self.workspace() / "sessions")
        sessions.chmod(0o500)
        self.addCleanup(sessions.chmod, 0o700)
        self.assert_panel_off("start folder", reason="cannot make a new folder")

    def clash(self, times):
        """Takes the name of the new start folder away, `times` times."""
        real = shutil.which("mkdir")
        attempts = self.record / "attempts"
        self.stub("mkdir", f'''last="${{@: -1}}"
if [[ "$last" =~ /sessions/[^/]+\\.[0-9a-f]{{8}}$ ]]; then
    echo "$last" >> "{attempts}"
    if [ "$(wc -l < "{attempts}")" -le {times} ]; then "{real}" "$last"; fi
fi
exec "{real}" "$@"''')
        return attempts

    def test_should_take_new_digits_when_the_folder_name_is_taken(self):
        attempts = self.clash(5)
        _, run = self.launch("claude")
        names = attempts.read_text().splitlines()
        self.assertEqual(len(names), 6)
        self.assertEqual(len(set(names)), 6)
        self.assertEqual(str(self.start_folder(run)), names[-1])
        # The folders that took the names are left as they were.
        self.assertEqual([list(Path(name).iterdir()) for name in names[:-1]], [[]] * 5)

    def test_should_give_up_after_five_new_names(self):
        attempts = self.clash(100)
        self.assert_panel_off("start folder", reason="cannot make a new folder")
        self.assertEqual(len(attempts.read_text().splitlines()), 6)

    def test_should_remove_the_start_folder_when_its_folders_cannot_be_made(self):
        real = shutil.which("mkdir")
        self.stub("mkdir", f'[[ "${{@: -1}}" == */answers ]] && exit 1\nexec "{real}" "$@"')
        self.assert_panel_off("start folder", reason="cannot make the folders")
        self.assertEqual(self.start_folders(), [])

    def test_should_start_when_the_lock_cannot_be_taken(self):
        real = shutil.which("flock")
        self.stub("flock", f'[ "$2" = 8 ] && {{ echo "flock: no locks" >&2; exit 1; }}\n'
                           f'exec "{real}" "$@"')
        self.assert_panel_off("lock")
        self.assertEqual(self.start_folders(), [])

    def test_should_start_a_shared_session_without_flock_and_perl(self):
        self.only_tools()
        self.assert_panel_off("lock", "--shared", "claude", reason="flock or perl")
        self.assertEqual(self.start_folders(), [])

    def test_should_start_when_the_session_file_cannot_be_written(self):
        self.stub("mv", 'echo "mv: disk full" >&2\nexit 1')
        self.assert_panel_off("session file")
        self.assertEqual(self.start_folders(), [])


class ApartTests(LauncherCase):
    """C13: the state folder and the session's directory do not hold one another."""

    def assert_refused(self, state, reason, cwd=None):
        self.env["DEVENV_PANEL_STATE"] = str(state)
        error, run = self.launch("claude", cwd=cwd)
        self.assertIn("devenv: owner panel off for this start: state folder check: ", error)
        self.assertIn(reason, error)
        self.assertEqual(self.panel_mounts(run), {})
        self.assertEqual(self.panel_env(run), ["DEVENV_PANEL=off"])

    def test_should_refuse_a_state_folder_inside_the_directory(self):
        alias = self.root / "alias"
        alias.symlink_to(self.workdir)
        for state in (self.workdir / "state", self.workdir / "a/b", alias / "state",
                      self.workdir, "relative state"):
            with self.subTest(state=state):
                self.assert_refused(state, "read and write the answers of every session")
        self.assertEqual(list(self.workdir.iterdir()), [])

    def test_should_refuse_a_state_path_with_a_parent_part(self):
        for state in (f"{self.root}/missing/../{self.workdir.name}/state", f"{self.root}/elsewhere/.."):
            with self.subTest(state=state):
                self.assert_refused(state, "holds a '..' part")

    def test_should_make_nothing_in_the_directory_for_a_state_path_with_a_parent_part(self):
        self.assert_refused(f"{self.workdir}/new/../../elsewhere", "holds a '..' part")
        self.assertEqual(list(self.workdir.iterdir()), [])

    def test_should_warn_when_the_directory_holds_the_default_state_folder(self):
        del self.env["DEVENV_PANEL_STATE"]
        error, run = self.launch("claude", cwd=self.home)
        self.assertIn("read and write the answers of every session", error)
        self.assertEqual(self.panel_mounts(run), {})
        self.assertEqual(list(self.home.iterdir()), [])

    def test_should_warn_a_session_without_the_panel_that_holds_the_state_folder(self):
        state = self.workdir / "state"
        state.mkdir(parents=True)
        self.env.update(DEVENV_PANEL="off", DEVENV_PANEL_STATE=str(state))
        error, run = self.launch("claude")
        self.assertIn("this session can read and write the answers of every session", error)
        self.assertEqual(self.panel_env(run), ["DEVENV_PANEL=off"])

    def test_should_not_warn_a_session_without_the_panel_about_a_state_folder_elsewhere(self):
        self.state.mkdir(mode=0o700)
        self.env["DEVENV_PANEL"] = "off"
        error, _ = self.launch("claude")
        self.assertNotIn("state folder", error)

    def test_should_refuse_a_directory_inside_the_state_folder(self):
        self.state.mkdir(mode=0o700)
        inside = self.state / "project"
        inside.mkdir()
        self.assert_refused(self.state, "lies inside the panel's state folder", cwd=inside)
        self.assertEqual(list(inside.iterdir()), [])
        self.assertEqual(list(self.state.iterdir()), [inside])

    def test_should_accept_a_neighbour_with_a_longer_name(self):
        self.env["DEVENV_PANEL_STATE"] = f"{self.workdir} state"
        _, run = self.launch("claude")
        self.assertEqual(self.panel_env(run), ["DEVENV_PANEL=on"])


class PanelCommandTests(LauncherCase):
    def setUp(self):
        super().setUp()
        (self.repo / "panel").mkdir()
        # A stand-in for the panel: it says how it was started.
        (self.repo / "panel/devenv-panel").write_text(
            "import json, sys\nprint(json.dumps([sys.flags.isolated, sys.argv]))\n"
        )

    def panel(self, *args):
        result = self.run_launcher("panel", *args)
        self.assertEqual(result.returncode, 0, result.stderr)
        isolated, argv = json.loads(result.stdout)
        self.assertEqual(isolated, 1)
        self.assertEqual(argv[0], str(self.repo / "panel/devenv-panel"))
        self.assertFalse((self.record / "calls").exists(), "docker was called")
        return argv[1:]

    def base(self, state=None):
        return ["--workspace", str(self.workdir), "--state", str(state or self.state), "--slug", self.slug(),
                f"--allowlist={self.repo}/allowlist.txt"]

    def test_should_run_the_panel_for_this_directory_without_docker(self):
        self.stub("docker", 'echo "called" >> "$TEST_DOCKER_RECORD/calls"; exit 1')
        alias = self.root / "alias"
        alias.symlink_to(self.workdir)
        self.assertEqual(self.panel(), self.base())
        result = self.run_launcher("panel", cwd=alias)
        self.assertEqual(json.loads(result.stdout)[1][1:], self.base())
        self.assertFalse(self.state.exists())

    def test_should_name_the_folder_that_a_session_start_makes(self):
        argv = self.panel()
        _, run = self.launch("claude")
        made = self.start_folder(run).parent.parent.name
        self.assertEqual(argv[argv.index("--slug") + 1], made)

    def test_should_name_the_allowlist_that_a_session_start_mounts(self):
        own = self.root / "own lists" / "hosts.txt"
        own.parent.mkdir()
        own.write_text("shop.example.com\n")
        from_file = f"DEVENV_ALLOWLIST_FILE='{own}'\n"
        for env, env_local in (({}, ""), ({"DEVENV_ALLOWLIST_FILE": str(own)}, ""), ({}, from_file),
                               ({"DEVENV_ALLOWLIST_FILE": "/not/this/one"}, from_file)):
            with self.subTest(env=env, env_local=env_local):
                self.env = {**self.env, "DEVENV_ALLOWLIST_FILE": "", **env}
                (self.repo / ".env.local").write_text(env_local)
                (self.record / "calls").unlink(missing_ok=True)
                named = [word for word in self.panel() if word.startswith("--allowlist")]
                _, run = self.launch("claude")
                mounted = [value for value in self.values(run, "-v") if ":/etc/devenv/allowlist.txt" in value]
                self.assertEqual([f"{word.partition('=')[2]}:/etc/devenv/allowlist.txt:ro" for word in named], mounted)

    def test_should_start_the_panel_with_an_allowlist_that_no_session_can_use(self):
        for path in (self.root / "none.txt", self.root, "-x", "lists/hosts.txt"):
            with self.subTest(path=path):
                self.env["DEVENV_ALLOWLIST_FILE"] = str(path)
                self.assertEqual(self.panel()[-1], f"--allowlist={path}")

    def test_should_pass_port_language_and_host_run(self):
        self.assertEqual(
            self.panel("--port", "8123", "--lang", "ru"),
            self.base() + ["--port", "8123", "--lang", "ru"],
        )
        self.assertEqual(
            self.panel("--port=65535", "--lang=en"),
            self.base() + ["--port", "65535", "--lang", "en"],
        )

    def test_should_read_the_panel_settings_from_env_local(self):
        del self.env["DEVENV_PANEL_STATE"]
        template = "cd {workspace} && bash {script} 'a b'"
        (self.repo / ".env.local").write_text(
            f"DEVENV_PANEL_STATE='{self.root}/from file'\n"
            "DEVENV_PANEL_LANG=ru\n"
            f'DEVENV_PANEL_HOST_RUN="{template}"\n'
        )
        base = self.base(self.root / "from file")
        self.assertEqual(self.panel(), base + ["--lang", "ru", "--host-run", template])
        self.assertEqual(
            self.panel("--lang", "en"), base + ["--lang", "en", "--host-run", template],
        )

    def test_should_refuse_bad_arguments(self):
        for args in (("--port", "0"), ("--port", "65536"), ("--port", "80a"), ("--port=",),
                     ("--port",), ("--lang", "r u"), ("--lang", "--port"), ("--lang=",),
                     ("--open",), ("extra",)):
            with self.subTest(args=args):
                result = self.run_launcher("panel", *args)
                self.assertEqual(result.returncode, 1, result.stdout)
                self.assertEqual(result.stdout, "")
                self.assertTrue(result.stderr.startswith("devenv: "), result.stderr)

    def test_should_say_that_python3_is_missing(self):
        self.only_tools()
        result = self.run_launcher("panel")
        self.assertEqual(result.returncode, 1)
        self.assertEqual(result.stderr.count("\n"), 1, result.stderr)
        self.assertIn("devenv: 'devenv panel' needs python3", result.stderr)

    def test_should_run_a_container_command_named_panel_after_the_separator(self):
        for args in (("--", "panel"), ("--shared", "panel")):
            with self.subTest(args=args):
                _, run = self.launch(*args)
                self.assertEqual(run[run.index("devenv:test") + 1:], ["panel"])

    def test_should_name_the_panel_in_the_help(self):
        for args in (("--help",), ("panel", "--help")):
            with self.subTest(args=args):
                result = self.run_launcher(*args)
                self.assertEqual(result.returncode, 0, result.stderr)
                self.assertIn("devenv panel [--port N] [--lang CODE]", result.stdout)


class StartProgramCase(LauncherCase):
    def setUp(self):
        super().setUp()
        self.permission = self.state / self.slug() / "owner/session-start"

    def command(self, *args, status=0, cwd=None):
        """`devenv session-start`, which needs no Docker; returns its output and its errors."""
        result = self.run_launcher("session-start", *args, cwd=cwd)
        self.assertEqual(result.returncode, status, result.stderr)
        self.assertFalse((self.record / "calls").exists(), "docker was called")
        return result.stdout, result.stderr

    def exact(self, folder=None):
        return f"on\n{folder or self.workdir}\n".encode()

    def write_permission(self, content=None, path=None):
        """As `on` leaves it, but with any content and at any place."""
        content = self.exact() if content is None else content
        path = path or self.permission
        for folder in (path.parents[2], path.parents[1], path.parent):
            folder.mkdir(mode=0o700, exist_ok=True)
        path.write_bytes(content)

    def assert_passed(self, passed, *args, cwd=None):
        """What docker gets: the variable, exactly once and before the image. "off" is said too, because the
        image of an add-on can have a value of its own."""
        error, run = self.launch(*args or ("claude",), cwd=cwd)
        named = [arg for arg in run if "SESSION_START" in arg]
        self.assertEqual(named, ["DEVENV_SESSION_START=on" if passed else "DEVENV_SESSION_START=off"])
        place = run.index(named[0])
        self.assertEqual(run[place - 1], "-e")
        self.assertLess(place, run.index("devenv:test"))
        self.assertEqual("the start program" in error, passed, error)
        return error, run


class StartProgramCommandTests(StartProgramCase):
    def test_should_allow_show_and_take_back_the_permission(self):
        self.assertEqual(self.command(), (f"off\n{self.permission}\n", ""))
        self.assertFalse(self.state.exists())
        output, error = self.command("on")
        self.assertEqual(error, "")
        for part in (str(self.workdir), "credentials", "one\nsession can leave code for all later ones",
                     "devenv session-start off"):
            self.assertIn(part, output)
        self.assertEqual(self.permission.read_bytes(), self.exact())
        for args in ((), ("status",)):
            self.assertEqual(self.command(*args), (f"on\n{self.permission}\n", ""))
        self.command("on")
        self.assertEqual(self.permission.read_bytes(), self.exact())
        self.command("off")
        self.assertFalse(self.permission.exists())
        self.assertEqual(self.command("status"), (f"off\n{self.permission}\n", ""))
        self.command("off")

    def test_should_make_folders_that_only_the_owner_can_enter(self):
        self.command("on")
        for folder in self.permission.parents[:3]:
            self.assertEqual(stat.S_IMODE(folder.stat().st_mode), 0o700, folder)
        self.assertEqual(stat.S_IMODE(self.permission.stat().st_mode), 0o600)

    def test_should_refuse_other_words(self):
        for args in (("yes",), ("on", "off"), ("--on",), ("status", "x")):
            with self.subTest(args=args):
                output, error = self.command(*args, status=1)
                self.assertEqual(output, "")
                self.assertIn("Usage: devenv session-start [status|on|off]\n", error)
        self.assertFalse(self.state.exists())

    def test_should_not_allow_it_in_a_directory_that_holds_the_state_folder(self):
        self.env["DEVENV_PANEL_STATE"] = str(self.workdir / "state")
        output, error = self.command("on", status=1)
        self.assertEqual(output, "")
        self.assertIn("this directory holds the owner panel's state folder", error)
        self.assertEqual(list(self.workdir.iterdir()), [])

    def test_should_not_allow_it_through_a_link_or_an_open_folder(self):
        elsewhere = self.root / "elsewhere"
        elsewhere.mkdir(mode=0o700)
        self.state.symlink_to(elsewhere)
        self.assertIn("is a symbolic link", self.command("on", status=1)[1])
        self.assertEqual(list(elsewhere.iterdir()), [])
        self.state.unlink()
        self.state.mkdir(mode=0o700)
        self.state.chmod(0o755)
        self.assertIn("is open to group or others", self.command("on", status=1)[1])
        self.assertEqual(list(self.state.iterdir()), [])

    def test_should_put_a_file_in_place_of_a_link_and_leave_its_target(self):
        target = self.root / "target"
        target.write_text("kept")
        self.write_permission()
        self.permission.unlink()
        self.permission.symlink_to(target)
        self.command("on")
        self.assertFalse(self.permission.is_symlink())
        self.assertEqual(target.read_text(), "kept")

    def test_should_remove_nothing_through_a_link(self):
        self.write_permission(path=self.root / "other/project/owner/session-start")
        self.state.symlink_to(self.root / "other")
        (self.root / "other/project").rename(self.root / "other" / self.slug())
        self.assertIn("nothing was removed", self.command("off", status=1)[1])
        self.assertTrue(self.permission.exists())

    def test_should_say_when_it_cannot_write_or_remove(self):
        self.write_permission()
        self.permission.unlink()
        self.permission.mkdir()
        self.assertIn("cannot write", self.command("on", status=1)[1])
        self.assertIn("cannot remove", self.command("off", status=1)[1])

    @unittest.skipIf(os.geteuid() == 0, "root can enter any folder")
    def test_should_not_take_a_file_that_it_cannot_reach_for_none(self):
        for folder in self.permission.parents[:3]:
            with self.subTest(folder=folder):
                self.write_permission()
                folder.chmod(0o600)
                try:
                    output, error = self.command("off", status=1)
                    self.assertEqual(output, "")
                    self.assertIn(f"cannot remove {self.permission}, so it may still be there", error)
                    output, error = self.command("status")
                    self.assertTrue(output.startswith("off\n"), output)
                    self.assertRegex(error, "cannot be (reached, so it may be there|resolved)")
                finally:
                    folder.chmod(0o700)
                self.assertTrue(self.permission.exists())

    @unittest.skipIf(os.geteuid() == 0, "root can write to any folder")
    def test_should_say_that_the_file_cannot_be_removed_from_a_folder_without_write_right(self):
        self.write_permission()
        self.permission.parent.chmod(0o500)
        self.addCleanup(self.permission.parent.chmod, 0o700)
        self.assertIn("cannot remove", self.command("off", status=1)[1])

    def test_should_say_that_there_is_no_place_for_the_permission(self):
        del self.env["DEVENV_PANEL_STATE"]
        del self.env["HOME"]
        for word in ("status", "on", "off"):
            self.assertIn("set DEVENV_PANEL_STATE or HOME", self.command(word, status=1)[1])

    def test_should_be_named_in_the_help(self):
        result = self.run_launcher("--help")
        self.assertIn("devenv session-start [status|on|off]", result.stdout)
        self.assertIn("--no-session-start", result.stdout)
        self.assertEqual(self.command("--help")[0], result.stdout)


class StartProgramPermissionTests(StartProgramCase):
    def assert_status_off(self, reason):
        (self.record / "calls").unlink(missing_ok=True)
        output, error = self.command()
        self.assertTrue(output.startswith("off\n"), output)
        self.assertIn(reason, error)

    def assert_refused(self, reason):
        """The permission is there, but counts neither for `status` nor for a session."""
        self.assert_status_off(reason)
        self.assert_passed(False)

    def test_should_tell_the_image_only_with_the_permission(self):
        self.assert_passed(False)
        (self.record / "calls").unlink()
        self.command("on")
        self.assert_passed(True)
        self.assert_passed(True, "--shared", "npm", "test")
        self.env["DEVENV_PANEL"] = "off"
        self.assert_passed(True)
        (self.record / "calls").unlink()
        self.command("off")
        self.assert_passed(False)

    def test_should_allow_one_directory_only(self):
        self.command("on")
        other = self.root / "other"
        other.mkdir()
        self.assert_passed(False, cwd=other)
        alias = self.root / "alias"
        alias.symlink_to(self.workdir)
        self.assert_passed(True, cwd=alias)

    def test_should_not_share_a_permission_between_directories_with_one_slug(self):
        # The checksum of both paths is the same, whatever stands before these names.
        first, second = (self.root / name / "shop" for name in ("mjrvhliz", "hvyfhkfm"))
        for folder in (first, second):
            folder.mkdir(parents=True)
        self.assertEqual(self.slug(first), self.slug(second))
        self.command("on", cwd=first)
        output, error = self.command(cwd=second)
        self.assertEqual(output, f"off\n{self.state / self.slug(second)}/owner/session-start\n")
        self.assertIn(f"does not hold exactly the two lines 'on' and '{second}'", error)
        self.assert_passed(False, cwd=second)
        self.assert_passed(True, cwd=first)

    def test_should_leave_the_program_out_with_the_option(self):
        self.command("on")
        self.assert_passed(False, "--no-session-start", "claude")
        # After the command it is a word of the command.
        _, run = self.launch("claude", "--no-session-start")
        self.assertIn("DEVENV_SESSION_START=on", run)
        self.assertEqual(run[-2:], ["claude", "--no-session-start"])

    def test_should_not_take_the_variable_from_the_shell_or_env_local(self):
        self.env["DEVENV_SESSION_START"] = "on"
        self.assert_passed(False)
        (self.repo / ".env.local").write_text("export DEVENV_SESSION_START=on START_PROGRAM=on START_FILE=x\n")
        self.assert_passed(False)
        self.write_permission()
        self.env["DEVENV_SESSION_START"] = "off"
        self.env["START_PROGRAM"] = "off"
        (self.repo / ".env.local").unlink()
        self.assert_passed(True)

    def test_should_count_only_the_two_exact_lines(self):
        for content in ("", "on", "on\n", "DIR\n", "on\nDIR", "on\nDIR\n\n", "on\n\nDIR\n", "on\r\nDIR\r\n",
                        " on\nDIR\n", "ON\nDIR\n", "off\nDIR\n", "yes\nDIR\n", "on\nDIR/\n", "on\nDIR \n",
                        "on\nDIR\noff\n", "on\nDIR\n\0", "o\0n\nDIR\n", f"on\n{self.root}\n", "on\n*\n"):
            content = content.replace("DIR", str(self.workdir)).encode()
            with self.subTest(content=content):
                self.write_permission(content)
                self.assert_refused("does not hold exactly the two lines 'on' and '")

    def test_should_not_follow_a_link_to_the_file_or_a_folder(self):
        for depth in range(4):
            with self.subTest(depth=depth):
                self.write_permission()
                link = [self.permission, *self.permission.parents][depth]
                target = self.root / f"target {depth}"
                link.rename(target)
                link.symlink_to(target)
                self.assertEqual(self.permission.read_bytes(), self.exact())
                self.assert_refused("is a symbolic link")
                link.unlink()

    def test_should_not_count_what_is_not_a_regular_file(self):
        self.write_permission()
        self.permission.unlink()
        os.mkfifo(self.permission)
        self.assert_refused("is not a regular file")

    def test_should_not_count_a_file_of_another_user(self):
        """Simulated: the test cannot give a file away, so a copy of the launcher looks at the owner of another one."""
        text = self.launcher.read_text()
        self.assertEqual(text.count('[ ! -O "${file}" ]'), 1)
        self.write_permission()
        for other, counts in ((self.permission, True), ("/", False)):
            with self.subTest(other=other):
                self.launcher.write_text(text.replace('[ ! -O "${file}" ]', f"[ ! -O '{other}' ]"))
                if counts:
                    self.assert_passed(True)
                else:
                    self.assert_refused("belongs to another user")

    def test_should_not_count_in_a_folder_open_to_others(self):
        self.write_permission()
        self.permission.parent.chmod(0o770)
        self.assert_refused("is open to group or others")

    @unittest.skipIf(os.geteuid() == 0, "root can read any file")
    def test_should_not_count_a_file_that_cannot_be_read(self):
        self.write_permission()
        self.permission.chmod(0)
        self.assert_refused("does not hold exactly the two lines 'on' and '")

    def test_should_not_count_in_a_directory_that_holds_the_state_folder(self):
        for state in (self.workdir / "state", self.workdir):
            for panel in ("on", "off"):
                with self.subTest(state=state, panel=panel):
                    self.workdir.chmod(0o700)
                    self.env.update(DEVENV_PANEL_STATE=str(state), DEVENV_PANEL=panel)
                    self.write_permission(path=state / self.slug() / "owner/session-start")
                    self.assert_status_off("this directory holds the owner panel's state folder")
                    error, _ = self.assert_passed(False)
                    self.assertIn("read and write the answers of every session", error)

    def test_should_not_count_with_a_parent_part_in_the_state_path(self):
        self.write_permission()
        self.env["DEVENV_PANEL_STATE"] = f"{self.root}/repo/../state"
        self.assert_refused("holds a '..' part")

    def test_should_find_the_permission_with_a_link_above_the_state_folder(self):
        (self.root / "way").symlink_to(self.root)
        self.write_permission()
        self.env["DEVENV_PANEL_STATE"] = f"{self.root}/way/state/"
        self.assert_passed(True)

    def test_should_run_a_container_command_of_that_name_after_the_separator(self):
        for args in (("--", "session-start", "on"), ("--shared", "session-start", "on")):
            with self.subTest(args=args):
                _, run = self.launch(*args)
                self.assertEqual(run[run.index("devenv:test") + 1:], ["session-start", "on"])
        self.assertFalse(self.permission.exists())


if __name__ == "__main__":
    if sys.argv[1:2] == ["docker"]:
        sys.exit(docker_stub(sys.argv[2:]))
    unittest.main()
