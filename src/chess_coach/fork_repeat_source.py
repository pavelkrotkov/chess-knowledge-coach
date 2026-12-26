"""Share only the current owned source within one repeat read."""

from contextlib import contextmanager
from contextvars import ContextVar

from .decision_run_batch import check_runs

_READ: ContextVar[tuple | None] = ContextVar("fork_repeat_read", default=None)


def _key(row):
    return tuple(
        row[name]
        for name in ("subject", "source_type", "source_version", "objective", "source_key")
    )


@contextmanager
def shared_source(db, row, game_id):
    # The resolver checks currentness before and after rebuilding the source.
    # Exclude deep runs once, even when both checks use the same analysis.
    runs = {
        run[0]
        for run in db.connection.execute(
            """SELECT output_id FROM pipeline_stages WHERE game_id=? AND stage='analysis'
            AND status='complete' AND output_id IS NOT NULL""",
            (game_id,),
        )
    }
    snapshots = {}
    with check_runs(db, runs):
        token = _READ.set((db, _key(row), snapshots))
        try:
            yield
        finally:
            snapshots.clear()
            _READ.reset(token)


def shared_snapshot(db, row, resolve):
    # Both lineage and request validation still compare each saved hash.
    read = _READ.get()
    if read is None or read[0] is not db or read[1] != _key(row):
        return resolve(db, row)
    snapshots = read[2]
    if not snapshots:
        snapshots["current"] = resolve(db, row)
    return snapshots["current"]
