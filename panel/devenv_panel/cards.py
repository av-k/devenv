"""The formats of the owner panel: the ask card, the answer to it and the closing note.

Pure functions, no file access. The panel on the host and `owner-ask` in the image both load this file, so a limit
or a check is written once. The host panel needs no newer Python than 3.9.

An error is a short text with the key and the rule. It never repeats a value: a value can be long, or can hold what
a terminal must not print.
"""

import datetime
import hashlib
import json
import math
import re

FORMAT_VERSION = 1
MAX_FILE_BYTES = 64 * 1024
# A card is three levels deep. Python's own limit differs between versions, so there is one here.
MAX_JSON_DEPTH = 16
MAX_OPEN_CARDS = 100

CARD_ID_PATTERN = re.compile(r"q-[0-9]{8}T[0-9]{6}Z-[0-9a-f]{8}")
TIME_PATTERN = re.compile(r"[0-9]{4}-[0-9]{2}-[0-9]{2}T[0-9]{2}:[0-9]{2}:[0-9]{2}Z")
TIME_FORMAT = "%Y-%m-%dT%H:%M:%SZ"
ID_TIME_FORMAT = "%Y%m%dT%H%M%SZ"
DIGEST_PATTERN = re.compile(r"[0-9a-f]{64}")
# No part starts with "-" or ".": the path goes into a command line on the host, and "." and ".." lead elsewhere.
SCRIPT_PART = r"[A-Za-z0-9_][A-Za-z0-9._-]*"
SCRIPT_PATTERN = re.compile(rf"{SCRIPT_PART}(/{SCRIPT_PART})*\.sh")
# A key that an error may name as it is.
KEY_NAME_PATTERN = re.compile(r"[A-Za-z0-9_-]{1,40}")

MAX_TITLE_CHARS = 120
MAX_QUESTION_CHARS = 2000
MAX_LABEL_CHARS = 80
MAX_LEADS_TO_CHARS = 300
MAX_SCRIPT_CHARS = 300
MAX_UNDO_CHARS = 300
MAX_WHY_NOW_CHARS = 200
MAX_TICKET_CHARS = 80
MAX_AGENT_CHARS = 40
MAX_DETAILS_CHARS = 300
MAX_ANSWER_TEXT_CHARS = 2000

# U+061C, U+200E, U+200F, U+202A to U+202E and U+2066 to U+2069: they can show a text in another order than it is.
DIRECTION_MARKS = frozenset(map(chr, [0x061C, 0x200E, 0x200F, *range(0x202A, 0x202F), *range(0x2066, 0x206A)]))
# Cc: control characters. Cs: half of a surrogate pair, which cannot be written as UTF-8. Zl and Zp: U+2028 and
# U+2029, which separate lines and paragraphs.
FORBIDDEN_CATEGORIES = ("Cc", "Cs", "Zl", "Zp")
# The same two sets as classes of characters, without and with the line feed: a loop in Python over a long text
# costs too much when the page asks again every few seconds.
FORBIDDEN_IN_TEXT = re.compile(
    r"[\x00-\x1f\x7f-\x9f\u061c\u200e\u200f\u2028-\u202e\u2066-\u2069\ud800-\udfff]")
FORBIDDEN_IN_LINES = re.compile(
    r"[\x00-\x09\x0b-\x1f\x7f-\x9f\u061c\u200e\u200f\u2028-\u202e\u2066-\u2069\ud800-\udfff]")

KINDS = ("choice", "confirm", "text", "host-run", "stop", "note")
ANSWERABLE_KINDS = ("choice", "confirm", "text", "note")
# The fewest and the most options of the kinds that have options.
OPTION_COUNTS = {"choice": (2, 4), "confirm": (2, 2)}
SCRIPT_KIND = "host-run"
WAKE_VALUES = ("waiter", "next-message")
CLOSING_REASONS = ("taken", "answered-in-chat", "withdrawn")

