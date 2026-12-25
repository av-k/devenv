"""The record of a host run: that the owner started the command of a card, when, and with which exit code it ended.

`devenv-host-run` writes it to <start folder>/runs/<card id>.json, and the panel reads it. No session sees that folder.
There is one record for each card, that of the last recorded run, with two empty files beside it that are locked:

- <card id>.lock by the recorder, against a second run of the same card at the same time;
- <card id>.alive by the recorder as long as it waits for a command whose start it recorded. Only this one is tested
  by the panel, which holds it for a moment then.
"""

import re

from devenv_panel import cards, own_files, safe_read

FORMAT_VERSION = 1
FOLDER = "runs"
# The longest valid record is about 1.2 KiB.
MAX_RECORD_BYTES = 4 * 1024
MAX_RUN_NUMBER = 1000000
MAX_EXIT_CODE = 255
RUN_ID_BYTES = 8
RUN_ID_PATTERN = re.compile(rf"[0-9a-f]{{{2 * RUN_ID_BYTES}}}")

REQUIRED_KEYS = ("format", "card", "card_sha256", "run", "run_id", "started")
# The end of the command, and what the card said. Each pair is there as a whole or not at all.
PAIRS = (("ended", "exit"), ("title", "script"))
KEYS = (*REQUIRED_KEYS, *(key for pair in PAIRS for key in pair))

# A record can be replaced during a look at its lock. More often than this nobody starts a command in a moment.
MOST_LOOKS = 3


class BadRecord(Exception):
    """A record that says nothing that can be used. `problem` and `errors` are those of a notice."""

    def __init__(self, problem, errors=()):
        super().__init__(problem)
        self.problem = problem
        self.errors = errors


def record_name(card_id):
    return f"{card_id}.json"


def lock_name(card_id):
    return f"{card_id}.lock"


def alive_name(card_id):
    return f"{card_id}.alive"


def validate_record(data):
    """Returns (record, []), or (None, errors). The caller compares `card` with the name of the file."""
    fields = cards.Fields(data, KEYS, REQUIRED_KEYS)
    fields.check("format", lambda value: _is_whole(value, FORMAT_VERSION, FORMAT_VERSION),
                 f"must be the number {FORMAT_VERSION}")
    for key, pattern in (("card", cards.CARD_ID_PATTERN), ("card_sha256", cards.DIGEST_PATTERN),
                         ("run_id", RUN_ID_PATTERN)):
        fields.check(key, lambda value, pattern=pattern: _fits(value, pattern), "has not the right form")
    fields.check("run", lambda value: _is_whole(value, 1, MAX_RUN_NUMBER),
                 f"must be a whole number from 1 to {MAX_RUN_NUMBER}")
    for key in ("started", "ended"):
        fields.check(key, cards.is_time, "must be a UTC time like 2026-12-24T12:09:40Z")
    fields.check("exit", lambda value: _is_whole(value, 0, MAX_EXIT_CODE),
                 f"must be a whole number from 0 to {MAX_EXIT_CODE}")
    fields.text("title", cards.MAX_TITLE_CHARS)
    fields.check("script", lambda value: _fits(value, cards.SCRIPT_PATTERN) and len(value) <= cards.MAX_SCRIPT_CHARS,
                 "must be the path of a script as a card has it")
    for first, second in PAIRS:
        if (first in data) != (second in data):
            fields.fail(first, f"only together with {second}")
    return fields.result()


def read_record(runs, card_id):
    """The checked record of this card in the open folder `runs`. Raises FileNotFoundError without one,
    safe_read.Refused or BadRecord."""
    data, errors = cards.parse_json_object(_read_bytes(runs, record_name(card_id)))
    if errors:
        raise BadRecord("bad-json")
    record, errors = validate_record(data)
    if not errors and record["card"] != card_id:
        errors = ["card: must be the name of the file"]
    if errors:
        raise BadRecord("invalid", errors)
    return record


def read_run(runs, card_id):
    """(`started`, `no-end` or `ended`, the record); raises as `read_record` does.

    `started`: the recorder still waits for the command. `no-end`: the recorder is gone and wrote no end.
    """
    record = read_record(runs, card_id)
    for _ in range(MOST_LOOKS - 1):
        state = _state_of(runs, card_id, record)
        if state == "ended":
            return state, record
        # The command can end, or another run can start, between the look at the record and the look at the lock.
        again = read_record(runs, card_id)
        if again == record:
            return state, record
        record = again
    return _state_of(runs, card_id, record), record


def _state_of(runs, card_id, record):
    if "ended" in record:
        return "ended"
    return "started" if own_files.is_locked(runs, alive_name(card_id)) else "no-end"


def _read_bytes(runs, name):
    try:
        return safe_read.read_file(runs, name, MAX_RECORD_BYTES)
    except FileNotFoundError:
        # Also when a new record took the place of the file during the read. Then the second read finds that one.
        return safe_read.read_file(runs, name, MAX_RECORD_BYTES)


def _is_whole(value, fewest, most):
    """`true` is not a number here."""
    return type(value) is int and fewest <= value <= most


def _fits(value, pattern):
    return isinstance(value, str) and pattern.fullmatch(value) is not None
