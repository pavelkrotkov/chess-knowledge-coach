"""Retain exact private queue records before a database-bound rollover."""

import hashlib
import os
import stat
from contextlib import suppress

from .opening_queue_files import MAX_BYTES
from .opening_queue_write import sync


def _bytes(path):
    fd = os.open(path, os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK)
    with os.fdopen(fd, "rb") as stream:
        info = os.fstat(stream.fileno())
        if not stat.S_ISREG(info.st_mode) or info.st_uid != os.getuid() or info.st_mode & 0o077:
            raise ValueError("private queue history unavailable")
        raw = stream.read(MAX_BYTES + 1)
    if len(raw) > MAX_BYTES:
        raise ValueError("private queue history exceeds limit")
    return raw


def history(path, *, create=False):
    raw = _bytes(path)
    name = f"tactical-recovery-{path.stem}-{hashlib.sha256(raw).hexdigest()}.json"
    saved = path.with_name(name)
    if create:
        with suppress(FileExistsError):
            os.link(path, saved, follow_symlinks=False)
    try:
        previous = _bytes(saved)
    except FileNotFoundError:
        return False
    if previous != raw or _bytes(path) != raw:
        raise ValueError("private queue history differs")
    if create:
        sync(path.parent)
    return True
