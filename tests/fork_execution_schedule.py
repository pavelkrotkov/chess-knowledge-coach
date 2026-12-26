"""Isolate execution subcases behind the existing atomic fork workflows."""

from contextlib import closing
from functools import partial

from chess_coach import training, unified_session_state, web_views
from chess_coach.db import Database
from tests.fork_defense_schedule import Clock
from tests.fork_execution_cli import journey
from tests.fork_execution_entries import daily_library
from tests.fork_execution_history import _legacy, _stale
from tests.fork_execution_identity import identities
from tests.fork_execution_imports import LOCAL, first_import
from tests.fork_execution_imports import journeys as imports
from tests.fork_execution_manual import manual
from tests.fork_execution_race import _workflow
from tests.fork_execution_retry import _grade_capacity, _retry
from tests.fork_execution_return import displaced, due_return
from tests.fork_execution_source import _history, replaced
from tests.fork_execution_support import T
from tests.fork_import_controls import controls
from tests.fork_import_overlap import overlap as import_overlap
from tests.objective_fork_support import owned_fork


def overlap(tmp_path, patch, capsys):
    cases = {
        "race": partial(_workflow, patch=patch, capsys=capsys),
        "retry": _retry,
        "capacity": _grade_capacity,
        "identities": identities,
        "history": partial(_history, patch=patch),
    }
    for mode in ("both", "old_tab", "tied", "delayed"):
        cases[mode] = partial(_legacy, patch=patch, mode=mode)
    for case in ("verified", "queued"):
        cases[case] = partial(_stale, patch=patch, case=case)
    _exercise(tmp_path, patch, cases)
    # Keep the full precision clock for both groups, separate from journeys.
    Clock.at = T
    with first_import(tmp_path / "seed-overlap.sqlite", patch, LOCAL) as local:
        import_overlap(tmp_path, patch, local)
        controls(tmp_path, patch, local)


def journeys(tmp_path, patch):
    _exercise(
        tmp_path,
        patch,
        {
            "cli": partial(journey, patch=patch, older=False),
            "older": partial(journey, patch=patch, older=True),
            "due_return": due_return,
            "displaced": partial(displaced, patch=patch),
            "replaced": replaced,
            "manual": partial(manual, patch=patch, interrupted=False),
            "interrupted": partial(manual, patch=patch, interrupted=True),
        },
    )

    daily_library(tmp_path / "entries.sqlite", patch)
    imports(tmp_path, patch)


def _exercise(tmp_path, patch, cases):
    patch.setattr(unified_session_state, "datetime", Clock)
    patch.setattr(training, "datetime", Clock)
    daily = web_views.daily_plan
    patch.setattr(web_views, "daily_plan", lambda db, **kw: daily(db, as_of=Clock.at, **kw))
    patch.setattr(Clock, "at", T)
    seed, evidence = owned_fork(tmp_path / "seed.sqlite", patch, "f6g5")
    with closing(seed):
        assert evidence == 1
        for name, case in cases.items():
            # Only the analyzed source is shared. Each subcase starts at the
            # same instant with no sessions, reviews or previous browser state.
            Clock.at = T
            with closing(Database(tmp_path / (name + ".sqlite"))) as db:
                seed.connection.backup(db.connection)
                try:
                    case(db)
                except Exception as error:
                    error.add_note(f"Fork execution workflow {name}")
                    raise
