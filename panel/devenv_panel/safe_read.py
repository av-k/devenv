"""Reads folders and files that a session or the workspace can write, for the panel on the host.

Whoever can write a folder can put anything into it: a link to a file of the host, a FIFO that never answers,
a file without an end, a million names. So nothing here follows a link, nothing waits, and every read and every
listing has a bound. A caller works from a folder it has opened, by plain names.

A refused file is reported by a problem code alone. No byte of it goes anywhere.
"""

import errno
import os
import stat

PROBLEMS = ("symbolic-link", "not-a-regular-file", "more-than-one-link", "too-large", "unreadable")

FOLDER_FLAGS = os.O_RDONLY | os.O_DIRECTORY | os.O_NOFOLLOW | os.O_CLOEXEC
# O_NONBLOCK: the open of a FIFO without a writer would wait for ever.
FILE_FLAGS = os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK | os.O_CLOEXEC
READ_CHUNK_BYTES = 64 * 1024


class Refused(Exception):
    """A folder or a file that is not read. `problem` is one of PROBLEMS."""

    def __init__(self, problem):
        super().__init__(problem)
        self.problem = problem


def open_folder(path):
    """Opens a folder by its path. The last part of the path must not be a link.

    For a folder whose path is the owner's own. Go on from it with `open_subfolder`.
    """
    return _open(path, FOLDER_FLAGS, None)


def open_subfolder(parent, name):
    """Opens the folder `name` inside the open folder `parent`. FileNotFoundError when there is none."""
    return _open(_plain_name(name), FOLDER_FLAGS, parent)


def list_names(folder, most):
    """Returns (at most `most` names in sorted order, whether the folder has more).

    The names are taken as the system gives them, so "the first" ones are no fixed set: a folder with more names
    than `most` is a problem to name, not a list to trust.
    """
    names = []
    # Without this, a second look through the same descriptor can miss a file made after the first one (tmpfs).
    os.lseek(folder, 0, os.SEEK_SET)
    # scandir works on a copy of the descriptor that it makes and closes itself.
    with os.scandir(folder) as entries:
        for entry in entries:
            if len(names) == most:
                return sorted(names), True
            names.append(entry.name)
    return sorted(names), False


def read_file(parent, name, most_bytes):
    """Returns the bytes of the regular file `name` inside the open folder `parent`.

    Raises Refused for a link, a FIFO or another special file, a file with a second hard link, or a file over
    `most_bytes`; FileNotFoundError when there is no such name, also when the name went away during the read.
    """
    descriptor = _open(_plain_name(name), FILE_FLAGS, parent)
    try:
        status = os.fstat(descriptor)
        if not stat.S_ISREG(status.st_mode):
            raise Refused("not-a-regular-file")
        if status.st_nlink > 1:
            raise Refused("more-than-one-link")
        if status.st_nlink == 0:
            # Removed or replaced after the open, as owner-ask does with a card it closes: nothing is wrong.
            raise FileNotFoundError(errno.ENOENT, os.strerror(errno.ENOENT))
        if status.st_size > most_bytes:
            raise Refused("too-large")
        return read_at_most(descriptor, most_bytes)
    finally:
        os.close(descriptor)


def _open(path, flags, parent):
    try:
        return os.open(path, flags, dir_fd=parent)
    except FileNotFoundError:
        raise
    except OSError as error:
        # ENXIO: a socket cannot be opened as a file.
        if error.errno == errno.ENXIO:
            raise Refused("not-a-regular-file") from None
        # ELOOP: the name is a link. ENOTDIR: a folder was asked for and the name is a link or a file.
        is_link = error.errno in (errno.ELOOP, errno.EMLINK) or (
            error.errno == errno.ENOTDIR and flags & os.O_DIRECTORY and _is_link(path, parent))
        raise Refused("symbolic-link" if is_link else "unreadable") from None


def _is_link(path, parent):
    try:
        return stat.S_ISLNK(os.lstat(path, dir_fd=parent).st_mode)
    except OSError:
        return False


def read_at_most(descriptor, most_bytes):
    """The size was checked, but a file can grow while it is read."""
    chunks = []
    left = most_bytes + 1
    while left > 0:
        try:
            chunk = os.read(descriptor, min(left, READ_CHUNK_BYTES))
        except OSError:
            raise Refused("unreadable") from None
        if not chunk:
            break
        chunks.append(chunk)
        left -= len(chunk)
    if left <= 0:
        raise Refused("too-large")
    return b"".join(chunks)


def _plain_name(name):
    """A name inside a folder, never a path: the caller matches names against its pattern first."""
    if not name or "/" in name or "\0" in name or name in (".", ".."):
        raise ValueError("not a plain file name")
    return name
