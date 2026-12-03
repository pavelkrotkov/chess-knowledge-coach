"""Recheck the exact recent prefix and full-history file identities."""

import os

from .opening_public_fork_later import bound as full_bound
from .opening_public_proof_source import check
from .opening_recent_source import PREFIX_NAME


def full(root, subject, deadline):
    try:
        return full_bound(root, subject, deadline)
    except (OSError, ValueError, TypeError, KeyError):
        check(deadline)
        return None


def _file(path):
    info = os.stat(path, follow_symlinks=False)
    return (info.st_dev, info.st_ino, info.st_size, info.st_mtime_ns, info.st_ctime_ns)


def finish(session):
    if _file(session.index[0]) != session.index[1]:
        raise ValueError("public index identity changed")
    if _file(session.directory / PREFIX_NAME) != session.index[4]:
        raise ValueError("public prefix identity changed")
    if session.full is None:
        if full(session.root, session.subject, session.deadline) is not None:
            raise ValueError("full-history binding appeared")
    elif _file(session.full[0][0]) != session.full[0][1]:
        raise ValueError("full-history identity changed")
    if session.db.connection.execute("PRAGMA data_version").fetchone()[0] != session.version:
        raise ValueError("owned decision changed")
    check(session.deadline)
