"""The allowlist of the network filter: what the owner reads, checks and saves on the page.

It is the one file outside its own folder that the panel writes. All projects share it, and every address on it is
open for their sessions, so a session must never be able to write it, or to choose which file it is.

The rules for a line stand here alone: the page shows what a check answers. `filter_value` says what init-firewall.sh
makes of a line; the rules are stricter, because the filter takes white space out of a line and takes the rest as it is.
"""

import collections
import contextlib
import dataclasses
import datetime
import difflib
import errno
import fcntl
import hashlib
import ipaddress
import itertools
import os
import re
import secrets
import stat
import sys
import time
from typing import Optional

from devenv_panel import cards, safe_read
from devenv_panel.own_files import opened, own_subfolder, temporary_bytes
from devenv_panel.state import RequestRefused, utc_now

MAX_FILE_BYTES = 128 * 1024
# For the requests that carry the text: JSON needs two bytes for a quote, a backslash and a line feed.
MAX_BODY_BYTES = 512 * 1024

COPIES_FOLDER = ("owner", "allowlist-copies")
KEPT_COPIES = 10
MAX_COPY_NAMES = 1000
COPY_NAME = re.compile(r"[0-9]{8}T[0-9]{12}Z-[0-9a-f]{8}\.txt")
COPY_TIME_FORMAT = "%Y%m%dT%H%M%S%fZ"

LOCK_SECONDS = 2
LOCK_PAUSE_SECONDS = 0.05
# An editor can put a new file in the place of the old one while the panel looks.
LOOKS = 3
# As many as Linux follows.
MAX_LINKS = 40
# Comparing two texts takes a step for each pair of equal lines, for every change again. This many pairs, as in lists
# with 500 blank lines each, take less than a second.
MAX_EQUAL_PAIRS = 250_000

# Why the page shows the file and does not let the owner change it, or cannot show it.
REASONS = (
    "not-a-full-path", "missing", "unreadable", "not-a-regular-file", "too-large",
    "symbolic-link", "more-than-one-link", "file-of-the-clone", "inside-project", "other-owner", "read-only",
    "folder-read-only", "byte-order-mark", "nul", "carriage-return", "not-utf8",
)
# The rules for a line. A new line that breaks one cannot be saved. An old one is only named.
RULES = (
    "hidden-character", "space-inside", "scheme", "wildcard", "ipv6", "path", "port", "bad-name", "numeric-name",
    "bad-address", "bad-prefix", "host-bits",
)
NO_LINES_ON = "no-lines-on"
WARNINGS = ("local-network", "wide-range", "repeated")
ERROR_CODES = ("allowlist-changed", "allowlist-not-editable", "allowlist-invalid", "allowlist-too-large",
               "allowlist-busy", "allowlist-not-written")

FILE_FLAGS = os.O_RDONLY | os.O_NONBLOCK | os.O_CLOEXEC
FOLDER_FLAGS = os.O_RDONLY | os.O_DIRECTORY | os.O_CLOEXEC

# [:space:] of the filter. `str.split` and `str.strip` without an argument know more characters.
WHITE_SPACE = " \t\n\v\f\r"
NUMERIC = re.compile(r"[0-9./]+")
OCTET = re.compile(r"0|[1-9][0-9]{0,2}")
PREFIX = re.compile(r"[1-9][0-9]?")
LABEL = re.compile(r"[A-Za-z0-9](?:[A-Za-z0-9-]{0,61}[A-Za-z0-9])?")
# The resolver takes a name that ends in one for an address: 0x7f000001 is 127.0.0.1.
NUMBER_LABEL = re.compile(r"[0-9-]+|0[xX][0-9a-fA-F]*")
MAX_NAME_CHARS = 253
SHORTEST_PREFIX_WITHOUT_WARNING = 16
LOCAL_NETWORKS = tuple(map(ipaddress.IPv4Network, (
    "10.0.0.0/8", "100.64.0.0/10", "127.0.0.0/8", "169.254.0.0/16", "172.16.0.0/12", "192.168.0.0/16")))


@dataclasses.dataclass(frozen=True)
class _File:
    """The file at one moment. Without `raw` it could not be read, and `reason` says why."""

    reason: Optional[str]
    raw: Optional[bytes] = None
    status: Optional[os.stat_result] = None

    @property
    def text(self):
        return None if self.raw is None else self.raw.decode("utf-8", "replace")

    @property
    def digest(self):
        return None if self.raw is None else _digest(self.raw)

    def is_same(self, other):
        """Whether it is still the same file with the same content and rights."""
        return (self.reason, self.raw, _rights(self.status)) == (other.reason, other.raw, _rights(other.status))


