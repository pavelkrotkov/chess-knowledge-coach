"""Verified, non-overwriting SQLite backup and restore."""

import os
import tempfile
from pathlib import Path

from .recovery_capacity import plan, scoped_limits
from .recovery_capacity_guard import Guard
from .recovery_copy import copy_database, pinned
from .recovery_deadline import Deadline
from .recovery_paths import ensure_no_companions, recovery_paths
from .recovery_physical import physical
from .recovery_verify import require_standalone


def backup_database(
    source: str | Path, destination: str | Path, *, project_root: str | Path, check_only=False
):
    """Create a verified backup, or only estimate capacity for one."""
    return _copy(source, destination, project_root, check_only=check_only)


def restore_database(
    source: str | Path, destination: str | Path, *, project_root: str | Path, check_only=False
):
    """Restore a verified backup, or only estimate capacity for one."""
    return _copy(source, destination, project_root, standalone=True, check_only=check_only)


def _copy(
    source,
    destination,
    project_root,
    *,
    standalone=False,
    check_only=False,
    project_limit=None,
    max_page_count=None,
):
    scoped_limits(project_limit, max_page_count)
    source_path, target = recovery_paths(source, destination, project_root)
    if standalone:
        require_standalone(source_path)
    root = Path(project_root).resolve(strict=True)
    deadline = Deadline()
    # This first check uses file metadata only and creates no SQLite sidecars.
    estimate = physical(source_path, root, target, deadline, project_limit=project_limit)
    if check_only:
        return estimate
    if estimate["status"] != "fits":
        raise ValueError("recovery capacity unavailable; no destination was created")
    # Actual copies also require an exact check against the pinned source.
    with pinned(source_path, deadline, require_memory=max_page_count is not None) as reader:
        report = plan(reader, root, target, deadline, project_limit=project_limit)
        if report["status"] != "fits":
            raise ValueError("recovery capacity unavailable; no destination was created")
        return _write(reader, deadline, root, target, report, project_limit, max_page_count)


def _write(reader, deadline, root, target, report, project_limit, max_page_count):
    descriptor, name = tempfile.mkstemp(prefix=".chess-recovery-", dir=target.parent)
    temporary = Path(name)
    try:
        os.close(descriptor)
        guard = Guard(root, temporary, report, deadline, project_limit=project_limit)
        copy_database(reader, temporary, deadline, guard, max_page_count=max_page_count)
        with temporary.open("rb") as stream:
            os.fsync(stream.fileno())
        guard.final()
        _publish(temporary, target)
        return target
    finally:
        temporary.unlink(missing_ok=True)


def _publish(temporary: Path, target: Path) -> None:
    directory = os.open(target.parent, os.O_RDONLY | os.O_DIRECTORY)
    linked = False
    try:
        ensure_no_companions(target)
        os.link(temporary, target)
        linked = True
        ensure_no_companions(target)
        os.fsync(directory)
    except BaseException as exc:
        if linked and target.exists() and os.path.samefile(temporary, target):
            target.unlink()
        if isinstance(exc, FileExistsError):
            raise FileExistsError("destination or SQLite companion already exists") from None
        raise
    finally:
        os.close(directory)
