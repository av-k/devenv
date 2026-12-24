"""Reads the ticket files of the workspace for the Conveyor of the owner panel.

From `docs/<folder>/CONTEXT.md` it takes the quote form of the status block (the bullets `State`, `Waiting for`
and `Next`) and the table under `## Work`. The rules are those of `tickets_summary.py` in the workspace, so both
show the same words for a ticket. A session can write these files: they are read only through `safe_read`, and
their text goes out as plain text, cut and without control characters.

Not safe for two threads at once: `units.UnitReader` never runs two reads of one unit at the same time.
"""

import datetime
import itertools
import json
import os
import re
import unicodedata

from . import cards, safe_read

DOCS_FOLDER = "docs"
CONTEXT_NAME = "CONTEXT.md"
MOST_NAMES = 1000
MOST_TICKET_FILES = 400
MOST_FILE_BYTES = 1024 * 1024
# A file of 1 MiB can hold 100 000 rows; the page gets every item of every ticket each time.
MOST_ROWS_PER_TICKET = 100
MOST_TEXT_CHARS = 400
# The page gets the whole board every two seconds. The limits above still allow some 100 MiB of items, so the
# items of one answer have a size bound of their own: what goes over it is counted and not sent.
MOST_BOARD_BYTES = 384 * 1024
FOLDER_LIST_MAX_AGE = datetime.timedelta(seconds=5)

STATION_IDS = ("plan", "review", "checks", "owner", "pr-ci", "done")
STATION_BY_STATE = {"ready": "plan", "working": "plan", "blocked": "plan", "review": "review",
                    "verifying": "checks", "done": "done"}
STATION_BY_WAITING = {"owner": "owner", "ci": "pr-ci"}
STATES = tuple(STATION_BY_STATE)
WAITING_PARTIES = ("owner", "host", "agent", "ci", "dependency", "none")
FIELD_NAMES = ("State", "Waiting for")
SPACE_LIKE = frozenset("\t\n\v\f\r\x85\u2028\u2029")

# The patterns are those of `tickets_summary.py`. The last two forms are only told apart, not read.
WORD = r"(?:Status|Статус)\b"
STATUS_STARTS = {
    "quote": re.compile(rf">\s*\*\*{WORD}"),
    "heading": re.compile(rf"#{{1,3}}\s+(?:Актуальный\s+)?(?i:{WORD})(?!\s+до\b)"),
    "line": re.compile(rf"(?:\*\*)?{WORD}(?:\s+на\s+|\s*\(\s*|\s*:\s*)\d{{4}}-\d\d-\d\d"),
}
BOLD_HEADER = re.compile(rf"\s*\*\*{WORD}(.*?)\*\*(.*)", re.DOTALL)
PLAIN_HEADER = re.compile(rf"\s*{WORD}(\s*(?:на\s+|:\s*)?(?:\([^)]*\)|[\d-]+))(.*)", re.DOTALL)
BULLET = re.compile(r"[-*]\s+(?:\*\*(.+?)\*\*)?(.*)")
FIRST_WORD = re.compile(r"[^\W_]+(?:[-_][^\W_]+)*")
WORK_HEADING = re.compile(r"##\s+Work\s*$", re.IGNORECASE)
SECTION_END = re.compile(r"#{1,2}\s")
FENCE = re.compile(r"\s*(?:[-*]\s+)?(`{3,}(?=[^`]*$)|~{3,})")
TABLE_RULE_CHARS = re.compile(r"[\s:|-]*")


