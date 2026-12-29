"""Gives the saved allowlist to the sessions that are open now. It is the only part of the panel that starts a program.

The program is `docker` of the owner, without a shell, and it changes the network filter of running containers. So no
text of the page, of the list or of a session is in its arguments: they stand here, but for the ids of containers,
which come from `docker ps`. apply-allowlist.sh does the work in the container and gets the list on its stdin. Nothing
that a container answers is shown as it is: an answer counts only when it fits the list that was sent.
"""

import collections
import contextlib
import hashlib
import json
import os
from pathlib import Path
import re
import selectors
import shutil
import subprocess
import sys
import threading
import time

from devenv_panel import cards
from devenv_panel.allowlist import entries_of
from devenv_panel.output import where_it_failed
from devenv_panel.state import RequestRefused, utc_now

SCRIPT_FILE = Path(__file__).resolve().parent.parent / "apply-allowlist.sh"
LIST_IN_SESSION = "/etc/devenv/allowlist.txt"

LIST_SESSIONS = ("ps", "--no-trunc", "--filter", "label=devenv", "--format", "{{.ID}}")
# Not the whole description: that has the environment of the session, which can hold tokens.
LOOK_AT = ("inspect", "--type", "container", "--format",
           '{"id":{{json .Id}},"name":{{json .Name}},"mounts":{{json .Mounts}},"caps":{{json .HostConfig.CapAdd}}}')
RUN_IN = ("exec", "-i", "-u", "root", "-w", "/")
# The environment of the session must not choose a program. `timeout` ends the script also when the panel is gone.
SCRIPT_SECONDS = 25
SHELL = ("/usr/bin/env", "-i", "PATH=/usr/sbin:/usr/bin:/sbin:/bin",
         "/usr/bin/timeout", "-k", "2", str(SCRIPT_SECONDS), "/bin/sh", "-c")

LOOK_SECONDS = 10
RUN_SECONDS = 30
MOST_AT_ONCE = 4
MAX_LOOK_BYTES = 1024 * 1024
# Room for a list of the largest size of which every name is left out.
MAX_ANSWER_BYTES = 512 * 1024
SHOWN_LEFT = 10

CONTAINER_ID = re.compile(r"[0-9a-f]{64}")
CONTAINER_NAME = re.compile(r"/?([a-zA-Z0-9][a-zA-Z0-9_.-]{0,199})")
FILTER_RIGHT = {"NET_ADMIN", "CAP_NET_ADMIN", "ALL", "CAP_ALL"}
APPLIED = re.compile(r"applied ([1-9][0-9]{0,5})\n((?:left [^\s]+\n)*)end\n")
FAILED = re.compile(r"failed (no-filter|busy|slow|nothing|failed)\nend\n")

# What became of a session. `unclear` is every answer that does not fit: the old or the new list is in place.
OUTCOMES = ("applied", "open", "no-filter", "busy", "slow", "nothing", "failed", "unclear")
UNFINISHED = ("waiting", "running")
# Why no session was reached at all, or not all of them.
PROBLEMS = ("no-docker", "docker-silent", "failed")
ERROR_CODES = ("apply-running",)


class NoAnswer(Exception):
    """A program did not start, took too long or said too much."""


