"""The status file of an add-on: what a session reports about one tool, `requests/status/<id>.json`.

Pure functions, no file access, like `cards.py`: the panel on the host and `panel-addon` in the image both load this
file. The panel checks every status file again, because a session can write one without the helper.
"""

import json
import re

from devenv_panel import cards

FORMAT_VERSION = 1
MAX_FILE_BYTES = 4 * 1024
MAX_SUMMARY_CHARS = 200
STATES = ("ok", "warn", "fail", "running")
KEYS = ("format", "state", "summary", "reported")
REQUIRED_KEYS = ("format", "state", "reported")

# The id of an add-on: of its description file, its switch and its status files.
ADDON_ID_PATTERN = re.compile(r"[a-z0-9][a-z0-9-]{0,39}")
FILE_NAME_PATTERN = re.compile(rf"{ADDON_ID_PATTERN.pattern}\.json")

# What a panel says in settings/capabilities.json under "addons". An older panel does not say it.
SWITCH_CAPABILITY = "switch"
STATUS_CAPABILITY = "status"


def file_name(addon_id):
    return f"{addon_id}.json"


def validate(data):
    """Returns ({"state", "summary", "reported"}, []), or (None, errors). `summary` is "" when there is none.

    Unknown keys are ignored, so that a newer helper works with an older panel.
    """
    if not isinstance(data, dict):
        return None, ["the report: must be one JSON object"]
    fields = cards.Fields({"summary": "", **{key: data[key] for key in KEYS if key in data}}, KEYS, REQUIRED_KEYS)
    fields.format_version()
    fields.check("state", lambda value: value in STATES, f"must be one of: {', '.join(STATES)}")
    fields.check("reported", cards.is_time, "must be a UTC time like 2026-12-24T12:29:00Z")
    fields.text("summary", MAX_SUMMARY_CHARS, fewest=0)
    report, errors = fields.result()
    return (None, errors) if errors else ({key: report[key] for key in KEYS if key != "format"}, [])


def new_file(state, summary, moment):
    """Returns (the bytes of a status file, []), or (None, errors). `moment` is an aware datetime."""
    report, errors = validate({"format": FORMAT_VERSION, "state": state, "summary": summary,
                               "reported": cards.utc_time(moment)})
    if errors:
        return None, errors
    return (json.dumps({"format": FORMAT_VERSION, **report}, ensure_ascii=False) + "\n").encode("utf-8"), []
