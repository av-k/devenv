"""What the owner panel knows and writes: the sessions, their ask cards, the answers, the settings. The allowlist, the
one file outside its own folder, has a module of its own.

`Panel` works on the panel's own folder of one workspace, <state>/<slug>. In it a session can write only below
`sessions/<start>/requests`: everything there is read through `safe_read` and checked by `cards`, and nothing is
ever written there. `clear` moves the folder of the cards away as a whole.
"""

import contextlib
import datetime
import os
import re
import secrets
import shlex
import sys
import unicodedata

from devenv_panel import addons, cards, host_runs, reports, safe_read
from devenv_panel.output import MAX_NOTICES_PER_SOURCE, at_most, notice, to_json
from devenv_panel.own_files import (
    START_PATTERN, TEMPORARY_ENDING, is_locked, opened, own_subfolder, temporary_file, write_replacing)
from devenv_panel.units import UNITS, UnitReader

SWITCH = "inbox"
# In settings/addons.json. Descriptions come and go, and the panel keeps the switches of those that are gone.
MAX_SWITCHES = 100

# Start folders are never removed, so there can be many. The newest ones are read.
MAX_START_NAMES = 20000
MAX_STARTS_READ = 1000
MAX_SESSION_FILE_BYTES = 16 * 1024
MAX_SESSION_FILE_LINES = 20

MAX_CARD_NAMES = 300
MAX_CARDS_READ = 100
MAX_NOTE_NAMES = 1000
MAX_NOTES_READ = 100
MAX_RECENT_PER_SESSION = 20
# Over all sessions.
MAX_RECENT = 50
MAX_SESSIONS_SHOWN = 200
MAX_SESSION_VALUE_CHARS = 300
# The records of host runs that one state object reads, over all sessions: those of the recent cards first, so at least
# 150 are left for the open cards.
MAX_RUNS_READ = 200

# In the answers of a session: the owner's permission for the hook of the gh add-on, which reads it at each call.
GH_PERMISSION_FILE = "gh-auto.json"
GH_PERMISSION = {"format": 1}
# The agents of the `session` file in whose sessions Claude Code can run. "shell" is a start without an agent: the
# owner starts Claude Code in it by hand.
AGENTS_WITH_CLAUDE = {"claude", "shell"}

# In the owner's part of the state folder, which no session has as a mount. The panel never reads it.
CLEARED_CARDS_FOLDER = "cleared-cards"

LOCK_FILE = "alive.lock"

# What is looked through for the temporary name that a stopped write can leave.
MAX_ANSWER_NAMES = 1000

MAX_NOTICES = 50
MAX_SHOWN_NAME_CHARS = 120

# So that later.json stays below the size that parse_json_object takes.
MAX_LATER_CARDS = 300

STATE_FORMAT = 2

# `units.MOST_UNITS_BYTES` keeps the units well below this: a session can write what they read, and the cards need
# their room.
MAX_STATE_BYTES = 2 * 1024 * 1024

# Control and format characters (direction marks among them), half surrogates, private use and line separators.
HIDDEN_CATEGORIES = ("Cc", "Cf", "Cs", "Co", "Zl", "Zp")

HOST_RUN_FIELD = re.compile(r"\{(script|workspace)\}")


class RequestRefused(Exception):
    """A request of the page that is not carried out. `code` is an error code of the API."""

    def __init__(self, code):
        super().__init__(code)
        self.code = code


def utc_now():
    return datetime.datetime.now(datetime.timezone.utc)


def host_run_template_error(template):
    """Why the template of the host command cannot be used, or None."""
    if "{script}" not in template:
        return "it must hold {script}"
    if re.search(r"[{}]", HOST_RUN_FIELD.sub("", template)):
        return "it may hold no braces besides {script} and {workspace}"
    if "$(" in template or "`" in template:
        return "it may hold no command substitution: the panel cannot tell there whether a field stands in quotes"
    if _has_quoted_or_escaped_field(template):
        return "a field must stand outside quotes and not behind a backslash: the panel quotes the values itself"
    return None


def _has_quoted_or_escaped_field(template):
    """Whether a field starts while a quote of the shell is open, or right behind a backslash."""
    quote = ""
    index = 0
    while index < len(template):
        character = template[index]
        if quote and HOST_RUN_FIELD.match(template, index):
            return True
        if character == "\\" and quote != "'":
            if HOST_RUN_FIELD.match(template, index + 1):
                return True
            index += 1
        elif character == quote:
            quote = ""
        elif not quote and character in "'\"":
            quote = character
        index += 1
    return False


