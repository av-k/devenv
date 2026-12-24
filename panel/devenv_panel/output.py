"""What the panel says: its JSON, the notices of the state object and the lines about failures."""

import json
import os

# One session, or the workspace, must not push out the notices of the others.
MAX_NOTICES_PER_SOURCE = 10
MAX_NOTICE_ERRORS = 10


def to_json(value):
    """In ASCII: a name on the disk can hold bytes that are not UTF-8, and Python keeps them as half surrogates,
    which only the escapes of JSON can carry."""
    return json.dumps(value, allow_nan=False).encode("ascii")


def where_it_failed(error):
    """The type and the place of an error. Not its message: that can hold text of a session."""
    place = error.__traceback__
    while place.tb_next:
        place = place.tb_next
    return f"{type(error).__name__} in {os.path.basename(place.tb_frame.f_code.co_filename)}:{place.tb_lineno}"


def notice(source, start, file, problem, errors=()):
    shown = list(errors[:MAX_NOTICE_ERRORS])
    if len(errors) > MAX_NOTICE_ERRORS:
        shown.append(f"and {len(errors) - MAX_NOTICE_ERRORS} more")
    return {"source": source, "start": start, "file": file, "problem": problem, "errors": shown}


def is_notice(value):
    """Whether `value` has the shape that `notice` gives."""
    return (isinstance(value, dict) and value.keys() == {"source", "start", "file", "problem", "errors"}
            and all(isinstance(value[key], str) for key in ("source", "start", "file", "problem"))
            and isinstance(value["errors"], list) and all(isinstance(error, str) for error in value["errors"]))


def at_most(notices, most, marker):
    """The first ones, with `marker` in the place of the rest."""
    return notices if len(notices) <= most else [*notices[:most - 1], marker]