class Applier:
    """One run at a time, in threads of its own: the page asks `progress` for how it goes."""

    def __init__(self, allowlist, *, now=utc_now, run_seconds=RUN_SECONDS, look_seconds=LOOK_SECONDS):
        """Raises ValueError without the script."""
        self._allowlist = allowlist
        self._now = now
        self._run_seconds = run_seconds
        self._look_seconds = look_seconds
        try:
            self._script = SCRIPT_FILE.read_text(encoding="utf-8")
        except OSError:
            raise ValueError(f"a file is missing or cannot be read: {SCRIPT_FILE}") from None
        self._lock = threading.Lock()
        self._last = None  # the last run, which `progress` describes

    def start(self, request):
        """Starts to give the file to the open sessions and does not wait. Raises RequestRefused."""
        if request.keys() != {"digest"}:
            raise RequestRefused("bad-request")
        text = self._allowlist.text_to_apply(request["digest"])
        worker = threading.Thread(target=self._work, args=(text,), daemon=True)
        with self._lock:
            if self._last and self._last["over"] is None:
                raise RequestRefused("apply-running")
            before = self._last
            self._last = {"digest": request["digest"], "started": cards.utc_time(self._now()), "over": None,
                          "problem": None, "others": 0, "sessions": []}
            try:
                worker.start()
            except BaseException:
                self._last = before
                raise

    def progress(self):
        """For the state object: the last run since the panel started, or None."""
        with self._lock:
            return self._last and {**self._last, "sessions": [dict(session) for session in self._last["sessions"]]}

    def _work(self, text):
        problem = "failed"
        try:
            problem = self._apply_to_all(text)
        except Exception as error:
            _report(error)
        finally:
            with self._lock:
                for session in self._last["sessions"]:
                    if session["outcome"] in UNFINISHED:
                        session["outcome"] = "unclear"
                self._last.update(problem=problem, over=cards.utc_time(self._now()))

    def _apply_to_all(self, text):
        """Returns one of PROBLEMS or None."""
        docker = shutil.which("docker")
        # A relative one would be a program of the directory that the panel was started in: the project.
        if not docker or not os.path.isabs(docker):
            return "no-docker"
        try:
            found, others = self._sessions(docker)
        except NoAnswer:
            return "docker-silent"
        sessions = [{"name": name, "outcome": "waiting" if has_filter else "open", "entries": None, "left": [],
                     "left_count": 0} for _, name, has_filter in found]
        with self._lock:
            self._last.update(others=others, sessions=sessions)
        waiting = collections.deque((container, session) for (container, _, has_filter), session
                                    in zip(found, sessions) if has_filter)
        helpers = [threading.Thread(target=self._take_turns, args=(docker, text, waiting), daemon=True)
                   for _ in range(min(MOST_AT_ONCE, len(waiting)))]
        started = []
        try:
            for helper in helpers:
                helper.start()
                started.append(helper)
        finally:
            # The run is not over while one of them works, also when the next one could not start.
            for helper in started:
                helper.join()
        return None

    def _sessions(self, docker):
        """([(container id, name, whether it has a filter)], the number of the others): the open sessions of devenv that
        use this file, and those that do not or cannot be told. Raises NoAnswer."""
        code, output = run([docker, *LIST_SESSIONS], seconds=self._look_seconds, most_bytes=MAX_LOOK_BYTES)
        containers = output.decode("utf-8", "replace").split()
        if code or not all(map(CONTAINER_ID.fullmatch, containers)):
            raise NoAnswer
        if not containers:
            return [], 0
        # It ends with an error when one of them has ended meanwhile, and describes the others all the same.
        _, output = run([docker, *LOOK_AT, *containers], seconds=self._look_seconds, most_bytes=MAX_LOOK_BYTES)
        if not output.strip():
            raise NoAnswer
        described = _described(output)
        own_file = os.path.realpath(self._allowlist.path)
        found = [(container, *described[container][:2]) for container in containers
                 if container in described and described[container][2] == own_file]
        return sorted(found, key=lambda session: session[1]), len(containers) - len(found)

    def _take_turns(self, docker, text, waiting):
        while True:
            try:
                container, session = waiting.popleft()
            except IndexError:
                return
            self._set(session, {"outcome": "running"})
            result = {"outcome": "unclear"}
            try:
                result = self._apply_to_one(docker, container, text)
            except NoAnswer:
                pass
            except Exception as error:
                _report(error)
            self._set(session, result)

    def _apply_to_one(self, docker, container, text):
        content = text.encode("utf-8")
        given = hashlib.sha256(content).hexdigest().encode("ascii") + b"\n" + content
        code, output = run([docker, *RUN_IN, container, *SHELL, self._script], given, seconds=self._run_seconds,
                           most_bytes=MAX_ANSWER_BYTES)
        return outcome_of(code, output, entries_of(text))

    def _set(self, session, changes):
        with self._lock:
            session.update(changes)