class Allowlist:
    """The file at `path`, as the launcher hands it to the sessions.

    `workspace` is the project directory of this panel, `own_folder` its state folder, and `clone_file` the list that
    comes with devenv. Threads and other panels may call at the same time.
    """

    def __init__(self, path, *, workspace, own_folder, clone_file, now=utc_now):
        self.path = path
        self._folder_path, name = os.path.split(path)
        # Without a name, as in "lists/", the path names a folder.
        self._name = name or "."
        self._workspace = workspace
        self._own_folder = own_folder
        self._clone_file = clone_file
        self._now = now

    def summary(self):
        """For the state object. The page asks every two seconds, so the text is not in it."""
        file = self._look()
        text = file.text
        return {"path": self.path, "reason": file.reason, "digest": file.digest,
                "lines_on": None if text is None else _lines_on(text), "changed": _changed_at(file.status)}

    def read(self):
        """The whole file, for the dialog."""
        file = self._look()
        text = file.text
        return {
            "path": self.path,
            "copies": os.path.join(self._own_folder, *COPIES_FOLDER),
            "reason": file.reason,
            "digest": file.digest,
            "text": text,
            "problems": [] if text is None else compare(text, text)["problems"],
        }

    def check(self, request):
        """What a save of this text would change, and what is wrong with it. Raises RequestRefused."""
        text, digest = _checked_request(request)
        _encoded(text)
        file = self._look()
        _check_is_shown_one(file, digest)
        return compare(file.text, text)

    def save(self, request):
        """Puts the text in the place of the file. The text is checked again: a request can come without a check, and
        the file can have another content by now. Raises RequestRefused."""
        text, digest = _checked_request(request)
        content = _encoded(text)
        _check_is_shown_one(self._look(), digest)
        try:
            with self._opened_folder() as folder:
                _lock(folder)
                file = self._look_in(folder)
                _check_is_shown_one(file, digest)
                if any(problem["level"] == "error" for problem in compare(file.text, text)["problems"]):
                    raise RequestRefused("allowlist-invalid")
                copy = None if content == file.raw else self._replace(folder, file, content)
        except (OSError, safe_read.Refused) as error:
            print(f"devenv panel: the allowlist is not saved: {getattr(error, 'strerror', None) or error}",
                  file=sys.stderr, flush=True)
            raise RequestRefused("allowlist-not-written") from None
        return {"digest": _digest(content), "copy": copy}

    def text_to_apply(self, digest):
        """The text for the sessions that are open. Every line counts as a new one here: what stands in the file by hand
        was never checked. Raises RequestRefused."""
        if not isinstance(digest, str) or not cards.DIGEST_PATTERN.fullmatch(digest):
            raise RequestRefused("bad-request")
        file = self._look()
        _check_is_shown_one(file, digest)
        if any(problem["level"] == "error" for problem in compare("", file.text)["problems"]):
            raise RequestRefused("allowlist-invalid")
        return file.text

    def _replace(self, folder, file, content):
        """Returns the path of the copy of the old content."""
        with self._opened_copies() as copies:
            copy = self._keep_copy(copies, file.raw)
            try:
                with temporary_bytes(folder, self._name, content, like=file.status) as temporary:
                    # An editor knows nothing of the lock. What it writes between this look and the rename is lost.
                    if not self._is_still(folder, file):
                        raise RequestRefused("allowlist-changed")
                    os.replace(temporary, self._name, src_dir_fd=folder, dst_dir_fd=folder)
            except BaseException:
                # Nothing was replaced, so the copy must not push an older one out.
                with contextlib.suppress(OSError):
                    os.unlink(copy, dir_fd=copies)
                raise
            # From here on the new list counts: trouble with the disk or an old copy is no reason to say otherwise.
            with contextlib.suppress(OSError):
                os.fsync(folder)
            with contextlib.suppress(OSError):
                _drop_old_copies(copies)
        return os.path.join(self._own_folder, *COPIES_FOLDER, copy)

    def _is_still(self, folder, file):
        return self._look_in(folder).is_same(file) and os.path.samestat(os.fstat(folder), os.stat(self._folder_path))

    @contextlib.contextmanager
    def _opened_copies(self):
        parent, name = COPIES_FOLDER
        with opened(safe_read.open_folder(self._own_folder)) as own, own_subfolder(own, parent) as owner, \
                own_subfolder(owner, name) as copies:
            yield copies

    def _keep_copy(self, copies, raw):
        moment = self._now().astimezone(datetime.timezone.utc)
        for newest in _copy_names(copies)[-1:]:
            # The names give the order, and a clock can be put back.
            moment = max(moment, _copy_time(newest) + datetime.timedelta(microseconds=1))
        name = f"{moment.strftime(COPY_TIME_FORMAT)}-{secrets.token_hex(4)}.txt"
        with temporary_bytes(copies, name, raw) as temporary:
            os.replace(temporary, name, src_dir_fd=copies, dst_dir_fd=copies)
        os.fsync(copies)
        return name

    def _opened_folder(self):
        # A link on the way to the folder is fine: /home is one on some systems. `_leads_through` looks at them.
        return opened(os.open(self._folder_path, FOLDER_FLAGS))

    def _look(self):
        if not os.path.isabs(self.path):
            return _File("not-a-full-path")
        try:
            with self._opened_folder() as folder:
                return self._look_in(folder)
        except (FileNotFoundError, NotADirectoryError):
            return _File("missing")
        except OSError:
            return _File("unreadable")

    def _look_in(self, folder):
        """Reads through a link too, as the mount of a session does: such a file is shown and never written."""
        for _ in range(LOOKS):
            try:
                named = os.stat(self._name, dir_fd=folder, follow_symlinks=False)
                with opened(os.open(self._name, FILE_FLAGS, dir_fd=folder)) as descriptor:
                    status = os.fstat(descriptor)
                    if stat.S_ISLNK(named.st_mode) or os.path.samestat(named, status):
                        return self._read_open_file(descriptor, named, status)
            except FileNotFoundError:
                return _File("missing")
            except safe_read.Refused as refusal:
                return _File(refusal.problem)
            except OSError as error:
                # ENXIO: a socket cannot be opened as a file.
                return _File("not-a-regular-file" if error.errno == errno.ENXIO else "unreadable")
        return _File("unreadable")

    def _read_open_file(self, descriptor, named, status):
        if not stat.S_ISREG(status.st_mode):
            return _File("not-a-regular-file")
        raw = safe_read.read_at_most(descriptor, MAX_FILE_BYTES)
        return _File(self._reason_of_place(named, status) or _reason_of_content(raw), raw, status)

    def _reason_of_place(self, named, status):
        if stat.S_ISLNK(named.st_mode):
            return "symbolic-link"
        if status.st_nlink > 1:
            return "more-than-one-link"
        if _is_same_file(status, self._clone_file):
            return "file-of-the-clone"
        if _leads_through(self._folder_path, self._workspace):
            return "inside-project"
        if status.st_uid != os.geteuid():
            return "other-owner"
        if not status.st_mode & stat.S_IWUSR:
            return "read-only"
        # The rename needs this right, and with it even a file that is read-only could be replaced.
        if not os.access(self._folder_path, os.W_OK | os.X_OK):
            return "folder-read-only"
        return None