class Board:
    """The Conveyor of one workspace, with what was read before."""

    def __init__(self):
        self._forget()

    def read(self, workspace_folder, now):
        """Returns the data of the unit `conveyor`. `now` is an aware datetime."""
        return _board_value(self._read_tickets(workspace_folder, now), now)

    def _forget(self):
        self._docs_identity = None
        self._names = []
        self._listed_at = None
        self._tickets = {}  # folder name -> (version of CONTEXT.md, its placed items)

    def _read_tickets(self, workspace_folder, now):
        """Returns the placed items of each ticket in folder order; None for a ticket without a State."""
        try:
            docs = safe_read.open_subfolder(workspace_folder, DOCS_FOLDER)
        except (FileNotFoundError, safe_read.Refused):
            self._forget()
            return []
        try:
            tickets = {}
            for name in self._folder_names(docs, now):
                if len(tickets) == MOST_TICKET_FILES:
                    break
                ticket = self._read_ticket(docs, name)
                if ticket:
                    tickets[name] = ticket
            self._tickets = tickets
            return [placed for _, placed in tickets.values()]
        finally:
            os.close(docs)

    def _folder_names(self, docs, now):
        status = os.fstat(docs)
        identity = (status.st_dev, status.st_ino)
        if identity != self._docs_identity:
            self._forget()
            self._docs_identity = identity
        if self._listed_at is None or not datetime.timedelta() <= now - self._listed_at < FOLDER_LIST_MAX_AGE:
            try:
                names, _ = safe_read.list_names(docs, MOST_NAMES)
            except OSError:
                return []
            self._names = [name for name in names if not name.startswith(".")]
            self._listed_at = now
        return self._names

    def _read_ticket(self, docs, name):
        """Returns (version, placed items), or None when there is no CONTEXT.md that can be read."""
        try:
            folder = safe_read.open_subfolder(docs, name)
        except (FileNotFoundError, safe_read.Refused):
            return None
        try:
            # Taken before the read: a change in between is seen the next time.
            status = os.stat(CONTEXT_NAME, dir_fd=folder, follow_symlinks=False)
            # The time and the size alone miss a file that was put in its place.
            version = (status.st_dev, status.st_ino, status.st_mtime_ns, status.st_ctime_ns, status.st_size)
            known = self._tickets.get(name)
            if known and known[0] == version:
                return known
            return version, _placed_items(name, safe_read.read_file(folder, CONTEXT_NAME, MOST_FILE_BYTES))
        except (OSError, safe_read.Refused):
            return None
        finally:
            os.close(folder)


_BOARD = Board()


def read_board(workspace_folder_fd, now):
    """Returns the data of the unit `conveyor`, with the cache of the running panel."""
    return _BOARD.read(workspace_folder_fd, now)


def read_unit(context):
    """The reader of the unit `conveyor`."""
    return read_board(context.workspace, context.now), []


def _board_value(tickets, now):
    items = {station: [] for station in STATION_IDS}
    done_groups = []
    room = MOST_BOARD_BYTES
    left_out = 0
    for placed in filter(None, tickets):
        group = None
        for station, item, size in placed:
            # A group of done items names the ticket and the file once more.
            size += _group_head_size(item) if station == "done" and group is None else 0
            # Once an item does not fit, none after it is taken: the board ends at one place.
            if left_out or size > room:
                left_out += 1
                continue
            room -= size
            if station != "done":
                items[station].append(dict(item))
                continue
            if group is None:
                group = {"ticket": item["ticket"], "file": item["file"], "count": 0, "items": []}
                done_groups.append(group)
            group["items"].append(dict(item))
            group["count"] += 1
    stations = [{"id": station, "items": items[station]} for station in STATION_IDS]
    stations[-1]["groups"] = done_groups
    return {"read_at": cards.utc_time(now), "tickets_total": len(tickets),
            "tickets_without_state": sum(placed is None for placed in tickets), "left_out": left_out,
            "stations": stations}


def _group_head_size(item):
    return _sent_size({"ticket": item["ticket"], "file": item["file"], "count": 0, "items": []})


def _sent_size(value):
    """The bytes of `value` in the answer: JSON in ASCII, as `json.dumps` writes it."""
    return len(json.dumps(value))


def _placed_items(folder_name, file_bytes):
    """Returns [(station id, item, size of the item in the answer)] of one ticket, or None when it has no State."""
    text = file_bytes.decode("utf-8-sig", errors="replace")
    lines = text.replace("\r\n", "\n").replace("\r", "\n").split("\n")
    bullets = _status_bullets(lines)
    state = _known_word(bullets.get("State", ""), STATES)
    if state not in STATION_BY_STATE:
        return None
    waiting = _known_word(bullets.get("Waiting for", ""), WAITING_PARTIES)

    def placed_item(station, kind, title, item_state, item_waiting, next_step, evidence):
        item = {"kind": kind, "ticket": _shown(folder_name),
                "file": _shown(f"{DOCS_FOLDER}/{folder_name}/{CONTEXT_NAME}"),
                "title": _shown(title or folder_name), "state": item_state, "waiting": _shown(item_waiting),
                "next": _shown(next_step), "evidence": _shown(evidence)}
        return station, item, _sent_size(item)

    rows = _work_rows(lines)
    if rows:
        placed = []
        for row in rows[:MOST_ROWS_PER_TICKET]:
            row_state = _known_word(row.get("state", ""), STATES)
            if row_state in STATION_BY_STATE:
                placed.append(placed_item(STATION_BY_STATE[row_state], "row", row.get("item", ""), row_state, "",
                                          row.get("next", ""), row.get("evidence", "")))
    else:
        placed = [placed_item(STATION_BY_STATE[state], "ticket", "", state, waiting,
                              _one_line(bullets.get("Next", "")), "")]
    if waiting in STATION_BY_WAITING:
        placed.append(placed_item(STATION_BY_WAITING[waiting], "waiting", "", state, waiting,
                                  _one_line(bullets["Waiting for"]), ""))
    return placed


