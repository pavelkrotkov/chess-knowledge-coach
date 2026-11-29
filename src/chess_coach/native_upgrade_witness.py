"""Recognize a previously fsynced allocation-unit witness."""

import os
import stat

from .native_upgrade_extents import initialized
from .native_upgrade_pair_paths import _file, _identity

PAGE = 4096


def witness(raw, source, deadline):
    info = os.fstat(raw.fileno())
    filesystem = os.fstatvfs(raw.fileno())
    if not stat.S_ISREG(info.st_mode) or info.st_dev != source.stat().st_dev:
        raise ValueError("allocation unit unavailable")
    if info.st_size != PAGE or info.st_blocks * 512 != PAGE:
        raise ValueError("allocation unit unavailable")
    if filesystem.f_frsize != PAGE or filesystem.f_bsize != PAGE:
        raise ValueError("allocation unit unavailable")
    initialized(raw, PAGE, deadline)


def check(root, source, value, confirmed, deadline):
    if not confirmed:
        raise ValueError("fsynced allocation witness required")
    path, info = _file(root, value)
    initial = source.stat()
    if info[:2] == (initial.st_dev, initial.st_ino):
        raise ValueError("allocation witness aliases the source")
    with path.open("rb") as raw:
        if _identity(os.fstat(raw.fileno())) != info:
            raise ValueError("allocation witness changed")
        witness(raw, source, deadline)
    if _identity(path.stat()) != info:
        raise ValueError("allocation witness changed")
