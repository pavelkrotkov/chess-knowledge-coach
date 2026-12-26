"""Revalidate a selected tactical export before any Study intent."""

import os
import sqlite3
from contextlib import contextmanager, nullcontext
from types import SimpleNamespace

from .fact_fingerprint import canonical
from .opening_queue_location import scope
from .schema_compat import readonly
from .tactical_course import (
    DEFAULT_BACKRANK_VERSION,
    DEFAULT_FORK_VERSION,
    DEFAULT_MATE_VERSION,
    DEFAULT_PROTECTION_ROLES_VERSION,
    DEFAULT_ROLES_VERSION,
    FORK_VERSIONS,
    MIXED_BACKRANK_VERSION,
    MIXED_SELECTED_VERSION,
    NAMED_VERSION,
    SELECTED_BACKRANK_VERSION,
    SELECTED_MATE_VERSION,
    SELECTED_PROTECTION_ROLES_VERSION,
    SELECTED_ROLES_VERSION,
    SELECTED_VERSION,
    THEMATIC_SELECTED_VERSION,
    THEMATIC_VERSION,
)
from .tactical_course_budget import Budget
from .tactical_course_choice import SLICE_SECONDS as SELECTED_SECONDS
from .tactical_export import rebuild_saved as build
from .tactical_study_part_context import qualified_parent
from .tactical_study_preview import preview


@contextmanager
def revalidate(
    path,
    envelope,
    expected,
    *,
    with_budget=False,
    project_root=None,
    subject=None,
    corpus=None,
    every_check=False,
):
    saved_preview = preview(envelope, expected)
    connection = sqlite3.connect(path.as_uri() + "?mode=ro", uri=True, timeout=1)
    connection.row_factory = sqlite3.Row
    readonly(connection, path)
    connection.execute("PRAGMA query_only=ON")
    try:
        db = SimpleNamespace(connection=connection, path=path, capture_root=None)
        db.capture_root = scope(db, project_root)
        budget = Budget(
            db,
            slice_seconds=SELECTED_SECONDS
            if saved_preview["kind"]
            in {
                SELECTED_VERSION,
                THEMATIC_SELECTED_VERSION,
                NAMED_VERSION,
                SELECTED_ROLES_VERSION,
                SELECTED_PROTECTION_ROLES_VERSION,
                MIXED_SELECTED_VERSION,
                MIXED_BACKRANK_VERSION,
                SELECTED_MATE_VERSION,
                SELECTED_BACKRANK_VERSION,
                *FORK_VERSIONS,
            }
            else None,
        )
        options = (
            {"artifact": expected}
            if saved_preview["kind"]
            in {
                THEMATIC_VERSION,
                THEMATIC_SELECTED_VERSION,
                NAMED_VERSION,
                DEFAULT_ROLES_VERSION,
                DEFAULT_FORK_VERSION,
                DEFAULT_PROTECTION_ROLES_VERSION,
                DEFAULT_MATE_VERSION,
                DEFAULT_BACKRANK_VERSION,
                MIXED_BACKRANK_VERSION,
                SELECTED_MATE_VERSION,
                SELECTED_BACKRANK_VERSION,
                MIXED_SELECTED_VERSION,
                SELECTED_ROLES_VERSION,
                SELECTED_PROTECTION_ROLES_VERSION,
                *FORK_VERSIONS,
            }
            else {}
        )

        def check():
            budget.check()
            parent = qualified_parent(envelope["export"], expected) if options else nullcontext()
            with parent:
                current = build(
                    db,
                    subject if subject is not None else os.environ["CHESS_SUBJECT"],
                    corpus if corpus is not None else os.environ["CHESS_CORPUS"],
                    saved_preview,
                    budget,
                    **options,
                )
            if canonical(current) != canonical(envelope):
                raise ValueError("tactical export changed")
            budget.check()

        check()
        if with_budget:
            yield SimpleNamespace(
                check=check if every_check else budget.check, expires=budget.expires
            )
        else:
            yield check if every_check else budget.check
    finally:
        connection.close()