class Panel:
    """One workspace's part of the state folder, and the units that read the workspace itself.

    One call at a time, but for `with_units`: the units keep order among themselves.
    """

    def __init__(self, folder, workspace, *, units=UNITS, lang="en", host_run=None, recorder=None, allowlist=None,
                 applier=None, now=utc_now):
        """`recorder`: the words that start devenv-host-run. Without them the host command is the plain template.
        `allowlist`: an `Allowlist`, which the server also asks for the text. Without it the page shows none.
        `applier`: an `Applier` for it, which the server asks to give the list to the open sessions."""
        self.lang = lang
        self.allowlist = allowlist
        self.applier = applier
        self._folder = folder
        self._workspace = workspace
        self._host_run = host_run
        self._recorder = recorder
        self._units = UnitReader(units, workspace, now=now)
        self._now = now

    def announce(self):
        """Tells owner-ask and panel-addon in the sessions which of the later things this panel takes."""
        capabilities = {"format": cards.FORMAT_VERSION, "card_keys": list(cards.LATER_CARD_KEYS),
                        "addons": [reports.SWITCH_CAPABILITY, reports.STATUS_CAPABILITY]}
        with self._opened() as folder, own_subfolder(folder, "settings") as settings:
            write_replacing(settings, "capabilities.json", capabilities)

    def withdraw(self):
        """Takes back what `announce` said, as far as it can."""
        # A panel that is killed leaves the file behind: that is accepted.
        with contextlib.suppress(OSError, safe_read.Refused), self._opened() as folder, \
                opened(safe_read.open_subfolder(folder, "settings")) as settings:
            os.unlink("capabilities.json", dir_fd=settings)

    def read_state(self):
        """The object of GET /api/state, before the size bound of `encode_state`."""
        return self.with_units(self.read_core())

    def read_core(self):
        """The state object without the units and their notices, and with `described`, which only the units get."""
        now = self._now()
        notices = []
        with self._opened() as folder:
            switches, described = _read_switches(folder)
            later = set(_read_later(folder))
            starts = self._read_starts(folder, notices)
            shown = _shown_starts(starts, notices)
            entries = self._card_entries(shown, later, now)
            recent = _newest_recent(shown)
            _add_runs(folder, shown, entries, recent, notices)
        for start in shown:
            notices += start.notices.entries()
        return {
            "format": STATE_FORMAT,
            "now": cards.utc_time(now),
            "lang": self.lang,
            "workspace": {"path": self._workspace, "name": os.path.basename(self._workspace)},
            "switches": switches,
            "described": described,
            "host_run_configured": self._host_run is not None,
            "allowlist": self.allowlist and self.allowlist.summary(),
            "allowlist_apply": self.applier and self.applier.progress(),
            "sessions": [start.session_entry() for start in shown],
            "cards": entries,
            "recent": recent,
            "notices": _at_most_notices(notices),
        }

    def with_units(self, core):
        """The state object. It can take long: a unit that is due is read here."""
        shown = {key: value for key, value in core.items() if key != "described"}
        units, notices = self._units.read(core["switches"], core["sessions"], core["described"],
                                          self._session_file_of(core["sessions"]))
        return {**shown, "notices": _at_most_notices([*core["notices"], *notices]), "units": units}

    def answer(self, request):
        """Writes the owner's answer to one card, once. Raises RequestRefused."""
        content = _checked_request(request, needed=("start", "card", "card_sha256"),
                                   optional=("choice", "text", "seen"))
        if not _fits(content["card_sha256"], cards.DIGEST_PATTERN):
            raise RequestRefused("bad-request")
        with self._opened() as folder, _opened_start(folder, content["start"]) as start:
            card, digest = _find_card(start, content["card"])
            if content["card_sha256"] != digest:
                raise RequestRefused("card-changed")
            if card["kind"] not in cards.ANSWERABLE_KINDS:
                raise RequestRefused("not-answerable")
            if not _is_connected(start):
                raise RequestRefused("session-not-connected")
            answer = self._new_answer(card, digest, content)
            with opened(safe_read.open_subfolder(start, "answers")) as answers:
                _repair_answer(answers, card["id"])
                _write_once(answers, f"{card['id']}.json", answer)
        self._units.make_due()

    def set_later(self, request):
        """Puts a card off, or takes the mark back. Raises RequestRefused."""
        content = _checked_request(request, needed=("start", "card", "later"))
        if type(content["later"]) is not bool:
            raise RequestRefused("bad-request")
        marked = (content["start"], content["card"])
        with self._opened() as folder:
            with _opened_start(folder, content["start"]) as start:
                _find_card(start, content["card"])
            entries = [entry for entry in _read_later(folder) if entry != marked and _has_card(folder, *entry)]
            if content["later"]:
                entries.append(marked)
            _write_later(folder, entries[-MAX_LATER_CARDS:])
        self._units.make_due()

    def set_switch(self, request):
        """Stores the owner's click; `on` None takes the stored value away, also one that no description asks for any
        more. For on and off, `seen` is the digest of the description that the page showed: a session can change the
        file between the owner's look and the click. Raises RequestRefused."""
        switch_id, on, seen = map(request.get, ("id", "on", "seen"))
        is_by_default = on is None and switch_id != SWITCH
        needs_seen = not is_by_default and switch_id != SWITCH
        if (set(request) != ({"id", "on", "seen"} if needs_seen else {"id", "on"}) or not isinstance(switch_id, str)
                or type(on) is not bool and not is_by_default
                or needs_seen and not _fits(seen, cards.DIGEST_PATTERN)):
            raise RequestRefused("bad-request")
        with self._opened() as folder, own_subfolder(folder, "settings") as settings:
            data, is_there = _read_own_object(folder, "settings", "addons.json")
            switches, described = _stored_switches(data)
            is_clearing = is_by_default and switch_id in switches
            digest = None if switch_id == SWITCH or is_clearing else self._digest_of_switch(switch_id)
            if needs_seen and seen != digest:
                self._units.make_due()
                raise RequestRefused("description-changed")
            if not _is_inbox_on(data, is_there):
                # Off because the file cannot be used: a file that can be used again must not turn it on.
                switches.setdefault(SWITCH, False)
            # Taken out first: a dict keeps its order, so the last clicks stand last.
            switches.pop(switch_id, None)
            described.pop(switch_id, None)
            if not is_by_default:
                switches[switch_id] = on
                described[switch_id] = digest
            self._drop_surplus(switches, kept=(SWITCH, switch_id))
            write_replacing(settings, "addons.json", _switches_file(switches, described))
        self._units.make_due()

    def set_gh_auto(self, request):
        """Lets the Claude conversations of one session run the allowed `gh` calls without a question, or takes that
        back, also from a session that is lost: its container can live on. Raises RequestRefused."""
        if (set(request) != {"start", "on"} or not _fits(request["start"], START_PATTERN)
                or type(request["on"]) is not bool):
            raise RequestRefused("bad-request")
        with self._opened() as folder, _opened_start(folder, request["start"], "no-such-session") as start:
            if request["on"]:
                _give_gh_permission(start)
            else:
                _take_gh_permission(start)
        self._units.make_due()

    def clear(self, request):
        """Takes the cards of lost sessions off the panel and their permission for `gh` back. The folders of the
        cards go to an archive of the owner. Returns the starts that were not cleared, each with its error code. Raises
        RequestRefused."""
        starts = request.get("starts")
        if (set(request) != {"starts"} or not isinstance(starts, list) or not 1 <= len(starts) <= MAX_SESSIONS_SHOWN
                or not all(_fits(name, START_PATTERN) for name in starts)):
            raise RequestRefused("bad-request")
        not_cleared = []
        moment = self._now().strftime(cards.ID_TIME_FORMAT)
        with self._opened() as folder:
            for name in dict.fromkeys(starts):
                try:
                    _clear_start(folder, name, f"{name}.{moment}.{secrets.token_hex(4)}")
                except RequestRefused as refusal:
                    not_cleared.append({"start": name, "error": refusal.code})
        self._units.make_due()
        return {"not_cleared": not_cleared}

    def _digest_of_switch(self, switch_id):
        with self._opened_workspace() as workspace:
            digest = workspace is not None and addons.switch_digest(workspace, switch_id)
        if not digest:
            raise RequestRefused("no-such-switch")
        return digest

    def _drop_surplus(self, switches, kept):
        """Over the bound, the oldest go, and first those that no description asks for."""
        surplus = len(switches) - MAX_SWITCHES
        if surplus <= 0:
            return
        with self._opened_workspace() as workspace:
            def is_described(switch_id):
                return workspace is not None and addons.switch_digest(workspace, switch_id) is not None
            removable = sorted((switch_id for switch_id in switches if switch_id not in kept), key=is_described)
        for switch_id in removable[:surplus]:
            del switches[switch_id]

    @contextlib.contextmanager
    def _opened_workspace(self):
        """The open workspace folder, or None."""
        try:
            workspace = safe_read.open_folder(self._workspace)
        except (FileNotFoundError, safe_read.Refused):
            yield None
            return
        with opened(workspace):
            yield workspace

    def _session_file_of(self, sessions):
        """`Context.session_file` for these sessions of the state object."""
        starts = {session["start"] for session in sessions}

        def session_file(start, name, most_bytes):
            if start not in starts or not reports.FILE_NAME_PATTERN.fullmatch(name):
                raise ValueError("not a status file of a session that the panel shows")
            return self._read_status_file(start, name, most_bytes)
        return session_file

    def _read_status_file(self, start, name, most_bytes):
        try:
            with self._opened() as folder, _opened_path(folder, "sessions", start, "requests", "status") as status:
                return safe_read.read_file(status, name, most_bytes)
        except FileNotFoundError:
            return None

    def _opened(self):
        return opened(safe_read.open_folder(self._folder))

    def _read_starts(self, folder, notices):
        try:
            sessions = safe_read.open_subfolder(folder, "sessions")
        except FileNotFoundError:
            return []
        with opened(sessions):
            names, more = safe_read.list_names(sessions, MAX_START_NAMES)
            names = sorted(filter(START_PATTERN.fullmatch, names), key=_start_time)
            if more or len(names) > MAX_STARTS_READ:
                notices.append(notice("session", "", "sessions", "too-many"))
            starts = (_read_start(sessions, name, notices) for name in names[-MAX_STARTS_READ:])
            return [start for start in starts if start]

    def _card_entries(self, starts, later, now):
        """In turns, the oldest card of every session first: when cards are cut from the end, a session with many
        cards loses its own and not those of the others."""
        entries = [(rank, card["id"], self._card_entry(start, card, digest, answer, later, now))
                   for start in starts for rank, (card, digest, answer) in enumerate(start.cards)]
        return [entry for _, _, entry in sorted(entries, key=lambda item: item[:2])]

    def _card_entry(self, start, card, digest, answer, later, now):
        state, answer_object = answer
        host_command, is_recorded = self._host_command(start, card, digest)
        return {
            "start": start.name,
            "session": start.session,
            "agent": start.agent,
            "role": start.role,
            "connected": start.connected,
            "id": card["id"],
            "sha256": digest,
            "state": state if start.connected else "not-connected",
            "later": (start.name, card["id"]) in later,
            "waiting_seconds": _seconds_since(card["created"], now),
            "card": card,
            "answer": answer_object,
            "host_command": host_command,
            "host_command_recorded": is_recorded,
        }

    def _host_command(self, start, card, digest):
        """(the text that the owner copies or None, whether a run with it is recorded)."""
        if self._host_run is None or card["kind"] != cards.SCRIPT_KIND:
            return None, False
        values = {"script": card["script"], "workspace": self._workspace}
        plain = HOST_RUN_FIELD.sub(lambda field: shlex.quote(values[field.group(1)]), self._host_run)
        if self._recorder is None:
            return plain, False
        record = os.path.join(self._folder, "sessions", start.name, host_runs.FOLDER, card["id"])
        words = [*self._recorder, record, digest, "--", "bash", "-c", plain]
        if any(map(cards.FORBIDDEN_IN_TEXT.search, words)):
            # The owner must see all of a longer text that he pastes, and that it is one line.
            return plain, False
        return shlex.join(words), True

    def _new_answer(self, card, digest, content):
        answer = {"format": cards.FORMAT_VERSION, "card": card["id"], "card_sha256": digest,
                  "answered": cards.utc_time(self._now())}
        answer.update((key, content[key]) for key in ("choice", "text", "seen") if key in content)
        options = card.get("options", [])
        number = content.get("choice")
        if type(number) is int and 1 <= number <= len(options):
            answer["choice_label"] = options[number - 1]["label"]
        checked, errors = cards.validate_answer(answer, card)
        if errors:
            raise RequestRefused("bad-request")
        return checked