def filter_value(line):
    """What init-firewall.sh reads from a line: a name, an address or a range, or '' when the line opens nothing."""
    return line.partition("#")[0].translate({ord(character): None for character in WHITE_SPACE})


def entries_of(text):
    """What the filter reads from the text, in the order of the lines."""
    return [value for value in map(filter_value, _lines(text)) if value]


def compare(old_text, new_text):
    """What the new text changes, in the order of the lines, and its problems. A fault in an old line is a warning, but
    for one that would make the whole file view-only after the save."""
    old, new = _lines(old_text), _lines(new_text)
    changes = _changes(old, new)
    has_change = old_text != new_text
    strict_numbers = _new_line_numbers(changes) | (_locking_line_numbers(new) if has_change else set())
    problems = _problems(new, strict_numbers)
    return {
        "changes": changes,
        "end_changed": old_text.endswith("\n") != new_text.endswith("\n"),
        "problems": problems,
        "lines_on": _lines_on(new_text),
        "can_save": has_change and not any(problem["level"] == "error" for problem in problems),
    }


def line_fault(line):
    """The rule that a line breaks, one of RULES, or None."""
    if cards.FORBIDDEN_IN_TEXT.search(line.replace("\t", " ")) or "\ufeff" in line:
        return "hidden-character"
    value = filter_value(line)
    if not value:
        return None
    if value != _before_comment(line):
        return "space-inside"
    return _address_fault(value) if NUMERIC.fullmatch(value) else _name_fault(value)


def _before_comment(line):
    return line.partition("#")[0].strip(WHITE_SPACE)


def _address_fault(value):
    address, slash, prefix = value.partition("/")
    octets = address.split(".")
    if len(octets) != 4 or not all(OCTET.fullmatch(octet) and int(octet) <= 255 for octet in octets):
        return "bad-address"
    if not slash:
        return None
    if not PREFIX.fullmatch(prefix) or int(prefix) > 32:
        return "bad-prefix"
    if ipaddress.IPv4Network(value, strict=False).network_address != ipaddress.IPv4Address(address):
        return "host-bits"
    return None