REQUIRED_CARD_KEYS = ("format", "id", "created", "kind", "title", "question", "blocking", "wake")
OPTIONAL_TEXT_LIMITS = {"undo": MAX_UNDO_CHARS, "why_now": MAX_WHY_NOW_CHARS, "ticket": MAX_TICKET_CHARS,
                        "details": MAX_DETAILS_CHARS, "agent": MAX_AGENT_CHARS}
CARD_KEYS = (*REQUIRED_CARD_KEYS, "options", "recommended", "script", *OPTIONAL_TEXT_LIMITS)
OPTION_KEYS = ("label", "leads_to")
# The card keys that the first version of the panel refuses. A panel says in settings/capabilities.json which of
# them it takes, and owner-ask puts only those on a card.
LATER_CARD_KEYS = ("agent",)

REQUIRED_ANSWER_KEYS = ("format", "card", "card_sha256", "answered")
# The keys that hold what the owner said, for each kind that takes an answer.
ANSWER_CONTENT_KEYS = {"choice": ("choice", "choice_label", "text"), "confirm": ("choice", "choice_label", "text"),
                       "text": ("text",), "note": ("seen",)}
ANSWER_KEYS = (*REQUIRED_ANSWER_KEYS, "choice", "choice_label", "text", "seen")

CLOSING_NOTE_KEYS = ("format", "card", "closed", "reason")


def parse_json_object(file_bytes, most_bytes=MAX_FILE_BYTES):
    """Returns (object, []), or (None, errors) for anything that is not one JSON object within the limits."""
    if len(file_bytes) > most_bytes:
        return None, [f"the file: larger than {most_bytes} bytes"]
    too_deep = f"the file: nested deeper than {MAX_JSON_DEPTH} levels"
    try:
        data = json.loads(file_bytes.decode("utf-8"), object_pairs_hook=_object_with_unique_keys,
                          parse_constant=_refuse_constant, parse_float=_finite_float)
    except _KeyTwice as error:
        return None, [f"{error}: the key stands twice"]
    except RecursionError:
        return None, [too_deep]
    except ValueError:
        return None, ["the file: not JSON in UTF-8"]
    if not isinstance(data, dict):
        return None, ["the file: must be one JSON object"]
    if _is_deeper_than(data, MAX_JSON_DEPTH):
        return None, [too_deep]
    return data, []


def validate_card(data):
    """Returns (card, []) with the texts stripped, or (None, errors).

    The caller compares `id` with the name of the file.
    """
    if not isinstance(data, dict):
        return None, ["the card: must be one JSON object"]
    fields = Fields(data, CARD_KEYS, REQUIRED_CARD_KEYS)
    fields.format_version()
    fields.check("id", _is_card_id, "must look like q-YYYYMMDDTHHMMSSZ-<8 hex digits>")
    fields.check("created", is_time, "must be a UTC time like 2026-12-24T12:05:12Z")
    fields.check("kind", lambda value: value in KINDS, f"must be one of: {', '.join(KINDS)}")
    fields.check("blocking", lambda value: type(value) is bool, "must be true or false")
    fields.check("wake", lambda value: value in WAKE_VALUES, f"must be one of: {', '.join(WAKE_VALUES)}")
    fields.text("title", MAX_TITLE_CHARS)
    fields.text("question", MAX_QUESTION_CHARS, line_feeds=True)
    for key, limit in OPTIONAL_TEXT_LIMITS.items():
        fields.text(key, limit)
    kind = data.get("kind")
    if kind in KINDS:
        _check_options(fields, kind)
        _check_script(fields, kind)
    _check_recommended(fields)
    return fields.result()


