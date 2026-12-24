"""Reads the descriptions of the workspace's add-ons for the Add-ons tab of the owner panel.

`.agents/addons/<id>.conf`, lines of `key=value`. A session can write these files, so they are read only through
`safe_read` and never run or sourced. A description can ask for a switch and for the reports of the sessions; it names
no value, no default and no command. A refused file gives a notice that names the key and the rule, never a value.
"""

import os
import re
import unicodedata

from . import cards, reports, safe_read
from .output import notice, to_json

PANEL_ADDON_ID = "inbox"
AGENTS = ("claude", "codex", "agy")
SHOWN_FOLDER = ".agents/addons"
SUFFIX = ".conf"
# A key that a warning or an error may name as it is.
SHOWN_KEY_PATTERN = re.compile(r"[A-Za-z0-9._-]{1,40}")
ORDER_PATTERN = re.compile(r"[0-9]{1,4}")
TEXT_KEYS = ("title", "what", "configured")
LANGUAGE_SUFFIXES = {"en": "", "ru": ".ru"}
# The keys that take one word alone.
ONLY_WORDS = {"switch": "yes", "status": "session"}
FORMAT = "1"
KNOWN_KEYS = frozenset(["agents", "order", "format", *ONLY_WORDS,
                        *(key + suffix for key in TEXT_KEYS for suffix in LANGUAGE_SUFFIXES.values())])
DEFAULT_ORDER = 1000
STORED_ORDER = 9999
MOST_NAMES = 200
MOST_FILES = 50
MOST_FILE_BYTES = 8 * 1024
MOST_VALUE_CHARS = 400
# The JSON of all entries of the workspace, and of all reports in them: the page gets them every two seconds.
MOST_ADDONS_BYTES = 256 * 1024
MOST_REPORTS_BYTES = 96 * 1024
# The names in `not_reported` of all entries. With the two bounds above it stays below `most_bytes` of the unit.
MOST_NOT_REPORTED_BYTES = 24 * 1024
MOST_STATUS_FILES = 300
# Also of files that are not there: every session is asked about every add-on.
MOST_STATUS_LOOKUPS = 1000
MOST_SHOWN_NAME_CHARS = 120
# Errors of one file, and warnings of one file: a file of 8 KiB can give a thousand.
MOST_MESSAGES = 10
# Every name in the folder, and every status file, can give a notice, and the page shows each one.
MOST_NOTICES = 50


def read_unit(context):
    """The reader of the unit `addons`: (the entries, the panel's own first; the notices)."""
    entries, notices, has_too_many = _read_descriptions(context)
    entries, stored, is_over_size = _within_size_bound(entries, context.switches)
    entries.sort(key=lambda entry: (entry["order"], entry["id"]))
    status_notices = _read_reports(entries, context)
    notices = _at_most_notices(notices, has_too_many or is_over_size)
    room = max(0, MOST_NOTICES - len(notices))
    is_cut = len(status_notices) > room or any(entry["reports_left_out"] for entry in entries)
    too_many_reports = [notice("session", "", "status", "too-many")] if is_cut else []
    return ([_panel_entry(context.switches), *entries, *stored],
            [*notices, *status_notices[:room], *too_many_reports])


def switch_digest(workspace_folder, addon_id):
    """The digest of the description of `addon_id` when it is valid now and asks for a switch, or None."""
    if addon_id == PANEL_ADDON_ID or not reports.ADDON_ID_PATTERN.fullmatch(addon_id):
        return None
    try:
        folder = _open_addons_folder(workspace_folder)
        try:
            file_bytes = safe_read.read_file(folder, addon_id + SUFFIX, MOST_FILE_BYTES)
        finally:
            os.close(folder)
    except (FileNotFoundError, safe_read.Refused):
        return None
    values, _, problem, _ = _parse(file_bytes)
    return cards.card_digest(file_bytes) if problem is None and "switch" in values else None


def _panel_entry(switches):
    """The page has the texts of the panel's own add-on."""
    return {"id": PANEL_ADDON_ID, "source": "panel", "title": {}, "what": {}, "agents": list(AGENTS),
            "configured": {}, "order": 0, "switch": _switch(PANEL_ADDON_ID, switches[PANEL_ADDON_ID]),
            "status": None, "not_reported": None, "reports_left_out": False, "warnings": []}


def _stored_entry(addon_id, on):
    """For a stored value without a description: a tool still reads it, so the owner must see it."""
    return {"id": addon_id, "source": "stored", "title": {}, "what": {}, "agents": [], "configured": {},
            "order": STORED_ORDER, "switch": _switch(addon_id, on, changed=True), "status": None,
            "not_reported": None, "reports_left_out": False, "warnings": []}


def _switch(addon_id, on, changed=False, digest=None):
    """`digest` is of the description that the page shows: a click for on or off sends it back."""
    return {"id": addon_id, "on": on, "changed": changed, "digest": digest}


