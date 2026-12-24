"""Reads the descriptions of the workspace's add-ons for the Add-ons tab of the owner panel.

`.agents/addons/<id>.conf`, lines of `key=value`. A session can write these files, so they are read only through
`safe_read`, they are never run or sourced, and they define no switch and no command: only the panel's own
add-ons have a switch. A refused file gives a notice that names the key and the rule, never a value.
"""

import json
import os
import re
import unicodedata

from . import cards, safe_read

PANEL_ADDON_ID = "inbox"
AGENTS = ("claude", "codex", "agy")
SHOWN_FOLDER = ".agents/addons"
SUFFIX = ".conf"
ID_PATTERN = re.compile(r"[a-z0-9][a-z0-9-]*")
# A key that a warning or an error may name as it is.
SHOWN_KEY_PATTERN = re.compile(r"[A-Za-z0-9._-]{1,40}")
ORDER_PATTERN = re.compile(r"[0-9]{1,4}")
TEXT_KEYS = ("title", "what", "configured")
LANGUAGE_SUFFIXES = {"en": "", "ru": ".ru"}
KNOWN_KEYS = frozenset(["agents", "order", *(key + suffix for key in TEXT_KEYS
                                             for suffix in LANGUAGE_SUFFIXES.values())])
DEFAULT_ORDER = 1000
MOST_ID_CHARS = 40
MOST_NAMES = 200
MOST_FILES = 50
MOST_FILE_BYTES = 8 * 1024
MOST_VALUE_CHARS = 400
# The JSON of all entries of the workspace: the page gets them every two seconds.
MOST_ADDONS_BYTES = 256 * 1024
MOST_SHOWN_NAME_CHARS = 120
# Errors of one file, and warnings of one file: a file of 8 KiB can give a thousand.
MOST_MESSAGES = 10
# Every name in the folder can give a notice, and the page shows each one.
MOST_NOTICES = 50


def read_addons(workspace_folder_fd, switches):
    """Returns (the data of the unit `addons`, the notices). `switches` is {"inbox": bool}."""
    described, notices = _read_descriptions(workspace_folder_fd)
    described.sort(key=lambda entry: (entry["order"], entry["id"]))
    return [_panel_entry(switches), *described], notices


def read_unit(context):
    """The reader of the unit `addons`."""
    return read_addons(context.workspace, context.switches)


def _panel_entry(switches):
    """The page has the texts of the panel's own add-on."""
    return {"id": PANEL_ADDON_ID, "source": "panel", "title": {}, "what": {}, "agents": list(AGENTS),
            "configured": {}, "order": 0, "switch": {"id": PANEL_ADDON_ID, "on": switches[PANEL_ADDON_ID]},
            "warnings": []}


def _read_descriptions(workspace_folder):
    try:
        folder = _open_addons_folder(workspace_folder)
    except FileNotFoundError:
        return [], []
    except safe_read.Refused as refused:
        return [], [_notice(SHOWN_FOLDER, refused.problem)]
    try:
        return _read_folder(folder)
    finally:
        os.close(folder)


def _open_addons_folder(workspace_folder):
    agents = safe_read.open_subfolder(workspace_folder, ".agents")
    try:
        return safe_read.open_subfolder(agents, "addons")
    finally:
        os.close(agents)


def _read_folder(folder):
    try:
        names, has_too_many = safe_read.list_names(folder, MOST_NAMES)
    except OSError:
        return [], [_notice(SHOWN_FOLDER, "unreadable")]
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
            entry, notice = _read_description(folder, name, addon_id)
            entries += [entry] if entry else []
            notices += [notice] if notice else []
    entries, is_over_size = _within_size_bound(entries)
    if has_too_many or is_over_size or len(notices) > MOST_NOTICES:
        notices = [*notices[:MOST_NOTICES], _notice(SHOWN_FOLDER, "too-many")]
    return entries, notices


def _within_size_bound(entries):
    """(the entries that fit into the byte bound, whether one is left out)."""
    room = MOST_ADDONS_BYTES
    fitting = []
    for entry in entries:
        size = len(json.dumps(entry))
        if size <= room:
            room -= size
            fitting.append(entry)
    return fitting, len(fitting) < len(entries)


def _addon_id(name):
    """The id in a file name, or None for a name that is no `<id>.conf`."""
    addon_id = name[:-len(SUFFIX)]
    if name.endswith(SUFFIX) and len(addon_id) <= MOST_ID_CHARS and ID_PATTERN.fullmatch(addon_id):
        return addon_id
    return None


def _read_description(folder, name, addon_id):
    """Returns (entry, None) or (None, notice); (None, None) for a file that is gone."""
    try:
        file_bytes = safe_read.read_file(folder, name, MOST_FILE_BYTES)
    except FileNotFoundError:
        return None, None
    except safe_read.Refused as refused:
        return None, _file_notice(name, refused.problem)
    values, warnings, errors = _parse(file_bytes)
    if errors:
        return None, _file_notice(name, "invalid", errors[:MOST_MESSAGES])
    return _entry(addon_id, values, warnings[:MOST_MESSAGES]), None


def _parse(file_bytes):
    """Returns ({key: value}, warnings, errors). With an error, the file is not used."""
    try:
        text = file_bytes.decode("utf-8-sig")
    except UnicodeDecodeError:
        return {}, [], ["the file: not UTF-8"]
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
    return values, warnings, errors


def _broken_rule(key, value):
    if len(value) > MOST_VALUE_CHARS:
        return f"longer than {MOST_VALUE_CHARS} characters"
    if any(_is_forbidden(character) for character in value):
        return "holds a control character or a direction mark"
    if key == "agents" and not set(_agent_words(value)) <= set(AGENTS):
        return f"only these words: {', '.join(AGENTS)}"
    if key == "order" and not ORDER_PATTERN.fullmatch(value):
        return "must be a whole number from 0 to 9999"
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
            "order": int(values.get("order", DEFAULT_ORDER)), "switch": None, "warnings": warnings}


def _file_notice(name, problem, errors=()):
    shown = "".join("?" if _is_forbidden(character) else character for character in name[:MOST_SHOWN_NAME_CHARS])
    return _notice(f"{SHOWN_FOLDER}/{shown}", problem, errors)


def _notice(shown_file, problem, errors=()):
    return {"source": "workspace", "start": "", "file": shown_file, "problem": problem, "errors": list(errors)}


def _is_forbidden(character):
    return character in cards.DIRECTION_MARKS or unicodedata.category(character) in cards.FORBIDDEN_CATEGORIES
