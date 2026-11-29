"""Validate stable project-contained pair file identities before source pinning."""

import os
import stat
from pathlib import Path

from .recovery_pair_metadata import load
from .recovery_paths import ensure_no_companions


def _identity(info):
    return (
        info.st_dev,
        info.st_ino,
        info.st_mode,
        info.st_nlink,
        info.st_size,
        info.st_mtime_ns,
        info.st_ctime_ns,
    )


def _file(root, value):
    path = Path(os.path.abspath(value))
    if path.resolve(strict=True) != path or not path.is_relative_to(root):
        raise ValueError("pair file must be a non-symlink project path")
    info = path.lstat()
    if not stat.S_ISREG(info.st_mode):
        raise ValueError("pair file must be regular")
    return path, _identity(info)


def _stable(paths, identities):
    if any(
        _identity(path.lstat()) != identity
        for path, identity in zip(paths, identities, strict=True)
    ):
        raise ValueError("pair source changed")


def prepare(root, source, archive_a, archive_b, metadata, deadline):
    root = Path(root).resolve(strict=True)
    pairs = [_file(root, value) for value in (source, archive_a, archive_b, metadata)]
    paths = [item[0] for item in pairs]
    identities = [item[1] for item in pairs]
    if len({(value[0], value[1]) for value in identities}) != 4 or identities[0][3] != 1:
        raise ValueError("pair files share storage")
    ensure_no_companions(paths[0])
    value = load(paths[3])
    deadline.check()
    _stable(paths, identities)
    return paths, identities, value
