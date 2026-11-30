"""Validate retained physical database binding values."""

from pathlib import Path


def stored_binding(value, directory):
    """Validate an old physical binding without opening the former database."""
    if not isinstance(value, list) or len(value) != 3:
        raise ValueError("old database binding unavailable")
    name, device, inode = value
    if (type(device), type(inode)) != (int, int) or device < 0 or inode <= 0:
        raise ValueError("old database binding unavailable")
    path = Path(name)
    if not path.is_relative_to(directory.parent / "data") or ".." in path.parts:
        raise ValueError("old database binding unavailable")
    return value