def _name_fault(value):
    if "://" in value:
        return "scheme"
    if "*" in value:
        return "wildcard"
    if value.count(":") > 1 or "[" in value:
        return "ipv6"
    if "/" in value:
        return "path"
    if ":" in value:
        return "port"
    labels = value.split(".")
    if len(value) > MAX_NAME_CHARS or not all(map(LABEL.fullmatch, labels)):
        return "bad-name"
    return "numeric-name" if NUMBER_LABEL.fullmatch(labels[-1]) else None


def _problems(lines, strict_numbers):
    """[{line, level, code, text, value, other_line}]. `value` is what the filter reads, where that is not what stands
    before the comment, and `other_line` the first line with the same entry. A fault in one of `strict_numbers` is an
    error. The first problem has no line when no line is switched on."""
    problems = []
    first_lines = {}
    for number, line in enumerate(lines, 1):
        value = filter_value(line)
        fault = line_fault(line)
        found = {"line": number, "text": line, "value": None if value == _before_comment(line) else value,
                 "other_line": None}
        if fault:
            problems.append({**found, "level": "error" if number in strict_numbers else "warning", "code": fault})
        elif value:
            entry = _entry(value)
            for code in _range_warnings(entry):
                problems.append({**found, "level": "warning", "code": code})
            other = first_lines.setdefault(entry, number)
            if other != number:
                problems.append({**found, "level": "warning", "code": "repeated", "other_line": other})
    if not any(map(filter_value, lines)):
        problems.insert(0, {"line": None, "text": "", "value": None, "other_line": None, "level": "error",
                            "code": NO_LINES_ON})
    return problems


def _entry(value):
    """Equal for two spellings of one entry."""
    return ipaddress.IPv4Network(value) if NUMERIC.fullmatch(value) else value.lower()


def _range_warnings(entry):
    if isinstance(entry, str):
        return []
    is_local = any(map(entry.overlaps, LOCAL_NETWORKS))
    is_wide = entry.prefixlen < SHORTEST_PREFIX_WITHOUT_WARNING
    return ["local-network"] * is_local + ["wide-range"] * is_wide


def _changes(old, new):
    """[{sign, line, text}]: the lines that go, with their old numbers, and those that come, with their new ones."""
    start, end = 0, 0
    shorter = min(len(old), len(new))
    while start < shorter and old[start] == new[start]:
        start += 1
    while end < shorter - start and old[-1 - end] == new[-1 - end]:
        end += 1
    changes = []
    for kind, old_start, old_end, new_start, new_end in _blocks(old[start:len(old) - end], new[start:len(new) - end]):
        if kind != "equal":
            for sign, lines, first, last in (("removed", old, old_start, old_end), ("added", new, new_start, new_end)):
                changes += [{"sign": sign, "line": index + 1, "text": lines[index]}
                            for index in range(start + first, start + last)]
    return changes


def _blocks(old, new):
    counts = collections.Counter(new)
    if sum(counts[line] for line in old) > MAX_EQUAL_PAIRS:
        return _blocks_by_position(old, new)
    return difflib.SequenceMatcher(None, old, new, autojunk=False).get_opcodes()


def _blocks_by_position(old, new):
    """True as well, in one pass, but it can name more lines than have changed: up to one place in the lines, line n is
    compared with line n, and after it the lines are counted from the end. The place is the one with the most equal
    lines."""
    shorter = min(len(old), len(new))
    from_start = [0, *itertools.accumulate(old[at] == new[at] for at in range(shorter))]
    from_end = [0, *itertools.accumulate(old[-1 - at] == new[-1 - at] for at in range(shorter))]
    place = max(range(shorter + 1), key=lambda at: from_start[at] + from_end[shorter - at])
    pairs = [(at, at) for at in range(place)]
    pairs += [(len(old) - at, len(new) - at) for at in range(shorter - place, 0, -1)]
    blocks = []
    old_start, new_start = 0, 0
    for old_at, new_at in pairs:
        if old[old_at] == new[new_at]:
            blocks.append(("replace", old_start, old_at, new_start, new_at))
            old_start, new_start = old_at + 1, new_at + 1
    return [*blocks, ("replace", old_start, len(old), new_start, len(new))]