def _status_bullets(lines):
    """The bullets of the topmost status block; none when that block is not the quote form."""
    fence = ""
    for index, line in enumerate(lines):
        if fence:
            if line.lstrip().startswith(fence):
                fence = ""
            continue
        form = next((form for form, start in STATUS_STARTS.items() if start.match(line)), None)
        if form:
            return _read_bullets(_quote_body(lines[index:])) if form == "quote" else {}
        opened = FENCE.match(line)
        if opened:
            fence = opened[1]
    return {}


def _quote_body(lines):
    """The lines of the quote block at the start of `lines`, without its header."""
    quote = [re.sub(r"^> ?", "", lines[0])]
    for line in itertools.islice(lines, 1, None):
        if not line.startswith(">") or STATUS_STARTS["quote"].match(line):
            break
        quote.append(re.sub(r"^> ?", "", line))
    text = "\n".join(quote)
    header = BOLD_HEADER.match(text) or PLAIN_HEADER.match(text)
    return (header[2] if header else text).split("\n")


def _read_bullets(lines):
    """Returns {name: text} of the bullets `State`, `Waiting for` and `Next`."""
    found = {}
    fence = ""
    name = None  # the known bullet that takes the continuation lines
    after_blank = False
    for line in lines:
        bullet = None if fence else BULLET.match(line)
        opened = FENCE.match(line)
        if fence and line.lstrip().startswith(fence):
            fence = ""
        elif not fence and opened:
            fence = opened[1]
        if bullet:
            label = (bullet[1] or "").strip(" .:")
            name = _bullet_name(label)
            if name:
                texts = found.setdefault(name, [])
                longer_label = f"({label}) " if name == "Next" and label != name else ""
                texts.append(("/ " if texts else "") + longer_label + bullet[2])
        elif after_blank and line and not line[0].isspace():
            name = None
        elif name in FIELD_NAMES and line.startswith(("#", "|", "```")):
            name = None
        elif name:
            found[name].append(line)
        after_blank = not line.strip()
    return {known: " ".join(texts) for known, texts in found.items()}


def _bullet_name(label):
    # A field needs the whole label: "State of the branch" is an ordinary bullet.
    field = next((name for name in FIELD_NAMES if name.lower() == label.lower()), None)
    return field or ("Next" if re.match(r"Next\b", label) else None)


def _work_rows(lines):
    """The rows of the first table under `## Work`, as {column: cell}; None when no table there can be read
    or it has no State column.
    """
    section = _work_section(lines)
    in_code = False
    for index, line in enumerate(section[:-1]):
        in_code ^= line.startswith("```")
        if not in_code and line.lstrip().startswith("|") and _is_table_rule(section[index + 1]):
            columns = [name.lower() for name in _split_row(line)]
            rows = _table_rows(section[index + 2:])
            if rows is None or "state" not in columns:
                return None
            return [dict(zip(columns, values)) for values in rows]
    return None


def _work_section(lines):
    """The lines under the `## Work` heading, up to the next heading of level 1 or 2."""
    in_code = False
    section = None
    for line in lines:
        in_code ^= line.startswith("```")
        if section is None:
            if not in_code and WORK_HEADING.match(line):
                section = []
        elif not in_code and SECTION_END.match(line):
            break
        else:
            section.append(line)
    return section or []


def _is_table_rule(line):
    """The line under a table header. One regular expression for it takes hours on a long line of dashes."""
    rest = line.lstrip()
    return rest.startswith("|") and "-" in rest and TABLE_RULE_CHARS.fullmatch(rest) is not None


def _table_rows(lines):
    """The cells of each row; None when a row has no leading "|", because the rows after it would be lost."""
    rows = []
    for line in lines:
        if not line.lstrip().startswith("|"):
            return None if "|" in line else rows
        values = _split_row(line)
        if any(values):
            rows.append(values)
    return rows


def _split_row(line):
    inner = re.sub(r"(?<!\\)\|$", "", line.strip()[1:])
    return [value.strip() for value in re.split(r"(?<!\\)\|", inner)]


def _known_word(text, known):
    """The first word of `text`: in lower case when it is a known one, else as written."""
    match = FIRST_WORD.search(text)
    word = match[0] if match else ""
    return word.lower() if word.lower() in known else word


def _one_line(text):
    return " ".join(text.split())


def _shown(text):
    """A text of a ticket as the page gets it."""
    kept = (" " if character in SPACE_LIKE else character
            for character in text if character in SPACE_LIKE or not _is_forbidden(character))
    return "".join(itertools.islice(kept, MOST_TEXT_CHARS))


def _is_forbidden(character):
    return character in cards.DIRECTION_MARKS or unicodedata.category(character) in cards.FORBIDDEN_CATEGORIES