def _read_reports(entries, context):
    """Fills `status`, `reports_left_out` and `not_reported` of the entries that ask for a status. Returns the
    notices."""
    notices, files_read, room = [], 0, MOST_REPORTS_BYTES
    silent = {}  # add-on id -> the starts of the sessions that `not_reported` names
    wanted = [(entry, session) for entry in entries if entry["status"] is not None
              for session in context.sessions]
    for lookups, (entry, session) in enumerate(wanted):
        if files_read == MOST_STATUS_FILES or lookups == MOST_STATUS_LOOKUPS:
            for unread_entry, _ in wanted[lookups:]:
                unread_entry["reports_left_out"] = True
            break
        report, refusal = _read_report(context, session["start"], entry["id"])
        if refusal:
            notices.append(refusal)
        if not report and _is_expected_to_report(entry, session):
            silent.setdefault(entry["id"], []).append(session["start"])
        size = len(to_json(report)) if report else 0
        if size > room:
            entry["reports_left_out"] = True
        elif report:
            room -= size
            entry["status"].append(report)
        files_read += 1 if report or refusal else 0
    _name_silent_sessions(entries, silent)
    return notices


def _is_expected_to_report(entry, session):
    """Connected, and not of a CLI that the tool leaves out. A tool that names no CLI is for all of them, and a shell
    session has none of the panel's agent words."""
    is_left_out = bool(entry["agents"]) and session["agent"] in AGENTS and session["agent"] not in entry["agents"]
    return session["connected"] and not is_left_out


def _name_silent_sessions(entries, silent):
    """Fills `not_reported`. It stays None where the panel cannot name them all: reports are left out, or the names do
    not fit into their byte bound."""
    room = MOST_NOT_REPORTED_BYTES
    for entry in entries:
        if entry["status"] is None or entry["reports_left_out"]:
            continue
        starts = silent.get(entry["id"], [])
        size = len(to_json(starts))
        if size <= room:
            room -= size
            entry["not_reported"] = starts


def _read_report(context, start, addon_id):
    """Returns (report, None) or (None, notice); (None, None) when the session has none."""
    name = reports.file_name(addon_id)

    def refused(problem, errors=()):
        return None, notice("session", start, f"status/{name}", problem, errors)

    try:
        file_bytes = context.session_file(start, name, reports.MAX_FILE_BYTES)
    except safe_read.Refused as refusal:
        return refused(refusal.problem)
    if file_bytes is None:
        return None, None
    data, errors = cards.parse_json_object(file_bytes)
    if errors:
        return refused("bad-json")
    report, errors = reports.validate(data)
    return refused("invalid", errors) if errors else ({"start": start, **report}, None)


def _at_most_notices(notices, has_too_many=False):
    """At most MOST_NOTICES, and one that says so when something is left out, here or by the caller."""
    if not has_too_many and len(notices) <= MOST_NOTICES:
        return notices
    return [*notices[:MOST_NOTICES], _notice(SHOWN_FOLDER, "too-many")]


def _read_descriptions(context):
    """(the entries, the notices, whether a file was left out)."""
    try:
        folder = _open_addons_folder(context.workspace)
    except FileNotFoundError:
        return [], [], False
    except safe_read.Refused as refused:
        return [], [_notice(SHOWN_FOLDER, refused.problem)], False
    try:
        return _read_folder(folder, context)
    finally:
        os.close(folder)


def _open_addons_folder(workspace_folder):
    agents = safe_read.open_subfolder(workspace_folder, ".agents")
    try:
        return safe_read.open_subfolder(agents, "addons")
    finally:
        os.close(agents)


def _read_folder(folder, context):
    try:
        names, has_too_many = safe_read.list_names(folder, MOST_NAMES)
    except OSError:
        return [], [_notice(SHOWN_FOLDER, "unreadable")], False
    entries, notices, files_read = [], [], 0
    for name in names:
        if name.startswith("."):
            continue
        addon_id = _addon_id(name)
        if addon_id is None:
            notices.append(_file_notice(name, "bad-name"))
        elif addon_id == PANEL_ADDON_ID:
            notices.append(_file_notice(name, "reserved-id"))
        elif files_read == MOST_FILES:
            has_too_many = True
        else:
            files_read += 1
            entry, refusal = _read_description(folder, name, addon_id, context)
            entries += [entry] if entry else []
            notices += [refusal] if refusal else []
    return entries, notices, has_too_many


def _within_size_bound(entries, switches):
    """(the described entries that fit into the byte bound, entries for the stored values without one of them,
    whether something is left out).

    The stored values have their room first: a session writes the descriptions and must not hide a value with them.
    """
    stored = [_stored_entry(addon_id, switches[addon_id]) for addon_id in sorted(switches)
              if addon_id != PANEL_ADDON_ID]
    fitting_stored, room = _fitting(stored, MOST_ADDONS_BYTES)
    described, _ = _fitting(entries, room)
    shown = {entry["id"] for entry in described}
    is_over_size = len(described) < len(entries) or len(fitting_stored) < len(stored)
    return described, [entry for entry in fitting_stored if entry["id"] not in shown], is_over_size