def _new_line_numbers(changes):
    """The numbers of the lines that come without having been in the old text. A line that only moved is an old one."""
    gone = collections.Counter(change["text"] for change in changes if change["sign"] == "removed")
    numbers = set()
    for change in changes:
        if change["sign"] == "added":
            if gone[change["text"]]:
                gone[change["text"]] -= 1
            else:
                numbers.add(change["line"])
    return numbers


def _locking_line_numbers(lines):
    """The lines that would make the file one of `_reason_of_content`, wherever they stood before."""
    return {number for number, line in enumerate(lines, 1)
            if "\0" in line or "\r" in line or (number == 1 and line.startswith("\ufeff"))}


def _lines(text):
    """Not `splitlines`: for the filter only a line feed ends a line."""
    lines = text.split("\n")
    return lines[:-1] if lines[-1] == "" else lines


def _lines_on(text):
    return len(entries_of(text))


def _checked_request(request):
    text, digest = request.get("text"), request.get("digest")
    if (request.keys() != {"text", "digest"} or not isinstance(text, str) or not isinstance(digest, str)
            or not cards.DIGEST_PATTERN.fullmatch(digest)):
        raise RequestRefused("bad-request")
    return text, digest


def _encoded(text):
    try:
        content = text.encode("utf-8")
    except UnicodeEncodeError:
        # Half of a surrogate pair, which no text field gives.
        raise RequestRefused("bad-request") from None
    if len(content) > MAX_FILE_BYTES:
        raise RequestRefused("allowlist-too-large")
    return content


def _check_is_shown_one(file, digest):
    if file.reason:
        raise RequestRefused("allowlist-not-editable")
    if file.digest != digest:
        raise RequestRefused("allowlist-changed")


def _reason_of_content(raw):
    """A text field of a browser gives such a text back with other bytes."""
    if raw.startswith(b"\xef\xbb\xbf"):
        return "byte-order-mark"
    if b"\0" in raw:
        return "nul"
    if b"\r" in raw:
        return "carriage-return"
    try:
        raw.decode("utf-8")
    except UnicodeDecodeError:
        return "not-utf8"
    return None


def _lock(folder):
    """Locks the folder of the list until the descriptor is closed. The panels of all projects meet there, whatever
    their state folders are. Nothing is made for it, and no lock stays when a panel dies."""
    deadline = time.monotonic() + LOCK_SECONDS
    while True:
        try:
            fcntl.flock(folder, fcntl.LOCK_EX | fcntl.LOCK_NB)
            return
        except OSError as error:
            if not isinstance(error, BlockingIOError) or time.monotonic() >= deadline:
                raise RequestRefused("allowlist-busy") from None
        time.sleep(LOCK_PAUSE_SECONDS)


def _drop_old_copies(copies):
    for name in _copy_names(copies)[:-KEPT_COPIES]:
        os.unlink(name, dir_fd=copies)


def _copy_names(copies):
    """The oldest first."""
    names, _ = safe_read.list_names(copies, MAX_COPY_NAMES)
    return [name for name in names if COPY_NAME.fullmatch(name) and _copy_time(name)]


def _copy_time(name):
    """None for a name that no save has made."""
    try:
        moment = datetime.datetime.strptime(name.partition("-")[0], COPY_TIME_FORMAT)
    except ValueError:
        return None
    return moment.replace(tzinfo=datetime.timezone.utc)


def _leads_through(path, folder):
    """Whether the way to `path` passes the directory `folder`, also through links. Whoever can write a directory on the
    way can lead it to another file."""
    try:
        wanted = os.stat(folder)
    except OSError:
        return False
    at, parts, links = "/", _parts(path), 0
    while True:
        if _is_same_file(wanted, at):
            return True
        if not parts:
            return False
        part = parts.pop(0)
        if part == "..":
            at = os.path.dirname(at)
            continue
        step = os.path.join(at, part)
        try:
            target = os.readlink(step)
        except OSError:
            at = step
            continue
        links += 1
        if links > MAX_LINKS:
            return True
        at = "/" if os.path.isabs(target) else at
        parts = _parts(target) + parts


def _parts(path):
    return [part for part in path.split("/") if part not in ("", ".")]


def _is_same_file(status, path):
    try:
        return os.path.samestat(status, os.stat(path))
    except OSError:
        return False


def _rights(status):
    return status and (status.st_dev, status.st_ino, status.st_mode, status.st_uid, status.st_gid)


def _changed_at(status):
    try:
        return status and cards.utc_time(datetime.datetime.fromtimestamp(status.st_mtime, datetime.timezone.utc))
    except (OverflowError, OSError, ValueError):
        # A file system can hold a time that no date has.
        return None


def _digest(raw):
    return hashlib.sha256(raw).hexdigest()
