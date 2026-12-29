#!/usr/bin/env python3
"""Run with python3 tests/test_panel_apply.py. The allowlist on its way to the open sessions: which of them get it, what
docker is asked to do, and what the page is told. Docker is a stand-in. What happens in the container is in
tests/test_firewall.py."""

import hashlib
import json
import os
from pathlib import Path
import sys
import tempfile
import threading
import time
import unittest
from unittest import mock

REPOSITORY = Path(__file__).resolve().parent.parent
sys.dont_write_bytecode = True
sys.path.insert(0, str(REPOSITORY / "panel"))

from devenv_panel import allowlist, apply  # noqa: E402
from devenv_panel.state import RequestRefused  # noqa: E402

EXAMPLE = REPOSITORY / "tests" / "fixtures" / "panel" / "allowlist-apply.json"
SCRIPT = REPOSITORY / "panel" / "apply-allowlist.sh"
TEXT = "# --- Shop ---\nshop.example.com  # the shop\n192.0.2.0/24\n"
APPLIED = "applied 2\nend\n"
WAIT_SECONDS = 20

# The file `containers` has {id: what this container is and does}. Every call is a file in `calls`: its arguments, its
# input, and when it began and ended.
DOCKER = f"""#!{sys.executable} -IS
import json, os, sys, time
from pathlib import Path
root = Path(sys.argv[0]).parent.parent
containers = json.loads((root / "containers").read_text())
command, arguments, began = sys.argv[1], sys.argv[1:], time.monotonic()
note = root / "calls" / str(os.getpid())
note.write_text(json.dumps({{"arguments": arguments, "began": began}}))
if "silent" in containers:
    sys.stderr.write("cannot connect")
    sys.exit(1)
if command == "ps":
    print(*containers, sep="\\n")
elif command == "inspect":
    for name in arguments[arguments.index("--format") + 2:]:
        if containers[name]["described"]:
            print(json.dumps({{"id": name, **containers[name]["described"]}}))
else:
    does = containers[next(word for word in arguments if word in containers)]
    given = "" if does.get("deaf") else sys.stdin.read()
    sys.stdout.write(does.get("answer", ""))
    sys.stdout.flush()
    time.sleep(does.get("seconds", 0))
    note.write_text(json.dumps({{"arguments": arguments, "given": given, "began": began, "ended": time.monotonic()}}))
    sys.exit(does.get("code", 0))
"""


def container_id(number):
    return f"{number:064x}"