def encode_state(state, most_bytes=MAX_STATE_BYTES):
    """The state as JSON of at most `most_bytes`. Cards that do not fit are left out from the end, with a notice. If
    that is not enough, the recent cards and the data of the units go, and last the sessions."""
    encoded = to_json(state)
    if len(encoded) <= most_bytes:
        return encoded
    state = _with_fitting(state, "cards", most_bytes)
    if len(to_json(state)) > most_bytes:
        state = _without_extras(state)
    if len(to_json(state)) > most_bytes:
        # One character of a `session` value can take twelve bytes, so the sessions alone can be over the bound.
        state = _with_fitting(state, "sessions", most_bytes)
    return to_json(state)


def _with_fitting(state, key, most_bytes):
    """With as many entries of state[key], from the first one, as fit, and a notice that the rest is cut."""
    entries = state[key]
    cut = notice("session", "", key, "cut")
    state = {**state, key: [], "notices": _with_cut(state["notices"], cut)}
    left = most_bytes - len(to_json(state))
    kept = []
    for entry in entries:
        left -= len(to_json(entry)) + (len(", ") if kept else 0)
        if left < 0:
            break
        kept.append(entry)
    return {**state, key: kept}


def _without_extras(state):
    """Without the recent cards and the data of the units."""
    units = {unit_id: {**entry, "data": None, "problem": "cut"} for unit_id, entry in state["units"].items()}
    cut = notice("workspace", "", ".", "cut")
    return {**state, "recent": [], "units": units, "notices": _with_cut(state["notices"], cut)}


