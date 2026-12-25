"""The units of the panel: the parts of the page that have a tab, and mostly data, of their own.

`UNITS` is the one place that names them all; "Adding a tab to the panel" in CONTRIBUTING.md says how to add
one. A unit is code of this repository. What it reads is not: sessions write the workspace, so a reader goes through
`safe_read`.
"""

import dataclasses
import datetime
import math
import os
import re
import sys
import threading
import time
from typing import Callable, Optional

from devenv_panel import addons, board, cards, safe_read
from devenv_panel.output import MAX_NOTICES_PER_SOURCE, is_notice, notice, to_json, where_it_failed

ID_PATTERN = re.compile(r"[a-z][a-z0-9-]{0,30}")
SCRIPT_PATTERN = re.compile(r"[a-z0-9-]+\.js")
STYLE_PATTERN = re.compile(r"[a-z0-9-]+\.css")
# The tab of the core.
INBOX_ID = "inbox"

# Half of what the whole state may take, so that the cards always have room.
MOST_UNITS_BYTES = 1024 * 1024
# All notices of one unit, as JSON. The add-ons, with the most notices, stay below it by their own limits.
MOST_NOTICES_BYTES = 64 * 1024
SLOW_SECONDS = 30


@dataclasses.dataclass(frozen=True)
class Unit:
    """`read(context)` returns (data for the page, notices); a unit without data has none.

    `folder` is what the notices about the unit name: the place in the workspace that it reads.
    """

    id: str
    script: str
    style: Optional[str] = None
    read: Optional[Callable] = None
    most_bytes: int = 0
    refresh_seconds: float = 2
    folder: str = ""


@dataclasses.dataclass(frozen=True)
class Context:
    """All that a reader gets. `workspace` is the open directory, valid during the call; `switches` and `sessions`
    are copies of those in the state object.

    `described` is {id: the digest of the description at the click} for the stored switches.
    `session_file(start, name, most_bytes)` gives the bytes of a status file of one of `sessions`, or None when there
    is none, and raises `safe_read.Refused`.
    """

    workspace: int
    now: datetime.datetime
    switches: dict
    sessions: tuple
    described: dict
    session_file: Callable


def no_session_file(start, name, most_bytes):
    """The `session_file` of a reader without the folders of the sessions."""
    return None


UNITS = (
    Unit(id="activity", script="activity.js", style="activity.css"),
    Unit(id="conveyor", read=board.read_unit, most_bytes=512 * 1024, folder="docs",
         script="conveyor.js", style="conveyor.css"),
    Unit(id="addons", read=addons.read_unit, most_bytes=384 * 1024, folder=".agents/addons",
         script="addons.js", style="addons.css"),
    Unit(id="help", script="help.js", style="help.css"),
)


def check_registry(registry):
    """Raises ValueError for units that cannot stand together."""
    for unit in registry:
        _check_unit(unit)
    for what, names in (("id", [unit.id for unit in registry]), ("script", [unit.script for unit in registry]),
                        ("style", [unit.style for unit in registry if unit.style is not None])):
        for name in names:
            if names.count(name) > 1:
                raise ValueError(f"two units have the {what} {name!r}")
    total = sum(unit.most_bytes for unit in registry)
    if total > MOST_UNITS_BYTES:
        raise ValueError(f"the units may take {total} bytes together, more than {MOST_UNITS_BYTES}")


def _check_unit(unit):
    if not ID_PATTERN.fullmatch(unit.id) or unit.id == INBOX_ID:
        raise ValueError(f"a unit cannot have the id {unit.id!r}")
    if not SCRIPT_PATTERN.fullmatch(unit.script):
        raise ValueError(f"the unit {unit.id} cannot have the script {unit.script!r}")
    if unit.style is not None and not STYLE_PATTERN.fullmatch(unit.style):
        raise ValueError(f"the unit {unit.id} cannot have the style {unit.style!r}")
    if type(unit.most_bytes) is not int:
        raise ValueError(f"the unit {unit.id} needs a whole number as most_bytes")
    if (unit.read is None) != (unit.most_bytes == 0) or unit.most_bytes < 0:
        raise ValueError(f"the unit {unit.id} needs both a reader and most_bytes, or none of them")
    if type(unit.refresh_seconds) not in (int, float) or not 0 < unit.refresh_seconds < math.inf:
        raise ValueError(f"the unit {unit.id} needs a number over 0 as refresh_seconds")


