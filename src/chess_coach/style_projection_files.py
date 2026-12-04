"""Hash bounded, stable source files without following final symlinks."""

import hashlib
import os
import stat

from .style_projection_budget import Unavailable


def _identity(value):
    return (
        value.st_dev,
        value.st_ino,
        value.st_size,
        value.st_mtime_ns,
        value.st_ctime_ns,
        value.st_mode,
        value.st_uid,
    )


def _file(path, limit, check):
    fd = os.open(path, os.O_RDONLY | os.O_NONBLOCK | getattr(os, "O_NOFOLLOW", 0))
    with os.fdopen(fd, "rb") as stream:
        before = os.fstat(stream.fileno())
        if not stat.S_ISREG(before.st_mode) or before.st_size > limit:
            raise Unavailable("file limit")
        checksum = hashlib.sha256()
        total = 0
        while chunk := stream.read(65_536):
            check()
            total += len(chunk)
            if total > limit:
                raise Unavailable("file limit")
            checksum.update(chunk)
        if _identity(before) != _identity(os.fstat(stream.fileno())):
            raise Unavailable("file changed")
    if _identity(before) != _identity(path.stat()):
        raise Unavailable("file changed")
    return checksum.hexdigest(), total, _identity(before)