def shown_name(name):
    """A file name that a session chose, fit to be shown."""
    return "".join("\N{REPLACEMENT CHARACTER}" if _is_hidden(character) else character
                   for character in name[:MAX_SHOWN_NAME_CHARS])


class _Notices:
    """The notices of one start folder."""

    def __init__(self, start):
        self._start = start
        self._entries = []

    def add(self, file, problem, errors=()):
        self._entries.append(notice("session", self._start, file, problem, errors))

    def entries(self):
        return at_most(self._entries, MAX_NOTICES_PER_SOURCE, notice("session", self._start, "requests", "too-many"))


class _Start:
    """One start folder: `cards` holds (card, digest, (state, answer)), `recent` the entries of the state object."""

    def __init__(self, name, values, connected):
        self.name = name
        self.session = values.get("name") or name.rsplit(".", 2)[0]
        self.agent = values.get("agent", "")
        self.role = values.get("role", "")
        self.started = values.get("started", "")
        self.connected = connected
        # Whether the owner's permission for `gh` is there; None for a session without that switch.
        self.gh_auto = None
        self.cards = []
        self.recent = []
        self.notices = _Notices(name)

    @property
    def is_shown(self):
        """A permission of a lost session stays in view: its container can live on."""
        return bool(self.connected or self.cards or self.gh_auto)

    def session_entry(self):
        return {"start": self.name, "name": self.session, "agent": self.agent, "role": self.role,
                "started": self.started, "connected": self.connected, "open_cards": len(self.cards),
                "gh_auto": self.gh_auto}


