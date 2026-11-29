"""Read-only, bounded native-upgrade inventory; this does not authorize migration."""

import sqlite3
import time
import zlib
from subprocess import SubprocessError

from .db_versioning import CURRENT_VERSION
from .native_upgrade_inventory import inventory
from .native_upgrade_layout import inspect as inspect_layout
from .native_upgrade_pair import PAIR_SECONDS
from .native_upgrade_pair import prepare as prepare_pair
from .native_upgrade_pair import verify as verify_pair
from .native_upgrade_recovery_paths import optional as check_recovery
from .native_upgrade_source import path, unchanged
from .recovery_capacity import PROJECT_LIMIT, RESERVE, allocated
from .recovery_copy import pinned
from .recovery_fidelity import MAX_RECORD_BYTES

INVENTORY_SECONDS = 60


def _inspect(connection, source, raw, root, deadline):
    until = min(time.monotonic() + INVENTORY_SECONDS, deadline.end)
    connection.set_progress_handler(lambda: int(time.monotonic() >= until), 1000)
    connection.setlimit(sqlite3.SQLITE_LIMIT_LENGTH, MAX_RECORD_BYTES)
    try:
        layout = inspect_layout(connection, source, raw)
        counts = inventory(connection)
        if time.monotonic() >= until:
            raise TimeoutError("inventory deadline reached")
    finally:
        connection.set_progress_handler(deadline.progress, 1000)
    return {
        "status": "unknown",
        "target_schema": CURRENT_VERSION,
        "inventory_complete": True,
        "recovery_current": False,
        **layout,
        **counts,
        "project_allocated_bytes": allocated(root, deadline),
        "project_limit_bytes": PROJECT_LIMIT,
        "operating_reserve_bytes": RESERVE,
        "scope": "Read-only inventory and optional recovery check; allocated peak and migration admission remain unverified.",
    }


def plan(
    source,
    project_root,
    *,
    archive=None,
    restored=None,
    codec="gzip",
    pair_a=None,
    pair_b=None,
    pair_metadata=None,
):
    """Inspect without initializing, migrating, or creating source artifacts."""
    try:
        deadline, prepared = prepare_pair(
            project_root, source, (pair_a, pair_b, pair_metadata), archive, restored, codec
        )
        source, root = path(source, project_root)
        before = source.stat()
        # Any same-inode raw descriptor must outlive SQLite's POSIX read lock.
        with source.open("rb") as raw, pinned(source, deadline, require_memory=True) as connection:
            connection.execute("PRAGMA query_only=ON")
            report = _inspect(connection, source, raw, root, deadline)
            if prepared is not None:
                verify_pair(connection, raw, prepared, deadline)
                report["physical_pair_current"] = True
                report["physical_pair_deadline_seconds"] = PAIR_SECONDS
                report["physical_pair_scope"] = (
                    "Both archives match the current pinned source; historical restore and migration admission remain unverified."
                )
            elif check_recovery(connection, root, source, archive, restored, deadline, codec):
                report["recovery_current"] = True
                report["project_allocated_bytes"] = allocated(root, deadline)
            unchanged(source, before)
            return report
    except (
        sqlite3.Error,
        ValueError,
        TimeoutError,
        OSError,
        MemoryError,
        SubprocessError,
        RuntimeError,
        TypeError,
        EOFError,
        OverflowError,
        zlib.error,
    ):
        return {"status": "unknown", "inventory_complete": False}
