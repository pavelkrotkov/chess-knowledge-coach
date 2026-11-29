"""Independently verify the source after a known rollback."""

import sqlite3

from .native_upgrade_outcome import failure
from .native_upgrade_pair import verify as verify_pair
from .native_upgrade_pair_paths import prepare as prepare_paths
from .recovery_copy import pinned


def verify_rollback(root, source, prepared, deadline):
    paths, identities, _ = prepared
    current = prepare_paths(root, source, *paths[1:], deadline)
    if current[1][0][:2] != identities[0][:2] or current[1][1:] != identities[1:]:
        raise ValueError("rollback recovery identity changed")
    with source.open("rb") as raw, pinned(source, deadline, require_memory=True) as reader:
        if reader.execute("PRAGMA user_version").fetchone()[0] != 32:
            raise ValueError("rollback version unavailable")
        verify_pair(reader, raw, current, deadline)


def failed(root, source, prepared, deadline, error, safe):
    kind = failure(error)
    if not safe or kind is None:
        return {"status": "indeterminate", "activation_allowed": False}
    try:
        verify_rollback(root, source, prepared, deadline)
    except (sqlite3.Error, OSError, ValueError, TimeoutError, MemoryError):
        return {"status": "rollback_unverified", "failure": kind, "activation_allowed": False}
    return {"status": "rolled_back", "failure": kind, "activation_allowed": False}