def _read_start(sessions, name, panel_notices):
    """None for a folder that does not count: it has no `session` file yet."""
    try:
        folder = safe_read.open_subfolder(sessions, name)
    except (FileNotFoundError, safe_read.Refused):
        return None
    with opened(folder):
        try:
            values = _read_session_values(folder)
        except FileNotFoundError:
            return None
        except safe_read.Refused as refusal:
            panel_notices.append(notice("session", name, "session", refusal.problem))
            return None
        start = _Start(name, values, _is_connected(folder))
        if _has_gh_switch(values):
            start.gh_auto = _has_gh_permission(folder)
        with _requests_of(folder, start.notices) as requests:
            if requests is not None:
                start.cards = [(card, digest, _answer_state(folder, card, digest, start.notices))
                               for card, digest in _read_cards(requests, start.notices)]
                if start.is_shown:
                    start.recent = _read_recent(requests, start)
        return start


def _shown_starts(starts, notices):
    """The sessions of the page, connected ones first, then by start. Over the bound, the connected ones, then those
    with a permission for `gh` and then the newest starts stay."""
    listed = [start for start in starts if start.is_shown]
    if len(listed) > MAX_SESSIONS_SHOWN:
        listed = sorted(listed, key=lambda start: (start.connected, start.gh_auto is True, start.started), reverse=True)
        listed = listed[:MAX_SESSIONS_SHOWN]
        too_many = notice("session", "", "sessions", "too-many")
        if too_many not in notices:
            notices.append(too_many)
    return sorted(listed, key=lambda start: (not start.connected, start.started))


def _newest_recent(starts):
    entries = (entry for start in starts for entry in start.recent)
    return sorted(entries, key=lambda entry: entry["closed"], reverse=True)[:MAX_RECENT]


def _add_runs(folder, starts, entries, recent, notices):
    """Puts the recorded run of the command into the entries of the host-run cards and of the recent cards."""
    runs = _Runs(folder, {start.name: start.notices for start in starts})
    # First: a note does not tell the kind of its card, so here nothing could say that a record was not read.
    for entry in recent:
        run, record = runs.of(entry)
        if run:
            entry["run"] = {**run, **{key: record[key] for key in ("title", "script") if key in record}}
    for entry in entries:
        if entry["card"]["kind"] == cards.SCRIPT_KIND:
            run, record = runs.of(entry)
            entry["run"] = {**run, "same_card": record["card_sha256"] == entry["sha256"]} if record else run
    if runs.are_too_many:
        notices.append(notice("session", "", host_runs.FOLDER, "too-many"))


class _Runs:
    """The records of host runs, at most MAX_RUNS_READ of them."""

    def __init__(self, folder, notices):
        self._folder = folder
        self._notices = notices
        self._left = MAX_RUNS_READ
        self.are_too_many = False

    def of(self, entry):
        """(what the page gets about the last run of this card, its record); without a record ({state} or None, {})."""
        if self._left == 0:
            self.are_too_many = True
            return {"state": "not-read"}, {}
        self._left -= 1
        start, card_id = entry["start"], entry["id"]
        try:
            with _opened_path(self._folder, "sessions", start, host_runs.FOLDER) as runs:
                state, record = host_runs.read_run(runs, card_id)
        except FileNotFoundError:
            return None, {}
        except safe_read.Refused as refusal:
            self._notices[start].add(f"{host_runs.FOLDER}/{card_id}.json", refusal.problem)
        except host_runs.BadRecord as bad:
            self._notices[start].add(f"{host_runs.FOLDER}/{card_id}.json", bad.problem, bad.errors)
        else:
            shown = {key: record[key] for key in ("run", "started", "ended", "exit") if key in record}
            return {"state": state, **shown}, record
        return {"state": "unusable"}, {}


