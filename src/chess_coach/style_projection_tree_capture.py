"""Enumerate bounded source-tree membership for private confirmation."""

import os
from pathlib import Path

from .style_projection_budget import Unavailable
from .style_projection_files import _identity

MAX_DIRS = 4096
MAX_ENTRIES = 32768


def _directory(root, directory, check, remaining):
    before = _identity(directory.lstat())
    children, files, entries = [], [], 0
    with os.scandir(directory) as stream:
        for entry in stream:
            check()
            entries += 1
            if entries > remaining:
                raise Unavailable("entry limit")
            path = Path(entry.path)
            if path.suffix in {".py", ".html"}:
                files.append((root, path))
            if entry.is_dir(follow_symlinks=False):
                children.append((root, path))
    if _identity(directory.lstat()) != before:
        raise Unavailable("source tree changed")
    return before, children, files, entries


def collect(roots, check):
    pending = [(root, root) for root in roots]
    directories, files, entries = [], [], 0
    while pending:
        root, directory = pending.pop()
        check()
        if len(directories) >= MAX_DIRS:
            raise Unavailable("directory limit")
        before, children, found, count = _directory(root, directory, check, MAX_ENTRIES - entries)
        entries += count
        files.extend(found)
        directories.append((directory, before))
        pending.extend(children)
    ordered = sorted(files, key=lambda item: (str(item[0]), str(item[1])))
    return ordered, directories
