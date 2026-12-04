"""Hash configured executable inputs without invoking them."""

import os
from pathlib import Path

from .opening_study_source import fingerprint
from .style_projection_budget import Unavailable
from .style_projection_files import _file


def engine(source, path, remaining, check, *, watch=None):
    binary = Path(path).expanduser()
    before = (path, engine_state(path)) if watch is not None else None
    if not binary.is_file() or not os.access(binary, os.X_OK):
        source.part("engine", (path, "unavailable"))
        if watch is not None:
            from .style_projection_confirm import retain_engine

            retain_engine(watch, before, None)
        return 0
    resolved = binary.resolve()
    checksum, used, identity = _file(resolved, remaining, check)
    source.part("engine", (path, str(resolved), checksum, *identity))
    if watch is not None:
        from .style_projection_confirm import retain_engine

        retain_engine(watch, before, identity)
    return used


def engine_state(path):
    binary = Path(path).expanduser()
    resolved = binary.resolve()
    present = binary.is_file() and os.access(binary, os.X_OK)
    return binary, resolved, present, fingerprint((binary, resolved))


def check_engines(engines, check):
    for path, expected in engines:
        check()
        if engine_state(path) != expected:
            raise Unavailable("projection engine changed")