def _read_session_values(folder):
    raw = safe_read.read_file(folder, "session", MAX_SESSION_FILE_BYTES)
    values = {}
    for line in raw.decode("utf-8", "replace").split("\n")[:MAX_SESSION_FILE_LINES]:
        key, separator, value = line.partition("=")
        if separator:
            values.setdefault(key, value[:MAX_SESSION_VALUE_CHARS])
    return values


def _is_connected(start):
    """The launcher holds a lock on this file as long as the docker client of the session lives."""
    return is_locked(start, LOCK_FILE)


def _has_gh_switch(values):
    """Whether the hook of the gh add-on can run in this session and knows the permission file."""
    return values.get("agent") in AGENTS_WITH_CLAUDE and values.get("gh_auto") == "1"


def _has_gh_permission(start):
    """Also true for a file that the hook would not take: "off" removes it."""
    try:
        with opened(safe_read.open_subfolder(start, "answers")) as answers:
            os.stat(GH_PERMISSION_FILE, dir_fd=answers, follow_symlinks=False)
    except (FileNotFoundError, safe_read.Refused):
        return False
    return True


def _give_gh_permission(start):
    if not _has_gh_switch(_read_session_values(start)):
        raise RequestRefused("no-gh-switch")
    if not _is_connected(start):
        raise RequestRefused("session-not-connected")
    with opened(safe_read.open_subfolder(start, "answers")) as answers:
        write_replacing(answers, GH_PERMISSION_FILE, GH_PERMISSION)


def _take_gh_permission(start):
    with contextlib.suppress(FileNotFoundError), opened(safe_read.open_subfolder(start, "answers")) as answers:
        os.unlink(GH_PERMISSION_FILE, dir_fd=answers)


def _clear_start(folder, name, archive_name):
    with _opened_start(folder, name, "no-such-session") as start:
        # In doubt it counts as connected here.
        if is_locked(start, LOCK_FILE, if_unknown=True):
            raise RequestRefused("session-connected")
        try:
            # First, so that it is gone also when the cards cannot be moved.
            _take_gh_permission(start)
            _archive_cards(folder, start, archive_name)
        except (OSError, safe_read.Refused) as error:
            print(f"devenv panel: the cards of {name} are not cleared: {getattr(error, 'strerror', None) or error}",
                  file=sys.stderr, flush=True)
            raise RequestRefused("not-cleared") from None


def _archive_cards(folder, start, archive_name):
    """Moves the whole folder `cards` by one rename. The container of a lost session can still write there: a link in
    the place of the folder is moved as it is, and nothing is followed."""
    try:
        requests = safe_read.open_subfolder(start, "requests")
    except (FileNotFoundError, safe_read.Refused):
        return  # The panel shows no card of such a session.
    with opened(requests), own_subfolder(folder, "owner") as owner, \
            own_subfolder(owner, CLEARED_CARDS_FOLDER) as archive, contextlib.suppress(FileNotFoundError):
        os.rename("cards", archive_name, src_dir_fd=requests, dst_dir_fd=archive)


@contextlib.contextmanager
def _requests_of(start, notices):
    """The open `requests` folder, or None."""
    try:
        requests = safe_read.open_subfolder(start, "requests")
    except FileNotFoundError:
        requests = None
    except safe_read.Refused as refusal:
        notices.add("requests", refusal.problem)
        requests = None
    if requests is None:
        yield None
        return
    with opened(requests):
        yield requests


def _read_cards(requests, notices):
    """[(card, digest)], oldest first."""
    with _folder_with_ids(requests, "cards", MAX_CARD_NAMES, notices) as (folder, card_ids):
        if len(card_ids) > MAX_CARDS_READ:
            notices.add("cards", "too-many")
        found = (_read_card(folder, card_id, notices) for card_id in card_ids[:MAX_CARDS_READ])
        return [card for card in found if card]


def _read_card(folder, card_id, notices):
    return _read_checked(folder, "cards", card_id, cards.validate_card, "id", notices)


def _read_recent(requests, start):
    with _folder_with_ids(requests, "done", MAX_NOTE_NAMES, start.notices) as (folder, card_ids):
        found = [_read_checked(folder, "done", card_id, cards.validate_closing_note, "card", start.notices)
                 for card_id in card_ids[-MAX_NOTES_READ:]]
    notes = sorted((note for note, _ in filter(None, found)), key=lambda note: note["closed"], reverse=True)
    return [{"start": start.name, "session": start.session, "agent": start.agent, "id": note["card"],
             "reason": note["reason"], "closed": note["closed"]} for note in notes[:MAX_RECENT_PER_SESSION]]