class UnitReader:
    """Reads the units of one workspace and keeps their last entries, for requests that come at the same time.

    A unit is read by the request that finds it due; a request that meets a running read takes the last entry and
    does not wait. `now` gives the time of day, `clock` the seconds for "due" and "slow".
    """

    def __init__(self, registry, workspace, *, now, clock=time.monotonic):
        self._workspace = workspace
        self._now = now
        self._clock = clock
        self._units = [_UnitState(unit) for unit in registry if unit.read is not None]
        self._reported = set()
        # For the fields of the units and `_reported`. Never held during a read.
        self._bookkeeping = threading.Lock()

    def read(self, switches, sessions, described=None, session_file=no_session_file):
        """({unit id: its entry in the state object}, the notices of all units). The arguments are for `Context`."""
        settings = (dict(switches), dict(described or {}))
        with _FolderOpenedOnce(self._workspace) as workspace:
            for unit_state in self._units:
                if self._claim(unit_state, settings):
                    self._read_claimed(unit_state, workspace, settings, sessions, session_file)
        with self._bookkeeping:
            entries = {unit_state.unit.id: self._entry(unit_state) for unit_state in self._units}
            return entries, _joined_notices(self._units)

    def make_due(self):
        """After a write of the owner. A read that runs now may have missed it, so it does not count."""
        with self._bookkeeping:
            for unit_state in self._units:
                unit_state.is_due = True

    def _claim(self, unit_state, settings):
        """Whether the caller must read the unit now."""
        with self._bookkeeping:
            if unit_state.is_running:
                return False
            now = self._clock()
            # The settings too: a request from before a write can take the unit after `make_due`, with the old ones.
            if not (unit_state.is_due or unit_state.settings != settings
                    or now - unit_state.started >= unit_state.unit.refresh_seconds):
                return False
            unit_state.is_running, unit_state.is_due = True, False
            unit_state.started, unit_state.settings = now, settings
            return True

    def _read_claimed(self, unit_state, workspace, settings, sessions, session_file):
        result = None
        try:
            result = self._result(unit_state.unit, workspace, settings, sessions, session_file)
        finally:
            with self._bookkeeping:
                unit_state.is_running = False
                if result:
                    unit_state.entry, unit_state.notices = result

    def _result(self, unit, workspace, settings, sessions, session_file):
        """(the entry, the notices). Trouble in one unit must not take the cards or another unit off the page."""
        now = self._now()
        read_at = cards.utc_time(now)
        try:
            folder = workspace.descriptor()
        except (OSError, safe_read.Refused):
            return _entry(None, read_at, "failed"), [_workspace_notice(".", "unreadable")]
        try:
            switches, described = map(dict, settings)
            context = Context(workspace=folder, now=now, switches=switches, described=described,
                              sessions=tuple(dict(session) for session in sessions), session_file=session_file)
            data, notices = unit.read(context)
            size = len(to_json(data))
            _check_notices(notices)
        except Exception as error:
            self._report_once(f"the unit {unit.id} cannot be read: {where_it_failed(error)}")
            return _entry(None, read_at, "failed"), [_unit_notice(unit, "unreadable")]
        if size > unit.most_bytes:
            return _entry(None, read_at, "too-big"), [*notices, _unit_notice(unit, "cut")]
        return _entry(data, read_at), list(notices)

    def _entry(self, unit_state):
        if unit_state.is_running and self._clock() - unit_state.started > SLOW_SECONDS:
            return {**unit_state.entry, "problem": "slow"}
        return dict(unit_state.entry)

    def _report_once(self, message):
        """The page asks every two seconds."""
        with self._bookkeeping:
            is_new = message not in self._reported
            self._reported.add(message)
        if is_new:
            print(f"devenv panel: {message}", file=sys.stderr, flush=True)


class _UnitState:
    """A unit with its last entry and its last read."""

    def __init__(self, unit):
        self.unit = unit
        self.entry = _entry(None, None, "not-read")
        self.notices = []
        self.is_running = False
        self.is_due = True
        self.started = None
        # (the switches, the digests) of the last read.
        self.settings = None


class _FolderOpenedOnce:
    """Opened by the first unit that needs it, so not at all when none is due."""

    def __init__(self, path):
        self._path = path
        self._descriptor = None

    def descriptor(self):
        if self._descriptor is None:
            self._descriptor = safe_read.open_folder(self._path)
        return self._descriptor

    def __enter__(self):
        return self

    def __exit__(self, *_):
        if self._descriptor is not None:
            os.close(self._descriptor)


def _entry(data, read_at, problem=None):
    return {"data": data, "read_at": read_at, "problem": problem}


def _check_notices(notices):
    """Every answer holds them, also when all data is cut, so a wrong or a huge one would break the whole page."""
    if not isinstance(notices, list) or not all(map(is_notice, notices)):
        raise ValueError("the notices of a reader must be a list of notices")
    if len(to_json(notices)) > MOST_NOTICES_BYTES:
        raise ValueError("the notices of a reader are too large")


def _joined_notices(unit_states):
    """In the order of the units, each notice once: all units name an unreadable workspace in the same words."""
    notices, units = [], []
    for unit_state in unit_states:
        for one in unit_state.notices:
            if one not in notices:
                notices.append(one)
                units.append(unit_state.unit)
    if len(notices) <= MAX_NOTICES_PER_SOURCE:
        return notices
    # As many as leave room for one marker of each kind that is cut: the reports of the sessions must not end as "too
    # many descriptions".
    for most in reversed(range(MAX_NOTICES_PER_SOURCE)):
        kept, markers = notices[:most], []
        for one, unit in zip(notices[most:], units[most:]):
            marker = _too_many_like(one, unit)
            if marker not in kept and marker not in markers:
                markers.append(marker)
        if most + len(markers) <= MAX_NOTICES_PER_SOURCE:
            break
    return [*kept, *markers][:MAX_NOTICES_PER_SOURCE]


def _too_many_like(one, unit):
    """The marker for a notice that is cut."""
    if one["source"] == "session":
        return notice("session", "", one["file"].partition("/")[0], "too-many")
    return _unit_notice(unit, "too-many")


def _unit_notice(unit, problem):
    return _workspace_notice(unit.folder or unit.id, problem)


def _workspace_notice(file, problem):
    return notice("workspace", "", file, problem)
