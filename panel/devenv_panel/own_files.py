"""The files that the panel and the recorder write themselves: the names in a start folder, the writes, the locks.

Small on purpose: the recorder of a host run loads it before each command, and not the whole panel.
"""

import contextlib
import fcntl
import json
import os
import re
import secrets
import stat

from devenv_panel import safe_read

START_PATTERN = re.compile(r"[A-Za-z0-9][A-Za-z0-9_.-]{0,99}\.[0-9]{8}T[0-9]{6}Z\.[0-9a-f]{8}")

TEMPORARY_HEX_BYTES = 8
TEMPORARY_ENDING = re.compile(rf"[0-9a-f]{{{2 * TEMPORARY_HEX_BYTES}}}\.tmp")


@contextlib.contextmanager
def opened(descriptor):
    try:
        yield descriptor
    finally:
        os.close(descriptor)


@contextlib.contextmanager
def own_subfolder(folder, name):
    with contextlib.suppress(FileExistsError):
        os.mkdir(name, 0o700, dir_fd=folder)
    with opened(safe_read.open_subfolder(folder, name)) as subfolder:
        yield subfolder


def write_replacing(folder, name, value):
    with temporary_file(folder, name, value) as temporary:
        os.replace(temporary, name, src_dir_fd=folder, dst_dir_fd=folder)


def temporary_file(folder, name, value):
    """`temporary_bytes` with the JSON of `value`."""
    return temporary_bytes(folder, name, json.dumps(value, ensure_ascii=False, indent=2).encode("utf-8") + b"\n")


@contextlib.contextmanager
def temporary_bytes(folder, name, content, like=None):
    """The name of a complete file in the same folder; the name is gone at the end. `like` is the `os.stat` result of
    a file whose owner, group and mode the new one must have; without it, only the owner can read it."""
    temporary = f".{name}.{secrets.token_hex(TEMPORARY_HEX_BYTES)}.tmp"
    descriptor = os.open(temporary, os.O_WRONLY | os.O_CREAT | os.O_EXCL | os.O_NOFOLLOW | os.O_CLOEXEC, 0o600,
                         dir_fd=folder)
    try:
        with open(descriptor, "wb") as stream:
            stream.write(content)
            stream.flush()
            if like is not None:
                _take_rights(descriptor, like)
            # An empty answer file after a power cut could not be written again.
            os.fsync(descriptor)
        yield temporary
    finally:
        with contextlib.suppress(FileNotFoundError):
            os.unlink(temporary, dir_fd=folder)


def _take_rights(descriptor, like):
    made = os.fstat(descriptor)
    if (made.st_uid, made.st_gid) != (like.st_uid, like.st_gid):
        os.fchown(descriptor, like.st_uid, like.st_gid)
    # After the owner: a change of the owner can take bits of the mode away.
    os.fchmod(descriptor, stat.S_IMODE(like.st_mode))
    made = os.fstat(descriptor)
    if (made.st_uid, made.st_gid, made.st_mode) != (like.st_uid, like.st_gid, like.st_mode):
        raise PermissionError("the new file cannot get the rights of the old one")


def is_locked(folder, name, if_unknown=False):
    """Whether another process holds the lock on this file; `if_unknown` when nobody can say, as for a file that
    cannot be opened."""
    try:
        lock = os.open(name, safe_read.FILE_FLAGS, dir_fd=folder)
    except OSError:
        return if_unknown
    try:
        fcntl.flock(lock, fcntl.LOCK_SH | fcntl.LOCK_NB)
        return False
    except BlockingIOError:
        return True
    except OSError:
        return if_unknown
    finally:
        # Gives back the lock of a holder that is gone.
        os.close(lock)