def validate_answer(data, card):
    """Returns (answer, []), or (None, errors). `card` is what `validate_card` returned.

    Whether `card_sha256` is the digest of the card file is for the caller, who has the file.
    """
    if not isinstance(data, dict):
        return None, ["the answer: must be one JSON object"]
    kind = card["kind"]
    if kind not in ANSWERABLE_KINDS:
        return None, [f"kind: a {kind} card takes no answer"]
    fields = Fields(data, ANSWER_KEYS, REQUIRED_ANSWER_KEYS)
    fields.format_version()
    fields.check("card", lambda value: value == card["id"], "must be the id of this card")
    fields.check("card_sha256", _is_digest, "must be 64 hex digits")
    fields.check("answered", is_time, "must be a UTC time like 2026-12-24T12:09:40Z")
    allowed = ANSWER_CONTENT_KEYS[kind]
    for key in ANSWER_KEYS:
        if key in data and key not in REQUIRED_ANSWER_KEYS and key not in allowed:
            fields.fail(key, f"must be absent for a {kind} card")
    if "seen" in allowed and data.get("seen") is not True:
        fields.fail("seen", "must be true")
    if "choice" in allowed:
        _check_choice(fields, card["options"])
    if "text" in allowed:
        fields.text("text", MAX_ANSWER_TEXT_CHARS)
        if kind == "text" and "text" not in data:
            fields.fail("text", "is missing")
    return fields.result()


def validate_closing_note(data):
    """Returns (note, []), or (None, errors)."""
    if not isinstance(data, dict):
        return None, ["the note: must be one JSON object"]
    fields = Fields(data, CLOSING_NOTE_KEYS, CLOSING_NOTE_KEYS)
    fields.format_version()
    fields.check("card", _is_card_id, "must be a card id")
    fields.check("closed", is_time, "must be a UTC time like 2026-12-24T12:09:40Z")
    fields.check("reason", lambda value: value in CLOSING_REASONS, f"must be one of: {', '.join(CLOSING_REASONS)}")
    return fields.result()


def check_agent(value):
    """Returns (the stripped name, []) for a text that fits the `agent` of a card, or (None, errors)."""
    fields = Fields({"agent": value}, ("agent",), ())
    return fields.text("agent", MAX_AGENT_CHARS), fields.errors


def card_digest(file_bytes):
    """The SHA-256 of the bytes of a card file, as an answer names it."""
    return hashlib.sha256(file_bytes).hexdigest()


def utc_time(moment):
    """An aware datetime as the text of `created`, `answered` and `closed`."""
    return moment.astimezone(datetime.timezone.utc).strftime(TIME_FORMAT)


def new_card_id(now, random_hex):
    """`now` is an aware datetime, `random_hex` is 8 hex digits."""
    card_id = f"q-{now.astimezone(datetime.timezone.utc).strftime(ID_TIME_FORMAT)}-{random_hex}"
    if not CARD_ID_PATTERN.fullmatch(card_id):
        raise ValueError("random_hex must be 8 lower case hex digits")
    return card_id


def is_time(value):
    if not isinstance(value, str) or not TIME_PATTERN.fullmatch(value):
        return False
    try:
        datetime.datetime.strptime(value, TIME_FORMAT)
    except ValueError:
        return False
    return True


class Fields:
    """The keys of one JSON object: collects the errors and the checked values."""

    def __init__(self, data, known, required, prefix=""):
        self.data = data
        self.values = dict(data)
        self.prefix = prefix
        self.errors = []
        for key in data:
            if key not in known:
                self.fail(_key_name(key), "not a key of this file")
        for key in required:
            if key not in data:
                self.fail(key, "is missing")

    def fail(self, key, rule):
        self.errors.append(f"{self.prefix}{key}: {rule}")

    def check(self, key, fits, rule):
        if key in self.data and not fits(self.data[key]):
            self.fail(key, rule)

    def format_version(self):
        self.check("format", lambda value: type(value) is int and value == FORMAT_VERSION,
                   f"must be the number {FORMAT_VERSION}")

    def text(self, key, limit, line_feeds=False, fewest=1):
        """Returns the stripped text, or None when the key is absent or its value is refused."""
        if key not in self.data:
            return None
        value = self.data[key]
        forbidden = FORBIDDEN_IN_LINES if line_feeds else FORBIDDEN_IN_TEXT
        if not isinstance(value, str):
            self.fail(key, "must be a text")
        elif forbidden.search(value):
            self.fail(key, "holds a control character or a direction mark")
        elif not fewest <= len(value.strip()) <= limit:
            self.fail(key, f"must be {fewest} to {limit} characters")
        else:
            self.values[key] = value.strip()
            return self.values[key]
        return None

    def result(self):
        return (None, self.errors) if self.errors else (self.values, [])