def _fitting(entries, room):
    """(the entries that fit into `room` bytes, the bytes that are left)."""
    fitting = []
    for entry in entries:
        size = len(to_json(entry))
        if size <= room:
            room -= size
            fitting.append(entry)
    return fitting, room


def _addon_id(name):
    """The id in a file name, or None for a name that is no `<id>.conf`."""
    addon_id = name[:-len(SUFFIX)]
    if name.endswith(SUFFIX) and reports.ADDON_ID_PATTERN.fullmatch(addon_id):
        return addon_id
    return None


def _read_description(folder, name, addon_id, context):
    """Returns (entry, None) or (None, notice); (None, None) for a file that is gone."""
    try:
        file_bytes = safe_read.read_file(folder, name, MOST_FILE_BYTES)
    except FileNotFoundError:
        return None, None
    except safe_read.Refused as refused:
        return None, _file_notice(name, refused.problem)
    values, warnings, problem, errors = _parse(file_bytes)
    if problem:
        return None, _file_notice(name, problem, errors[:MOST_MESSAGES])
    entry = _entry(addon_id, values, warnings[:MOST_MESSAGES])
    on = context.switches.get(addon_id)
    # A stored value is shown also when the description asks for no switch any more: a tool still reads it.
    if "switch" in values or on is not None:
        digest = cards.card_digest(file_bytes) if "switch" in values else None
        is_of_the_click = digest is not None and context.described.get(addon_id) == digest
        entry["switch"] = _switch(addon_id, on, on is not None and not is_of_the_click, digest)
    return entry, None


def _parse(file_bytes):
    """Returns ({key: value}, warnings, problem, errors). With a problem, the file is not used."""
    try:
        text = file_bytes.decode("utf-8-sig")
    except UnicodeDecodeError:
        return {}, [], "invalid", ["the file: not UTF-8"]
    values, warnings, errors = {}, [], []
    for number, line in enumerate(text.split("\n"), start=1):
        # Only spaces and tabs: a plain strip() would hide a control character at an end.
        line = line.removesuffix("\r").strip(" \t")
        if not line or line.startswith("#"):
            continue
        key, separator, value = line.partition("=")
        if not separator:
            errors.append(f"line {number}: no \"=\"")
            continue
        key, value = key.strip(" \t"), value.strip(" \t")
        shown_key = key if SHOWN_KEY_PATTERN.fullmatch(key) else "(a key with an unusual name)"
        broken_rule = "the key stands twice" if key in values else _broken_rule(key, value)
        if broken_rule:
            errors.append(f"{shown_key}: {broken_rule}")
        elif key not in KNOWN_KEYS:
            warnings.append(f"unknown key: {shown_key}")
        values[key] = value
    # First: the rules of a later format may be others.
    if values.get("format", FORMAT) != FORMAT:
        return {}, [], "newer-format", []
    return values, warnings, "invalid" if errors else None, errors


def _broken_rule(key, value):
    if len(value) > MOST_VALUE_CHARS:
        return f"longer than {MOST_VALUE_CHARS} characters"
    if any(_is_forbidden(character) for character in value):
        return "holds a control character or a direction mark"
    if key == "agents" and not set(_agent_words(value)) <= set(AGENTS):
        return f"only these words: {', '.join(AGENTS)}"
    if key == "order" and not ORDER_PATTERN.fullmatch(value):
        return "must be a whole number from 0 to 9999"
    if key in ONLY_WORDS and value != ONLY_WORDS[key]:
        return f"only this word: {ONLY_WORDS[key]}"
    return None


def _agent_words(value):
    """The words of a comma list, each once."""
    return list(dict.fromkeys(word.strip() for word in value.split(",") if word.strip()))


def _entry(addon_id, values, warnings):
    def by_language(key):
        return {language: values[key + suffix] for language, suffix in LANGUAGE_SUFFIXES.items()
                if key + suffix in values}

    return {"id": addon_id, "source": "workspace", "title": by_language("title"), "what": by_language("what"),
            "agents": _agent_words(values.get("agents", "")), "configured": by_language("configured"),
            "order": int(values.get("order", DEFAULT_ORDER)), "switch": None,
            "status": [] if "status" in values else None, "not_reported": None, "reports_left_out": False,
            "warnings": warnings}


def _file_notice(name, problem, errors=()):
    shown = "".join("?" if _is_forbidden(character) else character for character in name[:MOST_SHOWN_NAME_CHARS])
    return _notice(f"{SHOWN_FOLDER}/{shown}", problem, errors)


def _notice(shown_file, problem, errors=()):
    return notice("workspace", "", shown_file, problem, errors)


def _is_forbidden(character):
    return character in cards.DIRECTION_MARKS or unicodedata.category(character) in cards.FORBIDDEN_CATEGORIES