def outcome_of(code, output, entries):
    """What the page may show of an answer of apply-allowlist.sh to a list with these entries."""
    answer = output.decode("utf-8", "replace")
    failed = FAILED.fullmatch(answer)
    if failed and code:
        return {"outcome": failed[1]}
    applied = APPLIED.fullmatch(answer)
    if not applied or code:
        return {"outcome": "unclear"}
    count, left = int(applied[1]), [line.partition(" ")[2] for line in applied[2].splitlines()]
    if count + len(left) != len(entries) or collections.Counter(left) - collections.Counter(entries):
        return {"outcome": "unclear"}
    return {"outcome": "applied", "entries": count, "left": left[:SHOWN_LEFT], "left_count": len(left)}


def _described(output):
    """{container id: (name, whether it has a filter, the file of its allowlist on the host or None)}."""
    described = {}
    for line in output.splitlines():
        try:
            entry = json.loads(line)
            name = CONTAINER_NAME.fullmatch(entry["name"])
            files = [mount["Source"] for mount in entry["mounts"] or ()
                     if mount["Type"] == "bind" and mount["Destination"] == LIST_IN_SESSION]
            has_filter = not FILTER_RIGHT.isdisjoint(entry["caps"] or ())
            described[entry["id"]] = (name[1], has_filter, _real_path(files[0]) if files else None)
        except (ValueError, TypeError, KeyError):
            # It counts as one that the panel cannot tell.
            continue
    return described


def _real_path(path):
    """None for a path that is none of this host, as another system in between can give."""
    return os.path.realpath(path) if os.path.isabs(path) else None


def run(arguments, given=b"", *, seconds, most_bytes):
    """(exit code, output) of a program that gets `given` on its stdin. Raises NoAnswer."""
    deadline = time.monotonic() + seconds
    try:
        process = subprocess.Popen(arguments, stdin=subprocess.PIPE, stdout=subprocess.PIPE,
                                   stderr=subprocess.DEVNULL, bufsize=0, cwd="/")
    except OSError:
        raise NoAnswer from None
    try:
        output = _exchange(process, given, deadline, most_bytes)
        return process.wait(max(0, deadline - time.monotonic())), output
    except subprocess.TimeoutExpired:
        raise NoAnswer from None
    finally:
        process.kill()
        process.stdin.close()
        process.stdout.close()
        process.wait()


def _exchange(process, given, deadline, most_bytes):
    """Writes and reads at the same time: with one after the other, two full pipes would wait for each other."""
    os.set_blocking(process.stdin.fileno(), False)
    left, output = memoryview(given), bytearray()
    with selectors.DefaultSelector() as ready:
        ready.register(process.stdin, selectors.EVENT_WRITE)
        ready.register(process.stdout, selectors.EVENT_READ)
        while True:
            seconds = deadline - time.monotonic()
            if seconds <= 0:
                raise NoAnswer
            for key, _ in ready.select(seconds):
                if key.fileobj is process.stdout:
                    piece = os.read(key.fd, 64 * 1024)
                    if not piece:
                        return bytes(output)
                    output += piece
                    if len(output) > most_bytes:
                        raise NoAnswer
                    continue
                # A program that wants no more input still gives an answer.
                written = len(left)
                with contextlib.suppress(BrokenPipeError):
                    written = os.write(key.fd, left)
                left = left[written:]
                if not left:
                    ready.unregister(process.stdin)
                    process.stdin.close()


def _report(error):
    print(f"devenv panel: the allowlist is not applied to all: {where_it_failed(error)}", file=sys.stderr, flush=True)