@contextlib.contextmanager
def _folder_with_ids(requests, folder_name, most_names, notices):
    """(the open folder, the card ids that its file names give, sorted); (None, []) when it cannot be read."""
    try:
        folder = safe_read.open_subfolder(requests, folder_name)
    except FileNotFoundError:
        yield None, []
        return
    except safe_read.Refused as refusal:
        notices.add(folder_name, refusal.problem)
        yield None, []
        return
    with opened(folder):
        try:
            names, more = safe_read.list_names(folder, most_names)
        except OSError:
            notices.add(folder_name, "unreadable")
            names, more = [], False
        if more:
            notices.add(folder_name, "too-many")
        card_ids = []
        for name in names:
            card_id, extension = os.path.splitext(name)
            if name.startswith("."):
                continue
            if extension == ".json" and cards.CARD_ID_PATTERN.fullmatch(card_id):
                card_ids.append(card_id)
            else:
                notices.add(f"{folder_name}/{shown_name(name)}", "bad-name")
        yield folder, card_ids


def _read_checked(folder, folder_name, card_id, validate, id_key, notices):
    """(the checked object of <card id>.json, the digest of the file), or None with a notice."""
    file = f"{folder_name}/{card_id}.json"
    try:
        raw = safe_read.read_file(folder, f"{card_id}.json", cards.MAX_FILE_BYTES)
    except FileNotFoundError:
        return None
    except safe_read.Refused as refusal:
        notices.add(file, refusal.problem)
        return None
    data, errors = cards.parse_json_object(raw)
    if errors:
        notices.add(file, "bad-json")
        return None
    value, errors = validate(data)
    if not errors and value[id_key] != card_id:
        errors = [f"{id_key}: must be the name of the file"]
    if errors:
        notices.add(file, "invalid", errors)
        return None
    return value, cards.card_digest(raw)


def _answer_state(start, card, digest, notices):
    """(`open`, `sent` or `changed`, the object of the answer file or None)."""
    try:
        with opened(safe_read.open_subfolder(start, "answers")) as answers:
            raw = _read_answer(answers, card["id"])
    except FileNotFoundError:
        return "open", None
    except safe_read.Refused as refusal:
        # An answer is there, so another one cannot be written.
        notices.add(f"answers/{card['id']}.json", refusal.problem)
        return "changed", None
    data, errors = cards.parse_json_object(raw)
    if errors:
        return "changed", None
    answer, errors = cards.validate_answer(data, card)
    if errors:
        return "changed", None
    return ("sent" if answer["card_sha256"] == digest else "changed"), answer


def _read_answer(answers, card_id):
    """The bytes of the answer file. A `_write_once` that stopped half way leaves it with a second name, which is
    removed here: `read_file` refuses a file with two."""
    name = f"{card_id}.json"
    try:
        return safe_read.read_file(answers, name, cards.MAX_FILE_BYTES)
    except safe_read.Refused as refusal:
        if refusal.problem != "more-than-one-link":
            raise
    _remove_temporary_names(answers, name)
    return safe_read.read_file(answers, name, cards.MAX_FILE_BYTES)


def _repair_answer(answers, card_id):
    with contextlib.suppress(FileNotFoundError, safe_read.Refused):
        _read_answer(answers, card_id)


def _remove_temporary_names(folder, name):
    """Removes the names of `temporary_file` that are the same file as `name`."""
    with contextlib.suppress(OSError):
        kept = os.stat(name, dir_fd=folder, follow_symlinks=False)
        names, _ = safe_read.list_names(folder, MAX_ANSWER_NAMES)
        for other in names:
            if _is_temporary_name_of(other, name):
                status = os.stat(other, dir_fd=folder, follow_symlinks=False)
                if (status.st_dev, status.st_ino) == (kept.st_dev, kept.st_ino):
                    os.unlink(other, dir_fd=folder)


def _is_temporary_name_of(other, name):
    start = f".{name}."
    return other.startswith(start) and TEMPORARY_ENDING.fullmatch(other[len(start):]) is not None


def _checked_request(request, needed, optional=()):
    """The request, when it has these keys and a start folder and a card id of the right form."""
    keys = set(request)
    if not set(needed) <= keys <= {*needed, *optional}:
        raise RequestRefused("bad-request")
    for key, pattern in (("start", START_PATTERN), ("card", cards.CARD_ID_PATTERN)):
        if not _fits(request[key], pattern):
            raise RequestRefused("bad-request")
    return request


@contextlib.contextmanager
def _opened_start(folder, name, code="no-such-card"):
    """A start folder that the panel lists: it is in `sessions` and has a `session` file. `code` is the error code
    when there is none."""
    try:
        with opened(safe_read.open_subfolder(folder, "sessions")) as sessions:
            start = safe_read.open_subfolder(sessions, name)
    except (FileNotFoundError, safe_read.Refused):
        raise RequestRefused(code) from None
    with opened(start):
        try:
            _read_session_values(start)
        except (FileNotFoundError, safe_read.Refused):
            raise RequestRefused(code) from None
        yield start


