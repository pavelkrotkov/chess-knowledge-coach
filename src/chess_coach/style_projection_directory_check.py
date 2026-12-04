"""Confirm captured directory identity and bounded bytecode-cache membership."""

from .style_projection_budget import Unavailable
from .style_projection_files import _identity
from .style_projection_tree_capture import MAX_ENTRIES, _directory


def _direct(paths, parent):
    return {path for path, _ in paths if path.parent == parent}


def _cache(path, original, current, directories, files, check, remaining):
    if (original[0], original[1], original[5], original[6]) != (
        current[0],
        current[1],
        current[5],
        current[6],
    ):
        raise Unavailable("projection source changed")
    before, children, found, count = _directory(path, path, check, remaining)
    if before != current:
        raise Unavailable("projection source changed")
    if {item for _, item in children} != _direct(directories, path):
        raise Unavailable("projection source changed")
    if {item for _, item in found} != _direct(files, path):
        raise Unavailable("projection source changed")
    return count


def check_directories(directories, files, check):
    remaining = MAX_ENTRIES
    for path, identity in directories:
        check()
        current = _identity(path.lstat())
        if current == identity:
            continue
        if path.name != "__pycache__":
            raise Unavailable("projection source changed")
        remaining -= _cache(path, identity, current, directories, files, check, remaining)