class ApplyTestCase(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.root = Path(folder.name).resolve()
        for name in ("bin", "calls", "workspace", "state", "lists"):
            (self.root / name).mkdir()
        self.file = self.root / "lists" / "allowlist.txt"
        self.file.write_text(TEXT)
        docker = self.root / "bin" / "docker"
        docker.write_text(DOCKER)
        docker.chmod(0o755)
        if not os.access(docker, os.X_OK):
            self.skipTest("no program starts from the temporary folder here (noexec)")
        self.use_path(str(self.root / "bin"))
        self.containers = {}
        self.write_containers()
        self.applier = self.new_applier()

    def use_path(self, path):
        changed = mock.patch.dict(os.environ, {"PATH": path})
        changed.start()
        self.addCleanup(changed.stop)

    def new_applier(self, **limits):
        listed = allowlist.Allowlist(str(self.file), workspace=str(self.root / "workspace"),
                                     own_folder=str(self.root / "state"), clone_file=str(REPOSITORY / "allowlist.txt"))
        return apply.Applier(listed, **limits)

    def write_containers(self):
        (self.root / "containers").write_text(json.dumps(self.containers))

    def add(self, name, *, source=None, caps=("CAP_NET_ADMIN",), mount=None, described=None, **does):
        """A running container of devenv. `does`: answer, code, seconds, deaf."""
        found = {"Type": "bind", "Source": str(source or self.file), "Destination": "/etc/devenv/allowlist.txt"}
        self.containers[container_id(len(self.containers) + 1)] = {
            "described": {"name": f"/{name}", "caps": caps and list(caps), "mounts": [
                {"Type": "volume", "Source": "/v", "Destination": "/home/node/.claude"}, {**found, **(mount or {})}],
                **(described or {})},
            "answer": APPLIED, **does}
        self.write_containers()

    def digest(self):
        return hashlib.sha256(self.file.read_bytes()).hexdigest()

    def press(self):
        self.applier.start({"digest": self.digest()})

    def finished(self):
        """The result of the run, when it is over."""
        end = time.monotonic() + WAIT_SECONDS
        while self.applier.progress()["over"] is None:
            self.assertLess(time.monotonic(), end, "the run does not end")
            time.sleep(0.01)
        return self.applier.progress()

    def outcomes(self):
        return {session["name"]: session["outcome"] for session in self.finished()["sessions"]}

    def calls(self, command):
        noted = [json.loads(note.read_text()) for note in (self.root / "calls").iterdir()]
        return [call for call in noted if call["arguments"][0] == command]

    def assert_refused(self, code, request=None):
        with self.assertRaises(RequestRefused) as refused:
            self.applier.start({"digest": self.digest()} if request is None else request)
        self.assertEqual(refused.exception.code, code)


class RequestTest(ApplyTestCase):
    def test_should_refuse_another_list_than_the_page_shows(self):
        self.assert_refused("allowlist-changed", {"digest": "0" * 64})
        self.assertEqual((self.applier.progress(), self.calls("ps")), (None, []))

    def test_should_take_nothing_but_the_digest(self):
        for request in ({}, {"digest": self.digest(), "container": container_id(1)}, {"digest": f"{self.digest()}\n"},
                        {"digest": None}, {"digest": ["a"]}):
            with self.subTest(request=request):
                self.assert_refused("bad-request", request)

    def test_should_refuse_a_list_with_an_error_in_any_line_or_without_a_line(self):
        for text in (f"{TEXT}*.example.com\n", f"a.example b.example\n{TEXT}", f"{TEXT}192.0.2.7/24", "# nothing\n"):
            with self.subTest(text=text):
                self.file.write_text(text)
                self.assert_refused("allowlist-invalid")

    def test_should_refuse_a_file_that_the_panel_does_not_edit(self):
        self.file.rename(self.root / "real.txt")
        self.file.symlink_to(self.root / "real.txt")
        self.assert_refused("allowlist-not-editable")


class SessionsTest(ApplyTestCase):
    def test_should_reach_only_the_sessions_that_use_this_file_and_count_the_others(self):
        (self.root / "link").symlink_to(self.root / "lists")
        # A path that is not whole must not be read from the directory of the panel.
        self.addCleanup(os.chdir, os.getcwd())
        os.chdir(self.root)
        self.add("devenv-shop-1a2b3c4d-claude-1")
        self.add("devenv-reports-5e6f7a8b-codex-1", source=self.root / "link" / "allowlist.txt")
        self.add("another-file", source=self.root / "lists" / "other.txt")
        self.add("path-of-another-system", source="lists/allowlist.txt")
        self.add("volume", mount={"Type": "volume"})
        self.add("elsewhere", mount={"Destination": "/app/allowlist.txt"})
        self.add("not-described", described={"mounts": 7})
        self.press()
        result = self.finished()
        self.assertEqual([session["name"] for session in result["sessions"]],
                         ["devenv-reports-5e6f7a8b-codex-1", "devenv-shop-1a2b3c4d-claude-1"])
        self.assertEqual(result["others"], 5)
        reached = {word for call in self.calls("exec") for word in call["arguments"] if word in self.containers}
        self.assertEqual(reached, {container_id(1), container_id(2)})

    def test_should_say_that_no_session_uses_the_file(self):
        self.press()
        result = self.finished()
        self.assertEqual((result["sessions"], result["others"], result["problem"]), ([], 0, None))

    def test_should_leave_a_session_without_the_filter_alone(self):
        for name, caps in (("open", None), ("other-right", ["CAP_NET_RAW"]), ("old-docker", ["NET_ADMIN"])):
            self.add(name, caps=caps)
        self.press()
        self.assertEqual(self.outcomes(), {"open": "open", "other-right": "open", "old-docker": "applied"})
        self.assertEqual(len(self.calls("exec")), 1)

    def test_should_say_that_docker_is_missing_or_does_not_answer(self):
        self.containers["silent"] = {}
        self.write_containers()
        self.press()
        self.assertEqual(self.finished()["problem"], "docker-silent")
        self.use_path(str(self.root / "calls"))
        self.press()
        self.assertEqual(self.finished()["problem"], "no-docker")

    def test_should_count_a_session_that_it_cannot_read(self):
        self.add("odd", described={"name": "/not a name"})
        self.press()
        result = self.finished()
        self.assertEqual((result["problem"], result["others"], result["sessions"]), (None, 1, []))

    def test_should_start_no_docker_of_the_directory_that_the_panel_was_started_in(self):
        before = os.getcwd()
        self.addCleanup(os.chdir, before)
        os.chdir(self.root / "bin")
        for path in (".", "", f"{os.curdir}/"):
            with self.subTest(path=path):
                self.use_path(f"{path}{os.pathsep}{self.root / 'calls'}")
                self.press()
                self.assertEqual(self.finished()["problem"], "no-docker")
        self.assertEqual(self.calls("ps"), [])

    def test_should_take_no_id_that_is_not_one_of_docker(self):
        for name in ("0123456789ab", "--privileged", f"{'a' * 64}b", "A" * 64):
            with self.subTest(name=name):
                self.containers = {name: {"described": None}}
                self.write_containers()
                self.press()
                self.assertEqual(self.finished()["problem"], "docker-silent")
        self.assertEqual(self.calls("inspect") + self.calls("exec"), [])


class CommandTest(ApplyTestCase):
    def test_should_give_docker_fixed_words_the_id_and_the_script(self):
        self.add("devenv-shop-1a2b3c4d-claude-1")
        self.press()
        self.finished()
        (called,) = self.calls("exec")
        self.assertEqual(called["arguments"], [
            "exec", "-i", "-u", "root", "-w", "/", container_id(1), "/usr/bin/env", "-i",
            "PATH=/usr/sbin:/usr/bin:/sbin:/bin", "/usr/bin/timeout", "-k", "2", "25", "/bin/sh", "-c",
            SCRIPT.read_text()])
        self.assertEqual(called["given"], f"{self.digest()}\n{TEXT}")
        (listed,), (looked,) = self.calls("ps"), self.calls("inspect")
        self.assertEqual(listed["arguments"],
                         ["ps", "--no-trunc", "--filter", "label=devenv", "--format", "{{.ID}}"])
        self.assertEqual(looked["arguments"], [
            "inspect", "--type", "container", "--format", '{"id":{{json .Id}},"name":{{json .Name}},'
            '"mounts":{{json .Mounts}},"caps":{{json .HostConfig.CapAdd}}}', container_id(1)])

    def test_should_put_no_text_of_the_list_into_an_argument(self):
        self.file.write_text("# $(touch /tmp/x) --privileged\nmarked.example.com # `id`\n192.0.2.7\n")
        self.add("devenv-shop-1a2b3c4d-claude-1")
        self.press()
        self.assertEqual(self.outcomes(), {"devenv-shop-1a2b3c4d-claude-1": "applied"})
        words = [word for command in ("ps", "inspect", "exec") for call in self.calls(command)
                 for word in call["arguments"]]
        for text in ("marked", "touch /tmp", "--privileged", self.digest()):
            self.assertFalse([word for word in words if text in word], text)

    def test_should_end_the_script_in_the_container_before_the_panel_gives_up(self):
        self.assertLess(apply.SCRIPT_SECONDS + 2, apply.RUN_SECONDS)

    def test_should_give_a_list_of_the_largest_size(self):
        self.file.write_text("192.0.2.7\n" + "#" * (allowlist.MAX_FILE_BYTES - 10))
        self.add("reads", answer="applied 1\nend\n")
        self.add("does-not-read", answer="failed busy\nend\n", code=1, deaf=True)
        self.press()
        self.assertEqual(self.outcomes(), {"reads": "applied", "does-not-read": "busy"})
        self.assertIn(self.file.read_text(), [call["given"].partition("\n")[2] for call in self.calls("exec")])


class ResultTest(ApplyTestCase):
    def test_should_have_the_shape_of_the_example_file(self):
        self.add("devenv-shop-1a2b3c4d-claude-1")
        self.press()
        result, example = self.finished(), json.loads(EXAMPLE.read_bytes())
        self.assertEqual((result.keys(), result["sessions"][0].keys()), (example.keys(), example["sessions"][0].keys()))
        self.assertLessEqual({session["outcome"] for session in example["sessions"]}, set(apply.OUTCOMES))
        self.assertEqual(result["digest"], self.digest())

    def test_should_go_on_after_a_session_that_fails(self):
        self.applier = self.new_applier(run_seconds=1)
        failures = {"1-hangs": {"seconds": 30}, "2-ends": {"answer": "", "code": 1},
                    "3-says-other": {"answer": "\x1b[2J"}, "4-fails": {"answer": "failed no-filter\nend\n", "code": 1},
                    "6-floods": {"answer": "a" * 600000}}
        for name, does in failures.items():
            self.add(name, **does)
        self.add("7-works", answer="applied 1\nleft shop.example.com\nend\n")
        self.press()
        self.assertEqual(self.outcomes(), {
            "1-hangs": "unclear", "2-ends": "unclear", "3-says-other": "unclear", "4-fails": "no-filter",
            "6-floods": "unclear", "7-works": "applied"})
        works = self.finished()["sessions"][-1]
        self.assertEqual((works["entries"], works["left"], works["left_count"]), (1, ["shop.example.com"], 1))

    def test_should_go_on_when_all_that_it_works_on_hang(self):
        self.applier = self.new_applier(run_seconds=1)
        for number in range(apply.MOST_AT_ONCE):
            self.add(f"1-hangs-{number}", seconds=30)
        self.add("2-works")
        self.press()
        self.assertEqual(self.outcomes()["2-works"], "applied")

    def test_should_read_no_more_than_the_limit(self):
        command = [sys.executable, "-IS", "-c", "print('a' * 1999)"]
        self.assertEqual(apply.run(command, seconds=WAIT_SECONDS, most_bytes=2000), (0, b"a" * 1999 + b"\n"))
        with self.assertRaises(apply.NoAnswer):
            apply.run(command, seconds=WAIT_SECONDS, most_bytes=1999)

    def test_should_count_only_an_answer_that_fits_the_list(self):
        entries = ["shop.example.com", "192.0.2.0/24", "192.0.2.0/24"]
        good = "applied 2\nleft 192.0.2.0/24\nend\n"
        self.assertEqual(apply.outcome_of(0, good.encode(), entries)["outcome"], "applied")
        for code, answer in ((1, good), (124, good), (0, good[:-4]), (0, f"{good}\n"), (0, f"x{good}"), (0, ""),
                             (0, "applied 3\nleft 192.0.2.0/24\nend\n"), (0, "applied 2\nend\n"),
                             (0, "applied 2\nleft other.example.com\nend\n"),
                             (0, "applied 1\nleft shop.example.com\nleft shop.example.com\nend\n"),
                             (0, "applied 0\nend\n"), (0, "failed busy\nend\n"), (1, "failed other\nend\n"),
                             (1, "failed busy\n")):
            with self.subTest(code=code, answer=answer):
                self.assertEqual(apply.outcome_of(code, answer.encode(), entries), {"outcome": "unclear"})

    def test_should_name_the_first_names_that_were_left_out_and_count_them_all(self):
        names = [f"h{number}.example.com" for number in range(12)]
        answer = "applied 1\n" + "".join(f"left {name}\n" for name in names) + "end\n"
        result = apply.outcome_of(0, answer.encode(), ["192.0.2.7", *names])
        self.assertEqual((result["left"], result["left_count"]), (names[:10], 12))


class RunTest(ApplyTestCase):
    def test_should_answer_at_once_and_refuse_a_second_press_until_the_end(self):
        self.add("slow", seconds=1)
        self.press()
        self.assert_refused("apply-running")
        self.assertIsNone(self.applier.progress()["over"])
        self.finished()
        self.press()
        self.assertEqual((self.outcomes(), len(self.calls("exec"))), ({"slow": "applied"}, 2))

    def test_should_show_each_session_while_it_waits_and_runs(self):
        for number in range(5):
            self.add(f"session-{number}", seconds=1)
        self.press()
        end = time.monotonic() + WAIT_SECONDS
        seen = []
        while sorted(seen) != ["running"] * 4 + ["waiting"]:
            self.assertLess(time.monotonic(), end, seen)
            seen = [session["outcome"] for session in self.applier.progress()["sessions"]]
        self.assertEqual(set(self.outcomes().values()), {"applied"})

    def test_should_reach_at_most_four_sessions_at_a_time(self):
        for number in range(9):
            self.add(f"session-{number}", seconds=0.3)
        self.press()
        self.finished()
        calls = self.calls("exec")
        together = [sum(other["began"] <= call["began"] < other["ended"] for other in calls) for call in calls]
        self.assertEqual(len(calls), 9)
        self.assertLessEqual(max(together), 4)

    def test_should_give_all_sessions_the_list_that_was_on_the_page(self):
        for number in range(6):
            self.add(f"session-{number}", seconds=0.3)
        shown = self.digest()
        self.press()
        self.file.write_text("other.example.com\n")
        self.assertEqual(self.finished()["digest"], shown)
        self.assertEqual({call["given"] for call in self.calls("exec")}, {f"{shown}\n{TEXT}"})

    def test_should_end_with_a_result_after_an_error_of_its_own(self):
        self.add("session")
        with mock.patch.object(apply, "outcome_of", side_effect=RuntimeError), \
                mock.patch.object(sys, "stderr") as terminal:
            self.press()
            self.assertEqual(self.outcomes(), {"session": "unclear"})
            self.assertIn("RuntimeError in ", "".join(call.args[0] for call in terminal.write.call_args_list))
        with mock.patch.object(apply.shutil, "which", side_effect=RuntimeError), mock.patch.object(sys, "stderr"):
            self.press()
            self.assertEqual(self.finished()["problem"], "failed")

    def test_should_not_be_over_while_a_session_is_worked_on_and_the_next_thread_cannot_start(self):
        for number in range(2):
            self.add(f"slow-{number}", seconds=0.5)
        start, names = threading.Thread.start, []

        def start_all_but_the_second_helper(thread):
            names.append(thread.name)
            if len(names) == 3:
                raise RuntimeError("can't start new thread")
            start(thread)

        with mock.patch.object(threading.Thread, "start", start_all_but_the_second_helper), \
                mock.patch.object(sys, "stderr"):
            self.press()
            result = self.finished()
        self.assertEqual((result["problem"], self.outcomes()), ("failed", {"slow-0": "applied", "slow-1": "applied"}))
        self.assertTrue(all("ended" in call for call in self.calls("exec")))

    def test_should_leave_no_thread_that_keeps_the_program_from_ending(self):
        self.add("slow", seconds=1)
        before = set(threading.enumerate())
        self.press()
        end = time.monotonic() + WAIT_SECONDS
        while not self.calls("exec"):
            self.assertLess(time.monotonic(), end, "docker is not started")
            time.sleep(0.01)
        self.assertEqual([thread for thread in set(threading.enumerate()) - before if not thread.daemon], [])
        self.finished()


if __name__ == "__main__":
    unittest.main()
