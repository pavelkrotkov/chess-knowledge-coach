"""Hash configured executable inputs without invoking them."""

import os
from pathlib import Path

from .style_projection_files import _file


def engine(source, path, remaining, check):
    binary = Path(path).expanduser()
    if not binary.is_file() or not os.access(binary, os.X_OK):
        source.part("engine", (path, "unavailable"))
        return 0
    resolved = binary.resolve()
    checksum, used, identity = _file(resolved, remaining, check)
    source.part("engine", (path, str(resolved), checksum, *identity))
    return used
