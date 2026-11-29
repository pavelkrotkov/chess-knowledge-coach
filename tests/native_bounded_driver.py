"""Inject real SQLite resource faults into the generated bounded workflow."""

import sqlite3
import sys

from chess_coach import native_upgrade_writer as writer
from chess_coach.native_upgrade_operator import main


def _nomem(connection: sqlite3.Connection, schema: str) -> None:
    try:  # noqa: SIM105
        connection.execute("PRAGMA hard_heap_limit=1")
    except MemoryError:
        pass
    try:
        return _original(connection, schema)
    except (MemoryError, sqlite3.Error) as error:
        if (
            isinstance(error, MemoryError)
            or getattr(error, "sqlite_errorcode", -1) & 255 == sqlite3.SQLITE_NOMEM
        ):
            print("synthetic-real-sqlite-nomem", file=sys.stderr)
        raise


def _interrupt(connection: sqlite3.Connection, schema: str) -> None:
    state = {"ddl": False}

    def trace(statement):
        # The initializer issues this only after the full version-33 DDL handler returns.
        if "".join(statement.upper().split()) == "PRAGMAUSER_VERSION=33":
            state["ddl"] = True

    def progress():
        return int(state["ddl"])

    connection.set_trace_callback(trace)
    connection.set_progress_handler(progress, 1)
    try:
        return _original(connection, schema)
    except sqlite3.Error as error:
        if (
            state["ddl"]
            and getattr(error, "sqlite_errorcode", -1) & 255 == sqlite3.SQLITE_INTERRUPT
        ):
            print("synthetic-real-sqlite-interrupt-after-ddl", file=sys.stderr)
        raise
    finally:
        connection.set_progress_handler(None, 0)
        connection.set_trace_callback(None)


_original = writer.upgrade
mode = sys.argv.pop(1)
writer.__dict__["upgrade"] = {"nomem": _nomem, "interrupt": _interrupt}[mode]
raise SystemExit(main())
