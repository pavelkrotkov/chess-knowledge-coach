"""Verify native migration results and known rollback outcomes."""

import sqlite3

from .db_versioning import CURRENT_VERSION
from .native_upgrade_integrity import verify as integrity


def success(connection, deadline):
    connection.set_progress_handler(deadline.progress, 1000)
    if connection.execute("PRAGMA user_version").fetchone()[0] != CURRENT_VERSION:
        raise ValueError("native schema upgrade incomplete")
    index = connection.execute("PRAGMA index_info(idx_games_source_id)").fetchall()
    owner = connection.execute(
        "SELECT tbl_name FROM sqlite_schema WHERE type = ? AND name = ?",
        ("index", "idx_games_source_id"),
    ).fetchone()
    if owner is None or owner[0] != "games" or len(index) != 1 or index[0][2] != "source_id":
        raise ValueError("native source index unavailable")
    integrity(connection)
    deadline.check()


def failure(error):
    if isinstance(error, KeyboardInterrupt):
        return "interrupted"
    if isinstance(error, MemoryError):
        return "nomem"
    if not isinstance(error, sqlite3.Error):
        return None
    code = getattr(error, "sqlite_errorcode", -1) & 255
    return {
        sqlite3.SQLITE_FULL: "full",
        sqlite3.SQLITE_NOMEM: "nomem",
        sqlite3.SQLITE_INTERRUPT: "interrupted",
    }.get(code)


def rollback(connection):
    try:
        if connection.in_transaction:
            connection.rollback()
        return not connection.in_transaction
    except (sqlite3.Error, MemoryError):
        return False
