"""The files that the panel and the recorder write themselves: the names in a start folder, the writes, the locks.

Small on purpose: the recorder of a host run loads it before each command, and not the whole panel.
"""

import contextlib
import fcntl
import json
import os
import re
import secrets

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


@contextlib.contextmanager
def temporary_file(folder, name, value):
    """The name of a complete file in the same folder; the name is gone at the end."""
    temporary = f".{name}.{secrets.token_hex(TEMPORARY_HEX_BYTES)}.tmp"
    descriptor = os.open(temporary, os.O_WRONLY | os.O_CREAT | os.O_EXCL | os.O_NOFOLLOW | os.O_CLOEXEC, 0o600,
                         dir_fd=folder)
    try:
        with open(descriptor, "wb") as stream:
            stream.write(json.dumps(value, ensure_ascii=False, indent=2).encode("utf-8") + b"\n")
            stream.flush()
            # An empty answer file after a power cut could not be written again.
            os.fsync(descriptor)
        yield temporary
    finally:
        with contextlib.suppress(FileNotFoundError):
            os.unlink(temporary, dir_fd=folder)


def is_locked(folder, name):
    """Whether another process holds the lock on this file. False also when the file cannot be opened."""
    try:
        lock = os.open(name, safe_read.FILE_FLAGS, dir_fd=folder)
    except OSError:
        return False
    try:
        fcntl.flock(lock, fcntl.LOCK_SH | fcntl.LOCK_NB)
        return False
    except BlockingIOError:
        return True
    except OSError:
        return False
    finally:
        # Gives back the lock of a holder that is gone.
        os.close(lock)
