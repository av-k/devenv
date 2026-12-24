"""What a session has of the owner panel, for the programs in the image: `owner-ask` and `panel-addon`.

`requests` is the session's own, to write; `answers` and `settings` can only be read. A file in them can still be
missing, broken or from an older or a newer panel, so every read here has a bound and waits for nothing.
"""

import contextlib
import errno
import os
from pathlib import Path
import stat
import tempfile

from devenv_panel import cards

PANEL_DIR = Path("/run/devenv/panel")
UNREADABLE_SETTINGS = "the settings of the owner panel cannot be read"


class SettingsUnreadable(Exception):
    """settings/addons.json is there and says nothing that can be used."""


class PanelFolders:
    """`follow_links`: whether a link in the place of a settings file is read."""

    def __init__(self, root, follow_links=True):
        self.root = root
        self.requests = root / "requests"
        self.answers = root / "answers"
        self.settings = root / "settings" / "addons.json"
        self.capabilities = root / "settings" / "capabilities.json"
        self._follow_links = follow_links

    def missing_mounts_reason(self):
        if all((self.root / name).is_dir() for name in ("requests", "answers", "settings")):
            return None
        return "this session has no owner panel"

    def stored_switches(self):
        """{id: value} as the file has it, unchecked; {} without a file. Raises SettingsUnreadable."""
        try:
            raw = read_bytes(self.settings, self._follow_links)
        except OSError:
            raise SettingsUnreadable from None
        if raw is None:
            return {}
        data, errors = cards.parse_json_object(raw)
        switches = None if errors else data.get("switches", {})
        if not isinstance(switches, dict):
            raise SettingsUnreadable
        return switches

    def capabilities_named(self, key):
        """The list `key` of what the panel says it takes. Empty when it does not say: an older panel."""
        try:
            raw = read_bytes(self.capabilities, self._follow_links)
        except OSError:
            return []
        if raw is None:
            return []
        data, errors = cards.parse_json_object(raw)
        if errors or type(data.get("format")) is not int or data["format"] != cards.FORMAT_VERSION:
            return []
        named = data.get(key)
        return named if isinstance(named, list) else []


def read_bytes(path, follow_links=True):
    """None when there is no such file."""
    try:
        return read_up_to_the_limit(path, follow_links)
    except FileNotFoundError:
        return None


def read_up_to_the_limit(path, follow_links):
    """One byte over the limit is enough for the parser to refuse the file.

    Only a regular file is read, and anything else is an OSError: a FIFO would keep the program waiting for ever.
    """
    flags = os.O_RDONLY | os.O_NONBLOCK | os.O_CLOEXEC | (0 if follow_links else os.O_NOFOLLOW)
    descriptor = os.open(path, flags)
    try:
        if not stat.S_ISREG(os.fstat(descriptor).st_mode):
            raise OSError(errno.EINVAL, "not a regular file", str(path))
        with open(descriptor, "rb", closefd=False) as stream:
            return stream.read(cards.MAX_FILE_BYTES + 1)
    finally:
        os.close(descriptor)


def write_replacing(path, content):
    """Under another name first, so that a reader never meets half a file."""
    handle, temporary = tempfile.mkstemp(dir=path.parent, prefix=f".{path.name}.", suffix=".tmp")
    try:
        with os.fdopen(handle, "wb") as stream:
            stream.write(content)
        os.replace(temporary, path)
    finally:
        with contextlib.suppress(FileNotFoundError):
            os.unlink(temporary)