def _find_card(start, card_id):
    """(card, digest) of the file as it is now."""
    notices = _Notices("")
    with _requests_of(start, notices) as requests:
        if requests is not None:
            try:
                with opened(safe_read.open_subfolder(requests, "cards")) as folder:
                    found = _read_card(folder, card_id, notices)
            except (FileNotFoundError, safe_read.Refused):
                found = None
            if found:
                return found
    raise RequestRefused("no-such-card")


def _has_card(folder, start_name, card_id):
    try:
        with _opened_start(folder, start_name) as start:
            _find_card(start, card_id)
    except RequestRefused:
        return False
    return True


def _read_switches(folder):
    """(the switches, the digests of their descriptions). For the panel's own switch a missing file or key means "on",
    and a file that cannot be used means "off", as it does for owner-ask."""
    data, is_there = _read_own_object(folder, "settings", "addons.json")
    switches, described = _stored_switches(data)
    return {SWITCH: _is_inbox_on(data, is_there), **switches}, described


def _is_inbox_on(data, is_there):
    if not is_there:
        return True
    switches = data.get("switches", {}) if data is not None else None
    return isinstance(switches, dict) and switches.get(SWITCH, True) is True


def _stored_switches(data):
    """({id: bool}, {id: digest}): what keeps the rules in the object of settings/addons.json, or in None."""
    switches, described = ((data or {}).get(key) for key in ("switches", "described"))
    kept = {switch_id: on for switch_id, on in _items(switches)
            if reports.ADDON_ID_PATTERN.fullmatch(switch_id) and type(on) is bool}
    return kept, {switch_id: digest for switch_id, digest in _items(described)
                  if switch_id in kept and switch_id != SWITCH and _fits(digest, cards.DIGEST_PATTERN)}


def _switches_file(switches, described):
    content = {"format": 1, "switches": switches}
    kept = {switch_id: digest for switch_id, digest in described.items() if switch_id in switches and digest}
    return {**content, "described": kept} if kept else content


def _items(value):
    return value.items() if isinstance(value, dict) else ()


def _read_later(folder):
    """[(start folder, card id)], in the order of the clicks."""
    data, _ = _read_own_object(folder, "owner", "later.json")
    entries = data.get("later") if data else None
    if not isinstance(entries, list):
        return []
    return [(entry["start"], entry["card"]) for entry in entries if isinstance(entry, dict)
            and _fits(entry.get("start"), START_PATTERN) and _fits(entry.get("card"), cards.CARD_ID_PATTERN)]


def _write_later(folder, entries):
    later = [{"start": start, "card": card_id} for start, card_id in entries]
    with own_subfolder(folder, "owner") as owner:
        write_replacing(owner, "later.json", {"format": 1, "later": later})


def _read_own_object(folder, subfolder, name):
    """(the object or None, whether the file is there) for a file that only the panel writes."""
    try:
        with opened(safe_read.open_subfolder(folder, subfolder)) as own:
            raw = safe_read.read_file(own, name, cards.MAX_FILE_BYTES)
    except FileNotFoundError:
        return None, False
    except safe_read.Refused:
        return None, True
    data, _ = cards.parse_json_object(raw)
    return data, True


@contextlib.contextmanager
def _opened_path(folder, *names):
    """The open folder below `folder` that is reached through these names, one by one."""
    with contextlib.ExitStack() as folders:
        for name in names:
            folder = folders.enter_context(opened(safe_read.open_subfolder(folder, name)))
        yield folder


def _write_once(folder, name, value):
    """A link, not a rename: it fails when the name is taken, also by a file that came a moment ago."""
    with temporary_file(folder, name, value) as temporary:
        try:
            os.link(temporary, name, src_dir_fd=folder, dst_dir_fd=folder)
        except FileExistsError:
            raise RequestRefused("already-answered") from None


def _at_most_notices(notices):
    return at_most(notices, MAX_NOTICES, notice("session", "", "notices", "too-many"))


def _with_cut(notices, cut):
    return at_most([*notices, cut], MAX_NOTICES, cut)


def _start_time(name):
    return name.rsplit(".", 2)[1]


def _seconds_since(created, now):
    moment = datetime.datetime.strptime(created, cards.TIME_FORMAT).replace(tzinfo=datetime.timezone.utc)
    return max(0, int((now - moment).total_seconds()))


def _fits(value, pattern):
    return isinstance(value, str) and pattern.fullmatch(value) is not None


def _is_hidden(character):
    """Not the unassigned code points: an older Python does not know the newest characters."""
    return unicodedata.category(character) in HIDDEN_CATEGORIES