def _check_options(fields, kind):
    if kind not in OPTION_COUNTS:
        if "options" in fields.data:
            fields.fail("options", f"must be absent for a {kind} card")
        return
    fewest, most = OPTION_COUNTS[kind]
    count = f"{fewest}" if fewest == most else f"{fewest} to {most}"
    options = fields.data.get("options")
    if not isinstance(options, list) or not fewest <= len(options) <= most:
        fields.fail("options", f"a {kind} card needs a list of {count} options")
        return
    checked = []
    for number, option in enumerate(options, start=1):
        if not isinstance(option, dict):
            fields.fail(f"options[{number}]", "must be an object")
            continue
        item = Fields(option, OPTION_KEYS, OPTION_KEYS, prefix=f"options[{number}].")
        item.text("label", MAX_LABEL_CHARS)
        item.text("leads_to", MAX_LEADS_TO_CHARS)
        fields.errors += item.errors
        checked.append(item.values)
    fields.values["options"] = checked


def _check_recommended(fields):
    if "recommended" not in fields.data:
        return
    options = fields.data.get("options")
    if not isinstance(options, list):
        fields.fail("recommended", "only with options")
    elif not _is_number_of(fields.data["recommended"], options):
        fields.fail("recommended", "must be a whole number from 1 to the number of options")


def _check_script(fields, kind):
    if kind != SCRIPT_KIND:
        if "script" in fields.data:
            fields.fail("script", f"must be absent for a {kind} card")
        return
    if "script" not in fields.data:
        fields.fail("script", f"is needed for a {kind} card")
        return
    script = fields.text("script", MAX_SCRIPT_CHARS)
    if script is not None and not _is_script_path(script):
        fields.fail("script", "must be a relative path to a .sh file, of A-Z a-z 0-9 . _ - and /; "
                              "no part starts with . or -")


def _check_choice(fields, options):
    data = fields.data
    if "choice" not in data:
        if "choice_label" in data:
            fields.fail("choice_label", "only with choice")
        if "text" not in data:
            fields.fail("choice", "a choice, a text or both are needed")
        return
    if not _is_number_of(data["choice"], options):
        fields.fail("choice", "must be the number of an option")
        return
    label = options[data["choice"] - 1]["label"]
    given = data.get("choice_label")
    if not isinstance(given, str) or given.strip() != label:
        fields.fail("choice_label", "must be the label of the chosen option")
    else:
        fields.values["choice_label"] = label


class _KeyTwice(ValueError):
    pass


def _object_with_unique_keys(pairs):
    result = {}
    for key, value in pairs:
        if key in result:
            raise _KeyTwice(_key_name(key))
        result[key] = value
    return result


def _refuse_constant(name):
    """NaN and Infinity: Python reads them, JSON does not have them."""
    raise ValueError(name)


def _finite_float(text):
    """A number like 1e999 is JSON, but Python reads it as infinity, which the page cannot read."""
    number = float(text)
    if not math.isfinite(number):
        raise ValueError("a number that is not finite")
    return number


def _is_deeper_than(data, limit):
    pending = [(data, 1)]
    while pending:
        value, depth = pending.pop()
        if not isinstance(value, (dict, list)):
            continue
        if depth > limit:
            return True
        children = value.values() if isinstance(value, dict) else value
        pending.extend((child, depth + 1) for child in children)
    return False


def _key_name(key):
    return key if KEY_NAME_PATTERN.fullmatch(key) else "(a key with an unusual name)"


def _is_number_of(value, options):
    """A whole number from 1 to the number of options. `true` is not a number here."""
    return type(value) is int and 1 <= value <= len(options)


def _is_card_id(value):
    return isinstance(value, str) and CARD_ID_PATTERN.fullmatch(value) is not None


def _is_digest(value):
    return isinstance(value, str) and DIGEST_PATTERN.fullmatch(value) is not None


def _is_script_path(path):
    return SCRIPT_PATTERN.fullmatch(path) is not None
