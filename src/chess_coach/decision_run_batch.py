"""Check explicit analysis runs together inside a single listing snapshot."""

from contextlib import contextmanager
from contextvars import ContextVar

_BATCH: ContextVar[tuple | None] = ContextVar("decision_run_batch", default=None)


@contextmanager
def check_runs(db, candidates):
    # There is no reverse index. Scan attempts once and retain only page IDs,
    # including matches from historical jobs, failed attempts and other owners.
    if not db.connection.in_transaction:
        raise RuntimeError("run checks require a snapshot")
    matches = set()
    if candidates:
        params = ",".join("?" for _ in candidates)
        matches = {
            row[0]
            for row in db.connection.execute(
                f"SELECT DISTINCT analysis_run_id FROM deep_analysis_attempts WHERE analysis_run_id IN ({params})",
                tuple(candidates),
            )
        }
    checked = {run: run not in matches for run in candidates}
    token = _BATCH.set((db, checked))
    try:
        yield
    finally:
        checked.clear()
        _BATCH.reset(token)


def known_cheap(db, run_id):
    batch = _BATCH.get()
    if batch is None or batch[0] is not db or run_id not in batch[1]:
        return False
    if not batch[1][run_id]:
        raise ValueError("unknown cheap analysis run for decision")
    return True
